"""Synthetic negative controls for the Windows upgrade gates, not CLI evidence."""
from copy import deepcopy
import http.client
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
settings = runpy.run_path(str(ROOT / "ci/ai-upgrade/settings.py"))
parallel = runpy.run_path(str(ROOT / "tests/check_ai_parallel.py"))


def fake_schema():
    schema = {"definitions": {}, "properties": {"features": {"properties": {}}}}
    for group, names in settings["FIELDS"].items():
        if group == "root":
            props = schema["properties"]
        elif group == "features":
            props = schema["properties"]["features"]["properties"]
        else:
            props = {}
            schema["definitions"][group] = {"properties": props}
        props.update({name: {"type": "string"} for name in names.split()})
    for name in ("agents", "memories", "tui", "tools"):
        schema["properties"][name] = {"type": "object"}
    schema["definitions"]["ToolsToml"] = {"properties":{"image_generation":{"type":"object"}}}
    schema["properties"]["approval_policy"] = {"$ref": "#/definitions/Policy"}
    schema["definitions"]["Policy"] = {"enum": ["on-request", "never"]}
    return schema


class TestUpgradeSettings(unittest.TestCase):
    def test_surface_includes_new_optional_settings_and_default_drift(self):
        a = fake_schema()
        b = deepcopy(a)
        b["properties"]["optional"] = {"type":"boolean"}
        b["properties"]["model"]["default"] = "new"
        del b["properties"]["web_search"]
        delta = settings["difference"](settings["surface"](a), settings["surface"](b))
        self.assertEqual(delta, {"added":["root.optional"], "changed":["root.model"],
                                 "removed":["root.web_search"]})
        native = settings["native_delta"]({"google.main":["--one"]}, {"google.main":["--two"]})
        self.assertEqual(native["google.main"]["removed"], ["--one"])
        self.assertEqual(native["google.main"]["added"], ["--two"])

    def test_schema_and_indirect_enum(self):
        base = fake_schema()
        after = deepcopy(base)
        after["properties"]["model"]["description"] = "reworded"
        self.assertEqual(settings["compare"](base, after), 70)
        after["definitions"]["Policy"]["enum"].remove("never")
        with self.assertRaisesRegex(ValueError, "Policy"):
            settings["compare"](base, after)
        del after["definitions"]["ModelProviderInfo"]["properties"]["env_http_headers"]
        with self.assertRaisesRegex(ValueError, "env_http_headers"):
            settings["compare"](base, after)

    def test_semantic_default_type_enum_and_wording_changes(self):
        base=fake_schema()
        base["properties"]["model"]["description"]="Use configured model.\n  Never read host credentials."
        same=deepcopy(base)
        same["properties"]["model"]["description"]="Use configured model. Never read host credentials."
        self.assertEqual(settings["semantic_changes"](base,same),{})
        after=deepcopy(base)
        after["properties"]["model"].update(type="number",default=1,description="Read host credentials.")
        after["definitions"]["Policy"]["enum"].append("automatic")
        delta=settings["semantic_changes"](base,after)
        for field in ("default","type","enum","meaning"):
            self.assertIn(field,delta)
        self.assertIn("root.model",settings["contract_meaning_changes"](base,after))
        help1="  --model <MODEL>  selected model [default: auto]\n      must be configured"
        help2="  --model <MODEL> selected model\n       [default: auto] must be configured"
        self.assertEqual(settings["help_contract"](help1,["--model"]),settings["help_contract"](help2,["--model"]))
        help3=help1.replace("auto","other")
        self.assertNotEqual(settings["help_contract"](help1,["--model"]),settings["help_contract"](help3,["--model"]))
        old={g:{key:"old" for key in values} for g,values in settings["MANAGED_HELP"].items()}
        new=deepcopy(old)
        new["google.main"]["--sandbox"]="different"
        with self.assertRaisesRegex(ValueError,"google.main.--sandbox"):
            settings["require_managed_native_semantics"](old,new)

    def test_reader_proxy_env_forwarding_is_in_upgrade_contract(self):
        before = fake_schema()
        after = deepcopy(before)
        fields = after["definitions"]["RawMcpServerConfig"]["properties"]
        fields.pop("env_vars", None)
        with self.assertRaisesRegex(ValueError, r"RawMcpServerConfig\.env_vars"):
            settings["compare"](before, after)

    def test_parent_link_and_help_inventory(self):
        from unittest.mock import patch
        base = fake_schema()
        after = deepcopy(base)
        del after["properties"]["tools"]
        with self.assertRaisesRegex(ValueError, "Missing upstream table"):
            settings["compare"](base, after)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for exe in ("cores/codex/codex.exe", "cores/antigravity/agy.exe"):
                path = root / exe
                path.parent.mkdir(parents=True)
                path.write_bytes(b"AGY_CLI_GRAPHICS=sample-value CODEX_HOME=fake")
            def offline(args, **kwargs):
                self.assertNotIn("GITHUB_TOKEN", kwargs["env"])
                self.assertEqual(args[-1], "--help")
                return SimpleNamespace(returncode=0, stdout=b"  -c, --continue\n  --settings=<demo>", stderr=b"")
            with patch("subprocess.run", side_effect=offline):
                report = settings["native_names"](root, root)
            self.assertEqual(report["google.main"], ["--continue", "--settings", "-c"])
            self.assertEqual(report["codex.exec"], ["--continue", "--settings"])
            self.assertEqual(report["codex.possible_env"], ["AGY_CLI_GRAPHICS", "CODEX_HOME"])
            self.assertNotIn("sample-value", str(report))

    def test_review_removed_managed_native_flag_not_unrelated_additions(self):
        before={name:sorted(values) for name,values in settings["MANAGED_HELP"].items()}
        after={**before,"google.main":before["google.main"]+["--unrelated-new"]}
        settings["require_native_compatible"](before,after)
        after={**before,"google.main":[x for x in before["google.main"] if x!="--no-server"]}
        with self.assertRaisesRegex(ValueError,"removed portable CLI options"):
            settings["require_native_compatible"](before,after)
        with self.assertRaisesRegex(ValueError,"Cannot compare"):
            settings["require_native_compatible"](before,{**before,"codex.resume":[]})

    def test_resume_alias_and_mcp_config_removal_require_review(self):
        before = {name: sorted(flags) for name, flags in settings["MANAGED_HELP"].items()}
        for group, key in (("google.main", "--resume"), ("google.main", "-r"), ("codex.mcp", "--config")):
            with self.subTest(key=key):
                after = deepcopy(before)
                after[group].remove(key)
                after[group].append("--unrelated")
                with self.assertRaisesRegex(ValueError, "removed portable CLI options"):
                    settings["require_native_compatible"](before, after)

    def test_lost_google_flag_is_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            rel = "cores/antigravity/agy.exe"
            path = Path(tmp) / rel
            path.parent.mkdir(parents=True)
            path.write_bytes(b"test AGY_CLI_FORCE_FILE_TOKEN_STORAGE")
            codex = SimpleNamespace(github_request=lambda _: json.dumps(fake_schema()))
            plan = {"codex": {"old_version": "1.0.0", "version": "1.1.0"}}
            with self.assertRaisesRegex(ValueError, "AGY_CLI_FORCE_FILE_TOKEN_STORAGE"):
                settings["audit"](Path(tmp), plan, {rel: b"test"}, codex)

    def test_real_http_probe_rejects_stale_and_missing_settings(self):
        for extended in (False, True):
            with parallel["model_server"](extended) as (port, seen, release):
                release.set()
                path = "/v1/responses" + ("?portable_probe=active" if extended else "")
                headers = {"Authorization": "Bearer synthetic-fixture-only", "X-Portable-Probe": "local-only",
                           "X-Portable-Env": "child-only"}
                payload = {"model": parallel["MODEL"], "reasoning": {"effort": "high"}}

                def request(route, values, body):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request("POST", route, json.dumps(body), values)
                        response = conn.getresponse()
                        response.read()
                        return response.status
                    finally:
                        conn.close()

                self.assertEqual(request(path + "?stale", headers, payload), 404)
                for key in headers:
                    partial = dict(headers)
                    del partial[key]
                    self.assertEqual(request(path, partial, payload), 400)
                if extended:
                    self.assertEqual(request(path, headers, {"model": parallel["MODEL"]}), 400)
                self.assertFalse(seen.is_set())
                self.assertEqual(request(path, headers, payload), 200)
                self.assertTrue(seen.is_set())


if __name__ == "__main__":
    unittest.main()
