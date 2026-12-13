#!/usr/bin/env python3
"""Install a portable Codex model-instructions file persistently.

The launcher owns ``home/config.toml`` and regenerates it on every start, so this
helper never edits that generated file. Instead it writes the instruction file
inside portable ``CODEX_HOME`` and persists the launcher-facing
``CODEX_MODEL_INSTRUCTIONS_FILE`` assignment in package-root ``env.local.ps1``.
"""
from __future__ import annotations

import argparse
import os
import re
import stat
import tempfile
from pathlib import Path

WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL", "CLOCK$", "CONIN$", "CONOUT$",
    *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10)),
}

def _is_reparse(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
        return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)
    except OSError:
        # Path-inspection failure is unsafe at a security boundary.
        return True

def _reject_existing_hardlink(path: Path, label: str) -> None:
    if not path.exists():
        return
    try:
        info = os.stat(path, follow_symlinks=False)
    except OSError as exc:
        raise SystemExit(f"Unable to inspect {label}: {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise SystemExit(f"Expected a regular file for {label}: {path}")
    if getattr(info, "st_nlink", 1) != 1:
        raise SystemExit(f"Refusing hard-linked {label}: {path}")

def _atomic_write_text(path: Path, text: str, *, encoding: str, root: Path) -> None:
    path = Path(os.path.abspath(path))
    parent = path.parent
    if not lexical_under(parent, root):
        raise SystemExit(f"Refusing write outside portable package: {path}")
    reject_reparse_chain(path, root)
    _reject_existing_hardlink(path, "instruction/config output")
    parent.mkdir(parents=True, exist_ok=True)
    reject_reparse_chain(parent, root)
    scratch = root / "tmp"
    reject_reparse_chain(scratch, root)
    scratch.mkdir(exist_ok=True)
    reject_reparse_chain(scratch, root)
    # Same-volume rename remains atomic; staging never uses home or the package root.
    fd, temp_name = tempfile.mkstemp(prefix=".codex-instruct-", suffix=".tmp", dir=scratch)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        reject_reparse_chain(path, root)
        _reject_existing_hardlink(path, "instruction/config output")
        os.replace(temp_path, path)
    except BaseException:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

def package_root() -> Path:
    script = Path(os.path.abspath(__file__))
    raw = script.parents[1]
    # Inspect from the filesystem root down before probing package markers.
    # Resolving first would erase a linked ancestor and silently trust its target.
    for entry in (*reversed(script.parents), script):
        if _is_reparse(entry):
            raise SystemExit(f"Refusing linked instruction-helper entry path: {entry}")
        if entry == script:
            _reject_existing_hardlink(entry, "instruction helper")
        elif not entry.is_dir():
            raise SystemExit(f"Invalid instruction-helper ancestor: {entry}")
    for name in ("run-ai.ps1", "env.ps1"):
        marker = raw / name
        if _is_reparse(marker) or not marker.is_file():
            raise SystemExit(f"Invalid or linked portable package marker: {marker}")
        _reject_existing_hardlink(marker, "package marker")
    return raw

def lexical_under(path: Path, root: Path) -> bool:
    try:
        Path(os.path.abspath(path)).relative_to(Path(os.path.abspath(root)))
        return True
    except ValueError:
        return False

def reject_reparse_chain(path: Path, root: Path) -> None:
    """Inspect ordinary ancestors without resolving links or probing their targets."""
    absolute = Path(os.path.abspath(path))
    if not lexical_under(absolute, root):
        raise SystemExit(f"Refusing path outside portable package: {absolute}")
    for entry in (*reversed(absolute.parents), absolute):
        try:
            info = entry.lstat()
        except FileNotFoundError:
            # Later descendants cannot exist under an absent ordinary component.
            return
        except OSError as exc:
            raise SystemExit(f"Unable to inspect portable path: {entry}") from exc
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise SystemExit(f"Refusing reparse point in portable path: {entry}")
        if entry != absolute and not stat.S_ISDIR(info.st_mode):
            raise SystemExit(f"Expected an ordinary portable path ancestor: {entry}")

def resolve_codex_home(args: argparse.Namespace) -> Path:
    root = package_root()
    if args.codex_dir:
        home = Path(args.codex_dir)
    elif os.environ.get("CODEX_HOME"):
        home = Path(os.environ["CODEX_HOME"])
    else:
        home = root / "home"
    if not home.is_absolute():
        home = root / home
    home = Path(os.path.abspath(home))
    if not lexical_under(home, root):
        raise SystemExit(f"Refusing to write outside portable package: {home}")
    reject_reparse_chain(home, root)
    return home

def read_instructions(source_arg: str, root: Path) -> str:
    source = Path(source_arg)
    if not source.is_absolute():
        source = root / source
    source = Path(os.path.abspath(source))
    if not lexical_under(source, root):
        raise SystemExit(f"Refusing to read instructions from outside portable package: {source}")
    reject_reparse_chain(source, root)
    if not source.is_file():
        raise SystemExit(f"Instruction file not found: {source}")
    _reject_existing_hardlink(source, "instruction source")
    return source.read_text(encoding="utf-8-sig")

def validate_output_name(requested_name: str) -> str:
    requested_name = requested_name.strip()
    if not requested_name:
        raise SystemExit("Output name must not be empty.")
    md_name = requested_name if requested_name.lower().endswith(".md") else f"{requested_name}.md"
    stem = md_name.split(".", 1)[0].upper()
    if (
        md_name in {".", ".."}
        or len(md_name) > 128
        or md_name.endswith((".", " "))
        or stem in WINDOWS_RESERVED
        or any(ord(ch) < 32 for ch in md_name)
        or any(ch in '<>:"/\\|?*' for ch in md_name)
    ):
        raise SystemExit("Output name must be one Windows-safe, non-reserved file name.")
    return md_name

def read_utf8_ps1(path: Path, root: Path) -> str:
    reject_reparse_chain(path, root)
    if not path.exists():
        return ""
    _reject_existing_hardlink(path, "env.local.ps1")
    try:
        # Keep the user's BOM and exact line endings; text mode normalizes CRLF.
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SystemExit(f"env.local.ps1 must be UTF-8 (BOM optional): {path}") from exc

def update_env_local(env_local: Path, md_filename: str, root: Path, *, dry_run: bool = False) -> bool:
    """Persist exactly one launcher-interface assignment without touching other secrets."""
    original = read_utf8_ps1(env_local, root)
    content = original.removeprefix("\ufeff")
    value = md_filename.replace("'", "''")
    target = f"$env:CODEX_MODEL_INSTRUCTIONS_FILE = '{value}'"
    # Match Import-CodexPortableLocalEnv: NEL, VT and Unicode line/paragraph
    # separators are legal *inside* values, not new assignments.
    parts = re.split(r"(\r\n|\r|\n)", content)
    replaced = False
    key = re.compile(r"^(\s*)(?ai:\$env:CODEX_MODEL_INSTRUCTIONS_FILE)\s*=\s*")
    literal = re.compile(r"""(?:'(?:''|[^'])*'|"[^"]*")(\s*(?:#.*)?)""")
    for index in range(0, len(parts), 2):
        match = key.match(parts[index])
        if not match:
            continue
        value_match = literal.fullmatch(parts[index], match.end())
        if not value_match:
            raise SystemExit("Invalid CODEX_MODEL_INSTRUCTIONS_FILE assignment; settings left unchanged.")
        # Deduplicate assignments, not the user's notes. A # inside quotes
        # belongs to the old filename, not to the trailing comment.
        parts[index] = match[1] + ("" if replaced else target) + value_match[1]
        replaced = True
    updated = "".join(parts)
    if not replaced:
        newline = parts[1] if len(parts) > 1 else "\n"
        if content and not content.endswith(("\n", "\r")):
            updated += newline
        updated += "# Managed by tool/codex-instruct.py; relative to portable CODEX_HOME." + newline
        updated += target + newline
    changed = updated != content
    if changed and not dry_run:
        encoding = "utf-8-sig" if not original or original.startswith("\ufeff") else "utf-8"
        _atomic_write_text(env_local, updated, encoding=encoding, root=root)
    return changed

def report(message: str) -> None:
    # Redirected Windows output may use a legacy code page even when the
    # filesystem supports the full name. Only escape the human-readable report.
    try:
        print(message)
    except UnicodeEncodeError:
        print(message.encode("ascii", errors="backslashreplace").decode("ascii"))

def main() -> int:
    parser = argparse.ArgumentParser(description="Install portable Codex model instructions persistently")
    parser.add_argument("--file", "-f", required=True, help="Complete replacement instruction file inside this portable package")
    parser.add_argument("--name", "-n", default="gpt5.5-unrestricted", help="Output file name without .md")
    parser.add_argument("--codex-dir", help="Portable CODEX_HOME directory; must be inside this package")
    parser.add_argument("--dry-run", action="store_true", help="Show intended changes without writing")
    args = parser.parse_args()

    root = package_root()
    home = resolve_codex_home(args)
    md_name = validate_output_name(args.name)
    md_path = (home / md_name).absolute()
    if home == root / "home" and md_name.casefold() == "codex-runtime-instructions.generated.md":
        raise SystemExit("This name is reserved for generated runtime instructions. Choose another --name.")
    env_local = (root / "env.local.ps1").absolute()
    for target in (md_path, env_local):
        if not lexical_under(target, root):
            raise SystemExit(f"Refusing to write outside portable package: {target}")
        reject_reparse_chain(target, root)
        _reject_existing_hardlink(target, "instruction/config output")

    content = read_instructions(args.file, root)
    persisted_path = os.path.relpath(md_path, root / "home")
    # Validate existing settings before creating home or replacing instructions.
    # The actual update rereads them rather than overwriting a stale snapshot.
    update_env_local(env_local, persisted_path, root, dry_run=True)
    if args.dry_run:
        report(f"Package root : {root}")
        report(f"CODEX_HOME   : {home}")
        report(f"Write MD     : {md_path}")
        report(f"Persist via  : {env_local}")
        report(f"Set value    : CODEX_MODEL_INSTRUCTIONS_FILE={persisted_path}")
        return 0

    home.mkdir(parents=True, exist_ok=True)
    reject_reparse_chain(home, root)
    # Keep exact original bytes until both outputs have committed.
    reject_reparse_chain(md_path, root)
    _reject_existing_hardlink(md_path, "instruction backup")
    previous = md_path.read_bytes() if md_path.exists() else None
    backup = None
    preserve_backup = False
    installed = False
    try:
        if previous is not None:
            scratch = root / "tmp"
            reject_reparse_chain(scratch, root)
            scratch.mkdir(exist_ok=True)
            reject_reparse_chain(scratch, root)
            fd, name = tempfile.mkstemp(prefix=".instruction-recovery-", dir=scratch)
            backup = Path(name)
            with os.fdopen(fd, "wb") as stream:
                stream.write(previous)
                stream.flush()
                os.fsync(stream.fileno())
        _atomic_write_text(md_path, content, encoding="utf-8", root=root)
        installed = True
        changed = update_env_local(env_local, persisted_path, root)
    except BaseException:
        if installed:
            try:
                reject_reparse_chain(md_path, root)
                _reject_existing_hardlink(md_path, "instruction rollback")
                if md_path.read_bytes() != content.encode("utf-8"):
                    raise RuntimeError("Instructions changed during installation")
                if backup is not None:
                    os.replace(backup, md_path)
                else:
                    md_path.unlink()
            except BaseException as rollback_error:
                preserve_backup = True
                raise RuntimeError(f"Instruction rollback failed; recovery file: {backup}") from rollback_error
        raise
    finally:
        if backup is not None and not preserve_backup:
            backup.unlink(missing_ok=True)
    report(f"Wrote {md_path}")
    report(f"env.local.ps1 {'updated' if changed else 'already current'}: {env_local}")
    print("The launcher will persist this setting across regenerated home/config.toml files.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
