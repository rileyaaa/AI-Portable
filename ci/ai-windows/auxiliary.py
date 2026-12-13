"""Exercise the shipped BATs in the relocated CI package, without an account."""
from pathlib import Path
import os
import subprocess
import uuid

root = Path(os.environ["AI_ROOT"])
cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"


def run(entry, option, *markers, success=True):
    p = subprocess.run([str(cmd), "/d", "/v:off", "/c", entry, option], cwd=root,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=90)
    for marker in markers:
        if marker.encode() not in p.stdout:
            raise AssertionError(f"{option} missing {marker}, exit={p.returncode}")
    if (p.returncode == 0) != success:
        raise AssertionError(f"{option} unexpected exit={p.returncode}")
    return p.stdout


if (root / "启动Codex-维护模式.bat").exists():
    raise AssertionError("retired launcher shipped")
os.environ["CODEX_PORTABLE_MAINTENANCE_LAUNCHER"] = "1"
run("启动AI.bat", "--portable-maintenance", success=False)
del os.environ["CODEX_PORTABLE_MAINTENANCE_LAUNCHER"]
for option, scope in (("-PackageOnly", "NOT_SCANNED"), ("-ScanHostResidue", "KNOWN_PATHS_ONLY")):
    report = run("检查隔离.bat", option, "HOST_RESIDUE_SCOPE=" + scope, "HOST_WRITE_MONITOR=NOT_RUN",
                 "CODEX_CORE=VERIFIED", "ANTIGRAVITY_CORE=VERIFIED", "PACKAGE_CHECK=OK")
    if option == "-ScanHostResidue" and not all(key in report for key in (b".gemini", b".antigravity", b"ms-playwright")):
        raise AssertionError("incomplete host snapshot")
print("PASS both core manifests, retired launcher rejected, opt-in host snapshot")

# Use exclusively created synthetic files in the disposable Windows checkout.
key = uuid.uuid4().hex
session = f"tmp/session-state-{key}"
discard = [
    f"{session}/pycache/{key}.cpython-314.pyc",
    f"{session}/npm/_cacache/index-v5/ab/cd/" + "c"*60,
    "antigravity/cache/pip/http-v2/a/b/c/d/e/abcde" + "c"*51 + ".body",
    f"antigravity/cache/node/v24.0.0-x64-{key[:8]}/{key[8:16]}",
    f"cache/browser/cache/Cache/Cache_Data/{key[:16]}_0",
]
keep = [f"{session}/pycache/notes.txt", f"{session}/work.txt",
        f"tmp/session-state-local/pycache/{key}.cpython-314.pyc",
        f"cache/browser/profile/{key[:16]}_0", f"cache/browser/downloads/{key}.txt",
        f"cache/browser/cache/Cache/Cache_Data/{key[:16]}_0.bak",
        f"home/sessions/{key}.jsonl", f"antigravity/home/.gemini/antigravity-cli/{key}.db",
        f"antigravity/cache/node/{key[:8]}", f"work/{key}.txt"]
owned = []
try:
    for item in discard + keep:
        path = root / item
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            owned.append(path)
            f.write(key.encode())
    run("清理缓存.bat", "-WhatIf", "CLEANUP_PREVIEW")
    if not all(p.read_bytes() == key.encode() for p in owned):
        raise AssertionError("preview changed data")
    run("清理缓存.bat", "-Yes")
    for item in discard:
        if (root / item).exists():
            raise AssertionError("missed synthetic cache " + item)
    if not all((root / item).read_bytes() == key.encode() for item in keep):
        raise AssertionError("preservation failure")
    print("PASS BAT preview, 5 disposable cache records, 10 protected fixtures")
finally:
    for p in owned:
        p.unlink(missing_ok=True)
