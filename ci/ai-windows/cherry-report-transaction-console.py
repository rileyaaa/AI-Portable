"""Verify bundled model discovery's report and console state across real Windows runs."""
import base64
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
import threading

HERE = Path(__file__).resolve()
MEMBER = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CLEANER = "清理缓存.ps1"
OLD = "33c8aaa4c59d0207b44e7c528bcac36b1ad019fb"
NEW = "391684bd3da2ba364185204480a36df2697063c0"
OLD_OWNER = "d568b92a155d04da3afeda64441ca05be9579a7d28a7d478a9c2e1545ed2e5e4"
EDITS = json.loads(r'''[["$ErrorActionPreference = 'Stop'\ntry {\n    [Console]::OutputEncoding","$ErrorActionPreference = 'Stop'\n$priorInputEncoding = $null\n$priorOutputEncoding = $null\ntry {\n    $priorInputEncoding = [Console]::InputEncoding\n    $priorOutputEncoding = [Console]::OutputEncoding\n    [Console]::OutputEncoding"],["    $inputUrl = (Read-Host 'API 地址').Trim()","    $inputUrl = ([string](Read-Host 'API 地址（直接回车取消）')).Trim()\n    if (-not $inputUrl) {\n        Write-Host '已取消，未查询或改动 models.txt。'\n        exit 0\n    }"],["    try { Write-Report $report; Write-Host '报告已保存：models.txt' -ForegroundColor Cyan }\n    catch { Write-Host '无法写入 models.txt，请检查目录权限和目标文件类型。' -ForegroundColor Red; $rc=1 }\n    $script:key = ''","    try {\n        if ($rc -eq 0) {\n            try { Write-Report $report; Write-Host '报告已保存：models.txt' -ForegroundColor Cyan }\n            catch { Write-Host '无法写入 models.txt，请检查目录权限和目标文件类型。' -ForegroundColor Red; $rc=1 }\n        } elseif ($report.Count) {\n            foreach ($line in $report) { Write-Host $line }\n            Write-Host '这次未写入 models.txt；上次报告如存在，仍予保留。' -ForegroundColor Yellow\n        }\n    } finally {\n        $script:key = ''\n        # The BAT may have been called from an existing Chinese CMD window.\n        try { if ($priorInputEncoding) { [Console]::InputEncoding = $priorInputEncoding } } catch {}\n        try { if ($priorOutputEncoding) { [Console]::OutputEncoding = $priorOutputEncoding } } catch {}\n    }"]]''')
SCRATCH_EDIT = json.loads(r'''["del \"%AI_MODELS_SCRATCH%\\report.tmp\" >nul 2>&1\r\nrd \"%AI_MODELS_SCRATCH%\" >nul 2>&1","del \"%AI_MODELS_SCRATCH%\\report.tmp\" >nul 2>&1\r\nrem Windows host startup can create these two empty directories under our scratch.\r\nset \"CODEX_REPARSE_TARGET=%AI_MODELS_SCRATCH%\\AppData\\Roaming\"\r\nif exist \"%CODEX_REPARSE_TARGET%\\\" (\r\n  call :RejectReparse\r\n  if not errorlevel 1 rd \"%CODEX_REPARSE_TARGET%\" >nul 2>&1\r\n)\r\nset \"CODEX_REPARSE_TARGET=%AI_MODELS_SCRATCH%\\AppData\"\r\nif exist \"%CODEX_REPARSE_TARGET%\\\" (\r\n  call :RejectReparse\r\n  if not errorlevel 1 rd \"%CODEX_REPARSE_TARGET%\" >nul 2>&1\r\n)\r\nrd \"%AI_MODELS_SCRATCH%\" >nul 2>&1"]''')


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def candidate(data):
    check(blob(data) == OLD, "wrong shipped Cherry BAT on input")
    lines = data.decode("utf-8").split("\r\n")
    indices = [i for i,text in enumerate(lines) if 'AI_MODELS_B64%" echo ' in text]
    check(len(indices) == indices[-1]-indices[0]+1, "noncontiguous embedded shell script")
    old = "".join(lines[i].rsplit(" echo ",1)[1] for i in indices)
    script = base64.b64decode(old, validate=True).decode("utf-16-le")
    for a,b in EDITS:
        check(script.count(a) == 1, "embedded script anchor changed")
        script = script.replace(a,b,1)
    chunks = re.findall(r".{1,120}",base64.b64encode(script.encode("utf-16-le")).decode("ascii"))
    lines[indices[0]:indices[-1]+1] = [(">" if i == 0 else ">>") + f' "%AI_MODELS_B64%" echo {chunk}'
                                     for i,chunk in enumerate(chunks)]
    joined = "\r\n".join(lines).replace("chcp 65001 >nul\r\ntitle AI API Model Fetcher\r\n","",1)
    check(joined.count(SCRATCH_EDIT[0]) == 1, "exact scratch cleanup anchor changed")
    joined = joined.replace(*SCRATCH_EDIT, 1)
    result = joined.replace("  echo Model fetch failed. Check models.txt if available.",
                            "  echo Model fetch failed. A prior models.txt was not overwritten.",1).encode()
    check(blob(result)==NEW,"unreviewed edited Cherry bytes")
    return result


def driver(stage, base):
    data = stage["public_source"]("ci/ai-windows/public-launchers.py", "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff")
    anchor = b'        argv = [str(CMD), "/d", "/v:off", "/c"]\n'
    code = r'''        if os.environ.pop("AI_PUBLIC_OWNED_CHERRY_REPORT", "") == "1":
            argv.append(r"Version_History\AI_API_Get_Models_Cherry_Rules.bat")
            rc = subprocess.call(argv, stdin=keyboard, stdout=display, stderr=display)
            os.write(display, f"FIXTURE_CHERRY_RESULT={rc};CP={k.GetConsoleCP()},{k.GetConsoleOutputCP()}\r\n".encode("ascii"))
            os.write(display, b"FIXTURE_PARENT_CP_RESTORED\r\n")
            return
'''.encode("ascii")
    check(data.count(anchor) == 1, "owned Windows child hook changed")
    path = base / "cherry-report-console.py"
    path.write_bytes(data.replace(anchor,anchor+code,1))
    return runpy.run_path(str(path))


@contextmanager
def model_server():
    state = {"status": 200, "model": "fixture-first-catalog", "multi": True, "hits": []}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def do_GET(self):
            # Keep this in-memory state narrow: never retain headers or URLs.
            witnessed = self.path == "/v1/models" and not any(self.headers.get(n) for n in
                        ("Authorization","x-api-key","api-key","x-goog-api-key"))
            state["hits"].append(witnessed)
            if not witnessed:
                self.send_error(400)
                return
            code = state["status"]
            models = [{"id":state["model"]}]
            if state["multi"]:
                models.append({"id":"fixture-initial-secondary"})
            body = json.dumps({"data":models} if code==200 else {"error":"temporary"}).encode()
            self.send_response(code)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        task=threading.Thread(target=server.serve_forever,daemon=True)
        task.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1/models",state
        finally:
            server.shutdown()
            task.join(5)


def real_launch(root, tools, env, address, *, cp, code, after, expects_report=False):
    with tools["Console"](root,dict(env,AI_PUBLIC_OWNED_CHERRY_REPORT="1"),columns=180,codepage=cp) as screen:
        screen.need("API 地址",timeout=55)
        screen.send(address)
        if address:
            screen.need("API Key",timeout=15)
            screen.send("")
        if expects_report:
            screen.need("报告已保存：models.txt")
        screen.need("FIXTURE_PARENT_CP_RESTORED",timeout=55)
        clean=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(screen.text))
        witness=re.findall(rb"FIXTURE_CHERRY_RESULT=([0-9]+);CP=([0-9]+),([0-9]+)",clean)
        actual=[tuple(int(v) for v in x) for x in witness]
        if actual!=[(code,after,after)]:
            report=root/"Version_History/models.txt"
            if report.is_file():
                lines=report.read_text(encoding="utf-8-sig").splitlines()
                marks=[line for line in lines if line.startswith(("共 ","提示: ","完整输入地址 ","未识别","查询失败","地址不合法"))]
                print(f"CHERRY_CATALOG_DIAG report={marks} expected_fixture_present={any('fixture-' in x for x in lines)}",flush=True)
            scratch=root/"tmp"
            paths=[x.relative_to(scratch).as_posix() for path in scratch.glob("ai-models-*") for x in path.rglob("*")]
            paths=[re.sub(r"ai-models-[0-9-]+","ai-models-[owned]",x) for x in paths]
            check(all("credential" not in x.lower() for x in paths),"unexpected scope in owned helper diagnostics")
            print(f"CHERRY_CATALOG_DIAG scratch={paths[:18]} remaining_roots={len(list(scratch.glob('ai-models-*')))}",flush=True)
        check(actual==[(code,after,after)],f"native Cherry return/console receipt mismatch: {actual!r} expected={(code,after,after)}")
        screen.finish()


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","disposable native Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-cherry-model-catalog-",dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root,host,archive = base/"便携 模型",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        root.mkdir()
        product=root/MEMBER
        product.parent.mkdir()
        public=stage["public_source"](MEMBER,OLD)
        product.write_bytes(public)
        # Cherry's actual standalone BAT chooses the packaged scratch root
        # from these two markers; retain authentic source files, no other cores.
        (root/"run-ai.ps1").write_bytes(stage["public_source"]("run-ai.ps1","41e2d7653f283b7083e815f541bad254b0e68ba0"))
        (root/"env.ps1").write_bytes(b"# harmless package layout marker; never sourced by Cherry\n")
        tools=driver(stage,base)
        env=tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        updated=candidate(public)
        report=product.with_name("models.txt")
        check(not report.exists(),"real or old report entered fixture")
        with model_server() as (address,state):
            address += "#"  # A single explicitly supplied local metadata route.
            # The standalone driver already proved the native 2-model success
            # produced a complete report but left AppData/Roaming and returned 1
            # on run 49943755127. Seed an inert prior success for this test.
            previous = "AI 接口模型及推理能力报告\nfixture-first-catalog | 旧测试报告\n共 1 个模型。\n".encode("utf-8-sig")
            report.write_bytes(previous)
            state.update(status=503,multi=False,model="fixture-singleton-legacy")
            real_launch(root,tools,env,address,cp=936,code=1,after=65001,expects_report=True)
            check(state["hits"]==[True] and report.read_bytes()!=previous
                  and "报告：失败" in report.read_text(encoding="utf-8-sig"),
                  "original rejected metadata call did not replace the previous report")
            print("CHERRY_CATALOG before=HTTP_failure_overwrote_good_report; CP936_forced_to_65001",flush=True)
            old_scratch=list((root/"tmp").glob("ai-models-*"))
            for path in old_scratch:
                # These are the original, test-owned empty shell directories.
                (path/"AppData/Roaming").rmdir()
                (path/"AppData").rmdir()
                path.rmdir()

            # Start with existing success bytes. Replace only this owned copy.
            report.write_bytes(previous)
            product.write_bytes(updated)
            state["status"]=503
            real_launch(root,tools,env,address,cp=936,code=1,after=936)
            check(report.read_bytes()==previous and len(state["hits"])==2,
                  "failed candidate wrote a report or retried explicit metadata")
            real_launch(root,tools,env,"",cp=950,code=0,after=950)
            check(report.read_bytes()==previous and len(state["hits"])==2,
                  "cancelling changed the prior report or made a request")
            print("CHERRY_CATALOG after=HTTP_failure_preserved_report_and_CP936; blank_cancel_no_request_and_CP950",flush=True)

            state.update(status=200,model="fixture-second-catalog")
            real_launch(root,tools,env,address,cp=950,code=0,after=950,expects_report=True)
            current=report.read_text(encoding="utf-8-sig")
            check("fixture-second-catalog" in current and "fixture-first-catalog" not in current
                  and state["hits"]==[True]*3,"successful rerun did not atomically replace prior catalog")
            print("CHERRY_CATALOG after=one_valid_model_replaced_only_prior_report; exact_3_local_metadata_GET; no_scratch_retained no_credentials",flush=True)
        check(not list(host.iterdir()) and not list((root/"tmp").glob("ai-models-*")),
              "helper left scratch files or wrote to unrelated host")
        print("RESULT=PORTABLE_CHERRY_BEHAVIOR; exact BAT in package layout, native Windows consoles, no private account",flush=True)

        # Packaging integrity is a separate phase, not a prerequisite to run
        # local behavior. Use only the existing checksum-pinned public release.
        packaging=base/"packaging"
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,packaging)
        archive.unlink()
        check((packaging/MEMBER).read_bytes()==public,"published baseline helper differs from inspected Git source")
        (packaging/MEMBER).write_bytes(updated)
        files[MEMBER]=item(updated)

        def owner():
            return pack["owner_inventory"]({**files, CLEANER:item(template), MEMBER:{"git_blob":"HEAD:"+MEMBER}})

        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                       lambda k:template if k==CLEANER else (packaging/k).read_bytes())
        (packaging/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        stage["assert_unchanged"](packaging,files)
        check(owner()==OLD_OWNER,"head-relative helper change improperly changed owner inventory")
        print(f"CHERRY_CATALOG_CANDIDATE git={blob(updated)} sha={item(updated)['sha256']} "
              f"owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=PORTABLE_CHERRY_REPORT_AND_CONSOLE; same existing BAT, no private account, upload or release",flush=True)


if __name__=="__main__":
    main()
