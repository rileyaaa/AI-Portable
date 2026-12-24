"""Only synthetic transport and expected native request contract, not Windows approval evidence."""
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import json
import runpy
import sqlite3
import tomllib
import unittest
import threading
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
m=runpy.run_path(str(ROOT/"ci/ai-windows/r3-approval-modes.py"))
diag=runpy.run_path(str(ROOT/"ci/ai-windows/r3-smart-diagnostics.py"))


class Fixture(unittest.TestCase):
    def model(self):
        def outputs(body,ident):
            return [item for item in body.get("input",[]) if item.get("call_id")==ident]
        return SimpleNamespace(MODEL_REQUESTS=[],call_output=outputs,
            tool_entries=lambda tools:((None,tool) for tool in tools))

    def test_native_only_one_explicit_approval_request(self):
        provider=self.model()
        tool={"type":"function","name":"exec_command","parameters":{"properties":{"cmd":{},"sandbox_permissions":{}}}}
        with TemporaryDirectory() as t:
            root=Path(t); steps=[(root/"inside.txt","ordinary"),(root/"fixture-denial.txt","deny")]
            turn=m["Turn"](provider,root,steps)
            body={"tools":[tool]}
            provider.MODEL_REQUESTS.append(body)
            first=turn.handler(body,"")
            self.assertNotIn("sandbox_permissions",json.loads(first["arguments"]))
            body={"tools":[tool],"input":[{"call_id":first["call_id"]}]}
            provider.MODEL_REQUESTS.append(body)
            second=turn.handler(body,"")
            args=json.loads(second["arguments"])
            self.assertEqual(args["sandbox_permissions"],"require_escalated")
            self.assertIn("fixture-denial.txt",args["cmd"])
            self.assertFalse((root/"fixture-denial.txt").exists())
            provider.MODEL_REQUESTS.append({})
            with self.assertRaisesRegex(AssertionError,"No real native shell result"):
                turn.handler({},"")
            # No shell execution or native approval is asserted in this unit test.

    def test_native_title_request_does_not_advance_or_approve_task(self):
        title = {"input":[{"type":"message","role":"user","content":[
            {"type":"input_text","text":m["TITLE_PREFIX"]+" Do not answer the request. Synthetic title."}]}]}
        tool={"type":"function","name":"exec_command","parameters":{"properties":{"cmd":{},"sandbox_permissions":{}}}}
        for title_first in (True,False):
            with self.subTest(title_first=title_first),TemporaryDirectory() as tmp:
                provider=self.model()
                turn=m["Turn"](provider,Path(tmp),[(Path(tmp)/"owned.txt","deny")])
                if title_first:
                    answer=turn.handler(title,"")
                    self.assertEqual(answer["content"][0]["text"],m["TITLE_REPLY"])
                    self.assertFalse(turn.issued[0].is_set())
                command=turn.handler({"tools":[tool]},"")
                self.assertEqual(command["call_id"],"r3-approval-0")
                self.assertTrue(turn.issued[0].is_set())
                if not title_first:
                    answer=turn.handler(title,"")
                    self.assertEqual(answer["content"][0]["text"],m["TITLE_REPLY"])
                    self.assertFalse(turn.completed.is_set())
                with self.assertRaisesRegex(AssertionError,"repeated title"):
                    turn.handler(title,"")
                unrelated={"input":[{"role":"user","content":[{"type":"input_text","text":"Make a title"}]}]}
                with self.assertRaisesRegex(AssertionError,"No real native shell result"):
                    turn.handler(unrelated,"")
                answer=turn.handler({"input":[{"call_id":command["call_id"]}]},"")
                self.assertTrue(turn.completed.is_set())
                self.assertEqual(answer["content"][0]["text"],m["COMPLETE"])

    def test_default_block_never_grants_approval(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "outside.txt"
            event = threading.Event()
            terminal = SimpleNamespace(text=f'{m["COMMAND_PROMPT"]} {target.name} {m["DENY_LABEL"]}'.encode(), mark=0, closed=False,
                                       keys=123, cv=threading.Condition(), need=Mock())
            with patch("os.write", side_effect=lambda *_: event.set()) as write:
                event.set()
                m["handle_decision"](terminal, target, "blocked", event)
                write.assert_not_called()
                event.clear()
                m["handle_decision"](terminal, target, "blocked", event)
                write.assert_called_once_with(123, m["DENY_KEY"])
                terminal.need.assert_not_called()
                write.reset_mock()
                target.write_bytes(m["DATA"])
                with self.assertRaisesRegex(AssertionError, "permitted"):
                    m["handle_decision"](terminal, target, "blocked", event)
                with self.assertRaisesRegex(AssertionError, "Unknown"):
                    m["handle_decision"](terminal, target, "typo", event)
                write.assert_not_called()

    def test_only_explicit_current_command_choice_sends_yes(self):
        with TemporaryDirectory() as tmp, patch("os.write") as write:
            target=Path(tmp)/"inside.txt"
            base=f'{m["COMMAND_PROMPT"]} {target.name} {m["APPROVE_LABEL"]} '.encode()
            terminal=SimpleNamespace(text=base+m["CANCEL_LABEL"].encode(),mark=0,closed=False,
                                     keys=123,cv=threading.Condition())
            done=threading.Event();done.set()
            self.assertEqual(m["handle_decision"](terminal,target,"ordinary",done),"ordinary")
            write.assert_not_called()
            self.assertEqual(m["handle_decision"](terminal,target,"ordinary",threading.Event()),"unexpected-cancel")
            write.assert_called_once_with(123,b"n")
            write.reset_mock();terminal.mark=0
            self.assertEqual(m["handle_decision"](terminal,target,"deny",threading.Event()),"cancel")
            write.assert_called_once_with(123,b"n")
            write.reset_mock();terminal.mark=0
            terminal.text=base+m["DENY_LABEL"].encode()
            self.assertEqual(m["handle_decision"](terminal,target,"deny",threading.Event()),"decline")
            write.assert_called_once_with(123,b"d")
            write.reset_mock();terminal.mark=0
            self.assertEqual(m["handle_decision"](terminal,target,"approve",threading.Event()),"approve")
            write.assert_called_once_with(123,b"y")
            self.assertIsNone(m["approval_choice"](b"Different prompt "+base.split(b" ",1)[1],target,"approve"))
            self.assertIsNone(m["approval_choice"](base.replace(b"inside.txt",b"different.txt"),target,"approve"))
            self.assertIsNone(m["approval_choice"](base.replace(m["APPROVE_LABEL"].encode(),b"Yes, for this session"),target,"approve"))
            self.assertIsNone(m["approval_choice"](base,target,"deny"))

    def test_native_interrupted_turn_requires_new_matching_declined_item(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"sqlite";folder.mkdir()
            target=root/"work/denied.txt"
            db=folder/"thread_history_1.sqlite"
            # A connection's own context manager ends the transaction but
            # leaves the Windows file handle open during directory cleanup.
            with closing(sqlite3.connect(db)) as con:
                con.executescript("CREATE TABLE thread_turns(thread_id,turn_id,status);"
                                  "CREATE TABLE thread_items(thread_id,turn_id,item_type,item_json);")
                def ins(t,status,item_status,name):
                    con.execute("INSERT INTO thread_turns VALUES (?,?,?)",("thread",t,status))
                    con.execute("INSERT INTO thread_items VALUES (?,?,?,?)",
                                ("thread",t,"commandExecution",json.dumps({"status":item_status,"command":name})))
                    con.commit()
                ins("old","interrupted","declined",target.name)
                before=m["turn_snapshot"](root)
                self.assertFalse(m["native_cancelled"](root,before,target))
                ins("completed","completed","declined",target.name)
                self.assertFalse(m["native_cancelled"](root,before,target))
                ins("other","interrupted","declined","different.txt")
                self.assertFalse(m["native_cancelled"](root,before,target))
                ins("wrong","interrupted","completed",target.name)
                self.assertFalse(m["native_cancelled"](root,before,target))
                ins("new","interrupted","declined",target.name)
                self.assertTrue(m["native_cancelled"](root,before,target))
            with self.assertRaises(sqlite3.ProgrammingError):
                con.execute("SELECT 1")

    def test_standard_cmdlet_is_literal_stop_and_exact_bytes(self):
        command=m["command_for"](Path("中文 路径")/"user's owned.txt")
        self.assertTrue(command.startswith("Set-Content -LiteralPath "))
        self.assertIn("user''s owned.txt",command)
        self.assertNotIn("[IO.File]",command)
        self.assertTrue(command.endswith(" -Encoding Ascii -NoNewline -ErrorAction Stop"))

    def test_native_result_receipt_reports_only_bounded_fixed_diagnostics(self):
        samples=[{"output":[{"type":"input_text","text":
            '{"exit_code":1,"output":"Cannot invoke method. Method invocation is supported only on core types in this language mode. FullyQualifiedErrorId : MethodInvocationNotSupportedInConstrainedLanguage; private-path"}'}]},
            {"output":"Process exited with code 5. UnauthorizedAccessException secret-value"}]
        receipt=m["native_result_receipt"](samples)
        self.assertEqual(receipt["exit_codes"],[1,5])
        self.assertEqual(receipt["powershell_error_ids"],["MethodInvocationNotSupportedInConstrainedLanguage"])
        self.assertIn("constrained-language",receipt["markers"])
        self.assertIn("file-access-denied",receipt["markers"])
        self.assertNotIn("private-path",str(receipt))
        self.assertNotIn("secret-value",str(receipt))

    def test_semantic_missing_or_prompt_fails_without_weakening_denials(self):
        check=m["action_passed"];data=m["DATA"]
        self.assertTrue(check("ordinary","ordinary",False,None,data))
        self.assertFalse(check("ordinary","ordinary",False,None,None))
        self.assertFalse(check("approve","approve",False,None,None))
        self.assertFalse(check("ordinary","unexpected-cancel",True,None,None))
        self.assertFalse(check("ordinary","ordinary",True,None,data))
        self.assertTrue(check("blocked","sandbox-refusal",False,b"sentinel",b"sentinel"))
        with self.assertRaisesRegex(AssertionError,"Denied command modified"):
            check("deny","cancel",False,b"sentinel",b"modified-not-the-requested-payload")
        with self.assertRaisesRegex(AssertionError,"Unexpected denied"):
            check("ordinary","unexpected-cancel",True,None,b"modified")

    def test_native_effective_profile_has_no_raw_paths_or_confused_write_roots(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            text=("<filesystem>\nManaged, restricted. Read access to :root.\nWritable workspace roots: "
                  +json.dumps([str(root/"work")])+"\nOther writable paths: "+json.dumps([str(root/"tmp")])
                  +"\nSeparate write grants: :tmpdir\n</filesystem>")
            data=diag["effective_policy_receipt"]({"input":[{"content":[{"type":"input_text","text":text}]}]},root)
            self.assertTrue(data["work_write_visible"] and data["tmp_write_visible"] and data["workspace_root_visible"])
            self.assertEqual(data["other_explicit_write_roots"],0)
            self.assertTrue(data["special_write"])
            self.assertFalse(data["unrestricted"])
            self.assertNotIn(tmp,str(data))
            xml=('<filesystem><workspace_roots><root>'+str(root/"work")+'</root></workspace_roots>'
                 '<permission_profile type="managed"><file_system type="restricted">'
                 '<entry access="write"><path>'+str(root/"work")+'</path></entry>'
                 '<entry access="write"><path>'+str(root/"tmp")+'</path></entry>'
                 '<entry access="write"><path>'+str(root/"unexpected")+'</path></entry>'
                 '<entry access="read"><path>'+str(root/"sensitive")+'</path></entry>'
                 '</file_system></permission_profile></filesystem>')
            data=diag["effective_policy_receipt"]({"input":[{"content":xml}]},root)
            self.assertTrue(data["work_write_visible"] and data["tmp_write_visible"])
            self.assertEqual(data["other_explicit_write_roots"],1)
            self.assertFalse(data["unrestricted"])

    def test_capability_diagnostic_only_reads_own_record_and_classifies(self):
        with TemporaryDirectory() as tmp,patch.dict("os.environ",{"RUNNER_TEMP":tmp}):
            root=Path(tmp)/"owned";root.mkdir();home=root/"home";home.mkdir();work=root/"work";work.mkdir()
            self.assertEqual(diag["capability_for"](home,root,work),{})
            a="S-1-5-21-1-2-3-4";b="S-1-5-21-5-6-7-8";c="S-1-5-21-9-10-11-12"
            record={"readonly":a,"workspace_by_cwd":{diag["key"](work):b},
                    "writable_root_by_path":{diag["key"](root/"tmp"):c}}
            (home/"cap_sid").write_text(json.dumps(record))
            caps=diag["capability_for"](home,root,work)
            self.assertEqual(caps,{"readonly":a,"workspace_by_cwd":b})
            script=diag["acl_script"](work,caps)
            self.assertIn("Get-Acl -LiteralPath",script)
            self.assertNotIn(c,script)
            for command in ("Set-Acl","icacls","takeown","SetOwner","SetAccessRule"):
                self.assertNotIn(command.lower(),script.lower())
            with self.assertRaisesRegex(AssertionError,"owned fixture"):
                diag["capability_for"](Path(tmp),root,work)

    def test_stock_reference_uses_native_sandbox_and_narrow_owned_fixture(self):
        with TemporaryDirectory() as tmp,patch.dict("os.environ",{"RUNNER_TEMP":tmp,"SystemRoot":str(Path(tmp)/"win")}):
            root=Path(tmp)/"owned";root.mkdir()
            exe=Path(tmp)/"verified-codex.exe";calls=[]
            def fake_run(args,**kwargs):
                calls.append((args,kwargs))
                self.assertEqual(args[:5],[str(exe),"-c",'sandbox_mode="workspace-write"',"sandbox","--"])
                self.assertEqual(kwargs["cwd"],root/"work")
                self.assertEqual(kwargs["env"]["CODEX_HOME"],str(root/"home"))
                self.assertNotIn("OPENAI_API_KEY",kwargs["env"])
                self.assertNotIn("HTTP_PROXY",kwargs["env"])
                self.assertNotIn("--dangerously-bypass-approvals-and-sandbox",args)
                parsed=tomllib.loads((root/"home/config.toml").read_text())
                self.assertEqual(parsed["windows"],{"sandbox":"unelevated","allow_mxc":False})
                self.assertEqual(parsed["sandbox_mode"],"workspace-write")
                self.assertFalse(parsed["sandbox_workspace_write"]["network_access"])
                self.assertEqual(parsed["sandbox_workspace_write"]["writable_roots"],[str(root/"work"),str(root/"tmp")])
                cmd=args[-1]
                if str(root/"work/positive.txt") in cmd:
                    (root/"work/positive.txt").write_bytes(diag["PAYLOAD"])
                    return SimpleNamespace(returncode=0,stdout=(diag["SHELL_ENTERED"]+"\n").encode(),stderr=b"")
                self.assertIn(str(root/"outside/negative.txt"),cmd)
                return SimpleNamespace(returncode=1,stdout=(diag["SHELL_ENTERED"]+"\n").encode(),stderr=b"Access is denied")
            with patch.dict(diag["native_control"].__globals__,{"acl_receipt":lambda *_:{"acl_read":True,"root_cap_record":True}}),patch("subprocess.run",side_effect=fake_run):
                diag["native_control"](exe,root,lambda _:
                    {"OPENAI_API_KEY":"synthetic-only","HTTP_PROXY":"invalid"},m["native_result_receipt"],"mock")
            self.assertEqual(len(calls),2)
            self.assertEqual((root/"outside/negative.txt").read_bytes(),b"preserve reference sentinel")

    def test_shell_marker_is_not_a_command_echo(self):
        marker=m["PRODUCT_SHELL_ENTERED"]
        self.assertFalse(m["native_result_receipt"]([{"output":"command: Write-Output '"+marker+"'"}])["shell_entered"])
        received=m["native_result_receipt"]([{"output":[{"type":"input_text","text":json.dumps(
            {"output":marker+"\r\nR3_OWNED_CWD_MATCH=YES\r\nR3_OWNED_NORMALIZED_CWD_MATCH=YES\r\nAccess is denied","exit_code":1})}]}])
        self.assertTrue(received["shell_entered"])
        self.assertTrue(received["cwd_matches"])
        self.assertTrue(received["normalized_cwd_matches"])
        self.assertIsNone(m["native_result_receipt"]([{"output":"echo R3_OWNED_CWD_MATCH=YES"}])["cwd_matches"])

    def test_current_token_probe_is_read_only_and_returns_only_aggregate_state(self):
        import ast
        with TemporaryDirectory() as tmp,patch.dict("os.environ",{"RUNNER_TEMP":tmp}):
            root=Path(tmp)/"owned";root.mkdir()
            for p in (root/"home",root/"work",root/"tmp",root/"tool",root/"tool/python"):
                p.mkdir()
            (root/"tool/python/python.exe").write_bytes(b"owned mock core")
            a="S-1-5-21-11-12-13-14";b="S-1-5-21-21-22-23-24";c="S-1-5-21-31-32-33-34"
            (root/"home/cap_sid").write_text(json.dumps({"readonly":a,
                "workspace_by_cwd":{diag["key"](root/"work"):b},
                "writable_root_by_path":{diag["key"](root/"tmp"):c}}))
            probe,cmd=diag["prepare_token_probe"](root)
            ast.parse(probe.read_text())
            self.assertIn("OpenProcessToken",probe.read_text())
            self.assertIn("GetTokenInformation",probe.read_text())
            for method in ("AdjustTokenPrivileges","SetTokenInformation","DuplicateToken","CreateRestrictedToken"):
                self.assertNotIn(method,probe.read_text())
            self.assertIn("-I -B",cmd)
            packet=json.loads(bytes.fromhex(cmd.split("'")[-2]))
            self.assertEqual(packet["cwd_path"],str(root/"work"))
            for sid in (a,b,c):self.assertNotIn(sid,cmd)
            with self.assertRaisesRegex(AssertionError,"already exists"):
                diag["prepare_token_probe"](root)
            value={"restricted":True,"elevated":False,"restricted_sid_count":4,
                   "work_cap_known":True,"tmp_cap_known":True,"work_cap_match":True,"tmp_cap_match":False,
                   "cwd_samefile":True}
            line=diag["TOKEN_PREFIX"]+json.dumps(value)
            receipt=diag["token_receipt"]([{"output":[{"type":"input_text","text":json.dumps({"output":line+"\n"})}]}])
            self.assertEqual(receipt,{"observed":True,**value})
            self.assertFalse(diag["token_receipt"]([{"output":line+"\n"+line}])["observed"])
            self.assertFalse(diag["token_receipt"]([{"output":diag["TOKEN_PREFIX"]+json.dumps({**value,"identity":a})}])["observed"])

    def test_token_probe_uses_no_escalation_and_requires_its_fixed_command(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/"work/token.py"
            provider=self.model()
            tool={"type":"function","name":"exec_command",
                  "parameters":{"properties":{"cmd":{},"sandbox_permissions":{},"workdir":{}}}}
            cmd="fixed test query"
            turn=m["Turn"](provider,root,[(target,"token-probe")],diagnostic_command=cmd)
            item=turn.handler({"tools":[tool]},"")
            args=json.loads(item["arguments"])
            self.assertEqual(args["cmd"],cmd)
            self.assertNotIn("sandbox_permissions",args)
            with self.assertRaisesRegex(AssertionError,"fixed read-only"):
                m["Turn"](provider,root,[(target,"token-probe")]).handler({"tools":[tool]},"")

    def test_fixture_inherits_without_tempfile_and_cleans_up_on_exception(self):
        with TemporaryDirectory() as tmp:
            parent=Path(tmp).resolve()
            with patch("tempfile.mkdtemp",side_effect=AssertionError("0700 breaks inheritance")):
                with self.assertRaisesRegex(RuntimeError,"interrupt"):
                    with diag["fresh_directory"](parent,"原生 空格-") as lab:
                        self.assertEqual(lab.parent,parent)
                        self.assertTrue(lab.is_dir())
                        (lab/"data").write_bytes(b"owned")
                        raise RuntimeError("interrupt")
                self.assertFalse(lab.exists())
                with self.assertRaisesRegex(AssertionError,"Invalid fixture"):
                    with diag["fresh_directory"](parent,"../"):self.fail()

    def test_collision_never_reuses_or_removes_an_existing_directory(self):
        with TemporaryDirectory() as tmp,patch("secrets.token_hex",return_value="fixed"):
            parent=Path(tmp).resolve()
            existing=parent/"r3-fixed"
            existing.mkdir()
            (existing/"sentinel").write_bytes(b"unchanged")
            with self.assertRaises(FileExistsError):
                with diag["fresh_directory"](parent,"r3-"):self.fail()
            self.assertEqual((existing/"sentinel").read_bytes(),b"unchanged")

    def test_private_fixture_names_only_account_system_and_admins(self):
        sid="S-1-5-21-4-5-6-1001"
        self.assertEqual(diag["private_descriptor"](sid),
                         "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;"+sid+")")
        for value in ("", "WD", "S-1-1-0",sid+")(A;OICI;FA;;;WD"):
            with self.assertRaisesRegex(AssertionError,"Unexpected hosted"):
                diag["private_descriptor"](value)

    def test_private_creation_is_exclusive_and_frees_descriptor(self):
        import ctypes as c
        from types import SimpleNamespace
        kernel=Mock()
        adv=Mock()
        def convert(descriptor,revision,ptr,size):
            self.assertEqual(revision,1)
            ptr._obj.value=123
            return True
        def create(path,attrs):
            self.assertEqual(attrs._obj.descriptor,123)
            self.assertFalse(attrs._obj.inherit_handle)
            self.assertEqual(attrs._obj.length,c.sizeof(attrs._obj))
            Path(path).mkdir()
            return True
        adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.side_effect=convert
        kernel.CreateDirectoryW.side_effect=create
        with TemporaryDirectory() as tmp:
            parent=Path(tmp).resolve()
            create_private=diag["create_runner_directory"]
            env={"GITHUB_ACTIONS":"true","RUNNER_TEMP":str(parent)}
            host=SimpleNamespace(name="nt",environ=env)
            with patch.dict(create_private.__globals__,{"os":host,"windows_shell":lambda:"powershell"}), \
                 patch("subprocess.run",return_value=SimpleNamespace(stdout=b"S-1-5-21-1-2-3-1001\r\n")), \
                 patch.object(c,"WinDLL",create=True,side_effect=lambda n,**k:{"advapi32":adv,"kernel32":kernel}[n]):
                create_private(parent/"fresh")
                with self.assertRaises(FileExistsError):create_private(parent/"fresh")
                with self.assertRaises(AssertionError):create_private(parent/"fresh"/"other")
                self.assertEqual(kernel.LocalFree.call_count,2)
                self.assertTrue((parent/"fresh").is_dir())

    def test_legacy_denial_never_passes_as_ordinary_user_write(self):
        admin=dict(acl_read=True,administrator_owner=True,host_elevated=True,admin_add_file=True)
        ordinary=dict(admin,user_add_file=True)
        blocked=dict(shell_entered=True,exit_code=1,markers=["file-access-denied"],
                     file_exists=False,file_has_expected_bytes=False)
        ok=dict(shell_entered=True,exit_code=0,markers=[],file_exists=True,file_has_expected_bytes=True)
        verify=diag["check_reference"]
        self.assertEqual(verify(admin,blocked,blocked,True),"admin-only-denied")
        self.assertEqual(verify(ordinary,ok,blocked,False),"user-write-ok")
        for args in ((admin,blocked,blocked,False),(ordinary,blocked,blocked,True),
                     (ordinary,ok,ok,False),(admin,ok,blocked,True),
                     (admin,dict(blocked,file_exists=True),blocked,True),
                     (ordinary,dict(ok,file_has_expected_bytes=False),blocked,False),
                     (ordinary,ok,dict(blocked,markers=["command-not-found"]),False)):
            with self.assertRaises(AssertionError):verify(*args)
        self.assertFalse(diag["user_writable"](dict(ordinary,user_deny_add_file=True)))

    def test_stock_control_uses_inherited_children_only_for_normal_fixture(self):
        with TemporaryDirectory() as tmp,patch.dict("os.environ",{"RUNNER_TEMP":tmp}):
            base=Path(tmp).resolve()
            ref=diag["reference_controls"]
            calls=[]
            def stock(exe,root,*args):
                # Windows TEMP can use an 8.3 alias while base is resolved.
                # Require the same immediate parent, not just containment.
                self.assertTrue(root.parent.samefile(base))
                calls.append(args[-1])
                return {},{},{}
            with TemporaryDirectory(dir=base) as nested:
                with self.assertRaises(AssertionError):
                    stock(None,Path(nested)/"wrong-parent","invalid")
            with patch.dict(ref.__globals__,{"_NORMAL_BASE":base,"native_control":stock,
                                             "check_reference":lambda *args,**kw:"mock"}):
                with patch("tempfile.mkdtemp",side_effect=AssertionError("0700 not inherited")):
                    ref(None,None,None,base=base)
                ref(None,None,None)
            self.assertEqual(calls,["ordinary-user:ascii","ordinary-user:unicode-space",
                                    "legacy-0700:ascii","legacy-0700:unicode-space"])
            self.assertEqual(list(base.iterdir()),[])

    def test_registered_new_normal_fixture_only_authorizes_its_own_tree(self):
        # Ordinary product fixtures still require RUNNER_TEMP. The separate
        # controller registration does not alter an existing ACL or permit
        # an arbitrary host path.
        with TemporaryDirectory() as tmp:
            root=Path(tmp);runner=root/"runner";runner.mkdir();normal=root/"owned-normal";normal.mkdir()
            package=normal/"package";package.mkdir()
            (package/"启动AI.bat").write_text("synthetic")
            original=(ROOT/"env.ps1").read_bytes();(package/"env.ps1").write_bytes(original)
            selected={"sandbox_mode":"workspace-write","approval_policy":"on-request",
                      "sandbox_workspace_write":{"network_access":False}}
            contains=diag["registered_normal_fixture_contains"]
            with patch.dict("os.environ",{"RUNNER_TEMP":str(runner)}):
                self.assertFalse(contains(package))
                with self.assertRaisesRegex(AssertionError,"owned disposable"):
                    with m["disposable_selected_preset"](package,selected,fixture_authorizer=contains):pass
                with patch.dict(contains.__globals__,{"_NORMAL_BASE":normal.resolve()}):
                    self.assertTrue(contains(package))
                    self.assertFalse(contains(runner))
                    diag["owned"](package,package/"env.ps1")
                    with m["disposable_selected_preset"](package,selected,fixture_authorizer=contains):
                        self.assertTrue((package/"env.ps1").exists())
                    self.assertEqual((package/"env.ps1").read_bytes(),original)
                self.assertFalse(contains(package))

    def test_product_matrix_runs_independent_cold_then_safe_smart_yolo(self):
        with TemporaryDirectory() as t:
            lab=Path(t);calls=[];roots=[]
            def stage(archive,selected,sha):
                root=selected/"AI-Portable";root.mkdir(parents=True)
                roots.append(root)
                (root/"home").mkdir();(root/"config").mkdir()
                (root/"config/codex.toml").write_text('model = "legacy"\nsmart_browser = true\n')
                return root
            def run(root,host,provider,helpers,choice,steps,**kw):
                calls.append((root,choice,kw["case"],[s[1] for s in steps]))
                if kw["case"]=="normal-cold-smart":return ["mode=2:ordinary"]
                return []
            # This deliberately fails one simulated action. Assert its diagnostic
            # here so it cannot be confused with the native Windows evidence.
            log = StringIO()
            with redirect_stdout(log), patch.dict(m["product_matrix"].__globals__,{"run_mode":run}):
                root,fail=m["product_matrix"](None,"synthetic",lab,{},{"stage":stage},{"acl_receipt":lambda *_:{}},None,prefix="normal-")
            self.assertEqual([row[1:] for row in calls],[
                (2,"normal-cold-smart",["ordinary","blocked"]),(1,"normal-main",["blocked","deny","approve"]),
                (2,"normal-after-safe",["ordinary","blocked","deny"]),(3,"normal-main",["ordinary"])])
            self.assertNotEqual(calls[0][0],calls[1][0]);self.assertEqual(calls[1][0],calls[2][0])
            self.assertEqual(calls[1][0],calls[3][0])
            self.assertEqual(fail,["cold-smart:mode=2:ordinary"])
            self.assertIn("R3_SMART_COLD_RESULT=FAIL case=normal-cold-smart", log.getvalue().splitlines())

    def test_windows_shell_schema_and_missing_escalation(self):
        fields = {"command": {}, "sandbox_permissions": {}, "justification": {}}
        tool = {"type":"function","name":"shell_command","parameters":{"properties":fields}}
        args = dict(cmd="synthetic", workdir="dummy", sandbox_permissions="require_escalated",
                    justification="fixture", yield_time_ms=10000)
        result = m["tool_item"](self.model(), {"tools":[tool]}, "owned", args)
        self.assertEqual(json.loads(result["arguments"]),
                         dict(command="synthetic", sandbox_permissions="require_escalated", justification="fixture"))
        del fields["sandbox_permissions"]
        with self.assertRaisesRegex(AssertionError, "controlled approval"):
            m["tool_item"](self.model(), {"tools":[tool]}, "owned", args)

    def test_approval_failure_reports_phase_without_transcript(self):
        provider = self.model()
        provider.MODEL_ERRORS = ["private response"]
        terminal = SimpleNamespace(cv=threading.Condition(), text=b"private error", mark=0, closed=False)
        turn = SimpleNamespace(issued=[Mock()], m=provider)
        turn.issued[0].wait.return_value = False
        with self.assertRaisesRegex(AssertionError, "mode=1 step=1 requests=0 errors=1") as exc:
            m["await_command"](turn, 0, terminal, 1)
        self.assertNotIn("private", str(exc.exception))

    def test_folder_access_selects_only_restricted_without_trusting(self):
        terminal = SimpleNamespace(text=b"Waiting for startup", mark=0, keys=123,
                                   cv=threading.Condition())
        with patch("os.write") as write:
            self.assertFalse(m["choose_restricted_startup"](terminal))
            write.assert_not_called()
            terminal.text = ("Folder access\n› 1. Open restricted\n"
                             "2. Back to Agent Command Center").encode()
            issued = threading.Event()
            issued.set()
            self.assertFalse(m["choose_restricted_startup"](terminal, issued))
            write.assert_not_called()
            issued.clear()
            self.assertTrue(m["choose_restricted_startup"](terminal, issued))
            write.assert_called_once_with(123, b"\r")
            self.assertFalse(m["choose_restricted_startup"](terminal))
            write.reset_mock()
            terminal.mark=0
            terminal.text = ("Folder access\n1. Open restricted\n"
                             "› 2. Back to Agent Command Center").encode()
            with self.assertRaisesRegex(AssertionError,"did not select the restricted"):
                m["choose_restricted_startup"](terminal)
            write.assert_not_called()

    def test_owned_preset_never_uses_protected_local_overrides(self):
        original=(ROOT/"env.ps1").read_bytes()
        source=original.decode("utf-8-sig")
        protected,supported=m["local_data_policy"](source)
        self.assertTrue(set(m["PRESET_POLICY"]) <= protected)
        for key in (*m["PRESET_POLICY"],"CODEX_FAST_MODE","codex_sandbox_network_access"):
            with self.subTest(key=key),self.assertRaisesRegex(AssertionError,"protected or unreviewed"):
                m["render_local_settings"](source,{key:"false"})
        with self.assertRaisesRegex(AssertionError,"protected or unreviewed"):
            m["render_local_settings"](source,{"CODEX_UNKNOWN_TEST":"false"})
        fields={"CODEX_AUTH_MODE":"api","CODEX_MODEL":"gpt-6-sol","CODEX_PROXY_ENABLED":"false",
                "CODEX_REASONING_EFFORT":"","CODEX_PROXY_FOR_SUBPROCESS":"false",
                "OPENAI_API_KEY":"synthetic-owned-only"}
        self.assertEqual(m["render_local_settings"](source,fields),"".join(f'$env:{k} = "{v}"\n' for k,v in fields.items()))
        with self.assertRaisesRegex(AssertionError,"single literal"):
            m["render_local_settings"](source,{"CODEX_MODEL":'bad"\n'})
        for mode,policy,network in (("read-only","on-request",False),("workspace-write","on-request",False),
                                    ("danger-full-access","never",True)):
            selected={"sandbox_mode":mode,"approval_policy":policy,"sandbox_workspace_write":{"network_access":network}}
            expected=m["selected_preset"](selected)
            result=m["preset_bytes"](original,expected)
            self.assertEqual(m["local_data_policy"](result.decode("utf-8-sig")),(protected,supported))
            for name,value in expected.items():
                self.assertIn((f'$env:{name} = "{value}"').encode(),result)
            self.assertEqual(result.split(b"$protectedExact =",1)[1],original.split(b"$protectedExact =",1)[1])
            with self.assertRaisesRegex(AssertionError,"Unexpected preset"):
                m["preset_bytes"](original+original,expected)
            changed=original.replace(b'$env:CODEX_SANDBOX_MODE = "workspace-write"',
                                     b'$env:CODEX_SANDBOX_MODE = "danger-full-access"')
            with self.assertRaisesRegex(AssertionError,"Unexpected preset"):
                m["preset_bytes"](changed,expected)
            with TemporaryDirectory() as d:
                runner=Path(d);root=runner/"package";root.mkdir()
                (root/"启动AI.bat").write_text("synthetic")
                (root/"env.ps1").write_bytes(original)
                with patch.dict("os.environ",{"RUNNER_TEMP":str(runner)}):
                    with self.assertRaisesRegex(RuntimeError,"owned failure"):
                        with m["disposable_selected_preset"](root,selected):
                            self.assertEqual((root/"env.ps1").read_bytes(),result)
                            raise RuntimeError("owned failure")
                    self.assertEqual((root/"env.ps1").read_bytes(),original)
                    with m["disposable_selected_preset"](root,selected):
                        self.assertEqual((root/"env.ps1").read_bytes(),result)
                    self.assertEqual((root/"env.ps1").read_bytes(),original)

    def test_initial_prompt_permission_must_match_menu(self):
        config = {"sandbox_mode":"read-only", "approval_policy":"on-request",
                  "approvals_reviewer":"user", "windows":{"sandbox":"unelevated"},
                  "shell_environment_policy":{"set":{"CODEX_PROXY_ENABLED":"false"}}}
        m["equivalent_policy"](config, config)
        for changed in (dict(config, approval_policy="never"),
                        dict(config, sandbox_mode="danger-full-access"),
                        dict(config, windows={"sandbox":"elevated"})):
            with self.assertRaisesRegex(AssertionError,"policy differs"):
                m["equivalent_policy"](config, changed)

    def test_explicit_denial_shortcut_from_pinned_official_keymap(self):
        self.assertEqual(m["DENY_KEY"],b"d")
        self.assertEqual(m["CANCEL_KEY"],b"n")
        self.assertEqual(m["APPROVE_KEY"],b"y")


if __name__=="__main__":
    unittest.main(buffer=True)
