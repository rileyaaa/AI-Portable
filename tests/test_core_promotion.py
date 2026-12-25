"""Offline acceptance, local Git LFS round trip and release refusal tests."""
import hashlib
import json
import os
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
    def test_candidate_receipt_uses_its_own_filename(self):
        info = {"sha256": "1" * 64, "size": 9000}
        receipt = {"sources": {"codex": {"version": "0.180.0"}, "google": {"version": "1.6.3"}},
                   "package": {"AI-Portable-candidate-codex-0.180.0-agy-1.6.3-windows-x64.zip": info,
                               "SHA256SUMS": {}, "release-manifest.json": {}}}
        self.assertEqual(R["tested_archive"](receipt), info)
        receipt["sources"]["google"]["version"] = "1.6.4"
        with self.assertRaisesRegex(ValueError, "asset set"):
            R["tested_archive"](receipt)

    def test_allow_only_exact_google_backup_pin_when_advancing(self):
        pack = runpy.run_path(str(ROOT / "tool/package-release.py"))
        previous = (ROOT / pack["AGY_BACKUP"]).read_bytes()
        old = pack["AGY_PIN"]["version"]
        major, minor, patch_number = old.split(".")
        new = f"{major}.{minor}.{int(patch_number)+1}"
        advanced = pack["advance_backup_versions"](previous, old, new)
        with self.assertRaises(ValueError):
            pack["advance_backup_versions"](previous, old, old)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            git(source, "init", "-q")
            git(source, "config", "user.name", "test")
            git(source, "config", "user.email", "test@example.invalid")
            g = pack["AGY_MEMBER"]
            lock = pack["AGY_LOCK"]
            helper = pack["AGY_BACKUP"]
            for name, data in ((g, b"old"), (lock, json.dumps({"version":old}).encode()),
                               (P["LOCK"], b"pinned"), (helper, previous)):
                (source / name).parent.mkdir(exist_ok=True, parents=True)
                (source / name).write_bytes(data)
            git(source, "add", ".")
            git(source, "commit", "-qm", "old")
            base = up["head"](source)
            for invalid in (False, True):
                git(source, "checkout", "--detach", "-q", base)
                (source / helper).write_bytes(advanced + (b"# unreviewed change" if invalid else b""))
                (source / lock).write_text(json.dumps({"version":new}))
                (source / g).write_bytes(b"candidate")
                git(source, "commit", "-qam", "update")
                def check():
                    return pack["candidate_baseline_inventory"](source, {g: {}, helper: {}, lock: {}},
                                                                base, up["head"](source))
                with patch.dict(pack["AGY_PIN"], version=new):
                    if invalid:
                        with self.assertRaisesRegex(ValueError, "beyond the version entry"):
                            check()
                    else:
                        self.assertEqual(check()[helper]["sha256"], hashlib.sha256(previous).hexdigest())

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

    def test_reviewed_adapter_only_upgrade(self):
        pack = runpy.run_path(str(ROOT / up["PACKAGER"]))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            root.mkdir()
            bare = Path(tmp) / "store.git"
            git(root, "init", "--bare", "-q", "-b", "main", str(bare))
            git(root, "init", "-q", "-b", "main")
            git(root, "config", "user.name", "test")
            git(root, "config", "user.email", "test@example.invalid")
            git(root, "remote", "add", "origin", str(bare))
            for rel in [P["LOCK"], P["RECORD"], up["PACKAGER"]]:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((ROOT / rel).read_bytes())
            if not up["pending_adapter"](root):
                # A later release already consumed this one-time transition.
                self.assertNotEqual((root / P["LOCK"]).read_text().strip(), pack["SETTINGS_BASE"])
                return
            git(root, "add", ".")
            git(root, "commit", "-qm", "base")
            git(root, "push", "-q", "origin", "main")
            git(root, "checkout", "--detach", "-q")
            base = up["head"](root)
            plan = {"base":base}
            for kind, v in (("codex", pack["AI_CODEX_VERSION"]), ("google", pack["AGY_PIN"]["version"])):
                plan[kind] = {"version":v, "old_version":v}
            updates = up["make_updates"](root, Path(tmp), plan, None)
            self.assertEqual(list(updates), [up["PACKAGER"]])
            data = updates[up["PACKAGER"]]
            self.assertIn(b"-portable.3-rc.1", data)
            paths = up["stage"](root, plan, updates)
            # Fixture for the reviewed transition. The native pristine check separately
            # compares every real ZIP member here against its source (including LFS).
            delta = pack["settings_delta"](ROOT)
            files = {name: row[1] for name, row in delta.items()}
            baseline = pack["candidate_baseline_inventory"](root, files, base, up["head"](root))
            old = pack["reviewed_settings_baseline"](ROOT, baseline, pack["SETTINGS_BASE"])
            self.assertEqual(old, {k:v[0] for k,v in delta.items() if v[0] is not None})
            self.assertGreater(len(files), len(old))
            for key in files:
                with self.assertRaises(ValueError):
                    pack["reviewed_settings_baseline"](ROOT, {**files, key:{}}, pack["SETTINGS_BASE"])
            row = {"size":len(data), "sha256":hashlib.sha256(data).hexdigest()}
            receipt = {"sources":plan, "tracked_changes":{up["PACKAGER"]:row},
                       "base":base, "candidate_commit":up["head"](root),
                       "proposed_owner_inventory_sha256":"b"*64}
            sha = P["promote"](root, receipt, json.dumps(receipt).encode(), paths, Path(tmp)/"cache")
            git(root, "checkout", "--detach", "-q", sha)
            self.assertFalse(up["pending_adapter"](root))
            self.assertEqual(up["make_updates"](root, Path(tmp), plan, None), {})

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

    def test_strict_same_version_reseal_and_exact_manual_release_context(self):
        # Entirely local synthetic bare repository; never run a release or
        # claim the dummy receipt is real Windows evidence.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            root = folder / "source"
            root.mkdir()
            git(root, "init", "-q", "-b", "main")
            git(root, "config", "user.name", "test")
            git(root, "config", "user.email", "test@example.invalid")
            remote = folder / "remote.git"
            git(root, "init", "--bare", "-q", "-b", "main", str(remote))
            git(root, "remote", "add", "origin", str(remote))
            approved = "b"*64
            tag = "v0.180.0-portable.3-rc.1"
            for rel, data in (
                    (P["LOCK"], (approved + "\n").encode()),
                    (P["RECORD"], b'{"previous":true}\n'),
                    (up["PACKAGER"], ("OWNER_TAGS = {'r3': " + repr(tag) + "}\n").encode()),
                    ("product.txt", b"unchanged fixture")):
                f = root / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
            git(root, "add", ".")
            git(root, "commit", "-qm", "base")
            git(root, "push", "-q", "origin", "main")
            git(root, "checkout", "--detach", "-q")
            base = up["head"](root)
            plan = {"base": base,
                    "codex": {"version": "0.180.0", "old_version": "0.180.0"},
                    "google": {"version": "1.6.4", "old_version": "1.6.4"}}
            info = {"sha256": "1"*64, "size": 9000}
            receipt = {"schema": 1, "classification": "revalidate",
                       "base": base, "candidate_commit": base, "sources": plan,
                       "tracked_changes": {}, "env_contract_pin_only": {},
                       "archive_members": 8732, "archive_members_sha256": "2"*64,
                       "proposed_owner_inventory_sha256": approved,
                       "manual_not_tested": list(up["SYNTHETIC"]),
                       "tests": dict.fromkeys(up["TESTS"], "PASS"),
                       "package": {"AI-Portable-" + tag + "-windows-x64.zip": info,
                                   "release-manifest.json": info, "SHA256SUMS": info}}
            raw = (json.dumps(receipt) + "\n").encode()
            P["validate_revalidation"](receipt, plan, base, approved, tag)
            for delta in (
                    {"tests": {k:v for k,v in receipt["tests"].items() if k != "remaining-native"}},
                    {"tests": {**receipt["tests"], "remaining-native": "FAIL"}},
                    {"classification": "baseline"}, {"candidate_commit": "a"*40},
                    {"proposed_owner_inventory_sha256": "c"*64}, {"tracked_changes": {"product.txt": info}},
                    {"env_contract_pin_only": {"product.txt": "changed"}},
                    {"catalog": {"state":"updated"}}, {"archive_members_sha256": "bad"},
                    {"package": {"wrong.zip": info}}, {"manual_not_tested":[]},
                    {"sources": {**plan, "google": {"version":"1.6.5","old_version":"1.6.4"}}}):
                with self.assertRaises((ValueError, KeyError)):
                    P["validate_revalidation"]({**receipt, **delta}, plan, base, approved, tag)
            with self.assertRaises(ValueError):
                P["validate_revalidation"](receipt, plan, base, approved, "v0.180.1-portable.3-rc.1")
            with self.assertRaisesRegex(ValueError, "receipt bytes"):
                P["reseal"](root, receipt, b'{}', plan, base, tag)
            self.assertEqual(P["remote"](root), base)
            with patch.dict(P["reseal"].__globals__, {"upload": lambda *_: self.fail("No native upload")}):
                sha = P["reseal"](root, receipt, raw, plan, base, tag)
            self.assertEqual(P["remote"](root), sha)
            self.assertEqual(git(root, "rev-parse", sha + "^"), base)
            self.assertEqual(git(root, "diff", "--name-only", base, sha), P["RECORD"])
            self.assertEqual(git(root, "show", "-s", "--format=%ct", sha),
                             git(root, "show", "-s", "--format=%ct", base))
            self.assertEqual(git(root, "show", sha + ":" + P["LOCK"]), approved)
            self.assertEqual(git(root, "show", sha + ":" + P["RECORD"], raw=True), raw)
            with self.assertRaises(ValueError):
                P["reseal"](root, receipt, raw, plan, base, tag)  # stale base
            git(root, "checkout", "--detach", "-fq", sha)
            env = dict(RELEASE_VISIBILITY="private", PUBLIC_RELEASE="false", ACCEPTED_SHA=sha,
                       DISPATCH_SHA=sha, REQUESTED_TAG=tag, GITHUB_REPOSITORY="rileyaaa/AI-Portable",
                       GITHUB_ACTOR="rileyaaa", GITHUB_REF="refs/heads/main",
                       GITHUB_EVENT_NAME="workflow_dispatch")
            with patch.dict(R["context"].__globals__, {"ROOT":root}), patch.dict(os.environ, env), \
                    patch.object(R["owner"], "TAG", tag), patch.object(R["owner"], "LABEL", "fixture"):
                actual, accepted, _ = R["context"]()
                self.assertEqual(actual, sha)
                self.assertEqual(accepted, receipt)
                self.assertEqual(R["tested_archive"](accepted), info)
                (root / "product.txt").write_text("unreviewed")
                git(root, "add", "product.txt")
                git(root, "commit", "-qm", "unexpected descendant")
                os.environ["ACCEPTED_SHA"] = up["head"](root)
                with self.assertRaises(ValueError):
                    R["context"]()

    def test_existing_draft_or_tag_is_never_reused(self):
        owner = R["owner"]
        for responses in (([{"name": "old", "tag_name": owner.TAG}],), ([], {"object": {}})):
            with patch.object(owner, "request", side_effect=responses) as request:
                with self.assertRaises(ValueError):
                    owner.fresh()
                self.assertTrue(all(not c.kwargs.get("method") for c in request.call_args_list))


if __name__ == "__main__":
    unittest.main()
