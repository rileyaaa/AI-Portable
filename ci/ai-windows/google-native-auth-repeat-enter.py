"""Does a repeated Windows Enter cross from native Google sign-in into a new attempt?

No account, no authorization code, and no connection to the official sign-in URL.
"""
from pathlib import Path
import json
import os
import re
import runpy
import tempfile
import time

HERE = Path(__file__).resolve()
PROMPT = "回车=开始会话"
HINT = "Ctrl+Z，再按 Enter 取消并返回"
CANCEL = "[AGY-AUTH-CANCEL]"
NEW = "复制下方完整网址"


def check(ok, msg):
    if not ok:
        raise AssertionError(msg)


def count_starts(ui):
    visible = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", ui.text)
    return visible.count(NEW.encode())


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    source = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="portable-boundary-enter-", dir=os.environ["RUNNER_TEMP"]) as d:
        root, host = Path(d) / "owned-portable", Path(d) / "empty-host"
        root.mkdir()
        host.mkdir()
        win["fixture"](root, host, official=True)
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        settings = root / "antigravity/home/menu.json"
        settings.parent.mkdir(parents=True)
        lock = root / ".antigravity.instance.lock"
        with auth["rejecting_proxy"]() as (proxy, _sent, _hit):
            original = json.dumps(dict(model="", effort="", mode="", proxy=proxy, workspace=".", screen="always"),
                                  separators=(",", ":")).encode()
            settings.write_bytes(original)
            for cp in (950, 936):
                with win["Console"](root, env, columns=512, codepage=cp) as ui:
                    ui.need("AI Portable")
                    ui.send("2")
                    ui.need(HINT)
                    first = auth["wait_current_attempt"](ui, win, source)
                    check(first.get("state") and first.get("code_challenge"), "native first attempt lacked independent challenge metadata")
                    check(count_starts(ui) == 1, "launch did not show exactly one manual authorization")
                    with ui.cv:
                        ui.mark = len(ui.text)
                    # A single ordinary held/double Enter: the first finishes
                    # Ctrl+Z, the second is already queued in that same prompt.
                    os.write(ui.keys, b"\x1a\r\r")
                    ui.need(CANCEL, timeout=30)
                    ui.need(PROMPT, timeout=30)
                    # Await either the next authorization or stable readable
                    # settings; don't interpret old screen contents as a start.
                    cutoff = time.monotonic() + 38
                    second = None
                    with ui.cv:
                        while not ui.closed and time.monotonic() < cutoff:
                            remainder = bytes(ui.text[ui.mark:])
                            value = auth["challenge_metadata"](remainder, source)
                            if value and value.get("state") and value.get("code_challenge") and value != first:
                                second = value
                                break
                            ui.cv.wait(.3)
                    # Establish a fresh challenge, not merely the UI echo/repaint
                    # of the first authorization. Send no normal input into it.
                    starts = count_starts(ui)
                    print(f"AUTH_REPEAT_ENTER_PHASE cp={cp} independent_second_challenge={bool(second)} "
                          f"wrapper_prompt_count={starts} console_open={not ui.closed}", flush=True)
                    check(not ui.closed and (bool(second) or starts == 1),
                          "possible remaining authorization was not fully identified; do not send another key")
                    if second:
                        ui.send("\x1a")
                        ui.need(CANCEL, timeout=30)
                        ui.need(PROMPT, timeout=30)
                    ui.send("0")
                    ui.need("AI Portable")
                    check(not win["held"](lock), "Google lock remained after returning from authorization")
                    ui.send("0")
                    ui.finish()
                    print(f"AUTH_REPEAT_ENTER CP={cp} automatically_started_second={'yes' if second else 'no'} "
                          "ordinary_cancel=yes fresh_menu_exit=yes", flush=True)
                check(settings.read_bytes() == original and not list(settings.parent.rglob("*oauth-token*"))
                      and not list(host.iterdir()), "test modified account, preferences or host")
    print("RESULT=NATIVE_AGY_AUTH_REPEAT_ENTER; only keyboard cancellation and menu handoff; no account", flush=True)


if __name__ == "__main__":
    main()
