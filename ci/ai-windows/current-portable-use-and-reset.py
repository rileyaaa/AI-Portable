"""Use and reset one exact current Windows portable package, without real accounts."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import threading

HERE=Path(__file__).resolve()


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def toolchain_driver(stage,scratch):
    raw=stage["public_source"]("ci/ai-windows/public-launchers.py","f971d4708c6b1de8dd70563d1ede922f4fcdb3ff")
    anchor=b'        argv = [str(CMD), "/d", "/v:off", "/c"]\n'
    code=r'''        if os.environ.pop("AI_PUBLIC_OWNED_PACKAGE_USE_RESET", "") == "1":
            # Reuse the same actual console while changing between bundled BATs.
            commands = (
              ("CATALOG", (r"Version_History\AI_API_Get_Models_Cherry_Rules.bat",)),
              ("SETTINGS", ("\u542f\u52a8AI.bat",)),
              ("RESET", ("\u6e05\u7406\u7f13\u5b58.bat","-PreserveWork","-PreservePlugins","-CleanSkills")),
              ("REOPEN", ("\u542f\u52a8AI.bat",)))
            for label, launch in commands:
                rc = subprocess.call([*argv, *launch], stdin=keyboard, stdout=display, stderr=display)
                os.write(display,f"FIXTURE_{label}={rc};CP={k.GetConsoleCP()},{k.GetConsoleOutputCP()}\r\n".encode("ascii"))
                check(rc == 0, f"owned chained BAT returned failure at {label}")
            os.write(display,b"FIXTURE_PARENT_CP_RESTORED\r\n")
            return
'''.encode("ascii")
    check(raw.count(anchor)==1,"owned console driver hook has changed")
    path=scratch/"toolchain-console.py"
    path.write_bytes(raw.replace(anchor,anchor+code,1))
    return runpy.run_path(str(path))


@contextmanager
def metadata():
    observed=[]
    class Wire(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def do_GET(self):
            allowed = self.path=="/v1/models" and not any(self.headers.get(h) for h in
                      ("Authorization","x-api-key","api-key","x-goog-api-key"))
            observed.append(allowed)
            if not allowed:
                self.send_error(400)
                return
            data=b'{"data":[{"id":"portable-reset-catalog"}]}'
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    with ThreadingHTTPServer(("127.0.0.1",0),Wire) as server:
        task=threading.Thread(target=server.serve_forever,daemon=True)
        task.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1/models#",observed
        finally:
            server.shutdown()
            task.join(5)


def do_codex(root,tools,env):
    wire=runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    output=root/"work/retained-native-output.txt"
    profile=root/"env.local.ps1"
    with wire["local_api"]() as (base,seen):
        values={"OPENAI_API_KEY":wire["MARKER"],"CODEX_AUTH_MODE":"api","CODEX_PROVIDER_MODE":"custom_provider",
                "CODEX_BASE_URL":base,"CODEX_MODEL":wire["MODELS"][0],"CODEX_DISABLE_WEBSOCKET":"true",
                "CODEX_DISABLE_APPS":"true","CODEX_ENABLE_PLUGINS":"false","CODEX_PROXY_ENABLED":"false",
                "CODEX_STARTUP_INTERACTIVE":"false"}
        body="".join(f'$env:{key}="{value}"\n' for key,value in values.items()).encode()
        profile.write_bytes(body)
        task=[str(tools["CMD"]),"/d","/v:off","/c","启动AI.bat","--codex","--portable-auth","api","exec",
              "--skip-git-repo-check","--json","--output-last-message",output.name,wire["PROMPTS"][0]]
        with subprocess.Popen(task,cwd=root,env=env,stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as native:
            try:
                data=native.communicate(timeout=85)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(tools["CMD"].with_name("taskkill.exe")),"/pid",str(native.pid),"/t","/f"],
                               stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
                raise
        check(native.returncode==0 and seen.get(timeout=2)==(wire["MODELS"][0],(wire["PROMPTS"][0],),True,True)
              and seen.empty(),"Codex did not produce the single expected owned stream")
        wire["assert_receipts"](data,output,want_success=True)
        check((root/"home/config.toml").is_file() and not tools["held"](root/".codex-portable.instance.lock"),
              "real Codex runtime profile or released lock missing")
    print("PORTABLE_LIFECYCLE=CODEX_OUTPUT_CREATED; actual pinned CLI with only owned local stream",flush=True)
    return output,output.read_bytes(),profile,body


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-current-use-reset-",dir=os.environ["RUNNER_TEMP"]) as t:
        base=Path(t).resolve()
        root,host,archive=base/"便携 中文",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        tools=toolchain_driver(stage,base)
        env=tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        (root/"work").mkdir(exist_ok=True)
        output,output_bytes,profile,profile_bytes=do_codex(root,tools,env)
        protected=(root/"home/auth-browser.json",root/"home/plugins/owned_keep.txt",root/"tmp/keep-this.ps1")
        remove=(root/"home/skills/owned-smoke/SKILL.md",root/"tmp/old-model.log")
        for file in protected+remove:
            check(not file.exists(),"test must create and own distinct local state")
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_bytes(b"owned fixture marker; this is not a token or a script\n")
        saved={f:f.read_bytes() for f in protected}
        report=root/"Version_History/models.txt"
        prefs=root/"antigravity/home/menu.json"
        check(not report.exists() and not prefs.exists(),"unexpected old report or Google settings")
        with metadata() as (address,observed):
            with tools["Console"](root,dict(env,AI_PUBLIC_OWNED_PACKAGE_USE_RESET="1"),columns=192,codepage=950) as ui:
                ui.need("API 地址",timeout=60)
                ui.send(address)
                ui.need("API Key")
                ui.send("")
                ui.need("FIXTURE_CATALOG=0;CP=950,950",timeout=65)
                ui.need("AI Portable")
                check("portable-reset-catalog" in report.read_text(encoding="utf-8-sig") and observed==[True],
                      "actual bundled catalog did not produce one request and one report")
                print("PORTABLE_LIFECYCLE=CATALOG_REPORT_AND_ORIGINAL_CP950",flush=True)
                ui.send("G")
                ui.need("请先保存设置")
                ui.send("D")
                ui.need("已保存设置")
                check(prefs.is_file(),"G did not persist approved Google defaults")
                ui.send("0")
                ui.need("AI Portable")
                ui.send("0")
                ui.need("FIXTURE_SETTINGS=0;CP=950,950")
                ui.need("CLEANUP_PREVIEW",timeout=65)
                ui.need("输入 RESET")
                check(report.exists() and prefs.exists() and output.read_bytes()==output_bytes
                      and all(f.is_file() for f in remove),"factory preview mutated owned state")
                ui.send("RESET")
                outcome,_=ui.need_one(("CLEANUP_RESET_OK","CLEANUP_STOPPED","CLEANUP_CANCELLED"),timeout=60)
                check(outcome=="CLEANUP_RESET_OK",f"actual full user-lifecycle reset failed: {outcome}")
                ui.need("FIXTURE_RESET=0;CP=950,950")
                ui.need("AI Portable")
                ui.send("2")
                ui.need("请先按 G 配置并保存 Google 设置")
                ui.need("AI Portable")
                ui.send("0")
                ui.need("FIXTURE_REOPEN=0;CP=950,950")
                ui.finish()
        check(not any(f.exists() for f in (*remove,report,prefs,root/"home/config.toml"))
              and output.read_bytes()==output_bytes and profile.read_bytes()==profile_bytes
              and all(f.read_bytes()==b for f,b in saved.items()),"reset retention/restoration did not match actual selections")
        check(not list(host.iterdir()) and not list((root/"antigravity/home").rglob("*oauth-token*"))
              and not any(tools["held"](root/p) for p in (".codex-portable.instance.lock",".antigravity.instance.lock",
                                                          ".codex-browser.instance.lock")),
              "reopening after cleanup affected original host, real Google auth slots, or locks")
        stage["assert_unchanged"](root,files)
        print(f"PORTABLE_LIFECYCLE=CONFIRMED_RESET_AND_REOPEN; {len(files)} shipped members intact; retained work, plugin, PS1 and auth fixture",flush=True)
    check(not base.exists(),"temporary Windows fixtures were not reclaimed")
    print("RESULT=CURRENT_WINDOWS_USE_AND_RESET; no real account, external model requests, artifact, or release",flush=True)


if __name__=="__main__":
    main()
