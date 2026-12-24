"""Offline negative and ordering tests; no real GitHub operations."""
from copy import deepcopy
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
m = runpy.run_path(str(ROOT / "ci/ai-upgrade/r3-runtime-adoption.py"))
BASE, CANDIDATE, TREE = "a" * 40, "b" * 40, "c" * 40
PLAN = m["plan_for"](ROOT)
EXPECTED = dict(candidate=CANDIDATE, tree=TREE,
                **dict.fromkeys(("archive_sha256", "manifest_sha256", "sums_sha256", "inventory_sha256"), "d" * 64))


class R3RuntimeAdoption(unittest.TestCase):
    def event(self):
        return {"repository": {"id": m["REPO_ID"], "full_name": m["REPO"],
                               "private": True, "owner": {"id": m["OWNER_ID"]}},
                "sender": {"id": m["OWNER_ID"]}, "inputs": {"authorization": m["AGREEMENT"]}}

    def env(self):
        return {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REPOSITORY": m["REPO"],
                "GITHUB_REF": "refs/heads/main", "GITHUB_ACTOR": "rileyaaa", "GITHUB_TRIGGERING_ACTOR": "rileyaaa",
                "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": BASE}

    def test_owner_private_manual(self):
        self.assertEqual(m["auth"](self.event(), self.env()), BASE)
        for name, value in {"GITHUB_EVENT_NAME": "push", "GITHUB_ACTOR": "writer", "GITHUB_TRIGGERING_ACTOR": "writer",
                            "GITHUB_SHA": "HEAD", "GITHUB_REPOSITORY": "rileyaaa/Portable",
                            "GITHUB_REF": "refs/tags/r3", "GITHUB_RUN_ATTEMPT": "2"}.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                m["auth"](self.event(), dict(self.env(), **{name: value}))
        for field, name, value in (("repository", "id", 7), ("repository", "private", False),
                                   ("repository", "owner", {"id": 7}), ("sender", "id", 7),
                                   ("inputs", "authorization", ""), ("inputs", "install", True)):
            event = self.event()
            event[field][name] = value
            with self.subTest(field=field, name=name), self.assertRaises(ValueError):
                m["auth"](event, self.env())

    def test_manifest_owner_delta_frozen(self):
        # The one-shot runtime adoption completed at df4bd8f. Later
        # adapter changes may change the current packager, not its recorded
        # historical before/after digest or adopted byte mapping.
        self.assertFalse((ROOT / ".github/workflows/r3-runtime-adoption.yml").exists())
        packager = runpy.run_path(str(ROOT / m["PACKAGER"]))
        delta = packager["settings_delta"](ROOT)
        for name, row in PLAN["members"].items():
            self.assertEqual(delta[name], row)
        after = (ROOT / m["PACKAGER"]).read_bytes()
        self.assertEqual(len(PLAN["members"]), 75)
        self.assertIn("tool/node/node.exe", PLAN["members"])
        self.assertNotIn("tool/python/python314._pth", PLAN["members"])
        self.assertNotIn("tool/python/vcruntime140.dll", PLAN["members"])
        self.assertTrue(all(n.startswith(("tool/node/", "tool/python/")) or n == m["RUNTIME"] for n in PLAN["members"]))
        with self.assertRaises(ValueError):
            m["packager_update"](after, PLAN["members"])

    def test_exact_delta_round_trip_and_member_drift(self):
        pkg = runpy.run_path(str(ROOT / m["PACKAGER"]))
        delta = pkg["settings_delta"](ROOT)
        self.assertEqual(len(delta), 102)
        current = {k: v[1] for k, v in delta.items()}
        previous = {k: v[0] for k, v in delta.items() if v[0] is not None}
        baseline = pkg["reviewed_settings_baseline"]
        self.assertEqual(baseline(ROOT, current, pkg["SETTINGS_BASE"]), previous)
        self.assertIs(baseline(ROOT, current, "rotated"), current)
        self.assertEqual(current, {k: v[1] for k, v in delta.items()})
        for name in ("SKILLS.md", "tool/portable-reset.py", "tool/node/node.exe"):
            changed = dict(current)
            del changed[name]
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Unreviewed"):
                baseline(ROOT, changed, pkg["SETTINGS_BASE"])

    def test_delta_rejects_duplicate_or_replaced_records(self):
        pkg = runpy.run_path(str(ROOT / m["PACKAGER"]))
        rel = "ci/ai-release/r3-package-delta.json"
        self.assertEqual(pkg["customer_files"]([rel, m["PLAN"]])[0], [])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in (m["PLAN"], rel):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes((ROOT / path).read_bytes())
            settings = json.loads((root / rel).read_bytes())
            settings["README.md"][0]["size"] += 1
            for raw, message in ((json.dumps(settings), "Unreviewed"),
                                 ('{"x":1,"x":2}', "Duplicate"),
                                 ('{"tool/node/node.exe":[]}', "Overlapping")):
                (root / rel).write_text(raw, encoding="utf8")
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    pkg["settings_delta"](root)

    def test_no_write_without_exact_windows_results(self):
        run = m["approve"]
        for field, invalid in (("tree", BASE), ("candidate", BASE), ("archive_sha256", ""), ("sums_sha256", "garbage")):
            wrong = dict(EXPECTED, **{field: invalid})
            log = []
            with (self.subTest(field=field), patch.dict(os.environ, GITHUB_SHA=BASE),
                  patch.dict(run.__globals__, git=lambda *a: BASE), self.assertRaises(ValueError)):
                run(ROOT, CANDIDATE, TREE, PLAN, wrong, ROOT / "unused", get_remote=lambda x: BASE,
                    upload=lambda *args: log.append(("upload", args)))
            self.assertEqual(log, [])

    def test_push_requires_successful_lfs_readback_and_still_current_main(self):
        run = m["approve"]
        for remote_shas, lfs_error, final_ok, expected_ops in (
            ([BASE, BASE, CANDIDATE], False, True, ["parent", "lfs", "push"]),
            ([BASE, TREE], False, False, ["parent", "lfs"]),
            ([TREE], False, False, []),
            ([BASE], True, False, ["parent", "lfs"]),
        ):
            log = []
            reads = iter(remote_shas)
            def fake_git(_, *args):
                if args == ("rev-parse", "HEAD^"):
                    log.append("parent")
                    return BASE
                self.assertEqual(args, ("push", "origin", CANDIDATE + ":refs/heads/main"))
                log.append("push")
            def fake_upload(_, changes, cache):
                self.assertEqual(changes, {"tool/node/node.exe": dict(PLAN["members"]["tool/node/node.exe"][1], lfs=True)})
                log.append("lfs")
                if lfs_error:
                    raise ValueError("LFS readback mismatch")
            with (patch.dict(os.environ, GITHUB_SHA=BASE), patch.dict(run.__globals__, git=fake_git)):
                args = (ROOT, CANDIDATE, TREE, PLAN, EXPECTED, ROOT / "unused")
                kw = dict(get_remote=lambda _: next(reads), upload=fake_upload)
                if final_ok:
                    run(*args, **kw)
                else:
                    with self.assertRaises(ValueError):
                        run(*args, **kw)
            self.assertEqual(log, expected_ops)

    def test_receipt_validates_every_upgraded_member_and_all_three_files(self):
        f = m["receipt"]
        files = {path: row[1] for path, row in PLAN["members"].items()}
        manifest = {"source_commit": CANDIDATE, "package_kind": "owner-local", "archive": "standard.zip",
                    "file_count": len(files), "files": files, "inventory_sha256": "f" * 64}
        tiny_plan = dict(PLAN, package_members=len(files))
        with (TemporaryDirectory() as d, patch.dict(f.__globals__, head=lambda _: CANDIDATE,
                 git=lambda _, __, arg: BASE if arg == "HEAD^" else TREE)):
            archive, meta, sums = [Path(d) / n for n in ("standard.zip", "release-manifest.json", "SHA256SUMS")]
            archive.write_bytes(b"disposable archive bytes")
            meta.write_bytes(m["json_bytes"](manifest))
            write_sums = lambda: sums.write_bytes(b"".join(
                (m["file_record"](p)["sha256"] + "  " + p.name + "\n").encode() for p in (archive, meta)))
            write_sums()
            stats = f(ROOT, tiny_plan, archive, meta, sums, BASE)
            self.assertEqual(stats["tree"], TREE)
            archive.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                f(ROOT, tiny_plan, archive, meta, sums, BASE)
            bad = deepcopy(manifest)
            bad["files"]["tool/node/node.exe"]["size"] += 1
            meta.write_bytes(m["json_bytes"](bad))
            write_sums()
            with self.assertRaises(ValueError):
                f(ROOT, tiny_plan, archive, meta, sums, BASE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
