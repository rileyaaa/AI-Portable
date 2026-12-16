"""Metadata-only browser diagnostics on an actually staged Windows package."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


def cases(root, parent, host, originals, pipeline, helpers):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    args = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
            str(root / "tool/automation/start-browser.ps1")]
    env = helpers["fixture_environment"](host)
    installed = root / "b01/chrome.exe"
    parking = parent / "owned-original-chrome.exe"
    browser_state = root / "cache/browser"
    test_work = root / "work/browser-debug"

    def invoke(*flags):
        return subprocess.run(args + list(flags), cwd=root, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=55)

    def diagnose(tag, identity, browser_present):
        proc = invoke("-Check")
        try:
            body = json.loads(proc.stdout.decode("utf-8-sig"))
        except (UnicodeError, ValueError):
            body = {}
        raw = proc.stdout.decode("utf-8", errors="replace")
        fixed = [message for message in ("Required package path is missing.",
                    "Unexpected pinned browser layout.", "The variable", "Cannot bind argument",
                    "The running command stopped", "ItemNotFoundException", "PathNotFound",
                    "ParameterBindingValidationException", "Cannot find path") if message in raw]
        got = body.get("BrowserExecutableIdentity")
        print(f"BROWSER_META case={tag} rc={proc.returncode} identity={got if got in {'missing','pinned-mismatch','pinned-executable-verified'} else 'none'} "
              f"explicit_present={body.get('BrowserPresent')} fixed_codes={fixed}", flush=True)
        ok = (proc.returncode == 0 and got == identity and body.get("BrowserPresent") is browser_present and
              body.get("AutomaticStart") is False and Path(body.get("BrowserExecutable", "")) == installed)
        check(not browser_state.exists(), "metadata check initialized a browser profile")
        return ok

    original_work_exists = test_work.exists()
    before = diagnose("intact-default-workspace", "pinned-executable-verified", True)
    check(before, "full, freshly staged package may not inspect the default workspace")
    installed.rename(parking)
    try:
        absent = diagnose("missing-chrome-exe", "missing", False)
        # Exercise the same normal task entry, which must stop before launching
        # another browser or creating the profile when its only EXE is absent.
        refuse = invoke("-TaskAuthorized")
        refused = refuse.returncode != 0 and b"Required package path is missing." in refuse.stdout
        print(f"BROWSER_META launch_when_missing rc={refuse.returncode} expected_diagnostic={refused}", flush=True)
        check(refused and not browser_state.exists(), "missing binary activation did not fail closed")
        # A few ordinary non-executable bytes stand in for an interrupted
        # extraction; this case is metadata-only and never attempts execution.
        installed.write_bytes(b"incomplete extraction fixture")
        broken = diagnose("truncated-chrome-exe", "pinned-mismatch", True)
        check(absent and broken, "a supported preflight case gave the wrong status")
    finally:
        installed.unlink(missing_ok=True)
        parking.rename(installed)
    check(test_work.exists() is original_work_exists, "metadata controls created an optional work directory")
    pipeline["assert_unchanged"](root, originals)
    print("PASS intact, missing and truncated browser states distinguished before browser start; no fallback or profile", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    pipeline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-browser-missing-", dir=os.environ["RUNNER_TEMP"]) as folder:
        parent = Path(folder).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        sentinel = host / "untouched.txt"
        sentinel.write_bytes(b"unchanged")
        pipeline["download_baseline"](archive)
        originals = pipeline["stage_tree"](archive, root)
        cases(root, parent, host, originals, pipeline, helpers)
        check(sentinel.read_bytes() == b"unchanged" and
              not any(p.is_file() and p != sentinel for p in host.rglob("*")),
              "preflight touched the host fixture's files")
        print("PASS all shipped bytes restored in disposable workspace; no browser process or artifact", flush=True)


if __name__ == "__main__":
    main()
