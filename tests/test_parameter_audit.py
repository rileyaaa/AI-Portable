"""Static coverage must recognise updates without reading runtime secrets."""
import runpy
from pathlib import Path
import unittest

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

    def test_product_google_proxy_and_storage_covered(self):
        names=audit["variables"]((ROOT/"tool/antigravity/menu.py").read_text(),".py")
        for name in ("AGY_CLI_FORCE_FILE_TOKEN_STORAGE","AGY_CLI_DISABLE_AUTO_UPDATE",
                     "ANTIGRAVITY_PORTABLE_PROXY_ENABLED","HTTP_PROXY","HTTPS_PROXY","NO_PROXY","GEMINI_HOME"):
            self.assertIn("child_environment",names[name])


if __name__=="__main__":
    unittest.main()
