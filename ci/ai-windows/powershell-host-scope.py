"""Attribute an ordinary empty Windows profile path without running Chromium."""
import os
from pathlib import Path
import subprocess
import tempfile


def check(ok, message):
    if not ok:
        raise AssertionError(message)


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
    plain = root / "minimal.ps1"
    plain.write_text('[Console]::WriteLine("BARE_FILE_OK")\n', encoding="utf-8")
    pairs = [
        ("cmd", [str(cmd), "/d", "/c", "echo", "BARE_CMD_OK"], b"BARE_CMD_OK", {}),
        ("powershell-command", prefix + ["-Command", "[Console]::WriteLine('BARE_PS_OK')"], b"BARE_PS_OK", {}),
        ("powershell-file", prefix + ["-File", str(plain)], b"BARE_FILE_OK", {}),
        ("powershell-command-no-module-cache", prefix + ["-Command", "[Console]::WriteLine('BARE_PS_OK')"],
         b"BARE_PS_OK", {"PSModuleAnalysisCachePath": "NUL"}),
    ]
    results = {}
    for name, args, marker, overrides in pairs:
        host = parent / name
        host.mkdir()
        (host / "unrelated.txt").write_bytes(b"unchanged")
        scoped = {key: str(host) for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP")}
        child = subprocess.run(args, cwd=root, env={**env, **scoped, **overrides}, stdin=subprocess.DEVNULL,
                               stderr=subprocess.STDOUT, stdout=subprocess.PIPE, timeout=45)
        check(child.returncode == 0 and marker in child.stdout, f"control {name} failed, rc={child.returncode}")
        results[name] = examine(host, name)
    if results["cmd"][1] == 0 and all(results[name][0] for name in ("powershell-command", "powershell-file")):
        print("PASS Windows PowerShell alone reproduced the empty folders in both controls, without browser or project code",
              flush=True)
    else:
        print("OBSERVED this Windows runner differs from the earlier reported empty folders", flush=True)
    print("MODULE_CACHE_NONE also_creates_roaming_folders=" + str(results["powershell-command-no-module-cache"][0]),
          flush=True)
    check(list(root.iterdir()) == [plain], "bare shell wrote an unrelated working-directory entry")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    with tempfile.TemporaryDirectory(prefix="ai-powershell-scope-", dir=os.environ["RUNNER_TEMP"]) as scratch:
        parent = Path(scratch).resolve()
        root, profiles = parent / "AI Portable", parent / "fixture profiles"
        root.mkdir()
        profiles.mkdir()
        compare(root, profiles)


if __name__ == "__main__":
    main()
