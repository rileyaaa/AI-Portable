"""Prove an interrupted native Windows turn is not replayed as a completed answer."""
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
import uuid


HERE = Path(__file__).resolve()
MODEL = "portable-interrupted-turn-fixture"
START = "Remember the completed turn marker: C3H."
INTERRUPT = "Demonstrate a failed response after the first chunk: B4P."
RECOVER = "Continue the earlier completed conversation: R8N."
PARTIAL = "Incomplete reply marker R5M, not a completed answer."
PROTOCOL_ERROR = "portable-fixture-terminal-stream-error"


def check(ok, why):
    if not ok:
        raise AssertionError(why)


def interrupted(parts):
    head, data = parts[3].split(b"\ndata: ", 1)
    chunk = json.loads(data)
    check(chunk["type"] == "response.output_text.delta", "upstream fixture SSE layout changed")
    chunk["delta"] = PARTIAL
    yield from parts[:3]
    yield head + b"\ndata: " + json.dumps(chunk).encode() + b"\n\n"
    yield b"event: response.failed\ndata: " + json.dumps(
        {"type": "response.failed", "sequence_number": 4,
         "response": {"id": "resp_portable_test", "status": "failed",
                      "error": {"code": "invalid_prompt", "message": PROTOCOL_ERROR}}}
    ).encode() + b"\n\n"


@contextmanager
def loopback(wire):
    posts = queue.Queue()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/responses" or not 0 < n <= 1024 * 1024:
                    raise ValueError("unexpected request")
                body = json.loads(self.rfile.read(n))
                items = [(item.get("role"), part.get("text")) for item in body["input"]
                         if isinstance(item, dict) for part in item.get("content", ()) if isinstance(part, dict)]
                prompts = tuple(value for role, value in items if role == "user" and value in (START, INTERRUPT, RECOVER))
                finished_answer_in_context = ("assistant", wire["RETURN"]) in items
                includes_partial = any(isinstance(text, str) and PARTIAL in text for _, text in items)
                is_valid = (body.get("model") == MODEL and body.get("stream") is True and bool(prompts)
                            and self.headers.get("Authorization") == "Bearer " + wire["MARKER"])
            except (ValueError, KeyError, AttributeError, TypeError):
                posts.put((False, (), False, False, False))
                self.send_error(400)
                return
            if not is_valid:
                posts.put((False, prompts, finished_answer_in_context, includes_partial, False))
                self.send_error(400)
                return
            fail = prompts[-1] == INTERRUPT
            stream = wire["event_stream"](MODEL)
            if fail:
                stream = tuple(interrupted(stream))
            tag = str({START: 1, INTERRUPT: 2, RECOVER: 3}[prompts[-1]]).encode()
            stream = tuple(chunk.replace(b"resp_portable_test", b"resp_portable_test" + tag)
                           .replace(b"msg_portable_test", b"msg_portable_test" + tag) for chunk in stream)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(sum(map(len, stream))))
            self.end_headers()
            for chunk in stream:
                self.wfile.write(chunk)
                self.wfile.flush()
            posts.put((True, prompts, finished_answer_in_context, includes_partial, fail))

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", posts
        finally:
            server.shutdown()
            th.join(5)
            check(not th.is_alive(), "owned loopback did not stop")


def verify(root, host, helper, wire, timeline):
    cmd = helper["CMD"]
    env = helper["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    marker = host / "unrelated.txt"
    marker.write_bytes(b"unrelated test-only host file\n")
    config = root / "env.local.ps1"
    work = root / "work"

    with loopback(wire) as (endpoint, posts):
        settings = {"OPENAI_API_KEY": wire["MARKER"], "CODEX_AUTH_MODE": "api",
                    "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint,
                    "CODEX_MODEL": MODEL, "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                    "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                    "CODEX_STARTUP_INTERACTIVE": "false"}
        expected_config = "".join(f'$env:{key} = "{val}"\n' for key, val in settings.items()).encode()
        config.write_bytes(expected_config)

        def step(label, args, prompt, ok):
            filename = f"{label}.txt"
            call = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex",
                    "exec", "--skip-git-repo-check", "--json", "--output-last-message", filename, *args]
            with subprocess.Popen(call, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=70)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError(f"{label}: owned native command did not finish") from None
            events = list(timeline(visible))
            thread = [event.get("thread_id") for event in events if event.get("type") == "thread.started"]
            completed = sum(event.get("type") == "turn.completed" for event in events)
            requested = posts.qsize()
            record = posts.get_nowait() if requested == 1 else None
            result = work / filename
            fault = PROTOCOL_ERROR.encode() in visible
            print(f"STREAM_ABORT {label} rc={child.returncode} requests={requested} completed={completed} "
                  f"terminal_error={fault} partial_sent={bool(record and record[-1])} final_exists={result.exists()}",
                  flush=True)
            check(record and record[0] and record[1][-1] == prompt and not record[3]
                  and len(thread) == 1 and uuid.UUID(thread[0]).version is not None,
                  f"{label}: incorrect, duplicate, or polluted native request")
            if ok:
                check(child.returncode == 0 and completed == 1 and not fault and not record[-1]
                      and result.read_text(encoding="utf-8").rstrip("\r\n") == wire["RETURN"],
                      f"{label}: missing completed native answer")
            else:
                check(child.returncode != 0 and completed == 0 and fault and record[-1]
                      and (not result.exists() or not result.read_bytes()), "partial response was reported as final")
            check(not helper["held"](root / ".codex-portable.instance.lock"), "entry instance lock remained held")
            return thread[0], record

        original, first = step("completed-before-error", [START], START, True)
        check(first[1] == (START,) and not first[2], "fresh turn was not a fresh transcript")
        entries = list((root / "home/sessions").rglob("*.jsonl"))
        check(len(entries) == 1 and original in entries[0].name, "missing native rollout")
        saved = entries[0].read_bytes()
        after_error, failed = step("partial-then-terminal-error", ["resume", original, INTERRUPT], INTERRUPT, False)
        check(after_error == original and failed[1] == (START, INTERRUPT) and failed[2]
              and entries[0].read_bytes().startswith(saved), "failed turn overwrote the known prior transcript")
        recovered, retry = step("resume-after-error", ["resume", original, RECOVER], RECOVER, True)
        check(recovered == original and retry[1][0] == START and retry[2]
              and entries[0].read_bytes().startswith(saved) and len(list((root / "home/sessions").rglob("*.jsonl"))) == 1,
              "reopened native session did not keep the original UUID and completed context")

    check(config.read_bytes() == expected_config and marker.read_bytes() == b"unrelated test-only host file\n"
          and not any(p.is_file() and p != marker for p in host.rglob("*"))
          and not any((root / key).exists() for key in ("home/auth-browser.json", "home/auth-account-json.json", "antigravity/home")),
          "native stream fixture changed settings, unrelated account slots or host files")
    print("PASS midstream terminal error produced no completed answer; original thread resumed with only completed assistant context", flush=True)
    print("PASS original bytes retained and one local request per invocation; no external model or artifact", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    with tempfile.TemporaryDirectory(prefix="ai-native-stream-abort-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        scratch = Path(tmp).resolve()
        root, host = scratch / "AI Portable", scratch / "fake-host"
        root.mkdir()
        host.mkdir()
        helper["fixture"](root, host, official=False)
        helper["stage_real_codex"](root)
        verify(root, host, helper, wire, timeline)


if __name__ == "__main__":
    main()
