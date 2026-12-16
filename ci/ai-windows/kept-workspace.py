"""Verify the actual cache reset walker on a disposable linked project."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


RESET = runpy.run_path(str(Path(__file__).resolve().parents[2] / "tool/portable-reset.py"))


class KeptWorkspace(unittest.TestCase):
    def test_linked_dependency_is_retained_or_checked_by_selection(self):
        with tempfile.TemporaryDirectory(prefix="portable-keep-") as folder:
            root = Path(folder).resolve() / "AI 中文项目"
            work = root / "work"
            dependency = work / "packages/dependency"
            dependency.mkdir(parents=True)
            content = dependency / "source.txt"
            sentinel = b"original workspace source"
            content.write_bytes(sentinel)
            link = work / "vendored-link"
            if os.name == "nt":
                subprocess.run([os.environ["ComSpec"], "/d", "/c", "mklink", "/j", str(link), str(dependency)],
                               check=True, capture_output=True)
            else:
                link.symlink_to(dependency, target_is_directory=True)
            try:
                cache = root / "tmp/cache.txt"
                log = root / "logs/debug.txt"
                for path in (cache, log):
                    path.parent.mkdir()
                    path.write_text("discard", encoding="utf-8")
                approved = RESET["plan"](root, {}, {"work"}, "")
                snapshot, restore, remove, dirs = approved
                self.assertNotIn("work/vendored-link", snapshot)
                self.assertEqual((restore, remove, sorted(dirs)), ([], ["logs/debug.txt", "tmp/cache.txt"], ["logs", "tmp"]))
                # Choosing to wipe work still fails before any deletion.
                with self.assertRaises(RESET["Stop"]):
                    RESET["plan"](root, {}, set(), "")
                self.assertTrue(cache.is_file() and log.is_file())
                RESET["apply_plan"](root, {}, approved)
                self.assertFalse(cache.exists() or log.exists())
                self.assertTrue(link.is_dir())
                self.assertEqual(content.read_bytes(), sentinel)
                self.assertEqual((link / "source.txt").read_bytes(), sentinel)
                self.assertFalse(any(RESET["plan"](root, {}, {"work"}, "")[1:]))
            finally:
                (link.rmdir if os.name == "nt" else link.unlink)()
            print("PASS retained project skipped; cleanable files removed; selected project still checked", flush=True)


if __name__ == "__main__":
    unittest.main()
