"""Expose package-local skill guides to agy without copying their scripts or enabling plugins."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

import yaml


# The APK router requires the Codex plugin. The user's MuMu guide requires the
# Codex-specific native ADB profile guard. Leave both originals entirely alone.
CODEX_ONLY = {"apk-test-router", "mumu-adb"}
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
PREFIX = "antigravity-"
RESERVED = {"nul", "prn", "aux", "con", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}


def check(path, directory=False, missing=False):
    """Inspect ancestors before the leaf, without following reparse points."""
    for entry in (*reversed(path.parents), path):
        try:
            info = entry.lstat()
        except FileNotFoundError:
            if missing:
                return False
            raise
        is_dir = entry != path or directory
        ordinary = stat.S_ISDIR(info.st_mode) if is_dir else (
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        if not ordinary or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Unsafe portable skill path: {entry}")
    return True


def mkdir(path):
    if not check(path, directory=True, missing=True):
        path.mkdir(parents=True, exist_ok=True)
        check(path, directory=True)


@contextmanager
def exclusive(lock):
    check(lock, missing=True)
    # The OS releases this lock after an interrupted launch. Leave the inode in
    # place so overlapping processes cannot lock different files with this name.
    with lock.open("a+b") as stream:
        check(lock)
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def previous_file(path, digest):
    return path.with_name(".portable-" + digest[:16] + ".previous")


def publish_missing(source, target):
    """No-replace publication on the supported NTFS package and test host."""
    try:
        if os.name == "nt":
            os.rename(source, target)
        else:
            os.link(source, target)
            source.unlink()
    except FileExistsError:
        return False
    return True


def discard_owned_previous(previous, expected):
    if fingerprint(previous) == expected:
        previous.unlink()
    else:
        print(f"Antigravity personal edit retained in {previous}", file=sys.stderr)


def recover_guide(path, expected):
    # Only inspect the saved copy for a recorded, interrupted replacement.
    # Restore it if no newer file exists. A conflicting personal copy is
    # never overwritten or deleted, even when both names are now occupied.
    previous = previous_file(path, expected)
    if not check(previous, missing=True):
        return
    if not check(path, missing=True) and publish_missing(previous, path):
        return
    discard_owned_previous(previous, expected)


def change_guide(path, staged, expected):
    # Rechecking a hash immediately before os.replace is insufficient: the
    # editor could still save between those operations. Move the actual entry,
    # inspect that entry and publish only to a name that is still free.
    if expected is None:
        return not check(path, missing=True) and publish_missing(staged, path)
    previous = previous_file(path, expected)
    if check(previous, missing=True) or fingerprint(path) != expected:
        return False
    try:
        os.rename(path, previous)
    except (FileNotFoundError, FileExistsError):
        return False
    if fingerprint(previous) != expected:
        recover_guide(path, expected)
        return False
    if staged is not None and not publish_missing(staged, path):
        recover_guide(path, expected)
        return False
    discard_owned_previous(previous, expected)
    return True


def atomic_write(path, content, *, new=False, expected=None):
    check(path, missing=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".portable-skills-", suffix=".tmp")
    temp = Path(tmp)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if new or expected is not None:
            return change_guide(path, temp, expected)
        os.replace(temp, path)  # The launcher's own state, not a guide.
        return True
    finally:
        temp.unlink(missing_ok=True)


def valid_id(name):
    return (isinstance(name, str) and len(name) <= 64 and ID.fullmatch(name)
            and name not in CODEX_ONLY
            and name not in RESERVED)


def adapter_name(name, *, legacy=False, prefix=PREFIX):
    if len(prefix + name) <= 64:
        return prefix + name
    stem = name[:36]
    if not legacy:
        stem = stem.rstrip("-")
    return prefix + stem + "-" + hashlib.sha256(name.encode()).hexdigest()[:15]


def guide(name, description, *, extension=False, codex=False):
    adapter = adapter_name(name)
    # JSON permits literal C1 controls and line separators that YAML rejects
    # or folds. Keep ordinary Unicode (including emoji) as actual UTF-8.
    quoted = re.sub(r"[\x7f-\x9f\u2028\u2029\ufffe\uffff]", lambda m: f"\\u{ord(m[0]):04x}",
                    json.dumps(description, ensure_ascii=False))
    if codex:
        adapter = adapter_name(name, prefix="portable-")
        return (f"---\nname: {adapter}\ndescription: {quoted}\n"
                "metadata:\n  portable-source: extensions/skills\n---\n\n"
                "For this task, read the original instructions with PowerShell:\n\n"
                "```powershell\n"
                f"$SkillDir = Join-Path $env:CODEX_INSTALL_DIR 'extensions\\skills\\{name}'\n"
                "Get-Content -LiteralPath (Join-Path $SkillDir 'SKILL.md') -Raw -Encoding UTF8\n```\n"
                "Resolve resources from $SkillDir. Keep the user's authorization boundaries.\n").encode()
    source = "extensions" if extension else "home"
    text = (f"---\nname: {adapter}\ndescription: {quoted}\n---\n\n"
            "For this explicitly requested task, open the maintained guide using PowerShell:\n\n"
            "```powershell\n$root = $env:ANTIGRAVITY_PORTABLE_ROOT\n"
            f"$SkillDir = Join-Path $root '{source}\\skills\\{name}'\n"
            "$python = Join-Path $root 'tool\\python\\python.exe'\n"
            "Get-Content -LiteralPath (Join-Path $SkillDir 'SKILL.md') -Raw -Encoding UTF8\n```\n\n"
            "Resolve referenced scripts and resources from that original directory. "
            "In shared examples substitute $root for $env:CODEX_INSTALL_DIR and $python for "
            "$env:CODEX_PYTHON (invoke with & $python -I -B). Use $SkillDir for resources, "
            "including paths expressed relative to the Codex skills directory. "
            "Keep all task authorization and file-boundary requirements of the source guide. "
            "Codex-specific environment setup, plugin and MCP configuration examples apply only inside Codex. "
            "Leave both clients' settings, credentials and extensions alone. "
            "Skill discovery starts no tools or services.\n")
    return text.encode("utf-8")


def discover(source, *, extension=False, codex=False):
    check(source, directory=True)
    result = {}
    for entry in sorted(source.iterdir()):
        name = entry.name
        if not valid_id(name):
            continue
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Linked portable skill entry: {entry}")
        if not stat.S_ISDIR(info.st_mode):
            continue
        check(entry, directory=True)
        original = entry / "SKILL.md"
        if not check(original, missing=True):
            continue
        try:
            with original.open("rb") as stream:
                # Read front matter only. The maintained body may be long and is
                # read by the client only after the user selects the skill.
                if stream.readline(16).decode("utf-8-sig").strip() != "---":
                    raise ValueError("missing front matter")
                header = bytearray()
                while len(header) < 65536:
                    line = stream.readline(65536 - len(header))
                    if line.rstrip() == b"---":
                        break
                    if not line:
                        raise ValueError("unterminated front matter")
                    header.extend(line)
                else:
                    raise ValueError("oversized front matter")
            try:
                meta = yaml.safe_load(bytes(header).decode("utf-8"))
            except (LookupError, AttributeError, OverflowError, RecursionError) as exc:
                # PyYAML's explicit scalar constructors, Unicode escapes
                # and nested collections can fail outside the YAMLError family.
                raise ValueError("invalid front matter") from exc
            description = meta.get("description") if isinstance(meta, dict) else None
            # Codex adapters are discovered from their originals below, even
            # if Google starts before Codex has refreshed the adapters.
            if not extension and name.startswith("portable-") and isinstance(meta, dict) and (
                    meta.get("metadata") == {"portable-source": "extensions/skills"}):
                continue
            if not isinstance(description, str) or not description.strip():
                raise ValueError("missing description")
            # PyYAML returns JSON-style escaped surrogate pairs as two code
            # units. Join valid pairs; an unfinished pair skips this guide only.
            description = description.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
        except (PermissionError, FileNotFoundError):
            # An editor can temporarily block either open or read (e.g. an
            # NTFS byte-range lock). This is not a request to remove the guide.
            print(f"Antigravity skill deferred (not readable): {name}", file=sys.stderr)
            result[name] = None
            continue
        except (yaml.YAMLError, ValueError):
            # Leave an existing adapter alone while a custom guide is being edited.
            print(f"Antigravity skill skipped (invalid front matter): {name}", file=sys.stderr)
            result[name] = None
            continue
        result[name] = guide(name, description.strip(), extension=extension, codex=codex)
    return result


def fingerprint(path):
    if not check(path, missing=True):
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_state(path):
    if not check(path, missing=True):
        return {}, {}
    data = json.loads(path.read_bytes())
    if (not isinstance(data, dict) or set(data) != {"version", "installed", "pending"}
            or data["version"] != 1):
        raise ValueError("Invalid Antigravity skill state")
    for field in ("installed", "pending"):
        entries = data[field]
        if not isinstance(entries, dict) or any(
                not valid_id(key) or not (field == "pending" and digest is None
                or isinstance(digest, str) and DIGEST.fullmatch(digest))
                for key, digest in entries.items()):
            raise ValueError("Invalid Antigravity skill ownership record")
    return data["installed"], data["pending"]


def save_state(path, installed, pending):
    data = {"version": 1, "installed": installed, "pending": pending}
    atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode())


def extensions(root, *, codex=False):
    folder = root / "extensions/skills"
    if not check(folder, directory=True, missing=True):
        return {}
    return discover(folder, extension=True, codex=codex)


def sync_codex(root):
    target = root / "home/skills"
    check(target, directory=True)
    state = target / ".portable-skills.json"
    source = extensions(root, codex=True)
    if source or check(state, missing=True):
        with exclusive(target / ".portable-skills.lock"):
            refresh(target, state, source, "portable-")


def sync(root, profile, *, check_only=False):
    if not root.is_absolute() or profile != root / "antigravity/home" or ".." in root.parts:
        raise ValueError("Expected this package's antigravity/home profile")
    if check_only:
        # The launcher already owns the instance lock. Do not create a skills
        # lock, repair an interrupted update, or write any adapters here.
        check(profile, directory=True)
        check(profile / ".portable-skills.lock", missing=True)
        source = extensions(root) | discover(root / "home/skills")
        installed, pending = load_state(profile / ".portable-skills.json")
        target = profile / ".gemini/config/skills"
        check(target, directory=True, missing=True)
        for name in source.keys() | installed.keys() | pending.keys():
            for folder in {adapter_name(name), adapter_name(name, legacy=True)}:
                check(target / folder / "SKILL.md", missing=True)
        return
    mkdir(profile)
    with exclusive(profile / ".portable-skills.lock"):
        # Older resets deleted the directory itself. Google may start before Codex
        # recreates it; never repopulate guides or overwrite a conflicting file.
        shared = root / "home/skills"
        check(shared.parent, directory=True)
        mkdir(shared)
        source = extensions(root) | discover(shared)
        target = profile / ".gemini/config/skills"
        mkdir(target)
        state = profile / ".portable-skills.json"
        refresh(target, state, source, PREFIX)


def refresh(target, state, source, prefix):
    installed, interrupted = load_state(state)

    def destination(name):
        current = target / adapter_name(name, prefix=prefix)
        previous = target / adapter_name(name, legacy=True, prefix=prefix)
        # Resolve interrupted writes and user edits against the original
        # folder before considering migration to a valid single-hyphen ID.
        if previous != current and check(previous, directory=True, missing=True):
            return previous / "SKILL.md"
        return current / "SKILL.md"

    # Recover completed writes from a previously interrupted batch. A different
    # on-disk digest is an independent user file or edit and is never adopted.
    for name, digest in interrupted.items():
        if name in installed:
            recover_guide(destination(name), installed[name])
        if fingerprint(destination(name)) == digest:
            if digest is None:
                installed.pop(name, None)
            else:
                installed[name] = digest

    pending = {}
    for name in sorted(source.keys() | installed.keys()):
        if name in source and source[name] is None:
            continue
        path = destination(name)
        observed = fingerprint(path)
        if observed != installed.get(name):
            continue  # A collision, edit, or explicit user deletion.
        if observed is not None and check(previous_file(path, observed), missing=True):
            continue  # Do not claim an unrelated or conflicting backup.
        if name not in source:
            pending[name] = None
        else:
            current = target / adapter_name(name, prefix=prefix)
            if path.parent != current:
                # Only the single, byte-identical managed guide may move.
                # A personal destination, extra file or deletion wins.
                if (observed is None or check(current, directory=True, missing=True)
                        or any(item != path for item in path.parent.iterdir())):
                    continue
                path.parent.rename(current)
            desired = hashlib.sha256(source[name]).hexdigest()
            if desired != observed:
                pending[name] = desired

    if pending:
        save_state(state, installed, pending)
        for name, digest in pending.items():
            path = destination(name)
            if fingerprint(path) != installed.get(name):
                continue
            if digest is None:
                if not change_guide(path, None, installed[name]):
                    continue
                # Nonempty directories and all additional user files survive.
                if not any(path.parent.iterdir()):
                    path.parent.rmdir()
                installed.pop(name)
            else:
                mkdir(path.parent)
                if atomic_write(path, source[name], new=name not in installed,
                                expected=installed.get(name)):
                    installed[name] = digest
    if pending or interrupted:
        save_state(state, installed, {})


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--codex"]:
            sync_codex(Path(__file__).absolute().parents[1])
            sys.exit(0)
        if len(sys.argv) < 2 or sys.argv[2:] not in ([], ["--check"]):
            raise ValueError("Pass the current package's Antigravity home and optional --check")
        sync(Path(__file__).absolute().parents[1], Path(sys.argv[1]), check_only=len(sys.argv) == 3)
    except (ValueError, OSError) as error:
        print(f"Portable skill discovery failed: {error}", file=sys.stderr)
        sys.exit(1)
