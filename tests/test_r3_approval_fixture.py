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
            return [item for item in body.get("input",[]) if item["call_id"]==ident]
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

    def test_reject_local_preset_before_launch(self):
        for key in ("CODEX_APPROVAL_POLICY","CODEX_APPROVALS_REVIEWER",
                    "CODEX_SANDBOX_MODE","codex_sandbox_network_access","CODEX_FAST_MODE"):
            with self.assertRaisesRegex(AssertionError,"Protected preset"):
                m["local_settings"]({key:"invalid"})
        self.assertEqual(m["local_settings"]({"CODEX_AUTH_MODE":"api"}),
                         '$env:CODEX_AUTH_MODE = "api"\n')

    def test_staged_preset_roundtrip_and_guard(self):
        original=(ROOT/"env.ps1").read_bytes()
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"env.ps1"
            path.write_bytes(original)
            for choice, mode in enumerate((b"read-only",b"workspace-write",b"danger-full-access"),1):
                with self.assertRaisesRegex(RuntimeError,"interrupt"):
                    with m["staged_preset"](root,choice):
                        data=path.read_bytes()
                        self.assertIn(b'$env:CODEX_SANDBOX_MODE = "'+mode+b'"',data)
                        self.assertIn(b'$env:CODEX_APPROVAL_POLICY = "'+
                                      (b'never' if choice==3 else b'on-request')+b'"',data)
                        self.assertIn(b'$env:CODEX_SANDBOX_NETWORK_ACCESS = "'+
                                      (b'true' if choice==3 else b'false')+b'"',data)
                        self.assertEqual(data.split(b"$protectedExact =",1)[1],
                                         original.split(b"$protectedExact =",1)[1])
                        raise RuntimeError("interrupt")
                self.assertEqual(path.read_bytes(),original)
            path.write_bytes(original+original)
            with self.assertRaisesRegex(AssertionError,"Unexpected preset"):
                with m["staged_preset"](root,1):
                    self.fail("Duplicate presets accepted")
            self.assertEqual(path.read_bytes(),original+original)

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
