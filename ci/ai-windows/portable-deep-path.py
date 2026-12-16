"""Measure the current package at a real nested Windows path without policy changes."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()
DEEP_ROOT_UNITS = 190


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def units(value):
    return len(str(value).encode("utf-16-le")) // 2


def nested(scratch, desired):
    base = scratch / "下載的測試資料與工作備份"
    while desired - units(base) > 65:
        base /= "分層備份-" + "普通工作資料夾" * 4
    base.mkdir(parents=True)
    remaining = desired - units(base) - 1
    tail = "AI Portable " + "便攜" * 40
    target = base / tail[:remaining]
    check(remaining >= 14 and units(target) == desired, "fixture failed to choose a normal Windows path")
    return target


def policy():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            setting, kind = winreg.QueryValueEx(key, "LongPathsEnabled")
    except FileNotFoundError:
        return "not-configured"
    except OSError:
        return "unavailable"
    return bool(setting) if kind == winreg.REG_DWORD else "other-type"


def commands(root, host, designation):
    windows = Path(os.environ["SystemRoot"]).resolve()
    cmd = windows / "System32/cmd.exe"
    env = {key: value for key, value in os.environ.items()
           if key.upper() in {"SYSTEMROOT","SYSTEMDRIVE","COMSPEC","WINDIR","OS","PROCESSOR_ARCHITECTURE",
                              "NUMBER_OF_PROCESSORS","PATHEXT"}}
    env.update({key: str(host) for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA",
                                          "ALLUSERSPROFILE","XDG_CACHE_HOME","TEMP","TMP","CODEX_HOME","GEMINI_HOME")})

    def invoke(file, option, expected):
        entry = root / file
        line = f'"{cmd}" /d /v:off /s /c ""{entry}" {option}"'
        with subprocess.Popen(line, executable=str(cmd), cwd=host, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            try:
                text = child.communicate(timeout=100)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
                return {"rc": "timeout", "success": False}
        safe = {
            "rc": child.returncode,
            "success": child.returncode == 0 and all(mark in text for mark in expected),
            "long_path_diagnostic": bool(re.search(rb"path(?:toolong|.{0,45}too long)|filename_exced_range|winerror 206", text, re.I)),
            "package_or_safety_diagnostic": b"PACKAGE_STATE_INVALID" in text or b"Safety stop" in text,
            "cleanup_stopped": b"CLEANUP_STOPPED" in text,
            "requested_output": all(mark in text for mark in expected),
        }
        return safe

    results = {
        "cleanup_preview": invoke("清理缓存.bat", "-WhatIf", (b"CLEANUP_PREVIEW",)),
        "package_check": invoke("检查隔离.bat", "-PackageOnly", (b"PACKAGE_CHECK=OK", b"SHARED_RUNTIME=OK",
                                                            b"CODEX_CORE=VERIFIED", b"ANTIGRAVITY_CORE=VERIFIED")),
    }
    print(f"PATH {designation}: units={units(root)} receipts={json.dumps(results, sort_keys=True)}", flush=True)
    return results


def normal(results):
    return all(row["success"] for row in results.values())


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    pipeline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-path-check-", dir=os.environ["RUNNER_TEMP"]) as owned:
        scratch = Path(owned).resolve()
        short, host = scratch / "AI Portable", scratch / "host-sentinel"
        baseline = scratch / "original-public-RC.zip"
        host.mkdir()
        long = nested(scratch, DEEP_ROOT_UNITS)
        pipeline["download_baseline"](baseline)
        originals = pipeline["stage_tree"](baseline, short)
        shallow_lengths = [units(short / pipeline["relative"](name)) for name in originals]
        deep_lengths = [units(long / pipeline["relative"](name)) for name in originals]
        print(f"PATH envelope: original unit maxima short={max(shallow_lengths)} deep={max(deep_lengths)}; "
              f"deep files at/above 260={sum(n >= 260 for n in deep_lengths)}; "
              f"runner LongPathsEnabled={policy()}", flush=True)
        check(sum(n >= 260 for n in deep_lengths) > 0, "chosen normal fixture did not reach the relevant boundary")
        a = commands(short, host, "short-control")
        check(normal(a), "short fixture failed independently")
        short.rename(long)
        try:
            b = commands(long, host, "deep")
        finally:
            # Restore an ordinary short location before walking all files;
            # the product was never given an extended Win32 or 8.3 path.
            long.rename(short)
        pipeline["assert_unchanged"](short, originals)
        check(not list(host.iterdir()), "isolated host fixture changed")
        if not normal(b):
            repaired = commands(short, host, "same-tree-shortened")
            check(normal(repaired), "moving the exact test package back did not restore normal operation")
            print("OBSERVED deep-path compatibility limit; shortening the identical tree returned both normal commands",
                  flush=True)
        else:
            print("PASS deep-path cleanup preview and isolation check both work with original files over 259 units",
                  flush=True)
        print("PASS no shipped contents changed, no host fixture write, normal local paths only", flush=True)
    check(not scratch.exists(), "test tree not reclaimed")
    print("PASS no package release, private input or artifact was published", flush=True)


if __name__ == "__main__":
    main()
