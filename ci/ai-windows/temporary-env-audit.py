"""Build a private test package and bind every member to the reviewed candidate."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

SOURCE = "5072c01879bb18cd3301c51a718e03d15c4a87ec"
OTHERS = "c365423cf9704283c18fee34bd3bed204ec3c808f9db3b13d0f6b70b9b03f4a0"
CODEX = "bdcde01de839636a7c34857bcdee310cd37f9ef785a21f8b1deebf2d09d96a35"

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

require(sys.argv[1:] == ["package"] and os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
        "Disposable Windows QA only")
require(subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip() == SOURCE, "Wrong audit source")
for kind in ("--pointers", "--objects"):
    subprocess.run(["git", "lfs", "fsck", kind, "HEAD"], check=True)
p = json.loads(subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", "tool/package-release.py",
                                       "--ai-development", "--version", "r2", "--owner-only"],
                                      env={**os.environ, "GITHUB_SHA": SOURCE}))
record = json.loads(Path(p["manifest"]).read_bytes())
files = record["files"]
identity = lambda rows: hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
other = {k: v for k, v in files.items() if k not in ("run-codex.ps1", "清理缓存.ps1")}
require(len(files) == 8725 and len(other) == 8723 and identity(other) == OTHERS
        and files["run-codex.ps1"]["sha256"] == CODEX and record["source_commit"] == SOURCE
        and record["codex_version"] == "0.179.0" and record["antigravity"]["version"] == "1.6.0",
        "Audited ZIP differs outside the one approved script and derived cleanup receipt")
temp = Path(os.environ["RUNNER_TEMP"]).resolve() / "环境 实证副本"
temp.mkdir()
with zipfile.ZipFile(p["archive"]) as z:
    z.extractall(temp)  # independently verified by the owner packager
with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as f:
    f.write("AI_ROOT=" + str(temp / "AI-Portable") + "\nAI_VERIFIED_ARCHIVE=" + p["archive"] + "\n")
print(f"ENV_AUDIT_PACKAGE source={SOURCE} files={len(files)} members={identity(files)} zip={p['archive_sha256']}")
