"""Pinned Codex and packaged SOCKS bridge; endpoints never forward remotely."""
from contextlib import contextmanager
import os
from pathlib import Path
import queue
import re
import runpy
import socket
import socketserver
import subprocess
import tempfile
import threading
import tomllib

HERE = Path(__file__).resolve()
FAKE_HOST = "portable-proxy-fixture.invalid"
FAKE_PORT = 443


def check(ok, why):
    if not ok:
        raise AssertionError(why)


def exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise EOFError
        data.extend(part)
    return bytes(data)


class RejectSocks(socketserver.BaseRequestHandler):
    """Standard handshake, record only known destination identity, no relay."""
    def handle(self):
        sock = self.request
        sock.settimeout(5)
        try:
            version, size = exact(sock, 2)
            methods = exact(sock, size)
            if version != 5 or 0 not in methods:
                return
            sock.sendall(b"\x05\x00")
            version, command, reserved, family = exact(sock, 4)
            if (version, command, reserved, family) != (5, 1, 0, 3):
                self.server.recorder.put(False)
                return
            host = exact(sock, exact(sock, 1)[0])
            port = int.from_bytes(exact(sock, 2), "big")
            self.server.recorder.put((host, port) == (FAKE_HOST.encode("ascii"), FAKE_PORT))
            # Request rejected by policy; it cannot reach any other machine.
            sock.sendall(b"\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00")
        except (OSError, EOFError):
            pass


class OwnedServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, *_):
        pass


@contextmanager
def socks_fixture():
    with OwnedServer(("127.0.0.1", 0), RejectSocks) as server:
        server.recorder = queue.Queue()
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_address[1], server.recorder
        finally:
            server.shutdown()
            worker.join(5)
            check(not worker.is_alive(), "owned proxy did not stop")


def drain(q):
    values = []
    while True:
        try:
            values.append(q.get_nowait())
        except queue.Empty:
            return values


def port_closed(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def test(root, host, native, tree, originals):
    cmd = native["CMD"]
    env = native["fixture_environment"](host)
    env.update(HTTPS_PROXY="http://127.0.0.1:1", HTTP_PROXY="http://127.0.0.1:1",
               ALL_PROXY="http://127.0.0.1:1", NO_PROXY="*", OPENAI_API_KEY="ignored-fake-host-marker")
    baseline = host / "other-data.txt"
    baseline.write_bytes(b"untouched synthetic profile")
    settings = root / "env.local.ps1"
    check(not settings.exists(), "fixture must own new per-package settings")
    work = root / "work"
    work.mkdir(exist_ok=True)
    local = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    model = local["MODELS"][0]
    with socks_fixture() as (socks_port, captured), local["local_api"]() as (local_base, seen):
        def run(base, prompt, filename, *, allow_controlled_close=False):
            values = {
                "OPENAI_API_KEY": local["MARKER"], "CODEX_AUTH_MODE": "api",
                "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": base, "CODEX_MODEL": model,
                "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false",
                "CODEX_STARTUP_INTERACTIVE": "false", "CODEX_PROXY_ENABLED": "true", "CODEX_PROXY_HOST": "127.0.0.1",
                "CODEX_PROXY_PROTOCOL": "socks5", "CODEX_PROXY_PORT": str(socks_port),
                "CODEX_PROXY_HTTP_BRIDGE": "true", "CODEX_PROXY_BYPASS_MODEL": "false",
                "CODEX_PROXY_FOR_SUBPROCESS": "false",
            }
            content = "".join(f'$env:{key} = "{value}"\n' for key, value in values.items()).encode()
            settings.write_bytes(content)
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check",
                    "--json", "--output-last-message", filename, prompt]
            with subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                timed_out = False
                try:
                    receipt = child.communicate(timeout=40 if allow_controlled_close else 60)[0]
                except subprocess.TimeoutExpired as timeout:
                    timed_out = True
                    receipt = timeout.output or b""
                    live_bridge_marker = b"-> socks5h://127.0.0.1:" in receipt
                    print(f"PROXY_WAIT cutoff stage={filename} stdout_bytes={len(receipt)} "
                          f"bridge_marker={live_bridge_marker}, fixture_contacts={captured.qsize()} "
                          f"native_launcher_exited={child.poll() is not None}", flush=True)
                    if child.poll() is None:
                        subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10)
                    try:
                        received = child.communicate(timeout=8)[0]
                        receipt = received or receipt
                    except subprocess.TimeoutExpired:
                        if child.stdout:
                            child.stdout.close()
                        raise AssertionError("owned launch retained a pipe even after test-only close") from None
            listener = re.search(rb"Proxy\s*:\s*http://127\.0\.0\.1:(\d{1,5}) -> socks5h://127\.0\.0\.1:" +
                                 str(socks_port).encode() + rb"\b", receipt)
            config_path = root / "home/config.toml"
            config = tomllib.loads(config_path.read_text("utf-8-sig")) if config_path.is_file() else {}
            print(f"PROXY_STAGE file={filename} rc={child.returncode} bridge={bool(listener)} "
                  f"config={bool(config)} api_response={b'turn.completed' in receipt}", flush=True)
            if not listener:
                decoded = receipt.decode("utf-8", errors="replace")
                patterns = ("桥启动失败", "bridge 启动失败", "SOCKS HTTP bridge", "启动前", "站点证书", "失败",
                            "ModuleNotFoundError", "FullyQualifiedErrorId", "Exception", "Cannot", "Error",
                            "argument", "required", "SHA-256", "missing", "Safety stop")
                rows = []
                for line in decoded.splitlines():
                    if not any(tag in line for tag in patterns):
                        continue
                    line = re.sub(r"(?i)(?:https?|socks5h?)://[^\s]+", "<fixture-uri>", line)
                    line = re.sub(r"\b[a-fA-F0-9]{32,}\b", "<opaque>", line)
                    line = line.replace(str(root), "<fixture-root>").replace(str(host), "<fake-host>")
                    line = line.replace(local["MARKER"], "<synthetic-marker>")
                    rows.append(line.strip()[:220])
                print("PROXY_START_DIAG " + " | ".join(rows[:12]), flush=True)
            check(listener is not None and port_closed(int(listener[1])),
                  "the shipped local bridge did not start or did not release its listener")
            check(settings.read_bytes() == content and config.get("model_providers", {}).get("myproxy", {}).get("base_url") == base,
                  "runtime changed source preferences or configured a different endpoint")
            check(config.get("sandbox_workspace_write", {}).get("network_access") is False and
                  not any(x in config.get("shell_environment_policy", {}).get("set", {})
                          for x in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")),
                  "testing model routing changed the built-in offline tool policy")
            check(not native["held"](root / ".codex-portable.instance.lock"), "launcher left a process lock")
            check(not timed_out or allow_controlled_close, "ordinary local provider failed to finish")
            return child.returncode, receipt, timed_out

        prompt = local["PROMPTS"][0]
        rc, success, forced = run(local_base, prompt, "test-direct.txt")
        check(rc == 0 and not forced and not drain(captured) and drain(seen) == [(model, (prompt,), True, True)],
              "native loopback exception did not keep the actual loopback request off the active SOCKS server")
        local["assert_receipts"](success, work / "test-direct.txt", want_success=True)
        print("PASS actual local-provider response bypasses the active packaged SOCKS bridge", flush=True)
        rc, failed, forced = run(f"https://{FAKE_HOST}/v1", "Local fixture: intentional proxy refusal.",
                                 "test-reject.txt", allow_controlled_close=True)
        connects = drain(captured)
        check(rc != 0 and 0 < len(connects) <= 16 and all(connects) and not drain(seen)
              and b"turn.completed" not in failed and
              (not (work / "test-reject.txt").exists() or (work / "test-reject.txt").read_bytes() == b""),
              f"native request didn't reach only the expected harmless SOCKS target, or misreported failure; "
              f"attempts={len(connects)}, exact={all(connects)}, rc={rc}")
        print(f"PASS native HTTPS proxy path reached only the owned refusal target; attempts={len(connects)}, "
              f"controlled_close={forced}, false_completion=no", flush=True)
    tree["assert_unchanged"](root, originals)
    check(baseline.read_bytes() == b"untouched synthetic profile" and
          not any(item.is_file() and item != baseline for item in host.rglob("*")),
          "test changed the synthetic profile's files")
    check(not any((root / name).exists() for name in
                  ("home/auth-account-json.json", "home/auth-browser.json", "antigravity/home")),
          "rejected request or loopback success touched official account state")
    print("PASS verified package bytes and both auth boundaries preserved; no forwarded network or artifacts", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    tree = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-local-proxy-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        owned = Path(tmp).resolve()
        host, root, zipfile = owned / "fake-host", owned / "AI Portable", owned / "published-public.zip"
        host.mkdir()
        tree["download_baseline"](zipfile)
        originals = tree["stage_tree"](zipfile, root)
        test(root, host, native, tree, originals)


if __name__ == "__main__":
    main()
