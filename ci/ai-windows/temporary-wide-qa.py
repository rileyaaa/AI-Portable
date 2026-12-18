"""One private Windows QA run. No account or published files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

SOURCE = "781cd606bd2e444b349b64df9258b98ca8c4ca7a"
MEMBERS = "7902b17fbf28eb44d860e20bb56727497319414d2e9a8e2bd6ac7409ec685b01"

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def package(temp):
    require(subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip() == SOURCE, "Wrong QA source")
    for flag in ("--pointers", "--objects"):
        subprocess.run(["git", "lfs", "fsck", flag, "HEAD"], check=True)
    p = json.loads(subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", "tool/package-release.py",
                                           "--ai-development", "--version", "r2", "--owner-only"],
                                          env={**os.environ, "GITHUB_SHA": SOURCE}))
    record = json.loads(Path(p["manifest"]).read_bytes())
    files = record["files"]
    sha = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
    require(sha == MEMBERS and len(files) == 8725 and record["source_commit"] == SOURCE
            and record["codex_version"] == "0.179.0" and record["antigravity"]["version"] == "1.6.0"
            and record["browser_version"] == "158.0.8127.88", "Package inventory does not match Windows acceptance")
    archive = Path(p["archive"])
    dest = temp / "新版 QA 隔离副本"
    dest.mkdir()
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)  # already verified by the owner packager
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as e:
        e.write(f"AI_ROOT={dest / 'AI-Portable'}\nAI_VERIFIED_ARCHIVE={archive}\n")
    print(f"QA_EXACT_PACKAGED_MEMBERS=8725 source={SOURCE} zip={p['archive_sha256']} B={p['archive_bytes']}")

def entries(temp):
    root = Path(os.environ["AI_ROOT"]).resolve()
    require(root.is_relative_to(temp) and root.name == "AI-Portable", "Not a disposable package")
    cmd = str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")
    cases = (
        ("启动AI.bat --codex --version", 0, b"0.179.0"),
        ("启动AI.bat --antigravity --version", 0, b"1.6.0"),
        ("启动AI.bat --antigravity --antigravity-check", 0, b"1.6.0"),
        ("检查隔离.bat -PackageOnly", 0, b"PACKAGE_CHECK=OK"),
        ("清理缓存.bat -WhatIf", 0, b"CLEANUP_PREVIEW"),
        ("启动AI.bat --antigravity --server", 2, b"AGY-STANDALONE"),
        ("启动AI.bat --antigravity --hub", 2, b"AGY-STANDALONE"),
        ("启动AI.bat --antigravity server start", 2, b"AGY-STANDALONE"),
    )
    failed = []
    for args, rc, marker in cases:
        p = subprocess.run([cmd, "/d", "/c", args], cwd=root, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
        if p.returncode != rc or marker not in p.stdout:
            failed.append(f"{args}: expected {rc}, got {p.returncode}, marker={marker in p.stdout}")
        else:
            print(f"QA_BAT_PASS {args} exit={p.returncode}")
    require(not failed, "\n".join(failed))

require(os.environ.get("GITHUB_ACTIONS") == "true" and os.name == "nt", "Disposable Windows job only")
temp = Path(os.environ["RUNNER_TEMP"]).resolve()
{"package": package, "entries": entries}[sys.argv[1]](temp)
