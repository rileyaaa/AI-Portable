"""Defensive package TLS boundary: ephemeral loopback fixture; no actual registry package."""
from pathlib import Path
from datetime import datetime, timedelta, timezone
import argparse
import http.client
import http.server
import ipaddress
import os
import shutil
import ssl
import subprocess
import tempfile
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def certificate(folder):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    identity = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ephemeral localhost fixture")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(identity).issuer_name(identity)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = folder / "fixture-cert.pem", folder / "fixture-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_path, key_path


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.received += 1
        self.send_response(404)  # Never deliver any package or metadata.
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self):
        conn, addr = super().get_request()
        self.attempted += 1
        try:
            return self.tls.wrap_socket(conn, server_side=True), addr
        except BaseException:
            conn.close()
            raise


def exercise(package, external_node=None, external_corepack=None):
    with tempfile.TemporaryDirectory(prefix="ai-npm-tls-", dir=os.environ.get("RUNNER_TEMP")) as d:
        owned = Path(d).resolve()
        root = owned / "工具 测试"
        tool = root / "tool/node"
        work = root / "work"
        (tool / "node_modules").mkdir(parents=True)
        work.mkdir()
        for n in ("run-ai.ps1", "env.ps1"):
            (root / n).touch()  # Structural markers, no live credentials.
        for n in ("portable-npm.js", "corepack.cmd", "corepack.ps1"):
            shutil.copyfile(package / "tool/node" / n, tool / n)
        shutil.copytree(external_corepack or package / "tool/node/node_modules/corepack",
                        tool / "node_modules/corepack")
        if os.name == "nt":
            shutil.copyfile(package / "tool/node/node.exe", tool / "node.exe")
            node = tool / "node.exe"
            system = Path(os.environ["SystemRoot"])
            base = {"SystemRoot": str(system), "WINDIR": str(system), "PATH": str(system / "System32"),
                    "ComSpec": str(system / "System32/cmd.exe")}
            cmds = {
                "direct_js": [str(node), str(tool / "portable-npm.js"), "corepack"],
                "cmd": [base["ComSpec"], "/d", "/v:off", "/c", "..\\tool\\node\\corepack.cmd"],
                "powershell": [str(system / "System32/WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile",
                               "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(tool / "corepack.ps1")],
            }
        else:
            if not external_node:
                raise ValueError("A separately verified official Linux Node executable is required")
            (tool / "node.exe").touch()  # Windows layout marker; never executed here.
            base = {"PATH": "/usr/bin"}
            cmds = {"linux_js": [str(external_node), str(tool / "portable-npm.js"), "corepack"]}
        target = tuple(root / n for n in ("home-runtime", "appdata", "localappdata", "tmp", "cache"))
        for p in target:
            p.mkdir(parents=True, exist_ok=True)
        env = dict(base, **dict.fromkeys(("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA",
                                        "ALLUSERSPROFILE","TEMP","TMP","TMPDIR"), str(target[0])))
        env.update(PSModuleAnalysisCachePath="NUL", POWERSHELL_TELEMETRY_OPTOUT="1",
                   COREPACK_ENABLE_DOWNLOAD_PROMPT="0",
                   HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9", NO_PROXY="127.0.0.1")
        cert, key = certificate(owned)
        with Server(("127.0.0.1", 0), Handler) as server:
            server.attempted = server.received = 0
            server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.tls.load_cert_chain(cert, key)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
            thread.start()
            try:
                local = f"https://127.0.0.1:{server.server_port}"
                env["COREPACK_NPM_REGISTRY"] = local
                # Positive control: a client trusting only this generated
                # test certificate reaches the fixture and receives HTTP404.
                with_cert = ssl.create_default_context(cafile=str(cert))
                conn = http.client.HTTPSConnection("127.0.0.1", server.server_port, context=with_cert, timeout=3)
                try:
                    conn.request("GET", "/fixture")
                    if conn.getresponse().status != 404 or server.received != 1:
                        raise AssertionError("Local TLS positive control failed")
                finally:
                    conn.close()
                for lane, prefix in cmds.items():
                    for label, inherited in (("normal", {}), ("ambient", {"NODE_TLS_REJECT_UNAUTHORIZED": "0"})):
                        server.received = server.attempted = 0
                        result = subprocess.run([*prefix, "npm@11.21.3", "--version"], cwd=work,
                                                stdin=subprocess.DEVNULL, capture_output=True,
                                                env={**env, **inherited}, timeout=35)
                        if not (result.returncode != 0 and server.attempted > 0 and server.received == 0):
                            raise AssertionError(f"{lane}/{label}: failed TLS boundary "
                                                 f"exit={result.returncode} attempted={server.attempted} HTTP={server.received}")
                        print(f"R3_PACKAGE_MANAGER_TLS=PASS {lane}/{label}: local HTTPS rejected before HTTP", flush=True)
            finally:
                server.shutdown()
        print("PASS local positive control; no package download or host trust-store change", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--node", type=Path)
    parser.add_argument("--corepack-dir", type=Path)
    a = parser.parse_args()
    exercise(a.package.resolve(), a.node.resolve() if a.node else None,
             a.corepack_dir.resolve() if a.corepack_dir else None)
