"""Bounded offline checks for the staged upstream tools; no download."""
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
candidate = runpy.run_path(str(ROOT / "ci/ai-upgrade/qualify-tools.py"))


class Qualification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / "fixture.zip"

    def test_preserves_case_and_bytes(self):
        with zipfile.ZipFile(self.archive, "w") as zipped:
            zipped.writestr("provider/docs/First Run", b"ordinary fixture")
        target = self.root / "candidate"
        candidate["unpack"](self.archive, target, "provider")
        self.assertEqual((target / "docs/First Run").read_bytes(), b"ordinary fixture")

    def test_refuses_duplicate_windows_names(self):
        with zipfile.ZipFile(self.archive, "w") as zipped:
            zipped.writestr("provider/first.txt", b"one")
            zipped.writestr("provider/First.TXT", b"two")
        with self.assertRaisesRegex(ValueError, "collision"):
            candidate["unpack"](self.archive, self.root / "candidate", "provider")

    def test_digest_and_size_binding(self):
        data = b"local-only fixture"
        self.archive.write_bytes(data)
        pins = candidate["verify"].__globals__["UPSTREAM"]
        pins["fixture"] = ("https://example.invalid", len(data), hashlib.sha256(data).hexdigest())
        self.addCleanup(pins.pop, "fixture")
        candidate["verify"]("fixture", self.archive)
        self.archive.write_bytes(b"x" * len(data))
        with self.assertRaisesRegex(ValueError, "Unexpected official archive"):
            candidate["verify"]("fixture", self.archive)

    def test_independent_component_and_exact_rollback(self):
        m=runpy.run_path(str(ROOT/"ci/ai-upgrade/noncore-transaction.py"))
        path=self.root/"active"; path.mkdir()
        product=path/"AI-Portable"; product.mkdir()
        (product/"b01").mkdir()
        (product/"b01/chrome.exe").write_bytes(b"original")
        (product/"startup.bat").write_bytes(b"same")
        before=m["snapshot"](product)
        (product/"b01/chrome.exe").write_bytes(b"candidate")
        (product/"b01/new.dll").write_bytes(b"new")
        after=m["snapshot"](product)
        self.assertEqual(m["compare"](before,after,"browser")["added"],["b01/new.dll"])
        with self.assertRaisesRegex(ValueError,"unrelated"):
            m["compare"](before,after,"adb")
        self.assertFalse(m["selected_path"]("tool/python/python314._pth","runtime"))
        with zipfile.ZipFile(self.archive,"w") as z:
            z.writestr("AI-Portable/b01/chrome.exe",b"original")
            z.writestr("AI-Portable/startup.bat",b"same")
        sha=hashlib.sha256(self.archive.read_bytes()).hexdigest()
        def stage(archive,location,expected):
            self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),expected)
            with zipfile.ZipFile(archive) as z:z.extractall(location)
            return location/"AI-Portable"
        restored=m["rollback"](self.root,path,self.archive,sha,before,stage)
        self.assertEqual(m["snapshot"](restored),before)
        self.assertEqual((self.root/"old-candidate/AI-Portable/b01/chrome.exe").read_bytes(),b"candidate")


if __name__ == "__main__":
    unittest.main()
