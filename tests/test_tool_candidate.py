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


if __name__ == "__main__":
    unittest.main()
