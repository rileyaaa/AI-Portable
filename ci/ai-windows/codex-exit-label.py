"""Observe real Windows child outcomes without saying a completed CLI failed to start."""
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[2]
BAT = "启动AI.bat"
ORIGINAL = "d5800efcd158c85a97f5cd5ced8f48f62408776b"
OLD_MESSAGE = b"Failed to start. Check the selected runtime and settings."
NEUTRAL_MESSAGE = b"Session ended with exit code"
BAD_ARG = "--portable-test-no-such-option"


def check(ok, notice):
    if not ok:
        raise AssertionError(notice)


def launcher_versions():
    candidate = subprocess.check_output(["git", "cat-file", "blob", "HEAD:" + BAT],
                                        cwd=ROOT, timeout=20)
    nl = b"\r\n" if b"\r\n" in candidate else b"\n"
    old = nl.join((
        b'if not "%CODEX_EXIT_CODE%"=="0" (',
        b'  echo.',
        b'  echo [AI Portable] ' + OLD_MESSAGE,
        b'  if "%~1"=="" pause',
        b')', b'',
    ))
    current_start = b"rem Preserve the native status and diagnostics for commands with explicit arguments."
    current_end = b"exit /b %CODEX_EXIT_CODE%"
    check(candidate.count(current_start) == 1 and candidate.count(current_end) == 1,
          "reviewed old BAT mapping no longer exact")
    before = candidate[:candidate.index(current_start)] + old + candidate[candidate.index(current_end):]
    check(hashlib.sha1(f"blob {len(before)}\0".encode() + before).hexdigest() == ORIGINAL,
          "previous AI BAT must be the exact checked-in original")
    return before, candidate


def verify(root, host, helper):
    helper["fixture"](root, host, official=False)
    helper["stage_real_codex"](root)
    before, current = launcher_versions()
    launcher = root / BAT
    cmd = helper["CMD"]
    env = helper["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    # Disposable local values let the normal API-startup path build config.
    # The unknown argument is rejected by the real CLI before a model request.
    (root / "env.local.ps1").write_text(
        '$env:CODEX_AUTH_MODE="api"\n'
        '$env:OPENAI_API_KEY="test-only-portable-argument-marker"\n'
        '$env:CODEX_PROVIDER_MODE="custom_provider"\n'
        '$env:CODEX_BASE_URL="http://127.0.0.1:1/v1"\n'
        '$env:CODEX_STARTUP_INTERACTIVE="false"\n'
        '$env:CODEX_ENABLE_PLUGINS="false"\n'
        '$env:CODEX_DISABLE_APPS="true"\n',
        encoding="utf-8")

    def run(args, feed=None):
        with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", BAT, *args],
                              cwd=root, env=env, stdin=subprocess.PIPE if feed is not None else subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            try:
                output = child.communicate(input=feed, timeout=90)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
                raise AssertionError("disposable Windows child timed out") from None
            return child.returncode, output

    bad = ("--codex", "exec", BAD_ARG)
    try:
        launcher.write_bytes(before)
        old_rc, old = run(bad)
    finally:
        launcher.write_bytes(current)
    old_native = b"unexpected argument" in old.lower() and BAD_ARG.encode() in old
    check(old_rc == 2 and old_native and OLD_MESSAGE in old,
          f"expected actual native argument rejection to be mislabeled by the old BAT: rc={old_rc}; native={old_native}")
    print("PASS old exact Windows BAT reproduced misleading startup failure after original Codex had run", flush=True)

    code, data = run(bad)
    native = b"unexpected argument" in data.lower() and BAD_ARG.encode() in data
    check(code == old_rc and native and OLD_MESSAGE not in data and NEUTRAL_MESSAGE not in data,
          f"explicit command should preserve its own error and exit value only: rc={code}; native={native}")
    print(f"PASS real Codex retains native argument error and exit {code}; explicit BAT adds no false startup warning",
          flush=True)

    # The normal product startup gate remains, with no app launched. Only
    # temporary files we created are moved to exercise the missing-file case.
    dispatcher = root / "run-ai.ps1"
    workspace_copy = root / "fixture-owned-dispatcher.ps1"
    dispatcher.rename(workspace_copy)
    try:
        code, data = run(("--codex", "--version"))
    finally:
        workspace_copy.rename(dispatcher)
    check(code == 3 and b"Safety stop: required script is missing" in data and b"codex-cli" not in data,
          "actual pre-start missing-dispatcher error no longer reported")
    print("PASS real pre-start safety message and code 3 stay unchanged", flush=True)

    # An inert local adapter only tests the picker/pause contract. It
    # deliberately exits 37; this is not a test of a provider or sign-in.
    codex = root / "run-codex.ps1"
    original = codex.read_bytes()
    try:
        codex.write_text("Write-Output 'fixture session finished'; exit 37\n", encoding="utf-8-sig")
        code, data = run((), feed=b"1\r\n\r\n")
        check(code == 37 and b"fixture session finished" in data and
              NEUTRAL_MESSAGE+b" 37" in data and OLD_MESSAGE not in data,
              f"picker no longer shows a truthful reason before closing: rc={code}")
    finally:
        codex.write_bytes(original)
    check(not list(host.iterdir()) and not any((root / name).exists()
              for name in ("home/auth-browser.json", "home/auth-account-json.json", "antigravity/home")),
          "argument or dispatcher fixture unexpectedly changed account/host state")
    print("PASS no-argument picker shows neutral exit code before closing (inert adapter), no account touched", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows required")
    helpers = runpy.run_path(str(SCRIPT.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-exit-label-", dir=os.environ["RUNNER_TEMP"]) as owned:
        scratch = Path(owned)
        root, host = scratch / "AI Portable 退出測試", scratch / "absent-host-state"
        root.mkdir()
        host.mkdir()
        verify(root, host, helpers)
    check(not scratch.exists(), "test-fixture working files not removed")
    print("PASS fixture reclaimed; no external model request or artifacts", flush=True)


if __name__ == "__main__":
    main()

