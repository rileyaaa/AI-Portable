"""Run both pinned Windows CLIs via the normal BAT from a shortcut-like start folder.

The disposable package contains an ordinary Windows folder name with spaces,
Chinese, parentheses, ampersand, exclamation and brackets. Neither genuine
credentials nor a real account/session are requested.
"""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


SCRIPT = Path(__file__).resolve()
PROJECT = "資料 & 報表 (本機)! [A]"
BAT = "启动AI.bat"


def check(ok, notice):
    if not ok:
        raise AssertionError(notice)


def versions(root, host, helpers, profile_decoys):
    # A shortcut can start in an unrelated folder; using quoted endpoint and
    # a raw cmd.exe /s /c string exercises the actual BAT, not a test shim.
    cmd = helpers["CMD"]
    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    env.update(CODEX_HOME=str(host), GEMINI_HOME=str(host))
    target = root / BAT
    pin = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()
    for provider, expected in (("codex", b"0.177.3"), ("antigravity", pin)):
        line = f'"{cmd}" /d /v:off /s /c ""{target}" --{provider} --version"'
        with subprocess.Popen(line, executable=str(cmd), cwd=host, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
            try:
                visible = p.communicate(timeout=75)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(p.pid), "/t", "/f"],
                               check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
                raise AssertionError(f"{provider} fixture did not finish") from None
        flags = {"version": expected in visible, "safety": b"Safety stop" in visible,
                 "decoy": b"WRONG_HOST_SCRIPT" in visible, "login": b"https://accounts.google.com" in visible}
        check(p.returncode == 0 and flags["version"] and not any(flags[k] for k in ("safety","decoy","login")),
              f"active BAT in own ordinary punctuation path, {provider}: rc={p.returncode}; safe flags={flags}")
    check({item.name: item.read_bytes() for item in host.iterdir()} == profile_decoys,
          "shortcut start-in or inherited runtime data was used or modified")


def choose_or_observe(root, host, env, helpers, *, create):
    with helpers["Console"](root, env, columns=160, codepage=950) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("Google 设置")
        terminal.send("4")
        terminal.need("历史会话")
        if create:
            terminal.send("W")
            terminal.need("work 下的项目目录")
            terminal.send(PROJECT)
            terminal.need("已保存设置")
        terminal.need("工作目录：work/" + PROJECT)
        check("原工作目录已移动或不可用".encode() not in terminal.text and
              b"https://accounts.google.com/" not in terminal.text,
              "local workflow should not report a missing workspace or start login")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    helpers = runpy.run_path(str(SCRIPT.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-shortcut-test-", dir=os.environ["RUNNER_TEMP"]) as directory:
        scratch = Path(directory).resolve()
        root = scratch / "AI Portable & Logs (x64)! [中文]"
        moved = scratch / "AI 搬遷 & 便攜 (第二次)! [新]"
        host = scratch / "shortcut start here"
        host.mkdir()
        root.mkdir()
        decoys = {"run-ai.ps1": b"# WRONG_HOST_SCRIPT\r\n", "env.local.ps1": b"# Not the package config\r\n",
                  "unrelated.txt": b"Shortcut start-in test marker.\r\n"}
        for name, content in decoys.items():
            (host / name).write_bytes(content)
        helpers["fixture"](root, host, official=True)
        helpers["stage_real_codex"](root)

        versions(root, host, helpers, decoys)
        print("PASS both pinned native versions via published entry-point code from an unrelated Windows "
              "start folder; ordinary Chinese/punctuation package path, no fallback", flush=True)

        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        choose_or_observe(root, host, env, helpers, create=True)
        relative = Path("antigravity/home/menu.json")
        stored = (root / relative).read_bytes()
        workspace = Path("work") / PROJECT
        note = workspace / "測試報表.txt"
        original = "這是測試檔，不是帳號或權杖。\n".encode("utf-8")
        (root / note).write_bytes(original)
        check(json.loads(stored)["workspace"] == PROJECT, "relative workspace spelling changed before move")

        root.rename(moved)
        check(not root.exists(), "test-owned original location survived controlled relocation")
        versions(moved, host, helpers, decoys)
        choose_or_observe(moved, host, env, helpers, create=False)
        check((moved / relative).read_bytes() == stored and (moved / note).read_bytes() == original,
              "moving/reopening package rewrote settings or work file")
        check({item.name: item.read_bytes() for item in host.iterdir()} == decoys and
              not list((moved / "antigravity/home").rglob("*oauth-token*")) and
              not any((moved / "home" / name).exists() for name in ("auth.json","auth-browser.json","auth-account-json.json")),
              "opening these paths unexpectedly wrote host or authentication state")
        print("PASS moved same fixture: both genuine versions work; CP950 settings reopen the exact relative "
              "workspace without rewriting preferences, work file, host decoys or token slots", flush=True)
    check(not scratch.exists(), "test-owned shortcut paths were not reclaimed")
    print("PASS disposable shortcut/relocation validation reclaimed; no complete archive or artifacts", flush=True)


if __name__ == "__main__":
    main()

