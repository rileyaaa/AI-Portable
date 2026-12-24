"""Git inventory and published archive readback must not inspect personal state."""
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
import zipfile

AUDIT = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ci/ai-release/asset-audit.py"))


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)


class AssetInventory(unittest.TestCase):
    def test_git_objects_not_working_tree_and_no_lfs_hydration(self):
        with tempfile.TemporaryDirectory() as task:
            p = Path(task)
            git(p, "init", "-q")
            sha = "b" * 64
            (p / "tool").mkdir()
            (p / "tool/data.exe").write_text(
                f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha}\nsize 4321\n")
            (p / "README.md").write_bytes(b"committed")
            git(p, "add", "--", "README.md", "tool/data.exe")
            git(p, "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid.example",
                "commit", "-qm", "fixture")
            (p / "README.md").write_bytes(b"a later working copy")
            (p / "env.local.ps1").write_text("not in Git")
            commit, entries = AUDIT["source_inventory"](p, "HEAD")
            self.assertEqual(commit, git(p, "rev-parse", "HEAD").decode().strip())
            rows = {r.name: r for r in entries}
            self.assertEqual(set(rows), {"README.md", "tool/data.exe"})
            self.assertEqual(rows["README.md"].size, len(b"committed"))
            self.assertEqual((rows["tool/data.exe"].size, rows["tool/data.exe"].sha256), (4321, sha))

    def test_zip_and_manifest_member_digests(self):
        with tempfile.TemporaryDirectory() as task:
            root = Path(task)
            f = root / "fixture.zip"
            with zipfile.ZipFile(f, "x") as out:
                out.writestr("AI-Portable/说明.md", b"verified")
            with f.open("rb") as stream:
                sha = hashlib.file_digest(stream, "sha256").hexdigest()
            manifest = {"说明.md": {"size": 8, "sha256": hashlib.sha256(b"verified").hexdigest()}}
            self.assertEqual(AUDIT["check_archive"](f, sha, manifest), sha)
            with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
                AUDIT["check_archive"](f, "c" * 64, manifest)
            with self.assertRaisesRegex(ValueError, "paths differ"):
                AUDIT["check_archive"](f, sha, {})
            manifest["说明.md"]["sha256"] = "b" * 64
            with self.assertRaisesRegex(ValueError, "member digest differs"):
                AUDIT["check_archive"](f, sha, manifest)

    def test_manifest_metadata_is_not_ambiguous(self):
        with self.assertRaisesRegex(ValueError, "Duplicate manifest"):
            AUDIT["strict_json"](b'{"files":{},"files":{}}')
        before = AUDIT["kind"]("tool/example.dll")
        self.assertEqual(before, "native")
        self.assertEqual(AUDIT["scope"]("tool/python/Lib/site-packages/pip/foo.py"),
                         "python-wheels")


if __name__ == "__main__":
    unittest.main()
