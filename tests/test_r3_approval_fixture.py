"""Only synthetic transport and expected native request contract, not Windows approval evidence."""
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import json
import runpy
import unittest
import threading
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
m=runpy.run_path(str(ROOT/"ci/ai-windows/r3-approval-modes.py"))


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
            terminal = SimpleNamespace(text=m["DENY_LABEL"].encode(), mark=0, closed=False,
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

    def test_only_explicit_fixture_approval_sends_yes(self):
        with TemporaryDirectory() as tmp, patch("os.write") as write:
            target = Path(tmp) / "inside.txt"
            terminal = SimpleNamespace(text=b"", keys=123, cv=threading.Condition(), need=Mock())
            for value in ("ordinary", "deny", "approve"):
                m["handle_decision"](terminal, target, value, threading.Event())
            self.assertEqual([c.args[1] for c in write.call_args_list], [b"d", b"y"])
            self.assertEqual(terminal.need.call_count, 2)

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
                  "approvals_reviewer":"user",
                  "shell_environment_policy":{"set":{"CODEX_PROXY_ENABLED":"false"}}}
        m["equivalent_policy"](config, config)
        for changed in (dict(config, approval_policy="never"),
                        dict(config, sandbox_mode="danger-full-access")):
            with self.assertRaisesRegex(AssertionError,"policy differs"):
                m["equivalent_policy"](config, changed)

    def test_explicit_denial_shortcut_from_pinned_official_keymap(self):
        self.assertEqual(m["DENY_KEY"],b"d")
        self.assertEqual(m["APPROVE_KEY"],b"y")


if __name__=="__main__":
    unittest.main()
