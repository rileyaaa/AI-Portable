"""Exercise packaged native CLIs and the actual relocated RESET BAT without an account."""
from pathlib import Path
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parents[1] / "ai-windows"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def native(root, host, recovery, harness):
    call = recovery["call"]
    pin_c = json.loads((root / "cores/codex/runtime-manifest.json").read_bytes())["version"]
    pin_g = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"]
    for option, version in (("--codex", pin_c), ("--antigravity", pin_g)):
        rc, out = call(root, host, harness, ("启动AI.bat", option, "--version"))
        key = rb"(?<![0-9.])" + re.escape(version.encode("ascii")) + rb"(?![0-9.a-zA-Z-])"
        check(rc == 0 and re.search(key, out), "BAT/native core version mismatch: " + option)
    for selector in (("--antigravity-check",), ("models", "--help"), ("login", "--help")):
        rc, out = call(root, host, harness, ("启动AI.bat", "--antigravity", *selector))
        check(rc == 0 and out, "Google packaged command failed: " + selector[0])
    recovery["observe"](root, host, harness, after=True)
    recovery["isolation"](root, host, harness)
    # Complete unchanged tool/browser fingerprints were checked during packaging.
    # Chromium is actually launched by the bounded parallel test.
    for binary, args in (("tool/node/node.exe", ["--version"]),
                         ("tool/python/python.exe", ["-I", "-B", "-c", "import ssl, sqlite3, sys; print(sys.version_info.major)"])):
        result = subprocess.run([str(root / binary), *args], cwd=root,
                                env=harness["fixture_environment"](host), stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=25)
        check(result.returncode == 0 and result.stdout.strip(), "Native package-owned tool smoke failed")
    print("NATIVE_BAT_VERSION_STATUS_ISOLATION_TOOLS=PASS")


def reset(archive, recovery, harness):
    with tempfile.TemporaryDirectory(prefix="ai-cleanproof-", dir=os.environ["RUNNER_TEMP"]) as d:
        lab = Path(d)
        host = lab / "empty-host"
        host.mkdir()
        root = recovery["stage"](archive, lab / "中文 RESET")
        recovery["backup_entry"](root, host, harness)
        fixtures = recovery["witness"](root, candidate=True)
        recovery["drive"](root, host, harness, fixtures, refusal=False)
        recovery["drive"](root, host, harness, fixtures, refusal=False, approval=True)
        check(not list(host.iterdir()), "Unexpected write to the isolated host fixture")
    print("WINDOWS_RESET_YNN_CANCEL_CONFIRM_KEEP=PASS")


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "Windows hosted runner only")
    types = runpy.run_path(str(HERE / "public-launchers.py"))
    recovery = runpy.run_path(str(HERE / "google-account-recovery.py"))
    scope = sys.argv[1:]
    if scope == ["native"]:
        native(Path(os.environ["AI_ROOT"]), Path(os.environ["PROBE_EMPTY_HOME"]), recovery, types)
    elif scope == ["reset"]:
        reset(Path(os.environ["AI_VERIFIED_ARCHIVE"]), recovery, types)
    else:
        raise ValueError("Unknown Windows verification scope")
