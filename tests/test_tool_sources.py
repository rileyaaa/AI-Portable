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
