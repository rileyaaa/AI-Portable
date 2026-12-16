"""Original Codex on Windows: standard input plus structured JSON in a script."""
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


HERE = Path(__file__).resolve()
MODEL = "portable-structured-loopback"
LINES = ('請列出 DBA 檢查結果（繁體）。', '简体查询，保留数字 80% 和空格。', '客户备注："只读"。')
OUTPUT = {"summary": "檢查完成，简体正常。", "count": 2}
SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}, "count": {"type": "integer"}},
          "required": ["summary", "count"], "additionalProperties": False}


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def event_stream(common):
    """Reuse the known native streaming contract with a small, synthetic JSON answer."""
    first_delta = True
    encoded = json.dumps(OUTPUT, ensure_ascii=False, separators=(",", ":"))

    def text_fields(obj):
        if isinstance(obj, dict):
            return {key: (encoded if key == "text" and value == common["RETURN"] else text_fields(value))
                    for key, value in obj.items()}
        if isinstance(obj, list):
            return [text_fields(value) for value in obj]
        return obj

    for raw in common["event_stream"](MODEL):
        head, data = raw.split(b"\ndata: ", 1)
        obj = text_fields(json.loads(data))
        if obj["type"] == "response.output_text.delta":
            obj["delta"] = encoded if first_delta else ""
            first_delta = False
        yield head + b"\ndata: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n"


@contextmanager
def model_server(common):
    receipts = queue.Queue()
    events = tuple(event_stream(common))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/responses" or not 0 < size <= 1024 * 1024:
                    raise ValueError("unexpected request")
                data = json.loads(self.rfile.read(size))
                inputs = list(common["user_messages"](data))
                lf = "\n".join(LINES)
                crlf = "\r\n".join(LINES)
                matches = [p for p in inputs if isinstance(p, str) and p.replace("\r\n", "\n") == lf]
                line_mode = "crlf" if matches == [crlf] else "lf" if matches == [lf] else "missing"
                fmt = data["text"]["format"]
                schema_ok = (fmt.get("type") == "json_schema" and fmt.get("schema") == SCHEMA
                             and isinstance(fmt.get("name"), str) and bool(fmt["name"]) and fmt.get("strict") is True)
                good = (schema_ok and line_mode != "missing" and data.get("model") == MODEL
                        and data.get("stream") is True and self.headers.get("Authorization") == "Bearer " + common["MARKER"])
            except (ValueError, KeyError, AttributeError, TypeError):
                receipts.put((False, False, "bad-shape"))
                self.send_error(400)
                return
            receipts.put((good, schema_ok, line_mode))
            if not good:
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(sum(map(len, events))))
            self.end_headers()
            for part in events:
                self.wfile.write(part)
                self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", receipts
        finally:
            server.shutdown()
            worker.join(6)
            check(not worker.is_alive(), "test server did not stop")


def verify(root, host, native, common):
    cmd = native["CMD"]
    env = native["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    marker = host / "ordinary.txt"
    marker.write_bytes(b"unrelated test-host file\n")
    work = root / "work"
    work.mkdir(exist_ok=True)
    schema = work / "input schema.json"
    original = json.dumps(SCHEMA, ensure_ascii=False).encode()
    settings = root / "env.local.ps1"
    with model_server(common) as (endpoint, receipts):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                  "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint, "CODEX_MODEL": MODEL,
                  "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                  "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{key} = "{value}"\n' for key, value in values.items()).encode()
        settings.write_bytes(payload)

        def launch(label, separator, valid, probe=False):
            filename = f"result-{label}.json"
            call = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex",
                    "exec", "--skip-git-repo-check", "--json", "--output-schema", schema.name,
                    "--output-last-message", filename, "-"]
            with subprocess.Popen(call, cwd=root, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(input=separator.join(LINES).encode("utf-8"), timeout=70)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError(f"{label} exceeded its owned native process timeout") from None
            num = receipts.qsize()
            replies = [receipts.get_nowait() for _ in range(num)]
            done = b'"turn.completed"' in visible
            output = work / filename
            print(f"STRUCTURED_FLOW {label} rc={child.returncode} requests={num} completed={done} "
                  f"validated_request={replies}", flush=True)
            indicators = {
                "missing_stdin": b"no prompt provided" in visible.lower(),
                "stdin_read": b"failed to read prompt from stdin" in visible.lower(),
                "invalid_handle": b"handle is invalid" in visible.lower(),
                "bad_schema": b"output schema file" in visible.lower(),
                "clap_failure": b"unexpected argument" in visible.lower(),
                "native_launch": "Codex Portable 严格便携模式已启动".encode() in visible,
            }
            print(f"STRUCTURED_DIAGNOSTICS {label} {indicators}", flush=True)
            if child.returncode and (probe or valid):
                # This fixture has no private account, only a loopback test
                # marker. Never print URLs, token-shaped lines or prompt bytes.
                scrubbed = visible.decode("utf-8", errors="replace")
                for actual, name in ((str(root), "[fixture-package]"), (str(host), "[fixture-host]"),
                                     (endpoint, "[fixture-endpoint]"), (common["MARKER"], "[test-only]")):
                    scrubbed = scrubbed.replace(actual, name)
                for line in scrubbed.splitlines()[-12:]:
                    if "://" not in line and not any(word in line.lower() for word in ("bearer ", "token=", "password")):
                        print("STRUCTURED_REASON " + line[:400], flush=True)
            if probe:
                return child.returncode == 0 and done and len(replies) == 1 and replies[0][0]
            if valid:
                check(child.returncode == 0 and done and len(replies) == 1 and replies[0][0]
                      and json.loads(output.read_text(encoding="utf-8")) == OUTPUT, f"{label}: pipeline or structured output failed")
            else:
                reasons = [b"schema" in visible.lower(), b"json" in visible.lower()]
                check(child.returncode != 0 and any(reasons) and not done and not replies
                      and (not output.exists() or not output.read_bytes()), "bad schema did not fail before model/result")
            check(not native["held"](root / ".codex-portable.instance.lock"), "native command retained the lock")

        schema.write_bytes(original)
        launch("space-in-schema-path", "\n", True, probe=True)
        alternate = work / "input-schema.json"
        schema.rename(alternate)
        schema = alternate
        launch("lf", "\n", True)
        first = (work / "result-lf.json").read_bytes()
        schema.write_bytes(b'{"type":')
        launch("invalid-schema", "\r\n", False)
        schema.write_bytes(original)
        launch("crlf-restored", "\r\n", True)
        check((work / "result-lf.json").read_bytes() == first and schema.read_bytes() == original
              and settings.read_bytes() == payload, "valid script inputs or previous result were changed")
    check(marker.read_bytes() == b"unrelated test-host file\n"
          and not any(p.is_file() and p != marker for p in host.rglob("*"))
          and not any((root / p).exists() for p in ("home/auth-browser.json", "home/auth-account-json.json",
                                                  "antigravity/home")), "host or unrelated account data changed")
    print("PASS exact UTF-8 prompt lines and JSON schema reached the owned endpoint; valid result saved inside work", flush=True)
    print("PASS invalid JSON schema sent no request and no answer; corrected schema recovered on reopening", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-native-structured-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host = base / "AI Portable", base / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        verify(root, host, native, common)


if __name__ == "__main__":
    main()
