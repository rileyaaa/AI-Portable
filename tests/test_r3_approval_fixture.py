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

    def test_reset_readback_uses_filtered_config_and_fixed_native_list(self):
        win = runpy.run_path(str(ROOT / "ci/ai-upgrade/windows.py"))
        with TemporaryDirectory() as tmp, patch("subprocess.run") as native:
            root = Path(tmp)
            values = {key:b"preserve" for key in (
                "home/portable-extensions.toml", "home/portable-extensions.legacy.toml",
                "extensions/mcp/codex.toml", "antigravity/home/.gemini/config/mcp_config.json")}
            for key, raw in values.items():
                (root/key).parent.mkdir(parents=True, exist_ok=True)
                (root/key).write_bytes(raw)
            seen = []
            def launch(_, host, harness, command):
                if command[1] == "--antigravity":
                    return 1, b"not logged in"
                self.assertEqual(command[-2:], ("completion","powershell"))
                seen.append("--portable-extensions" in command)
                names = ["r3_retained_codex","r3_retained_extension"] if seen[-1] else []
                (root/"home/config.toml").write_text("".join("[mcp_servers."+n+"]\n" for n in names))
                native.return_value = SimpleNamespace(returncode=0, stdout=json.dumps([{"name":n} for n in names]))
                return 0, b""
            harness = {"fixture_environment": lambda host: {"OPENAI_API_KEY":"fixture"}}
            with patch("builtins.print"):
                self.assertFalse(win["mcp_reset_readback"](root, root, {"call":launch}, harness, values))
            self.assertEqual(seen, [False,True,False])
            self.assertEqual(native.call_count, 3)
            for call in native.call_args_list:
                self.assertEqual(call.args[0], [str(root/"cores/codex/codex.exe"),"mcp","list","--json"])
                self.assertEqual(call.kwargs["env"]["CODEX_HOME"], str(root/"home"))
                self.assertNotIn("OPENAI_API_KEY", call.kwargs["env"])

    def test_explicit_denial_shortcut_from_pinned_official_keymap(self):
        self.assertEqual(m["DENY_KEY"],b"d")
        self.assertEqual(m["APPROVE_KEY"],b"y")


if __name__=="__main__":
    unittest.main()
