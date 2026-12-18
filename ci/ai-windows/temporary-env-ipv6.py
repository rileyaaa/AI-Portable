"""Actual Codex BAT against a synthetic IPv6-only loopback service."""
import os
from pathlib import Path
from http.server import ThreadingHTTPServer
import runpy
import socket
import tempfile
import zipfile

if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("Disposable Windows only")
temp = Path(os.environ["RUNNER_TEMP"]).resolve()
path = Path.cwd().resolve() / "ci/ai-windows/codex-responses-loopback.py"
text = path.read_text(encoding="utf-8")
old = 'with ThreadingHTTPServer(("127.0.0.1", 0), WireHandler) as server:'
old_base = 'f"http://127.0.0.1:{server.server_port}/v1"'
if text.count(old) != 1 or text.count(old_base) != 1:
    raise SystemExit("Unexpected original synthetic loopback fixture")
class IPv6HTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6

modules = {"__name__": "local_ipv6_probe", "__file__": str(path), "IPv6HTTPServer": IPv6HTTPServer}
data = text.replace(old, 'with IPv6HTTPServer(("::1", 0), WireHandler) as server:')
data = data.replace(old_base, 'f"http://[::1]:{server.server_port}/v1"')
exec(compile(data, str(path), "exec"), modules)
helpers = runpy.run_path(str(path.with_name("public-launchers.py")))
with tempfile.TemporaryDirectory(prefix="audit-ipv6-", dir=temp) as sandbox:
    top = Path(sandbox)
    with zipfile.ZipFile(os.environ["AI_VERIFIED_ARCHIVE"]) as z:
        z.extractall(top)
    host = top / "unwritten-host-fixture"
    host.mkdir()
    modules["windows_case"](top / "AI-Portable", host, helpers)
print("ENV_EFFECT_PASS CODEX_BASE_URL IPv6 loopback through real Codex and synthetic Responses")
