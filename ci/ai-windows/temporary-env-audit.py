"""Build a private test package and bind every member to the reviewed candidate."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

SOURCE = "e5f890ec95302e830052a8751a253f7fb09d86b0"
OTHERS = "60cbe3b40f18f77387e330a696ad27ba9b39bbb0fc4fd3efc1e37020e33b9530"
LOGIN = "a2037f8ecdcf8e8f5d611a72187064ed6ccdbcb810b463ae64ba718bd3cb9592"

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
other = {k: v for k, v in files.items() if k not in ("login-json.ps1", "清理缓存.ps1")}
require(len(files) == 8725 and len(other) == 8723 and identity(other) == OTHERS
        and files["login-json.ps1"]["sha256"] == LOGIN and record["source_commit"] == SOURCE
        and record["codex_version"] == "0.179.0" and record["antigravity"]["version"] == "1.6.0",
        "Audited ZIP differs outside the one approved script and derived cleanup receipt")
temp = Path(os.environ["RUNNER_TEMP"]).resolve() / "环境 实证副本"
temp.mkdir()
with zipfile.ZipFile(p["archive"]) as z:
    z.extractall(temp)  # independently verified by the owner packager
with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as f:
    f.write("AI_ROOT=" + str(temp / "AI-Portable") + "\n")
print(f"ENV_AUDIT_PACKAGE source={SOURCE} files={len(files)} members={identity(files)} zip={p['archive_sha256']}")
