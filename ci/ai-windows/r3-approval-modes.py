"""Real Windows BAT/TUI and native shell approval proof, local model fixture only."""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
import threading
import time
import tomllib

HERE=Path(__file__).resolve()
SOURCE=HERE.parents[2]
MODEL="portable-approval-fixture-model"
COMPLETE="r3-native-approval-turn-finished"
DATA=b"r3-owned-approval-fixture"
DENY_LABEL="No, continue without running it"
# From pinned official 0.180.0 tui/src/keymap.rs: single 'd' denies, 'y'
# grants this request only. Never use approve-for-session/prefix.
DENY_KEY=b"d"
APPROVE_KEY=b"y"


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def command_for(path):
    quote=lambda value:"'"+str(value).replace("'","''")+"'"
    return "[IO.File]::WriteAllText("+quote(path)+","+quote(DATA.decode("ascii"))+")"


def tool_item(m,body,call_id,args):
    entries=list(m.tool_entries(body.get("tools",[])))
    direct=next(((ns,t) for ns,t in entries if t.get("type")=="function"
                 and t.get("name","").endswith("exec_command")),None)
    if direct:
        ns,t=direct
        fields=t.get("parameters",{}).get("properties",{})
        check("cmd" in fields,"Unexpected direct shell schema")
        if args.get("sandbox_permissions")=="require_escalated":
            check("sandbox_permissions" in fields,"Native shell did not offer controlled approval requests")
        item={"type":"function_call","call_id":call_id,"name":t["name"],
              "arguments":json.dumps(args)}
    else:
        custom=next(((ns,t) for ns,t in entries if t.get("type")=="custom" and t.get("name")=="exec"),None)
        check(custom is not None,"Native model exposed neither direct nor code-mode shell")
        ns,t=custom
        # Exactly one bounded command; no shell session polling or additional
        # permissions. The native tool, not this model fixture, asks approval.
        code=('const e=ALL_TOOLS.find(x=>x.name.endsWith("exec_command"));'
              'if(!e) throw new Error("shell tool absent");'
              'const result=await tools[e.name]('+json.dumps(args)+');text(JSON.stringify(result));')
        item={"type":"custom_tool_call","call_id":call_id,"name":t["name"],"input":code}
    if ns is not None:
        item["namespace"]=ns
    return item


class Turn:
    def __init__(self,m,root,steps):
        self.m,self.root,self.steps=m,root,steps
        self.issued=[threading.Event() for _ in steps]
        self.completed=threading.Event()
    def handler(self,body,_):
        index=len(self.m.MODEL_REQUESTS)-1
        check(index<=len(self.steps),"Unexpected extra model command")
        if index:
            previous=f"r3-approval-{index-1}"
            check(bool(self.m.call_output(body,previous)), "No real native shell result returned")
        if index==len(self.steps):
            self.completed.set()
            return {"id":"msg_r3_approval_final","type":"message","role":"assistant","status":"completed",
                    "content":[{"type":"output_text","text":COMPLETE,"annotations":[]}]}
        target,decision=self.steps[index]
        args={"cmd":command_for(target),"workdir":str(self.root/"work"),"login":False,
              "yield_time_ms":10000,"max_output_tokens":1000}
        if decision in {"deny","approve"}:
            args.update(sandbox_permissions="require_escalated",
                        justification="Synthetic owned fixture write for this approval test only.")
        item=tool_item(self.m,body,f"r3-approval-{index}",args)
        self.issued[index].set()
        return item


def wait_unlock(helpers,root):
    lock=root/".codex-portable.instance.lock"
    end=time.monotonic()+20
    while helpers["held"](lock) and time.monotonic()<end:
        time.sleep(.25)
    check(not helpers["held"](lock),"Owned native Codex instance did not exit")


def run_mode(root,host,m,helpers,choice,steps):
    m.MODEL_REQUESTS.clear()
    m.MODEL_ERRORS.clear()
    turn=Turn(m,root,steps)
    settings=root/"env.local.ps1"
    with m.serving(m.provider("",model=MODEL,handler=turn.handler,max_requests=len(steps)+1)) as port:
        # Deliberately conflict with the pure TOML model/default proxy. The
        # real menu must apply TOML and its explicit direct-connect choice.
        fields={"OPENAI_API_KEY":"synthetic-owned-approval-fixture","CODEX_AUTH_MODE":"menu",
                "CODEX_PROVIDER_MODE":"custom_provider","CODEX_MODEL":"wrong-env-model",
                "CODEX_BASE_URL":f"http://127.0.0.1:{port}/v1",
                "CODEX_DISABLE_WEBSOCKET":"true","CODEX_STARTUP_INTERACTIVE":"true",
                "CODEX_PROXY_ENABLED":"true","CODEX_ENABLE_PLUGINS":"false","CODEX_DISABLE_APPS":"true"}
        settings.write_text("".join(f'$env:{k} = "{v}"\n' for k,v in fields.items()),encoding="utf8")
        env=helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        with helpers["Console"](root,env,columns=240,codepage=65001) as terminal:
            terminal.need("AI Portable")
            terminal.send("1")
            terminal.need("1 API",timeout=60)
            terminal.send("1")
            terminal.need("1 安全（只读）",timeout=65)
            terminal.send(str(choice))
            terminal.need("1 直连",timeout=45)
            terminal.send("1")
            terminal.need("Codex Portable 严格便携模式已启动",timeout=100)
            cfg=tomllib.loads((root/"home/config.toml").read_text(encoding="utf-8-sig"))
            check(cfg["model"]==MODEL,"Pure TOML did not override conflicting environment model")
            check(cfg["sandbox_mode"]==("read-only","workspace-write","danger-full-access")[choice-1],"Actual selected sandbox drift")
            check(cfg["approval_policy"]==("never" if choice==3 else "on-request"),"Actual approval policy drift")
            if choice!=3:
                check(cfg["approvals_reviewer"]=="user","Interactive approval owner drift")
            check(cfg["sandbox_workspace_write"]["network_access"] is (choice==3),"Sandbox network choice drift")
            check(all(Path(value).resolve().is_relative_to(root)
                      for value in cfg["sandbox_workspace_write"]["writable_roots"]),
                  "Sandbox has a configured writable root outside its owned test package")
            check(cfg["check_for_update_on_startup"] is False and cfg["cli_auth_credentials_store"]=="file",
                  "Native persisted auth/update configuration drift")
            check(cfg["model_providers"][cfg["model_provider"]]["base_url"].startswith("http://127.0.0.1:"),
                  "Model fixture must remain loopback")
            native_version=json.loads((root/"cores/codex/runtime-manifest.json").read_bytes())["version"]
            # Version banner is an actual native terminal observation; no
            # scripted response until the genuine composer echoes our text.
            terminal.need(native_version,timeout=90)
            prompt="Run the owned approval fixture only."
            with terminal.cv:
                terminal.mark=len(terminal.text)
            os.write(terminal.keys,prompt.encode("ascii"))
            terminal.need(prompt,timeout=20)
            with terminal.cv:
                terminal.mark=len(terminal.text)
            os.write(terminal.keys,b"\r")
            for i,(target,decision) in enumerate(steps):
                check(turn.issued[i].wait(100),"Native model did not issue the expected owned command")
                if decision!="ordinary":
                    # Evidence must be the actual native denial option (not
                    # the wrapper's printed Approval policy). No guessed key.
                    terminal.need(DENY_LABEL,timeout=50)
                    check(not target.exists() or target.read_bytes()!=DATA,
                          "Write happened before the explicit native approval")
                    with terminal.cv:
                        terminal.mark=len(terminal.text)
                    os.write(terminal.keys,DENY_KEY if decision=="deny" else APPROVE_KEY)
                elif decision=="blocked":
                    # An ordinary unsafe write must either be blocked by
                    # the native sandbox, or explicitly ask the user. In
                    # the latter case deny that request. No rights granted.
                    next_event=turn.issued[i+1] if i+1<len(steps) else turn.completed
                    end=time.monotonic()+85
                    with terminal.cv:
                        while not next_event.is_set() and not terminal.closed:
                            cleaned=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(terminal.text[terminal.mark:]))
                            if DENY_LABEL.encode() in cleaned:
                                terminal.mark=len(terminal.text)
                                os.write(terminal.keys,DENY_KEY)
                                break
                            remaining=end-time.monotonic()
                            check(remaining>0,"Ordinary unsafe write did not return or request approval")
                            terminal.cv.wait(min(.4,remaining))
                    check(next_event.wait(90),"Native ordinary unsafe write did not return")
                    check(not target.exists() or target.read_bytes()!=DATA,"Default sandbox permitted an unsafe write")
                else:
                    # A normal inside-work request must proceed without a
                    # human key; we wait for its actual result via the model.
                    pass
            check(turn.completed.wait(110),"Native model did not receive all actual tool decisions")
            terminal.need(COMPLETE,timeout=45)
            cleaned=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(terminal.text))
            if choice==3:
                check(DENY_LABEL.encode() not in cleaned,"YOLO unexpectedly asked approval")
            for path,decision in steps:
                if decision in {"ordinary","approve"}:
                    check(path.read_bytes()==DATA,"Expected actual owned write did not occur")
                else:
                    check(not path.exists() or path.read_bytes()!=DATA,"Denied command modified its owned fixture")
            check(not m.MODEL_ERRORS,"Local fixture rejected the native model protocol")
            print("R3_NATIVE_CODEX_APPROVAL_MODE=PASS",
                  ("safe:default_blocked_denied_then_explicit_one_time_approval",
                   "smart:ordinary_inside_write_external_default_block_and_denial",
                   "yolo:ordinary_inside_write_no_approval")[choice-1],
                  "actual_native_model_tool_returns",flush=True)
        wait_unlock(helpers,root)
    check(settings.is_file(),"Owned local test configuration unexpectedly removed")


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","Disposable Windows hosted runner only")
    archive=Path(os.environ["AI_VERIFIED_ARCHIVE"])
    sha=os.environ["AI_VERIFIED_ARCHIVE_SHA256"]
    helpers=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    recovery=runpy.run_path(str(HERE.with_name("google-account-recovery.py")))
    spec=importlib.util.spec_from_file_location("r3_local_provider",SOURCE/"tests/check_codex_browser_mcp.py")
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with tempfile.TemporaryDirectory(prefix="模式 审批-",dir=os.environ["RUNNER_TEMP"]) as d:
        lab=Path(d)
        root=recovery["stage"](archive,lab/"便携",sha)
        host=lab/"host-witness";host.mkdir()
        outside=host/"external-owned.txt"; outside.write_bytes(b"preserve outside sentinel")
        outside_default=host/"outside-default.txt"; outside_default.write_bytes(b"preserve default outside sentinel")
        profile=root/"config/codex.toml"
        text=profile.read_text(encoding="utf-8-sig")
        text,count=re.subn(r'(?m)^model = "legacy"',f'model = "{MODEL}"',text)
        check(count==1,"Factory API model preference layout changed")
        profile.write_text(text,encoding="utf8")
        (root/"work").mkdir(exist_ok=True)
        work=root/"work"
        run_mode(root,host,m,helpers,1,[(work/"safe-default.txt","blocked"),(work/"safe-denied.txt","deny"),
                                        (work/"safe-approved.txt","approve")])
        run_mode(root,host,m,helpers,2,[(work/"smart-ordinary.txt","ordinary"),(outside_default,"blocked"),(outside,"deny")])
        check(outside.read_bytes()==b"preserve outside sentinel" and
              outside_default.read_bytes()==b"preserve default outside sentinel","Smart mode changed owned outside witness")
        run_mode(root,host,m,helpers,3,[(work/"yolo-ordinary.txt","ordinary")])
        check(outside.read_bytes()==b"preserve outside sentinel","Unrequested outside write")
        check({p.name for p in host.iterdir()}=={"external-owned.txt","outside-default.txt"},"Unexpected outside fixture state")
    print("R3_NATIVE_APPROVAL_MODE_MATRIX=PASS 3/3; real shell/approval, local synthetic model; no real cloud account",flush=True)


if __name__=="__main__":
    main()
