"""Pinned Google CLI logout/recovery on a genuinely empty Windows profile."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def windows_case(root, host, helpers):
    cmd = helpers["CMD"]
    env = helpers["fixture_environment"](host)
    old_workspace = root / "work" / "需要移動的工作"
    new_workspace = root / "work" / "已移動的工作"
    old_workspace.mkdir(parents=True)
    note = old_workspace / "local-note.txt"
    note.write_bytes(b"fixture project stays intact after relocation")
    old_workspace.rename(new_workspace)

    agy_home = root / "antigravity/home"
    agy_home.mkdir(parents=True)
    prefs = agy_home / "menu.json"
    original = json.dumps(
        {"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1",
         "workspace": old_workspace.name, "screen": "default"},
        ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    prefs.write_bytes(original)
    codex = root / "home/auth-browser.json"
    codex.parent.mkdir(parents=True)
    codex.write_bytes(b"unrelated inert Codex slot; not a credential")
    sentinel = host / "unrelated-file.txt"
    sentinel.write_bytes(b"unrelated and unchanged")
    signed_out = "尚未登录 Google 官方账号"
    attempt_done = "已退出 Google 账号"
    cannot_confirm = "无法确认已退出 Google 账号"

    outcomes = []
    with helpers["Console"](root, env, columns=125, codepage=950) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("原工作目录已移动或不可用")
        terminal.send("4")
        terminal.need("选择 [1] > ")
        terminal.send("5")
        terminal.need(signed_out)
        terminal.need("选择 [1] > ")
        terminal.send("7")
        terminal.need("退出当前 Google 账号")
        terminal.send("n")
        terminal.need("选择 [1] > ")
        check(attempt_done.encode() not in terminal.text[terminal.mark:]
              and cannot_confirm.encode() not in terminal.text[terminal.mark:],
              "declining confirmation nevertheless called account logout")
        for _ in range(2):
            terminal.send("7")
            terminal.need("退出当前 Google 账号")
            terminal.send("y")
            result, _ = terminal.need_one([attempt_done, cannot_confirm, "系统调用失败"])
            outcomes.append(result == attempt_done)
            terminal.need("选择 [1] > ")
        terminal.send("5")
        terminal.need(signed_out)
        terminal.need("选择 [1] > ")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
        check(b"https://accounts.google.com/" not in terminal.text
              and b"[AGY-AUTH-EXIT]" not in terminal.text,
              "the menu attempted sign-in while leaving the account")
    argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "login", "--status"]
    status = subprocess.run(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=35)
    check(status.returncode == 1 and signed_out.encode() in status.stdout,
          "the next actual launcher did not report the converged no-account state")
    check(prefs.read_bytes() == original and not old_workspace.exists() and
          (new_workspace / note.name).read_bytes() == b"fixture project stays intact after relocation",
          "logout modified preferences, restored a moved folder, or changed project contents")
    check(codex.read_bytes() == b"unrelated inert Codex slot; not a credential" and
          sentinel.read_bytes() == b"unrelated and unchanged" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "Google logout wrote outside its ordinary no-account profile")
    check(not any(agy_home.rglob("*oauth-token*")) and
          not helpers["held"](root / ".antigravity.instance.lock"),
          "logout or restart left an unexpected account slot or live lock")
    print(f"AGY_LOGOUT already_signed_out confirmations={outcomes} next_status={status.returncode} "
          "auth_not_started=yes prefs_preserved=yes moved_project_preserved=yes", flush=True)
    check(all(outcomes), "already-signed-out Google logout falsely reports an unconfirmed failure")
    print("PASS real Google logout is repeatable and available even when the saved work directory moved", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-google-logout-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host = base / "AI Portable", base / "fake-host"
        root.mkdir()
        host.mkdir()
        helpers["fixture"](root, host, official=True)
        windows_case(root, host, helpers)


if __name__ == "__main__":
    main()
