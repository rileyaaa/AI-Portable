"""Only synthetic transport and expected native request contract, not Windows approval evidence."""
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import json
import runpy
import unittest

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

    def test_explicit_denial_shortcut_from_pinned_official_keymap(self):
        self.assertEqual(m["DENY_KEY"],b"d")
        self.assertEqual(m["APPROVE_KEY"],b"y")


if __name__=="__main__":
    unittest.main()
