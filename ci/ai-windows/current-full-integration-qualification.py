"""Current shipped combinations on Windows with no Google account or remote model."""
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

HERE = Path(__file__).resolve()


def check(ok, note):
    if not ok:
        raise AssertionError(note)


@contextmanager
def loopback(wire):
    seen = queue.Queue()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.path != "/v1/responses":
                seen.put("path")
                self.send_error(404)
                return
            self.connection.settimeout(8)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1024 * 1024:
                    raise ValueError("input bounds")
                body = json.loads(self.rfile.read(size))
                inert = (
                    body.get("model") == wire["MODELS"][0]
                    and wire["PROMPTS"][0] in tuple(wire["user_messages"](body))
                    and self.headers.get("Authorization") == "Bearer " + wire["MARKER"]
                    and body.get("stream") is True
                )
            except (ValueError, OSError, TypeError, AttributeError):
                inert = False
            seen.put("owned_request" if inert else "shape")
            if not inert:
                self.send_error(400)
                return
            if not release.wait(75):
                self.send_error(408)
                return
            payload = wire["event_stream"](wire["MODELS"][0])
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(sum(map(len, payload))))
            self.end_headers()
            for event in payload:
                self.wfile.write(event)
                self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", seen, release
        finally:
            release.set()
            server.shutdown()
            worker.join(5)


def functional_overlap(root, host, files, stage):
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    env = tools["fixture_environment"](host)
    env.update(OPENAI_BASE_URL="http://127.0.0.1:1/v1", OPENAI_API_KEY="not-codex-fixture-key",
               HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")
    pref = root / "antigravity/home/menu.json"
    pref.parent.mkdir(parents=True, exist_ok=True)
    settings = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"always"}'
    pref.write_bytes(settings)
    work = root / "work"
    work.mkdir(exist_ok=True)
    output = "concurrent-utf8.txt"
    response_file = work / output

    def response_still_empty():
        # The pinned binary is allowed to create an empty file at turn start.
        return not response_file.exists() or response_file.stat().st_size == 0

    g_lock = root / ".antigravity.instance.lock"
    c_lock = root / ".codex-portable.instance.lock"
    cmd = tools["CMD"]
    with loopback(wire) as (base, seen, release):
        values = {"OPENAI_API_KEY": wire["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": base, "CODEX_MODEL": wire["MODELS"][0], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        local = root / "env.local.ps1"
        configuration = "".join(f'$env:{key} = "{value}"\n' for key, value in values.items()).encode()
        local.write_bytes(configuration)
        child = subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "--portable-auth", "api", "exec",
                                  "--skip-git-repo-check", "--json", "--output-last-message", output, wire["PROMPTS"][0]],
                                 cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            receipt = seen.get(timeout=60)
            waiting, held, empty = child.poll() is None, tools["held"](c_lock), response_still_empty()
            check(receipt == "owned_request" and waiting and held and empty,
                  f"real Codex wait not established: receipt={receipt} waiting={waiting} held={held} empty={empty}")
            with tools["Console"](root, env, columns=512, codepage=950) as google:
                google.need("AI Portable")
                google.send("2")
                google.need("复制下方完整网址")
                google.need_google_link(probe["has_google_signin_url"])
                check(tools["held"](g_lock) and tools["held"](c_lock) and response_still_empty(),
                      "Google did not start independently while Codex was waiting")
                release.set()
                visible = child.communicate(timeout=45)[0]
                wire["assert_receipts"](visible, work / output, want_success=True)
                parsed = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
                check(child.returncode == 0 and seen.empty() and parsed.get("model") == wire["MODELS"][0]
                      and parsed.get("model_providers", {}).get("myproxy", {}).get("base_url") == base,
                      "the native Codex stream did not preserve API config")
                check(not tools["held"](c_lock) and tools["held"](g_lock) and pref.read_bytes() == settings
                      and b"\xe7\xb9\x81\xe9\xab\x94\xe8\x88\x87" not in bytes(google.text),
                      "the Codex stream or exit changed the other provider")
                check(google.interrupt_manual_login() == "adapter cancel receipt",
                      "Google manual wait no longer cancelled cleanly after Codex finished")
        finally:
            release.set()
            if child.poll() is None:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                child.wait(timeout=5)
        check(not tools["held"](c_lock) and not tools["held"](g_lock)
              and pref.read_bytes() == settings and local.read_bytes() == configuration
              and not list(pref.parent.rglob("*oauth-token*"))
              and not any((root / p).exists() for p in ("home/auth-browser.json", "home/auth-account-json.json"))
              and not list(host.iterdir()), "fixture changed account state/shared settings or retained a lock")
    stage["assert_unchanged"](root, files)
    print("INTEGRATION=REAL_CODEX_TASK_AND_GOOGLE_AUTH_WAIT_CONCURRENT; genuine clients, local synthetic model response only", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-current-integration-", dir=os.environ["RUNNER_TEMP"]) as d:
        owned = Path(d).resolve()
        archive = owned / "existing-public-rc.zip"
        stage["download_baseline"](archive)
        # Keep offline factory-preview expectations separate from the
        # integration profile where real clients generate logs and settings.
        first = owned / "factory-fixture"
        first.mkdir()
        pristine, host = first / "便携 全包", first / "unrelated"
        host.mkdir()
        packaged = stage["stage_tree"](archive, pristine)
        stage["windows_test"](pristine, host, packaged)
        print(f"INTEGRATION=FACTORY_PREVIEW_AND_OFFLINE_ISOLATION; {len(packaged)} pinned members unchanged", flush=True)

        second = owned / "usage-fixture"
        second.mkdir()
        root, host = second / "便携 中文", second / "unrelated"
        host.mkdir()
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        check(files == packaged, "different exact platform tree between factory and usage fixtures")
        stage["windows_handoff"](root, host, files)
        print("INTEGRATION=REAL_DUAL_ACCOUNT_HANDOFF; low-trust placeholder kept, independent cancellation", flush=True)
        # Keep the generated provider-local state after the handoff, rather
        # than re-extracting again and proving only a first-start scenario.
        functional_overlap(root, host, files, stage)
        stage["assert_unchanged"](root, files)
    check(not owned.exists(), "owned test profiles did not get cleaned up")
    print("RESULT=CURRENT_FULL_WINDOWS_INTEGRATION; pinned package, actual core/isolated loopback; no credentials or uploads", flush=True)


if __name__ == "__main__":
    main()
