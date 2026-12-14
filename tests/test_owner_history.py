"""No network or GitHub account. All run data, API writes and identities are fixtures."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
C = runpy.run_path(str(ROOT / ".github/maintenance/owner-history.py"))
Stop, authorize, operate = (C[n] for n in ("Stop", "authorize", "operate"))
OWNER = {"login": "rileyaaa", "id": 122988789}
REPO = {"id": 1426337408, "full_name": "rileyaaa/AI-Portable", "private": True, "owner": OWNER}
SHA = "a" * 40
IDENTITY = (500, 1, SHA)
EARLY, NOW, LATE = (f"2026-12-15T00:00:0{i}Z" for i in (1, 2, 3))


def sample(i):
    return dict(id=i, path=".github/workflows/old-release.yml", event="push",
                head_branch="retired", status="completed", conclusion="failure",
                run_attempt=1, actor=OWNER, triggering_actor=OWNER, head_sha=SHA,
                workflow_id=321, repository=REPO, head_repository=REPO,
                created_at=EARLY, updated_at=EARLY)


class SimulatedHistory:
    def __init__(self, count=4):
        self.runs = {i: sample(i) for i in range(1, count + 1)}
        if count:
            self.runs[1].update(conclusion="success", event="release")
        self.runs[500] = dict(sample(500), event="workflow_dispatch", created_at=NOW,
                              updated_at=NOW, path=C["WORKFLOW"], status="in_progress",
                              conclusion=None, head_branch="main")
        self.runs[501] = dict(sample(501), created_at=LATE, updated_at=LATE, status="queued")
        self.writes, self.reads, self.pages = [], [], []

    def page(self, number):
        self.pages.append(number)
        ids = sorted(self.runs, reverse=True)[(number - 1) * 100:number * 100]
        return {"total_count": len(self.runs), "workflow_runs": [self.runs[i] for i in ids]}

    def run(self, run_id):
        self.reads.append(run_id)
        return self.runs.get(run_id)

    def remove(self, run_id):
        self.writes.append(run_id)
        del self.runs[run_id]


def execute(api, digest=None):
    with redirect_stdout(StringIO()):
        return operate(api, IDENTITY, digest, pause=lambda seconds: None)


class OwnerHistory(unittest.TestCase):
    def test_dispatch_only_and_permissions(self):
        doc = yaml.safe_load((ROOT / C["WORKFLOW"]).read_text(encoding="utf-8"))
        event = doc.get("on", doc.get(True))
        self.assertEqual(set(event), {"workflow_dispatch"})
        self.assertIs(event["workflow_dispatch"]["inputs"]["delete"]["default"], False)
        self.assertEqual(doc["permissions"], {})
        self.assertEqual(set(doc["jobs"]), {"preview", "delete"})
        self.assertEqual(doc["jobs"]["delete"]["needs"], "preview")
        self.assertIn("inputs.delete == true", doc["jobs"]["delete"]["if"])
        self.assertIn("needs.preview.outputs.plan", doc["jobs"]["delete"]["if"])
        for mode, permission in (("preview", "read"), ("delete", "write")):
            job = doc["jobs"][mode]
            self.assertEqual(job["permissions"], {"contents": "read", "actions": permission})
            self.assertIn("github.triggering_actor == 'rileyaaa'", job["if"])
            self.assertIn("github.ref == 'refs/heads/main'", job["if"])
            checkout, command = job["steps"]
            self.assertRegex(checkout["uses"], r"^actions/checkout@[a-f0-9]{40}$")
            self.assertIs(checkout["with"]["persist-credentials"], False)
            self.assertEqual(checkout["with"]["ref"], "$" + "{{ github.sha }}")
            self.assertEqual(command["run"], "python3 -I -B .github/maintenance/owner-history.py " + mode)

    def test_owner_confirmation(self):
        event = dict(inputs={"delete": "true"}, repository=REPO, sender=OWNER, ref="main")
        env = {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
               "GITHUB_REF": "refs/heads/main", "GITHUB_REPOSITORY": REPO["full_name"],
               "GITHUB_REPOSITORY_ID": "1426337408", "GITHUB_ACTOR_ID": "122988789",
               "GITHUB_ACTOR": "rileyaaa", "GITHUB_TRIGGERING_ACTOR": "rileyaaa",
               "GITHUB_RUN_ID": "500", "GITHUB_RUN_ATTEMPT": "1",
               "GITHUB_SHA": SHA, "OWNER_PLAN": "b" * 64}
        self.assertEqual(authorize("delete", env, event), IDENTITY)
        for choice in ("false", False, 1, "yes", None):
            e = dict(event, inputs={"delete": choice})
            self.assertEqual(authorize("preview", env, e), IDENTITY)
            with self.assertRaises(Stop):
                authorize("delete", env, e)
        for key in env:
            with self.subTest(key=key), self.assertRaises((Stop, ValueError)):
                authorize("delete", {**env, key: "other"}, event)
        for change in ({"ref": "refs/tags/v1"}, {"sender": dict(OWNER, id=2)},
                       {"repository": dict(REPO, id=3)}, {"repository": dict(REPO, private=False)}):
            with self.assertRaises(Stop):
                authorize("delete", env, {**event, **change})

    def test_pages_and_current_cutoff(self):
        api = SimulatedHistory(208)
        api.runs[499] = dict(sample(499), created_at=NOW, updated_at=NOW)
        api.runs[502] = dict(sample(502), created_at=NOW, updated_at=NOW)
        digest = execute(api)
        self.assertEqual(api.writes, [])
        self.assertEqual(api.pages, [1, 2, 3] * 2)
        api.runs[503] = dict(sample(503), created_at=LATE, updated_at=LATE)
        execute(api, digest)
        self.assertEqual(api.writes, list(range(1, 209)) + [499])
        self.assertEqual(set(api.runs), {500, 501, 502, 503})
        self.assertTrue(all(api.reads.count(i) == 2 for i in api.writes))

    def test_empty_and_dry_run(self):
        api = SimulatedHistory(0)
        execute(api, execute(api))
        self.assertEqual(api.writes, [])
        self.assertEqual(set(api.runs), {500, 501})

    def test_incomplete_or_changed_run_blocks_entire_set(self):
        for changes in (dict(status="queued"), dict(status="in_progress"), dict(status="waiting"),
                        dict(conclusion=None), dict(updated_at=LATE), dict(run_attempt=2),
                        dict(repository=dict(REPO, private=False)), dict(head_sha="b"*40)):
            api = SimulatedHistory()
            plan = execute(api)
            api.runs[4].update(changes)
            with self.assertRaises(Stop):
                execute(api, plan)
            self.assertEqual(api.writes, [])

    def test_current_identity_checked(self):
        for changes in (dict(event="push"), dict(head_branch="topic"), dict(run_attempt=2),
                        dict(path="other.yml"), dict(status="completed"), dict(head_sha="b"*40),
                        dict(triggering_actor=dict(OWNER, id=999)), dict(actor=dict(OWNER, login="other"))):
            api = SimulatedHistory()
            api.runs[500].update(changes)
            with self.assertRaises(Stop):
                execute(api)
            self.assertEqual(api.writes, [])

    def test_duplicate_partial_changed_pages(self):
        for scenario in ("duplicate", "partial", "changed"):
            api = SimulatedHistory(120)
            plan = execute(api)
            read = api.page

            def modified(page):
                data = deepcopy(read(page))
                if page == 2:
                    if scenario == "duplicate":
                        data["workflow_runs"][0] = sample(120)
                    elif scenario == "partial":
                        data["workflow_runs"].pop()
                    elif len(api.pages) >= 8:
                        data["workflow_runs"][0]["run_attempt"] += 1
                return data

            api.page = modified
            with self.assertRaises(Stop):
                execute(api, plan)
            self.assertEqual(api.writes, [])

    def test_changed_target_or_failed_verification_stops_immediately(self):
        for scenario in ("rerun", "lost", "noack", "http"):
            api = SimulatedHistory()
            plan = execute(api)
            original = api.remove

            def changed(run_id):
                if scenario == "http":
                    raise Stop("rate limit")
                original(run_id)
                if scenario == "rerun":
                    api.runs[2]["run_attempt"] += 1
                elif scenario == "lost":
                    api.runs.pop(2)
                else:
                    api.runs[run_id] = sample(run_id)

            api.remove = changed
            with self.assertRaises(Stop):
                execute(api, plan)
            self.assertEqual(api.writes, [] if scenario == "http" else [1])
            self.assertTrue({3, 4, 500, 501}.issubset(api.runs))

    def test_api_uses_only_run_endpoints(self):
        with patch("http.client.HTTPSConnection") as http:
            api = C["API"]("synthetic", False)
            with self.assertRaises(Stop):
                api.remove(10)
            http.assert_not_called()
            response = http.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps({"id": 10}).encode()
            self.assertEqual(api.run(10), {"id": 10})
            self.assertEqual(http.call_args.args, ("api.github.com",))
            request = http.return_value.request
            self.assertEqual(request.call_args.args, ("GET", C["BASE"] + "/10"))
            api.page(1)
            self.assertEqual(request.call_args.args, ("GET", C["BASE"] + "?per_page=100&page=1"))
            response.status = 404
            self.assertIsNone(api.run(10))
            api = C["API"]("synthetic", True)
            for status in (202, 302, 403, 404, 429, 500):
                response.status = status
                with self.assertRaises(Stop):
                    api.remove(10)
            response.status = 204
            api.remove(10)
            self.assertEqual(request.call_args.args, ("DELETE", C["BASE"] + "/10"))
            for bad in ("1", 0, -1, True, "../releases"):
                with self.assertRaises(Stop):
                    api.remove(bad)


if __name__ == "__main__":
    unittest.main()
