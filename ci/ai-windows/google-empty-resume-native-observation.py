"""Observe the real Windows Antigravity resume menu with no local conversations."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="native-agy-empty-resume-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        root, host = Path(tmp) / "portable", Path(tmp) / "unrelated"
        root.mkdir()
        host.mkdir()
        helpers["fixture"](root, host, official=True)
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        raw = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
        pref.write_bytes(raw)
        env = helpers["fixture_environment"](host)
        exe = [str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"]
        listed = subprocess.run([*exe, "conversations", "list", "--limit", "1"], cwd=root,
                                env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        reply = (listed.stdout + b"\n" + listed.stderr).splitlines()
        safe_native_empty = [
            line.strip().decode("ascii") for line in reply
            if re.fullmatch(rb"\s*No (?:(?:saved|local) )?(?:conversations|sessions)"
                            rb"(?: (?:found|available|to display|yet))?[.!]?\s*", line, re.I)
        ]
        print("AGY_RESUME_EMPTY_NATIVE " + json.dumps({"rc": listed.returncode,
              "recognized_zero_text": safe_native_empty, "stderr_is_empty": not bool(listed.stderr.strip()),
              "lines": len(reply)}, sort_keys=True), flush=True)
        check(listed.returncode == 0 and bool(safe_native_empty), "native no-history reply was not positively identified")
        with helpers["Console"](root, env, columns=512, codepage=936) as term:
            term.need("AI Portable")
            term.send("G")
            term.need("更多：历史、账号")
            term.send("4")
            term.need("选择 [1]")
            term.send("2")
            marker, _ = term.need_one(["粘贴时此窗口不回显字符", "没有可继续的历史会话", "尚未登录"], timeout=45)
            requested_oauth = marker == "粘贴时此窗口不回显字符"
            if requested_oauth:
                term.need_google_link(probe["has_google_signin_url"])
            print("AGY_RESUME_EMPTY_UI " + json.dumps({"requested_native_oauth": requested_oauth,
                  "recognized_empty_result": marker == "没有可继续的历史会话"}, sort_keys=True), flush=True)
            # Close only this owned console. Never copy, open or submit the URL.
        check(pref.read_bytes() == raw and not list(pref.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()), "observation modified portable settings or unrelated host")
    print("RESULT=NATIVE_OBSERVATION; no Google login, external artifact or product change", flush=True)


if __name__ == "__main__":
    main()
