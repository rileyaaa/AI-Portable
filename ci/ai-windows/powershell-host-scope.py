"""Attribute an ordinary empty Windows profile path without running Chromium."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


SOURCE = Path(__file__).resolve().parents[2]


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def stage(root):
    for name in ("env.ps1", "tool/automation/start-browser.ps1",
                 "tool/automation/portable-automation.ps1", "tool/automation/versions.json"):
        blob = subprocess.run(["git", "cat-file", "blob", "HEAD:" + name], cwd=SOURCE,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        check(blob.returncode == 0 and 0 < len(blob.stdout) <= 1 << 20, "public source unavailable")
        write(root / name, blob.stdout)
    for name in ("tool/node/node.exe",
                 "tool/automation/playwright/node_modules/playwright-core/browsers.json",
                 "tool/automation/playwright/node_modules/playwright-core/lib/coreBundle.js",
                 "tool/automation/playwright/node_modules/playwright-core/lib/utilsBundle.js",
                 "tool/automation/playwright/node_modules/playwright/index.js"):
        # -Check validates these paths, never executes them. Missing Chromium
        # is deliberate and its exact detector response is asserted below.
        write(root / name, b"inert path-only stage; not an executable")
    check(not (root / "b01/chrome.exe").exists(), "browser should be absent from metadata-only fixture")


def examine(host, tag):
    check((host / "unrelated.txt").read_bytes() == b"unchanged", "unrelated fixture file was modified")
    entries = [p for p in host.rglob("*") if p != host / "unrelated.txt"]
    novel_dir = [p.relative_to(host).as_posix().casefold() for p in entries if p.is_dir()]
    files = sum(p.is_file() for p in entries)
    stock = set(novel_dir) == {"appdata", "appdata/roaming"}
    print(f"HOST_SCOPE case={tag} roaming_only={stock} dirs={len(novel_dir)} extra_files={files}", flush=True)
    check(not files, "one of these controls created an actual file in the fake profile")
    return stock, len(novel_dir)


def compare(root, parent):
    sysroot = Path(os.environ["SystemRoot"]) / "System32"
    cmd = sysroot / "cmd.exe"
    ps = sysroot / "WindowsPowerShell/v1.0/powershell.exe"
    prefix = [str(ps), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)",
        "COMMONPROGRAMFILES", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
        "PROCESSOR_IDENTIFIER", "COMPUTERNAME", "USERNAME", "OS", "PATH", "GITHUB_ACTIONS",
    }}
    metadata = root / "tool/automation/start-browser.ps1"
    plain = root / "minimal.ps1"
    plain.write_text('[Console]::WriteLine("BARE_FILE_OK")\n', encoding="utf-8")
    parse = root / "minimal-json.ps1"
    parse.write_text("$null = Get-Item -LiteralPath $PSCommandPath\n"
                     "$null = Get-Content -LiteralPath './tool/automation/versions.json' -Raw | ConvertFrom-Json\n"
                     "[Console]::WriteLine('BARE_JSON_OK')\n", encoding="utf-8")
    pairs = [
        ("cmd", [str(cmd), "/d", "/c", "echo", "BARE_CMD_OK"], b"BARE_CMD_OK", {}),
        ("powershell-command", prefix + ["-Command", "[Console]::WriteLine('BARE_PS_OK')"], b"BARE_PS_OK", {}),
        ("powershell-file", prefix + ["-File", str(plain)], b"BARE_FILE_OK", {}),
        ("powershell-json", prefix + ["-File", str(parse)], b"BARE_JSON_OK", {}),
        ("project-check", prefix + ["-File", str(metadata), "-Check"], b'"BrowserPresent":  false', {}),
        ("project-check-no-module-cache", prefix + ["-File", str(metadata), "-Check"],
         b'"BrowserPresent":  false', {"PSModuleAnalysisCachePath": "NUL"}),
    ]
    results = {}
    for name, args, marker, overrides in pairs:
        host = parent / name
        host.mkdir()
        (host / "unrelated.txt").write_bytes(b"unchanged")
        scoped = {key: str(host) for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP")}
        child = subprocess.run(args, cwd=root, env={**env, **scoped, **overrides}, stdin=subprocess.DEVNULL,
                               stderr=subprocess.STDOUT, stdout=subprocess.PIPE, timeout=45)
        if name.startswith("project"):
            parsed = None
            if child.returncode == 0:
                try:
                    parsed = json.loads(child.stdout.decode("utf-8-sig"))
                except (UnicodeError, ValueError):
                    pass
            ok = bool(parsed and parsed["BrowserPresent"] is False
                      and parsed["BrowserExecutableIdentity"] == "missing" and parsed["AutomaticStart"] is False)
        else:
            ok = marker in child.stdout
        check(child.returncode == 0 and ok, f"control {name} failed, rc={child.returncode}")
        results[name] = examine(host, name)
    if results["cmd"][1] == 0 and any(results[name][0] for name in ("powershell-command", "powershell-file")):
        print("PASS ordinary Windows PowerShell can create the same empty roaming folders without any project or browser code",
              flush=True)
    else:
        print("OBSERVED the controls do not establish PowerShell startup as a sufficient condition; no product attribution",
              flush=True)
    check(not (root / "cache/browser").exists(), "metadata check initialized the browser profile")
    print("PASS actual project -Check reported browser missing, never launched a runtime and generated no browser profile", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    with tempfile.TemporaryDirectory(prefix="ai-powershell-scope-", dir=os.environ["RUNNER_TEMP"]) as scratch:
        parent = Path(scratch).resolve()
        root, profiles = parent / "AI Portable", parent / "fixture profiles"
        root.mkdir()
        profiles.mkdir()
        stage(root)
        compare(root, profiles)


if __name__ == "__main__":
    main()
