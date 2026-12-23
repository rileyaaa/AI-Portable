"""Offline acceptance, local Git LFS round trip and release refusal tests."""
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
P = runpy.run_path(str(ROOT / "ci/ai-upgrade/promote.py"))
R = runpy.run_path(str(ROOT / "ci/ai-upgrade/release.py"))
git, up = P["git"], P["up"]


class TestPromotion(unittest.TestCase):
    def test_only_complete_upgrade(self):
        plan = {"base": "1" * 40}
        r = {"sources": plan, "classification": "upgrade", "base": plan["base"],
             "schema": 1, "manual_not_tested": list(up["SYNTHETIC"]),
             "tests": dict.fromkeys(up["TESTS"], "PASS"), "candidate_commit": "2" * 40,
             "proposed_owner_inventory_sha256": "b" * 64}
        P["validate"](r, plan, plan["base"])
        for delta in ({"tests": {}}, {"classification": "baseline"}, {"base": "3"*40},
                      {"manual_not_tested": []}, {"proposed_owner_inventory_sha256": "fake"}):
            with self.assertRaises(ValueError):
                P["validate"]({**r, **delta}, plan, plan["base"])

    def test_local_lfs_and_single_promotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            root.mkdir()
            bare = Path(tmp) / "store.git"
            git(root, "init", "--bare", "-q", "-b", "main", str(bare))
            git(root, "init", "-q", "-b", "main")
            git(root, "config", "user.name", "test")
            git(root, "config", "user.email", "test@example.invalid")
            git(root, "lfs", "install", "--local")
            git(root, "remote", "add", "origin", str(bare))
            (root / P["LOCK"]).parent.mkdir(parents=True)
            (root / P["RECORD"]).parent.mkdir(parents=True)
            (root / P["LOCK"]).write_text("old")
            (root / ".gitattributes").write_text("*.exe filter=lfs diff=lfs merge=lfs -text\n")
            (root / "cli.exe").write_bytes(b"old")
            git(root, "add", ".")
            git(root, "commit", "-qm", "base")
            git(root, "push", "-q", "origin", "main")
            git(root, "checkout", "--detach", "-q")
            base = up["head"](root)
            plan = {"base": base, "codex": {"version": "2.1.0"}, "google": {"version": "2.2.0"}}
            data = b"not executable"
            paths = up["stage"](root, plan, {"cli.exe": data})
            row = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "lfs": True}
            receipt = {"sources": plan, "tracked_changes": {"cli.exe": row},
                       "base": base, "candidate_commit": up["head"](root),
                       "proposed_owner_inventory_sha256": "a"*64}
            raw = json.dumps(receipt).encode()
            with self.assertRaisesRegex(ValueError, "Rebuilt candidate"):
                P["promote"](root, {**receipt, "candidate_commit": base}, raw, paths, Path(tmp)/"bad")
            self.assertEqual(P["remote"](root), base)
            sha = P["promote"](root, receipt, raw, paths, Path(tmp)/"cache")
            self.assertEqual(P["remote"](root), sha)
            self.assertEqual(git(root, "rev-parse", sha+"^"), base)
            self.assertEqual(git(root, "show", sha+":"+P["RECORD"], raw=True), raw)
            self.assertEqual(git(root, "show", sha+":"+P["LOCK"]), "a"*64)
            with self.assertRaisesRegex(ValueError, "main advanced"):
                P["promote"](root, receipt, raw, paths, Path(tmp)/"retry")

    def test_existing_draft_or_tag_is_never_reused(self):
        owner = R["owner"]
        for responses in (([{"name": "old", "tag_name": owner.TAG}],), ([], {"object": {}})):
            with patch.object(owner, "request", side_effect=responses) as request:
                with self.assertRaises(ValueError):
                    owner.fresh()
                self.assertTrue(all(not c.kwargs.get("method") for c in request.call_args_list))


if __name__ == "__main__":
    unittest.main()
