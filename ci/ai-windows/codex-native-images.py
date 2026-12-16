"""Native Windows Codex attached-image flow with generated PNGs and a loopback API."""
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import runpy
import struct
import subprocess
import tempfile
import threading
import zlib


HERE = Path(__file__).resolve()
MODEL = "portable-vision-loopback"
PROMPT = "Inspect the two synthetic color cards."
PNG = b"\x89PNG\r\n\x1a\n"
DIMENSIONS = ((24, 19), (29, 21))


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def png(w, h, color):
    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))

    return (PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + bytes(color) * w) * h))
            + chunk(b"IEND", b""))


def decoded_size(url):
    media, encoded = url.split(",", 1)
    if media != "data:image/png;base64":
        raise ValueError("unexpected image representation")
    data = base64.b64decode(encoded, validate=True)
    if not data.startswith(PNG + b"\0\0\0\rIHDR") or not data.endswith(b"IEND\xaeB\x60\x82"):
        raise ValueError("invalid PNG envelope")
    return struct.unpack(">II", data[16:24])


@contextmanager
def api(common):
    receipts = queue.Queue()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(6)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.path != "/v1/responses" or not 0 < size <= 1024 * 1024:
                    raise ValueError("unexpected request")
                data = json.loads(self.rfile.read(size))
                parts = [p for item in data["input"] if item.get("role") == "user" for p in item["content"]]
                images = [p["image_url"] for p in parts if p.get("type") == "input_image"]
                sizes = tuple(decoded_size(image) for image in images)
                valid = (sizes == DIMENSIONS and data.get("model") == MODEL and data.get("stream") is True
                         and self.headers.get("Authorization") == "Bearer " + common["MARKER"]
                         and any(p.get("type") == "input_text" and p.get("text") == PROMPT for p in parts))
            except (AttributeError, IndexError, KeyError, ValueError, TypeError, struct.error):
                receipts.put((False, ()))
                self.send_error(400)
                return
            receipts.put((valid, sizes))
            if not valid:
                self.send_error(400)
                return
            parts = common["event_stream"](MODEL)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(sum(map(len, parts))))
            self.end_headers()
            for part in parts:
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
            check(not worker.is_alive(), "owned loopback endpoint did not stop")


def run_test(root, host, native, common):
    cmd = native["CMD"]
    env = native["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    sentinel = host / "unrelated.txt"
    sentinel.write_bytes(b"ordinary test-owned host marker\n")
    work = root / "work"
    work.mkdir(exist_ok=True)
    names = ("檢查圖 甲.png", "截图 01.png")
    raw = [png(*size, color) for size, color in zip(DIMENSIONS, ((201, 19, 61), (21, 173, 91)))]
    for name, data in zip(names, raw):
        (work / name).write_bytes(data)
    with api(common) as (endpoint, receipts):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                  "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint, "CODEX_MODEL": MODEL,
                  "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                  "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        config = root / "env.local.ps1"
        original = "".join(f'$env:{key} = "{value}"\n' for key, value in values.items()).encode()
        config.write_bytes(original)

        def launch(label, ok):
            answer = f"answer-{label}.txt"
            # The project wrapper's documented unambiguous multiple-image form.
            arguments = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                         "--skip-git-repo-check", "--json", "--output-last-message", answer,
                         "--image=" + ",".join(names), PROMPT]
            with subprocess.Popen(arguments, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=70)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError(f"{label} timed out in the owned runner") from None
            output = work / answer
            num = receipts.qsize()
            result = [receipts.get_nowait() for _ in range(num)]
            completed = b'"turn.completed"' in visible
            launch_banner = "Codex Portable 严格便携模式已启动".encode() in visible
            print(f"IMAGE_FLOW {label} rc={child.returncode} requests={num} complete={completed} "
                  f"native_banner={launch_banner} received_layout={[dimensions for _, dimensions in result]}", flush=True)
            check(not native["held"](root / ".codex-portable.instance.lock"), f"{label}: instance lock retained")
            if ok:
                check(child.returncode == 0 and completed and launch_banner and result == [(True, DIMENSIONS)]
                      and output.read_text(encoding="utf-8").rstrip("\r\n") == common["RETURN"],
                      f"{label}: did not deliver both images in order and write the UTF-8 result")
            else:
                check(child.returncode != 0 and not completed and not launch_banner and not result and not output.exists(),
                      f"{label}: missing file should stop the entire invocation before starting Codex")

        launch("pair", True)
        prior = (work / "answer-pair.txt").read_bytes()
        (work / names[1]).unlink()
        launch("missing-second-file", False)
        (work / names[1]).write_bytes(raw[1])
        launch("restored", True)
        check((work / "answer-pair.txt").read_bytes() == prior and config.read_bytes() == original
              and [p.read_bytes() for p in (work / name for name in names)] == raw, "input or saved result was overwritten")

    check(sentinel.read_bytes() == b"ordinary test-owned host marker\n"
          and not any(p.is_file() and p != sentinel for p in host.rglob("*"))
          and not any((root / name).exists() for name in ("home/auth-browser.json", "home/auth-account-json.json",
                                                        "antigravity/home")), "host or unrelated account state changed")
    print("PASS original Codex received both workspace PNGs in order; missing input stopped before the model request",
          flush=True)
    print("PASS replacing the missing file recovered on the next BAT run; no artifacts or private data", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-native-images-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host = base / "AI Portable", base / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        run_test(root, host, native, common)


if __name__ == "__main__":
    main()
