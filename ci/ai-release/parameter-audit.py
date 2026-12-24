"""Check the fixed R3 parameter review and collect names from exact native tools.

No current user environment/config values, authenticated commands or device operations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "ci/ai-release/parameter-contract.json"
NATIVE = {
    "codex": ("cores/codex/codex.exe", (("--help",), ("exec", "--help"), ("login", "--help"),
                                    ("resume", "--help"), ("fork", "--help"), ("mcp", "--help"))),
    "antigravity": ("cores/antigravity/agy.exe", (("--help",),)),
    "node": ("tool/node/node.exe", (("--help",),)),
    "python": ("tool/python/python.exe", (("--help-all",),)),
    "npm": ("tool/node/node.exe", (("-e", "const x=require(process.argv[1]);"
                                    "process.stdout.write(JSON.stringify(Object.keys(x.definitions).sort()))",
                                    "tool/node/node_modules/npm/node_modules/@npmcli/config/lib/definitions/index.js"),)),
    "corepack": ("tool/node/node.exe", (("tool/node/node_modules/corepack/dist/corepack.js", "--help"),)),
    "7zip": ("tool/bin/7z.exe", (("-h",),)),
    "rg": ("tool/bin/rg.exe", (("--help",),)),
    "fd": ("tool/bin/fd.exe", (("--help",),)),
    "jq": ("tool/bin/jq.exe", (("--help",),)),
    "adb": ("tool/android/platform-tools/adb.exe", (("help",),)),
    "fastboot": ("tool/android/platform-tools/fastboot.exe", (("--help",),)),
    "tesseract": ("tool/automation/course/ocr-native/bin/tesseract.exe", (("--help-extra",),)),
}


def check(value, message):
    if not value:
        raise ValueError(message)


def review():
    plan = json.loads(LEDGER.read_bytes())
    typed = runpy.run_path(str(ROOT / "system/preferences.py"))["SCHEMAS"]
    for name, sections in typed.items():
        keys = {f"{group}.{key}" for group, values in sections.items() for key in values}
        actual = plan["profiles"][name]
        check(keys == set(actual), "Unclassified typed configuration: " + name)
        source = subprocess.check_output(["git", "-C", str(ROOT), "show", f"HEAD:config/{name}.toml"])
        stock = tomllib.loads(source.decode("utf-8-sig"))
        for field, row in actual.items():
            group, key = field.split(".")
            value = stock[group][key]
            check(type(value) is type(row["v"]) and value == row["v"], "Changed stock default: " + name + "." + field)
            check(all(row.get(k) for k in ("decision", "why", "proof_boundary")), "Missing reviewed decision")
    codex = plan["codex"]
    check(len(codex["top"]) == 106 and len(codex["definitions"]) == 230 and
          sum(bool(fields) for _, fields in codex["definitions"]) == 126
          and len({f["key"] for f in codex["feature_records"]}) == 255,
          "Incorrect version-locked Codex catalogue")
    for name, count in (("node", 31), ("python", 50), ("corepack", 16), ("npm", 181)):
        group = plan["shared_runtime"][name]
        check(len(group["keys"]) == count and all(isinstance(i, int) and 0 <= i < len(group["policies"])
                                                 for i in group["keys"].values()), "Incomplete " + name + " decisions")
    for name, count in (("settings", 41), ("flags", 30), ("commands", 17), ("env", 2)):
        check(len(plan["google"][name]["keys"]) == count, "Incomplete documented Google catalogue")
    mcp = plan["mcp"]
    check(len(mcp["browser"]) == 27 and len(mcp["advertised"]) == 20 and len(mcp["reader"]) == 6,
          "Incorrect reviewed MCP capability boundary")
    reference = plan["native_reference"]["names"]
    check(set(reference) == set(NATIVE), "Incomplete accepted native names")
    return plan


def native_difference(reference, actual):
    """Compare names only for the same reviewed executable versions."""
    check(set(reference) == set(actual), "Native catalogue group mismatch")
    delta = {}
    for kind, groups in actual.items():
        check(set(groups) == set(reference[kind]), "Native command coverage changed: " + kind)
        for label, row in groups.items():
            old = reference[kind][label]
            check(set(old) == set(row) and old["help_exit"] == row["help_exit"], "Native help outcome changed: " + kind)
            for field, values in row.items():
                if field == "help_exit":
                    continue
                before, after = set(old[field]), set(values)
                if before != after:
                    delta[kind+"."+label+"."+field] = {"added":sorted(after-before), "removed":sorted(before-after)}
    return delta


def check_native_change(reference, actual, changed_cores):
    """Fixed tools drift requires review; updated official cores report all
    names but cannot drop formerly advertised launcher-used options."""
    delta = native_difference(reference, actual)
    print("R3_NATIVE_PARAMETER_DIFFERENCE " + json.dumps(delta,sort_keys=True),flush=True)
    check(not any(key.split(".",1)[0] not in changed_cores for key in delta),
          "Reviewed same-version native option names changed")
    if changed_cores:
        check({"codex","antigravity"} <= set(actual), "Core change requires both complete help catalogues")
        settings = runpy.run_path(str(ROOT / "ci/ai-upgrade/settings.py"))
        def names(groups):
            result = {}
            for label,row in groups["codex"].items():
                result["codex."+("main" if label=="default" else label)] = row["flags"]
            result["google.main"] = groups["antigravity"]["default"]["flags"]
            return result
        settings["require_native_compatible"](names(reference), names(actual))
        print("R3_NATIVE_CORE_CHANGE_REVIEW_REQUIRED " + ",".join(sorted(changed_cores))
              + " (names only; independent native behavior and schema checks still required)",flush=True)
    return delta


def member(root, files, name):
    check(name in files, "Missing packaged help source: " + name)
    p = root / name
    for a in [*reversed(p.parents), p]:
        meta = a.lstat()
        check(not stat.S_ISLNK(meta.st_mode) and not getattr(meta, "st_file_attributes", 0) & 0x400,
              "Linked package help source")
    s = p.lstat()
    check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size == files[name]["size"],
          "Invalid packaged help source")
    with p.open("rb") as f:
        check(hashlib.file_digest(f, "sha256").hexdigest() == files[name]["sha256"], "Help input digest mismatch")
    return p


def extract_names(kind, text):
    if kind == "npm":
        names = json.loads(text)
        check(type(names) is list and all(type(k) is str and re.fullmatch(r"[a-z_][a-z0-9_.-]*", k)
                                           for k in names), "Unexpected npm native config key")
        return {"config_keys": sorted(set(names))}
    return {
        "flags": sorted(set(re.findall(r"(?<![\w-])--?[A-Za-z?][A-Za-z0-9_-]*", text))),
        "documented_env": sorted(set(re.findall(r"(?m)^\s*((?:PYTHON|NODE|UV|AGY|COREPACK)_[A-Z0-9_]+|PYTHON[A-Z][A-Z0-9_]+)(?=\s|=|:)", text))),
    }


def package_help(root, manifest, plan, *, shared_only=False):
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
          "Native help collection only in the owned Windows runner")
    verified_candidate = os.environ.get("AI_VERIFIED_SOURCE")
    expected = verified_candidate or os.environ.get("AI_R3_CANDIDATE_COMMIT") or os.environ["GITHUB_SHA"]
    kinds = {"owner-local","owner-core-candidate"} if verified_candidate else {"owner-local"}
    check(manifest["package_kind"] in kinds and manifest["source_commit"] == expected,
          "Exact final candidate manifest required")
    files = manifest["files"]
    versions = json.loads(member(root, files, "tool/cli-versions.json").read_bytes())["runtime_versions"]
    for key in ("node", "python", "corepack", "npm"):
        check(versions[key] == plan["scope"]["versions"][key], "Native release version differs: " + key)
    actual_core_versions = {"codex":manifest["codex_version"],"antigravity":manifest["antigravity"]["version"]}
    changed_cores = {kind for kind,value in actual_core_versions.items()
                     if value != plan["scope"]["versions"][kind]} if not shared_only else set()
    reports = {}
    (root/"tmp").mkdir(exist_ok=True)
    sysroot = Path(os.environ["SystemRoot"])
    with tempfile.TemporaryDirectory(prefix="parameter-help-", dir=root / "tmp") as profile:
        env = {"SystemRoot": str(sysroot), "WINDIR": str(sysroot), "PATH": str(sysroot / "System32"),
               "AGY_CLI_DISABLE_AUTO_UPDATE": "true", "PYTHONUTF8": "1",
               **dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "TEMP",
                                "TMP", "CODEX_HOME", "GEMINI_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"), profile)}
        for kind, (exe, forms) in NATIVE.items():
            if shared_only and kind in ("codex","antigravity"):
                continue
            binary = member(root, files, exe)
            data = {}
            for argv in forms:
                args = [str(member(root, files, a)) if a.startswith("tool/") else a for a in argv]
                p = subprocess.run([str(binary), *args], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=30)
                bounded = p.stdout + p.stderr
                text = p.stdout.decode("utf-8", errors="replace")
                if kind != "npm":
                    text = bounded.decode("utf-8", errors="replace")
                # Some native usage commands return 1 while printing valid
                # help. Distinguish help exit status, not device/function PASS.
                usage_only = (kind in {"7zip", "adb", "fastboot", "tesseract"} and p.returncode == 1
                              and re.search(r"(?i)usage|options|commands|switches", text))
                check((p.returncode == 0 or usage_only) and len(bounded) <= 1024*1024,
                      "Unverified native help: " + kind)
                values = extract_names(kind, text)
                check(any(values.values()), "No native parameter names: " + kind)
                if kind == "npm":
                    check(set(values["config_keys"]) == set(plan["shared_runtime"]["npm"]["keys"]),
                          "Native npm catalogue changed")
                label = (argv[0] if kind == "codex" and len(argv) > 1 else "default")
                data[label] = {"help_exit": p.returncode, **values}
            reports[kind] = data
            # Only names, never raw stdout, path values or environment values.
            print("R3_NATIVE_PARAMETER_NAMES " + kind + " " +
                  json.dumps(data, separators=(",", ":"), sort_keys=True), flush=True)
    reference = {k:v for k,v in plan["native_reference"]["names"].items() if k in reports}
    check_native_change(reference, reports, changed_cores)
    return reports


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--native-root", type=Path)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--shared-only", action="store_true",
                    help="For a core-upgrade candidate: fixed shared tools only; core schemas/help are checked separately")
    args = ap.parse_args()
    plan = review()
    manifest = json.loads(args.manifest.read_bytes()) if args.manifest else None
    audit = runpy.run_path(str(ROOT / "ci/ai-release/variable-audit.py"))
    report = audit["make_report"](ROOT, manifest["files"] if manifest else None)
    if args.native_root:
        check(manifest is not None, "Package-native catalogue needs the verified manifest")
        report["native_help"] = package_help(args.native_root.resolve(), manifest, plan, shared_only=args.shared_only)
    report["effect_boundary"] = "Native help recognises option names; independent loopback/real process tests and manual account limitations remain separate."
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print("R3_PARAMETER_DECISIONS=PASS typed=35 codex_top=106 structured_defs=126 features=255 "
          "google_settings=41 node_env=31 python_env=50 corepack_env=16 npm_keys=181 "
          "playwright_allowlist=27 native_declared_help=" + str(len(report.get("native_help", {}))) +
          " static_env_names=" + str(len(report["environment"])))


if __name__ == "__main__":
    main()
