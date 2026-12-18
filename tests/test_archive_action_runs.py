"""Tests of the reviewed, private run-cleanup scope; no network operations."""
from copy import deepcopy
import os
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[1]
A = runpy.run_path(str(ROOT / ".github/maintenance/archive-action-runs.py"))
CANDIDATES, KEEP, Cleanup = (A[n] for n in ("CANDIDATES", "KEEP", "Cleanup"))
IDS = sorted(CANDIDATES)
SHA = "e" * 40


class Mock:
    def __init__(self):
        self.runs = {}
        self.mutations = []
        self.artifacts = {}
        self.private = True
        self.sha = SHA
        self.no_readback = None
        self.delay = {}
        for ident in KEEP | CANDIDATES.keys():
            r = {"id": ident, "repository": {"id": 1426337408}, "head_repository": {"id": 1426337408},
                 "status": "completed", "conclusion": "success"}
            if ident in CANDIDATES:
                path, workflow, head, event, attempt, _ = CANDIDATES[ident]
                r.update(path=path, workflow_id=workflow, head_sha=head, event=event,
                         run_attempt=attempt, conclusion="failure")
            self.runs[ident] = r

    def request(self, method, path):
        if method == "DELETE":
            ident = int(path.rsplit("/", 1)[-1])
            if ident not in CANDIDATES: raise AssertionError("attempt to delete a protected or unknown run")
            self.mutations.append(ident)
            if ident != self.no_readback and not self.delay.get(ident):
                self.runs.pop(ident)
            return 204, None
        assert method == "GET"
        if not path:
            return 200, {"id": 1426337408, "full_name": "rileyaaa/AI-Portable", "private": self.private,
                         "visibility": "private" if self.private else "public", "archived":False, "fork":False,
                         "owner":{"type":"User","id":122988789}, "default_branch":"main"}
        if path == "/git/ref/heads/main": return 200, {"object":{"sha":self.sha}}
        if path == "/actions/runs?per_page=1": return 200, {"total_count": len(self.runs)}
        parts = path.split("/")
        ident = int(parts[3])
        if len(parts) == 5:
            artifacts = self.artifacts.get(ident, [])
            return 200, {"total_count":len(artifacts), "artifacts":artifacts}
        if ident in self.mutations and self.delay.get(ident):
            self.delay[ident] -= 1
            if not self.delay[ident]:
                self.runs.pop(ident)
        return (200, deepcopy(self.runs[ident])) if ident in self.runs else (404, None)


class TestArchive(unittest.TestCase):
    def setup(self):
        api = Mock()
        return api, Cleanup(api.request, SHA, wait=lambda _: None)

    def test_scope_and_read_only_preview(self):
        api, svc = self.setup()
        self.assertEqual(len(IDS), 12)
        self.assertFalse(set(IDS) & KEEP)
        self.assertEqual(svc.plan()[0], tuple(IDS))
        self.assertFalse(api.mutations)

    def test_delete_confirm_after_independent_preview_and_http_404(self):
        api, preview = self.setup()
        plan = preview.plan()[1]
        api.delay[IDS[0]] = 2
        write = Cleanup(api.request, SHA, wait=lambda _: None)
        write.delete(plan)
        self.assertEqual(write.deleted, IDS)
        self.assertEqual(api.mutations, IDS)
        self.assertEqual(set(api.runs), KEEP)

    def test_already_removed_can_be_skipped_without_widening_scope(self):
        api, svc = self.setup()
        api.runs.pop(IDS[0])
        svc.delete(svc.plan()[1])
        self.assertEqual(svc.deleted, IDS[1:])
        self.assertEqual(set(api.runs), KEEP)

    def test_pending_or_rerun_or_artifact_never_partially_deletes_set(self):
        for mutation in ("pending", "attempt", "artifact", "new_branch", "public", "missing_proof"):
            with self.subTest(mutation=mutation):
                api, svc = self.setup()
                approved = svc.plan()[1]
                ident = IDS[-1]
                if mutation == "pending": api.runs[ident]["status"] = "in_progress"
                if mutation == "attempt": api.runs[ident]["run_attempt"] += 1
                if mutation == "artifact": api.artifacts[ident] = [{"id":17}]
                if mutation == "new_branch": api.sha = "3" * 40
                if mutation == "public": api.private = False
                if mutation == "missing_proof": api.runs.pop(CANDIDATES[ident][-1])
                with self.assertRaises(ValueError):
                    svc.delete(approved)
                self.assertFalse(api.mutations)

    def test_preview_receipt_explicit_and_no_different_plan(self):
        api, svc = self.setup()
        real = svc.plan()[1]
        api.runs.pop(IDS[-1])
        with self.assertRaises(ValueError):
            svc.delete(real)
        self.assertFalse(api.mutations)

    def test_stop_once_an_acknowledged_delete_does_not_read_back(self):
        api, svc = self.setup()
        api.no_readback = IDS[1]
        with self.assertRaisesRegex(ValueError, "404"):
            svc.delete(svc.plan()[1])
        self.assertEqual(api.mutations, IDS[:2])
        self.assertEqual(svc.deleted, IDS[:1])

    def test_owner_confirmation_and_exact_event_before_any_api(self):
        e = {"GITHUB_SHA": SHA, "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REPOSITORY": "rileyaaa/AI-Portable",
             "GITHUB_REPOSITORY_ID": "1426337408", "GITHUB_ACTOR_ID": "122988789", "GITHUB_ACTOR": "rileyaaa",
             "GITHUB_TRIGGERING_ACTOR": "rileyaaa", "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ID": "98765",
             "OWNER_CONFIRM": "true", "OWNER_MODE": "delete"}
        A["context"](e, "delete")
        for key, val in (("OWNER_CONFIRM", "false"), ("OWNER_MODE", "preview"), ("GITHUB_EVENT_NAME", "push"),
                         ("GITHUB_TRIGGERING_ACTOR", "unknown"), ("GITHUB_REF", "refs/heads/unreviewed")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                A["context"](dict(e, **{key:val}), "delete")
        with self.assertRaises(ValueError):
            A["api"]("DELETE", "/releases/487513976")
        with self.assertRaises(ValueError):
            A["api"]("DELETE", "/actions/runs/50260520112")


if __name__ == "__main__":
    unittest.main()
