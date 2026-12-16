"""Exercise the reciprocal cleanup/launcher locks in Windows, without deleting test files."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
LOCKS = (".codex-portable.instance.lock", ".antigravity.instance.lock", ".codex-browser.instance.lock")


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def kept_files(root):
    config = json.dumps({"model": "", "effort": "", "mode": "", "proxy": "http://127.0.0.1:1",
                         "workspace": ".", "screen": "always"}).encode()
    payload = {"antigravity/home/menu.json": config, "tmp/test-cleanup-probe.tmp": b"test temp",
               "logs/test-cleanup-probe.log": b"test log", "work/test-cleanup-probe.txt": b"test document"}
    for filename, data in payload.items():
        leaf = root / filename
        check(not leaf.exists(), "test input collides with archived content")
        leaf.parent.mkdir(parents=True, exist_ok=True)
        leaf.write_bytes(data)
    return payload


def unchanged(root, data):
    return all((root / n).read_bytes() == b for n,b in data.items())


def google_before_cleanup(root, env, harness, auth, probe, data):
    with harness["Console"](root, env, columns=512, codepage=936) as t:
        t.need("AI Portable")
        t.send("G")
        t.need("回车=开始会话")
        t.send("4")
        t.need("选择 [1] >")
        t.send("4")
        t.need("复制下方完整网址")
        auth["wait_current_attempt"](t, harness, probe)
        check(harness["held"](root / LOCKS[1]) and not harness["held"](root / LOCKS[0]),
              "the sole real running provider must be Google")
        rc = subprocess.run([str(harness["CMD"]), "/d", "/v:off", "/c", "清理缓存.bat", "-WhatIf", "-PreserveWork",
                             "-PreservePlugins", "-PreserveSkills"],
                            cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=55)
        out = rc.stdout + rc.stderr
        stages = tuple(x.decode("ascii") for x in re.findall(rb"CLEANUP_STOPPED stage=([A-Z_]+) code=[A-Za-z0-9_]+", out))
        notes = tuple(x.decode("ascii") for x in (b"CLEANUP_BAD_RUNTIME", b"CLEANUP_UNSAFE_RUNTIME",
                      b"Safety stop:", b"StartupCleanupFailed", b"Get-FileHash", b"being used by another process",
                      b"CLEANUP_PREVIEW", b"CLEANUP_CANCELLED", b"Exception", b"Process cannot access", b"CLEANUP_STOPPED")
                      if x in out)
        check(rc.returncode == 2 and stages == ("LOCK_GOOGLE",) and b"CLEANUP_PREVIEW" not in out,
              f"cleanup return did not match the positive lock: rc={rc.returncode}; stages={stages}; notes={notes}")
        check(unchanged(root, data) and harness["held"](root / LOCKS[1]) and not harness["held"](root / LOCKS[0]),
              "failed cleanup changed user-state fixtures or retained Codex's lock")
        print("PORTABLE_LOCK case=actual_google_manual_auth cleaner=stopped_before_preview "
              "google_still_waiting=True codex_lock_released=True", flush=True)
        # Closing the dedicated console ends the pending login without input.
    check(not any(harness["held"](root / name) for name in LOCKS), "closing the live provider left a lock")


def reverse(root, env, cleaner, harness, data):
    with cleaner["Console"](root, dict(env, AI_PUBLIC_MIXED_RESET="1"), columns=270, codepage=950) as reset:
        reset.need("CLEANUP_PREVIEW", timeout=70)
        reset.need("输入 RESET")
        check(all(harness["held"](root / name) for name in LOCKS), "the active preview does not reserve all package locks")
        with harness["Console"](root, env, columns=310, codepage=950) as rival:
            rival.need("AI Portable")
            rival.send("G")
            rival.need("[AGY-BUSY]")
            rival.need("AI Portable")
            rival.send("1")
            rival.need("包级锁文件。本次启动已取消")
            rival.need("Session ended with exit code 2")
            rival.send("")
            check(harness["k"].WaitForSingleObject(rival.proc.process, 16000) == 0,
                  "the rejected Codex fixture window did not close")
        check(unchanged(root, data) and all(harness["held"](root / name) for name in LOCKS),
              "failed launch modified the preview or any fixture")
        reset.send("")   # do not confirm deletion in this reciprocal-lock test
        reset.need("CLEANUP_CANCELLED")
        reset.finish()
    check(not any(harness["held"](root / name) for name in LOCKS) and unchanged(root, data),
          "cancelled preview retained locks or changed files")
    with harness["Console"](root, env, columns=310, codepage=950) as fresh:
        fresh.need("AI Portable")
        fresh.send("G")
        fresh.need("回车=开始会话")
        fresh.send("0")
        fresh.need("AI Portable")
        fresh.send("0")
        fresh.finish()
    check(not any(harness["held"](root / name) for name in LOCKS) and unchanged(root, data),
          "safe reopen changed user fixtures or left a lock")
    print("PORTABLE_LOCK case=active_preview launchers_blocked=True cancel_released=True "
          "normal_reopen=True original_files_unchanged=True", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    launcher = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    reset_fixture = runpy.run_path(str(HERE.with_name("factory-reset-closed-directory-recovery.py")))
    with tempfile.TemporaryDirectory(prefix="portable-active-cleaner-locks-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = launcher["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        data = kept_files(root)
        google_before_cleanup(root, env, launcher, auth, probe, data)
        reverse(root, env, reset_fixture["driver"](stage, base), launcher, data)
        check(not list(host.iterdir()) and not list(root.rglob("*oauth-token*")), "unexpected host profile or token")
        stage["assert_unchanged"](root, files)
    print("RESULT=LIVE_WINDOWS_CLEANUP_LOCKS; real manual auth waiting, no code, no confirmed deletion", flush=True)


if __name__ == "__main__":
    main()
