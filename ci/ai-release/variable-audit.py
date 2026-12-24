"""Inventory the portable entry points' named environment contract, never values."""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import json
from pathlib import Path
import re
import runpy

# Explicit first-party shipped launchers and tool adapters, not every line of
# bundled dependencies, exercise files, user configuration or .env.
SOURCES = (
    "启动AI.bat", "检查隔离.bat", "清理缓存.bat", "检查login_json.bat",
    "env.ps1", "run-ai.ps1", "run-codex.ps1", "run-antigravity.ps1",
    "检查隔离.ps1", "清理缓存.ps1", "login-json.ps1", "login-json-http.py",
    "system/codex.ps1", "system/preferences.py", "system/public-web.js",
    "tool/antigravity/menu.py", "tool/antigravity/backup.py", "tool/antigravity-skills.py",
    "tool/portable-process.ps1", "tool/setup-tools.ps1", "tool/portable-reset.py", "tool/portable-adb.py",
    "tool/node/portable-npm.js", "tool/automation/portable-automation.ps1", "tool/automation/browser-bridge.js",
    "tool/automation/browser-task.js", "tool/automation/install-browser.py",
    "tool/automation/start-browser.ps1", "tool/automation/start-powershell7.ps1", "tool/automation/course/ocr-local.js",
)
NAME = r"[A-Za-z][A-Za-z0-9_]{1,99}"
PATTERNS = {
    ".bat": (
        ("referenced", re.compile(r"%(" + NAME + r")(?=%|:)")),
        ("exported", re.compile(r'\bset\s+"?(' + NAME + r')=', re.I)),
    ),
    ".ps1": (
        ("referenced", re.compile(r"\$env:(" + NAME + r")", re.I)),
        ("exported", re.compile(r"\$env:(" + NAME + r")\s*=(?!=)", re.I)),
        ("child_environment", re.compile(r"""EnvironmentVariables\s*\[\s*['"](""" + NAME + r""")['"]\s*\]""", re.I)),
        ("referenced", re.compile(r"""GetEnvironmentVariable\(\s*['"](""" + NAME + r""")['"]""", re.I)),
    ),
    ".js": (
        ("referenced", re.compile(r"\bprocess\.env\.(" + NAME + r")")),
        ("referenced", re.compile(r"""\bprocess\.env\s*\[\s*['"](""" + NAME + r""")['"]\s*\]""")),
        ("child_environment", re.compile(r"\benv\.([A-Z][A-Z0-9_]{1,99})\s*=(?!=)")),
    ),
}


def variables(text, suffix):
    found = defaultdict(set)
    for role, pattern in PATTERNS.get(suffix, ()):
        for match in pattern.finditer(text):
            found[match[1].upper()].add(role)
    if suffix == ".py":
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.Subscript) and ast.unparse(n.value) in ("os.environ", "env"):
                sel = n.slice
                role = "child_environment" if isinstance(n.ctx, ast.Store) else "referenced"
            elif (isinstance(n, ast.Call) and n.args and
                  ast.unparse(n.func) in ("os.getenv", "os.environ.get", "os.environ.setdefault", "env.get")):
                sel = n.args[0]
                role = "referenced"
            else:
                continue
            if isinstance(sel, ast.Constant) and isinstance(sel.value, str) and re.fullmatch(NAME, sel.value):
                found[sel.value.upper()].add(role)
    return found


def make_report(root, included):
    names = defaultdict(dict)
    scanned = []
    for name in SOURCES:
        if included is not None and name not in included:
            continue
        path = root / name
        source = path.read_text(encoding="utf-8-sig")
        for key, roles in variables(source, path.suffix).items():
            names[key][name] = sorted(roles)
        scanned.append(name)
    typed = runpy.run_path(str(root / "system/preferences.py"))["SCHEMAS"]
    groups = {name: {k: sorted(section) for k, section in groups.items()} for name, groups in sorted(typed.items())}
    return {"evidence":"static names only", "files":scanned,"configured_profiles":groups,
            "environment":{k:dict(sorted(v.items())) for k,v in sorted(names.items())},
            "not_proven":["dynamic name construction","precedence","native consumption","real accounts"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Limit source coverage to actual packaged members")
    args = parser.parse_args()
    included = None if args.manifest is None else json.loads(args.manifest.read_bytes())["files"]
    root = Path(__file__).resolve().parents[2]
    print(json.dumps(make_report(root, included), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
