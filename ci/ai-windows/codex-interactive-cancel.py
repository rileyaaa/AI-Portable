"""Cancel a real Codex Windows interactive turn with Escape, then run another."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import re
import runpy
import select
import socket
import tempfile
import threading
import time
import tomllib


HERE = Path(__file__).resolve()
FIRST = "Please show the temporary stream marker."
NEXT = "Now provide the completed answer."
PARTIAL = "Partial reply waiting for Escape."


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


@contextmanager
def api(common, model):
    requests = queue.Queue()
    first_chunk = threading.Event()
    peer_cancel = threading.Event()
    cleanup = threading.Event()
    native_parts = common["event_stream"](model)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            if self.path != "/v1/responses":
                self.send_error(404)
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n < 1024 * 1024:
                    raise ValueError("unexpected native body size")
                body = json.loads(self.rfile.read(n))
                prompts = [p for p in common["user_messages"](body) if p in (FIRST, NEXT)]
                expected_model = body.get("model") == model
                streaming = body.get("stream") is True
                marker_header = self.headers.get("Authorization") == "Bearer " + common["MARKER"]
                auth = expected_model and streaming and bool(prompts) and marker_header
                print(f"KEY_CANCEL_REQUEST recognized_message={bool(prompts)} configured_model={expected_model} "
                      f"streaming={streaming} inert_header={marker_header}", flush=True)
            except (ValueError, TypeError, AttributeError):
                auth = False
                prompts = []
            if not auth:
                requests.put("wrong-request")
                self.send_error(400)
                return
            which = prompts[-1]
            requests.put(which)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            if which == NEXT:
                reply = tuple(p.replace(b"resp_portable_test", b"resp_portable_after_escape")
                              .replace(b"msg_portable_test", b"msg_portable_after_escape") for p in native_parts)
                self.send_header("Content-Length", str(sum(map(len, reply))))
                self.end_headers()
                for event in reply:
                    self.wfile.write(event)
                    self.wfile.flush()
                return

            # This response never emits turn completion. Hold the connection
            # open until the original native client cancels the request.
            self.end_headers()
            for event in native_parts[:3]:
                self.wfile.write(event)
            h, frame = native_parts[3].split(b"\ndata: ", 1)
            chunk = json.loads(frame)
            check(chunk["type"] == "response.output_text.delta", "fixture prelude missing text delta")
            chunk["delta"] = PARTIAL
            self.wfile.write(h + b"\ndata: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()
            first_chunk.set()
            until = time.monotonic() + 40
            while not cleanup.is_set() and time.monotonic() < until:
                try:
                    readable, _, _ = select.select([self.connection], [], [], .20)
                    if readable and self.connection.recv(1, socket.MSG_PEEK) == b"":
                        peer_cancel.set()
                        return
                    self.wfile.write(b": held-open\r\n\r\n")
                    self.wfile.flush()
                except (ConnectionError, OSError):
                    if not cleanup.is_set() and time.monotonic() < until:
                        peer_cancel.set()
                    return

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests, first_chunk, peer_cancel
        finally:
            cleanup.set()
            server.shutdown()
            worker.join(6)
            check(not worker.is_alive(), "test server did not stop")


def typed(terminal, content):
    with terminal.cv:
        terminal.mark = len(terminal.text)
    os.write(terminal.keys, content.encode("utf-8"))
    terminal.need(content, timeout=12)
    with terminal.cv:
        terminal.mark = len(terminal.text)
    os.write(terminal.keys, b"\r")


def finish_owned_workspace_trust(terminal, root):
    work = root / "work"
    check(work.is_dir() and not any(work.iterdir()), "will only consent to the fixture's empty owned work directory")
    terminal.need("Trust this folder?", timeout=35)
    terminal.need("Trust and continue")
    terminal.need(str(work))
    with terminal.cv:
        guard = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", terminal.text)
    check(b"continue and create sandbox" not in guard, "unexpected system setup request in test workspace")
    terminal.send("")
    cfg = root / "home/config.toml"
    deadline = time.monotonic() + 20
    good = False
    while time.monotonic() < deadline:
        try:
            projects = tomllib.loads(cfg.read_text(encoding="utf-8-sig")).get("projects", {})
            good = any(Path(name).resolve() == work.resolve() and data.get("trust_level") == "trusted"
                       for name, data in projects.items())
        except (OSError, ValueError):
            pass
        if good:
            break
        time.sleep(.2)
    check(good, "official trust did not persist for the fixture workspace")
    print("KEY_CANCEL confirmed only the originally empty disposable work directory in the native trust prompt", flush=True)


def verify(root, host, helpers, chooser, common):
    env = helpers["fixture_environment"](host)
    marker = host / "unrelated.txt"
    marker.write_bytes(b"owned test-only host data\n")
    model = chooser["MODEL"]
    settings = root / "env.local.ps1"
    with api(common, model) as (endpoint, requests, first_chunk, peer_cancel):
        options = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "menu",
                   "CODEX_MODEL": model, "CODEX_REASONING_EFFORT": chooser["EFFORT"],
                   "CODEX_BASE_URL": endpoint, "CODEX_PROVIDER_MODE": "custom_provider",
                   "CODEX_STARTUP_INTERACTIVE": "true", "CODEX_PROXY_ENABLED": "false",
                   "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true"}
        cfg = "".join(f'$env:{key}="{value}"\n' for key, value in options.items()).encode()
        settings.write_bytes(cfg)
        with helpers["Console"](root, env, columns=150, codepage=65001) as terminal:
            chooser["choose"](terminal)
            terminal.need("0.177.3", timeout=30)
            finish_owned_workspace_trust(terminal, root)
            typed(terminal, FIRST)
            if not first_chunk.wait(25):
                with terminal.cv:
                    transcript = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", terminal.text).decode("utf-8", "replace")
                for value, substitute in ((common["MARKER"], "[inert]"), (endpoint, "[loopback]"),
                                          (str(root), "[package]"), (str(host), "[test-host]")):
                    transcript = transcript.replace(value, substitute)
                # All prompts and credentials here are generated fixture data.
                # Print a bounded transcript tail, excluding every URL and header.
                excerpt = [line for line in transcript.splitlines() if line.strip()][-14:]
                for line in excerpt:
                    if "://" not in line and not any(word in line.lower() for word in ("token=", "bearer ", "password")):
                        print("KEY_CANCEL_TERMINAL " + line[-350:].encode("unicode_escape").decode(), flush=True)
                raise AssertionError(f"native composer did not start the held-open request; observed_posts={requests.qsize()}")
            terminal.need(PARTIAL, timeout=20)
            check(not peer_cancel.is_set() and helpers["held"](root / ".codex-portable.instance.lock"),
                  "local stream had already disappeared before the input")
            print("KEY_CANCEL original terminal displayed the first partial answer while the request was still open", flush=True)
            with terminal.cv:
                terminal.mark = len(terminal.text)
            os.write(terminal.keys, b"\x1b")
            check(peer_cancel.wait(17), "Escape did not cause the live connection to close")
            check(helpers["held"](root / ".codex-portable.instance.lock"), "Escape exited the whole client rather than its turn")
            print("KEY_CANCEL Escape closed the held native HTTP request; interactive launcher remained running", flush=True)

            typed(terminal, NEXT)
            terminal.need("第二行。", timeout=35)
            check(requests.qsize() == 2 and [requests.get_nowait(), requests.get_nowait()] == [FIRST, NEXT],
                  "follow-up sent the wrong or an extra request")
            print("KEY_CANCEL same window accepted a new prompt and displayed its complete response", flush=True)
            typed(terminal, "/exit")
            terminal.finish()

    check(not helpers["held"](root / ".codex-portable.instance.lock") and settings.read_bytes() == cfg
          and marker.read_bytes() == b"owned test-only host data\n"
          and not any(p.is_file() and p != marker for p in host.rglob("*"))
          and not any((root / k).exists() for k in ("home/auth-browser.json", "home/auth-account-json.json",
                                                  "antigravity/home")),
          "owned exit left a lock or changed settings, host data, or account slots")
    print("PASS real Windows key cancellation and follow-up with a clean exit; no artifact published", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    chooser = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-native-interactive-escape-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host = base / "AI Portable", base / "fake-host"
        root.mkdir()
        host.mkdir()
        helpers["fixture"](root, host, official=False)
        helpers["stage_real_codex"](root)
        verify(root, host, helpers, chooser, common)


if __name__ == "__main__":
    main()
