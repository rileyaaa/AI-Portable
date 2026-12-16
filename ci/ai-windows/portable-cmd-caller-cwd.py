"""Compare the exact normal Windows BAT when called from an existing CMD."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "启动AI.bat"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "74a2115046f343d30487d6b7e16c56e78b523964"
EDITS = [["cd /d \"%~dp0\"\r\nif errorlevel 1 exit /b 3\r\n","rem Preserve the caller's working directory when this BAT returns to an existing CMD.\r\npushd .\r\nif errorlevel 1 exit /b 3\r\ncd /d \"%~dp0\"\r\nif errorlevel 1 goto RestoreCallerOnBootstrapFailure\r\n"],["  echo [AI Portable] Safety stop: required script is missing: \"%~dp0run-ai.ps1\"\r\n  exit /b 3","  echo [AI Portable] Safety stop: required script is missing: \"%~dp0run-ai.ps1\"\r\n  goto RestoreCallerOnBootstrapFailure"],["  echo [AI Portable] Safety stop: target script is a reparse point: \"%~dp0run-ai.ps1\"\r\n  exit /b 3","  echo [AI Portable] Safety stop: target script is a reparse point: \"%~dp0run-ai.ps1\"\r\n  goto RestoreCallerOnBootstrapFailure"],["      echo [AI Portable] Safety stop: package directory is a reparse point: \"%~dp0%%~D\"\r\n      exit /b 3","      echo [AI Portable] Safety stop: package directory is a reparse point: \"%~dp0%%~D\"\r\n      goto RestoreCallerOnBootstrapFailure"],["if not \"%ERRORLEVEL%\"==\"0\" exit /b 3\r\n:ChooseAI","if not \"%ERRORLEVEL%\"==\"0\" goto RestoreCallerOnBootstrapFailure\r\n:ChooseAI"],["exit /b %CODEX_EXIT_CODE%\r\n:InvalidSystemEngine","popd\r\nexit /b %CODEX_EXIT_CODE%\r\n:RestoreCallerOnBootstrapFailure\r\npopd\r\nexit /b 3\r\n:InvalidSystemEngine"]]
DRIVER = r"""@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "ERRORLEVEL="
pushd "%AI_FIX_CALLER%"
if errorlevel 1 exit /b 88
if "%~1"=="exit" goto LeavePicker
call "%AI_FIX_ENTRY%" --%1 --version
goto ReadResult
:LeavePicker
call "%AI_FIX_ENTRY%"
:ReadResult
set "_status=%ERRORLEVEL%"
if /i "%CD%"=="%AI_FIX_CALLER%" (echo CALLER_FOLDER_SAME) else echo CALLER_FOLDER_CHANGED
popd
if /i "%CD%"=="%AI_FIX_STACK%" (echo CALLER_STACK_SAME) else echo CALLER_STACK_CHANGED
exit /b %_status%
"""


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def trial(driver, env, stack, cmd, phase, case, native, want, same):
    if case != "exit":
        args = [str(cmd), "/d", "/v:off", "/c", str(driver), case]
        result = subprocess.run(args, cwd=stack, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=105)
    else:
        args = [str(cmd), "/d", "/v:off", "/c", str(driver), case]
        result = subprocess.run(args, cwd=stack, env=env, input=b"0\r\n", stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=105)
    output = result.stdout
    flags = dict(rc=result.returncode, expected_output=native in output, cwd=b"CALLER_FOLDER_SAME" in output,
                 stack=b"CALLER_STACK_SAME" in output, no_browser=b"https://accounts.google.com/" not in output)
    print(f"CMD_CALLER_CWD phase={phase} case={case} values={flags}", flush=True)
    check(result.returncode == want and flags["expected_output"] and flags["no_browser"]
          and flags["cwd"] == same and flags["stack"], "Windows real BAT caller state: " + phase + "/" + case)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-ai-cwd-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, stack, caller = base / "包 & Portable ! [x64]", base / "stack", base / "caller & 報表 !"
        stack.mkdir()
        caller.mkdir()
        (caller / "stable.txt").write_bytes(b"owned isolated caller\r\n")
        host = base / "fixture profiles"
        host.mkdir()
        archive = base / "existing-public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
            env.pop(key, None)
        env.update(AI_FIX_CALLER=str(caller), AI_FIX_STACK=str(stack), AI_FIX_ENTRY=str(root / PRODUCT))
        driver = base / "call-entry.bat"
        driver.write_bytes(DRIVER.replace("\n", "\r\n").encode("ascii"))
        product = root / PRODUCT
        original = product.read_bytes()
        check(blob(original) == OLD, "original BAT was not the verified source")
        revised = original
        for before, after in EDITS:
            before, after = before.encode("utf-8"), after.encode("utf-8")
            check(revised.count(before) == 1, "candidate patch anchor changed")
            revised = revised.replace(before, after, 1)
        pin = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()
        for phase, same in (("baseline", False), ("candidate", True)):
            if same:
                product.write_bytes(revised)
            trial(driver, env, stack, win["CMD"], phase, "codex", b"0.177.3", 0, same)
            trial(driver, env, stack, win["CMD"], phase, "antigravity", pin, 0, same)
            trial(driver, env, stack, win["CMD"], phase, "exit", b"AI Portable", 0, same)
            entry = root / "run-ai.ps1"
            held = root / "run-ai-test-held.ps1"
            entry.rename(held)
            try:
                trial(driver, env, stack, win["CMD"], phase, "codex", b"required script is missing", 3, same)
            finally:
                held.rename(entry)
        check(list(stack.iterdir()) == [] and [p.name for p in caller.iterdir()] == ["stable.txt"]
              and (caller / "stable.txt").read_bytes() == b"owned isolated caller\r\n",
              "owned unrelated working directory changed")
        check(not list((root / "antigravity/home").rglob("*oauth-token*"))
              and not any((root / "home" / name).exists() for name in
                          ("auth.json", "auth-browser.json", "auth-account-json.json")),
              "standalone diagnostics or picker exit produced any account state")
        files[PRODUCT] = item(revised)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
            lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CWD_PRODUCT_RECEIPT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    check(not base.exists(), "owned temporary Windows tree was not removed")
    print("PASS original shifted the existing CMD on all four exits; candidate keeps the original "
          "directory/stack and version, picker exit and safety-failure statuses", flush=True)


if __name__ == "__main__":
    main()
