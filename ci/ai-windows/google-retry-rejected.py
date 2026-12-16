"""Bounded native Google authorization failure/retry on disposable Windows.

The fixture supplies only a fixed invalid marker, not a code or callback. The
local proxy denies CONNECT and will never forward, perform TLS or open a URL.
Authorization output is never printed, returned from the check, or retained.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit


HERE = Path(__file__).resolve()
MARKER = "PORTABLE-TEST-INVALID-MARKER-NOT-A-CREDENTIAL"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


@contextmanager
def rejecting_proxy():
    # Only watch for a genuine HTTP CONNECT on the disposable local port.
    # No forward branch exists, so Google never gets a code or placeholder.
    sent = threading.Event()
    hit = threading.Event()
    stop = threading.Event()

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        listener.settimeout(0.2)

        def serve():
            while not stop.is_set():
                try:
                    conn, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError:
                    return
                with conn:
                    conn.settimeout(2)
                    try:
                        data = b""
                        while b"\r\n" not in data and len(data) <= 2048:
                            part = conn.recv(1024)
                            if not part:
                                break
                            data += part
                        request = data.split(b"\r\n", 1)[0].split(b" ")
                        if sent.is_set() and len(request) == 3 and request[0] == b"CONNECT" and (
                                request[1].lower().endswith(b".googleapis.com:443")
                                or request[1].lower() == b"accounts.google.com:443"):
                            hit.set()
                        conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    except OSError:
                        continue

        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{listener.getsockname()[1]}", sent, hit
        finally:
            stop.set()
            worker.join(4)
            check(not worker.is_alive(), "disposable proxy did not stop")


def challenge_metadata(text, helpers):
    # For each attempt, require a complete native authorization URL rendered
    # in this portion of the console. Never persist that URL or its values.
    if not helpers["has_google_signin_url"](text, streaming=True):
        return None
    shown = helpers["visible_bytes"](text).replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    shown = re.sub(rb"\n(?=\n|[^\s&%=?]+[ \t])", b"\t", shown).replace(b"\n", b"")
    for match in re.finditer(rb"https://accounts\.google\.com/[^ \t]+", shown):
        if match.end() == len(shown):
            continue
        raw = match[0]
        if re.search(rb"[^\x21-\x7e]|%(?![0-9a-fA-F]{2})|[.]{3}$", raw):
            continue
        try:
            parsed = urlsplit(raw.decode("ascii"))
            fields = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, errors="strict")
        except ValueError:
            continue
        if (parsed.path in ("/o/oauth2/v2/auth", "/o/oauth2/auth") and fields.get("response_type") == ["code"]
                and all(len(fields.get(key, [])) == 1 and fields[key][0].strip()
                        for key in ("client_id", "redirect_uri", "scope"))):
            return {key: fields[key][0] for key in ("state", "code_challenge") if len(fields.get(key, ())) == 1}
    return None


def wait_current_attempt(terminal, helpers, native):
    deadline = time.monotonic() + 40
    with terminal.cv:
        while time.monotonic() < deadline and not terminal.closed:
            fresh = bytes(terminal.text[terminal.mark:])
            metadata = challenge_metadata(fresh, native)
            if metadata is not None:
                return metadata
            if len(fresh) > 65536 or helpers["k"].WaitForSingleObject(terminal.proc.process, 0) != 258:
                break
            terminal.cv.wait(.20)
    raise AssertionError("complete current-attempt native Google prompt was not visible")


def test(root, host, helpers):
    helpers["fixture"](root, host, official=True)
    native = runpy.run_path(str(HERE.with_name("login-probe.py")))
    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True)
    config = profile / "menu.json"
    instance = root / ".antigravity.instance.lock"

    with rejecting_proxy() as (proxy, sent, hit):
        settings = json.dumps({"model": "", "effort": "", "mode": "", "proxy": proxy,
                               "workspace": ".", "screen": "default"}).encode()
        config.write_bytes(settings)
        with helpers["Console"](root, env, columns=512, codepage=950) as terminal:
            terminal.need("AI Portable")
            terminal.send("2")
            terminal.need("复制下方完整网址")
            terminal.need("不回显字符")
            first = wait_current_attempt(terminal, helpers, native)
            check(helpers["held"](instance), "normal Google adapter lock not held during authorization")

            sent.set()
            terminal.send(MARKER)
            check(hit.wait(35), "native Google did not use the selected refusing proxy")
            terminal.need("[AGY-AUTH-EXIT]", timeout=60)
            terminal.need("重新获取授权网址")
            with terminal.cv:
                cap = bytes(terminal.text[terminal.mark:])
            check(MARKER.encode() not in cap and "复制下方完整网址".encode() not in cap and
                  helpers["held"](instance), "invalid input was shown or authorization restarted on its own")
            print("PASS native Google rejects the deliberately blocked exchange, hides input and waits for explicit retry",
                  flush=True)

            terminal.send("R")
            terminal.need("复制下方完整网址")
            terminal.need("不回显字符")
            second = wait_current_attempt(terminal, helpers, native)
            count = len(first.keys() & second.keys())
            changed = any(first[key] != second[key] for key in first.keys() & second.keys())
            del first, second
            # Metadata at most: none of these values or URLs leave memory.
            print(f"PASS explicit R generated another complete native prompt in the same BAT; "
                  f"public attempt metadata visible={count > 0}; differs={changed}", flush=True)
            check(helpers["held"](instance), "retry unexpectedly closed the active Google process")
            cancel = terminal.interrupt_manual_login()
            check(cancel == "adapter cancel receipt", "second manual authorization did not cancel in the adapter")
            terminal.need("Google 设置")
            terminal.send("0")
            choices = ("AI Portable", "Terminate batch job", "终止批处理", "終止批次")
            choice, _ = terminal.need_one(choices, timeout=15)
            if choice != choices[0]:
                print("Observed Windows CMD's own pending Ctrl+C confirmation after the Google menu returned", flush=True)
                # Native CMD owns the batch-interrupt prompt in this Windows
                # host. A separate direct-reuse check follows deliberate exit.
                terminal.send("Y")
                check(helpers["k"].WaitForSingleObject(terminal.proc.process, 15000) == 0,
                      "closing the disposable interrupted Windows batch did not finish")
                print("PASS accepting the Windows close prompt ended only this disposable test window", flush=True)
            else:
                print("PASS this console returned straight to the AI picker without a separate CMD prompt", flush=True)
                terminal.send("0")
                terminal.finish()
        check(not helpers["held"](instance), "closure left the Antigravity launcher lock held")
        with helpers["Console"](root, env, columns=512, codepage=950) as reopened:
            reopened.need("AI Portable")
            reopened.send("2")
            reopened.need("不回显字符")
            wait_current_attempt(reopened, helpers, native)
            print("PASS a freshly opened BAT goes directly to the real manual prompt with unchanged settings "
                  "after interrupted console closure", flush=True)
            reopened.send("")
            try:
                reopened.need("重新获取授权网址", timeout=20)
            except AssertionError:
                # Only report what the native CLI actually does with an empty
                # line; do not invent a cancellation shortcut.
                print("OBSERVED no retry/return prompt after empty input within the bounded window", flush=True)
            else:
                reopened.send("")
                reopened.need("Google 设置")
                reopened.send("0")
                reopened.need("AI Portable", timeout=20)
                reopened.send("0")
                reopened.finish()
                print("PASS two empty Enter inputs returned to the same AI picker without signaling CMD", flush=True)

    status = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat",
                             "--antigravity", "login", "--status"],
                            cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=55)
    check(status.returncode == 1 and "尚未登录".encode() in status.stderr and
          not helpers["held"](instance) and config.read_bytes() == settings and
          not list(profile.rglob("*oauth-token*")) and not list(host.iterdir()),
          "failed retry changed account or preferences, locked the provider, or wrote to inherited host")
    print("PASS interrupted manual authorization released the lock, kept preferences "
          "and left Google signed out; no code/callback or upstream forwarding", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable hosted Windows only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-google-retry-", dir=os.environ["RUNNER_TEMP"]) as owned:
        stage = Path(owned)
        root, host = stage / "Google 授權重試驗收", stage / "untouched-host"
        root.mkdir()
        host.mkdir()
        test(root, host, helpers)
    check(not stage.exists(), "disposable files not reclaimed")
    print("PASS retry evidence reclaimed; no archive, account, URL or transcript was published", flush=True)


if __name__ == "__main__":
    main()

