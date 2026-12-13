"""Exercise imports from the relocated package. Inspect this interpreter only."""
import ctypes.util
import json
import os
from pathlib import Path
import select
import socket
import sqlite3
import ssl
import subprocess
import sys

import pymupdf


root = Path(os.environ["AI_ROOT"]).resolve(strict=True)
python = root / "tool/python"
if Path(sys.executable).resolve(strict=True) != python / "python.exe":
    raise AssertionError("unexpected Python interpreter")
inventory = json.loads((root / "tool/cli-versions.json").read_bytes())
versions = inventory["runtime_versions"]
if tuple(map(int, versions["python"].split("."))) != sys.version_info[:3] or pymupdf.VersionBind != versions["pymupdf"]:
    raise AssertionError("unexpected Python or PyMuPDF version")
node = subprocess.run([str(root / "tool/node/node.exe"), "--version"], cwd=root / "work", check=True,
                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=20)
if node.stdout.strip() != ("v" + versions["node"]).encode("ascii"):
    raise AssertionError("unexpected Node version")

# The compiler runtime and the Windows UCRT are different. Report where
# MSVCP140 came from; a hosted runner is not a clean Windows installation.
loaded = {}
for item in ctypes.util.dllist():
    if item:
        path = Path(item)
        loaded.setdefault(path.name.casefold(), []).append(path)
for name in inventory["runtime_sha256"]:
    if not name.endswith((".pyd", ".dll")):
        continue
    matches = loaded.get(Path(name).name.casefold(), [])
    if len(matches) != 1 or matches[0].resolve(strict=True) != root / name:
        raise AssertionError("missing or non-package import: " + name)
cpp, = loaded["msvcp140.dll"]
origin = "PACKAGE" if cpp.resolve(strict=True).is_relative_to(root) else "EXTERNAL"
print(f"PASS relocated Python, Node, PyMuPDF versions and pinned native module origins; MSVCP140={origin}")
