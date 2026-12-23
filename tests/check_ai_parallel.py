"""Windows release smoke. Use --root on a fresh, disposable extracted ZIP with cores/antigravity/agy.exe prepared."""
import argparse
import contextlib
import ctypes
from ctypes import wintypes
import hashlib
import http.server
import json
import re
import stat
import struct
import tomllib
import os
from pathlib import Path
import subprocess
import tempfile
import shutil
import zipfile
import threading
import time


MENU = b"Google Antigravity CLI"
REPLY = "local-parallel-response-ok"
MODEL = "gpt-6-sol"
BROWSER_TASK = """
const fs = require('node:fs');
const path = require('node:path');
module.exports = async ({page, context, workspace}) => {
  fs.writeFileSync(path.join(workspace, 'version'), context.browser().version());
  const probe = PROBE_SETTINGS;
  if (probe) {
    const origin = 'http://127.0.0.1:' + probe.port;
    const response = await page.goto(origin + '/', {timeout: 15000});
    if (response?.status() !== 200 || page.url() !== origin + '/') throw new Error('Loopback page failed');
    // Keep the real HTTP cache enabled: Playwright routing disables it.
    await page.evaluate(async ({assets, resumed}) => {
      const key = 'portable-smoke';
      if (localStorage.getItem(key) !== (resumed ? 'keep' : null)) throw new Error('Site state mismatch');
      const stored = await caches.open(key);
      if (!resumed) {
        localStorage.setItem(key, 'keep');
        document.cookie = 'portable_smoke=keep; Path=/; Max-Age=3600; SameSite=Strict';
        await stored.put('/site-owned', new Response('keep'));
      }
      const saved = await stored.match('/site-owned');
      if (!document.cookie.split('; ').includes('portable_smoke=keep') || !saved || await saved.text() !== 'keep')
        throw new Error('Persistent cookie or Cache Storage changed');
      for (const [name, size] of Object.entries(assets)) {
        for (let i = 0; i < 2; ++i) {
          const result = await fetch('/' + name, {credentials:'omit', redirect:'error',
                                                  signal:AbortSignal.timeout(10000)});
          if (result.status !== 200 || await result.text() !== 'portable-body-' + name + ':' + 'x'.repeat(size))
            throw new Error('Cacheable loopback response mismatch');
        }
      }
    }, probe);
  } else {
    await page.setContent('<title>portable-browser-ok</title>');
  }
  const marker = path.join(workspace, 'ready');
  fs.writeFileSync(marker + '.tmp', await page.title());
  fs.renameSync(marker + '.tmp', marker);
  const end = Date.now() + 180000;
  while (!fs.existsSync(path.join(workspace, 'release'))) {
    if (Date.now() > end) throw new Error('Browser release timed out');
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  return await page.title();
};
"""


def require(condition, message):
    if not condition:
        raise AssertionError(message)


class Child:
    """Continuous pipe draining plus time limits; kill only this owned process tree on failure."""
    def __init__(self, command, root, env):
        self.proc = subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.output = bytearray()
        self.thread = threading.Thread(target=self.drain, daemon=True)
        self.thread.start()

    def drain(self):
        while chunk := self.proc.stdout.read1(16384):
            self.output.extend(chunk)
            if len(self.output) > 256 * 1024:
                del self.output[:-128 * 1024]

    def send(self, data):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def until(self, predicate, description, timeout=90):
        deadline = time.monotonic() + timeout
        while not predicate():
            if self.proc.poll() is not None or time.monotonic() >= deadline:
                raise AssertionError(f"Failed waiting for {description}. Exit {self.proc.poll()}. "
                                     + self.output[-1500:].decode("utf-8", "replace"))
            time.sleep(0.12)

    def finish(self, expected=0, timeout=90):
        rc = self.proc.wait(timeout=timeout)
        self.thread.join(timeout=10)
        require(not self.thread.is_alive(), "Child stdout stayed open after completion")
        require(rc == expected, f"Expected exit {expected}, got {rc}. "
                + self.output[-1500:].decode("utf-8", "replace"))
        return bytes(self.output)

    def close(self):
        if self.proc.poll() is None:
            subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                            "/PID", str(self.proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20, check=False)
            self.proc.wait(timeout=20)
        self.proc.stdin.close()
        self.thread.join(timeout=5)
        self.proc.stdout.close()


@contextlib.contextmanager
def model_server(extended=False):
    received, release = threading.Event(), threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            data = json.dumps({"data": [{"id": MODEL, "object": "model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            expected = "/v1/responses" + ("?portable_probe=active" if extended else "")
            if self.path != expected:
                self.send_error(404)
                return
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16 * 1024 * 1024:
                self.send_error(400)
                return
            body = self.rfile.read(size)
            if self.headers.get("Content-Encoding", "identity") != "identity":
                self.send_error(415)
                return
            payload = json.loads(body)
            if (self.headers.get("Authorization") != "Bearer synthetic-fixture-only"
                    or self.headers.get("X-Portable-Probe") != "local-only"
                    or self.headers.get("X-Portable-Env") != "child-only"
                    or payload.get("model") != MODEL
                    or (extended and (payload.get("reasoning") or {}).get("effort") != "high")):
                print("Native provider lost model, effort, auth or static/environment HTTP headers", flush=True)
                self.send_error(400)
                return
            item = {"id": "msg_parallel", "type": "message", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": REPLY, "annotations": []}]}
            response = {"id": "resp_parallel", "object": "response", "model": MODEL, "status": "completed",
                        "output": [item], "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def emit(event):
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()

            emit({"type": "response.created", "response": dict(response, status="in_progress", output=[])})
            received.set()
            deadline = time.monotonic() + 300
            while not release.wait(3):
                if time.monotonic() >= deadline:
                    return
                self.wfile.write(b": holding local response\n\n")
                self.wfile.flush()
            emit({"type": "response.output_item.done", "output_index": 0, "item": item})
            emit({"type": "response.completed", "response": response})

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, received, release
        finally:
            release.set()
            server.shutdown()
            thread.join(timeout=10)


def exclusive_lock_held(path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x80000000, 0, None, 3, 0x80, None)  # read, no sharing, OPEN_EXISTING
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        if error in (32, 33):
            return True
        if error == 2:
            return False
        raise ctypes.WinError(error)
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle(handle)
    return False


def local_env(path, port, extended=False):
    settings = {"CODEX_AUTH_MODE": "api", "CODEX_PROXY_ENABLED": "false", "CODEX_DISABLE_WEBSOCKET": "true",
                "CODEX_HTTP_HEADERS_TOML": "{ 'X-Portable-Probe' = 'local-only' }",
                "CODEX_ENV_HTTP_HEADERS_TOML": "{ 'X-Portable-Env' = 'PORTABLE_TEST_HEADER' }",
                "PORTABLE_TEST_HEADER": "child-only",
                "CODEX_MODEL": MODEL, "CODEX_PROVIDER_MODE": "custom_provider",
                "CODEX_BASE_URL": f"http://127.0.0.1:{port}/v1", "OPENAI_API_KEY": "synthetic-fixture-only"}
    if extended:
        settings.update(CODEX_PROVIDER_ID="portable_probe", CODEX_PROVIDER_NAME="Portable probe",
                        CODEX_REASONING_EFFORT="high", CODEX_MODEL_CONTEXT_WINDOW="131072",
                        CODEX_MODEL_MODALITIES="text", CODEX_STATUS_LINE_DIR_ITEM="current-dir",
                        CODEX_TUI_FULLSCREEN_TRANSCRIPT="true", CODEX_WEB_SEARCH="disabled",
                        CODEX_AUTO_COMPACT_LIMIT="96000", CODEX_MAX_AGENT_THREADS="3",
                        CODEX_VERBOSITY="low", CODEX_REASONING_SUMMARY="none",
                        CODEX_IMAGE_STORAGE="codex_home", CODEX_USE_MEMORIES="false",
                        CODEX_TUI_ANIMATIONS="false", CODEX_TUI_COPY_ON_SELECT="never",
                        CODEX_QUERY_PARAMS_TOML="{ 'portable_probe' = 'active' }")
    with path.open("x", encoding="utf-8") as stream:
        for key, value in settings.items():
            stream.write(f'$env:{key} = "{value}"\n')


CACHE_ASSETS = {"small": 2048, "large": 131072}


@contextlib.contextmanager
def cache_origin():
    """One fixed loopback origin across the two browser lifetimes; never forward requests."""
    hits = {name: 0 for name in CACHE_ASSETS}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(400)
                return
            if self.path == "/":
                body = b'<title>portable-browser-ok</title><link rel="icon" href="data:,">'
                kind, policy = "text/html", "no-store"
            elif self.path.startswith("/") and self.path[1:] in CACHE_ASSETS:
                name = self.path[1:]
                hits[name] += 1
                body = f"portable-body-{name}:".encode() + b"x" * CACHE_ASSETS[name]
                kind, policy = "text/plain", "public, max-age=3600, immutable"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", policy)
            self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; img-src data:")
            self.end_headers()
            self.wfile.write(body)

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, hits
        finally:
            server.shutdown()
            thread.join(timeout=10)


def cache_file(path):
    """Read only this runner's synthetic cache, never emit names, keys or file contents."""
    digest = hashlib.sha256()
    marker = b"portable-body-"
    found, tail = False, b""
    with path.open("rb") as stream:
        header = stream.read(16)
        stream.seek(0)
        while chunk := stream.read(256 * 1024):
            digest.update(chunk)
            found |= marker in tail + chunk
            tail = chunk[-len(marker):]
    return header, found, digest.digest()


def observe_cache(root, version, preview):
    # Only the runner's private, freshly extracted test copy. Do not select a
    # cache backend: Windows may emit blockfiles, Simple records or neither.
    # Factory reset now clears all runtime state after explicit RESET. This
    # parallel test checks a non-mutating preview, not the retired selective
    # cache cleaner; confirmed reset is verified by its separate native suite.
    require(root == Path(os.environ["RUNNER_TEMP"]) / "双开 验收" / "AI-Portable",
            "Cache probe requires disposable runner copy")
    expected = json.loads((root / "tool/automation/browser-manifest.json").read_bytes())["browserVersion"]
    require(version == expected, "The running Chromium build does not match this ZIP")
    state = root / "cache/browser"
    local_state = state / "profile/Local State"
    require(local_state.is_file(), "Missing persistent browser state")
    for path in (root / "cache", state, state / "profile", local_state, state / "cache"):
        require(not path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "Unexpected link in disposable browser state")
    retained = {local_state: hashlib.sha256(local_state.read_bytes()).digest()}
    block_index = False
    block_folder = None
    blocks = sqlite = markers = total = 0
    simple = []

    def fail_scan(error):
        raise error

    for directory, dirs, files in os.walk(state / "cache", onerror=fail_scan):
        folder = Path(directory)
        for name in dirs + files:
            require(not (folder / name).lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                    "Unexpected link in disposable cache")
        for name in files:
            path = folder / name
            require(path.lstat().st_nlink == 1, "Unexpected shared file in disposable cache")
            header, marker, digest = cache_file(path)
            total += 1
            markers += marker
            magic = int.from_bytes(header[:4], "little")
            if ((name == "index" and magic == 0xc103cac3) or
                    (re.fullmatch(r"data_[0-9]+", name) and magic == 0xc104cac3)):
                block_index |= name == 'index'
                if name == 'index' and folder.relative_to(state / "cache").as_posix() in (
                        "Cache_Data", "Cache/Cache_Data", "Default/Cache_Data", "Default/Cache/Cache_Data"):
                    block_folder = folder
                blocks += 1
            sqlite += header == b"SQLite format 3\x00"
            if (re.fullmatch(r"[0-9a-f]{16}_[01s]", name)
                    and int.from_bytes(header[:8], "little") == 0xfcfb6d1ba7725c30):
                simple.append(path)
            else:
                retained[path] = digest
    before = snapshot_lab_tree(state)
    if block_folder is None:
        report = preview()
    else:
        # A valid-looking leftover Simple entry must survive in an actual
        # Blockfile folder. Remove only our own probe before the next start.
        sentinel = block_folder / (os.urandom(8).hex() + "_1")
        fixture = (struct.pack("<QIIII", 0xfcfb6d1ba7725c30, 5, 1, 0, 0) + b"k" +
                   struct.pack("<QIIII", 0xf4fa6f45970d41d8, 0, 0, 0, 0))
        with sentinel.open("xb") as stream:
            stream.write(fixture)
        try:
            report = preview()
            require(sentinel.read_bytes() == fixture, "Preview changed a Simple lookalike in a Blockfile folder")
            print("PASS preview mixed Blockfile: Simple lookalike preserved", flush=True)
        finally:
            sentinel.unlink(missing_ok=True)
    require(b"CLEANUP_PREVIEW" in report and b"CLEANUP_RESET_OK" not in report,
            "Browser cache observation did not perform a read-only reset preview")
    require(snapshot_lab_tree(state) == before, "Reset preview changed browser cache or profile")
    for path, digest in retained.items():
        with path.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").digest() == digest,
                    "Cleanup changed Local State or a non-Simple cache file")
    removed = sum(not path.exists() for path in simple)
    require(removed == 0, "Reset preview removed a Simple cache file")
    print(f"PASS bundled Chromium={version} cache_files={total} body_markers={markers} "
          f"blockfiles_preserved={blocks} sqlite_headers={sqlite} simple_headers_seen={len(simple)} "
          f"simple_removed={removed} profile_retained=true", flush=True)


def check_settings(root, cfg, provider, extended):
    require(cfg.get("approvals_reviewer") == "user", "Reviewer differs from common preset")
    for section, fields in (
        (cfg, {"web_search":"disabled", "model_auto_compact_token_limit":96000,
               "model_verbosity":"low", "model_reasoning_summary":"none"}),
        (cfg.get("agents", {}), {"max_concurrent_threads_per_session":3}),
        (cfg.get("memories", {}), {"use_memories":False}),
        (cfg.get("tools", {}).get("image_generation", {}), {"storage":"codex_home"}),
        (cfg["tui"], {"animations":False, "copy_on_select":"never"}),
    ):
        for key, expected in fields.items():
            require((key in section and section[key] == expected and type(section[key]) is type(expected))
                    if extended else key not in section, "Missing or stale typed setting: " + key)
    require(cfg["tui"]["fullscreen_transcript"] is extended, "Fullscreen setting ignored or stale")
    status = (["current-dir"] if extended else []) + ["model-with-reasoning"]
    require(cfg["tui"]["status_line"] == status, "Status line setting ignored or stale")
    require(cfg["model_provider"] == ("portable_probe" if extended else "myproxy")
            and provider["name"] == ("Portable probe" if extended else "My Proxy"), "Provider selection drift")
    require(provider.get("query_params", {}) == ({"portable_probe": "active"} if extended else {}),
            "Query override missing or stale")
    require(cfg.get("model_reasoning_effort") == ("high" if extended else None)
            and cfg.get("model_context_window") == (131072 if extended else None), "Model overrides missing or stale")
    catalog = Path(cfg["model_catalog_json"]).resolve(strict=True)
    require(catalog.is_relative_to(root.resolve()), "External catalog")
    model = json.loads(catalog.read_text(encoding="utf-8-sig"))["models"][0]
    require(model["slug"] == MODEL and model["use_responses_lite"] is False, "Third-party model drift")
    if extended:
        require(model["input_modalities"] == ["text"]
                and model["context_window"] == model["max_context_window"] == 131072, "Catalog override lost")
    child = cfg["shell_environment_policy"]["set"]
    require(cfg["service_tier"] == "default" and cfg["features"]["fast_mode"] is False,
            "Fast-mode policy drift")
    require(cfg["shell_environment_policy"]["inherit"] == "core", "Shell isolation drift")
    for key in ("CODEX_PROXY_ENABLED", "CODEX_PROXY_FOR_SUBPROCESS", "CODEX_SANDBOX_NETWORK_ACCESS"):
        require(child.get(key) == "false", "Unexpected network policy: " + key)
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "CODEX_HOME", "CODEX_SQLITE_HOME",
                "CODEX_INSTALL_DIR", "CODEX_PYTHON", "ANDROID_USER_HOME", "ANDROID_SDK_HOME", "ADB_VENDOR_KEYS",
                "APKTOOL_FRAMEWORK_DIR", "FRIDA_CACHE_DIR", "MITMPROXY_HOME", "APPIUM_HOME",
                "APK_LAB_CACHE_DIR", "APK_LAB_TMP_DIR", "APK_LAB_JOBS_DIR"):
        require(child.get(key) and Path(child[key]).resolve().is_relative_to(root.resolve()), "Child path drift: " + key)
    require("OPENAI_API_KEY" not in child and "PORTABLE_TEST_HEADER" not in child, "Provider input in shell policy")
    print("PASS configuration and loopback request extended=" + str(extended), flush=True)


def check_scenario(root, env, browser_work, start_first, close_first, check_browser, origin):
    windows = Path(env["SystemRoot"]) / "System32"
    cmd = str(windows / "cmd.exe")
    ai = [cmd, "/d", "/v:off", "/c", "启动AI.bat"]
    cleanup = [cmd, "/d", "/v:off", "/c", "清理缓存.bat", "-WhatIf"]
    locks = {name: root / file for name, file in (("codex", ".codex-portable.instance.lock"),
                                                  ("google", ".antigravity.instance.lock"))}
    google_args = ai + ["--antigravity"]
    codex_args = ai + ["--codex", "--portable-auth=api", "exec", "--skip-git-repo-check",
                       "--json", "Return the synthetic text."]
    # Alternate non-default and default runs. The latter must not keep stale settings.
    extended = close_first == "codex"
    with model_server(extended) as (port, received, release), contextlib.ExitStack() as stack:
        settings = root / "env.local.ps1"
        local_env(settings, port, extended)
        stack.callback(settings.unlink)
        stack.callback(release.set)

        def launch(args):
            child = Child(args, root, env)
            stack.callback(child.close)
            # Codex exec reads extra prompt bytes up to EOF even when the
            # prompt was supplied as argv. Only the menu needs live input.
            if args != google_args:
                child.proc.stdin.close()
            return child

        def preview(code):
            output = launch(cleanup).finish(code)
            if code == 0:
                require(b"CLEANUP_PREVIEW" in output, "Idle cleanup never reached its preview")
            return output

        clients = {}
        for name in (start_first, "google" if start_first == "codex" else "codex"):
            child = launch(google_args if name == "google" else codex_args)
            clients[name] = child
            if name == "google":
                child.until(lambda: MENU in child.output, "Google menu")
            else:
                child.until(received.is_set, "real Codex request to loopback Responses")
                config = (root / "home/config.toml").read_text(encoding="utf-8-sig")
                cfg = tomllib.loads(config)
                provider = cfg["model_providers"][cfg["model_provider"]]
                for key, expected in {
                    "model": MODEL, "check_for_update_on_startup": False,
                    "sandbox_mode": "workspace-write", "approval_policy": "on-request",
                    "cli_auth_credentials_store": "file", "mcp_oauth_credentials_store": "file",
                }.items():
                    require(cfg.get(key) == expected, "Generated setting mismatch " + key)
                check_settings(root, cfg, provider, extended)
                require(cfg["sandbox_workspace_write"]["network_access"] is False, "Sandbox network drift")
                require(provider["base_url"].rstrip("/") == f"http://127.0.0.1:{port}/v1" and
                        provider["wire_api"] == "responses" and provider["supports_websockets"] is False,
                        "Provider settings did not reach generated TOML")
                for flag in ("apps", "plugins", "plugin_sharing", "in_app_voice", "in_app_dictation"):
                    require(cfg["features"][flag] is False, "Unexpected feature " + flag)
            require(exclusive_lock_held(locks[name]), f"{name} did not hold its own lock")
        require(all(exclusive_lock_held(p) for p in locks.values()), "Client locks are not held simultaneously")
        preview(2)

        if check_browser:
            browser_work = browser_work / f"browser-{start_first}-{close_first}"
            browser_work.mkdir()
            task = browser_work / "hold.cjs"
            probe = None
            if origin is not None:
                cache_port, hits = origin
                before_hits = hits.copy()
                probe = {"port": cache_port, "assets": CACHE_ASSETS, "resumed": start_first == "google"}
            task.write_text(BROWSER_TASK.replace("PROBE_SETTINGS", json.dumps(probe)), encoding="ascii")
            args = [str(windows / "WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-File", str(root / "tool/automation/start-browser.ps1"),
                    "-TaskAuthorized", "-Workspace", str(browser_work), "-TaskScript", str(task),
                    "-TaskTimeoutSec", "240"]
            owner = launch(args)
            owner.until(lambda: (browser_work / "ready").is_file(), "shared Chromium task", timeout=120)
            require((browser_work / "ready").read_text() == "portable-browser-ok", "Chromium page did not run")
            require(exclusive_lock_held(root / ".codex-browser.instance.lock"), "Browser lock was not held")
            contender = launch(args)
            refused = contender.finish(1, timeout=35)
            require(b"Browser state is in use" in refused, "Second browser failed outside the shared lock")

        for name in (close_first, "google" if close_first == "codex" else "codex"):
            child = clients[name]
            if name == "google":
                # Exercise the running menu and its real package tool/hash verification.
                # A missing-core error also names agy.exe. Accept only this
                # check's complete success line, not earlier terminal output.
                start = len(child.output)
                child.send(b"i\r\n")
                child.until(lambda: MENU in child.output[start:], "Google offline tools check")
                require(b"ANTIGRAVITY_OFFLINE_CHECK=OK" in child.output[start:].splitlines(),
                        "Google offline tools check did not finish successfully")
                child.send(b"q\r\n")
                child.finish()
            else:
                release.set()
                require(REPLY.encode() in child.finish(), "Real Codex did not consume the released response")
            require(not exclusive_lock_held(locks[name]), f"Closed {name} leaked its lock")
            if name == close_first:
                other = "google" if name == "codex" else "codex"
                require(clients[other].proc.poll() is None and exclusive_lock_held(locks[other]),
                        f"Closing {name} affected the surviving {other}")
                preview(2)
            if check_browser:
                require(owner.proc.poll() is None and exclusive_lock_held(root / ".codex-browser.instance.lock"),
                        f"Closing {name} interrupted the shared browser")
        if check_browser:
            # Neither adapter owns this task. Keep it active with both clients
            # gone: cleanup must still refuse it, then the same page must answer.
            require(b"CLEANUP_STOPPED stage=LOCK_BROWSER" in preview(2),
                    "Browser-only busy preview failed outside the browser lock")
            if os.environ.get("GITHUB_ACTIONS") == "true":
                # -Yes is intentionally not authorization for factory RESET.
                # The immediately preceding -WhatIf already proved the busy
                # browser lock is enforced; decline must not stop the browser.
                cancelled = launch(cleanup[:-1] + ["-Yes"]).finish(0)
                require(b"CLEANUP_CANCELLED" in cancelled and b"CLEANUP_RESET_OK" not in cancelled,
                        "Redirected legacy -Yes did not cancel factory reset")
                require(owner.proc.poll() is None and exclusive_lock_held(root / ".codex-browser.instance.lock"),
                        "Cancelled cleanup interrupted Chromium")
            (browser_work / "release").touch()
            require(b"portable-browser-ok" in owner.finish(), "Original browser did not finish")
            require(not exclusive_lock_held(root / ".codex-browser.instance.lock"), "Browser lock leaked")
        preview(0)
        if check_browser and origin is not None:
            requests = {key: hits[key] - before_hits[key] for key in CACHE_ASSETS}
            if not probe["resumed"]:
                require(all(requests.values()), "First Chromium launch did not request both fixtures")
            print(f"PASS cacheable_loopback resumed={probe['resumed']} fetches_per_asset=2 "
                  f"origin_small={requests['small']} origin_large={requests['large']}", flush=True)
            observe_cache(root, (browser_work / "version").read_text(encoding="ascii"),
                          lambda: launch(cleanup).finish())
        survival = "passed" if check_browser else "not-run"
        print(f"PASS start={start_first} first_close={close_first} browser_contention={check_browser} "
              f"survives_both_exits={survival}", flush=True)


def snapshot_lab_tree(folder):
    # Only the CI-created trees. Never log their paths or contents.
    snapshot = {}
    for path in folder.rglob("*"):
        info = path.lstat()
        require(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT, "Linked browser state")
        if stat.S_ISDIR(info.st_mode):
            snapshot[path] = None
            continue
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Unexpected browser state")
        with path.open("rb") as stream:
            snapshot[path] = hashlib.file_digest(stream, "sha256").digest()
    require(snapshot, "Missing browser state")
    return snapshot


def probe_official_cache_clear(root, env, work, origin):
    """CI-only proof: never point cache eviction at the legacy tree or at a user's profile."""
    runner = Path(os.environ["RUNNER_TEMP"])
    require(root == runner / "双开 验收" / "AI-Portable" and not (root / ".git").exists(),
            "Cache experiment requires the disposable copy")
    cache = root / "cache/browser/cache"
    profile = root / "cache/browser/profile"
    dedicated = root / "cache/browser/http-lab-v1"
    require(not os.path.lexists(dedicated), "Never adopt an existing directory")
    index = [p for p in cache.rglob("index") if cache_file(p)[0][:4] == bytes.fromhex("c3ca03c1")]
    if len(index) != 1:
        print("BLOCKFILE_PROBE=NOT_RUN unsupported layout", flush=True)
        return
    lab = root / "tmp/http-probe"
    lab.mkdir(parents=True)
    ci = Path(__file__).resolve().parents[1] / "ci/ai-windows"
    shutil.copyfile(ci / "cache-probe.cjs", lab / "probe.cjs")
    (lab / "synthetic-only").touch(exist_ok=False)
    # Clearing the old directory itself removed this file in #49138453074.
    decoy = index[0].parent / "non_cache_fixture.txt"
    with decoy.open("xb") as out:
        out.write(b"retain")
    legacy = snapshot_lab_tree(cache)
    shell = Path(env["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    ps = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
    locks = [root / name for name in (".codex-portable.instance.lock", ".antigravity.instance.lock",
                                       ".codex-browser.instance.lock")]
    port, hits = origin

    def read_task(folder):
        folder.mkdir()
        (folder / "release").touch()
        script = folder / "read.cjs"
        options = {"port": port, "assets": CACHE_ASSETS, "resumed": True}
        script.write_text(BROWSER_TASK.replace("PROBE_SETTINGS", json.dumps(options)), encoding="ascii")
        return script

    def trial(phase, expected):
        initial = hits.copy()
        if phase == "clear":
            before = snapshot_lab_tree(profile)
            require(profile / "Local State" in before, "Missing persistent profile")
        else:
            read_task(lab / phase)
        probe = Child(ps + [str(ci / "cache-probe.ps1"), str(root), str(lab), phase], root,
                      {**env, "GITHUB_ACTIONS": "true", "RUNNER_TEMP": str(runner)})
        try:
            probe.proc.stdin.close()
            probe.until(lambda: (lab / (phase + ".ready")).is_file(), "locked probe: " + phase, timeout=120)
            require(all(exclusive_lock_held(p) for p in locks), "Cache probe missing package locks")
            (lab / (phase + ".proceed")).touch(exist_ok=False)
            probe.finish(timeout=100)
        finally:
            probe.close()
        require(not any(exclusive_lock_held(p) for p in locks), "Cache probe leaked locks")
        activity = json.loads((lab / (phase + ".done")).read_bytes())
        require(snapshot_lab_tree(cache) == legacy, "Dedicated experiment changed legacy cache or decoy")
        if phase == "clear":
            require(activity["requests"] == 0 and before == snapshot_lab_tree(profile),
                    "Isolated clear contacted a page or changed persistent profile")
        else:
            require((lab / phase / "ready").read_text() == "portable-browser-ok", "Missing site-state checks")
        small, large = (hits[name] - initial[name] for name in ("small", "large"))
        print(f"BLOCKFILE_PROBE dedicated={phase} small_hits={small} large_hits={large} legacy_unchanged=true "
              f"page_requests={activity['requests']} denied_loopback={activity['denied']}", flush=True)
        require((small, large) == (expected, expected), "Unexpected dedicated HTTP cache result")

    trial("create", 1)
    trial("reopen", 0)
    files = [file for file, digest in snapshot_lab_tree(dedicated).items() if digest is not None]
    block = dedicated / "Default/Cache/Cache_Data"
    require(block / "index" in files and cache_file(block / "index")[0][:4] == bytes.fromhex("c3ca03c1"),
            "Unexpected candidate backend; no cleanup performed")
    database = [p for p in files if p.parent == block]
    bodies = sum(cache_file(p)[1] for p in database)
    other = sum(not re.fullmatch(r"index|data_[0-9]+|f_[0-9a-fA-F]{6}", p.name) for p in database)
    print(f"BLOCKFILE_PROBE database={len(database)} body_markers={bodies} "
          f"other_database_names={other} files_elsewhere={len(files)-len(database)}", flush=True)
    require(bodies >= 2 and other == 0, "Ambiguous candidate database; no cleanup performed")
    trial("clear", 0)
    trial("verify", 1)

    # The ordinary launcher must still see the untouched original warm cache.
    initial = hits.copy()
    old = work / "original-cache"
    script = read_task(old)
    owner = Child(ps + [str(root / "tool/automation/start-browser.ps1"), "-TaskAuthorized",
                        "-Workspace", str(old), "-TaskScript", str(script), "-TaskTimeoutSec", "90"], root, env)
    try:
        owner.proc.stdin.close()
        owner.finish(timeout=135)
    finally:
        owner.close()
    require((old / "ready").read_text() == "portable-browser-ok" and initial == hits,
            "Original browser route no longer warm")
    require(decoy.is_file() and decoy.read_bytes() == b"retain", "Original decoy missing")
    print("BLOCKFILE_PROBE legacy_warm=true decoy_retained=true "
          "cookie_local_storage_cache_storage=retained", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    root = parser.parse_args().root.absolute()
    require(os.name == "nt", "Native Windows x64 required")
    require(not (root / ".git").exists() and not (root / "env.local.ps1").exists(),
            "--root must be a fresh disposable extraction (no checkout or personal configuration)")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # Exercise only untouched archive members, including the Google executable.
        base = Path(os.environ["RUNNER_TEMP"])
        archive = Path(os.environ["AI_VERIFIED_ARCHIVE"])
        dest = base / "双开 验收"
        dest.mkdir()
        with zipfile.ZipFile(archive) as package:
            package.extractall(dest)
        pristine = dest / "AI-Portable"
        root = pristine
    for path in ("home/auth.json", "home/auth-browser.json", "home/auth-account-json.json",
                 "antigravity/home/.gemini", "antigravity/home/menu.json"):
        require(not (root / path).exists(), "The smoke test needs unused AI profiles")
    pin = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())
    with (root / "cores/antigravity/agy.exe").open("rb") as exe:
        require(hashlib.file_digest(exe, "sha512").hexdigest() == pin["sha512"], "Prepare official cores/antigravity/agy.exe first")
    keep = ("SystemRoot", "SystemDrive", "WINDIR", "ComSpec", "PATHEXT", "OS", "PROCESSOR_ARCHITECTURE",
            "USERNAME", "COMPUTERNAME", "NUMBER_OF_PROCESSORS")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env["PATH"] = str(Path(env["SystemRoot"]) / "System32")
    (root / "work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="parallel-smoke-", dir=root / "work") as tmp:
        work = Path(tmp)
        for key in ("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            env[key] = str(work)
        env["PSModulePath"] = str(Path(env["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/Modules")
        env["PSModuleAnalysisCachePath"] = str(work / "module-analysis")
        with (cache_origin() if os.environ.get("GITHUB_ACTIONS") == "true" else contextlib.nullcontext()) as origin:
            for start in ("codex", "google"):
                for close in ("codex", "google"):
                    check_scenario(root, env, work, start, close, start == close, origin)
            if origin is not None:
                probe_official_cache_clear(root, env, work, origin)


if __name__ == "__main__":
    main()
