"""Offline controls for the current-attempt GitHub verification receipt."""
import hashlib
import json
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


class OwnerRevisionReceiptTests(unittest.TestCase):
    tags = {"r1": "v0.177.3-portable.1-rc.1", "r2": "v0.177.3-portable.2-rc.1"}
    commit = "1" * 40

    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="owner-revision-")
        self.addCleanup(area.cleanup)
        self.built = Path(area.name) / "built"
        self.received = Path(area.name) / "received"
        self.built.mkdir()
        self.received.mkdir()
        self.packager = {"OWNER_TAGS": self.tags, "AI_CODEX_VERSION": "0.177.3",
                         "AGY_PIN": {"version": "1.5.29"},
                         "verify_owner": lambda root, files: "inventory"}
        self.verify = READER["verify_identity"]

    def receipt(self, revision, corrupt=None):
        tag = self.tags[revision]
        name = f"AI-Portable-{tag}-windows-x64.zip"
        archive = self.built / name
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("AI-Portable/test.txt", f"synthetic {revision}")
        data = json.dumps({"source_commit": self.commit, "package_kind": "owner-local",
                           "archive": name, "release_version": tag, "codex_version": "0.177.3",
                           "antigravity": {"version": "1.5.29", "delivery": "bundled"},
                           "inventory_sha256": "inventory", "files": {}, "google_input": "git-lfs"}).encode("utf-8")
        archive_sum = hashlib.sha256(archive.read_bytes()).hexdigest()
        manifest_sum = hashlib.sha256(data).hexdigest()
        sums = (f"{'0' * 64 if corrupt == 'archive' else archive_sum}  {name}\n"
                f"{'0' * 64 if corrupt == 'manifest' else manifest_sum}  release-manifest.json\n")
        for directory in (self.built, self.received):
            (directory / "release-manifest.json").write_bytes(data)
            (directory / "SHA256SUMS").write_bytes(sums.encode("ascii"))
        return name

    def check(self, revision):
        return self.verify(self.built, self.received, self.packager, revision, self.commit)

    def test_r1_and_r2_only_accept_their_own_complete_receipt(self):
        for revision, other in (("r1", "r2"), ("r2", "r1")):
            with self.subTest(revision=revision):
                name = self.receipt(revision)
                with self.assertRaisesRegex(ValueError, "Artifact identity"):
                    self.check(other)
                with self.assertRaisesRegex(ValueError, "Unknown owner RC"):
                    self.check("r3")
                archive, manifest = self.check(revision)
                self.assertEqual(archive.name, manifest["archive"])
                self.assertEqual(archive.read_bytes(), (self.built / name).read_bytes())
                (self.built / name).unlink()

    def test_r2_rejects_wrapped_receipt_with_wrong_zip_or_manifest_digest(self):
        for member in ("archive", "manifest"):
            with self.subTest(member=member):
                self.receipt("r2", corrupt=member)
                with self.assertRaisesRegex(ValueError, "differs from checksum receipt"):
                    self.check("r2")

    def test_r2_rejects_fourth_build_asset(self):
        self.receipt("r2")
        (self.built / "unexpected.zip").write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "exactly"):
            self.check("r2")


if __name__ == "__main__":
    unittest.main()
