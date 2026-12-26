"""AI Portable: local, inventory-based reset. Only the shipped BAT can authorize it."""
import base64
import codecs
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tomllib


SCRIPT = "清理缓存.ps1"
LOCKS = (".codex-portable.instance.lock", ".antigravity.instance.lock",
         ".codex-browser.instance.lock")
GROUPS = {"work": ("work",), "plugins": ("home/plugins", "home/.agents/plugins", "extensions/plugins"),
          "skills": ("home/skills", "extensions/skills")}
AUTH = {"data/codex/auth/auth-browser.json","data/codex/auth/auth-account-json.json",
        "data/antigravity/auth/auth-google-antigravity.dat","home/auth.json", "home/auth-browser.json", "home/auth-account-json.json",
        "home/mode", "home/logout-browser.block", "home/logout-account_json.block",
        "home/auth-transition.block", "home/auth-google-antigravity.dat"}
# AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1. Official CLI file slots and the shared
# Code Assist slot are extensionless. No keyring, cookie or JSON inspection.
GOOGLE_MENU = "antigravity/home/menu.json"
GEMINI = "antigravity/home/.gemini/"
# The legacy file may mix MCP and plugin settings. Never parse or split user data on reset.
PERSISTENT_SETTINGS = {GOOGLE_MENU, "home/portable-extensions.toml",
                       "home/portable-extensions.legacy.toml", GEMINI + "config/mcp_config.json"}
AUTH.update(GEMINI + stem + suffix
            for stem in ("antigravity-cli/antigravity-oauth-token", "jetski-standalone-oauth-token")
            for suffix in ("", "-unified", "-unified-session"))
MARK = b"# AI_FACTORY_BASE64:"
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
READONLY = getattr(stat, "FILE_ATTRIBUTE_READONLY", 1)
WORK_GIT_OBJECT = re.compile(r"work/(?:[^/]+/)*\.git/objects/"
                             r"(?:[0-9a-f]{2}/(?:[0-9a-f]{38}|[0-9a-f]{62})|"
                             r"pack/pack-(?:[0-9a-f]{40}|[0-9a-f]{64})\.(?:pack|idx|rev|bitmap|mtimes))")
SYMLINK_TAG = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
MOUNT_POINT_TAG = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
AGY_LOG_PARENT = GEMINI + "antigravity-cli"
AGY_LOG_NAMES = ("cli.log", "cli.log.tmp")
AGY_LOG_ALIASES = {AGY_LOG_PARENT + "/" + leaf for leaf in AGY_LOG_NAMES}
AGY_DATED_LOG = re.compile(r"cli-[0-9]{8}_[0-9]{6}\.log")


class Stop(Exception):
    def __init__(self, message, *, kind=None, relative=None):
        super().__init__(message)
        self.kind = kind
        self.relative = relative


# Never print a traceback or personal path to diagnose a rejected BAT run.
_phase = "ARGS"


def phase(name):
    global _phase
    _phase = name


def stopped(exc):
    error = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    code = str(error) if isinstance(error, int) and error >= 0 else type(exc).__name__
    print(f"CLEANUP_STOPPED stage={_phase} code={code}", flush=True)
    if isinstance(exc, Stop) and exc.kind and exc.relative is not None:
        # Only names assembled by the no-follow inventory are supplied here.
        # Do not print the package root, link targets, or filesystem errors.
        key = exc.relative.casefold()
        scope = next((group for group in GROUPS if in_group(key, (group,))), "package")
        print(f"CLEANUP_BLOCKED_ENTRY kind={exc.kind} scope={scope} path={exc.relative!r}", flush=True)


def alias_of(path, long_name, short_name):
    """Every component must be the real long or 8.3 spelling of the same entry."""
    return (len(path.parts) == len(long_name.parts) == len(short_name.parts)
            and all(a.casefold() in (b.casefold(), c.casefold())
                    for a, b, c in zip(path.parts, long_name.parts, short_name.parts)))


def startup_leaf(root, raw):
    candidate = Path(raw)
    if not re.fullmatch(r"\.codex-cleanup-startup-\d+-\d+-\d+", candidate.name):
        raise Stop("请通过发布包内的清理缓存.bat 执行。")
    if candidate.parent != root:
        # cmd %~dp0 may retain RUNNER~1 while PowerShell expands $PSScriptRoot.
        # Ask Windows about the verified root only, never dereference the input.
        if os.name != "nt" or not alias_of(candidate.parent, *root_spellings(root)):
            raise Stop("启动目录不属于当前便携包。")
    if not status(root / candidate.name)[0]:
        raise Stop("启动目录异常。")
    return candidate.name


def check_name(name):
    if (not name or re.search(r'[<>:"\\|?*\x00-\x1f\x7f]', name)
            or any(not part or part.endswith((" ", ".")) or
                   re.fullmatch(r"(?:con|conin\$|conout\$|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\..*)?", part, re.I)
                   for part in name.split("/"))):
        raise Stop("不安全的路径或设备名。")


def status(path, *, legacy_log_alias=False, hard_log_peer=None, relative=None):
    info = path.lstat()
    directory = stat.S_ISDIR(info.st_mode)
    attrs = getattr(info, "st_file_attributes", 0)
    snapshot = (directory, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
                bool(attrs & READONLY))
    if (legacy_log_alias and stat.S_ISLNK(info.st_mode) and not attrs & 16
            and (os.name != "nt" or getattr(info, "st_reparse_tag", 0) == SYMLINK_TAG)):
        # Match the two verified forms of agy's own legacy dated-log symlink:
        # a relative sibling or the exact absolute path under this profile.
        # Read link metadata only; never resolve, read or follow its target.
        raw = os.readlink(path)
        reference = Path(raw[4:] if os.name == "nt" and raw.startswith("\\\\?\\") else raw)
        if (re.fullmatch(r"cli-[0-9]{8}_[0-9]{6}\.log", reference.name)
                and reference in (Path("log") / reference.name, path.parent / "log" / reference.name)):
            return (*snapshot, raw)
    if hard_log_peer is not None and hard_log_identity(info) is not None:
        return (*snapshot, ("agy-hard-log", hard_log_peer))
    if (attrs & REPARSE or not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1)):
        tag = getattr(info, "st_reparse_tag", 0)
        if stat.S_ISLNK(info.st_mode) or tag == SYMLINK_TAG:
            kind = "SYMLINK"
        elif tag == MOUNT_POINT_TAG:
            kind = "JUNCTION_OR_MOUNT"
        elif attrs & REPARSE:
            kind = "REPARSE_POINT"
        elif not stat.S_ISREG(info.st_mode):
            kind = "SPECIAL_FILE"
        else:
            kind = "HARD_LINK" if info.st_nlink > 1 else "UNKNOWN_LINK_COUNT"
        raise Stop("检测到链接、联接点、硬链接或特殊文件；未继续清理。",
                   kind=kind, relative=relative)
    return snapshot


def is_legacy_log_snapshot(item):
    return len(item) == 8 and isinstance(item[7], str)


def hard_log_identity(info):
    # Exactly two existing regular names on the same volume. Never read data
    # or try to locate unrecognized links, including anything outside the package.
    attrs = getattr(info, "st_file_attributes", 0)
    if (stat.S_ISREG(info.st_mode) and info.st_nlink == 2
            and not attrs & (REPARSE | READONLY) and info.st_ino):
        return info.st_dev, info.st_ino
    return None


def hard_log_peer(item):
    return item[7][1] if len(item) == 8 and isinstance(item[7], tuple) else None


def hard_log_pairs(cli, prefix, verify):
    # Called only from the already pinned, exact Google CLI directory.
    aliases = {}
    for leaf in AGY_LOG_NAMES:
        try:
            identity = hard_log_identity((cli / leaf).lstat())
        except FileNotFoundError:
            continue
        if identity is not None:
            aliases.setdefault(identity, []).append(leaf)
    if not aliases:
        return {}
    log = cli / "log"
    try:
        directory = status(log)
    except FileNotFoundError:
        return {}
    if not directory[0]:
        return {}
    result = {}
    with pinned(log, directory), os.scandir(log) as items:
        for entry in items:
            if not AGY_DATED_LOG.fullmatch(entry.name):
                continue
            # Windows DirEntry.stat may report a dummy link count; lstat is needed.
            key = hard_log_identity(Path(entry.path).lstat())
            candidates = aliases.get(key, ())
            if len(candidates) != 1:
                continue
            alias, dated = prefix + candidates[0], prefix + "log/" + entry.name
            if alias.casefold() in verify or dated.casefold() in verify:
                continue
            result[alias], result[dated] = dated, alias
    return result


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_manifest(root, expected):
    path = root / SCRIPT
    status(path)
    data = path.read_bytes()
    if data.count(MARK) != 1:
        raise Stop("发布包还原清单缺失。")
    raw = base64.b64decode(data.split(MARK)[1].strip(), validate=True)
    if digest(raw) != expected:
        raise Stop("发布包还原清单校验失败。")
    files = json.loads(raw)
    if not {"tool/portable-reset.py", "tool/python/python.exe", "env.ps1", "run-ai.ps1",
            "run-codex.ps1", "run-antigravity.ps1", "清理缓存.bat",
            "Version_History/AI_API_Get_Models_Cherry_Rules.bat"} <= files.keys():
        raise Stop("不是完整的 AI Portable 还原清单。")
    if len({n.casefold() for n in files}) != len(files):
        raise Stop("重复的清单路径。")
    for name, record in files.items():
        check_name(name)
        if (len(record) not in (2, 3) or type(record[0]) is not int or record[0] < 0 or
                not re.fullmatch("[0-9a-f]{64}", record[1]) or name.casefold() in (AUTH | PERSISTENT_SETTINGS)):
            raise Stop("还原清单格式有误。")
        if len(record) == 3:
            original = base64.b64decode(record[2], validate=True)
            if len(original) != record[0] or digest(original) != record[1]:
                raise Stop("还原内容校验失败。")
            record[2] = original
    return files


if os.name == "nt":
    import ctypes as C
    from ctypes import wintypes as W

    kernel = C.WinDLL("kernel32", use_last_error=True)
    open_handle = kernel.CreateFileW
    open_handle.argtypes = (W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE)
    open_handle.restype = W.HANDLE
    kernel.CloseHandle.argtypes = (W.HANDLE,)
    kernel.GetFileInformationByHandle.argtypes = (W.HANDLE, W.LPVOID)
    kernel.GetFileInformationByHandleEx.argtypes = (W.HANDLE, C.c_int, W.LPVOID, W.DWORD)
    kernel.SetFileInformationByHandle.argtypes = (W.HANDLE, C.c_int, W.LPVOID, W.DWORD)

    def root_spellings(root):
        paths = []
        for api in (kernel.GetLongPathNameW, kernel.GetShortPathNameW):
            api.argtypes = (W.LPCWSTR, W.LPWSTR, W.DWORD)
            api.restype = W.DWORD
            buf = C.create_unicode_buffer(32768)
            if not 0 < api(str(root), buf, len(buf)) < len(buf):
                raise C.WinError(C.get_last_error())
            paths.append(Path(buf.value))
        return paths

    def file_index(handle, fields):
        # CPython 3.12+ reports the full FILE_ID_128 (including ReFS). Only
        # use the older index when the filesystem has no extended FileIdInfo.
        info = (C.c_uint64 * 3)()
        if kernel.GetFileInformationByHandleEx(handle, 18, C.byref(info), C.sizeof(info)):
            index = (info[2] << 64) | info[1]
            if index:
                return index
        elif C.get_last_error() not in (1, 50, 87):
            raise C.WinError(C.get_last_error())
        return (fields[11] << 32) | fields[12]

    def dispose(handle, *, readonly_git_object=False):
        if readonly_git_object:
            # FileDispositionInfoEx on the same approved handle; do not
            # clear the read-only attribute or traverse a different pathname.
            flags = W.DWORD(0x01 | 0x10)  # DELETE | IGNORE_READONLY_ATTRIBUTE
            if not kernel.SetFileInformationByHandle(handle, 21, C.byref(flags), C.sizeof(flags)):
                raise C.WinError(C.get_last_error())
            return
        # FileDispositionInfo: remove exactly the object we checked, not a new path.
        flag = W.BOOLEAN(1)  # FILE_DISPOSITION_INFO uses a single byte, not BOOL.
        if not kernel.SetFileInformationByHandle(handle, 4, C.byref(flag), C.sizeof(flag)):
            raise C.WinError(C.get_last_error())

    @contextlib.contextmanager
    def win_handle(path, kind, old=None, create=False):
        directory = kind in ("dir", "preflight-rmdir")
        inspect = kind == "verify"
        lock = kind == "lock"
        log_alias = kind == "legacy-log-alias"
        hard_log = kind in ("legacy-hard-log", "legacy-hard-log-peer")
        git_object = kind == "readonly-git-object"
        # Deny rename/delete sharing. Open the link itself; never follow a junction.
        # A brand new exclusive lock is temporary from CreateFileW onward.
        # Never flag a pre-existing lock, even on preview, failure or cancellation.
        if create and not lock:
            raise Stop("临时锁类型异常。")
        flags = 0x00200000 | 0x02000000 | (0x04000000 if create else 0)
        hard_peer = kind == "legacy-hard-log-peer"
        delete_access = kind == "preflight-rmdir" or not directory and not (inspect or hard_peer)
        access = 0x80 | (0x10000 if delete_access else 0) | (0x100 if git_object else 0)
        # The alias handle denies delete sharing. The peer metadata handle
        # must tolerate that ALREADY OPEN DELETE access on the same inode.
        share = 0 if lock else 3 if directory else 5 if hard_peer else 1
        handle = open_handle(str(path), access,
                             share, None,
                             1 if create else 3, flags, None)
        if handle == W.HANDLE(-1).value:
            raise C.WinError(C.get_last_error())
        try:
            # BY_HANDLE_FILE_INFORMATION is 13 DWORDs, including the 64-bit NTFS ID.
            fields = (W.DWORD * 13)()
            if (not kernel.GetFileInformationByHandle(handle, C.byref(fields))
                    or bool(fields[0] & REPARSE) != log_alias or bool(fields[0] & 16) != directory
                    or not directory and (fields[10] != (2 if hard_log else 1)
                                          or (not (inspect or git_object) and fields[0] & READONLY))
                    or old and (not old[2] or file_index(handle, fields) != old[2]
                                or bool(fields[0] & READONLY) != old[6])
                    or lock and (fields[8] or fields[9])):
                raise Stop("文件已变化、只读、被链接或锁异常。")
            if log_alias:
                tag = (W.DWORD * 2)()
                if (not kernel.GetFileInformationByHandleEx(handle, 9, C.byref(tag), C.sizeof(tag))
                        or tag[1] != SYMLINK_TAG):
                    raise Stop("旧日志链接类型已变化，未清理。")
            yield handle
        finally:
            kernel.CloseHandle(handle)


@contextlib.contextmanager
def package_locks(root):
    """Hold the same three exclusive locks used by both launchers and the browser."""
    with contextlib.ExitStack() as stack:
        stale = {}
        for name, label in zip(LOCKS, ("LOCK_CODEX", "LOCK_GOOGLE", "LOCK_BROWSER")):
            phase(label)
            path = root / name
            try:
                old = status(path)
            except FileNotFoundError:
                old = None
            if old and (old[0] or old[3]):
                raise Stop("状态锁异常，未删除。")
            if os.name == "nt":
                handle = stack.enter_context(win_handle(path, "lock", old, old is None))
            else:
                import fcntl
                handle = stack.enter_context(path.open("r+b" if old else "x+b"))
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if not old:
                    stack.callback(path.unlink)
            if old:
                stale[path] = handle
        yield stale


@contextlib.contextmanager
def pinned(path, old):
    if status(path)[:3] != old[:3]:
        raise Stop("目录身份已改变。")
    if os.name == "nt":
        with win_handle(path, "dir", old):
            yield
    else:
        yield


def in_group(key, preserve):
    return any(key == prefix or key.startswith(prefix + "/")
               for group in preserve for prefix in GROUPS[group])


def protected(key, preserve):
    if key == "home/.agy-google-restore.pending":
        raise Stop("Google 登录还原尚未完成，请先完成还原；未清理。")
    if key in AUTH or key in PERSISTENT_SETTINGS or key.startswith(("extensions/mcp/", "data/")) or key.endswith(".ps1") or in_group(key, preserve):
        return True
    if key.startswith("home/auth.json.invalid-transition-"):
        raise Stop("有待恢复的登录切换，请先通过启动器恢复。")
    parent, _, leaf = key.rpartition("/")
    if ((parent in ("home", GEMINI[:-1], GEMINI + "antigravity-cli")
         and re.search(r"(^|[-_.])(auth|oauth|credentials?|token|creds)([-_.]|$)", leaf))
            or (key.startswith("antigravity/") and "-oauth-token" in leaf)):
        raise Stop("发现未识别的登录文件，未清理；请先核对登录版本。")
    return False


# Same candidate and format rules as login-json.ps1:Get-LoginCredentialFiles
# and Get-CredentialEntriesFromJson. Keep the original multi-account input,
# not its generated reports. Only field names survive schema recognition.
TOKEN_KEYS = {"access_token", "accesstoken", "id_token", "idtoken", "id_token_synthetic",
              "session_token", "sessiontoken", "refresh_token", "refreshtoken"}
JSON_STR = re.compile(rb'"(?:[^"\\\x00-\x1f]++|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"(\s*:)?')


def import_source(root, name, snapshot):
    key = name.casefold()
    if (not re.fullmatch(r"login_json/[^/]+\.json", key) or
            key in ("login_json/login_json_report.json", "login_json/login_json_report.cache.json")):
        return False
    if not snapshot[name][3]:
        return False
    if snapshot[name][3] > 16 * 1024 * 1024:
        raise Stop("账号导入文件过大，无法识别，清理已取消。")
    with parents(root, name, snapshot):
        path = root / name
        unchanged(path, snapshot[name])
        check = win_handle(path, "verify", snapshot[name]) if os.name == "nt" else contextlib.nullcontext()
        with check:
            raw = path.read_bytes()

    def keys(items):
        result = {k.casefold(): v for k, v in items}
        if len(result) != len(items):
            raise Stop("账号导入文件有重复字段，清理已取消。")
        return result
    try:
        # The Windows importer uses BOM detection. Decoding a declared
        # UTF-16/32 export for the existing byte masker does not rewrite it.
        if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            raw = raw.decode("utf-32").encode("utf-8")
        elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            raw = raw.decode("utf-16").encode("utf-8")
        masked = JSON_STR.sub(lambda m: m[0] if m[1] else b'""' if m[0] == b'""' else b'"*"', raw)
        data = json.loads(masked.decode("utf-8-sig"), object_pairs_hook=keys)
    except (ValueError, RecursionError):
        raise Stop("账号导入文件格式不明，清理已取消。") from None

    def matches(obj):
        return isinstance(obj, dict) and any(obj.get(k) == "*" for k in TOKEN_KEYS)

    items = data if isinstance(data, list) else [data]
    if isinstance(data, dict):
        accounts = data.get("accounts")
        if isinstance(accounts, (dict, list)):
            items.extend(accounts.values() if isinstance(accounts, dict) else accounts)
    for item in items:
        if matches(item):
            return True
        if isinstance(item, dict):
            inner = item.get("credentials")
            if any(matches(x) for x in (inner if isinstance(inner, list) else [inner])):
                return True

    def ambiguous(obj):
        if isinstance(obj, dict):
            return any(re.search(r"token|credential|secret|accounts?|auth|api_?key", k)
                       or ambiguous(v) for k, v in obj.items())
        return isinstance(obj, list) and any(ambiguous(v) for v in obj)
    if not isinstance(data, (dict, list)) or ambiguous(data):
        raise Stop("无法确认导入文件是否含凭证，清理已取消。")
    return False


def walk(root, startup, verify, preserve):
    snapshot = {}
    folded = set()

    def visit(parent, prefix, hard_pairs):
        if prefix.casefold() == AGY_LOG_PARENT + "/":
            hard_pairs = hard_log_pairs(parent, prefix, verify)
        with os.scandir(parent) as it:
            for entry in it:
                name = prefix + entry.name
                if not prefix and (name in LOCKS or name == startup):
                    continue
                check_name(name)
                key = name.casefold()
                if key in folded or key in LOCKS:
                    raise Stop("大小写冲突或状态锁名称异常。")
                folded.add(key)
                path = parent / entry.name
                item = snapshot[name] = status(
                    path, legacy_log_alias=key in AGY_LOG_ALIASES and key not in verify,
                    hard_log_peer=hard_pairs.get(name), relative=name)
                if item[0]:
                    # A retained group cannot enter the mutation plan. Validate
                    # its root, but do not inspect user-managed contents.
                    if in_group(key, preserve):
                        continue
                    with pinned(path, item):
                        visit(path, name + "/", hard_pairs)
                elif key in verify:
                    check = win_handle(path, "verify", item) if os.name == "nt" else contextlib.nullcontext()
                    with check:
                        verify[key] = sha_file(path)
    visit(root, "", {})
    return snapshot


def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def workspace_state_bytes(root, actual, snapshot):
    item = snapshot[actual]
    if item[0] or item[3] > 65536:
        raise Stop("工作区配置不可核验，未清理。")
    with parents(root, actual, snapshot):
        path = root / actual
        unchanged(path, item)
        lease = win_handle(path, "verify", item) if os.name == "nt" else contextlib.nullcontext()
        with lease:
            raw = path.read_bytes()
        unchanged(path, item)
    return raw


def workspace_directory(workspace, names, snapshot, *, allow_blank):
    try:
        if (type(workspace) is not str or len(workspace) > 512 or
                workspace != workspace.strip() or not workspace.isprintable() or
                workspace.startswith(("/", "\\")) or (not allow_blank and not workspace)):
            raise ValueError("invalid workspace")
        parts = workspace.replace("\\", "/").split("/")
        if ".." in parts:
            raise ValueError("parent traversal")
        relative = "/".join(p for p in parts if p not in ("", "."))
        if not relative:
            return None
        wanted = "work/" + relative
        check_name(wanted)
    except (ValueError, TypeError):
        raise Stop("配置的工作区无效。请在启动器或配置文件中修正；未清理。") from None
    # The pinned, no-follow inventory establishes the exact existing
    # directory; do not resolve links or manufacture absent work.
    actual = names.get(wanted.casefold())
    if actual is None or not snapshot[actual][0]:
        raise Stop("配置的工作区已不存在。请先重新选择工作区；未清理。")
    return actual


def configured_workspaces(root, files, snapshot, names):
    """Keep empty the exact installed directories named by persistent config."""
    result = set()
    for provider in ("codex", "antigravity"):
        key = f"config/{provider}.toml"
        actual = names.get(key)
        if actual:
            raw = workspace_state_bytes(root, actual, snapshot)
        elif key in files:
            record = files[key]
            if len(record) != 3:
                raise Stop("缺失工作区配置且无发布恢复文件。")
            raw = record[2]
        else:
            continue  # Older factory layout without R3 profiles.
        try:
            workspace = tomllib.loads(raw.decode("utf-8-sig"))["start"]["workspace"]
        except (ValueError, TypeError, KeyError):
            raise Stop("配置的工作区无效。请在启动器或配置文件中修正；未清理。") from None
        target = workspace_directory(workspace, names, snapshot, allow_blank=True)
        if target:
            result.add(target)

    # The Google quick start falls back to G's saved workspace when TOML
    # leaves workspace empty. The G and explicit CLI menus also continue to
    # use this saved path when TOML overrides the quick-start path. Retain
    # both exact valid directory chains, never their contents or a broader
    # workspace. No native login data is read and the original menu is
    # preserved byte-for-byte even when work is not selected for cleanup.
    saved = names.get(GOOGLE_MENU)
    if saved:
        def unique_fields(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError("duplicate preference field")
            return result
        raw = workspace_state_bytes(root, saved, snapshot)
        try:
            menu = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields)
            if type(menu) is not dict:
                raise ValueError("invalid preference object")
            workspace = menu.get("workspace", ".")
        except (ValueError, TypeError, RecursionError):
            raise Stop("Google 保存的菜单设置无法核验，请先从 G 修复；未清理。") from None
        target = workspace_directory(workspace, names, snapshot, allow_blank=False)
        if target:
            result.add(target)
    return result


def plan(root, files, preserve, startup):
    verify = {n.casefold(): None for n in files
              if n.casefold() != "config/api.env" and not n.casefold().endswith(".ps1") and not in_group(n.casefold(), preserve)}
    snapshot = walk(root, startup, verify, preserve)
    required_dirs = set()
    restore = []
    remove = []
    names = {n.casefold(): n for n in snapshot}
    if "home/auth-transition.block" in names:
        raise Stop("有待恢复的登录切换，请先通过启动器恢复。")

    def keep_parents(name):
        while "/" in name:
            name = name.rsplit("/", 1)[0]
            required_dirs.add(name.casefold())

    if "work" not in preserve:
        for name in configured_workspaces(root, files, snapshot, names):
            required_dirs.add(name.casefold())
            keep_parents(name)

    for name, record in files.items():
        key = name.casefold()
        if in_group(key, preserve):
            continue
        keep_parents(name)
        actual = names.get(key)
        item = snapshot.get(actual)
        if item and item[0]:
            raise Stop("发布文件被同名目录占用：" + name)
        if item and key in {"config/api.env", "config/codex.toml", "config/antigravity.toml", "config/network.toml"}:
            continue  # User-owned settings survive cache cleanup.
        if key.endswith(".ps1"):
            if not actual:
                raise Stop("缺失发布脚本，请重新解压：" + name)
            continue
        if item and item[3] == record[0] and verify[key] == record[1]:
            continue
        if len(record) != 3:
            raise Stop("缺失或改动了无法离线重建的发布文件，请重新解压：" + name)
        restore.append((actual or name, name))

    shipped = {n.casefold() for n in files} | {SCRIPT.casefold()}
    for name, item in snapshot.items():
        key = name.casefold()
        if item[0]:
            if key in AUTH:
                raise Stop("登录文件被目录占用。")
            if key in PERSISTENT_SETTINGS:
                raise Stop("长期设置文件被目录占用，未清理。")
            if in_group(key, preserve):
                required_dirs.add(key)
                keep_parents(name)
        elif key in shipped or protected(key, preserve) or import_source(root, name, snapshot):
            keep_parents(name)
        elif key in required_dirs:
            raise Stop("发布目录被同名文件占用。")
        else:
            remove.append(name)
    dirs = [name for name, item in snapshot.items() if item[0] and name.casefold() not in required_dirs]
    return (snapshot, sorted(restore), sorted(remove), sorted(dirs, key=lambda p: (-p.count("/"), p)))


@contextlib.contextmanager
def parents(root, name, snapshot, create=False):
    with contextlib.ExitStack() as stack:
        parts = name.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            parent = "/".join(parts[:i])
            path = root / parent
            if parent not in snapshot:
                if not create:
                    raise Stop("父目录发生变化。")
                path.mkdir()
                snapshot[parent] = status(path)
            stack.enter_context(pinned(path, snapshot[parent]))
        yield


def unchanged(path, old):
    try:
        current = status(path, legacy_log_alias=old is not None and is_legacy_log_snapshot(old),
                         hard_log_peer=hard_log_peer(old) if old is not None else None)
    except FileNotFoundError:
        current = None
    if old != current:
        raise Stop("文件在确认后改变，已停止。")


def apply_plan(root, files, approved):
    snapshot, restore, remove, dirs = approved
    # Only paths in the confirmed removal plan can qualify. Retained work,
    # ordinary read-only files, shipped files and credential slots never do.
    read_only_git = {name for name in remove if snapshot[name][6] and WORK_GIT_OBJECT.fullmatch(name.casefold())}

    def removal_kind(name):
        if name in read_only_git:
            return "readonly-git-object"
        old = snapshot[name]
        if hard_log_peer(old):
            return "legacy-hard-log"
        return "legacy-log-alias" if is_legacy_log_snapshot(old) else "file"

    def remove_file(name):
        with parents(root, name, snapshot):
            path = root / name
            unchanged(path, snapshot[name])
            if os.name == "nt":
                with win_handle(path, removal_kind(name), snapshot[name]) as handle:
                    dispose(handle, readonly_git_object=name in read_only_git)
            else:
                path.unlink()

    remove_set = set(remove)
    log_aliases = {}
    for name, item in snapshot.items():
        peer = hard_log_peer(item)
        if name.casefold() not in AGY_LOG_ALIASES or peer is None:
            continue
        mate = snapshot.get(peer)
        if (mate is None or hard_log_peer(mate) != name or item[:7] != mate[:7]
                or not {name, peer} <= remove_set):
            raise Stop("Google 日志的两个文件名未能配对，未清理。")
        log_aliases[name] = peer
    if {name for name, item in snapshot.items() if hard_log_peer(item)} != (
            set(log_aliases) | set(log_aliases.values())):
        raise Stop("Google 日志文件状态有变化，未清理。")

    if os.name == "nt":
        # Preflight all affected files (read-only/busy/access denied) before the
        # first mutation. No recursive deletion and no forced unlocks.
        for name in remove + [n for n, _ in restore if n in snapshot]:
            old = snapshot[name]
            if is_legacy_log_snapshot(old):
                with parents(root, name, snapshot):
                    unchanged(root / name, old)
                    with win_handle(root / name, "legacy-log-alias", old):
                        pass
            else:
                with parents(root, name, snapshot):
                    unchanged(root / name, old)
                    with win_handle(root / name, removal_kind(name), old):
                        pass
        # An open directory may allow inspection while refusing deletion.
        # Check that before clearing any earlier cache file.
        for name in dirs:
            try:
                with parents(root, name, snapshot):
                    unchanged(root / name, snapshot[name])
                    with win_handle(root / name, "preflight-rmdir", snapshot[name]):
                        pass
            except OSError as exc:
                if getattr(exc, "winerror", None) in (5, 32, 33):
                    raise Stop("清理目录被占用或没有删除权限，尚未修改任何文件。") from None
                raise
    # Commit only after RESET and all normal preflight checks. First detach
    # the redundant name. Even if the process is interrupted here, the dated
    # name still owns the data. From then on the dated file must be ordinary
    # and enters exactly the same verified cleanup as any other ordinary log.
    for name, peer in sorted(log_aliases.items()):
        path, dated = root / name, root / peer
        old, mate = snapshot[name], snapshot[peer]
        with parents(root, name, snapshot), parents(root, peer, snapshot):
            unchanged(path, old)
            unchanged(dated, mate)
            if os.name == "nt":
                with win_handle(path, "legacy-hard-log", old) as handle:
                    with win_handle(dated, "legacy-hard-log-peer", mate):
                        dispose(handle)
            else:
                path.unlink()
            actual = status(dated)
            if actual[:5] != mate[:5] or actual[6] != mate[6]:
                raise Stop("Google 日期日志身份已变化，未继续清理。")
            snapshot[peer] = actual

    # If this filesystem cannot handle the extended disposal operation, fail
    # before touching ordinary temp/logs and package restorations.
    for name in sorted(read_only_git):
        remove_file(name)
    for name, source in restore:
        path = root / name
        with parents(root, name, snapshot, create=True):
            unchanged(path, snapshot.get(name))
            tmp = path.with_name(".portable-restore-" + os.urandom(16).hex())
            with tmp.open("xb") as stream:
                try:
                    stream.write(files[source][2])
                    stream.flush()
                    os.fsync(stream.fileno())
                except BaseException:
                    stream.close()
                    tmp.unlink()
                    raise
            try:
                if sha_file(tmp) != files[source][1]:
                    raise Stop("还原副本校验失败。")
                unchanged(path, snapshot.get(name))
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
    for name in remove:
        if name not in read_only_git and name not in log_aliases:
            remove_file(name)
    for name in dirs:
        with parents(root, name, snapshot):
            path = root / name
            if status(path)[:3] != snapshot[name][:3]:
                raise Stop("目录在确认后改变，已停止。")
            path.rmdir()


def choose(text):
    while True:
        answer = input(text + "：还原为发布状态？[y/N] ").strip().casefold()
        # Match the launcher's IME shortcuts for choosing a preview only.
        # The separate destructive RESET confirmation still requires ASCII.
        if answer in ("y", "yes", "ｙ"):
            return True
        if answer in ("n", "no", "ｎ", ""):
            return False
        print("请输入 Y 或 N（也接受全角），回车保留。")


def run(root, expected, options, startup=""):
    preview = "--preview" in options
    if not preview and ("--decline" in options or not sys.stdin.isatty() or not sys.stdout.isatty()):
        print("CLEANUP_CANCELLED 需要在本机终端确认，未清理。")
        return 0
    phase("ROOT_PIN")
    with pinned(root, status(root)), package_locks(root) as stale:
        phase("MANIFEST")
        files = load_manifest(root, expected)
        phase("MENU")
        selected = {group for group in GROUPS if "--" + group in options}
        kept = {group for group in GROUPS if "--keep-" + group in options}
        if selected & kept:
            raise Stop("同一项目不能同时选择保留和还原，选项冲突。")
        if "--menu" in options and not preview:
            labels = {"work": "工作区 work", "plugins": "插件 plugins", "skills": "技能 skills"}
            undecided = [group for group in GROUPS if group not in selected and group not in kept]
            if undecided:
                print("仅询问未指定的项目，默认保留。选择 Y 会清除该项自定义内容，并还原内置文件。")
                selected.update(group for group in undecided if choose(labels[group]))
        preserve = GROUPS.keys() - selected
        phase("INVENTORY")
        approved = plan(root, files, preserve, startup)
        phase("PREVIEW")
        print("CLEANUP_PREVIEW", flush=True)
        print("保留所有 .ps1、现存 AI 登录凭证、有效格式的账号导入原件、Google 长期菜单设置及两家用户 MCP 配置。")
        for group in GROUPS:
            print(group, "还原" if group in selected else "保留")
        _, restore, remove, dirs = approved
        for action, names in (("还原", [n for n, _ in restore]), ("删除", remove),
                              ("删除空目录", dirs), ("清除空闲锁", [p.name for p in stale])):
            for name in names:
                print(action, repr(name))
        total = len(restore) + len(remove) + len(dirs) + len(stale)
        print(f"共 {total} 项变更。还原 {len(restore)} 个文件，删除 {len(remove)} 个文件、"
              f"{len(dirs)} 个空目录和 {len(stale)} 个空闲锁。不会清理包外文件。")
        if remove or restore:
            affected = [n.casefold() for n in remove] + [n.casefold() for n, _ in restore]
            for group, label in (("work", "工作区"), ("plugins", "插件"), ("skills", "技能")):
                count = sum(in_group(key, {group}) for key in affected)
                if count:
                    print(f"{label}中将删除或还原 {count} 个文件。")
        if preview:
            return 0
        if total:
            print("请核对上方明细。删除和覆盖无法撤销，清除会话或网站数据后可能需要重新登录。")
            if input("输入 RESET 确认还原；直接回车取消：").strip() != "RESET":
                print("CLEANUP_CANCELLED 未清理。")
                return 0
            phase("RECHECK")
            if plan(root, files, preserve, startup) != approved:
                raise Stop("预览后文件已变化，请重新确认。")
            phase("RESET")
            apply_plan(root, files, approved)
            phase("VERIFY")
            if any(plan(root, files, preserve, startup)[1:]):
                raise Stop("还原后仍有差异，未完成。")
            for path, handle in stale.items():
                if os.name == "nt":
                    dispose(handle)
                else:
                    path.unlink()
    print("CLEANUP_RESET_OK 已依选择还原。")
    return 0


def main():
    if len(sys.argv) < 2 or not re.fullmatch("[0-9a-f]{64}", sys.argv[1]):
        raise Stop("请使用发布包的清理缓存.bat。")
    opts = set(sys.argv[2:])
    group_options = {"--" + prefix + group for group in GROUPS for prefix in ("", "keep-")}
    if opts - (group_options | {"--menu", "--preview", "--decline"}):
        raise Stop("无法识别的选项。")
    phase("ROOT")
    root = Path(__file__).absolute().parent.parent
    for part in [*reversed(root.parents), root, root / "tool", Path(__file__).absolute()]:
        status(part)
    phase("STARTUP")
    startup = startup_leaf(root, os.environ.get("_CODEX_CLEANUP_STARTUP", ""))
    return run(root, sys.argv[1], opts, startup)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError) as exc:
        stopped(exc)
        print("CLEANUP_STOPPED 操作中断，请重新预览。")
    except Stop as exc:
        stopped(exc)
        print(exc)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError) as exc:
        stopped(exc)
        print("请关闭正在运行的程序，检查发布包及文件权限后重新预览。")
    sys.exit(2)
