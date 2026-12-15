"""Short Windows-only smoke tests on a disposable extraction, no real login or external request."""
import hashlib
import os
import re
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def run_bat(root, command, *expected):
    result = subprocess.run([os.environ["COMSPEC"], "/d", "/c", *command],
                            cwd=root, input=b"", stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=180)
    missing = next((m for m in expected if m.encode() not in result.stdout), None)
    if missing or result.returncode:
        # Do not print untrusted BAT output, filenames, credential data or profile paths.
        code = re.search(rb"(?m)^CLEANUP_STOPPED stage=[A-Z_]{1,24} code=[A-Za-z0-9_]{1,32}\r?$",
                         result.stdout)
        detail = code.group().strip().decode("ascii") if code else "no stage"
        raise ValueError(f"{command[0]} exit={result.returncode}, missing={missing}, {detail}")


def preflight():
    """Exercise the same production BAT/PS1/helper and Windows interpreter, without a full ZIP."""
    package = runpy.run_path(str(ROOT / "tool/package-release.py"))
    inputs = ["env.ps1", "run-ai.ps1", "run-codex.ps1", "run-antigravity.ps1", CHERRY,
              "清理缓存.bat", "tool/portable-reset.py", "tool/python/Lib/site-packages/distutils-precedence.pth"]
    inputs.extend(p.relative_to(ROOT).as_posix() for p in (ROOT / "tool/python").iterdir() if p.is_file())
    with tempfile.TemporaryDirectory(prefix="rc1-") as folder:
        base = Path(folder) / "AI-Portable"
        members = {}
        for name in inputs:
            data = package["package_file"](ROOT, name).read_bytes()
            target = base / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            members[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        clean = package["render_cleaner"](members, lambda n: package["package_file"](ROOT, n).read_bytes())
        (base / package["CLEANER"]).write_bytes(clean)
        (base / "tmp").mkdir()
        probe = base / "tmp/preflight.log"
        probe.write_bytes(b"synthetic")
        run_bat(base, ["清理缓存.bat", "-WhatIf"], "CLEANUP_PREVIEW")
        run_bat(base, ["清理缓存.bat", "-Yes"], "CLEANUP_CANCELLED")
        if probe.read_bytes() != b"synthetic" or list(base.glob(".codex-cleanup-startup-*")):
            raise ValueError("Unauthorized reset or startup residue")
        print("Reset BAT preflight: preview, noninteractive cancellation and startup cleanup OK")


def check(archive):
    with tempfile.TemporaryDirectory(prefix="rc1-") as folder:
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder)  # Builder checked all members, Windows names, CRC and digests.
        root = Path(folder) / "AI-Portable"
        cherry = (root / CHERRY).read_bytes()
        assert cherry == (ROOT / CHERRY).read_bytes()
        source = os.environ["GITHUB_SHA"]
        original = subprocess.check_output(["git", "-C", str(ROOT), "cat-file", "blob", source + ":" + CHERRY])
        if cherry != original:
            raise ValueError("Packaged Cherry differs from the workflow source")
        print("Cherry SHA-256:", hashlib.sha256(cherry).hexdigest())
        assert (root / CHERRY).parent.parent == root and (root / "run-ai.ps1").is_file()
        assert (root / "env.ps1").is_file()
        print("Cherry: byte-identical original helper, parent launchers present")
        isolation = ["检查隔离.bat", "-PackageOnly"]
        run_bat(root, isolation, "PACKAGE_CHECK=OK", "HOST_RESIDUE_SCOPE=NOT_SCANNED",
                "SHARED_RUNTIME=OK", "PACKAGE_RUNTIME_ENTRIES=tmp|")
        for name in ("tmp/test-entry", "logs/test-entry", "antigravity/tmp/test-entry", "work/personal.ps1"):
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"synthetic")
        slot = root / "home/auth-browser.json"
        slot.mkdir()
        gslot = root / "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token"
        gslot.mkdir(parents=True)
        run_bat(root, isolation, "PACKAGE_CHECK=WARN", "PACKAGE_STATE_INVALID=home/auth-browser.json",
                "PACKAGE_STATE_INVALID=antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token",
                "PACKAGE_RUNTIME_ENTRIES=logs|1", "PACKAGE_RUNTIME_ENTRIES=antigravity/tmp|1")
        slot.rmdir()
        gslot.rmdir()
        print("Isolation: package-only, missing optional slots, malformed slot, temp and logs")
        run_bat(root, ["清理缓存.bat", "-WhatIf"], "CLEANUP_PREVIEW")
        assert (root / CHERRY).read_bytes() == cherry
        for name in ("tmp/test-entry", "logs/test-entry", "antigravity/tmp/test-entry", "work/personal.ps1"):
            assert (root / name).read_bytes() == b"synthetic"
        print("Reset: preview did not remove synthetic temp, logs, workspace PS1 or Cherry helper")


if __name__ == "__main__":
    if sys.argv[1:] == ["--preflight"]:
        preflight()
    else:
        check(Path(sys.argv[1]))
