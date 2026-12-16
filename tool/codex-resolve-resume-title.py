"""Resolve one unambiguous portable Codex title without changing the original index."""
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile
import uuid


ROOT = Path(os.path.abspath(__file__)).parents[1]
WORK = ROOT / "work"
STATE = ROOT / "sqlite"
TEMP = ROOT / "tmp"
LIMIT = 48 * 1024 * 1024


class Refused(Exception):
    pass


def require(ok):
    if not ok:
        raise Refused()


def inspect(path, *, directory=False, optional=False):
    require(path == ROOT or path.is_relative_to(ROOT))
    for current in (*reversed(path.parents), path):
        try:
            meta = current.lstat()
        except FileNotFoundError:
            if optional and current == path:
                return None
            raise
        require(not meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if current != path or directory:
            require(stat.S_ISDIR(meta.st_mode))
        else:
            require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1)
    return meta


def witness(meta):
    return (meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns)


def lexical_windows_path(value):
    require(isinstance(value, str))
    path = Path(os.path.normpath(value.removeprefix("\\\\?\\")))
    require(path.is_absolute() and re.fullmatch(r"[A-Za-z]:\\", path.anchor))
    return path


def resolve(title, any_workspace):
    inspect(STATE, directory=True)
    inspect(TEMP, directory=True)
    files = [path for path in STATE.glob("state_*.sqlite") if re.fullmatch(r"state_[0-9]+\.sqlite", path.name)]
    require(len(files) == 1)
    live = files[0]
    wal = live.with_name(live.name + "-wal")
    journal = live.with_name(live.name + "-journal")
    require(inspect(journal, optional=True) is None)
    current = [(file, inspect(file, optional=file == wal)) for file in (live, wal)]
    require(0 < sum(meta.st_size for _, meta in current if meta is not None) <= LIMIT)
    # Never let SQLite open the original index: short native runs can leave
    # pages in the WAL, and opening them on a separate snapshot avoids altering
    # any live SQLite file. The launcher's normal instance lock is already held.
    with tempfile.TemporaryDirectory(dir=TEMP, prefix="codex-title-") as temp:
        staging = Path(temp)
        for file, meta in current:
            if meta is not None:
                with file.open("rb") as inp, (staging / file.name).open("xb") as dst:
                    raw = inp.read(meta.st_size + 1)
                    require(len(raw) == meta.st_size)
                    dst.write(raw)
        for file, before in current:
            after = inspect(file, optional=file == wal)
            require((witness(before) if before else None) == (witness(after) if after else None))
        require(inspect(journal, optional=True) is None)
        with closing(sqlite3.connect(staging / live.name)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            rows = db.execute(
                "SELECT id, cwd, rollout_path FROM threads "
                "WHERE archived=0 AND attached_thread_parent_id IS NULL "
                "AND coalesce(nullif(name, ''), title) = ? COLLATE BINARY LIMIT 65",
                (title,),
            ).fetchall()
    require(len(rows) <= 64)
    candidates = [row for row in rows if any_workspace or lexical_windows_path(row[1]) == WORK]
    require(len(candidates) == 1)
    identifier, _, stored = candidates[0]
    identifier = str(uuid.UUID(identifier))
    rollout = lexical_windows_path(stored)
    require(rollout.is_relative_to(ROOT / "home/sessions") and rollout.suffix == ".jsonl"
            and rollout.name.endswith("-" + identifier + ".jsonl"))
    inspect(rollout)
    return identifier


def main():
    require(os.name == "nt" and len(sys.argv) == 3 and sys.argv[1] in ("workspace", "all"))
    value = sys.argv[2]
    require(0 < len(value) <= 1024 and value.isprintable())
    print(resolve(value, sys.argv[1] == "all"), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (Refused, OSError, ValueError, sqlite3.Error, TypeError, OverflowError):
        sys.exit(2)
