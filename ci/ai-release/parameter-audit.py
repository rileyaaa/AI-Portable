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
# Use the package's actual npm declarations, not the user's .npmrc or
# installed host npm. Hash descriptions/types/default declarations, since
# some default paths are calculated from the temporary profile at startup.
NPM_DECLARATIONS = r"""
const {definitions}=require(process.argv[1]);
const crypto=require('node:crypto');
const norm=x=>typeof x==='string'?x.trim().replace(/\s+/g,' '):x;
const shape=x=>Array.isArray(x)?x.map(shape):typeof x==='function'?('constructor:'+x.name):
  x!==null&&typeof x==='object'?('module:'+Object.keys(x).sort().join(',')):x;
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x??null)).digest('hex');
const rows={};
for(const key of Object.keys(definitions).sort()){
  const d=definitions[key];
  rows[key]={default:hash(norm(d.defaultDescription)),type_enum:hash(shape(d.type)),
    meaning:hash(norm(d.description)),deprecated:hash(norm(d.deprecated)),
    env_export:hash(d.envExport??null),usage:hash(norm(d.usage))};
}
const critical={
 strictTls:definitions['strict-ssl'].default===true,
 proxyDefault:definitions.proxy.default===null,
 httpsProxyDefault:definitions['https-proxy'].default===null,
 registryDefault:definitions.registry.default==='https://registry.npmjs.org/',
 retryIsNumber:definitions['fetch-retries'].type===Number
};
process.stdout.write(JSON.stringify({keys:Object.keys(rows),declarations:rows,critical}));
"""
NATIVE = {
    "codex": ("cores/codex/codex.exe", (("--help",), ("exec", "--help"), ("login", "--help"),
                                    ("resume", "--help"), ("fork", "--help"), ("mcp", "--help"))),
    "antigravity": ("cores/antigravity/agy.exe", (("--help",),)),
    "node": ("tool/node/node.exe", (("--help",),)),
    "python": ("tool/python/python.exe", (("--help-all",),)),
    "npm": ("tool/node/node.exe", (("-e", NPM_DECLARATIONS,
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


def profile_rule(kind):
    if isinstance(kind, range):
        return {"range": [kind.start, kind.stop, kind.step]}
    if isinstance(kind, tuple):
        return {"choices": list(kind)}
    return kind.__name__


def check_catalogues(plan):
    for section, sizes in (
        ("shared_runtime", {"node": 31, "python": 50, "corepack": 16, "npm": 181}),
        ("google", {"settings": 41, "flags": 32, "commands": 17, "env": 2}),
    ):
        for name, count in sizes.items():
            group = plan[section][name]
            keys, policies = group["keys"], group["policies"]
            check(len(keys) == count and all(type(i) is int and 0 <= i < len(policies)
                                            and policies[i] and all(policies[i]) for i in keys.values()),
                  "Incomplete " + section + "." + name + " decisions")
    reference = plan["native_reference"]["names"]
    check(set(reference) == set(NATIVE), "Incomplete accepted native names")
    check(set(plan["shared_runtime"]["npm"]["keys"]) == set(reference["npm"]["default"]["config_keys"]),
          "npm policy names differ from accepted native keys")
    google = set(plan["google"]["flags"]["keys"])
    check(google == set(reference["antigravity"]["default"]["flags"]),
          "Google option names differ from reviewed native coverage")
    mcp = plan["mcp"]
    shown = set(mcp["advertised"])
    hidden = {r["name"] for r in mcp["notAdvertised"]}
    check(len(shown) == len(mcp["advertised"]) == 20 and len(hidden) == len(mcp["notAdvertised"]) == 7
          and not shown & hidden and shown | hidden == set(mcp["browser"])
          and set(mcp["reader"]) == {"open_tab", "read_tab", "list_tabs", "close_tab", "download", "screenshot"},
          "Incorrect reviewed MCP capability boundary")
    stages = {}
    for row in plan["codex"]["feature_records"]:
        counts = stages.setdefault(row["stage"], {"total": 0, "on": 0, "conditional": 0})
        counts["total"] += 1
        counts["on"] += row["default"] == "true"
        counts["conditional"] += row["default"] not in ("true", "false")
    check(stages == plan["codex"]["feature_stage_summary"], "Codex feature stage totals differ from records")


def review():
    plan = json.loads(LEDGER.read_bytes())
    preferences = runpy.run_path(str(ROOT / "system/preferences.py"))
    typed = preferences["SCHEMAS"]
    check(set(plan["profiles"]) == set(typed), "Unexpected profile catalogue")
    for name, sections in typed.items():
        keys = {f"{group}.{key}" for group, values in sections.items() for key in values}
        actual = plan["profiles"][name]
        check(keys == set(actual), "Unclassified typed configuration: " + name)
        source = subprocess.check_output(["git", "-C", str(ROOT), "show", f"HEAD:config/{name}.toml"])
        stock = tomllib.loads(source.decode("utf-8-sig"))
        preferences["validate"](name, stock)
        for field, row in actual.items():
            group, key = field.split(".")
            value = stock[group][key]
            check(row["rule"] == profile_rule(sections[group][key]),
                  "Changed profile type, choices or range: " + name + "." + field)
            check(type(value) is type(row["v"]) and value == row["v"], "Changed stock default: " + name + "." + field)
            check(all(row.get(k) for k in ("decision", "why", "proof_boundary")), "Missing reviewed decision")
    codex = plan["codex"]
    check(len(codex["top"]) == len(set(codex["top"])) == 106
          and len(codex["definitions"]) == len(dict(codex["definitions"])) == 230
          and len(codex["feature_records"]) == 255 and
          sum(bool(fields) for _, fields in codex["definitions"]) == 126
          and len({f["key"] for f in codex["feature_records"]}) == 255,
          "Incorrect version-locked Codex catalogue")
    check_catalogues(plan)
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
        payload = json.loads(text)
        names = payload["keys"] if isinstance(payload,dict) else payload
        if isinstance(payload,dict):
            decl=payload["declarations"]
            check(set(decl)==set(names) and all(set(row)=={"default","type_enum","meaning","deprecated","env_export","usage"}
                and all(re.fullmatch("[a-f0-9]{64}",value) for value in row.values()) for row in decl.values()),
                "Incomplete npm default/type/enum/semantic declarations")
            check(set(payload["critical"])=={"strictTls","proxyDefault","httpsProxyDefault","registryDefault","retryIsNumber"}
                  and all(payload["critical"].values()),"Reviewed npm security/transport defaults differ")
        check(type(names) is list and all(type(k) is str and re.fullmatch(r"[a-z_][a-z0-9_.-]*", k)
                                           for k in names), "Unexpected npm native config key")
        return {"config_keys": sorted(set(names))}
    return {
        "flags": sorted(set(re.findall(r"(?<![\w-])--?[A-Za-z?][A-Za-z0-9_-]*", text))),
        "documented_env": sorted(set(re.findall(r"(?m)^\s*((?:PYTHON|NODE|UV|AGY|COREPACK)_[A-Z0-9_]+|PYTHON[A-Z][A-Z0-9_]+)(?=\s|=|:)", text))),
    }


def package_help(root, manifest, plan, *, shared_only=False, semantic_details=None):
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
    automation = json.loads(member(root, files, "tool/automation/versions.json").read_bytes())
    check(automation["playwright"] == automation["playwrightMcp"] == plan["mcp"]["pinned"]
          == plan["scope"]["versions"]["playwright"]
          and automation["browser"]["version"] == plan["scope"]["versions"]["chromium"],
          "Browser or Playwright changed without parameter review")
    actual_core_versions = {"codex":manifest["codex_version"],"antigravity":manifest["antigravity"]["version"]}
    changed_cores = {kind for kind,value in actual_core_versions.items()
                     if value != plan["scope"]["versions"][kind]} if not shared_only else set()
    reports = {}
    settings=runpy.run_path(str(ROOT/"ci/ai-upgrade/settings.py"))
    details={}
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
                if kind=="npm":
                    actual=json.loads(text)["declarations"]
                    baseline=plan["npm_declarations"]
                    # The original static definitions were computed with the
                    # exact npm on Linux. Only OS-independent critical
                    # declaration fields are hard-compared cross-platform.
                    for key in baseline["stable_compare"]:
                        for field in ("default","type_enum"):
                            check(actual[key][field]==baseline["names"][key][field],
                                  "Reviewed npm transport declaration changed: "+key+"."+field)
                    details[kind+"."+label]=actual
                else:
                    # This captures actual public declarations/meaning,
                    # not just option names. The accepted names reference
                    # is still compared independently of semantic hashes.
                    details[kind+"."+label]={"declarations":settings["help_contract"](text,values["flags"]),
                        "normalized_help_sha256":hashlib.sha256(settings["normalize_prose"](text).encode()).hexdigest()}
            reports[kind] = data
            # Only names, never raw stdout, path values or environment values.
            print("R3_NATIVE_PARAMETER_NAMES " + kind + " " +
                  json.dumps(data, separators=(",", ":"), sort_keys=True), flush=True)
    reference = {k:v for k,v in plan["native_reference"]["names"].items() if k in reports}
    check_native_change(reference, reports, changed_cores)
    if semantic_details is not None:
        semantic_details.update(details)
    for group,value in details.items():
        print("R3_NATIVE_DECLARATION_HASHES "+group+" "+json.dumps(value,sort_keys=True,separators=(",",":")),flush=True)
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
        report["native_semantics"]={}
        report["native_help"] = package_help(args.native_root.resolve(), manifest, plan,
                                              shared_only=args.shared_only,semantic_details=report["native_semantics"])
    report["effect_boundary"] = "Native help recognises option names; independent loopback/real process tests and manual account limitations remain separate."
    if args.native_root and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            fields = sum(len(profile) for profile in plan["profiles"].values())
            summary.write("### 参数检查通过\n\n"
                          f"提交 `{manifest['source_commit']}`\n\n"
                          f"- 静态检查了 {fields} 项配置规则与默认值，"
                          f"扫描到 {len(report['environment'])} 个环境变量名。\n"
                          f"- 运行了 {len(report['native_help'])} 组原生帮助或配置枚举。"
                          "这一步核对名称与兼容边界。代理、浏览器和清理效果见对应测试步骤。\n")
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print("R3_PARAMETER_DECISIONS=PASS typed=35 codex_top=106 structured_defs=126 features=255 "
          "google_settings=41 google_flags=32 node_env=31 python_env=50 corepack_env=16 npm_keys=181 "
          "playwright_allowlist=27 native_declared_help=" + str(len(report.get("native_help", {}))) +
          " static_env_names=" + str(len(report["environment"])))


if __name__ == "__main__":
    main()
