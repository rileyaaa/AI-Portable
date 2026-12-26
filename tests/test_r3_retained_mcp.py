"""Retained MCP normal-task fixture; no native Windows or account proof here."""
from pathlib import Path
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import runpy
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
m = runpy.run_path(str(ROOT / "ci/ai-upgrade/windows.py"))
Turn = m["RetainedMcpTurn"]


def model():
    def outputs(body, ident):
        return [x for x in body.get("input", []) if x.get("call_id") == ident]
    return SimpleNamespace(tool_entries=lambda tools: ((t.get("namespace"), t) for t in tools),
                           call_output=outputs)


def direct(name):
    return {"type": "function", "name": "list_tabs", "namespace": "mcp__" + name}


class ResetNativeFixture(unittest.TestCase):
    def test_management_guard_is_not_replaced_by_bypassing_launcher(self):
        source = (ROOT / "run-codex.ps1").read_text(encoding="utf-8")
        self.assertIn("$rootCommand -in @('mcp','plugin')", source)
        self.assertIn("SAFE 模式禁止绕过便携配置持久化边界", source)

    def test_direct_disabled_enabled_disabled(self):
        tools = [direct(name) for name in Turn.names]
        for enabled in (False, True, False):
            turn = Turn(model(), enabled)
            if not enabled:
                with self.assertRaisesRegex(AssertionError, "activation mismatch"):
                    turn.handle({"tools": tools}, "")
                item = turn.handle({"tools": []}, "")
                self.assertEqual(item["content"][0]["text"], Turn.marker)
                continue
            body = {"tools": tools}
            item = turn.handle(body, "")
            self.assertEqual(item["namespace"], tools[0]["namespace"])
            with self.assertRaisesRegex(AssertionError, "list_tabs did not return"):
                turn.handle(body, "")
            body["input"] = [{"call_id": item["call_id"], "output": "[]"}]
            item2 = turn.handle(body, "")
            self.assertEqual(item2["namespace"], tools[1]["namespace"])
            body["input"].append({"call_id": item2["call_id"], "output": "[]"})
            self.assertEqual(turn.handle(body, "")["content"][0]["text"], Turn.marker)
            self.assertTrue(turn.finished)
        with self.assertRaisesRegex(AssertionError, "Pending original"):
            Turn(model(), False).handle({"tools": [direct(Turn.pending)]}, "")

    def test_reset_readback_uses_normal_task_opt_in_and_preserves_originals(self):
        fixture_model = model()
        fixture_model.MODEL_REQUESTS = []
        fixture_model.MODEL_ERRORS = []
        fixture_model.provider = lambda url, **kw: kw["handler"]
        callbacks = []
        @contextmanager
        def serving(handler):
            callbacks.append(handler)
            yield 32123
        fixture_model.serving = serving
        readback = m["mcp_reset_readback"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            values = {key:b"preserve" for key in (
                "home/portable-extensions.toml", "home/portable-extensions.legacy.toml",
                "extensions/mcp/codex.toml", "antigravity/home/.gemini/config/mcp_config.json")}
            values["config/api.env"] = b"base_url = https://fixture.invalid/v1\napi_key = inert-fixture\nmodel = fixture\n"
            for key, raw in values.items():
                (root/key).parent.mkdir(parents=True,exist_ok=True)
                (root/key).write_bytes(raw)
            seen = []
            guard = []
            def launch(_, host, harness, command):
                if command[1] == "--antigravity":
                    return 1,b"not logged in"
                if command[-3:] == ("mcp","list","--json"):
                    guard.append(command)
                    return 3,b"MCP and Plugin management forbidden"
                self.assertEqual(command[-4:-1],("exec","--skip-git-repo-check","--json"))
                enabled = "--portable-extensions" in command
                seen.append(enabled)
                local = (root/"env.local.ps1").read_text()
                self.assertIn('CODEX_PORTABLE_ALLOW_USER_MCP = "true"',local)
                self.assertNotIn("CODEX_BASE_URL", local)
                api = (root/"config/api.env").read_text().splitlines()
                self.assertEqual(api, ["base_url = http://127.0.0.1:32123/v1",
                                       "api_key = synthetic-reset-mcp-test-only", "model = gpt-6-sol"])
                names = Turn.names if enabled else ()
                tools = [direct(name) for name in names]
                handler = callbacks[-1]
                body = {"tools":tools}
                while True:
                    fixture_model.MODEL_REQUESTS.append(body)
                    item = handler(body,"")
                    if item["type"] == "message":
                        break
                    body = {"tools":tools,"input":[{"call_id":item["call_id"],"output":"[]"}]}
                (root/"home/config.toml").write_text("".join("[mcp_servers."+n+"]\n" for n in names))
                return 0,Turn.marker.encode()
            with patch.dict(readback.__globals__,{"load_model_helper":lambda:fixture_model}),patch("builtins.print"):
                self.assertFalse(readback(root,root,{"call":launch},{},values))
            self.assertEqual(len(guard),1)
            self.assertEqual(seen,[False,True,False])
            self.assertFalse((root/"env.local.ps1").exists())
            for key,raw in values.items():
                self.assertEqual((root/key).read_bytes(),raw)

            def timeout(root, host, harness, command):
                if "exec" in command:
                    raise TimeoutError("simulated timeout")
                return launch(root, host, harness, command)
            with patch.dict(readback.__globals__,{"load_model_helper":lambda:fixture_model}),patch("builtins.print"):
                with self.assertRaisesRegex(TimeoutError, "simulated timeout"):
                    readback(root,root,{"call":timeout},{},values)
            self.assertFalse((root/"env.local.ps1").exists())
            self.assertEqual((root/"config/api.env").read_bytes(),values["config/api.env"])

    def test_windows_timeout_stops_bat_tree_without_pipe_drain(self):
        import subprocess
        call = runpy.run_path(str(ROOT / "ci/ai-windows/google-account-recovery.py"))["call"]
        with patch("subprocess.Popen") as spawn, patch("subprocess.run") as stop:
            child = spawn.return_value
            child.pid = 123
            child.wait.side_effect = [subprocess.TimeoutExpired("cmd",110), -1]
            child.poll.return_value = None
            with self.assertRaises(TimeoutError):
                call(ROOT, ROOT, {"CMD":"cmd.exe","fixture_environment":lambda _:{}}, ("fixture.bat",))
            self.assertEqual(stop.call_args.args[0], ["taskkill.exe","/PID","123","/T","/F"])
            self.assertEqual(stop.call_args.kwargs["timeout"], 10)
            self.assertEqual([c.kwargs["timeout"] for c in child.wait.call_args_list], [110,5])
            child.kill.assert_called_once()
            child.communicate.assert_not_called()

    def test_code_mode_requires_actual_discovery_and_read_result(self):
        tools = [{"type": "custom", "name": "exec"}]
        for enabled in (False, True):
            turn = Turn(model(), enabled)
            item = turn.handle({"tools": tools}, "")
            self.assertIn("matching.find", item["input"])
            self.assertIn("list_tabs", item["input"])
            self.assertIn("const enabled=" + json.dumps(enabled), item["input"])
            self.assertIn(Turn.pending, item["input"])
            with self.assertRaisesRegex(AssertionError, "did not confirm"):
                turn.handle({"tools": tools}, "")
            result = turn.handle({"tools": tools, "input": [{"call_id": item["call_id"],
                                  "output": "r3-retained-code-ok"}]}, "")
            self.assertEqual(result["content"][0]["text"], Turn.marker)


if __name__ == "__main__":
    unittest.main()
