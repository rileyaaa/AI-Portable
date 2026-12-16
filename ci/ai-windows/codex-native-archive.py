"""Original Codex Windows local archive and unarchive through the portable entry."""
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
MODEL = "portable-archive-fixture"
SEED = ("Active fixture conversation: A19.", "Conversation to archive: B21.")
NEXT = ("Continue active conversation only: A57.", "Continue restored conversation only: B58.")


def check(ok, why):
    if not ok:
        raise AssertionError(why)


@contextmanager
def local_api(common):
    records = queue.Queue()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/responses" or not 0 < size <= 1024 * 1024:
                    raise ValueError("unexpected path or size")
                req = json.loads(self.rfile.read(size))
                text = tuple(item for item in common["user_messages"](req) if item in (*SEED, *NEXT))
                valid = (req.get("model") == MODEL and req.get("stream") is True
                         and self.headers.get("Authorization") == "Bearer " + common["MARKER"] and bool(text))
            except (ValueError, AttributeError, TypeError):
                records.put((False, ()))
                self.send_error(400)
                return
            records.put((valid, text))
            if not valid:
                self.send_error(400)
                return
            tag = str(len(text))
            reply = tuple(raw.replace(b"resp_portable_test", ("resp_portable_test" + tag).encode())
                          for raw in common["event_stream"](MODEL))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(sum(map(len, reply))))
            self.end_headers()
            for part in reply:
                self.wfile.write(part)
                self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", records
        finally:
            server.shutdown()
            th.join(5)
            check(not th.is_alive(), "loopback endpoint did not stop")


def verify(root, host, native, common, native_timeline):
    cmd = native["CMD"]
    env = native["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    sentinel = host / "unrelated.txt"
    sentinel.write_bytes(b"unrelated test-only data\n")
    active = root / "home/sessions"
    archived = root / "home/archived_sessions"
    settings = root / "env.local.ps1"

    def rollout(folder, session):
        files = [p for p in folder.rglob("*.jsonl") if session in p.name]
        check(len(files) == 1, "the expected active or archived rollout did not exist uniquely")
        return files[0]

    def launcher(base, label, args):
        with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as child:
            try:
                raw = child.communicate(timeout=70)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                raise AssertionError(f"{label}: test-owned command timed out") from None
        q = base.qsize()
        requests = [base.get_nowait() for _ in range(q)]
        ids = [event.get("thread_id") for event in native_timeline(raw) if event.get("type") == "thread.started"]
        complete = b'"turn.completed"' in raw
        daemon_hint = (b"must be outside" in raw.lower() or b"default daemon" in raw.lower()
                       or b"managed app-server" in raw.lower())
        print(f"ARCHIVE_FLOW {label} rc={child.returncode} requests={q} started={len(ids)} "
              f"complete={complete} daemon_diagnostic={daemon_hint}", flush=True)
        check(not native["held"](root / ".codex-portable.instance.lock"), f"{label}: package lock retained")
        return child.returncode, raw, requests, ids, complete

    with local_api(common) as (endpoint, receipts):
        cfg = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
               "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint,
               "CODEX_MODEL": MODEL, "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
               "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        expected_settings = "".join(f'$env:{key} = "{val}"\n' for key, val in cfg.items()).encode()
        settings.write_bytes(expected_settings)

        def exec_ok(label, args, expected_context):
            rc, _, req, ids, completed = launcher(receipts, label,
                                                    ["exec", "--skip-git-repo-check", "--json", *args])
            check(rc == 0 and completed and len(ids) == 1 and req == [(True, expected_context)],
                  f"{label}: native prompt/history/response did not complete once")
            check(uuid.UUID(ids[0]).version is not None, f"{label}: native thread UUID")
            return ids[0]

        def archive_ok(command, uid):
            code, raw, received, ids, done = launcher(receipts, command, [command, uid])
            word = b"Archived session " if command == "archive" else b"Unarchived session "
            check(code == 0 and not received and not ids and not done and word in raw and uid.encode() in raw,
                  f"{command}: native command did not report local metadata success without a model call")

        a = exec_ok("seed-active", [SEED[0]], (SEED[0],))
        b = exec_ok("seed-to-archive", [SEED[1]], (SEED[1],))
        check(a != b, "seeds unexpectedly shared a thread")
        file_a, file_b = rollout(active, a), rollout(active, b)
        raw_a, raw_b = file_a.read_bytes(), file_b.read_bytes()
        archive_ok("archive", b)
        stored = rollout(archived, b)
        check(not file_b.exists() and stored.read_bytes() == raw_b and file_a.read_bytes() == raw_a,
              "archiving did not move just the selected transcript, byte for byte")

        new_a = exec_ok("last-with-b-archived", ["resume", "--last", NEXT[0]], (SEED[0], NEXT[0]))
        check(new_a == a and stored.read_bytes() == raw_b, "--last did not stay in the active conversation")
        after_a = file_a.read_bytes()
        archive_ok("unarchive", b)
        restored = rollout(active, b)
        check(not stored.exists() and restored.read_bytes() == raw_b and file_a.read_bytes() == after_a,
              "unarchive changed one of the contents or failed to restore the original rollout")

        new_b = exec_ok("resume-restored-explicitly", ["resume", b, NEXT[1]], (SEED[1], NEXT[1]))
        check(new_b == b and restored.read_bytes().startswith(raw_b) and file_a.read_bytes() == after_a
              and len(list(active.rglob("*.jsonl"))) == 2
              and not list(archived.rglob("*.jsonl")), "restored conversation identity or prior transcript changed")

    check(sentinel.read_bytes() == b"unrelated test-only data\n" and settings.read_bytes() == expected_settings
          and not any(p.is_file() and p != sentinel for p in host.rglob("*"))
          and not any((root / p).exists() for p in ("home/auth-browser.json", "home/auth-account-json.json",
                                                   "antigravity/home")), "settings, synthetic host, or other account changed")
    print("PASS archive/unarchive preserved the selected bytes and normal --last respected the active collection", flush=True)
    print("PASS restored UUID resumed its original context; no real account, upload or external model contact", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    with tempfile.TemporaryDirectory(prefix="ai-codex-archive-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        scratch = Path(tmp).resolve()
        root, host = scratch / "AI Portable", scratch / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        verify(root, host, native, common, timeline)


if __name__ == "__main__":
    main()
