"""Exercise the original Windows Codex interactive API chooser without a model turn."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import runpy
import tempfile
import threading
import time
import tomllib


HERE = Path(__file__).resolve()
MODEL = "portable-configured-interactive-model"
EFFORT = "medium"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


@contextmanager
def closed_model_service():
    # Only an owned loopback listener. A stray model POST would be detected
    # and refused, never sent to a service. No headers, keys or bodies are read.
    got_post = threading.Event()

    class Reject(BaseHTTPRequestHandler):
        def log_message(self, *ignored):
            pass

        def do_POST(self):
            got_post.set()
            self.send_error(403)

        def do_GET(self):
            self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", 0), Reject) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", got_post
        finally:
            server.shutdown()
            thread.join(5)


def choose(terminal):
    terminal.need("AI Portable")
    terminal.send("1")
    terminal.need("请选择登录方式", timeout=90)
    terminal.send("1")
    marker, after_auth = terminal.need_one(("请选择思考强度", "是否使用設定檔模型", "請選擇模型 ("),
                                           timeout=80)
    check(marker == "请选择思考强度" and MODEL.encode() in after_auth,
          "interactive API must use the configured model, not the official model picker")
    terminal.send("")
    terminal.need("请选择联网")
    terminal.send("1")
    terminal.need("请选择是否走本地代理")
    terminal.send("1")
    terminal.need("Codex Portable 严格便携模式已启动", timeout=90)


def verify(root, host, helpers):
    helpers["fixture"](root, host, official=False)
    helpers["stage_real_codex"](root)
    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    inherited = b"test-owned inherited folder marker\n"
    (host / "ordinary.txt").write_bytes(inherited)

    with closed_model_service() as (base, requests):
        data = {"OPENAI_API_KEY": "test-only-inert-portable-tui-marker", "CODEX_AUTH_MODE": "menu",
                "CODEX_MODEL": MODEL, "CODEX_REASONING_EFFORT": EFFORT, "CODEX_BASE_URL": base,
                "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_STARTUP_INTERACTIVE": "true",
                "CODEX_PROXY_ENABLED": "false", "CODEX_DISABLE_WEBSOCKET": "true",
                "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true"}
        settings = root / "env.local.ps1"
        original = "".join(f'$env:{key}="{value}"\n' for key,value in data.items()).encode("utf-8")
        settings.write_bytes(original)
        with helpers["Console"](root, env, columns=150, codepage=65001) as terminal:
            choose(terminal)
            cfg = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
            check(cfg.get("model") == MODEL and cfg.get("model_reasoning_effort") == EFFORT,
                  "start menu did not transfer the chosen model and the unchanged default effort to the native config")
            check(helpers["held"](root / ".codex-portable.instance.lock"), "Codex did not own its portable instance lock")
            print("PASS Windows interactive API entry skipped the official model picker and wrote the configured model/effort",
                  flush=True)

            initial, _ = terminal.need_one(("0.177.3", "Do you trust", "Set up sandbox", "Set up a sandbox"),
                                            timeout=90)
            check(initial == "0.177.3", f"original TUI did not reach its version banner; classified marker={initial!r}")
            # Keep the geometry fixed. Deliver command text and its Enter
            # separately to distinguish native composer processing from a
            # conpty batch containing both, and require a real status field.
            def native_slash(text):
                with terminal.cv:
                    terminal.mark = len(terminal.text)
                os.write(terminal.keys, text.encode())
                terminal.need(text, timeout=12)
                with terminal.cv:
                    terminal.mark = len(terminal.text)
                os.write(terminal.keys, b"\r")

            native_slash("/status")
            deadline = time.monotonic() + 35
            actual = None
            with terminal.cv:
                while time.monotonic() < deadline and not terminal.closed:
                    receipt = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", terminal.text[terminal.mark:])
                    actual = re.search(rb"(?im)\bModel[ \t]*:[ \t]*" + re.escape(MODEL.encode()) + rb"[^\r\n]*", receipt)
                    if actual is not None:
                        break
                    terminal.cv.wait(.25)
            check(actual is not None and not requests.is_set(), "native /status field was not observed or made a model request")
            print(f"PASS original native Codex /status reported the configured model; "
                  f"effort shown in field={EFFORT.encode() in actual[0].lower()}; no model turn", flush=True)

            # Pinned Codex StatusView is modal (ListAction::Cancel closes it).
            # Escape alone must return to the composer before the next slash.
            os.write(terminal.keys, b"\x1b")
            time.sleep(0.75)
            native_slash("/quit")
            if helpers["k"].WaitForSingleObject(terminal.proc.process, 22000) == 258:
                with terminal.cv:
                    shown = bytes(terminal.text[terminal.mark:])
                markers = {key: key.encode() in shown for key in
                           ("Exit the CLI", "Conversation", "Quit", "Terminal", "Token usage", "reasoning", "Error")}
                raise AssertionError(f"original terminal still alive after explicit quit; fixed markers={markers}")
            terminal.finish()
        check(not requests.is_set(), "the local status/exit test submitted a model request")
        check(not helpers["held"](root / ".codex-portable.instance.lock") and settings.read_bytes() == original
              and not (root / "home/auth-browser.json").exists() and not (root / "home/auth-account-json.json").exists()
              and {item.name:item.read_bytes() for item in host.iterdir()} == {"ordinary.txt":inherited},
              "normal native exit retained a lock or changed preferences/account/host paths")
        print("PASS native /quit returned cleanly; no browser/device credentials, external model response or host write",
              flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-interactive-codex-", dir=os.environ["RUNNER_TEMP"]) as owned:
        scratch = Path(owned)
        root, host = scratch / "Codex 互動測試", scratch / "unused-host"
        root.mkdir()
        host.mkdir()
        verify(root, host, helpers)
    check(not scratch.exists(), "disposable interactive fixture not reclaimed")
    print("PASS no credential, candidate archive, transcript or artifact published", flush=True)


if __name__ == "__main__":
    main()
