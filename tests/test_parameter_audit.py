"""Static coverage must recognise updates without reading runtime secrets."""
import runpy
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
audit=runpy.run_path(str(ROOT/"ci/ai-release/variable-audit.py"))


class Audit(unittest.TestCase):
    def test_ast_named_updates(self):
        source = """
def example(env):
    mapping={"FIRST_PATH":"synthetic"}
    env.update(mapping, HTTPS_PROXY="synthetic", **{"GEMINI_HOME":"synthetic"})
    env.update(dict(AGY_CLI_DISABLE_AUTO_UPDATE="true"))
    os.environ.update({"NODE_OPTIONS":"synthetic"})
    unrelated.update(DONT_INCLUDE_ME="synthetic")
"""
        names=audit["variables"](source,".py")
        for name in ("FIRST_PATH","HTTPS_PROXY","GEMINI_HOME","AGY_CLI_DISABLE_AUTO_UPDATE","NODE_OPTIONS"):
            self.assertIn("child_environment",names[name])
        self.assertNotIn("DONT_INCLUDE_ME",names)

    def test_native_known_names_diff_is_exact_and_rejects_missing_coverage(self):
        m=runpy.run_path(str(ROOT/"ci/ai-release/parameter-audit.py"))
        old={"node":{"default":{"help_exit":0,"flags":["--help","--old"],"documented_env":["NODE_OLD"]}}}
        new={"node":{"default":{"help_exit":0,"flags":["--help","--new"],"documented_env":["NODE_OLD"]}}}
        self.assertEqual(m["native_difference"](old,old),{})
        self.assertEqual(m["native_difference"](old,new),
                         {"node.default.flags":{"added":["--new"],"removed":["--old"]}})
        with self.assertRaises(ValueError):
            m["native_difference"](old,{})
        with self.assertRaises(ValueError):
            m["native_difference"](old,{"node":{"default":{"help_exit":1,"flags":["--help"],"documented_env":[]}}})

    @patch("builtins.print")
    def test_future_core_changes_differ_from_same_version_drift(self, _log):
        from copy import deepcopy
        m=runpy.run_path(str(ROOT/"ci/ai-release/parameter-audit.py"))
        old=m["review"]()["native_reference"]["names"]
        candidate=deepcopy(old)
        candidate["antigravity"]["default"]["flags"].append("--new-fixture")
        with self.assertRaises(ValueError):
            m["check_native_change"](old,candidate,set())
        self.assertIn("antigravity.default.flags",m["check_native_change"](old,candidate,{"antigravity"}))
        candidate["antigravity"]["default"]["flags"].remove("--model")
        with self.assertRaises(ValueError):
            m["check_native_change"](old,candidate,{"antigravity"})
        candidate=deepcopy(old)
        candidate["node"]["default"]["flags"].append("--new-fixture")
        with self.assertRaises(ValueError):
            m["check_native_change"](old,candidate,{"antigravity"})

    def test_npm_native_default_and_type_catalogue_is_complete(self):
        import json
        m=runpy.run_path(str(ROOT/"ci/ai-release/parameter-audit.py"))
        payload=m["review"]()["npm_declarations"]
        actual={"keys":sorted(payload["names"]),"declarations":payload["names"],"critical":payload["critical"]}
        self.assertEqual(len(m["extract_names"]("npm",json.dumps(actual))["config_keys"]),181)
        actual["critical"]["strictTls"]=False
        with self.assertRaisesRegex(ValueError,"transport defaults"):
            m["extract_names"]("npm",json.dumps(actual))

    def test_catalogue_swaps_and_misclassified_features(self):
        from copy import deepcopy
        m = runpy.run_path(str(ROOT / "ci/ai-release/parameter-audit.py"))
        plan = m["review"]()
        for area, group in (("google", "flags"), ("shared_runtime", "npm")):
            candidate = deepcopy(plan)
            keys = candidate[area][group]["keys"]
            keys["replaced"] = keys.pop(next(iter(keys)))
            with self.subTest(area=area), self.assertRaises(ValueError):
                m["check_catalogues"](candidate)
        for key in ("reader", "advertised"):
            candidate = deepcopy(plan)
            tools = candidate["mcp"][key]
            if key == "reader":
                tools["write"] = tools.pop("download")
            else:
                tools[1] = tools[0]
            with self.subTest(key=key), self.assertRaises(ValueError):
                m["check_catalogues"](candidate)
        del plan["codex"]["feature_stage_summary"]["PlatformConditionalExperimental"]
        with self.assertRaisesRegex(ValueError, "stage totals"):
            m["check_catalogues"](plan)

    def test_profile_rules_change_even_when_the_default_still_works(self):
        m = runpy.run_path(str(ROOT / "ci/ai-release/parameter-audit.py"))
        for kind in (("safe", "smart", "yolo"), str):
            prefs = runpy.run_path(str(ROOT / "system/preferences.py"))
            prefs["SCHEMAS"]["codex"]["start"]["mode"] = kind
            with patch("runpy.run_path", return_value=prefs), self.assertRaisesRegex(ValueError, "codex.start.mode"):
                m["review"]()
        prefs = runpy.run_path(str(ROOT / "system/preferences.py"))
        prefs["SCHEMAS"]["network"]["proxy"]["timeout"] = range(1, 17)
        with patch("runpy.run_path", return_value=prefs), self.assertRaisesRegex(ValueError, "network.proxy.timeout"):
            m["review"]()

    def test_product_google_proxy_and_storage_covered(self):
        names=audit["variables"]((ROOT/"tool/antigravity/menu.py").read_text(),".py")
        for name in ("AGY_CLI_FORCE_FILE_TOKEN_STORAGE","AGY_CLI_DISABLE_AUTO_UPDATE",
                     "ANTIGRAVITY_PORTABLE_PROXY_ENABLED","HTTP_PROXY","HTTPS_PROXY","NO_PROXY","GEMINI_HOME"):
            self.assertIn("child_environment",names[name])


if __name__=="__main__":
    unittest.main()
