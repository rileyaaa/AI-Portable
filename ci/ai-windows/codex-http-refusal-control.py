"""Two bounded local controls separate Codex and the shipped bridge on a 502."""
import base64
from contextlib import contextmanager
import os
from pathlib import Path
import queue
import re
import runpy
import secrets
import socket
import socketserver
import subprocess
import tempfile
import threading
import time

HERE = Path(__file__).resolve()
REFUSAL = b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def receive(sock):
    data = bytearray()
    while b"\r\n\r\n" not in data:
        block = sock.recv(2048)
        if not block:
            break
        data.extend(block)
        if len(data) > 8192:
            raise ValueError("local control headers oversized")
    return bytes(data)


class NoForwardHttp(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            self.request.settimeout(3)
            header = receive(self.request)
            target = header.partition(b"\r\n")[0].split(b" ")
            self.server.receipts.put((target == self.server.expected11 or target == self.server.expected10,
                                      time.monotonic()))
            self.request.sendall(REFUSAL)
        except (OSError, ValueError):
            pass


@contextmanager
def local_http(refusal_target, bridge_helpers):
    with bridge_helpers["OwnedServer"](("127.0.0.1", 0), NoForwardHttp) as server:
        target = [b"CONNECT", refusal_target.encode("ascii")]
        server.expected11 = target + [b"HTTP/1.1"]
        server.expected10 = target + [b"HTTP/1.0"]
        server.receipts = queue.Queue()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1], server.receipts
        finally:
            server.shutdown()
            thread.join(4)
            check(not thread.is_alive(), "isolated HTTP control did not stop")


def compare_bridge(root, env, existing):
    selected = existing["FAKE_HOST"] + ":" + str(existing["FAKE_PORT"])
    with existing["socks_fixture"]() as (socks_port, receipts), socket.socket() as lease:
        lease.bind(("127.0.0.1", 0))
        port = lease.getsockname()[1]
        lease.close()
        token = secrets.token_hex(32)
        basic = base64.b64encode(("codex:" + token).encode("ascii"))
        state = root / "tmp/control-home"
        state.mkdir(parents=True, exist_ok=True)
        inner = {**env, "LOCAL_BRIDGE_TEST_TOKEN": token, "TEMP": str(state), "TMP": str(state),
                 "USERPROFILE": str(state), "HOME": str(state), "APPDATA": str(state), "LOCALAPPDATA": str(state)}
        args = [str(root / "tool/python/python.exe"), "-I", "-B", str(root / "tool/socks-http-bridge.py"),
                "--listen-host", "127.0.0.1", "--listen-port", str(port), "--socks-host", "127.0.0.1",
                "--socks-port", str(socks_port), "--auth-token-env", "LOCAL_BRIDGE_TEST_TOKEN"]
        # Same packaged binaries and authenticated bridge protocol, but no
        # native Codex caller in this half. No proxy traffic can be forwarded.
        with subprocess.Popen(args, cwd=root, env=inner, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as bridge:
            try:
                deadline = time.monotonic() + 10
                sock = None
                while sock is None and bridge.poll() is None and time.monotonic() < deadline:
                    try:
                        sock = socket.create_connection(("127.0.0.1", port), timeout=0.3)
                    except OSError:
                        time.sleep(0.05)
                check(sock is not None, "packaged authenticated bridge never listened")
                with sock:
                    sock.settimeout(3)
                    start = time.monotonic()
                    sock.sendall((f"CONNECT {selected} HTTP/1.1\r\nHost: {selected}\r\n").encode("ascii") +
                                 b"Proxy-Authorization: Basic " + basic + b"\r\n\r\n")
                    response = receive(sock)
                    millis = round((time.monotonic() - start) * 1000)
                    check(response == REFUSAL, "bridge did not return the identical bounded 502 receipt")
                    check(sock.recv(1) == b"", "bridge did not close after refusal")
                time.sleep(0.25)
                seen = existing["drain"](receipts)
                check(seen == [True], "single bridge exchange failed to yield exactly one expected SOCKS request")
                print(f"PASS packaged bridge alone: one SOCKS attempt, one immediate 502; elapsed_ms={millis}", flush=True)
            finally:
                if bridge.poll() is None:
                    bridge.terminate()
                bridge.wait(timeout=8)
        check(existing["port_closed"](port), "standalone bridge fixture remains listening")


def compare_original(root, env, native, existing):
    target = existing["FAKE_HOST"] + ":" + str(existing["FAKE_PORT"])
    base = "https://" + existing["FAKE_HOST"] + "/v1"
    with local_http(target, existing) as (http_port, receipts):
        settings = root / "env.local.ps1"
        check(not settings.exists(), "test settings were not originally absent")
        values = {
            "OPENAI_API_KEY": "local-native-refusal-fixture",
            "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": base,
            "CODEX_MODEL": "local-refusal-fixture-model", "CODEX_STARTUP_INTERACTIVE": "false",
            "CODEX_DISABLE_APPS": "true", "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_ENABLE_PLUGINS": "false",
            "CODEX_PROXY_ENABLED": "true", "CODEX_PROXY_PROTOCOL": "http", "CODEX_PROXY_HOST": "127.0.0.1",
            "CODEX_PROXY_PORT": str(http_port), "CODEX_PROXY_FOR_SUBPROCESS": "false",
            "CODEX_PROXY_BYPASS_MODEL": "false",
        }
        payload = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        settings.write_bytes(payload)
        work = root / "work"
        work.mkdir(exist_ok=True)
        output = work / "refusal-only.txt"
        cmd = native["CMD"]
        argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                "--skip-git-repo-check", "--json", "--output-last-message", output.name,
                "Local synthetic HTTP proxy rejection check."]
        started = time.monotonic()
        with subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as child:
            try:
                exact_target, first = receipts.get(timeout=33)
            except queue.Empty:
                exact_target, first = False, None
            forced = False
            try:
                visible = child.communicate(timeout=18 if first is not None else 2)[0]
            except subprocess.TimeoutExpired:
                forced = True
                if child.poll() is None:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
                visible = child.communicate(timeout=8)[0]
        observed = existing["drain"](receipts)
        total = int(first is not None) + len(observed)
        print(f"NATIVE_PLAIN_HTTP launch_to_first_ms={round((first-started)*1000) if first else 'none'} "
              f"connects={total} controlled_close={forced} exit={child.returncode}", flush=True)
        check(first is not None and exact_target and all(item[0] for item in observed),
              "expected controlled proxy endpoint not exclusively contacted")
        check(child.returncode != 0 and b"turn.completed" not in visible and
              (not output.exists() or output.read_bytes() == b""), "refusal became a false success")
        direct_shape = rb"Proxy\s*:\s*http://127\.0\.0\.1:" + str(http_port).encode() + rb"(?:[ \r\n]|$)"
        check(re.search(direct_shape, visible) is not None and b"-> socks5h://" not in visible,
              "real Windows BAT did not run in plain HTTP mode")
        check(settings.read_bytes() == payload and not native["held"](root / ".codex-portable.instance.lock"),
              "native refusal overwrote preferences or retained the lock")
        if total > 1:
            print("PASS repeated native CONNECT occurs with the byte-identical 502 even without packaged bridge", flush=True)
        else:
            print("OBSERVED separate plain HTTP control did not reproduce repeated native CONNECT", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    existing = runpy.run_path(str(HERE.with_name("codex-local-socks-scope.py")))
    tree = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-plain-refusal-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        owned = Path(tmp).resolve()
        host, root, archive = owned / "fake-host", owned / "AI Portable", owned / "published-public.zip"
        host.mkdir()
        sentinel = host / "synthetic-external-file.txt"
        sentinel.write_bytes(b"unchanged")
        env = native["fixture_environment"](host)
        tree["download_baseline"](archive)
        originals = tree["stage_tree"](archive, root)
        compare_bridge(root, env, existing)
        compare_original(root, env, native, existing)
        tree["assert_unchanged"](root, originals)
        check(sentinel.read_bytes() == b"unchanged" and
              not any(p.is_file() and p != sentinel for p in host.rglob("*")),
              "control unexpectedly touched synthetic external files")
        print("PASS no external forwarding, shipped files identical, no real accounts or public output", flush=True)


if __name__ == "__main__":
    main()
