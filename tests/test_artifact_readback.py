"""Offline controls for the current-attempt GitHub verification receipt."""
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
import warnings
import zipfile


READER = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ci/ai-windows/readback.py"))
stage = READER["stage"]


class VerificationArtifactTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="portable-receipt-")
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)
        self.built = self.base / "built"
        self.built.mkdir()
        self.members = [("release-manifest.json", b'{"version":"r1"}'), ("SHA256SUMS", b"a12")]
        for name, data in self.members:
            (self.built / name).write_bytes(data)

    def write(self, key="FIRST", members=None):
        directory = self.base / READER[key]
        directory.mkdir(exist_ok=True)
        raw = directory / "artifact"
        with zipfile.ZipFile(raw, "w") as z:
            for name, data in members or self.members:
                z.writestr(name, data)
        return hashlib.sha256(raw.read_bytes()).hexdigest()

    def test_require_one_exact_safe_numeric_id_and_digest(self):
        check = READER["require_upload"]
        check("16698164320", "a" * 64)
        for invalid in ("", "0", "1,2", "12x", "9007199254740992", "1\n"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                check(invalid, "a" * 64)
        for invalid in ("", "a" * 63, "x" * 64):
            with self.assertRaises(ValueError):
                check("1", invalid)

    def test_first_lookup_uses_only_verified_bytes(self):
        folder = stage(self.base, self.built, self.write(), "success", "skipped")
        self.assertEqual(folder, self.base / "readback")
        for name, data in self.members:
            self.assertEqual((folder / name).read_bytes(), data)

    def test_empty_lookup_then_one_success(self):
        (self.base / READER["FIRST"]).mkdir()
        folder = stage(self.base, self.built, self.write("RETRY"), "failure", "success")
        self.assertEqual({p.name for p in folder.iterdir()}, READER["NAMES"])

    def test_partial_download_or_ambiguous_result_is_not_a_retry_success(self):
        self.write()
        digest = self.write("RETRY")
        for first, retry in (("failure", "success"), ("failure", "failure"), ("success", "success"),
                             ("skipped", "success"), ("success", ""), ("cancelled", "skipped")):
            with self.subTest(first=first, retry=retry), self.assertRaises(ValueError):
                stage(self.base, self.built, digest, first, retry)
        self.assertFalse((self.base / "readback").exists())

    def test_wrong_attempt_same_size_and_unknown_or_duplicate_member(self):
        digest = self.write()
        with self.assertRaisesRegex(ValueError, "upload digest"):
            stage(self.base, self.built, "0" * 64, "success", "skipped")
        for extra in (("unexpected", b"no"), self.members[0]):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                digest = self.write(members=self.members + [extra])
            with self.assertRaisesRegex(ValueError, "contents"):
                stage(self.base, self.built, digest, "success", "skipped")
        digest = self.write()
        (self.built / "SHA256SUMS").write_bytes(b"b12")
        with self.assertRaisesRegex(ValueError, "round-trip"):
            stage(self.base, self.built, digest, "success", "skipped")

    def test_wrong_member_size_is_rejected(self):
        digest = self.write()
        (self.built / "SHA256SUMS").write_bytes(b"too long")
        with self.assertRaisesRegex(ValueError, "size differs"):
            stage(self.base, self.built, digest, "success", "skipped")


if __name__ == "__main__":
    unittest.main()
