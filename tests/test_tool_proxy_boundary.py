"""Corepack 0.37 must use the selected Node 26 proxy; loopback fixtures only."""
import argparse
import http.server
import os
from pathlib import Path
import shutil
import socketserver
import subprocess
import tempfile
import threading


class HTTP(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get("Proxy-Authorization")))
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


class Socks(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(4)
        try:
            greeting = self.rfile.read(2)
            if len(greeting) != 2 or greeting[0] != 5:
                return
            if 0 not in self.rfile.read(greeting[1]):
                return
            self.wfile.write(b"\x05\x00")
            header = self.rfile.read(4)
            if len(header) != 4 or header[:3] != b"\x05\x01\x00":
                return
            if header[3] != 3:
                return
            dest = self.rfile.read(self.rfile.read(1)[0]).decode("ascii")
            port = int.from_bytes(self.rfile.read(2), "big")
            self.server.requests.append((dest, port))
            # Deliberately refuse instead of relaying any network.
            self.wfile.write(b"\x05\x02\x00\x01" + b"\x00" * 6)
        except (OSError, ValueError, IndexError):
            return


def exercise(package, external=None):
    with (tempfile.TemporaryDirectory(prefix="r3-corepack-proxy-", dir=os.environ.get("RUNNER_TEMP")) as d,
          http.server.ThreadingHTTPServer(("127.0.0.1", 0), HTTP) as origin,
          http.server.ThreadingHTTPServer(("127.0.0.1", 0), HTTP) as proxy,
          socketserver.ThreadingTCPServer(("127.0.0.1", 0), Socks) as socks):
        base = Path(d).resolve()
        root = base / "便携 工具"
        tool, work = root / "tool/node", root / "work"
        tool.mkdir(parents=True)
        work.mkdir()
        for n in ("run-ai.ps1", "env.ps1"):
            (root/n).touch()
        for n in ("portable-npm.js","corepack.cmd","corepack.ps1"):
            shutil.copyfile(package/"tool/node"/n,tool/n)
        shutil.copytree(package/"tool/node/node_modules/corepack",tool/"node_modules/corepack")
        if os.name == "nt":
            node = tool/"node.exe"
            shutil.copyfile(package/"tool/node/node.exe",node)
            sysroot = Path(os.environ["SystemRoot"])
            cmd = str(sysroot/"System32/cmd.exe")
            env = {"SystemRoot":str(sysroot),"WINDIR":str(sysroot),"PATH":str(sysroot/"System32"),"ComSpec":cmd}
            lanes = {"direct_js":[str(node),str(tool/"portable-npm.js"),"corepack"],
                     "cmd":[cmd,"/d","/v:off","/c","..\\tool\\node\\corepack.cmd"],
                     "powershell":[str(sysroot/"System32/WindowsPowerShell/v1.0/powershell.exe"),
                                   "-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(tool/"corepack.ps1")]}
        else:
            if not external:
                raise ValueError("Use a separately verified official Linux Node for this diagnostic")
            (tool/"node.exe").touch()
            env={"PATH":"/usr/bin"}
            lanes={"linux_js":[str(external),str(tool/"portable-npm.js"),"corepack"]}
        state=root/"host-placeholder"
        state.mkdir()
        env.update(dict.fromkeys(("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA","ALLUSERSPROFILE","TEMP","TMP","TMPDIR"),str(state)))
        env.update(PSModuleAnalysisCachePath="NUL",POWERSHELL_TELEMETRY_OPTOUT="1",COREPACK_ENABLE_DOWNLOAD_PROMPT="0",
                   COREPACK_NPM_REGISTRY=f"http://127.0.0.1:{origin.server_port}")
        servers = origin,proxy,socks
        for server in servers:
            server.requests=[]
            server.daemon_threads=True
            threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.05},daemon=True).start()
        http_url=f"http://127.0.0.1:{proxy.server_port}"
        socks_url=f"socks5h://127.0.0.1:{socks.server_address[1]}"
        cases=(
            ("direct",{"NODE_USE_ENV_PROXY":"1"},(True,False,False)),
            ("http",{"HTTP_PROXY":http_url,"HTTPS_PROXY":http_url,"NODE_USE_ENV_PROXY":"0"},(False,True,False)),
            ("bridge-auth",{"HTTP_PROXY":http_url.replace("http://","http://portable:fixture@"),
                            "HTTPS_PROXY":http_url.replace("http://","http://portable:fixture@")},(False,True,False)),
            ("socks",{"ALL_PROXY":socks_url,"COREPACK_NPM_REGISTRY":"http://fixture.invalid:8401"},(False,False,True)),
            ("mixed",{"HTTP_PROXY":http_url,"HTTPS_PROXY":http_url,"ALL_PROXY":socks_url},(False,True,False)),
            ("local-bypass",{"HTTP_PROXY":http_url,"HTTPS_PROXY":http_url,"NO_PROXY":"127.0.0.1"},(True,False,False)),
            ("unsupported",{"HTTP_PROXY":"ftp://127.0.0.1:1"},(False,False,False)),
            # Test newly documented 0.36+ behavior without imposing it
            # as a portable default. Hashless but normally signed releases
            # also fail in strict-error mode, before any registry request.
            ("strict-opt-in",{"COREPACK_ON_UNVERIFIED_DOWNLOAD":"strict-error"},(False,False,False)),
        )
        try:
            for lane,prefix in lanes.items():
                for label,overrides,expected in cases:
                    for server in servers:
                        server.requests.clear()
                    run=subprocess.run([*prefix,"npm@11.21.3","--version"],cwd=work,
                                       env={**env,**overrides},stdin=subprocess.DEVNULL,capture_output=True,timeout=45)
                    measured=tuple(bool(s.requests) for s in servers)
                    if run.returncode==0 or measured!=expected:
                        raise AssertionError(f"{lane}/{label}: exit={run.returncode} routes={measured} expected={expected}")
                    if label=="socks" and set(socks.requests)!={("fixture.invalid",8401)}:
                        raise AssertionError("SOCKS must receive the original reserved destination hostname")
                    if label=="bridge-auth" and {v[1] for v in proxy.requests}!={"Basic cG9ydGFibGU6Zml4dHVyZQ=="}:
                        raise AssertionError("Node did not pass the synthetic bridge authentication")
                    if label=="strict-opt-in" and b"COREPACK_ON_UNVERIFIED_DOWNLOAD" not in run.stderr:
                        raise AssertionError("Corepack did not consume the explicit strict setting")
                    if label=="unsupported" and b"Portable npm refused" not in run.stderr:
                        raise AssertionError("Unsupported proxy did not fail in the checked wrapper")
                    print(f"R3_COREPACK_NATIVE_PROXY=PASS {lane}/{label} origin={measured[0]} http={measured[1]} socks={measured[2]}",flush=True)
        finally:
            for server in servers:
                server.shutdown()
        print("PASS no registry connection outside the inert local test routes, no package returned")


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--package",type=Path,default=Path(__file__).resolve().parents[1])
    ap.add_argument("--node",type=Path)
    a=ap.parse_args()
    exercise(a.package.resolve(),a.node.resolve() if a.node else None)
