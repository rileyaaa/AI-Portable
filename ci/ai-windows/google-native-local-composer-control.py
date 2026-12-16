"""Measure original Windows agy's chat editor with its documented custom endpoint.

Nothing authenticates to Google. This ephemeral diagnostic uses a non-secret
fixture string, local stub metadata only, no forwarded connections, no
generation, and no changes to the portable launcher's account options.
"""
from contextlib import contextmanager
import ctypes as c
import http.server
import json
import msvcrt
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
FIRST = "wysjqz"
EXTRA = "mktf"
MODEL = dict(name="models/gemini-2.5-flash", displayName="Gemini 2.5 Flash",
             inputTokenLimit=1048576, outputTokenLimit=65536, supportedGenerationMethods=["generateContent"])


def check(ok, note):
    if not ok:
        raise AssertionError(note)


@contextmanager
def fixture():
    events = {"metadata_gets": 0, "blocked_proxy_connects": 0, "blocked_generation_requests": 0, "other_requests": 0,
              "denied_oauth_hosts": 0, "denied_model_hosts": 0, "denied_cloud_assist_hosts": 0,
              "denied_google_storage_hosts": 0, "denied_other_hosts": 0}
    handlers = threading.Lock()

    class Local(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def record(self, event):
            with handlers:
                events[event] += 1

        def respond(self, status, value):
            data = json.dumps(value, separators=(",", ":")).encode("ascii")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
            except (OSError, ConnectionError):
                pass

        def do_CONNECT(self):
            self.record("blocked_proxy_connects")
            host = self.path.rsplit(":", 1)[0].casefold()
            category = ("denied_oauth_hosts" if host in ("accounts.google.com", "oauth2.googleapis.com")
                        else "denied_model_hosts" if host == "generativelanguage.googleapis.com"
                        else "denied_cloud_assist_hosts" if host in ("cloudcode-pa.googleapis.com", "daily-cloudcode-pa.sandbox.googleapis.com")
                        else "denied_google_storage_hosts" if host == "storage.googleapis.com"
                        else "denied_other_hosts")
            self.record(category)
            self.respond(403, {"error": "diagnostic does not forward connections"})

        def do_GET(self):
            url = urlsplit(self.path)
            if not url.scheme and not url.netloc and url.path in ("/v1/models", "/v1beta/models"):
                self.record("metadata_gets")
                self.respond(200, {"models": [MODEL]})
            elif not url.scheme and not url.netloc and url.path in (
                    "/v1/models/gemini-2.5-flash", "/v1beta/models/gemini-2.5-flash"):
                self.record("metadata_gets")
                self.respond(200, MODEL)
            else:
                self.record("other_requests")
                self.respond(404, {"error": "unsupported diagnostic route"})

        def do_POST(self):
            # No streaming, authentication endpoints, upstream access or model
            # requests are implemented. Never read or retain a request body.
            self.record("blocked_generation_requests")
            self.respond(405, {"error": "this is an editor-only diagnostic"})

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_port, events
        finally:
            server.shutdown()
            worker.join(4)
            check(not worker.is_alive(), "owned non-forwarding fixture did not stop")


def read_when(native, win, proc, output, predicate, label, timeout=10):
    until = time.monotonic() + timeout
    while time.monotonic() < until and proc.poll() is None:
        view = native["snapshot"](output, win)
        body = native["text_of"](view)
        check("https://accounts.google.com/" not in body and "code_challenge=" not in body,
              "auth-screen fallback was not allowed to proceed")
        if predicate(view, body):
            return view
        time.sleep(.18)
    raise AssertionError(label)


def text_keys(native, physical, handle, text):
    check(text in (FIRST, EXTRA, "/", "/con", "con"), "unexpected fixture input")
    for ch in text:
        physical["key"](native, handle, 0xBF if ch == "/" else ord(ch.upper()), ord(ch))


def own_console(root, mode, port):
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    physical = runpy.run_path(str(HERE.with_name("google-native-preauth-active-text.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    menu = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    folder = root / mode
    folder.mkdir()
    paths = {k: folder / subpath for k, subpath in {
        "HOME": "home", "USERPROFILE": "home", "GEMINI_HOME": "home/.gemini", "APPDATA": "appdata/roaming",
        "LOCALAPPDATA": "appdata/local", "PROGRAMDATA": "appdata/program", "XDG_CONFIG_HOME": "appdata/config",
        "XDG_DATA_HOME": "appdata/data", "XDG_CACHE_HOME": "cache", "TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp",
    }.items()}
    for p in set(paths.values()):
        p.mkdir(parents=True, exist_ok=True)
    local_cli = paths["GEMINI_HOME"] / "antigravity-cli"
    local_cli.mkdir()
    settings = {"modelProvider": "gemini", "colorScheme": "terminal", "altScreenMode": mode,
                "model": "Portable local editor fixture", "showTips": False, "toolPermission": "strict",
                # Only an officially documented custom model entry in a
                # scratch profile; the portable launcher stays unchanged.
                "customModelsConfig": {"customModels": {"portable_editor_fixture": {
                    "modelName": f"gemini-api://127.0.0.1:{port}/v1beta/models/gemini-2.5-flash",
                    "label": "Portable local editor fixture",
                    "maxTokens": 8192,
                    "modelFeatures": {"supportsToolCalls": False, "supportsThinking": False},
                }}}}
    (local_cli / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    system = Path(os.environ["SystemRoot"]) / "System32"
    local = f"http://127.0.0.1:{port}"
    env = {k: str(p) for k, p in paths.items()}
    env.update(SYSTEMROOT=str(system.parent), WINDIR=str(system.parent), SystemDrive=system.drive,
               ComSpec=str(system / "cmd.exe"), PATH=str(system), TERM="xterm-256color",
               HOMEDRIVE=paths["HOME"].drive, HOMEPATH=str(paths["HOME"])[2:],
               HTTP_PROXY=local, HTTPS_PROXY=local, ALL_PROXY=local, NO_PROXY="127.0.0.1,localhost,::1",
               GEMINI_API_KEY="PORTABLE-LOOPBACK-ONLY-FIXTURE-NOT-A-CREDENTIAL", GOOGLE_GEMINI_BASE_URL=local,
               AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true")
    data = {"launch_context_seen": False, "signed_out_picker_seen": False, "workspace_prompt_seen": False,
            "expected_editor_hint_seen": False, "slash_canary_seen": False, "provider_header_seen": False,
            "configuration_error_seen": False, "network_diagnostic_seen": False, "max_nonempty_rows": 0}
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    key_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    output, keyboard = (c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in (out_fd, key_fd))
    k = native["K"]
    proc = None
    try:
        check(k.SetConsoleCP(950) and k.SetConsoleOutputCP(950), "owned CP950 console unavailable")
        win["standalone_console_width"](output, 72)
        with menu["console_modes"](k, [keyboard, output, output]):
            proc = subprocess.Popen([str(root / "cores/antigravity/agy.exe"), "--sandbox", "--mode", "plan",
                                     "--log-file", str(paths["TEMP"] / "owned-editor.log")],
                                    cwd=folder, env=env, stdin=key_fd, stdout=out_fd, stderr=out_fd)

            stable = [None]

            def ready(shot, body):
                lower = body.casefold()
                data["max_nonempty_rows"] = max(data["max_nonempty_rows"], sum(bool(x.strip()) for x in body.splitlines()))
                data["provider_header_seen"] |= "gemini api key" in lower
                data["configuration_error_seen"] |= any(q in lower for q in (
                    "settings error", "invalid setting", "missing api key", "gemini_api_key is not set"))
                data["network_diagnostic_seen"] |= any(q in lower for q in (
                    "network", "connect", "fetching", "loading", "proxy"))
                data["launch_context_seen"] |= any(q in lower for q in (
                    "gemini api key", "gemini 2.5 flash", "gemini-2.5-flash", "portable local editor fixture"))
                data["signed_out_picker_seen"] |= any(q in lower for q in (
                    "google oauth", "continue with google", "choose your authentication"))
                data["workspace_prompt_seen"] |= "trust this workspace" in lower or "do you trust" in lower
                data["expected_editor_hint_seen"] |= any(q in lower for q in (
                    "type a message", "type your prompt", "ask anything", "shift+tab", "ctrl+g", "ctrl+c"))
                locally_configured = ("portable local editor fixture" in lower and
                                      data["max_nonempty_rows"] >= 10 and not data["configuration_error_seen"] and
                                      not data["signed_out_picker_seen"] and not data["workspace_prompt_seen"])
                settled = shot == stable[0]
                stable[0] = shot
                # Do not require guessed English placeholder prose: the
                # active field is proven only by visible unsubmitted typing.
                return locally_configured and settled

            read_when(native, win, proc, output, ready, "native local-provider composer was not established", timeout=33)
            text_keys(native, physical, keyboard, FIRST)
            narrow = read_when(native, win, proc, output, lambda _, body: FIRST in body,
                               "native composer did not render typed text in the small window")
            print(f"AGY_OFFLINE_EDITOR_STAGE mode={mode} stage=real_small_window_edit columns={narrow[0]}", flush=True)
            maxed, action, _ = native["widen"](output, win, narrow[0])
            wide = read_when(native, win, proc, output, lambda shot, body: shot[0] > narrow[0] and FIRST in body,
                             "native composer did not retain input throughout the maximize")
            text_keys(native, physical, keyboard, EXTRA)
            typed = read_when(native, win, proc, output, lambda _, body: FIRST + EXTRA in body,
                              "native composer did not append ordinary text while maximized")
            print(f"AGY_OFFLINE_EDITOR_STAGE mode={mode} stage=real_maximized_edit columns={typed[0]}", flush=True)
            for _ in FIRST + EXTRA:
                physical["key"](native, keyboard, 0x08, 0x08)
            cleared = read_when(native, win, proc, output, lambda _, body: FIRST not in body and EXTRA not in body,
                                "native composer left typed text after ordinary deletion")
            text_keys(native, physical, keyboard, "/")

            def palette(_, body):
                lower = body.casefold()
                # These full commands were not typed. Their appearances,
                # distinct from the pre-slash viewport, prove a real palette.
                base = native["text_of"](cleared).casefold()
                seen = sum(1 for phrase in ("/agents", "/config", "/model", "/resume", "/clear", "/copy",
                                            "/help", "/context", "/diff", "/changelog", "/add-dir")
                           if phrase in lower and phrase not in base) >= 2
                data["slash_canary_seen"] |= seen
                return seen

            commands = read_when(native, win, proc, output, palette,
                                 "native slash palette did not visibly open without a submission")
            text_keys(native, physical, keyboard, "con")
            filtered = read_when(native, win, proc, output, lambda _, body: "/con" in body and
                                 any(q in body.casefold() for q in ("/config", "/context")),
                                 "native slash prefix did not retain a real matching command")
            check(wide[0] == typed[0] == cleared[0] == commands[0] == filtered[0],
                  "the console did not remain maximized for active typing")
            edits = narrow, wide, typed
            duplicate_text = max(native["text_of"](shot).count(FIRST) - 1 for shot in edits)
            repeated_rows = max(native["classify"](shot)["duplicated_long_row_kinds"]
                                for shot in (narrow, wide, typed, cleared, commands, filtered))
            print(f"AGY_ORIGINAL_LOCAL_COMPOSER mode={mode} actual_maximize={maxed} action={action} "
                  f"columns={narrow[0]}->{wide[0]} typed_before_and_after=yes cleared=yes visible_slash_palette=yes "
                  f"visible_prefix_filter=yes duplicated_edit_marker_peak={duplicate_text} "
                  f"duplicated_long_row_kinds_peak={repeated_rows} enter_submitted=no", flush=True)
    finally:
        print("AGY_LOCAL_BOUNDARY " + json.dumps(data, sort_keys=True), flush=True)
        if proc is not None and proc.poll() is None:
            subprocess.run([str(system / "taskkill.exe"), "/pid", str(proc.pid), "/t", "/f"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            proc.wait(timeout=8)
        os.close(key_fd)
        os.close(out_fd)
    check(not list(paths["HOME"].rglob("*oauth-token*")), "loopback editor diagnostic must not create OAuth tokens")


def main():
    pin = json.loads((REPO / "cores/antigravity/antigravity-core.json").read_bytes())
    check(pin.get("version") == "1.5.29", "must retain the existing pin")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="agy-original-editor-only-", dir=os.environ["RUNNER_TEMP"]) as d:
        root = Path(d).resolve()
        exe = root / "cores/antigravity/agy.exe"
        exe.parent.mkdir(parents=True)
        win["stage_official"](exe)
        with fixture() as (port, events):
            for mode in ("default", "always"):
                run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--owned", str(root), mode, str(port)],
                                     cwd=root, env=win["fixture_environment"](root), stdin=subprocess.DEVNULL,
                                     capture_output=True, creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=115)
                output = [line for line in run.stdout.decode("utf-8", "replace").splitlines()
                          if line.startswith(("AGY_ORIGINAL_LOCAL_COMPOSER ", "AGY_LOCAL_BOUNDARY ", "AGY_OFFLINE_EDITOR_STAGE "))]
                for line in output:
                    print(line, flush=True)
                fixed = ("fallback was not allowed", "composer was not established", "did not render typed text",
                         "retain input throughout", "did not append ordinary text", "left typed text", "slash palette",
                         "slash prefix", "console did not remain", "must not create OAuth tokens")
                errors = run.stderr.decode("utf-8", "replace")
                types = re.findall(r"(?m)^([A-Za-z]+(?:Error|Exception)):", errors)
                guards = tuple(label for label in fixed if label in errors)
                print("AGY_OWNED_LOOPBACK_COUNTS " + json.dumps(events, sort_keys=True), flush=True)
                check(run.returncode == 0 and sum(x.startswith("AGY_ORIGINAL_LOCAL_COMPOSER ") for x in output) == 1,
                      f"bounded composer observation unavailable mode={mode} guards={guards} types={types[-2:]}")
            check(events["blocked_generation_requests"] == 0, "nothing should be sent to a model")
    print("RESULT=ORIGINAL_NATIVE_COMPOSER_ONLY; local fixture; no Google sign-in, response or release", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    if len(sys.argv) == 5 and sys.argv[1] == "--owned":
        own_console(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    else:
        main()
