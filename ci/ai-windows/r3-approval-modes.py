"""Real Windows BAT/TUI and native shell approval proof, local model fixture only."""
from __future__ import annotations
from contextlib import contextmanager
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
MODEL="gpt-6-sol"  # Same reviewed local Responses model as the passing dual-CLI/MCP tests.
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
    direct=next(((ns,t) for name in ("exec_command","shell_command") for ns,t in entries
                 if ns in (None,"functions") and t.get("type")=="function"
                 and t.get("name")==name),None)
    if direct:
        ns,t=direct
        fields=t.get("parameters",{}).get("properties",{})
        key="command" if t["name"]=="shell_command" else "cmd"
        check(key in fields,"Unexpected direct shell schema")
        if args.get("sandbox_permissions")=="require_escalated":
            check("sandbox_permissions" in fields,"Native shell did not offer controlled approval requests")
        selected={key:args["cmd"], **{k:v for k,v in args.items() if k!="cmd" and k in fields}}
        item={"type":"function_call","call_id":call_id,"name":t["name"],
              "arguments":json.dumps(selected)}
    else:
        custom=next(((ns,t) for ns,t in entries if ns in (None,"functions") and t.get("type")=="custom" and t.get("name")=="exec"),None)
        check(custom is not None,"Native model exposed neither direct nor code-mode shell")
        ns,t=custom
        # Exactly one bounded command; no shell session polling or additional
        # permissions. The native tool, not this model fixture, asks approval.
        shell={"command":args["cmd"],"workdir":args["workdir"],"login":False}
        for field in ("sandbox_permissions","justification"):
            if field in args:
                shell[field]=args[field]
        code=('const find=n=>ALL_TOOLS.find(t=>t.name===n||t.name==="functions."+n);'
              'const e=find("exec_command"),s=find("shell_command");'
              'if(!e&&!s) throw new Error("shell tool absent");'
              'const result=e?await tools[e.name]('+json.dumps(args)+'):'
              'await tools[s.name]('+json.dumps(shell)+');text(JSON.stringify(result));')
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


def handle_decision(terminal, target, decision, next_event):
    if decision == "ordinary":
        # No keystrokes for routine writes. A prompt will stall the turn and fail.
        return
    if decision in {"deny", "approve"}:
        terminal.need(DENY_LABEL, timeout=50)
        check(not target.exists() or target.read_bytes() != DATA,
              "Write happened before the explicit native approval")
        with terminal.cv:
            terminal.mark = len(terminal.text)
        os.write(terminal.keys, {"deny": DENY_KEY, "approve": APPROVE_KEY}[decision])
        return
    check(decision == "blocked", "Unknown approval fixture decision")
    # A sandbox refusal can return without any approval UI. If a prompt
    # appears, only deny this request, never grant it or future requests.
    end = time.monotonic() + 85
    with terminal.cv:
        while not next_event.is_set() and not terminal.closed:
            cleaned = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", bytes(terminal.text[terminal.mark:]))
            if DENY_LABEL.encode() in cleaned:
                terminal.mark = len(terminal.text)
                os.write(terminal.keys, DENY_KEY)
                break
            remaining = end - time.monotonic()
            check(remaining > 0, "Default write did not return or request approval")
            terminal.cv.wait(min(.4, remaining))
    check(next_event.wait(90), "Default write did not return")
    check(not target.exists() or target.read_bytes() != DATA, "Default sandbox permitted an unsafe write")


def choose_restricted_startup(terminal, issued=None):
    # Native 0.180.0 can stop on Folder access even though the wrapper has
    # already shown its version. Only accept the selected, explicitly
    # restricted option. It does not trust the folder or enable its hooks.
    with terminal.cv:
        cleaned=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(terminal.text[terminal.mark:]))
        if b"Folder access" not in cleaned or b"2. Back to Agent Command Center" not in cleaned:
            return False
        check("› 1. Open restricted".encode() in cleaned,
              "Native folder access did not select the restricted startup option")
        if issued is not None and issued.is_set():
            return False
        terminal.mark=len(terminal.text)
        os.write(terminal.keys,b"\r")
        return True


def await_command(turn, index, terminal, choice):
    # Emit only bounded categories, never terminal text, headers or model bodies.
    end=time.monotonic()+100
    opened_restricted = False
    while not turn.issued[index].wait(.25):
        if index == 0 and not opened_restricted and choose_restricted_startup(terminal,turn.issued[index]):
            opened_restricted = True
            print("R3_NATIVE_STARTUP_OPEN_RESTRICTED=SELECTED no trust or hooks granted",flush=True)
        if turn.m.MODEL_ERRORS or terminal.closed or time.monotonic()>=end:
            with terminal.cv:
                data=bytes(terminal.text[terminal.mark:]).lower()
            flags=[s for s in ("restricted","trust","approval","paste","retry","error",
                               "sandbox","sign in","failed","reconnecting","waiting for startup",
                               "folder access","open restricted","unsent draft") if s.encode() in data]
            names={t.get("name") for body in turn.m.MODEL_REQUESTS
                   for _,t in turn.m.tool_entries(body.get("tools",[]))}
            known=sorted(names & {"exec_command","shell_command","shell","exec"})
            raise AssertionError(f"Approval fixture mode={choice} step={index+1} "
                                 f"requests={len(turn.m.MODEL_REQUESTS)} errors={len(turn.m.MODEL_ERRORS)} "
                                 f"closed={terminal.closed} shell={known} markers={flags}")


def readback_policy(root,choice):
    cfg=tomllib.loads((root/"home/config.toml").read_text(encoding="utf-8-sig"))
    check(cfg["model"]==MODEL,"Pure TOML or explicit owned model did not take effect")
    check(cfg["sandbox_mode"]==("read-only","workspace-write","danger-full-access")[choice-1],
          "Actual selected sandbox drift")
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
    check(any(Path(path).resolve()==(root/"work").resolve() and item.get("trust_level")=="untrusted"
              for path,item in cfg["projects"].items()),
          "Fixture must not trust the project to obtain approval")
    child=cfg["shell_environment_policy"]["set"]
    check(child["CODEX_PROXY_ENABLED"]=="false","Explicit direct network selection drift")
    catalog=Path(cfg["model_catalog_json"])
    check(catalog.resolve().is_relative_to(root),"Native model catalogue escaped the package")
    entries=json.loads(catalog.read_text(encoding="utf-8-sig"))["models"]
    check(len(entries)==1 and entries[0]["slug"]==MODEL and entries[0]["use_responses_lite"] is False,
          "Local fixture requires the native standard Responses catalogue")
    return cfg


@contextmanager
def staged_preset(root, choice):
    # env.local.ps1 deliberately rejects these keys. Only change the documented
    # preset literals in the disposable extraction, never the loader or ZIP.
    check(choice in (1, 2, 3), "Unknown fixture preset")
    path=root/"env.ps1"
    original=path.read_bytes()
    updated=original
    for key, default, value in (
        (b"CODEX_APPROVAL_POLICY", b"on-request", b"never" if choice==3 else b"on-request"),
        (b"CODEX_SANDBOX_MODE", b"workspace-write",
         (b"read-only", b"workspace-write", b"danger-full-access")[choice-1]),
        (b"CODEX_SANDBOX_NETWORK_ACCESS", b"false", b"true" if choice==3 else b"false"),
        (b"CODEX_APPROVALS_REVIEWER", b"user", b"user"),
    ):
        pattern=rb'(?m)^\$env:'+key+rb' = "([^"\r\n]*)"(?=\r?$)'
        check(re.findall(pattern,original)==[default], "Unexpected preset: "+key.decode())
        updated=re.sub(pattern, b'$env:'+key+b' = "'+value+b'"', updated)
    try:
        path.write_bytes(updated)
        yield
    finally:
        path.write_bytes(original)
        check(path.read_bytes()==original, "Fixture preset restoration failed")


def equivalent_policy(first, second):
    for key in ("model","sandbox_mode","approval_policy","approvals_reviewer",
                "sandbox_workspace_write","web_search","model_reasoning_effort",
                "model_provider","model_providers","features"):
        check(first.get(key)==second.get(key),"Menu/normal initial-prompt policy differs: "+key)
    for key in ("CODEX_PROXY_ENABLED","CODEX_PROXY_FOR_SUBPROCESS","CODEX_SANDBOX_NETWORK_ACCESS"):
        check(first["shell_environment_policy"]["set"].get(key)
              ==second["shell_environment_policy"]["set"].get(key),
              "Menu/normal initial-prompt environment differs: "+key)


def local_settings(fields):
    protected={"CODEX_APPROVAL_POLICY","CODEX_APPROVALS_REVIEWER","CODEX_SANDBOX_MODE",
               "CODEX_SANDBOX_NETWORK_ACCESS","CODEX_FAST_MODE"}
    check(protected.isdisjoint(k.upper() for k in fields), "Protected preset in local settings")
    return "".join(f'$env:{k} = "{v}"\n' for k,v in fields.items())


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
        def write_fields():
            settings.write_text(local_settings(fields),encoding="utf8")
        write_fields()
        env=helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        native_version=json.loads((root/"cores/codex/runtime-manifest.json").read_bytes())["version"]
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
            selected=readback_policy(root,choice)
            terminal.need(native_version,timeout=90)
            # The native version/banner can appear while the editor still
            # says Waiting for startup. Do not type into that transitional
            # UI: the last Windows run never issued its requested shell command,
            # and the same-version native Linux replay showed the restricted
            # startup prompt before any model turn.
        wait_unlock(helpers,root)
        check(not m.MODEL_REQUESTS and not m.MODEL_ERRORS,
              "Unrequested model action in the menu selection session")

        # Second actual BAT invocation uses the official initial-prompt
        # path (already exercised by the owned TUI new-draft fixture).
        # This is a supported normal launcher, not a direct core or a
        # change to any production setting. First prove the exact selected
        # mode above, then reproduce it in the staged preset.
        # The native TUI itself submits the one prompt after startup.
        selected_child=selected["shell_environment_policy"]["set"]
        fields.update(CODEX_AUTH_MODE="api",CODEX_MODEL=MODEL,
                      CODEX_PROXY_ENABLED="false",
                      CODEX_PROXY_FOR_SUBPROCESS=selected_child["CODEX_PROXY_FOR_SUBPROCESS"])
        if selected.get("web_search"):
            fields["CODEX_WEB_SEARCH"]=selected["web_search"]
        fields["CODEX_REASONING_EFFORT"]=selected.get("model_reasoning_effort","")
        if selected.get("tools",{}).get("image_generation",{}).get("storage"):
            fields["CODEX_IMAGE_STORAGE"]=selected["tools"]["image_generation"]["storage"]
        write_fields()
        direct=dict(env,AI_PUBLIC_CODEX_TUI_RESUME="new-draft")
        with staged_preset(root,choice), helpers["Console"](root,direct,columns=240,codepage=65001) as terminal:
            terminal.need("Codex Portable 严格便携模式已启动",timeout=100)
            native=readback_policy(root,choice)
            equivalent_policy(selected,native)
            terminal.need(native_version,timeout=90)
            for i,(target,decision) in enumerate(steps):
                await_command(turn,i,terminal,choice)
                next_event=turn.issued[i+1] if i+1<len(steps) else turn.completed
                handle_decision(terminal, target, decision, next_event)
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
            equivalent_policy(selected,readback_policy(root,choice))
            check(not m.MODEL_ERRORS,"Local fixture rejected the native model protocol")
            print("R3_NATIVE_CODEX_APPROVAL_MODE=PASS",
                  ("safe:default_blocked_denied_then_explicit_one_time_approval",
                   "smart:ordinary_inside_write_external_default_block_and_denial",
                   "yolo:ordinary_inside_write_no_approval")[choice-1],
                  "actual menu policy equivalent to actual supported initial-prompt BAT native approval",flush=True)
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
        # The native browser integration is tested independently. Keep this
        # shell-approval fixture scoped to its owned file operations.
        text,count=re.subn(r'(?m)^smart_browser = true','smart_browser = false',text)
        check(count==1,"Factory reader preference layout changed")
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
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write("### Codex 三模式原生审批通过\n\n"
                          "使用真实 Windows 终端和本地模拟模型，未连接真实账号。"
                          "安全模式验证拒绝与单次允许，智能模式验证工作区内写入和外部保护，"
                          "YOLO 验证工作区内写入无审批。\n")
    print("R3_NATIVE_APPROVAL_MODE_MATRIX=PASS 3/3; real shell/approval, local synthetic model; no real cloud account",flush=True)


if __name__=="__main__":
    main()
