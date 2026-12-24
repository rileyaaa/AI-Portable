"""Actual native npm transport/precedence, bounded inert local HTTP endpoints."""
import argparse
import http.server
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.path,self.headers.get("Proxy-Authorization")))
        body=b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self,*_):
        pass


def exercise(package,external_node=None):
    with (tempfile.TemporaryDirectory(prefix="npm-native-route-",dir=os.environ.get("RUNNER_TEMP")) as d,
          http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler) as origin,
          http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler) as proxy):
        root=Path(d)/"包 npm"
        tool=root/"tool/node";work=root/"work"
        tool.mkdir(parents=True);work.mkdir()
        for name in ("run-ai.ps1","env.ps1"):(root/name).touch()
        for name in ("portable-npm.js","npm.cmd","npm.ps1"):
            shutil.copyfile(package/"tool/node"/name,tool/name)
        shutil.copytree(package/"tool/node/node_modules/npm",tool/"node_modules/npm")
        if os.name=="nt":
            node=tool/"node.exe";shutil.copyfile(package/"tool/node/node.exe",node)
            system=Path(os.environ["SystemRoot"]);cmd=str(system/"System32/cmd.exe")
            env={"SystemRoot":str(system),"WINDIR":str(system),"PATH":str(system/"System32"),"ComSpec":cmd}
            lanes={"direct_js":[str(node),str(tool/"portable-npm.js"),"npm"],
                   "cmd":[cmd,"/d","/v:off","/c","..\\tool\\node\\npm.cmd"],
                   "powershell":[str(system/"System32/WindowsPowerShell/v1.0/powershell.exe"),"-NoProfile","-NonInteractive",
                                 "-ExecutionPolicy","Bypass","-File",str(tool/"npm.ps1")]}
        else:
            if not external_node:raise ValueError("Use a verified same-version Linux official Node only")
            (tool/"node.exe").touch()
            env={"PATH":"/usr/bin"};lanes={"linux_js":[str(external_node),str(tool/"portable-npm.js"),"npm"]}
        host=root/"synthetic-host";host.mkdir()
        env.update(dict.fromkeys(("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA","ALLUSERSPROFILE",
                                  "TEMP","TMP","TMPDIR"),str(host)))
        env.update(PSModuleAnalysisCachePath="NUL",POWERSHELL_TELEMETRY_OPTOUT="1")
        local=f"http://127.0.0.1:{origin.server_port}"
        via=f"http://127.0.0.1:{proxy.server_port}"
        # Both explicit proxy and ordinary NO_PROXY are standard npm inputs.
        # The reserved .invalid destination is only presented to the inert
        # local proxy. There is no forwarding or package download.
        remote="http://fixture.invalid:8401"
        cases=(
            ("direct",local,{},(True,False)),
            ("proxy",remote,{"HTTP_PROXY":via,"HTTPS_PROXY":via},(False,True)),
            ("auth-proxy",remote,{"HTTP_PROXY":via.replace("http://","http://portable:fixture@"),
                                 "HTTPS_PROXY":via.replace("http://","http://portable:fixture@")},(False,True)),
            ("explicit-bypass",local,{"HTTP_PROXY":via,"HTTPS_PROXY":via,"NO_PROXY":"127.0.0.1"},(True,False)),
            ("cli-over-env",local,{"NPM_CONFIG_REGISTRY":remote},(True,False)),
        )
        for server in (origin,proxy):
            server.requests=[];server.daemon_threads=True
            threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.05},daemon=True).start()
        try:
            for lane,prefix in lanes.items():
                for name,registry,overrides,expected in cases:
                    origin.requests.clear();proxy.requests.clear()
                    result=subprocess.run([*prefix,"ping","--registry="+registry,"--fetch-retries=0",
                                           "--fetch-timeout=5000","--loglevel=silent"],cwd=work,
                                          env={**env,**overrides},stdin=subprocess.DEVNULL,capture_output=True,timeout=45)
                    actual=bool(origin.requests),bool(proxy.requests)
                    if result.returncode or actual!=expected:
                        raise AssertionError(f"{lane}/{name}: exit={result.returncode} local,proxy={actual} expected={expected}")
                    if name=="auth-proxy" and {value for _,value in proxy.requests}!={"Basic cG9ydGFibGU6Zml4dHVyZQ=="}:
                        raise AssertionError("Synthetic proxy authentication was lost")
                    print(f"R3_NATIVE_NPM_TRANSPORT=PASS {lane}/{name}",flush=True)
        finally:
            for server in (origin,proxy):server.shutdown()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--node",type=Path)
    args=parser.parse_args()
    exercise(args.package.resolve(),args.node.resolve() if args.node else None)
