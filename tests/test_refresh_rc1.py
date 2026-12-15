"""Offline only: synthetic GitHub release API, never a real upload."""
from pathlib import Path
import hashlib
import importlib.util
import tempfile
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("refresh", ROOT / ".github/maintenance/refresh-rc1.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
SHA = "b" * 40
RUN = "123456789"


class Refresh(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.files = {n: Path(d.name) / n for n in rc.PREVIOUS}
        for n, p in self.files.items():
            p.write_text(n, encoding="utf8")
        self.hashes = {n: rc.owner["digest"](p) for n, p in self.files.items()}
        self.old, self.new = rc.descriptions(SHA, RUN, self.hashes[rc.ZIP])
        self.notes = self.old
        self.assets = {r[0]: self.item(n, r) for n, r in rc.PREVIOUS.items()}
        self.mutations = 0
        self.checks = 0
        self.revised_gets = set()
        self.bad_stage = False
        self.fail_after = None
        self.delayed_read = False
        self.ref = rc.ORIGINAL
        self.wrong_id = False
        self.guards = []
        self.enterContext(patch.object(rc, "request", self.api))
        self.enterContext(patch.dict(rc.owner, guard=self.guards.append, readback=self.read))
        self.enterContext(patch.object(rc.subprocess, "run", self.discard))
        self.enterContext(patch.object(rc.time, "sleep"))

    def item(self, n, r):
        return {"name": n, "state": "uploaded", "id": r[0], "size": r[1], "digest": "sha256:" + r[2]}

    def api(self, path, method="GET", body=None, upload=None):
        if method == "GET":
            if path == "/git/ref/tags/" + rc.TAG:
                return {"object": {"type": "commit", "sha": self.ref}}
            if path == "/releases/latest":
                return {"id": 1}
            if path.startswith("/releases/assets/"):
                return dict(self.assets[int(path.split("/")[-1])])
            self.assertIn(path, [rc.API, "/releases/tags/" + rc.TAG])
            items = list(self.assets.values())
            if self.notes == self.new and len(items) == 6:
                self.revised_gets.add(path)
            if self.delayed_read and len(items) == 6:
                items = items[:-1]
                self.delayed_read = False
            return {"id": 3 if self.wrong_id else rc.RELEASE, "tag_name": rc.TAG,
                    "target_commitish": rc.ORIGINAL, "name": rc.LABEL,
                    "draft": False, "immutable": False, "prerelease": True,
                    "body": self.notes, "assets": items}
        self.mutations += 1
        if method == "POST":
            self.assertTrue(path.startswith(rc.API + "/assets?name=pending-" + RUN + "-"))
            n = Path(upload.name).name
            i = 400 + len(self.assets)
            payload = upload.read()
            digest = hashlib.sha256(payload).hexdigest()
            if self.bad_stage:
                digest = digest[:-1] + ("0" if digest[-1] != "0" else "1")
            self.assets[i] = self.item(path.split("=")[1], (i, len(payload), digest))
            return dict(self.assets[i])
        self.assertEqual(method, "PATCH")
        self.assertEqual(self.checks, 3)
        if path == rc.API:
            self.assertEqual(set(body), {"body", "make_latest"})
            self.assertEqual(body["make_latest"], "false")
            self.notes = body["body"]
            result = {}
        else:
            self.assertEqual(set(body), {"name"})
            self.assertTrue(path.startswith("/releases/assets/"))
            self.assertNotIn(body["name"], {a["name"] for a in self.assets.values()})
            i = int(path.split("/")[-1])
            self.assets[i]["name"] = body["name"]
            result = dict(self.assets[i])
        if self.mutations == self.fail_after:
            raise TimeoutError("Acknowledgement lost")
        return result

    def read(self, item, expected):
        self.assertEqual(rc.identity(item)[2], expected)
        self.checks += 1
        if self.fail_after == "read":
            raise ValueError("Readback failed")

    def discard(self, cmd, check):
        self.assertTrue(check)
        self.assertEqual(cmd[:5], ["gh", "api", "--silent", "--method", "DELETE"])
        self.assertTrue(cmd[5].startswith("repos/" + rc.REPO + "/releases/assets/"))
        target = int(cmd[5].split("/")[-1])
        if target in {r[0] for r in rc.PREVIOUS.values()}:
            self.assertEqual(self.revised_gets, {rc.API, "/releases/tags/" + rc.TAG})
            self.assertEqual(self.notes, self.new)
            self.assertEqual(self.checks, 3)
            self.assertEqual({v["name"]: rc.identity(v)[2] for v in self.assets.values()
                              if v["name"] in rc.PREVIOUS}, self.hashes)
        old = self.assets.pop(target)
        self.assertTrue(old["name"].startswith(("pending-" + RUN + "-", "original-" + RUN + "-")))

    def run_swap(self):
        rc.swap(SHA, RUN, self.files, self.hashes)

    def test_success_with_lag(self):
        self.delayed_read = True
        self.run_swap()
        self.assertFalse(self.delayed_read)
        self.assertEqual(self.notes, self.new)
        self.assertTrue(SHA in self.notes and rc.ORIGINAL in self.notes)
        self.assertEqual({v["name"]: rc.identity(v)[2] for v in self.assets.values()}, self.hashes)
        self.assertEqual(set(self.guards), {SHA})

    def test_preserve_original_on_readback_failure(self):
        self.fail_after = "read"
        with self.assertRaisesRegex(ValueError, "Readback failed"):
            self.run_swap()
        rc.verify(rc.PREVIOUS, self.old)

    def test_rollback_each_lost_patch_receipt(self):
        for i in range(4, 11):
            with self.subTest(i=i):
                self.mutations = self.checks = 0
                self.fail_after = i
                with self.assertRaises(TimeoutError):
                    self.run_swap()
                rc.verify(rc.PREVIOUS, self.old)

    def test_reject_wrong_identity(self):
        for field, value in (("wrong_id", True), ("ref", SHA), ("notes", "modified")):
            previous = getattr(self, field)
            setattr(self, field, value)
            with self.assertRaises(ValueError):
                self.run_swap()
            setattr(self, field, previous)
            self.assertEqual(self.mutations, 0)

    def test_reject_last_digit_change_in_original_or_staged_digest(self):
        for i, _, sha in rc.PREVIOUS.values():
            self.assets[i]["digest"] = "sha256:" + sha[:-1] + ("0" if sha[-1] != "0" else "1")
            with self.assertRaises(ValueError):
                self.run_swap()
            self.assertEqual(self.mutations, 0)
            self.assets[i]["digest"] = "sha256:" + sha
        self.bad_stage = True
        with self.assertRaises(ValueError):
            self.run_swap()
        self.assertEqual((self.mutations, self.checks), (1, 0))
        self.assertEqual(self.notes, self.old)
        for name, record in rc.PREVIOUS.items():
            self.assertEqual(self.assets[record[0]], self.item(name, record))

    def test_manual_only(self):
        raw = (ROOT / ".github/workflows/owner-refresh-rc1.yml").read_text(encoding="utf8")
        wf = yaml.load(raw, Loader=yaml.BaseLoader)
        self.assertEqual(list(wf["on"]), ["workflow_dispatch"])
        self.assertEqual(wf["on"]["workflow_dispatch"]["inputs"]["authorized"]["default"], "false")
        self.assertEqual(wf["permissions"], {})
        for name, job in wf["jobs"].items():
            self.assertEqual(job["permissions"], {"contents": {"targeted": "read", "replace": "write"}[name]})
            for marker in (rc.REPO, "workflow_dispatch", "github.event.repository.private",
                           "refs/heads/main", "1426337408", "122988789", "github.triggering_actor"):
                self.assertIn(marker, job["if"])
        self.assertEqual(wf["jobs"]["replace"]["needs"], "targeted")
        self.assertIn("&& inputs.authorized &&", wf["jobs"]["replace"]["if"])
        targeted = wf["jobs"]["targeted"]
        self.assertNotIn("inputs.authorized", targeted["if"])
        smoke, build = targeted["steps"][-2:]
        self.assertNotIn("if", smoke)
        self.assertIn("tests/test_rc1_bundle.py --preflight", smoke["run"])
        self.assertIn("$bat -or $LASTEXITCODE", smoke["run"])
        self.assertEqual(build["if"], "success() && inputs.authorized")
        self.assertIn("needs.targeted.result == 'success'", wf["jobs"]["replace"]["if"])
        self.assertIn("needs.targeted.outputs.digest != ''", wf["jobs"]["replace"]["if"])
        self.assertIn("tool/package-release.py", build["run"])
        self.assertNotIn("upload-artifact", raw)
        self.assertNotIn("secrets.", raw)
        self.assertEqual(raw.count("GH_TOKEN:"), 1)


if __name__ == "__main__":
    unittest.main()
