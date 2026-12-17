"""Ctrl+C an auth-qualified Codex exec only in a dedicated Windows test console."""
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE=Path(__file__).resolve()
REPO=HERE.parents[2]
PRODUCT="run-ai.ps1"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD="70ebb242237b0f4bed1ae7ec8830b230b5d86bd4"
EDITS=[["$codexNonInteractiveTask = $provider -eq 'codex' -and $forward.Count -gt 0 -and $forward[0] -cin @('exec','e','review')","$codexNativeStart = 0\nif ($provider -eq 'codex') {\n    # The launcher strips these prefix switches before handing native args\n    # to Codex. Match the task command without changing its actual argv.\n    while ($codexNativeStart -lt $forward.Count) {\n        $token = [string]$forward[$codexNativeStart]\n        if ($token -eq '--portable-auth' -and $codexNativeStart + 1 -lt $forward.Count) {\n            $codexNativeStart += 2\n        } elseif ($token -eq '--portable-extensions' -or\n                  $token.StartsWith('--portable-auth=', [StringComparison]::OrdinalIgnoreCase)) {\n            $codexNativeStart++\n        } else { break }\n    }\n}\n$codexNonInteractiveTask = $provider -eq 'codex' -and $codexNativeStart -lt $forward.Count -and\n    $forward[$codexNativeStart] -cin @('exec','e','review')"]]
MODEL="fixture-owned-codex-qualified-exec"
PROMPT="Emit the owned cancellation status marker"


def check(ok,note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return dict(size=len(data),sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


@contextmanager
def live_review():
    first,closed,done=threading.Event(),threading.Event(),threading.Event()
    shape=[]
    stock=runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_POST(self):
            try:
                length=int(self.headers.get("Content-Length","0"))
                check(self.path=="/v1/responses" and 0<length<(2<<20),"not the owned local response request")
                raw=self.rfile.read(length)
                body=json.loads(raw)
                check(body.get("model")==MODEL and PROMPT.encode() in raw,"not the prepared native review")
                shape.append(1)
            except (ValueError,AssertionError):
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            try:
                for frame in stock["event_stream"](MODEL)[:3]:
                    self.wfile.write(frame)
                self.wfile.flush()
                first.set()
                while not done.is_set():
                    ready,_,_=select.select([self.connection],[],[],.22)
                    if ready and self.connection.recv(1,socket.MSG_PEEK)==b"":
                        closed.set()
                        return
                    self.wfile.write(b": local-review-hold\n\n")
                    self.wfile.flush()
            except OSError:
                closed.set()

    with ThreadingHTTPServer(("127.0.0.1",0),Receiver) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1",first,closed,shape
        finally:
            done.set()
            server.shutdown()
            thread.join(5)


def case(root,env,win,phase,want,prefix):
    cmd=win["CMD"]
    lock=root/".codex-portable.instance.lock"
    with live_review() as (base,first,closed,count):
        conf={"OPENAI_API_KEY":"local-fixture-review-only","CODEX_AUTH_MODE":"api",
              "CODEX_MODEL":MODEL,"CODEX_REASONING_EFFORT":"low","CODEX_BASE_URL":base,
              "CODEX_PROVIDER_MODE":"custom_provider","CODEX_STARTUP_INTERACTIVE":"false",
              "CODEX_PROXY_ENABLED":"false","CODEX_DISABLE_WEBSOCKET":"true","CODEX_ENABLE_PLUGINS":"false",
              "CODEX_DISABLE_APPS":"true"}
        (root/"env.local.ps1").write_bytes("".join(f'$env:{k}="{v}"\n' for k,v in conf.items()).encode())
        command=[str(cmd),"/d","/v:off","/c","启动AI.bat","--codex",*prefix,"exec","--skip-git-repo-check","--json",PROMPT]
        with subprocess.Popen(command,cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NEW_CONSOLE) as child:
            try:
                if not first.wait(67):
                    native_output=b""
                    if child.poll() is not None:
                        native_output=child.communicate(timeout=8)[0]
                    fail_types={n: n.encode() in native_output for n in
                                ("Not inside a trusted directory","could not find","unknown flag","EXEC")}
                    raise AssertionError(f"real auth-qualified exec did not open owned stream, rc={child.poll()}, kinds={fail_types}")
                check(win["held"](lock) and not closed.is_set() and count==[1],"real review was not actively streaming")
                binding=root/".test-owned-console.json"
                nonce=uuid.uuid4().hex
                binding.write_text(json.dumps({"target_pid":child.pid,"nonce":nonce}),encoding="utf-8")
                try:
                    delegated=subprocess.run([sys.executable,"-I","-B",str(HERE.with_name("codex-console-ctrl-c.py")),
                                              "--send-owned-ctrl-c",str(child.pid)],cwd=root,
                        env=dict(env,AI_PORTABLE_FIXTURE_CONSOLE_NONCE=nonce,GITHUB_ACTIONS="true"),
                        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=12)
                    check(delegated.returncode==0,"isolated Windows control event helper did not send Ctrl+C")
                finally:
                    binding.unlink(missing_ok=True)
                check(closed.wait(17),"native review stream did not close after Ctrl+C")
                raw=child.communicate(timeout=17)[0]
                check(child.returncode==want and b'"turn.completed"' not in raw,
                      f"interrupted review returned rc={child.returncode}, wanted={want}")
                print(f"CODEX_AUTH_PREFIX_CANCEL phase={phase} rc={child.returncode} actual_exec_request=True "
                      "live_stream_closed=True success_receipt=False",flush=True)
            finally:
                if child.poll() is None:
                    subprocess.run([str(cmd.with_name("taskkill.exe")),"/pid",str(child.pid),"/t","/f"],
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False,timeout=8)
                    child.wait(timeout=8)
        check(not win["held"](lock) and count==[1],"cancel left a lock or unexpected request")
        if phase=="candidate-attached":
            bad=subprocess.run([str(cmd),"/d","/v:off","/c","启动AI.bat","--codex",*prefix,"exec","--nonexistent-fixture-option"],
                               cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                               timeout=60)
            check(bad.returncode==2 and count==[1],"ordinary CLI validation was mistaken for Ctrl+C")
            print("CODEX_AUTH_PREFIX_CANCEL phase=ordinary-error rc=2 no_request=True",flush=True)


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack=runpy.run_path(str(REPO/"tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-codex-auth-prefix-interrupt-",dir=os.environ["RUNNER_TEMP"]) as d:
        scope=Path(d).resolve()
        root,host,archive=scope/"owned",scope/"unrelated",scope/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        env=win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        product=root/PRODUCT
        original=product.read_bytes()
        check(blob(original)==OLD,"not the exact original portable front door")
        revised=original
        for a,b in EDITS:
            a,b=a.encode(),b.encode()
            check(revised.count(a)==1,"candidate anchor shifted")
            revised=revised.replace(a,b,1)
        case(root,env,win,"baseline-prefix",0,("--portable-auth","api"))
        product.write_bytes(revised)
        case(root,env,win,"candidate-separate",130,("--portable-auth","api"))
        case(root,env,win,"candidate-attached",130,("--portable-extensions","--portable-auth=api"))
        check(not list(host.iterdir()) and not any((root/"home"/name).exists()
            for name in ("auth-browser.json","auth-account-json.json")),"test changed host or account")
        files[PRODUCT]=item(revised)
        template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
        own=pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                        lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        stage["assert_unchanged"](root,files)
        print(f"CODEX_AUTH_PREFIX_CANCEL_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={own} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)


if __name__=="__main__":
    main()
