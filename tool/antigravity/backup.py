"""Same-user Windows backup for only the portable Antigravity native slots."""
import base64
import contextlib
import ctypes as C
import hashlib
import json
import os
import runpy
import stat
from pathlib import Path
from ctypes import wintypes as W

BOX = "data/antigravity/auth/auth-google-antigravity.dat"
LEGACY_BOX = "home/auth-google-antigravity.dat"
PENDING = "home/.agy-google-restore.pending"
PROFILE = "antigravity/home/.gemini"
STEMS = ("antigravity-cli/antigravity-oauth-token", "jetski-standalone-oauth-token")
SLOTS = tuple(stem + tail for stem in STEMS for tail in ("", "-unified", "-unified-session"))
VERSIONS = {"1.5.29", "1.6.0", "1.6.3", "1.6.4"}
MAGIC = b"AI-PORTABLE-AGY-BACKUP\x00\x01"
ENTROPY = b"AI Portable official Google CLI backup v1"
SLOT_LIMIT = 256 * 1024
BOX_LIMIT = 3 * 1024 * 1024

class BackupError(ValueError):
    pass


def unique(items):
    out = dict(items)
    if len(out) != len(items):
        raise BackupError("备份格式无效。[AGY-BACKUP-FORMAT]")
    return out


def encode_slots(source_version, slots):
    if (source_version not in VERSIONS or not slots or set(slots) - set(SLOTS)
            or any(not 0 < len(blob) <= SLOT_LIMIT for blob in slots.values())):
        raise BackupError("没有可备份的受支持 Google 登录文件。[AGY-BACKUP-SLOTS]")
    return json.dumps({"format": 1, "core": source_version, "slots": {
        name: base64.b64encode(data).decode("ascii") for name, data in slots.items()
    }}, sort_keys=True, separators=(",", ":")).encode("ascii")


def decode_slots(raw):
    try:
        payload = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
        if (not isinstance(payload, dict) or set(payload) != {"format", "core", "slots"}
                or type(payload["format"]) is not int or payload["format"] != 1
                or payload["core"] not in VERSIONS or not isinstance(payload["slots"], dict)
                or not payload["slots"] or set(payload["slots"]) - set(SLOTS)):
            raise ValueError
        result = {name: base64.b64decode(data, validate=True) for name, data in payload["slots"].items()}
        if any(not 0 < len(blob) <= SLOT_LIMIT for blob in result.values()):
            raise ValueError
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise BackupError("备份文件版本或内容不受支持。[AGY-BACKUP-FORMAT]") from None


class Blob(C.Structure):
    _fields_ = [("size", W.DWORD), ("data", C.POINTER(C.c_ubyte))]


def dpapi(data, encrypt):
    if os.name != "nt":
        raise BackupError("Google 登录备份需在 Windows 的本机账号下操作。")
    api = C.WinDLL("crypt32", use_last_error=True)
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [W.HLOCAL]
    kernel.LocalFree.restype = W.HLOCAL
    convert = api.CryptProtectData if encrypt else api.CryptUnprotectData
    convert.argtypes = [C.POINTER(Blob), W.LPCWSTR if encrypt else W.LPVOID,
                        C.POINTER(Blob), W.LPVOID, W.LPVOID, W.DWORD, C.POINTER(Blob)]
    convert.restype = W.BOOL
    raw = (C.c_ubyte * len(data)).from_buffer_copy(data)
    entropy = (C.c_ubyte * len(ENTROPY)).from_buffer_copy(ENTROPY)
    source, extra, out = Blob(len(data), raw), Blob(len(ENTROPY), entropy), Blob()
    try:
        # CurrentUser protection only (never CRYPTPROTECT_LOCAL_MACHINE).
        # The UI_FORBIDDEN flag also prevents silent prompts or other accounts.
        if not convert(C.byref(source), None, C.byref(extra), None, None, 1, C.byref(out)):
            raise BackupError("无法使用当前 Windows 账号解密或加密备份。[AGY-BACKUP-PROTECTION]")
        if not out.data or not 0 < out.size <= BOX_LIMIT:
            raise BackupError("备份数据大小无效。[AGY-BACKUP-FORMAT]")
        return C.string_at(out.data, out.size)
    finally:
        C.memset(raw, 0, len(raw))
        if out.data:
            C.memset(out.data, 0, out.size)
            kernel.LocalFree(C.cast(out.data, W.HLOCAL))


def private_open(path):
    if os.name != "nt":
        # Synthetic Linux unit tests inject a protector. The application calls
        # real DPAPI first and therefore never writes production backups here.
        return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")
    import msvcrt

    kernel = C.WinDLL("kernel32", use_last_error=True)
    sec = C.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.LocalFree.argtypes = [W.HLOCAL]
    kernel.LocalFree.restype = W.HLOCAL
    sec.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)]
    sec.GetTokenInformation.argtypes = [W.HANDLE, W.DWORD, W.LPVOID, W.DWORD, C.POINTER(W.DWORD)]
    sec.ConvertSidToStringSidW.argtypes = [W.LPVOID, C.POINTER(W.LPWSTR)]
    sec.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        W.LPCWSTR, W.DWORD, C.POINTER(W.LPVOID), W.LPVOID]
    token, size, sid, descriptor = W.HANDLE(), W.DWORD(), W.LPWSTR(), W.LPVOID()
    if not sec.OpenProcessToken(kernel.GetCurrentProcess(), 8, C.byref(token)):
        raise OSError("cannot identify current Windows account")
    try:
        sec.GetTokenInformation(token, 1, None, 0, C.byref(size))
        if not 0 < size.value <= 65536:
            raise OSError("current Windows account size invalid")
        data = C.create_string_buffer(size.value)
        if (not sec.GetTokenInformation(token, 1, data, size.value, C.byref(size))
                or not sec.ConvertSidToStringSidW(C.cast(data, C.POINTER(W.LPVOID))[0], C.byref(sid))):
            raise OSError("cannot identify current Windows SID")
        dacl = "D:P(A;;FA;;;SY)(A;;FA;;;" + sid.value + ")"
        if not sec.ConvertStringSecurityDescriptorToSecurityDescriptorW(dacl, 1, C.byref(descriptor), None):
            raise OSError("cannot protect private file")
        class Attributes(C.Structure):
            _fields_ = [("length", W.DWORD), ("descriptor", W.LPVOID), ("inherit", W.BOOL)]
        attributes = Attributes(C.sizeof(Attributes), descriptor, False)
        op = kernel.CreateFileW
        op.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.POINTER(Attributes), W.DWORD, W.DWORD, W.HANDLE]
        op.restype = W.HANDLE
        h = op(str(path), 0x40000000, 0, C.byref(attributes), 1, 0x00200080, None)
        if h == W.HANDLE(-1).value:
            raise C.WinError(C.get_last_error())
        try:
            fd = msvcrt.open_osfhandle(h, os.O_WRONLY | os.O_BINARY)
        except BaseException:
            kernel.CloseHandle(h)
            raise
        return os.fdopen(fd, "wb")
    finally:
        kernel.CloseHandle(token)
        if sid:
            kernel.LocalFree(C.cast(sid, W.HLOCAL))
        if descriptor:
            kernel.LocalFree(C.cast(descriptor, W.HLOCAL))


class AccountBackup:
    def __init__(self, root, *, protect=dpapi):
        self.root = root
        self.protect = protect
        self.fs = runpy.run_path(str(root / "tool/portable-reset.py"))
        self.status = self.fs["status"]

    @contextlib.contextmanager
    def dirs(self, *relatives):
        entered = set()
        with contextlib.ExitStack() as st:
            for relative in ("", *relatives):
                p = self.root
                for part in ("", *Path(relative).parts):
                    if part:
                        p = p / part
                    if p in entered:
                        continue
                    entered.add(p)
                    value = self.status(p)
                    if not value[0]:
                        raise BackupError("凭证目录不可用。[AGY-BACKUP-PATH]")
                    st.enter_context(self.fs["pinned"](p, value))
            yield

    def read(self, path, limit):
        old = self.status(path)
        if old[0] or old[3] > limit:
            raise BackupError("备份路径或文件大小无效。[AGY-BACKUP-PATH]")
        hold = self.fs["win_handle"](path, "verify", old) if os.name == "nt" else contextlib.nullcontext()
        with hold, path.open("rb") as f:
            value = f.read(limit + 1)
        if self.status(path) != old or len(value) != old[3] or len(value) > limit:
            raise BackupError("读取期间文件有变化。[AGY-BACKUP-CHANGED]")
        return value

    @staticmethod
    def present(path):
        try:
            path.lstat()
            return True
        except FileNotFoundError:
            return False

    def create(self, dst, raw):
        tmp = dst.with_name(".agy-google-write-" + os.urandom(12).hex())
        with private_open(tmp) as f:
            try:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                f.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            if self.present(dst):
                raise BackupError("目标文件已经存在，未覆盖。[AGY-BACKUP-EXISTS]")
            # Windows os.rename does not replace an existing destination.
            # The synthetic Linux adapter has no concurrent writers.
            os.rename(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)

    def delete_if_exact(self, path, raw):
        state = self.status(path)
        if self.read(path, len(raw)) != raw or self.status(path) != state:
            raise BackupError("还原记录有变化，未清除。[AGY-BACKUP-CHANGED]")
        if os.name == "nt":
            with self.fs["win_handle"](path, "file", state) as handle:
                self.fs["dispose"](handle)
        else:
            path.unlink()

    @contextlib.contextmanager
    def storage(self):
        with self.dirs("home", PROFILE), contextlib.ExitStack() as parents:
            for folder in ("data", "data/antigravity", "data/antigravity/auth"):
                (self.root / folder).mkdir(exist_ok=True)
                parents.enter_context(self.dirs(folder))
            old, new = self.root / LEGACY_BOX, self.root / BOX
            if self.present(old):
                if self.present(new):
                    raise BackupError("新旧目录都有备份，未覆盖任何文件。[AGY-BACKUP-CONFLICT]")
                if self.status(old)[0]:
                    raise BackupError("旧备份不是普通文件。[AGY-BACKUP-PATH]")
                # Windows rename refuses an existing destination and preserves ACLs.
                os.rename(old, new)
            yield

    def export(self, version, provider_status):
        if provider_status() != 0:
            raise BackupError("先确认 Google 官方账号已登录。[AGY-BACKUP-STATUS]")
        box = self.root / BOX
        with self.storage():
            if self.present(self.root / PENDING):
                raise BackupError("有未完成的 Google 还原，请先重试还原。[AGY-BACKUP-PENDING]")
            if self.present(box):
                raise BackupError("备份已存在。请先将旧备份移到自己的安全位置。[AGY-BACKUP-EXISTS]")
            slots = {}
            cli = self.root / PROFILE / "antigravity-cli"
            extra = self.dirs(PROFILE + "/antigravity-cli") if self.present(cli) else contextlib.nullcontext()
            with extra:
                for name in SLOTS:
                    path = self.root / PROFILE / name
                    if self.present(path):
                        value = self.read(path, SLOT_LIMIT)
                        if value:
                            slots[name] = value
            raw = encode_slots(version, slots)
            self.create(box, MAGIC + self.protect(raw, True))

    def restore(self, running_version, provider_status):
        if running_version not in VERSIONS:
            raise BackupError("此版本尚不支持还原 Google 登录备份。[AGY-BACKUP-FORMAT]")
        box, pending, profile = self.root / BOX, self.root / PENDING, self.root / PROFILE
        with self.storage():
            if not self.present(box):
                raise BackupError("请先把备份原档放到 data/antigravity/auth/auth-google-antigravity.dat。[AGY-BACKUP-MISSING]")
            blob = self.read(box, BOX_LIMIT)
            if not blob.startswith(MAGIC) or len(blob) == len(MAGIC):
                raise BackupError("不是有效的 Google 便携备份。[AGY-BACKUP-FORMAT]")
            slots = decode_slots(self.protect(blob[len(MAGIC):], False))
            receipt = hashlib.sha256(blob).hexdigest().encode("ascii")
            continuing = self.present(pending)
            if continuing and self.read(pending, len(receipt)) != receipt:
                raise BackupError("请放回同一份备份再完成上次还原。[AGY-BACKUP-PENDING]")
            cli = profile / "antigravity-cli"
            needs_cli = any("/" in name for name in slots)
            with contextlib.ExitStack() as extra:
                if self.present(cli):
                    extra.enter_context(self.dirs(PROFILE + "/antigravity-cli"))
                old = set()
                for name in SLOTS:
                    path = profile / name
                    if self.present(path):
                        if not continuing or name not in slots or self.read(path, SLOT_LIMIT) != slots[name]:
                            raise BackupError("Google 已有登入文件；未覆盖。请用未登录的新副本。[AGY-BACKUP-EXISTS]")
                        old.add(name)
                if not continuing:
                    if provider_status() != 1:
                        raise BackupError("无法确认没有已登录的 Google 账号，未写入。[AGY-BACKUP-STATUS]")
                    if any(self.present(profile / name) for name in SLOTS):
                        raise BackupError("登录状态在确认后变化，未写入。[AGY-BACKUP-EXISTS]")
                if needs_cli and not self.present(cli):
                    cli.mkdir(exist_ok=False)
                    extra.enter_context(self.dirs(PROFILE + "/antigravity-cli"))
                if not continuing:
                    self.create(pending, receipt)
                created = []
                try:
                    for name, raw in slots.items():
                        if name not in old:
                            self.create(profile / name, raw)
                            created.append(name)
                except BaseException:
                    # Keep the transaction marker if undo itself fails or this
                    # resumes an interrupted restore. A new invocation must not
                    # try native login with only part of a credential set.
                    for name in reversed(created):
                        self.delete_if_exact(profile / name, slots[name])
                    if not continuing:
                        self.delete_if_exact(pending, receipt)
                    raise
                self.delete_if_exact(pending, receipt)
