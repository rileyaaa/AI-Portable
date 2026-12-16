"""Real Codex Windows resume after closing and reopening the portable BAT."""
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
SEED = "Portable fixture first message: keep marker R9B."
CONTINUE = "Portable fixture next message: resume marker J2C."
MODEL = "portable-resume-fixture-model"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


@contextmanager
def local_responses(common):
    cached = queue.Queue()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                self.connection.settimeout(6)
                amount = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/responses" or not 0 < amount < 1024 * 1024:
                    self.send_error(400)
                    return
                req = json.loads(self.rfile.read(amount))
                contents = [(row.get("role"), part.get("text"))
                            for row in req.get("input", []) if isinstance(row, dict)
                            for part in row.get("content", []) if isinstance(part, dict)]
                items = tuple((role, value) for role, value in contents if value in (SEED, CONTINUE, common["RETURN"]))
                auth = self.headers.get("Authorization") == "Bearer " + common["MARKER"]
                matched = req.get("model") == MODEL and req.get("stream") is True and auth
                linked = req.get("previous_response_id") == "resp_portable_test-1"
                cached.put((matched, linked, items))
                if not matched or (("user", SEED) not in items and ("user", CONTINUE) not in items):
                    self.send_error(400)
                    return
                suffix = b"-2" if ("user", CONTINUE) in items else b"-1"
                events = tuple(part.replace(b"resp_portable_test", b"resp_portable_test" + suffix)
                               .replace(b"msg_portable_test", b"msg_portable_test" + suffix)
                               for part in common["event_stream"](MODEL))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Content-Length", str(sum(map(len, events))))
                self.end_headers()
                for data in events:
                    self.wfile.write(data)
                    self.wfile.flush()
            except (ValueError, TypeError, AttributeError, OSError):
                return

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", cached
        finally:
            server.shutdown()
            thread.join(6)
            check(not thread.is_alive(), "owned test endpoint did not stop")


def timeline(raw):
    for line in raw.splitlines():
        try:
            obj = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(obj, dict):
            yield obj


def measure(root, host, helpers, common):
    cmd = helpers["CMD"]
    env = helpers["fixture_environment"](host)
    env.update(OPENAI_BASE_URL="http://127.0.0.1:1/v1", OPENAI_API_KEY="ignored-external-synthetic-value",
               CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    sentinel = host / "unrelated.txt"
    sentinel.write_bytes(b"external synthetic fixture unchanged")
    settings = root / "env.local.ps1"
    work = root / "work"
    work.mkdir(exist_ok=True)
    with local_responses(common) as (base, received):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                  "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": base, "CODEX_MODEL": MODEL,
                  "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false",
                  "CODEX_PROXY_ENABLED": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        settings.write_bytes(payload)

        def run(filename, run_args):
            call = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check",
                    "--json", "--output-last-message", filename, *run_args]
            with subprocess.Popen(call, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=8)
                    raise AssertionError("owned native resume test timed out") from None
            events = list(timeline(visible))
            starts = [item.get("thread_id") for item in events if item.get("type") == "thread.started"]
            types = [row.get("type") for row in events]
            matching = received.qsize() == 1
            receipt = received.get_nowait() if matching else None
            print(f"NATIVE_RESUME file={filename} rc={child.returncode} starts={len(starts)} "
                  f"turn_completed={'turn.completed' in types} one_api_request={matching}", flush=True)
            check(child.returncode == 0 and len(starts) == 1 and starts[0] and receipt and receipt[0],
                  "native command did not complete a single correct on-package model request")
            check(uuid.UUID(starts[0]).version is not None and types.count("turn.completed") == 1,
                  "missing native completed-thread evidence")
            check((work / filename).read_text(encoding="utf-8").rstrip("\r\n") == common["RETURN"],
                  "native final response did not finish in its contained output")
            check(not helpers["held"](root / ".codex-portable.instance.lock"), "native command retained the lock")
            return starts[0], receipt

        first, body1 = run("initial.txt", [SEED])
        check(body1[2] == (("user", SEED),), "new conversation unexpectedly received unrelated history")
        # Only inspect the synthetic session generated by this test. Native
        # messages/IDs are compared in memory and are not printed or uploaded.
        stored = [f for f in (root / "home/sessions").rglob("*.jsonl") if first in f.name]
        check(len(stored) == 1 and stored[0].stat().st_size > 0,
              "first Codex session did not create an in-package native persisted rollout")
        prior = stored[0].read_bytes()
        last, body2 = run("resumed.txt", ["resume", "--last", CONTINUE])
        check(last == first, "resume --last started a different native thread")
        history = (("user", SEED), ("assistant", common["RETURN"]), ("user", CONTINUE))
        exact = body2[2] == history
        linked = body2[1] and body2[2] == (("user", CONTINUE),)
        check(exact or linked, "resumed request carried neither the earlier turn nor a verified response continuation")
        check(stored[0].read_bytes().startswith(prior) and stored[0].stat().st_size > len(prior),
              "native continuation did not append to its original saved rollout")
        print(f"PASS normal second BAT startup resumes the same on-package native thread; "
              f"prior_context_in_request={exact}; response_link={linked}", flush=True)
    check(settings.read_bytes() == payload and sentinel.read_bytes() == b"external synthetic fixture unchanged",
          "portable settings or the known fake-host file was modified")
    check(not any(file.is_file() and file != sentinel for file in host.rglob("*")) and
          not any((root / name).exists() for name in ("home/auth-browser.json", "home/auth-account-json.json", "antigravity/home")),
          "resume touched official-account slots or wrote fake-host files")
    print("PASS no external model, no original account and no uploaded conversation", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-resume-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host = base / "AI Portable", base / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        measure(root, host, native, common)


if __name__ == "__main__":
    main()
