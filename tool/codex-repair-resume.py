"""Explicit, single-conversation index recovery for this Windows portable package."""
import argparse
from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import msvcrt
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
import stat
import sys
import uuid


ROOT = Path(os.path.abspath(__file__)).parents[1]
SQLITE = ROOT / "sqlite"
BACKUPS = SQLITE / "resume-repair-backups"
LIMIT = 24 * 1024 * 1024


class Refused(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Refused(reason)


def ordinary(path, folder=False, missing=False):
    path = Path(path)
    require(path == ROOT or path.is_relative_to(ROOT), "路径不是此便携目录的成员。")
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if missing and item == path:
                return False
            raise Refused("修复所需目录或文件不存在。") from None
        require(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "不支持联接或符号链接上的索引修复。")
        if item != path or folder:
            require(stat.S_ISDIR(info.st_mode), "修复所需路径不是普通目录。")
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "修复所需文件不是普通单链接文件。")
    return True


@contextmanager
def own_handle(path, access, mode, *, share=0):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    require(not path.is_symlink(), "锁路径不是普通文件。")
    handle = kernel.CreateFileW(str(path), access, share, None, mode, 0x80, None)
    require(handle not in (None, ctypes.c_void_p(-1).value),
            "索引或便携包正在使用，请退出 Codex 再试。")
    try:
        yield handle
    finally:
        if handle is not None:
            kernel.CloseHandle(handle)


@contextmanager
def locked_live(live):
    """Permit atomic replacement while preventing an ordinary concurrent writer."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    ordinary(live)
    handle = kernel.CreateFileW(str(live), 0x80000000, 4, None, 3, 0x80, None)
    require(handle not in (None, ctypes.c_void_p(-1).value), "无法单独锁定当前索引，已停止。")
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(fd, "rb") as body:
        yield body


def uuid_text(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value),
            "请输入完整的会话或修复 ID。")
    return str(uuid.UUID(value))


def no_sidecars(live):
    for suffix in ("-wal", "-shm", "-journal"):
        require(not ordinary(live.with_name(live.name + suffix), missing=True),
                "索引仍有日志文件；请彻底退出 Codex 后重试。没有清除任何数据库文件。")


def state_file():
    ordinary(SQLITE, folder=True)
    files = [item for item in SQLITE.glob("state_*.sqlite")
             if re.fullmatch(r"state_[0-9]+\.sqlite", item.name)]
    require(len(files) == 1, "无法唯一确定便携 Codex 的 state 索引；未修改文件。")
    live = files[0]
    ordinary(live)
    require(0 < live.stat().st_size <= LIMIT, "索引为空或超过此恢复方式的安全限额。")
    no_sidecars(live)
    return live


def ro(path):
    ordinary(path)
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=4)


def sha(path):
    ordinary(path)
    with path.open("rb") as body:
        return hashlib.file_digest(body, "sha256").hexdigest()


def digest_ok(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def copy_fsynced(source, target):
    ordinary(source)
    require(not ordinary(target, missing=True), "恢复目标已经存在。")
    with source.open("rb") as inp, target.open("xb") as out:
        shutil.copyfileobj(inp, out)
        out.flush()
        os.fsync(out.fileno())


def snapshots(db):
    schema = tuple(db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"))
    rows = {}
    for kind, name, _, _ in schema:
        if kind == "table":
            identifier = '"' + name.replace('"', '""') + '"'
            rows[name] = sorted(db.execute("SELECT * FROM " + identifier).fetchall(), key=repr)
    pragmas = tuple(db.execute("PRAGMA user_version")) + tuple(db.execute("PRAGMA application_id"))
    return (schema, pragmas), rows


def split_index(original, session):
    db = ro(original)
    try:
        cols = {name: i for i, name, *_ in db.execute("PRAGMA table_info(threads)")}
        require({"id", "rollout_path", "name", "is_pinned", "cwd"} <= cols.keys(),
                "索引结构不是已验证的 Codex 格式。")
        row = db.execute("SELECT rollout_path FROM threads WHERE id=?", (session,)).fetchone()
    finally:
        db.close()
    require(row and isinstance(row[0], str), "索引中没有该会话。")
    former = PureWindowsPath(row[0].removeprefix("\\\\?\\"))
    parts = former.parts
    require(former.is_absolute() and re.fullmatch(r"[A-Za-z]:\\", former.anchor)
            and len(parts) >= 7 and tuple(p.casefold() for p in parts[-6:-4]) == ("home", "sessions")
            and all(re.fullmatch(r"[0-9]{4}" if i == 0 else r"[0-9]{2}", p)
                    for i, p in enumerate(parts[-4:-1]))
            and re.fullmatch(r"rollout-[0-9T-]+-[a-fA-F0-9-]{36}\.jsonl", parts[-1])
            and parts[-1].lower().endswith(session + ".jsonl"), "未找到可唯一对应的包内会话记录。")
    target = ROOT.joinpath(*parts[-6:])
    ordinary(target)
    require(former != PureWindowsPath(target), "索引已经指向当前目录，不需要修复。")
    with target.open("rb") as log:
        first = log.readline(262145)
    require(1 <= len(first) <= 262144 and first.endswith(b"\n"), "会话元数据不能安全确认。")
    meta = json.loads(first)
    require(isinstance(meta, dict) and meta.get("type") == "session_meta"
            and isinstance(meta.get("payload"), dict) and meta["payload"].get("id") == session,
            "会话记录 ID 不匹配。")
    return row[0], target, cols


def copied_diff(original, repaired, session, former, target, cols):
    with closing(ro(original)) as src, closing(ro(repaired)) as dst:
        before, rows = snapshots(src)
        after, changed = snapshots(dst)
        selected = [row for row in rows["threads"] if row[cols["id"]] == session]
        require(len(selected) == 1 and selected[0][cols["rollout_path"]] == former, "原始索引不匹配。")
        replacement = list(selected[0])
        replacement[cols["rollout_path"]] = str(target)
        correct_rows = sorted([row for row in rows["threads"] if row[cols["id"]] != session] +
                              [tuple(replacement)], key=repr)
        require(before == after and changed == {**rows, "threads": correct_rows} and
                dst.execute("PRAGMA quick_check").fetchone() == ("ok",), "修复副本包含额外变化，未启用。")


def make_copy(original, repaired, session, former, target):
    require(not ordinary(repaired, missing=True), "修复副本已经存在。")
    with closing(ro(original)) as src, closing(sqlite3.connect(repaired, timeout=4)) as dst:
        src.backup(dst)

        def write_policy(action, table, column, db, origin):
            if action in (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_TRANSACTION) and not origin:
                return sqlite3.SQLITE_OK
            if (action, table, column, db, origin) == (sqlite3.SQLITE_UPDATE, "threads", "rollout_path", "main", None):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        dst.set_authorizer(write_policy)
        try:
            count = dst.execute("UPDATE threads SET rollout_path=? WHERE id=? AND rollout_path=?",
                                (str(target), session, former)).rowcount
            require(count == 1, "未能限定为修改一笔会话索引。")
            dst.commit()
        finally:
            dst.set_authorizer(None)
        require(dst.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",), "副本无法安全封存。")
    no_sidecars(repaired)


def preview(live, session):
    if not ordinary(BACKUPS, folder=True, missing=True):
        BACKUPS.mkdir()
    plan_id = str(uuid.uuid4())
    area = BACKUPS / plan_id
    require(not ordinary(area, folder=True, missing=True), "修复编号已存在。")
    scratch = BACKUPS / ("." + plan_id + ".preview")
    require(not ordinary(scratch, folder=True, missing=True), "预览位置已存在。")
    scratch.mkdir()
    try:
        original, repaired = scratch / "original.sqlite", scratch / "repaired.sqlite"
        with locked_live(live) as body:
            no_sidecars(live)
            with original.open("xb") as out:
                shutil.copyfileobj(body, out)
                out.flush()
                os.fsync(out.fileno())
        former, target, cols = split_index(original, session)
        make_copy(original, repaired, session, former, target)
        copied_diff(original, repaired, session, former, target, cols)
        plan = {"format": 1, "session": session, "database": live.name,
                "original_sha256": sha(original), "repaired_sha256": sha(repaired)}
        with (scratch / "plan.json").open("x", encoding="utf-8") as stream:
            json.dump(plan, stream, sort_keys=True, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        scratch.rename(area)
    finally:
        if scratch.exists():
            shutil.rmtree(scratch)
    print(f"预览通过，只修复一笔会话索引。当前数据库未改变。修复 ID：{plan_id}")
    print(f"要启用：启动AI.bat --codex --repair-moved-session apply {plan_id}")


def atomic_install(staged, live):
    """Use Windows' supported replace-by-handle while the old file is locked."""
    class RenameInfo(ctypes.Structure):
        _fields_ = [("flags", wintypes.DWORD), ("root", wintypes.HANDLE),
                    ("length", wintypes.DWORD), ("name", wintypes.WCHAR * 1)]

    spelling = str(live).encode("utf-16-le")
    offset = RenameInfo.name.offset
    size = max(ctypes.sizeof(RenameInfo), offset + len(spelling) + 2)
    buf = ctypes.create_string_buffer(size)
    header = RenameInfo.from_buffer(buf)
    # REPLACE_IF_EXISTS and POSIX_SEMANTICS: our own read handle permits
    # deletion but rejects competing ordinary DB readers/writers. There is
    # intentionally no unlocked or destructive fallback on older systems.
    header.flags = 3
    header.length = len(spelling)
    ctypes.memmove(ctypes.addressof(buf) + offset, spelling, len(spelling))
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    dll.SetFileInformationByHandle.restype = wintypes.BOOL
    ordinary(staged)
    with own_handle(staged, 0x10000, 3, share=7) as source:
        if not dll.SetFileInformationByHandle(source, 22, ctypes.byref(buf), size):  # FileRenameInfoEx
            raise Refused(f"Windows 未完成安全原子替换（代码 {ctypes.get_last_error()}），原索引及备份保留。")


def commit_plan(live, plan_id, undo):
    area = BACKUPS / plan_id
    ordinary(area, folder=True)
    marker = area / "plan.json"
    ordinary(marker)
    with marker.open("rb") as stream:
        block = stream.read(4097)
    require(len(block) <= 4096, "修复预览记录无效。")
    plan = json.loads(block)
    require(isinstance(plan, dict) and set(plan) == {"format", "session", "database", "original_sha256", "repaired_sha256"}
            and plan["format"] == 1 and plan["database"] == live.name and digest_ok(plan["original_sha256"])
            and digest_ok(plan["repaired_sha256"]), "修复预览不属于当前数据库。")
    session = uuid_text(plan["session"])
    original, repaired = area / "original.sqlite", area / "repaired.sqlite"
    require(sha(original) == plan["original_sha256"] and sha(repaired) == plan["repaired_sha256"],
            "备份或修复副本已变化，未替换索引。")
    former, target, cols = split_index(original, session)
    copied_diff(original, repaired, session, former, target, cols)
    after = original if undo else repaired
    previous_hash, next_hash = ((plan["repaired_sha256"], plan["original_sha256"]) if undo
                                else (plan["original_sha256"], plan["repaired_sha256"]))
    stage = area / (str(uuid.uuid4()) + ".atomic")
    copy_fsynced(after, stage)
    try:
        require(sha(stage) == next_hash, "用于替换的副本无法验证。")
        with locked_live(live) as body:
            no_sidecars(live)
            require(hashlib.file_digest(body, "sha256").hexdigest() == previous_hash,
                    "当前数据库已变化，未替换；两份预览文件仍保留。")
            atomic_install(stage, live)
    finally:
        stage.unlink(missing_ok=True)
    if undo:
        print("已还原预览时的原索引。没有删除任何会话或备份。")
    else:
        print(f"已修复一笔会话索引。原索引仍保留，关闭前可撤销：启动AI.bat --codex --repair-moved-session undo {plan_id}")
        print(f"用原会话 ID 续聊：启动AI.bat --codex exec resume {session}")


def main():
    require(os.name == "nt", "此修复只在 Windows 便携包中使用。")
    parser = argparse.ArgumentParser(description="只修复一笔已搬移的 Codex 会话索引。")
    parser.add_argument("action", choices=("preview", "apply", "undo"))
    parser.add_argument("id")
    chosen = parser.parse_args()
    token = uuid_text(chosen.id)
    ordinary(Path(os.path.abspath(__file__)))
    ordinary(ROOT / "run-codex.ps1")
    lock = ROOT / ".codex-portable.instance.lock"
    ordinary(lock, missing=True)
    with own_handle(lock, 0xC0000000, 4):
        live = state_file()
        if chosen.action == "preview":
            preview(live, token)
        else:
            commit_plan(live, token, chosen.action == "undo")


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        print(f"[CODEX-REPAIR-STOP] {error}", file=sys.stderr)
        sys.exit(2)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RecursionError):
        print("[CODEX-REPAIR-STOP] 无法安全完成索引操作；不会自动清库。请保留所有备份。", file=sys.stderr)
        sys.exit(2)
