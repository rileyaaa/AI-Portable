"""Short Windows-only smoke tests on a disposable extraction, no real login or external request."""
import hashlib
import os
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
    for marker in expected:
        if marker.encode() not in result.stdout:
            raise ValueError(f"{command[0]} missing {marker}, exit={result.returncode}")
    if result.returncode:
        raise ValueError(f"Unexpected exit from {command[0]}: {result.returncode}")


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
    check(Path(sys.argv[1]))
