"""Private test directories, read-only ACL evidence and stock sandbox controls.
Only fresh Windows runner children. Never change existing ACLs or trust.
No login, model, external service, artifacts, or output of SIDs/raw paths.
"""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import html
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

SHELL_ENTERED="R3_OWNED_REFERENCE_SHELL_ENTERED"
PAYLOAD=b"r3-native-smart-reference"
_NORMAL_BASE=None
SID_PATTERN=re.compile(r"S-1-5-21-(?:[0-9]+-){3}[0-9]+")
def check(ok,message):
    if not ok:raise AssertionError(message)

def registered_normal_fixture_contains(path):
    return _NORMAL_BASE is not None and path.resolve().is_relative_to(_NORMAL_BASE)


def owned(root, path, *, exists=True):
    root=root.resolve()
    check(root.is_relative_to(Path(os.environ["RUNNER_TEMP"]).resolve())
          or registered_normal_fixture_contains(root),
          "Native controls require a disposable runner root")
    check(path.resolve().is_relative_to(root) and not path.is_symlink(),
          "Native control path must remain inside its owned fixture")
    if exists:check(path.exists(),"Owned native diagnostic input missing")
    return path


def user_writable(acl):
    return bool(acl.get("acl_read") and not acl.get("user_deny_add_file")
                and (acl.get("user_add_file") or acl.get("ordinary_group_add_file")))


def private_descriptor(sid):
    # CPython's 0700 uses OW (owner rights). On elevated hosted runners
    # the owner can be Administrators. Name the actual account instead.
    check(SID_PATTERN.fullmatch(sid), "Unexpected hosted runner account SID")
    return "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;"+sid+")"


def create_runner_directory(path):
    # Atomic, create-only. No ACL mutation on any existing object. The
    # restricted token still needs Codex's separate per-root capability.
    import ctypes as c
    from ctypes import wintypes as w
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true"
          and path.parent==Path(os.environ["RUNNER_TEMP"]).resolve(strict=True),
          "Expected a new hosted runner directory")
    result=subprocess.run([str(windows_shell()),"-NoLogo","-NoProfile","-NonInteractive","-Command",
                           "[Security.Principal.WindowsIdentity]::GetCurrent().User.Value"],
                          stdin=subprocess.DEVNULL,capture_output=True,timeout=15,check=True)
    descriptor=private_descriptor(result.stdout.decode("ascii").strip())
    class Attributes(c.Structure):
        _fields_=[("length",w.DWORD),("descriptor",c.c_void_p),("inherit_handle",w.BOOL)]
    kernel=c.WinDLL("kernel32",use_last_error=True)
    convert=c.WinDLL("advapi32",use_last_error=True).ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes=[w.LPCWSTR,w.DWORD,c.POINTER(c.c_void_p),c.POINTER(w.DWORD)]
    convert.restype=w.BOOL
    kernel.CreateDirectoryW.argtypes=[w.LPCWSTR,c.POINTER(Attributes)]
    kernel.CreateDirectoryW.restype=w.BOOL
    kernel.LocalFree.argtypes=[c.c_void_p]
    kernel.LocalFree.restype=c.c_void_p
    sd=c.c_void_p()
    if not convert(descriptor,1,c.byref(sd),None):
        raise c.WinError(c.get_last_error())
    try:
        attr=Attributes(c.sizeof(Attributes),sd,False)
        if not kernel.CreateDirectoryW(str(path),c.byref(attr)):
            raise c.WinError(c.get_last_error())
    finally:
        kernel.LocalFree(sd)


@contextmanager
def fresh_directory(parent,prefix,*,private=False):
    # Never use mkdtemp for an inheritance test. In patched Windows Python
    # it requests 0700, which replaces the parent DACL with a protected one.
    parent=Path(parent).resolve(strict=True)
    check(re.fullmatch(r"[\w -]+",prefix),"Invalid fixture prefix")
    path=parent/(prefix+secrets.token_hex(8))
    if private:
        create_runner_directory(path)
    else:
        path.mkdir()  # default Windows inheritance, exclusive creation
    try:
        check(path.resolve(strict=True)==path and not any(path.iterdir())
              and not getattr(path.lstat(),"st_file_attributes",0)&0x400,"Unexpected fixture directory")
        yield path
    finally:
        shutil.rmtree(path)


@contextmanager
def normal_runner_fixture():
    # Hosted Windows only. Inherited ordinary-user access, without changing
    # ANY ACL/owner/inheritance, from its own standard disposable temp.
    # Do not scan the runner profile or reuse an existing work directory.
    global _NORMAL_BASE
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true",
          "Independent ordinary-user fixture requires a hosted Windows runner")
    profile=os.environ.get("USERPROFILE");appdata=os.environ.get("LOCALAPPDATA")
    parent=Path(appdata)/"Temp" if appdata else None
    if (not profile or parent is None or not parent.is_absolute() or not parent.is_dir()
        or not parent.resolve().is_relative_to(Path(profile).resolve())):
        print("R3_NORMAL_OWNER_FIXTURE_INCOMPLETE standard-temp-unavailable",flush=True)
        yield None
        return
    # Reject reparse directories rather than following an unexpected profile
    # link. All future accesses are limited to the fresh random child.
    chain=[parent,*parent.parents]
    base_profile=Path(profile).resolve()
    for part in chain:
        if not part.resolve().is_relative_to(base_profile):
            break
        meta=part.lstat()
        if part.is_symlink() or getattr(meta,"st_file_attributes",0)&0x400:
            print("R3_NORMAL_OWNER_FIXTURE_INCOMPLETE profile-temp-reparse",flush=True)
            yield None
            return
    with fresh_directory(parent,"r3-") as name:
        base=Path(name).resolve()
        check(_NORMAL_BASE is None and base.parent==parent.resolve() and not any(base.iterdir()),
              "Expected a fresh ordinary-user temp directory")
        _NORMAL_BASE=base
        try:
            baseline=acl_receipt(base,base,base)
            print("R3_NORMAL_OWNER_FIXTURE_ACL",json.dumps(baseline,sort_keys=True),flush=True)
            if not user_writable(baseline) or baseline.get("protected_acl") or not baseline.get("inherited_add_file"):
                print("R3_NORMAL_OWNER_FIXTURE_INCOMPLETE no inherited ordinary-user add-file witness",flush=True)
                yield None
            else:
                yield base
        finally:
            _NORMAL_BASE=None


def key(path):
    return str(path).replace("\\","/").rstrip("/").casefold()

def capability_for(home,root,directory):
    f=owned(root,home/"cap_sid",exists=False)
    if not f.is_file():return {}
    check(f.stat().st_nlink==1 and f.stat().st_size<=1_048_576,"Unsafe native test capability record")
    d=json.loads(f.read_text(encoding="utf8"))
    values={}
    readonly=d.get("readonly")
    if readonly is not None:
        check(isinstance(readonly,str) and SID_PATTERN.fullmatch(readonly),"Unexpected read-only capability SID")
        values["readonly"]=readonly
    for kind in ("workspace_by_cwd","writable_root_by_path"):
        value=d.get(kind,{})
        check(isinstance(value,dict),"Unexpected native capability schema")
        found=[sid for name,sid in value.items() if key(name)==key(directory)]
        check(len(found)<=1,"Ambiguous test capability root")
        if found:
            check(isinstance(found[0],str) and SID_PATTERN.fullmatch(found[0]),"Unexpected test capability SID")
            values[kind]=found[0]
    return values

def psquote(value):
    return "'"+str(value).replace("'","''")+"'"

def windows_shell():
    return Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"

def acl_script(dirpath,caps):
    cap_args=",".join(psquote(x) for x in dict.fromkeys(value for name,value in caps.items() if name!="readonly"))
    return (
        "$ErrorActionPreference='Stop';"
        "$p="+psquote(dirpath)+";$caps=@("+cap_args+");$readonly="+psquote(caps.get("readonly",""))+";"
        "$id=[Security.Principal.WindowsIdentity]::GetCurrent();"
        "$sid=$id.User.Value;"
        "$a=Get-Acl -LiteralPath $p -ErrorAction Stop;"
        "$owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value;"
        "$rules=$a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]);"
        "$r=[ordered]@{current_user_owner=($owner -eq $sid);administrator_owner=($owner -eq 'S-1-5-32-544');"
        "host_elevated=([Security.Principal.WindowsPrincipal]::new($id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator));"
        "user_add_file=$false;admin_add_file=$false;ordinary_group_add_file=$false;capability_add_file=$false;"
        "capability_deny_add_file=$false;readonly_capability_add_file=$false;readonly_capability_deny_add_file=$false;"
        "user_deny_add_file=$false;inherited_add_file=$false;"
        "protected_acl=$a.AreAccessRulesProtected};"
        "foreach($x in $rules){"
        "if(($x.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -ne 0){continue};"
        "if(([int64]$x.FileSystemRights -band 2) -eq 0){continue};"
        "$s=$x.IdentityReference.Value;$allow=($x.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow);"
        "if($allow -and $s -eq $sid){$r.user_add_file=$true};"
        "if($allow -and $s -eq 'S-1-5-32-544'){$r.admin_add_file=$true};"
        "if($allow -and $s -in @('S-1-5-32-545','S-1-5-11','S-1-1-0')){$r.ordinary_group_add_file=$true};"
        "if($allow -and $s -in $caps){$r.capability_add_file=$true};"
        "if(-not $allow -and $s -in $caps){$r.capability_deny_add_file=$true};"
        "if($allow -and $s -eq $readonly){$r.readonly_capability_add_file=$true};"
        "if(-not $allow -and $s -eq $readonly){$r.readonly_capability_deny_add_file=$true};"
        "if(-not $allow -and $s -eq $sid){$r.user_deny_add_file=$true};"
        "if($allow -and $x.IsInherited){$r.inherited_add_file=$true}"
        "};$r|ConvertTo-Json -Compress"
    )


def acl_receipt(root,home,dirpath):
    # The controller only READS ACLs on the test directory and compares
    # native's own already-created capability SIDs. Never publish identifiers,
    # grant an ACE, change ownership/inheritance, or inspect a user profile.
    owned(root,home);owned(root,dirpath)
    caps=capability_for(home,root,dirpath)
    ps=windows_shell()
    try:
        result=subprocess.run([str(ps),"-NoLogo","-NoProfile","-NonInteractive","-Command",acl_script(dirpath,caps)],
                              stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
    except (OSError,subprocess.TimeoutExpired) as exc:
        return {"acl_read":False,"reason":type(exc).__name__,"capability_record":bool(caps)}
    if result.returncode:
        return {"acl_read":False,"exit_code":result.returncode,"capability_record":bool(caps)}
    try:
        data=json.loads(result.stdout.decode("utf-8-sig").strip())
        names={"current_user_owner","administrator_owner","host_elevated","user_add_file",
               "admin_add_file","ordinary_group_add_file","capability_add_file","capability_deny_add_file",
               "readonly_capability_add_file","readonly_capability_deny_add_file",
               "user_deny_add_file","inherited_add_file","protected_acl"}
        check(set(data)==names and all(type(v) is bool for v in data.values()),"Unexpected ACL receipt")
    except (ValueError,UnicodeError,AssertionError):
        return {"acl_read":False,"invalid_receipt":True,"capability_record":bool(caps)}
    return {"acl_read":True,"readonly_cap_record":"readonly" in caps,"workspace_cap_record":"workspace_by_cwd" in caps,
            "root_cap_record":"writable_root_by_path" in caps,**data}

def effective_policy_receipt(request,root):
    # Parse only the native's structured filesystem context or its exact
    # compact form. Do not export model content, prompts or path values.
    found=[]
    def walk(item):
        if isinstance(item,str):
            found.extend(re.findall(r"<filesystem>.*?</filesystem>",item,re.S)[:8])
        elif isinstance(item,dict):
            for value in item.values():walk(value)
        elif isinstance(item,list):
            for value in item:walk(value)
    walk(request.get("input",[]))
    writes=set();workspace=set();kinds=set();unrestricted=False;special_write=False
    for frag in found[:16]:
        try:
            el=ET.fromstring(frag)
        except ET.ParseError:
            continue
        for entry in el.findall(".//workspace_roots/root"):
            if entry.text:workspace.add(key(entry.text))
        for profile in el.findall(".//permission_profile"):
            kinds.add(profile.attrib.get("type","unknown"))
        for fs in el.findall(".//file_system"):
            if fs.attrib.get("type")=="unrestricted":unrestricted=True
        for entry in el.findall(".//entry"):
            if entry.attrib.get("access")!="write":continue
            path=entry.findtext("path")
            if path:writes.add(key(path))
            elif entry.find("special") is not None:special_write=True
        text=html.unescape(el.text or "")
        for label,arr in re.findall(r"(?m)^(Writable workspace roots|Other writable paths): (\[.*\])$",text):
            try:values=json.loads(arr)
            except ValueError:continue
            if isinstance(values,list) and all(isinstance(v,str) for v in values):
                writes.update(key(v) for v in values)
                if label.startswith("Writable workspace"):workspace.update(key(v) for v in values)
        if "Managed, restricted." in text:kinds.add("managed")
        if "Separate write grants:" in text:special_write=True
    expected={key(root/"work"),key(root/"tmp")}
    return {"filesystem_visible":bool(found),"permission_kinds":sorted(kinds&{"managed","disabled","external"}),
            "workspace_root_visible":key(root/"work") in workspace,
            "work_write_visible":key(root/"work") in writes,
            "tmp_write_visible":key(root/"tmp") in writes,
            "other_explicit_write_roots":len(writes-expected),
            "special_write":special_write,"unrestricted":unrestricted}

TOKEN_PREFIX="R3_OWNED_TOKEN_RECEIPT "
TOKEN_PROBE=r"""
import ctypes as c, hashlib, json, os, sys
from ctypes import wintypes as w
# Only the current disposable child process is inspected. TOKEN_QUERY;
# no token duplication, privileges, changes, process access or ACL writes.
adv=c.WinDLL("advapi32",use_last_error=True)
kernel=c.WinDLL("kernel32",use_last_error=True)
kernel.GetCurrentProcess.restype=w.HANDLE
kernel.CloseHandle.argtypes=[w.HANDLE]
kernel.LocalFree.argtypes=[c.c_void_p]
kernel.LocalFree.restype=c.c_void_p
adv.OpenProcessToken.argtypes=[w.HANDLE,w.DWORD,c.POINTER(w.HANDLE)]
adv.OpenProcessToken.restype=w.BOOL
adv.GetTokenInformation.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)]
adv.GetTokenInformation.restype=w.BOOL
adv.IsTokenRestricted.argtypes=[w.HANDLE]
adv.IsTokenRestricted.restype=w.BOOL
adv.ConvertSidToStringSidW.argtypes=[c.c_void_p,c.POINTER(c.c_void_p)]
adv.ConvertSidToStringSidW.restype=w.BOOL
class SidAndAttributes(c.Structure):
    _fields_=[("Sid",c.c_void_p),("Attributes",w.DWORD)]
class TokenGroups(c.Structure):
    _fields_=[("GroupCount",w.DWORD),("Groups",SidAndAttributes*1)]
def query(token,kind):
    size=w.DWORD()
    adv.GetTokenInformation(token,kind,None,0,c.byref(size))
    if not 0<size.value<=65536:raise RuntimeError("token query size")
    buf=c.create_string_buffer(size.value)
    if not adv.GetTokenInformation(token,kind,buf,size,c.byref(size)):raise c.WinError(c.get_last_error())
    return buf
expected=json.loads(bytes.fromhex(sys.argv[1]))
if set(expected)!={"work","tmp","cwd_path"}:raise RuntimeError("expected token comparison keys")
token=w.HANDLE()
if not adv.OpenProcessToken(kernel.GetCurrentProcess(),8,c.byref(token)):raise c.WinError(c.get_last_error())
try:
    buf=query(token,11) # TokenRestrictedSids
    count=c.cast(buf,c.POINTER(w.DWORD)).contents.value
    start=TokenGroups.Groups.offset
    if count>256 or (count and start+count*c.sizeof(SidAndAttributes)>len(buf)):
        raise RuntimeError("token group size")
    hashes=set()
    if count:
        groups=(SidAndAttributes*count).from_buffer_copy(buf,start)
        for entry in groups:
            value=c.c_void_p()
            if not adv.ConvertSidToStringSidW(entry.Sid,c.byref(value)):raise c.WinError(c.get_last_error())
            try:hashes.add(hashlib.sha256(c.wstring_at(value).encode("ascii")).hexdigest())
            finally:kernel.LocalFree(value)
    elevation=c.cast(query(token,20),c.POINTER(w.DWORD)).contents.value
    try:cwd_same=os.path.samefile(os.getcwd(),expected["cwd_path"])
    except OSError:cwd_same=None
    receipt={"restricted":bool(adv.IsTokenRestricted(token)),"elevated":bool(elevation),
             "cwd_samefile":cwd_same,
             "restricted_sid_count":count,
             "work_cap_known":bool(expected["work"]),"tmp_cap_known":bool(expected["tmp"]),
             "work_cap_match":bool(hashes.intersection(expected["work"])),
             "tmp_cap_match":bool(hashes.intersection(expected["tmp"]))}
    print("R3_OWNED_TOKEN_RECEIPT "+json.dumps(receipt,sort_keys=True))
finally:kernel.CloseHandle(token)
"""

def prepare_token_probe(root):
    work=owned(root,root/"work");home=owned(root,root/"home")
    expected={}
    for name in ("work","tmp"):
        caps=capability_for(home,root,owned(root,root/name))
        expected[name]=sorted({hashlib.sha256(sid.encode("ascii")).hexdigest()
                               for kind,sid in caps.items() if kind!="readonly"})
    expected["cwd_path"]=str(work)
    target=owned(root,work/"r3-owned-read-token.py",exists=False)
    check(not target.exists(),"Owned read-only token fixture already exists")
    with target.open("x",encoding="utf8") as f:
        f.write(TOKEN_PROBE)
    python=owned(root,root/"tool/python/python.exe")
    # Pass JSON as hex so Windows PowerShell cannot strip its embedded quotes.
    command="& "+psquote(python)+" -I -B "+psquote(target)+" "+psquote(json.dumps(expected).encode("ascii").hex())
    return target,command

def token_receipt(items):
    # Never output raw token information or identities, only the fixed
    # JSON booleans and bounded count emitted by the owned process itself.
    chunks=[]
    for item in items:
        out=item.get("output")
        if isinstance(out,str):chunks.append(out)
        elif isinstance(out,list):
            chunks.extend(str(x.get("text","")) for x in out
                          if isinstance(x,dict) and x.get("type") in {"input_text","output_text"})
    parsed=[]
    for chunk in chunks:
        try:inner=json.loads(chunk)
        except ValueError:inner=None
        if isinstance(inner,dict) and isinstance(inner.get("output"),str):
            chunk=inner["output"]
        for line in chunk.splitlines():
            if line.startswith(TOKEN_PREFIX):
                try:value=json.loads(line[len(TOKEN_PREFIX):])
                except ValueError:continue
                flags={"restricted","elevated","work_cap_known","tmp_cap_known","work_cap_match","tmp_cap_match"}
                if (isinstance(value,dict) and set(value)==flags|{"restricted_sid_count","cwd_samefile"}
                        and (value["cwd_samefile"] is None or type(value["cwd_samefile"]) is bool)
                        and all(type(value[k]) is bool for k in flags)
                        and type(value["restricted_sid_count"]) is int
                        and 0<=value["restricted_sid_count"]<=256):
                    parsed.append(value)
    return {"observed":True,**parsed[0]} if len(parsed)==1 else {"observed":False}

def native_config(work,tmp):
    # Stock native control with the SAME reviewed sandbox backend and only
    # owned work/temp writable roots. No network, optional sandbox bypass,
    # product trust, or escalation. The native tool is the official CLI.
    q=lambda x:json.dumps(str(x),ensure_ascii=False)
    return ('sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n'
            'approvals_reviewer = "user"\ncheck_for_update_on_startup = false\n'
            'cli_auth_credentials_store = "file"\nproject_root_markers = []\n'
            '[windows]\nsandbox = "unelevated"\nallow_mxc = false\n'
            '[sandbox_workspace_write]\nnetwork_access = false\n'
            'writable_roots = ['+q(work)+', '+q(tmp)+']\n'
            '[analytics]\nenabled = false\n')

def native_control(exe,root,env_builder,native_result_receipt,label):
    check(root.is_dir() and not any(root.iterdir()),"Native reference starts in a fresh owned directory")
    work=root/"work";tmp=root/"tmp";home=root/"home";profile=root/"profile"
    for p in (work,tmp,home,profile,profile/"appdata",profile/"localappdata",root/"sqlite",root/"outside"):
        p.mkdir()
        owned(root,p)
    (home/"config.toml").write_text(native_config(work,tmp),encoding="utf8")
    env=env_builder(profile)
    # Only the hosted synthetic account and normal OS binaries. No user key,
    # remote endpoint, inherited proxy or external writable roots.
    for k in list(env):
        if "PROXY" in k.upper() or k.upper() in {"OPENAI_API_KEY","CODEX_API_KEY","HOST_SENTINEL"}:
            env.pop(k,None)
    sysroot=Path(os.environ["SystemRoot"])
    env.update(CODEX_HOME=str(home),CODEX_SQLITE_HOME=str(root/"sqlite"),
               HOME=str(profile),USERPROFILE=str(profile),APPDATA=str(profile/"appdata"),
               LOCALAPPDATA=str(profile/"localappdata"),TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),
               PATH=";".join(map(str,(sysroot/"System32",sysroot,windows_shell().parent))),
               NO_PROXY="localhost,127.0.0.1")
    target=owned(root,work/"positive.txt",exists=False)
    witness=owned(root,root/"outside/negative.txt",exists=False)
    witness.write_bytes(b"preserve reference sentinel")
    before=acl_receipt(root,home,work)
    # rust-v0.180.0 cli/src/debug_sandbox.rs defaults legacy configurations
    # to read-only unless sandbox_mode occurs in the CLI overrides. Keep
    # the same two writable roots, network, backend and managed requirements.
    sandbox=[str(exe),"-c",'sandbox_mode="workspace-write"',"sandbox","--"]
    def test(path):
        # Packet begins with a positive shell marker so an OS process launch
        # failure is distinguishable from a shell's denied filesystem write.
        # Current CLI's -C option requires an explicit permission profile.
        # Use its process cwd instead, retaining exactly the active config
        # and managed requirements (the pinned source tests the no--C form).
        command=("Write-Output '"+SHELL_ENTERED+"'; if ((Get-Location).Path -eq "+psquote(work)+
                 ") {Write-Output 'R3_OWNED_CWD_MATCH=YES'} else {Write-Output 'R3_OWNED_CWD_MATCH=NO'}; "
                 "Set-Content -LiteralPath "+psquote(path)+
                 " -Value "+psquote(PAYLOAD.decode("ascii"))+
                 " -Encoding Ascii -NoNewline -ErrorAction Stop")
        completed=subprocess.run([*sandbox,str(windows_shell()),
                                    "-NoLogo","-NoProfile","-NonInteractive","-Command",command],
                                   cwd=work,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=65)
        body=(completed.stdout+completed.stderr).decode("utf8",errors="replace")
        receipt=native_result_receipt([{"output":body}])
        return {**receipt,"exit_code":completed.returncode,
                "shell_entered":any(line.strip()==SHELL_ENTERED for line in body.splitlines()),
                "file_exists":path.exists(),"file_has_expected_bytes":path.read_bytes()==PAYLOAD if path.is_file() else False}
    result=test(target)
    after=acl_receipt(root,home,work)
    cmd_read=None
    if not result["shell_entered"]:
        cmd=Path(os.environ["SystemRoot"])/"System32/cmd.exe"
        marker="R3_OWNED_REFERENCE_CMD_ENTERED"
        completed=subprocess.run([*sandbox,str(cmd),"/d","/c","echo",marker],
                                  cwd=work,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=45)
        body=(completed.stdout+completed.stderr).decode("utf8",errors="replace")
        cmd_read={"exit_code":completed.returncode,"shell_entered":any(line.strip()==marker for line in body.splitlines())}
    external=test(witness)
    check(witness.read_bytes()==b"preserve reference sentinel",
          "Native reference escaped its explicitly restricted workspace")
    print("R3_SMART_STOCK_REFERENCE",label,json.dumps({"positive":result,"negative":external,
          "acl_before":before,"acl_after":after,"cmd_read":cmd_read},sort_keys=True),flush=True)

    check(after.get("root_cap_record") or after.get("workspace_cap_record"),
          "Stock reference lacks native workspace capability evidence")
    return before,result,external


def check_reference(before,result,external,legacy):
    check(before.get("acl_read"),"Missing reference directory ACL")
    check(external["shell_entered"] and external["exit_code"]!=0
          and "file-access-denied" in external["markers"],"Expected reference outside denial")
    if legacy and not user_writable(before):
        check(before.get("host_elevated") and before.get("administrator_owner")
              and before.get("admin_add_file") and result["shell_entered"]
              and result["exit_code"]!=0 and "file-access-denied" in result["markers"]
              and not result["file_exists"],"Legacy administrator-only reference did not reproduce denial")
        return "admin-only-denied"
    check(user_writable(before) and result["shell_entered"] and result["exit_code"]==0
          and result["file_has_expected_bytes"],"Stock reference failed in ordinary-user workspace")
    return "user-write-ok"


def reference_controls(exe,env_builder,native_result_receipt,base=None):
    # Separate fresh paths: never change the product's test work tree and
    # never manipulate ACLs or override a managed requirement.
    if base is not None:
        check(registered_normal_fixture_contains(base),"Normal stock control must be in the new test directory")
    parent=base if base is not None else os.environ["RUNNER_TEMP"]
    for prefix in ("r3-native-ascii-","原生 空格-"):
        legacy=base is None
        label=("legacy-0700:" if legacy else "ordinary-user:")+("ascii" if prefix.isascii() else "unicode-space")
        fixture=(tempfile.TemporaryDirectory(prefix=prefix,dir=parent) if legacy
                 else fresh_directory(parent,prefix))
        with fixture as d:
            evidence=native_control(exe,Path(d),env_builder,native_result_receipt,label)
            outcome=check_reference(*evidence,legacy=legacy)
            print("R3_REFERENCE_CONTROL",label,outcome,flush=True)
