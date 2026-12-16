"""Observe ordinary repeated Enter while Google manual sign-in is still waiting.

The owned proxy delays then refuses CONNECT, never forwards or contacts an account.
Only a fixed inert marker is given to the publisher-pinned native CLI.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import socket
import tempfile
import threading
import time

HERE = Path(__file__).resolve()
GUIDED = "回车=开始会话"
CANCEL = "[AGY-AUTH-CANCEL]"
FAILED = "[AGY-AUTH-EXIT]"
CHALLENGE = "复制下方完整网址"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


@contextmanager
def refusing_proxy():
    pending = threading.Event()
    reply = threading.Event()
    stop = threading.Event()
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(4)
        server.settimeout(.2)

        def deny():
            while not stop.is_set():
                try:
                    conn, _ = server.accept()
                except TimeoutError:
                    continue
                except OSError:
                    return
                with conn:
                    try:
                        conn.settimeout(2)
                        raw = b""
                        while b"\r\n" not in raw and len(raw) < 2048:
                            block = conn.recv(256)
                            if not block:
                                break
                            raw += block
                        req = raw.split(b"\r\n", 1)[0].split()
                        if (len(req) == 3 and req[0] == b"CONNECT" and
                                req[1].lower().endswith(b".googleapis.com:443")):
                            pending.set()
                            reply.wait(9)
                        # This listener cannot connect upstream.
                        conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    except OSError:
                        continue

        worker = threading.Thread(target=deny, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.getsockname()[1]}", pending, reply
        finally:
            stop.set()
            reply.set()
            worker.join(4)
            check(not worker.is_alive(), "owned refusal listener did not stop")


def qualify(root, host, win, auth, source, *, cp, fixed=False):
    env = win["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    prefs = root / "antigravity/home/menu.json"
    prefs.parent.mkdir(parents=True, exist_ok=True)
    lock = root / ".antigravity.instance.lock"
    with refusing_proxy() as (proxy, pending, reply):
        before = json.dumps(dict(model="", effort="", mode="", proxy=proxy, workspace=".", screen="always"),
                            separators=(",", ":")).encode()
        prefs.write_bytes(before)
        with win["Console"](root, env, columns=512, codepage=cp) as ui:
            ui.need("AI Portable")
            ui.send("2")
            ui.need(CHALLENGE)
            first = auth["wait_current_attempt"](ui, win, source)
            check(first.get("state") and first.get("code_challenge"), "no independent first challenge metadata")
            ui.send(auth["MARKER"])
            check(pending.wait(35), "native CLI did not reach the local-only refusal at its exchange stage")
            os.write(ui.keys, b"\r\r")
            time.sleep(.45)  # enqueue both before any retry prompt exists
            reply.set()
            ui.need(FAILED, timeout=75)
            if fixed:
                ui.need("S=重新开始会话", timeout=45)
                cutoff = time.monotonic() + 3
                with ui.cv:
                    while time.monotonic() < cutoff:
                        ui.cv.wait(.25)
                    body = bytes(ui.text[ui.mark:])
                check(CHALLENGE.encode() not in body and b"[AGY-AUTH-CANCEL]" not in body,
                      "prior Enter restarted authorization or masked native refusal")
                ui.send("Ｓ" if cp == 936 else "s")
                ui.need(CHALLENGE, timeout=65)
                fresh = auth["wait_current_attempt"](ui, win, source)
                check(fresh.get("state") and fresh.get("code_challenge") and fresh != first,
                      "an actual explicit start did not create a different native challenge")
            else:
                ui.need(GUIDED, timeout=40)
                ui.need(CHALLENGE, timeout=65)
                fresh = auth["wait_current_attempt"](ui, win, source)
                check(fresh.get("state") and fresh.get("code_challenge") and fresh != first,
                      "no evidence of a genuinely different native challenge after the failure")
            # At this point we positively know which challenge owns stdin.
            ui.send("\x1a")
            ui.need(CANCEL, timeout=35)
            ui.need("S=重新开始会话", timeout=35)
            ui.send("0")
            ui.need("AI Portable")
            check(not win["held"](lock), "Google lock remained at the picker")
            ui.send("0")
            ui.finish()
        check(prefs.read_bytes() == before and not list(prefs.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()), "refused native attempt changed account, settings or host")
    print(f"AGY_AUTH_FAILURE_HANDOFF cp={cp} fixed={fixed} genuine_refusal_preserved=yes "
          f"second_distinct_challenge={'only_after_S' if fixed else 'unrequested_after_queued_enter'} "
          "clean_return=yes", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    source = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="owned-google-denied-auth-", dir=os.environ["RUNNER_TEMP"]) as d:
        root, host = Path(d) / "portable", Path(d) / "unrelated"
        root.mkdir()
        host.mkdir()
        win["fixture"](root, host, official=True)
        qualify(root, host, win, auth, source, cp=950)
    print("RESULT=ORIGINAL_AUTH_FAILURE_HANDOFF; no successful exchange, account, external request or artifact", flush=True)


if __name__ == "__main__":
    main()
