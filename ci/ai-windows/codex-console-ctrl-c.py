"""Interrupt a real native Codex exec in a dedicated disposable Windows console."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import uuid


HERE = Path(__file__).resolve()
MODEL = "portable-dedicated-console-fixture"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def signal_fixture(pid):
    # The parent created this process in a new console. Keep the signal out of
    # the runner shell and any concurrent job; only enter that child's console.
    root = Path.cwd()
    binding = json.loads((root / ".test-owned-console.json").read_text(encoding="utf-8"))
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true" and
          binding == {"target_pid": pid, "nonce": os.environ["AI_PORTABLE_FIXTURE_CONSOLE_NONCE"]},
          "no owned test console binding")
    win = ctypes.WinDLL("kernel32", use_last_error=True)
    win.AttachConsole.argtypes = [wintypes.DWORD]
    win.AttachConsole.restype = wintypes.BOOL
    win.FreeConsole.restype = wintypes.BOOL
    win.GetConsoleProcessList.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
    win.GetConsoleProcessList.restype = wintypes.DWORD
    win.SetConsoleCtrlHandler.argtypes = [ctypes.c_void_p, wintypes.BOOL]
    win.SetConsoleCtrlHandler.restype = wintypes.BOOL
    win.GenerateConsoleCtrlEvent.argtypes = [wintypes.DWORD, wintypes.DWORD]
    win.GenerateConsoleCtrlEvent.restype = wintypes.BOOL
    win.FreeConsole()
    check(win.AttachConsole(pid), "could not attach to the dedicated child console")
    try:
        ids = (wintypes.DWORD * 32)()
        n = win.GetConsoleProcessList(ids, len(ids))
        check(1 < n <= len(ids) and pid in ids[:n] and os.getpid() in ids[:n],
              "signal helper was not on the test child's isolated console")
        check(win.SetConsoleCtrlHandler(None, True), "signal helper could not opt out of its own Ctrl+C event")
        check(win.GenerateConsoleCtrlEvent(0, 0), "Windows did not generate Ctrl+C in the owned console")
        time.sleep(.40)
    finally:
        win.FreeConsole()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    streams = runpy.run_path(str(HERE.with_name("codex-interactive-cancel.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    cmd = native["CMD"]

    with tempfile.TemporaryDirectory(prefix="ai-codex-console-interrupt-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        scratch = Path(tmp).resolve()
        root, host = scratch / "AI Portable", scratch / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        env = native["fixture_environment"](host)
        sentinel = host / "unrelated.txt"
        sentinel.write_bytes(b"owned test-only host data\n")
        config = root / "env.local.ps1"
        work = root / "work"

        with streams["api"](common, MODEL) as (endpoint, requests, first_chunk, closed):
            options = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                       "CODEX_MODEL": MODEL, "CODEX_REASONING_EFFORT": "low",
                       "CODEX_BASE_URL": endpoint, "CODEX_PROVIDER_MODE": "custom_provider",
                       "CODEX_STARTUP_INTERACTIVE": "false", "CODEX_PROXY_ENABLED": "false",
                       "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true"}
            cfg = "".join(f'$env:{key}="{value}"\n' for key, value in options.items()).encode()
            config.write_bytes(cfg)

            def command(name, prompt):
                return [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                        "--skip-git-repo-check", "--json", "--output-last-message", name, prompt]

            def stop_owned(child):
                if child.poll() is None:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=8)

            with subprocess.Popen(command("cancelled.txt", streams["FIRST"]), cwd=root, env=env,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  creationflags=subprocess.CREATE_NEW_CONSOLE) as child:
                try:
                    check(first_chunk.wait(45) and not closed.is_set()
                          and native["held"](root / ".codex-portable.instance.lock"),
                          "the real exec did not reach a held-open stream")
                    nonce = uuid.uuid4().hex
                    bind = root / ".test-owned-console.json"
                    bind.write_text(json.dumps({"target_pid": child.pid, "nonce": nonce}), encoding="utf-8")
                    try:
                        delegated = subprocess.run([sys.executable, "-I", "-B", str(HERE), "--send-owned-ctrl-c",
                                                    str(child.pid)], cwd=root,
                                                   env=dict(env, AI_PORTABLE_FIXTURE_CONSOLE_NONCE=nonce,
                                                            GITHUB_ACTIONS="true"),
                                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                   stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
                                                   timeout=10, check=False)
                        check(delegated.returncode == 0, "the dedicated Windows control-event helper did not send Ctrl+C")
                    finally:
                        bind.unlink(missing_ok=True)
                    check(closed.wait(17), "the held native Windows request did not close after Ctrl+C")
                    print("CONSOLE_CTRL_C held native HTTP stream closed after the owned console signal", flush=True)
                    try:
                        raw = child.communicate(timeout=15)[0]
                    except subprocess.TimeoutExpired:
                        raise AssertionError("HTTP cancellation succeeded but the original BAT did not exit") from None
                    output = work / "cancelled.txt"
                    print(f"CONSOLE_CTRL_C exit={child.returncode} final_answer_nonempty={output.is_file() and output.stat().st_size > 0}",
                          flush=True)
                    check(child.returncode != 0 and b'"turn.completed"' not in raw
                          and (not output.exists() or not output.read_bytes()), "canceled command reported a successful result")
                finally:
                    stop_owned(child)

            check(not native["held"](root / ".codex-portable.instance.lock"), "normal cancellation retained the package lock")
            follow = subprocess.run(command("after.txt", streams["NEXT"]), cwd=root, env=env,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    timeout=70, check=False)
            check(follow.returncode == 0, "the next BAT command did not start successfully")
            common["assert_receipts"](follow.stdout, work / "after.txt", want_success=True)
            check(requests.qsize() == 2 and [requests.get_nowait(), requests.get_nowait()]
                  == [streams["FIRST"], streams["NEXT"]], "unexpected or extra owned requests")

        check(not native["held"](root / ".codex-portable.instance.lock") and config.read_bytes() == cfg
              and sentinel.read_bytes() == b"owned test-only host data\n"
              and not any(p.is_file() and p != sentinel for p in host.rglob("*"))
              and not any((root / item).exists() for item in ("home/auth-browser.json", "home/auth-account-json.json",
                                                           "antigravity/home")), "cancellation affected shared state")
        print("PASS real Windows console Ctrl+C released the request and package lock; new native BAT request worked",
              flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--send-owned-ctrl-c":
        signal_fixture(int(sys.argv[2]))
    else:
        main()
