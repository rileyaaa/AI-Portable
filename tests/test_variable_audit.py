"""The audit records only variable names and declared source roles."""
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(HERE / "ci/ai-release/variable-audit.py"))


class VariableNames(unittest.TestCase):
    def test_no_value_or_host_read(self):
        powershell = '$env:Api_key = "synthetic-not-for-report"\n' \
                     '$child.EnvironmentVariables["Path"] = $env:Path'
        result = AUDIT["variables"](powershell, ".ps1")
        self.assertEqual(result["API_KEY"], {"exported", "referenced"})
        self.assertEqual(result["PATH"], {"child_environment", "referenced"})
        self.assertNotIn("synthetic-not-for-report", repr(result))

    def test_js_and_python_literal_names(self):
        self.assertEqual(AUDIT["variables"]('env.NODE_TUNE = process.env["PIP_CACHE_DIR"]', ".js")["NODE_TUNE"],
                         {"child_environment"})
        self.assertEqual(AUDIT["variables"]('env["PYTHONUTF8"] = "1"\nprint(os.getenv("USERPROFILE"))', ".py"),
                         {"PYTHONUTF8": {"child_environment"}, "USERPROFILE": {"referenced"}})

    def test_member_filter_does_not_open_user_configuration(self):
        result = AUDIT["make_report"](HERE, {"env.ps1", "env.local.ps1", "home/auth-browser.json"})
        self.assertEqual(result["files"], ["env.ps1"])
        self.assertEqual(set(result["configured_profiles"]), {"codex", "antigravity", "network"})
        self.assertTrue({"CODEX_AUTH_MODE", "CODEX_PROXY_ENABLED"}.issubset(result["environment"]))


if __name__ == "__main__":
    unittest.main()
