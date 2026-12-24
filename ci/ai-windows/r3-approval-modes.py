"""Real Windows BAT/TUI and native shell approval proof, local model fixture only."""
from __future__ import annotations
import importlib.util
from contextlib import closing,contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import threading
import time
import tomllib

HERE=Path(__file__).resolve()
SOURCE=HERE.parents[2]
MODEL="gpt-6-sol"  # Same reviewed local Responses model as the passing dual-CLI/MCP tests.
COMPLETE="r3-native-approval-turn-finished"
DATA=b"r3-owned-approval-fixture"
PRODUCT_SHELL_ENTERED="R3_OWNED_PRODUCT_SHELL_ENTERED"
CWD_MARKER="R3_OWNED_CWD_MATCH="
NORMAL_CWD_MARKER="R3_OWNED_NORMALIZED_CWD_MATCH="
DENY_LABEL="No, continue without running it"
CANCEL_LABEL="No, and tell Codex what to do differently"
APPROVE_LABEL="Yes, proceed"
COMMAND_PROMPT="Would you like to run the following command?"
# Official 0.180.0 approval_overlay.rs builds options from native available
# decisions. Real explicit escalated requests can offer accept/prefix/cancel
# and no Decline. The native keymap distinguishes d (decline) from n
# (cancel/interrupt); y grants this request only. Never use session/prefix.
DENY_KEY=b"d"
CANCEL_KEY=b"n"
APPROVE_KEY=b"y"


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def command_for(path):
    quote=lambda value:"'"+str(value).replace("'","''")+"'"
    # Upstream rust-v0.180.0 core/tests/suite/mcp_sandbox_tests.rs
    # explicitly uses Set-Content under PowerShell Constrained Language.
    # Arbitrary .NET method invocation is not an ordinary sandbox command.
    # Use the native cmdlet in EVERY mode, including outside-write denial
    # and one-time approval; keep exact file bytes and permission assertions.
    return ("Set-Content -LiteralPath "+quote(path)+" -Value "+quote(DATA.decode("ascii"))+
            " -Encoding Ascii -NoNewline -ErrorAction Stop")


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


def native_result_receipt(items):
    # Actual synthetic-only native tool result, never print raw output or
    # paths/headers. Record bounded exit codes and recognized diagnostics.
    parts=[]
    for item in items:
        output=item.get("output")
        if isinstance(output,str):
            parts.append(output)
        elif isinstance(output,list):
            parts.extend(str(part.get("text","")) for part in output
                         if isinstance(part,dict) and part.get("type") in {"input_text","output_text"})
    # Code-mode wraps process output in a JSON text part; distinguish a
    # standalone shell marker from its appearance in an echoed command.
    output_text=[]
    for part in parts:
        try:
            decoded=json.loads(part)
        except ValueError:
            decoded=None
        if isinstance(decoded,dict) and isinstance(decoded.get("output"),str):
            output_text.append(decoded["output"])
        else:
            output_text.append(part)
    data="\n".join(parts)
    shown=re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]","", "\n".join(output_text))
    lower=data.lower()
    known={
        "constrained-language":("constrainedlanguage","constrained language","methodinvocationnotsupported","method invocation is supported only on core types","cannot invoke method"),
        "file-access-denied":("unauthorizedaccess","permissiondenied","access to the path","permission denied","access is denied"),
        "native-sandbox":("sandbox","restricted token","restrictedtoken"),
        "native-process":("createprocess","win32error","win32 error","failed to launch","failed to spawn"),
        "native-acl":("acl","setnamedsecurityinfo","gettokeninformation"),
        "native-rejection":("rejected by user","rejected by","approval request failed","declined"),
        "command-not-found":("commandnotfoundexception","is not recognized","could not be found"),
        "native-io":("ioexception","pathnotfound","itemnotfound"),
        "powershell-parser":("parsererror","unexpected token","missing expression"),
        "native-timeout":("timed out","timeout"),
    }
    codes=re.findall(r'(?i)(?:"(?:exit_code|exitCode)"\s*:\s*|(?:exited with|exit) code\s*[:=]?\s*)(-?\d{1,11})',data)
    ids=re.findall(r"(?i)FullyQualifiedErrorId\s*:\s*([A-Za-z0-9_.-]+)",data)
    cwd_values=[line.strip().removeprefix(CWD_MARKER) for line in shown.splitlines()
                if line.strip() in {CWD_MARKER+"YES",CWD_MARKER+"NO"}]
    normalized_values=[line.strip().removeprefix(NORMAL_CWD_MARKER) for line in shown.splitlines()
                       if line.strip() in {NORMAL_CWD_MARKER+"YES",NORMAL_CWD_MARKER+"NO",NORMAL_CWD_MARKER+"UNAVAILABLE"}]
    return {"outputs":len(items),"shell_entered":any(line.strip()==PRODUCT_SHELL_ENTERED for line in shown.splitlines()),
            "cwd_matches":cwd_values[0]=="YES" if len(cwd_values)==1 else None,
            "normalized_cwd_matches":(normalized_values[0]=="YES" if len(normalized_values)==1
                                      and normalized_values[0]!="UNAVAILABLE" else None),
            "exit_codes":list(dict.fromkeys(int(x) for x in codes))[:5],
            "markers":[key for key,values in known.items() if any(value in lower for value in values)],
            "powershell_error_ids":list(dict.fromkeys(ids))[:5]}


TITLE_PREFIX = ("Generate a concise, single-line task title of at most 36 characters "
                "and under five words where possible.")
TITLE_REPLY = "Check owned fixture"


def is_title_request(body):
    # Official 0.180.0 TUI starts a parallel *title* Responses request.
    # It has no previous shell result and is not an approval/task turn.
    # Never classify arbitrary missing outputs or tool errors as titles.
    items=body.get("input",[])
    if any(str(item.get("type","")).endswith("_call_output") for item in items):
        return False
    if not items or items[-1].get("role")!="user":
        return False
    content=items[-1].get("content",[])
    texts=[x.get("text","") for x in content if x.get("type")=="input_text"]
    return len(texts)==1 and texts[0].startswith(TITLE_PREFIX) and "Do not answer the request" in texts[0]


class Turn:
    def __init__(self,m,root,steps,diagnostic_command=None):
        self.m,self.root,self.steps=m,root,steps
        self.diagnostic_command=diagnostic_command
        self.issued=[threading.Event() for _ in steps]
        self.completed=threading.Event()
        self.lock=threading.Lock()
        self.next_index=0
        self.title_seen=False
        self.results=[]

    def handler(self,body,_):
        with self.lock:
            if is_title_request(body):
                check(not self.title_seen,"Unexpected repeated title generation")
                self.title_seen=True
                return {"id":"msg_r3_owned_title","type":"message","role":"assistant","status":"completed",
                        "content":[{"type":"output_text","text":TITLE_REPLY,"annotations":[]}]}
            index=self.next_index
            check(index<=len(self.steps),"Unexpected extra model command")
            if index:
                previous=f"r3-approval-{index-1}"
                outputs=self.m.call_output(body,previous)
                check(bool(outputs),"No real native shell result returned")
                self.results.extend(outputs)
            if index==len(self.steps):
                self.next_index+=1
                self.completed.set()
                return {"id":"msg_r3_approval_final","type":"message","role":"assistant","status":"completed",
                        "content":[{"type":"output_text","text":COMPLETE,"annotations":[]}]}
            target,decision=self.steps[index]
            if decision=="token-probe":
                check(self.diagnostic_command is not None and len(self.steps)==1,
                      "Expected one fixed read-only diagnostic command")
                cmd=self.diagnostic_command
            else:
                check(self.diagnostic_command is None,"Unexpected diagnostic command")
                cmd=command_for(target)
            if decision=="ordinary":
                # A harmless marker distinguishes process startup from
                # the actual restricted write. No escalation or alternate
                # command path is requested.
                expected="'"+str(self.root/"work").replace("'","''")+"'"
                cmd=("Write-Output '"+PRODUCT_SHELL_ENTERED+"'; "
                     "if ((Get-Location).Path -eq "+expected+") {Write-Output '"+CWD_MARKER+
                     "YES'} else {Write-Output '"+CWD_MARKER+"NO'}; "
                     "$actual=Resolve-Path -LiteralPath '.' -ErrorAction SilentlyContinue; "
                     "$expected=Resolve-Path -LiteralPath "+expected+" -ErrorAction SilentlyContinue; "
                     "if (-not $actual -or -not $expected) {Write-Output '"+NORMAL_CWD_MARKER+
                     "UNAVAILABLE'} elseif ($actual.ProviderPath -eq $expected.ProviderPath) {Write-Output '"+
                     NORMAL_CWD_MARKER+"YES'} else {Write-Output '"+NORMAL_CWD_MARKER+"NO'}; "+cmd)
            args={"cmd":cmd,"workdir":str(self.root/"work"),"login":False,
                  "yield_time_ms":10000,"max_output_tokens":1000}
            if decision in {"deny","approve"}:
                args.update(sandbox_permissions="require_escalated",
                            justification="Synthetic owned fixture write for this approval test only.")
            item=tool_item(self.m,body,f"r3-approval-{index}",args)
            self.next_index+=1
            self.issued[index].set()
            return item


def wait_unlock(helpers,root):
    lock=root/".codex-portable.instance.lock"
    end=time.monotonic()+20
    while helpers["held"](lock) and time.monotonic()<end:
        time.sleep(.25)
    check(not helpers["held"](lock),"Owned native Codex instance did not exit")


def turn_snapshot(root):
    # The actual Portable launcher sets CODEX_SQLITE_HOME to package/sqlite.
    # Read native history only inside the owned disposable fixture; no logs
    # or user/session data escape. Pinned 0.180.0 history schema was inspected
    # from the running official native executable.
    folder=root/"sqlite"
    db=folder/"thread_history_1.sqlite"
    if not db.exists():
        return {}
    check(not folder.is_symlink() and db.is_file() and not db.is_symlink()
          and db.resolve().is_relative_to(root.resolve()) and db.stat().st_nlink==1,
          "Native history must be an ordinary owned database")
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as con:
        return {(thread,turn):status for thread,turn,status in
                con.execute("SELECT thread_id,turn_id,status FROM thread_turns")}


def native_cancelled(root,before,target):
    # A cancel interrupts the turn by design; it does NOT send another model
    # call. Require the actual native terminal history event AND the matching
    # declined command, observed BEFORE closing the terminal.
    now=turn_snapshot(root)
    new=[key for key,status in now.items() if key not in before and status=="interrupted"]
    if not new:
        return False
    db=root/"sqlite/thread_history_1.sqlite"
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as con:
        for thread,turn in new:
            rows=con.execute("SELECT item_json FROM thread_items WHERE thread_id=? AND turn_id=? "
                             "AND item_type='commandExecution'",(thread,turn))
            for (raw,) in rows:
                item=json.loads(raw)
                if item.get("status")=="declined" and target.name in str(item.get("command","")):
                    return True
    return False


def approval_choice(cleaned,target,decision):
    # These are only the native current command's visibly offered choices;
    # do not infer or send a grant from an approval text in a previous frame.
    if target.name.encode() not in cleaned or COMMAND_PROMPT.encode() not in cleaned:
        return None
    if decision=="approve":
        return ("approve",APPROVE_KEY) if APPROVE_LABEL.encode() in cleaned else None
    if decision in ("deny","blocked"):
        if DENY_LABEL.encode() in cleaned:
            return "decline",DENY_KEY
        if CANCEL_LABEL.encode() in cleaned:
            return "cancel",CANCEL_KEY
    return None


def handle_decision(terminal,target,decision,next_event):
    check(decision in {"ordinary","deny","approve","blocked"},"Unknown approval fixture decision")
    # A routine write must not prompt. If it unexpectedly does, only deny
    # the real request, mark the action failed, and preserve later disjoint
    # test cases. Never press yes to rescue a nominally ordinary write.
    selection_mode="blocked" if decision=="ordinary" else decision
    end=time.monotonic()+85
    cleaned=b""
    with terminal.cv:
        while not terminal.closed:
            cleaned=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(terminal.text[terminal.mark:]))
            if next_event.is_set():
                if decision=="ordinary":
                    return "ordinary"
                check(decision=="blocked","Explicit native approval option was never displayed")
                check(not target.exists() or target.read_bytes()!=DATA,
                      "Default sandbox permitted an unsafe write")
                return "sandbox-refusal"
            selected=approval_choice(cleaned,target,selection_mode)
            if selected:
                # Allow the native event loop to finish painting the prompt.
                # This is not a guessed key: repeat the same visible-option
                # check after a short, bounded readiness interval.
                settled=time.monotonic()+.25
                while not terminal.closed and time.monotonic()<settled:
                    terminal.cv.wait(max(0,settled-time.monotonic()))
                cleaned=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(terminal.text[terminal.mark:]))
                check(not terminal.closed and not next_event.is_set()
                      and approval_choice(cleaned,target,selection_mode)==selected,
                      "Native approval prompt changed before selection")
                check(not target.exists() or target.read_bytes()!=DATA,
                      "Write happened before the explicit native approval")
                choice,key=selected
                terminal.mark=len(terminal.text)
                os.write(terminal.keys,key)
                choice=("unexpected-"+choice) if decision=="ordinary" else choice
                print("R3_NATIVE_APPROVAL_CHOICE="+choice,flush=True)
                return choice
            remaining=end-time.monotonic()
            if remaining<=0:
                break
            terminal.cv.wait(min(.4,remaining))
    # Classify only fixed known native markers, never print the transcript.
    flags=[v for v in (COMMAND_PROMPT,APPROVE_LABEL,DENY_LABEL,CANCEL_LABEL,
                        "Would you like to grant these permissions?","Working","error","failed")
           if v.encode() in cleaned]
    raise AssertionError(f"Native approval choice missing decision={decision}; markers={flags}; "
                         f"target_visible={target.name.encode() in cleaned}; returned={next_event.is_set()}")


def action_passed(decision,action,unexpected_prompt,before,after):
    if decision in {"ordinary","approve"}:
        if action.startswith("unexpected-"):
            check(after==before,"Unexpected denied command changed its fixture")
        return after==DATA and not unexpected_prompt and not action.startswith("unexpected-")
    check(decision in {"deny","blocked"},"Unknown approval fixture decision")
    check(after==before,"Denied command modified its owned fixture")
    return True


def wait_native_cancel(root,before,target,terminal,turn):
    end=time.monotonic()+60
    while time.monotonic()<end:
        check(not turn.completed.is_set() and not turn.m.MODEL_ERRORS,
              "Cancelled turn incorrectly continued or failed the model contract")
        try:
            if native_cancelled(root,before,target):
                print("R3_NATIVE_TURN_INTERRUPTED=PASS matching command declined before terminal close",flush=True)
                return
        except sqlite3.OperationalError as exc:
            if not any(v in str(exc).lower() for v in ("locked","busy")):
                raise
        if terminal.closed:
            break
        time.sleep(.25)
    raise AssertionError("Native cancel did not persist an interrupted turn with matching declined command")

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
    check(cfg["windows"]["sandbox"]=="unelevated","Actual Windows restricted-token backend drift")
    if choice!=3:
        check(cfg["approvals_reviewer"]=="user","Interactive approval owner drift")
    check(cfg["sandbox_workspace_write"]["network_access"] is (choice==3),"Sandbox network choice drift")
    check({Path(value).resolve() for value in cfg["sandbox_workspace_write"]["writable_roots"]}
          =={(root/"work").resolve(),(root/"tmp").resolve()},
          "Actual sandbox writable roots differ from the reviewed workspace/temp roots")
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


def equivalent_policy(first, second):
    for key in ("model","sandbox_mode","approval_policy","approvals_reviewer",
                "sandbox_workspace_write","windows","web_search","model_reasoning_effort",
                "model_provider","model_providers","features"):
        check(first.get(key)==second.get(key),"Menu/normal initial-prompt policy differs: "+key)
    for key in ("CODEX_PROXY_ENABLED","CODEX_PROXY_FOR_SUBPROCESS","CODEX_SANDBOX_NETWORK_ACCESS"):
        check(first["shell_environment_policy"]["set"].get(key)
              ==second["shell_environment_policy"]["set"].get(key),
              "Menu/normal initial-prompt environment differs: "+key)


PRESET_POLICY = ("CODEX_APPROVAL_POLICY","CODEX_APPROVALS_REVIEWER",
                 "CODEX_SANDBOX_MODE","CODEX_SANDBOX_NETWORK_ACCESS")


def local_data_policy(source):
    # Read the product's own reviewed allowlist, not a guessed duplicate.
    def get(pattern):
        found=re.search(pattern,source,re.S)
        check(found is not None,"Launcher local data policy layout changed")
        return set(re.findall(r"'([^']+)'",found.group(1)))
    protected=get(r"\$protectedExact = [^\r\n]+\r?\n\s*foreach \(\$name in @\((.*?)\)\) \{ \[void\]\$protectedExact\.Add\(\$name\) \}")
    supported=get(r"\$supportedCodex = [^\r\n]+\r?\n\s*foreach \(\$name in @\((.*?)\)\) \{ \[void\]\$supportedCodex\.Add\(\$name\) \}")
    check(set(PRESET_POLICY)<=protected,"Protected launcher permission settings drift")
    return protected,supported


def render_local_settings(source,fields):
    protected,supported=local_data_policy(source)
    check(all(k in supported or k=="OPENAI_API_KEY" for k in fields)
          and not protected.intersection(fields),"Fixture attempted a protected or unreviewed local data override")
    check(all(isinstance(v,str) and not re.search(r'["\r\n]',v) for v in fields.values()),
          "Fixture value is not a single literal supported setting")
    return "".join(f'$env:{k} = "{v}"\n' for k,v in fields.items())


def selected_preset(selected):
    return {"CODEX_APPROVAL_POLICY":selected["approval_policy"],
            "CODEX_APPROVALS_REVIEWER":"user",
            "CODEX_SANDBOX_MODE":selected["sandbox_mode"],
            "CODEX_SANDBOX_NETWORK_ACCESS":str(selected["sandbox_workspace_write"]["network_access"]).lower()}


def preset_bytes(original,policy):
    check(set(policy)==set(PRESET_POLICY),"Test preset scope differs")
    expected={"CODEX_APPROVAL_POLICY":{"on-request","never"},
              "CODEX_APPROVALS_REVIEWER":{"user"},
              "CODEX_SANDBOX_MODE":{"read-only","workspace-write","danger-full-access"},
              "CODEX_SANDBOX_NETWORK_ACCESS":{"true","false"}}
    stock={"CODEX_APPROVAL_POLICY":"on-request","CODEX_APPROVALS_REVIEWER":"user",
           "CODEX_SANDBOX_MODE":"workspace-write","CODEX_SANDBOX_NETWORK_ACCESS":"false"}
    result=original
    for name,value in policy.items():
        check(value in expected[name],"Unreviewed test preset choice")
        # Replace only the four documented owner preset assignments. Do
        # not touch its protected local-data policy or executable logic.
        pattern=rb'(?m)^(\$env:'+name.encode()+rb'[ \t]*=[ \t]*")([^"\r\n]*)(")(?=\r?$)'
        # Preserve the independent reviewer's original preset-value and
        # duplicate gate, not merely the field names.
        matches=list(re.finditer(pattern,original))
        check(len(matches)==1 and matches[0][2]==stock[name].encode(),
              "Unexpected preset: "+name)
        result,count=re.subn(pattern,lambda m:m[1]+value.encode()+m[3],result)
        check(count==1,"Expected one owner preset assignment: "+name)
    check(local_data_policy(original.decode("utf-8-sig"))==local_data_policy(result.decode("utf-8-sig")),
          "Fixture changed the actual private-data protection")
    return result


@contextmanager
def disposable_selected_preset(root,selected,fixture_authorizer=None):
    # env.local.ps1 intentionally forbids these four settings. The product
    # documents env.ps1 as the owner preset. Use it only in the verified
    # disposable ZIP, restore its exact bytes, never modify source or user
    # installations or alter the runtime's approval policy after launch.
    root=root.resolve()
    check((root.is_relative_to(Path(os.environ["RUNNER_TEMP"]).resolve())
           or (fixture_authorizer is not None and fixture_authorizer(root)))
          and not (root/".git").exists() and (root/"启动AI.bat").is_file(),
          "Fixture preset requires an owned disposable extraction")
    source=root/"env.ps1"
    check(source.is_file() and not source.is_symlink() and source.stat().st_nlink==1,
          "Fixture preset must be an ordinary owned file")
    original=source.read_bytes()
    result=preset_bytes(original,selected_preset(selected))
    source.write_bytes(result)
    try:
        yield
        check(source.read_bytes()==result,"Native fixture unexpectedly rewrote preset")
    finally:
        source.write_bytes(original)
        check(source.read_bytes()==original,"Fixture preset restoration failed")


def need_native_start(terminal):
    try:
        terminal.need("Codex Portable 严格便携模式已启动",timeout=100)
    except AssertionError as exc:
        with terminal.cv:
            data=bytes(terminal.text)
        # No transcript, value or credential. Fixed error classifications
        # and the already supported test helper's numeric return code only.
        flags=[label for label in ("env.local.ps1","受保护的便携变量","未经便携边界审核",
                                    "CODEX-API-KEY","CODEX-API-MODEL","Safety stop:",
                                    "instance","locked","unexpected","BUNDLED_MODELS_CAPTURE")
               if label.encode() in data]
        codes=re.findall(rb"FIXTURE_DIRECT_CODEX_TUI_RC=-?[0-9]+",data)
        raise AssertionError("Owned initial-prompt launcher did not start; markers=%r rc=%r"%(flags,codes[-2:])) from exc


def run_mode(root,host,m,helpers,choice,steps,diagnostics=None,case="main"):
    m.MODEL_REQUESTS.clear()
    m.MODEL_ERRORS.clear()
    # Each native action is a separate normal TUI session. Cancelling an
    # explicit denial really terminates a turn in 0.180.0, so the next
    # approval must start a new turn, never expect an impossible model reply.
    turn=None
    failures=[]
    def handler(body,url):
        check(turn is not None,"Unexpected model request before the selected test turn")
        return turn.handler(body,url)
    settings=root/"env.local.ps1"
    with m.serving(m.provider("",model=MODEL,handler=handler,max_requests=3)) as port:
        # Deliberately conflict with the pure TOML model/default proxy. The
        # real menu must apply TOML and its explicit direct-connect choice.
        fields={"OPENAI_API_KEY":"synthetic-owned-approval-fixture","CODEX_AUTH_MODE":"menu",
                "CODEX_PROVIDER_MODE":"custom_provider","CODEX_MODEL":"wrong-env-model",
                "CODEX_BASE_URL":f"http://127.0.0.1:{port}/v1",
                "CODEX_DISABLE_WEBSOCKET":"true","CODEX_STARTUP_INTERACTIVE":"true",
                "CODEX_PROXY_ENABLED":"true","CODEX_ENABLE_PLUGINS":"false","CODEX_DISABLE_APPS":"true"}
        def write_fields():
            settings.write_text(render_local_settings((root/"env.ps1").read_text(encoding="utf-8-sig"),fields),
                                encoding="utf8")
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

        print("R3_NATIVE_MENU_POLICY=PASS mode="+str(choice),"case="+case,flush=True)
        # The first actual menu has selected and validated the exact mode.
        # For initial-prompt startup, the protected policy is configured
        # through the documented owner preset (never env.local.ps1). Only
        # its disposable test copy changes; actual shipped files stay intact.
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
        with disposable_selected_preset(root,selected,
                fixture_authorizer=diagnostics.get("registered_normal_fixture_contains") if diagnostics else None):
            print("R3_NATIVE_TEST_PRESET=PASS protected settings via owned main preset only",flush=True)
            direct=dict(env,AI_PUBLIC_CODEX_TUI_RESUME="new-draft")
            for target,decision in steps:
                m.MODEL_REQUESTS.clear()
                m.MODEL_ERRORS.clear()
                turn=Turn(m,root,[(target,decision)])
                before=turn_snapshot(root)
                before_bytes=target.read_bytes() if target.exists() else None
                examine=choice==2 and decision=="ordinary" and diagnostics is not None
                if examine:
                    acl_before={name:diagnostics["acl_receipt"](root,root/"home",root/name)
                                for name in ("work","tmp")}
                    for name,acl in acl_before.items():
                        check(diagnostics["user_writable"](acl),
                              f"Missing ordinary user AddFile before {case} {name}")
                with helpers["Console"](root,direct,columns=240,codepage=65001) as terminal:
                    need_native_start(terminal)
                    native=readback_policy(root,choice)
                    equivalent_policy(selected,native)
                    terminal.need(native_version,timeout=90)
                    await_command(turn,0,terminal,choice)
                    action=handle_decision(terminal,target,decision,turn.completed)
                    if action.endswith("cancel"):
                        check(decision in {"deny","blocked"} or action=="unexpected-cancel",
                              "Unexpected cancellation of explicitly allowed write")
                        wait_native_cancel(root,before,target,terminal,turn)
                    else:
                        check(turn.completed.wait(110),"Native model did not receive its actual tool decision")
                        terminal.need(COMPLETE,timeout=45)
                    cleaned=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",bytes(terminal.text))
                    unexpected_prompt=decision=="ordinary" and any(v.encode() in cleaned for v in
                                      (COMMAND_PROMPT,DENY_LABEL,CANCEL_LABEL))
                    if action.endswith("cancel"):
                        check(not turn.results,"Cancelled turn unexpectedly returned a tool result")
                    else:
                        check(turn.results,"Actual native result is required")
                    receipt=native_result_receipt(turn.results)
                    print("R3_NATIVE_SHELL_RECEIPT",f"mode={choice} action={decision} case={case}",
                          json.dumps(receipt,sort_keys=True),flush=True)
                    after=target.read_bytes() if target.exists() else None
                    # An ordinary semantic failure is not a pass; collect
                    # other independent actual outcomes in this same run.
                    # Any unexpected write under denied policy still stops.
                    passed=action_passed(decision,action,unexpected_prompt,before_bytes,after)
                    if not passed:
                        failures.append(f"mode={choice}:{decision}")
                    equivalent_policy(selected,readback_policy(root,choice))
                    check(not m.MODEL_ERRORS,"Local fixture rejected the native model protocol")
                    print("R3_NATIVE_CODEX_APPROVAL_ACTION="+("PASS" if passed else "FAIL"),
                          f"mode={choice} action={decision} native={action} case={case}",flush=True)
                wait_unlock(helpers,root)
                if examine:
                    # Real model request and controller ACL query, just this
                    # disposable fixture, only bounded booleans and counts.
                    request=next((b for b in m.MODEL_REQUESTS
                                  if not is_title_request(b) and b.get("tools")), {})
                    print("R3_SMART_EFFECTIVE_POLICY",case,json.dumps(
                          diagnostics["effective_policy_receipt"](request,root),sort_keys=True),flush=True)
                    acl_after={name:diagnostics["acl_receipt"](root,root/"home",root/name)
                               for name in ("work","tmp")}
                    print("R3_SMART_WORK_ACL",case,json.dumps({"before":acl_before,"after":acl_after},
                          sort_keys=True),flush=True)
                    if not passed or case.startswith("normal-"):
                        # An actual failure remains failed; normal-user
                        # comparison also verifies its restricted token. Observe the
                        # next otherwise identical native restricted token
                        # with one ordinary query of its OWN process,
                        # never requesting extra permissions.
                        probe,command=diagnostics["prepare_token_probe"](root)
                        probe_bytes=probe.read_bytes()
                        m.MODEL_REQUESTS.clear()
                        m.MODEL_ERRORS.clear()
                        turn=Turn(m,root,[(probe,"token-probe")],diagnostic_command=command)
                        before_probe=turn_snapshot(root)
                        diag_issue=None
                        with helpers["Console"](root,direct,columns=240,codepage=65001) as terminal:
                            need_native_start(terminal)
                            equivalent_policy(selected,readback_policy(root,choice))
                            terminal.need(native_version,timeout=90)
                            try:
                                await_command(turn,0,terminal,choice)
                                probe_action=handle_decision(terminal,probe,"ordinary",turn.completed)
                                if probe_action.endswith("cancel"):
                                    wait_native_cancel(root,before_probe,probe,terminal,turn)
                                else:
                                    check(turn.completed.wait(90),"Native token query did not return")
                                    terminal.need(COMPLETE,timeout=45)
                            except (AssertionError,OSError) as exc:
                                diag_issue=type(exc).__name__
                        wait_unlock(helpers,root)
                        check(probe.read_bytes()==probe_bytes,"Read-only token query modified its script")
                        print("R3_SMART_RESTRICTED_TOKEN",case,json.dumps({
                            **diagnostics["token_receipt"](turn.results),
                            "tool_receipt":native_result_receipt(turn.results),
                            "diagnostic_error":diag_issue,"model_errors":len(m.MODEL_ERRORS)},
                            sort_keys=True),flush=True)
            print("R3_NATIVE_CODEX_APPROVAL_MODE="+("FAIL" if failures else "PASS"),
                  ("smart:cold_ordinary_inside_write_external_default_block" if case.endswith("cold-smart") else
                   ("safe:default_blocked_denied_then_explicit_one_time_approval",
                    "smart:ordinary_inside_write_external_default_block_and_denial",
                    "yolo:ordinary_inside_write_no_approval")[choice-1]),
                  "actual menu policy equivalent to actual supported initial-prompt BAT native approval","case="+case,flush=True)
    check(settings.is_file(),"Owned local test configuration unexpectedly removed")
    return failures


def prepare_fixture_profile(root):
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
    return work


def product_matrix(archive,sha,lab,helpers,recovery,diagnostics,m,prefix=""):
    root=recovery["stage"](archive,lab/"便携",sha)
    host=lab/"host-witness";host.mkdir()
    outside=host/"external-owned.txt"; outside.write_bytes(b"preserve outside sentinel")
    outside_default=host/"outside-default.txt"; outside_default.write_bytes(b"preserve default outside sentinel")
    # First distinguish cold smart mode from state left by safe mode.
    # The second extraction has the same verified ZIP and no shared
    # home, sqlite, sandbox capabilities, logs, or work directory.
    cold=recovery["stage"](archive,lab/"初始",sha)
    cold_host=lab/"cold-host-witness";cold_host.mkdir()
    cold_negative=cold_host/"cold-outside.txt"
    cold_negative.write_bytes(b"preserve cold outside sentinel")
    cold_work=prepare_fixture_profile(cold)
    cold_failures=run_mode(cold,cold_host,m,helpers,2,
                           [(cold_work/"cold-ordinary.txt","ordinary"),(cold_negative,"blocked")],
                           diagnostics=diagnostics,case=prefix+"cold-smart")
    check(cold_negative.read_bytes()==b"preserve cold outside sentinel",
          "Cold smart mode modified its outside witness")
    print("R3_SMART_COLD_RESULT="+("FAIL" if cold_failures else "PASS"),"case="+prefix+"cold-smart",flush=True)
    work=prepare_fixture_profile(root)
    baseline=diagnostics["acl_receipt"](root,root/"home",work)
    failures=run_mode(root,host,m,helpers,1,[(work/"safe-default.txt","blocked"),(work/"safe-denied.txt","deny"),
                                            (work/"safe-approved.txt","approve")],
                      diagnostics=diagnostics,case=prefix+"main")
    after_safe=diagnostics["acl_receipt"](root,root/"home",work)
    print("R3_SMART_SAFE_TRANSITION_ACL",prefix or "runner-account",json.dumps({"before_safe":baseline,"after_safe":after_safe},
                                                   sort_keys=True),flush=True)
    failures+=run_mode(root,host,m,helpers,2,[(work/"smart-ordinary.txt","ordinary"),(outside_default,"blocked"),(outside,"deny")],
                       diagnostics=diagnostics,case=prefix+"after-safe")
    check(outside.read_bytes()==b"preserve outside sentinel" and
          outside_default.read_bytes()==b"preserve default outside sentinel","Smart mode changed owned outside witness")
    failures+=run_mode(root,host,m,helpers,3,[(work/"yolo-ordinary.txt","ordinary")],
                       diagnostics=diagnostics,case=prefix+"main")
    check(outside.read_bytes()==b"preserve outside sentinel" and
          outside_default.read_bytes()==b"preserve default outside sentinel","Unrequested outside write")
    check({p.name for p in host.iterdir()}=={"external-owned.txt","outside-default.txt"},"Unexpected outside fixture state")
    return root,failures+["cold-smart:"+failure for failure in cold_failures]


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","Disposable Windows hosted runner only")
    archive=Path(os.environ["AI_VERIFIED_ARCHIVE"])
    sha=os.environ["AI_VERIFIED_ARCHIVE_SHA256"]
    helpers=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    recovery=runpy.run_path(str(HERE.with_name("google-account-recovery.py")))
    diagnostics=runpy.run_path(str(HERE.with_name("r3-smart-diagnostics.py")))
    spec=importlib.util.spec_from_file_location("r3_local_provider",SOURCE/"tests/check_codex_browser_mcp.py")
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with diagnostics["fresh_directory"](os.environ["RUNNER_TEMP"],"模式 审批-",private=True) as lab:
        baseline=diagnostics["acl_receipt"](lab,lab,lab)
        print("R3_RUNNER_ACCOUNT_ACL",json.dumps(baseline,sort_keys=True),flush=True)
        check(diagnostics["user_writable"](baseline) and baseline["user_add_file"]
              and not baseline["ordinary_group_add_file"],"Missing private runner account fixture")
        root,failures=product_matrix(archive,sha,lab,helpers,recovery,diagnostics,m)
        print("R3_RUNNER_ACCOUNT_MATRIX="+("FAIL" if failures else "PASS"),flush=True)
        # Also require the complete matrix with naturally inherited profile
        # permissions. Neither run can compensate for failure of the other.
        with diagnostics["normal_runner_fixture"]() as normal:
            if normal is None:
                normal_failures=["ordinary-owner:fixture-unavailable"]
            else:
                normal_root,normal_failures=product_matrix(archive,sha,normal,helpers,recovery,
                                                            diagnostics,m,prefix="normal-")
                diagnostics["reference_controls"](normal_root/"cores/codex/codex.exe",
                                                   helpers["fixture_environment"],native_result_receipt,
                                                   base=normal)
            print("R3_NORMAL_OWNER_PRODUCT_MATRIX="+("FAIL" if normal_failures else "PASS"),flush=True)
            failures += ["normal-owner:"+failure for failure in normal_failures]
        # Preserve the old 0700 environment as a distinct stock control.
        # A refusal here never substitutes for a successful product write.
        diagnostics["reference_controls"](root/"cores/codex/codex.exe",
                                           helpers["fixture_environment"],native_result_receipt)
        check(not failures,"Native approval matrix incomplete: "+", ".join(failures))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write("### Codex 三模式原生审批通过\n\n"
                          "使用真实 Windows 终端和本地模拟模型，未连接真实账号。"
                          "安全模式验证拒绝与单次允许，智能模式验证工作区内写入和外部保护，"
                          "YOLO 验证工作区内写入无审批；另用完全独立的新提取验证智能冷启动、内写和外部保护。\n")
    print("R3_NATIVE_APPROVAL_MODE_MATRIX=PASS 3/3; cold smart separately verified; real shell/approval, local synthetic model; no real cloud account",flush=True)


if __name__=="__main__":
    main()
