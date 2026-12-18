"""Run the pinned Windows Codex with a disposable Responses-compatible loopback API.

The HTTP fixture sends text only; it never asks Codex to run tools. The core is
real. The responses and the auth-header marker are inert data, not an account
or model service. No traffic contents, auth values, or artifacts are published.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import runpy
import subprocess
import tempfile
import threading
import tomllib


MARKER = "test-only-portable-loopback-marker"
RETURN = "繁體與简体：換行完成。\n第二行。"
MODELS = ("portable-loopback-a", "portable-loopback-b")
PROMPTS = ("Portable test input A.", "Portable test input B.")
REFUSED = "Portable test input rejects at the local API."
REFUSAL = "portable-loopback-request-rejected"
SCRIPT = Path(__file__).resolve()


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def event_stream(model):
    parts = [
        {"type": "output_text", "text": "", "annotations": [], "logprobs": []},
        {"type": "output_text", "text": RETURN, "annotations": [], "logprobs": []}
    ]
    item = {"id": "msg_portable_test", "type": "message", "role": "assistant",
            "status": "in_progress", "content": []}
    done = item | {"status": "completed", "content": [parts[1]]}
    response = {"id": "resp_portable_test", "object": "response", "created_at": 1780000000,
                "model": model, "status": "in_progress", "output": []}
    coords = {"item_id": item["id"], "output_index": 0, "content_index": 0}
    usage = {"input_tokens": 13, "output_tokens": 13, "total_tokens": 26,
             "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}
    events = [
        ("response.created", {"response": response}),
        ("response.output_item.added", {"output_index": 0, "item": item}),
        ("response.content_part.added", coords | {"part": parts[0]}),
        *[("response.output_text.delta", coords | {"delta": delta, "logprobs": []})
          for delta in ("繁體與简体：", "換行完成。\n", "第二行。")],
        ("response.output_text.done", coords | {"text": RETURN, "logprobs": []}),
        ("response.content_part.done", coords | {"part": parts[1]}),
        ("response.output_item.done", {"output_index": 0, "item": done}),
        ("response.completed", {"response": response | {"status": "completed", "output": [done], "usage": usage}}),
    ]
    return tuple(
        ("event: " + event + "\ndata: " + json.dumps(
            {"type": event, "sequence_number": sequence, **content},
            ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")
        for sequence, (event, content) in enumerate(events))


def user_messages(body):
    for item in body.get("input", []):
        if isinstance(item, dict) and item.get("role") == "user":
            yield from (part.get("text") for part in item.get("content", [])
                        if isinstance(part, dict) and part.get("type") == "input_text")


@contextmanager
def local_api():
    seen = queue.Queue()

    class WireHandler(BaseHTTPRequestHandler):
        def log_message(self, *ignored):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(6)

        def do_POST(self):
            if self.path != "/v1/responses":
                seen.put(("wrong-path",))
                self.send_error(404)
                return
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024 * 1024:
                seen.put(("wrong-size",))
                self.send_error(400)
                return
            try:
                body = json.loads(self.rfile.read(size))
                prompts = tuple(value for value in user_messages(body) if value in (*PROMPTS, REFUSED))
                model = body.get("model")
                authorized = self.headers.get("Authorization") == "Bearer " + MARKER
                seen.put((model if model in MODELS else "other-model", prompts,
                          authorized, body.get("stream") is True))
            except (ValueError, AttributeError, TypeError):
                seen.put(("wrong-shape",))
                self.send_error(400)
                return
            if prompts == (REFUSED,):
                reply = json.dumps({"error": {"type": "invalid_request_error",
                                             "code": "invalid_value", "message": REFUSAL}}).encode("ascii")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
                return
            if not authorized or model not in MODELS or prompts not in ((PROMPTS[0],), (PROMPTS[1],)):
                self.send_error(400)
                return
            events = event_stream(model)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(sum(len(event) for event in events)))
            self.end_headers()
            for event in events:
                self.wfile.write(event)
                self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), WireHandler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", seen
        finally:
            server.shutdown()
            worker.join(5)


def assert_receipts(visible, response_file, *, want_success):
    notices = {
        "launcher": "Codex Portable 严格便携模式已启动".encode() in visible,
        "provider_refused": REFUSAL.encode() in visible,
        "completed": b'"turn.completed"' in visible,
        "credential_ui": (b"auth.openai.com" in visible or "是否使用設定檔模型".encode() in visible
                          or "請選擇模型 (".encode() in visible),
    }
    check(notices["launcher"] and not notices["credential_ui"],
          f"API path should launch without account sign-in or a model picker: {notices}")
    if want_success:
        check(notices["completed"] and response_file.is_file() and response_file.read_text(encoding="utf-8").rstrip("\n") == RETURN,
              f"native JSON turn or UTF-8 final response not recorded: {notices}")
    else:
        check(notices["provider_refused"] and not notices["completed"] and
              (not response_file.exists() or response_file.read_bytes() == b""),
              f"native refusal must not be misreported as an answer: {notices}")


def windows_case(root, host, helpers):
    cmd = helpers["CMD"]
    env = helpers["fixture_environment"](host)
    env.update({key: str(host) for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                          "CODEX_HOME", "CODEX_SQLITE_HOME", "GEMINI_HOME", "XDG_CONFIG_HOME")})
    env.update(OPENAI_BASE_URL="http://127.0.0.1:1/v1", OPENAI_API_KEY="ignored-host-test-marker",
               HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")

    settings = root / "env.local.ps1"
    check(not settings.exists(), "test must own the initially absent settings file")
    work = root / "work"
    work.mkdir()
    baseline = root / "run-codex.ps1"
    launch_bytes = baseline.read_bytes()

    with local_api() as (base, seen):
        def run(index, prompt, file, *, want_success):
            values = {"OPENAI_API_KEY": MARKER, "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                      "CODEX_BASE_URL": base, "CODEX_MODEL": MODELS[index], "CODEX_DISABLE_WEBSOCKET": "true",
                      "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                      "CODEX_STARTUP_INTERACTIVE": "false"}
            original = "".join(f'$env:{key} = "{value}"\n' for key, value in values.items()).encode()
            settings.write_bytes(original)

            with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                                   "--skip-git-repo-check", "--json", "--output-last-message", file, prompt],
                                  cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=105)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10)
                    raise AssertionError("Codex loopback turn timed out") from None
            captured = []
            while not seen.empty():
                captured.append(seen.get_nowait())
            dat = root / "home/config.toml"
            config = tomllib.loads(dat.read_text(encoding="utf-8-sig")) if dat.is_file() else {}
            print(f"Loopback turn {file}: rc={child.returncode}; requests={len(captured)}; "
                  f"launcher={bool(config)}; provider_refused={REFUSAL.encode() in visible}; "
                  f"turn_completed={b'turn.completed' in visible}", flush=True)
            check(captured == [(MODELS[index], (prompt,), True, True)],
                  "single original stream request must use the configured model and API-key source")
            actual_base = config.get("model_providers", {}).get("myproxy", {}).get("base_url")
            # .NET Framework may expand the portable URI's IPv6 loopback.
            # Require the original address, port and request path nevertheless.
            if str(base).startswith("http://[::1]:") and isinstance(actual_base, str):
                from ipaddress import IPv6Address
                from urllib.parse import urlsplit

                actual_url, expected_url = urlsplit(actual_base), urlsplit(base)
                matched_base = (actual_url.scheme == "http" and actual_url.username is None and
                                actual_url.password is None and actual_url.hostname is not None and
                                IPv6Address(actual_url.hostname) == IPv6Address("::1") and
                                actual_url.port == expected_url.port and actual_url.path == expected_url.path and
                                actual_url.query == actual_url.fragment == "")
            else:
                matched_base = actual_base == base
            check(config.get("model") == MODELS[index] and matched_base,
                  "generated launch config did not match the actual provider/model")
            check((child.returncode == 0) == want_success, "managed launcher did not preserve the native exit outcome")
            assert_receipts(visible, work / file, want_success=want_success)
            check(settings.read_bytes() == original and baseline.read_bytes() == launch_bytes,
                  "run changed user settings or shipped launcher")
            check(not any((root / p).exists() for p in
                          ("home/auth-browser.json", "home/auth-account-json.json", "antigravity/home")),
                  "API request unexpectedly touched official account paths")
            check(not list(host.iterdir()), "run wrote to inherited temporary user profile")
            check(not helpers["held"](root / ".codex-portable.instance.lock"), "run left the Codex lock held")

        run(0, PROMPTS[0], "first-utf8.txt", want_success=True)
        print("PASS original Codex API mode streams a complete Unicode response through the shipped Windows BAT "
              "without a model picker or an official account", flush=True)
        run(0, REFUSED, "failed-turn.txt", want_success=False)
        print("PASS genuine native provider error remains a failed turn and releases the launcher lock", flush=True)
        run(1, PROMPTS[1], "next-utf8.txt", want_success=True)
        print("PASS next launch follows the new configured model and finishes after the API refusal; "
              "official-account state and inherited host unchanged", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner required")
    helpers = runpy.run_path(str(SCRIPT.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-codex-loopback-", dir=os.environ["RUNNER_TEMP"]) as folder:
        stage = Path(folder)
        root = stage / "AI Portable 串流驗收"
        host = stage / "untouched-host"
        root.mkdir()
        host.mkdir()
        helpers["fixture"](root, host, official=False)
        helpers["stage_real_codex"](root)
        windows_case(root, host, helpers)
    check(not stage.exists(), "owned temporary proof files not reclaimed")
    print("PASS runner-only Codex loopback proof reclaimed; no real account, external model service or artifacts", flush=True)


if __name__ == "__main__":
    main()

