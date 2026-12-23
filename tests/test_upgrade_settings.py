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
    schema["properties"]["approval_policy"] = {"$ref": "#/definitions/Policy"}
    schema["definitions"]["Policy"] = {"enum": ["on-request", "never"]}
    return schema


class TestUpgradeSettings(unittest.TestCase):
    def test_schema_and_indirect_enum(self):
        base = fake_schema()
        after = deepcopy(base)
        after["properties"]["model"]["description"] = "reworded"
        self.assertEqual(settings["compare"](base, after), 51)
        after["definitions"]["Policy"]["enum"].remove("never")
        with self.assertRaisesRegex(ValueError, "Policy"):
            settings["compare"](base, after)
        del after["definitions"]["ModelProviderInfo"]["properties"]["env_http_headers"]
        with self.assertRaisesRegex(ValueError, "env_http_headers"):
            settings["compare"](base, after)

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
