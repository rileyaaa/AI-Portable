"""Offline release transactions; no GitHub, tokens or real asset bytes."""
from copy import deepcopy
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
M = runpy.run_path(str(ROOT / ".github/maintenance/owner-refresh.py"))
G = M["parse_note"].__globals__
OLD, CANON, PATH, ZIP = (M[k] for k in ("OLD", "CANON", "PATH", "ZIP"))
ORIGINAL = "A synthetic release body from the initial RC."


def mock_asset(name, ident, size, sha):
    return {"name": name, "id": ident, "state": "uploaded", "size": size, "digest": "sha256:" + sha}


class Server:
    def __init__(self):
        self.release = {"id": M["RELEASE_ID"], "name": M["TITLE"], "tag_name": M["TAG"],
                        "target_commitish": M["TAG_COMMIT"], "draft": False, "immutable": False,
                        "prerelease": False, "body": ORIGINAL,
                        "assets": [mock_asset(n, *i) for n, i in OLD.items()]}
        self.writes = []
        self.counter = 0
        self.fail_at = None
        self.fail_after_apply = False
        self.forced_ref = M["TAG_COMMIT"]
        self.fail_download = None

    def digest(self, asset, value):
        if asset["id"] == self.fail_download:
            self.fail_download = None
            raise IOError("simulated readback failure")
        if value != asset["digest"][7:]:
            raise AssertionError("The receipt digest differs")

    def api(self, url, method="GET", body=None, upload=None):
        if method == "GET":
            if url == PATH:
                return deepcopy(self.release)
            if url == "/git/ref/tags/" + M["TAG"]:
                return {"object": {"sha": self.forced_ref, "type": "commit"}}
            raise AssertionError("unexpected read")
        self.counter += 1
        failure = self.fail_at == self.counter
        if failure and not self.fail_after_apply:
            raise IOError("simulated rejected mutation")
        self.writes.append((method, url))
        if method == "POST" and url.startswith(PATH + "/assets?name=") and upload:
            name = url.split("name=", 1)[1]
            if name in {a["name"] for a in self.release["assets"]}:
                raise AssertionError("duplicate asset name")
            payload = upload.read()
            new = mock_asset(name, 901000000 + self.counter, len(payload), hashlib.sha256(payload).hexdigest())
            self.release["assets"].append(new)
            value = deepcopy(new)
        elif method == "PATCH" and url.startswith("/releases/assets/") and set(body) == {"name"}:
            new, = [a for a in self.release["assets"] if a["id"] == int(url.rsplit("/", 1)[1])]
            if body["name"] in {a["name"] for a in self.release["assets"] if a is not new}:
                raise AssertionError("canonical name already in use")
            new["name"] = body["name"]
            value = deepcopy(new)
        elif method == "PATCH" and url == PATH and set(body) == {"body"}:
            self.release["body"] = body["body"]
            value = deepcopy(self.release)
        else:
            raise AssertionError("forbidden mutation in test: " + method + " " + url)
        if failure:
            raise IOError("simulated applied write with lost API response")
        return value

    def canonical_ids(self):
        return {a["name"]: a["id"] for a in self.release["assets"] if a["name"] in CANON}


class RefreshTests(unittest.TestCase):
    def setUp(self):
        old = patch.dict(G, OLD_NOTES=hashlib.sha256(ORIGINAL.encode()).hexdigest())
        old.start()
        self.addCleanup(old.stop)
        d = tempfile.TemporaryDirectory(prefix="private-rc-sim-")
        self.addCleanup(d.cleanup)
        self.paths = {}
        self.hashes = {}
        for i, n in enumerate(CANON):
            p = Path(d.name) / n
            p.write_bytes(f"inert asset {i}\n".encode())
            self.paths[n] = p
            self.hashes[n] = hashlib.sha256(p.read_bytes()).hexdigest()

    def session(self):
        srv = Server()
        return srv, M["Session"](srv.api, lambda: None, srv.digest)

    def expect_old(self, srv):
        self.assertEqual(srv.canonical_ids(), {n: i[0] for n, i in OLD.items()})
        self.assertEqual(srv.release["body"], ORIGINAL)

    def test_forward_then_owner_rollback_keeps_original_ids_and_new_trio(self):
        srv, s = self.session()
        s.replace(self.paths, self.hashes, "123")
        self.assertEqual(len(srv.release["assets"]), 6)
        self.assertTrue(all(srv.canonical_ids()[n] != OLD[n][0] for n in CANON))
        self.assertTrue(s.get()[2])
        self.assertIn(M["SOURCE"], srv.release["body"])
        self.assertIn(M["TAG_COMMIT"], srv.release["body"])
        s.rollback()
        self.assertEqual(len(srv.release["assets"]), 6)
        self.expect_old(srv)
        s.rollback()
        self.expect_old(srv)

    def test_every_switch_mutation_can_fail_before_or_after_application(self):
        for failed_write in range(4, 12):
            for after in (False, True):
                with self.subTest(failed_write=failed_write, after=after):
                    srv, s = self.session()
                    srv.fail_at, srv.fail_after_apply = failed_write, after
                    with self.assertRaises(IOError):
                        s.replace(self.paths, self.hashes, "123")
                    self.expect_old(srv)
                    self.assertEqual(len(srv.release["assets"]), 6)

    def test_staging_failure_does_not_rename_original(self):
        for failed_write in (1, 2, 3):
            for after in (False, True):
                with self.subTest(failed_write=failed_write, after=after):
                    srv, s = self.session()
                    srv.fail_at, srv.fail_after_apply = failed_write, after
                    with self.assertRaises(IOError):
                        s.replace(self.paths, self.hashes, "123")
                    self.expect_old(srv)
                    self.assertTrue(all(m == "POST" for m, _ in srv.writes))

    def test_resume_owner_rollback_after_hard_stop_each_switch_boundary(self):
        for interrupted in range(4, 12):
            with self.subTest(interrupted=interrupted):
                srv, _ = self.session()
                api = srv.api
                def crash_after_write(*args, **kwargs):
                    result = api(*args, **kwargs)
                    if srv.counter == interrupted and kwargs.get("method", "GET") != "GET":
                        raise SystemExit(79)
                    return result
                a = M["Session"](crash_after_write, lambda: None, srv.digest)
                with self.assertRaises(SystemExit):
                    a.replace(self.paths, self.hashes, "123")
                M["Session"](api, lambda: None, srv.digest).rollback()
                self.expect_old(srv)

    def test_original_digest_wrong_release_id_or_tag_abort_before_writes(self):
        def wrong_old(s): s.release["assets"][0]["digest"] = "sha256:" + "0" * 64
        def wrong_id(s): s.release["id"] += 1
        def wrong_tag(s): s.forced_ref = "bad"
        def wrong_title(s): s.release["name"] = "Other"
        def immutable(s): s.release["immutable"] = True
        def changed_notes(s): s.release["body"] += " owner edit"
        for change in (wrong_old, wrong_id, wrong_tag, wrong_title, immutable, changed_notes):
            with self.subTest(change=change.__name__):
                srv, s = self.session()
                change(srv)
                with self.assertRaises(ValueError):
                    s.replace(self.paths, self.hashes, "123")
                self.assertEqual(srv.writes, [])

    def test_unverified_stage_or_old_byte_readback_mismatch_stops(self):
        srv, s = self.session()
        srv.fail_download = OLD[ZIP][0]
        with self.assertRaises(IOError):
            s.replace(self.paths, self.hashes, "123")
        self.assertEqual(srv.writes, [])
        srv.release["assets"].append(mock_asset(ZIP + M["NEW_SUFFIX"], 1, 121, "0" * 64))
        with self.assertRaises(ValueError):
            s.replace(self.paths, self.hashes, "123")
        self.assertEqual(srv.writes, [])
        self.expect_old(srv)

    def test_write_jobs_cannot_run_in_read_only_mode(self):
        yml = (ROOT / ".github/workflows/owner-refresh.yml").read_text(encoding="utf-8")
        for literal in ("workflow_dispatch:", "needs: preflight", "inputs.mode == 'replace'",
                        "inputs.mode == 'rollback'", "default: preflight", M["SOURCE"],
                        "TESTED_SUMS:"):
            self.assertIn(literal, yml)
        self.assertNotIn("upload-artifact", yml)
        self.assertNotIn("\n  push:", yml)
        self.assertNotIn("\n  schedule:", yml)
        readonly = yml.split("\n  preflight:", 1)[1].split("\n  replace:", 1)[0]
        self.assertNotIn("contents: write", readonly)
        checkout = readonly.split("          sparse-checkout: |\n", 1)[1].split("\n          sparse-checkout-cone-mode:", 1)[0]
        expected = {".github/maintenance/owner-preview.py", ".github/maintenance/owner-refresh.py",
                    ".github/workflows/owner-refresh.yml", "tests/test_owner_refresh.py",
                    "tests/test_google_backup_original_gone.py"}
        self.assertEqual({p.strip() for p in checkout.splitlines()}, expected)
        self.assertIn("needs.preflight.result == 'success'", yml)
        before_mutations = yml.split("\n  replace:", 1)[0]
        self.assertIn("test_google_backup_original_gone.py refresh-source", before_mutations)

    def test_exact_accepted_github_windows_receipt(self):
        # Minimal fields transcribed from the actual read-only run and jobs API, not code-generated names.
        expected_run = {
            "id": 50251555883,
            "workflow_id": 451182084,
            "head_sha": "bdd2b0e685f4caac5d25f821d8877d13ba0641de",
            "head_branch": "main",
            "path": ".github/workflows/ai-windows.yml",
            "event": "workflow_dispatch",
            "conclusion": "success",
            "status": "completed",
            "run_attempt": 1,
            "actor": {
                "id": 122988789
            },
            "triggering_actor": {
                "id": 122988789
            },
            "repository": {
                "id": 1426337408,
                "private": True
            },
            "head_repository": {
                "id": 1426337408,
                "private": True
            }
        }
        expected_jobs = [
            {
                "id": 154987908246,
                "run_id": 50251555883,
                "name": "windows-agy-recovery",
                "status": "completed",
                "conclusion": "success",
                "steps": [
                    {
                        "name": "Verify exact LFS inputs and build the owner's ZIP locally only",
                        "status": "completed",
                        "conclusion": "success"
                    },
                    {
                        "name": "Compare real Windows BAT paths against the already-published RC (no upload)",
                        "status": "completed",
                        "conclusion": "success"
                    },
                    {
                        "name": "Native Windows DPAPI (synthetic login files only) and focused regressions",
                        "status": "completed",
                        "conclusion": "success"
                    }
                ]
            },
            {
                "id": 154987910164,
                "run_id": 50251555883,
                "name": "windows-public",
                "status": "completed",
                "conclusion": "skipped",
                "steps": []
            },
            {
                "id": 154987910531,
                "run_id": 50251555883,
                "name": "windows",
                "status": "completed",
                "conclusion": "skipped",
                "steps": []
            }
        ]
        def verify(run, jobs):
            def api(path):
                if path == "/actions/runs/50251555883":
                    return run
                if path == "/actions/runs/50251555883/jobs?filter=latest&per_page=100":
                    return {"jobs": jobs}
                raise AssertionError("unexpected repository query")
            M["verify_prior"](api)
        verify(expected_run, expected_jobs)
        for step in range(3):
            changed = deepcopy(expected_jobs)
            changed[0]["steps"][step]["conclusion"] = "skipped"
            with self.assertRaises(ValueError):
                verify(expected_run, changed)
        changed = deepcopy(expected_jobs)
        changed[0]["name"] = "unrelated-success"
        with self.assertRaises(ValueError):
            verify(expected_run, changed)
        with self.assertRaises(ValueError):
            verify(dict(expected_run, workflow_id=1), expected_jobs)

    def test_without_owner_or_repo_lease_no_mutations(self):
        srv, _ = self.session()
        def denied():
            raise ValueError("no owner or repo lease")
        s = M["Session"](srv.api, denied, srv.digest)
        with self.assertRaises(ValueError):
            s.replace(self.paths, self.hashes, "123")
        self.assertEqual(srv.writes, [])


if __name__ == "__main__":
    unittest.main()
