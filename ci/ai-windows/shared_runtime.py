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
import pymupdf4llm
import yaml


root = Path(os.environ["AI_ROOT"]).resolve(strict=True)
python = root / "tool/python"
if Path(sys.executable).resolve(strict=True) != python / "python.exe":
    raise AssertionError("unexpected Python interpreter")
inventory = json.loads((root / "tool/cli-versions.json").read_bytes())
versions = inventory["runtime_versions"]
if (tuple(map(int, versions["python"].split("."))) != sys.version_info[:3]
        or pymupdf.VersionBind != versions["pymupdf"] or pymupdf4llm.__version__ != versions["pymupdf4llm"]):
    raise AssertionError("unexpected Python or PyMuPDF version")
if yaml.__version__ != versions["pyyaml"] or yaml.safe_load("name: portable") != {"name": "portable"}:
    raise AssertionError("unexpected PyYAML version or parser result")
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
imports = {Path(m.__file__).resolve(strict=True) for n, m in tuple(sys.modules.items())
           if n.split(".")[0] in ("pymupdf", "pymupdf4llm", "yaml") and getattr(m, "__file__", None)}
for name in inventory["runtime_sha256"]:
    if name.endswith(".py") and root / name not in imports:
        raise AssertionError("missing or non-package Python import: " + name)
    # 7z.dll is loaded by the archive tool, not this Python interpreter.
    if not name.startswith("tool/python/") or not name.endswith((".pyd", ".dll")):
        continue
    matches = loaded.get(Path(name).name.casefold(), [])
    if len(matches) != 1 or matches[0].resolve(strict=True) != root / name:
        raise AssertionError("missing or non-package import: " + name)
cpp, = loaded["msvcp140.dll"]
cpp = cpp.resolve(strict=True)
origin = "PACKAGE" if cpp.is_relative_to(root) else "EXTERNAL"
if origin == "PACKAGE" and cpp.relative_to(root).as_posix() not in inventory["runtime_sha256"]:
    raise AssertionError("unexpected unpinned copy of MSVCP140 in package")
print(f"PASS relocated Python, Node, PyMuPDF, PyMuPDF4LLM and PyYAML versions and pinned native module origins; MSVCP140={origin}")
