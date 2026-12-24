"""Stable channel classification; no network required."""
from pathlib import Path
import runpy
import unittest

s = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ci/ai-upgrade/tool-sources.py"))
ADB = """
<remotePackage path="platform-tools">
 <revision><major>{major}</major><minor>0</minor><micro>1</micro>{preview}</revision>
 <channelRef ref="{channel}" />
 <archives><archive><host-os>windows</host-os><complete>
 <url>platform-tools_r{major}.0.1-win.zip</url><checksum>{sha}</checksum>
 </complete></archive></archives>
</remotePackage>
"""


class StableTools(unittest.TestCase):
    def test_numeric_rejects_prerelease(self):
        self.assertEqual(s["numeric"]("26.15.1"), (26, 15, 1))
        for name in ("26.15.2-rc.1", "27.0.0-alpha.0", "1.4.0beta"):
            with self.assertRaises(ValueError):
                s["numeric"](name)

    def test_compare_version_channels_and_missing_sources(self):
        pins = {"node_lts": "26.9.0", "chrome": "158.0.1.1", "python_latest_line": "3.14.11",
                "adb": "37.0.1", "playwright": "1.65.1", "rg": "16.0.0"}
        newer = {"node_lts": "26.10.0", "chrome": "159.0.0.0", "python_latest_line": "3.15.0",
                 "playwright": "1.65.1", "git": "2.56.0.windows.1", "rg": "15.9.0"}
        rows = s["comparison"](pins, {k: {"version": v} for k, v in newer.items()})
        self.assertIn("尚未验收", rows["node_lts"]["status"])
        self.assertIn("MCP", rows["chrome"]["status"])
        self.assertIn("跨版本", rows["python_latest_line"]["status"])
        self.assertIn("较旧", rows["rg"]["status"])
        self.assertEqual(rows["git"]["status"], "未随包提供")
        self.assertEqual(rows["adb"]["status"], "未核实")
        self.assertEqual(rows["playwright"]["status"], "版本一致")
        self.assertIn("离线回放", s["summary"](rows, True))

    def test_each_official_check_has_an_explicit_scope(self):
        pins = s["installed_versions"](Path(__file__).resolve().parents[1])
        self.assertEqual(set(pins), {"node_lts", "python_next_patch", "python_latest_line", "npm",
                                    "corepack", "chrome", "playwright", "adb", "tesseract",
                                    "7zip", "fd", "rg", "jq"})
        self.assertEqual(pins["python_latest_line"], pins["python_next_patch"])

    def test_adb_selects_stable_windows(self):
        stable = ADB.format(major=36, preview="", channel="channel-0", sha="f" * 40)
        beta = ADB.format(major=37, preview="", channel="channel-2", sha="b" * 40)
        preview = ADB.format(major=38, preview="<preview>2</preview>", channel="channel-0", sha="d" * 40)
        text = ("<repository>" + beta + stable + preview + "</repository>").encode()
        self.assertEqual(s["stable_adb"](text)["version"], "36.0.1")

    def test_missing_expected_official_asset_refused(self):
        text = ADB.format(major=36, preview="", channel="channel-0", sha="not-a-digest")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            s["stable_adb"](("<repository>" + text + "</repository>").encode())


if __name__ == "__main__":
    unittest.main()
