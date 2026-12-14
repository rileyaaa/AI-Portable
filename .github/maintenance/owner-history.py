"""Manual, owner-only cleanup of earlier runs in one private repository.

Never delete this run, workflows, releases, tags or files. No API redirects,
background polling, rerun/cancel calls, artifact uploads or user-supplied URLs.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time

REPO = "rileyaaa/AI-Portable"
REPO_ID = 1426337408
OWNER = "rileyaaa"
OWNER_ID = 122988789
WORKFLOW = ".github/workflows/owner-history.yml"
BASE = f"/repos/{REPO}/actions/runs"
PAGE = 100


class Stop(RuntimeError):
    pass


def require(value, why):
    if not value:
        raise Stop(why)


def positive(value):
    return type(value) is int and value > 0


def owner(user):
    return user.get("id") == OWNER_ID and user.get("login") == OWNER


def same_repo(repo):
    return (repo.get("id") == REPO_ID and repo.get("full_name") == REPO
            and repo.get("private") is True and owner(repo.get("owner", {})))


def authorize(mode, env, event):
    require(mode in ("preview", "delete")
            and env["GITHUB_ACTIONS"] == "true"
            and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
            and env["GITHUB_REF"] == "refs/heads/main"
            and env["GITHUB_REPOSITORY"] == REPO
            and env["GITHUB_REPOSITORY_ID"] == str(REPO_ID)
            and env["GITHUB_ACTOR_ID"] == str(OWNER_ID)
            and env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == OWNER
            and same_repo(event["repository"]) and owner(event["sender"])
            and event["ref"] in ("main", "refs/heads/main"), "Not the owner's private main dispatch")
    if mode == "delete":
        choice = event["inputs"].get("delete")
        require((choice == "true" or choice is True)
                and re.fullmatch("[a-f0-9]{64}", env.get("OWNER_PLAN", "")),
                "An explicit delete dispatch and matching preview are required")
    run_id, attempt = int(env["GITHUB_RUN_ID"]), int(env["GITHUB_RUN_ATTEMPT"])
    require(positive(run_id) and positive(attempt) and re.fullmatch("[a-f0-9]{40}", env["GITHUB_SHA"]),
            "Invalid run identity")
    return run_id, attempt, env["GITHUB_SHA"]


class API:
    def __init__(self, token, writable):
        self.token = token
        self.writable = writable

    def call(self, method, url):
        # Only the runs collection and numeric run IDs, on the fixed origin.
        require(method == "GET" or (method == "DELETE" and self.writable), "Method not authorized")
        conn = http.client.HTTPSConnection("api.github.com", timeout=30)
        try:
            conn.request(method, url, headers={
                "User-Agent": "AI-Portable-owner-history",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Authorization": "Bearer " + self.token,
            })
            with conn.getresponse() as response:
                if method == "GET" and response.status == 404:
                    return None
                require(response.status == (200 if method == "GET" else 204),
                        f"{method} failed: HTTP {response.status}")
                if method == "GET":
                    return json.load(response)
        finally:
            conn.close()

    def page(self, number):
        require(positive(number), "Invalid page")
        return self.call("GET", f"{BASE}?per_page={PAGE}&page={number}")

    def run(self, run_id):
        require(positive(run_id), "Invalid run ID")
        return self.call("GET", f"{BASE}/{run_id}")

    def remove(self, run_id):
        require(positive(run_id), "Invalid run ID")
        self.call("DELETE", f"{BASE}/{run_id}")


def timestamp(utc):
    require(isinstance(utc, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", utc),
            "Noncanonical GitHub time")
    return utc


def anchor(api, identity):
    run_id, attempt, sha = identity
    run = api.run(run_id)
    require(run and run["id"] == run_id and run["run_attempt"] == attempt
            and run["event"] == "workflow_dispatch" and run["path"] == WORKFLOW
            and run["status"] == "in_progress" and run["head_sha"] == sha
            and run["head_branch"] == "main" and same_repo(run["repository"])
            and same_repo(run["head_repository"]) and owner(run["actor"])
            and owner(run["triggering_actor"]), "Current run no longer matches the dispatch")
    return run_id, timestamp(run["created_at"])


def record(run, cutoff):
    run_id = run["id"]
    require(positive(run_id) and same_repo(run["repository"]), "Unexpected run or repository")
    created = timestamp(run["created_at"])
    if run_id >= cutoff[0] or created > cutoff[1]:
        return None
    require(run["status"] == "completed" and run["conclusion"]
            and timestamp(run["updated_at"]) <= cutoff[1]
            and positive(run["run_attempt"]) and positive(run["workflow_id"]),
            f"Earlier run {run_id} is unfinished or changed. No cancellation; dispatch again later.")
    return (run_id, created, run["updated_at"], run["run_attempt"], run["workflow_id"],
            run["path"], run["head_sha"], run["conclusion"])


def snapshot(api, cutoff):
    total = None
    seen, rows = set(), []
    number = 1
    while True:
        data = api.page(number)
        require(data and positive(data["total_count"]), "Missing history, including the current run")
        if total is None:
            total = data["total_count"]
        runs = data["workflow_runs"]
        require(total == data["total_count"] and len(runs) == min(total - len(seen), PAGE),
                "History changed or incomplete while reading pages")
        for run in runs:
            item = record(run, cutoff)
            require(run["id"] not in seen, "Duplicate run while reading pages")
            seen.add(run["id"])
            if item is not None:
                rows.append(item)
        if len(seen) == total:
            break
        number += 1
    require(cutoff[0] in seen, "Cannot identify this run in the listing")
    return sorted(rows)


def operate(api, identity, approved=None, pause=time.sleep):
    cutoff = anchor(api, identity)
    frozen = snapshot(api, cutoff)
    require(frozen == snapshot(api, cutoff), "History changed between page reads")
    digest = hashlib.sha256(json.dumps([REPO_ID, identity, cutoff, frozen],
                                       separators=(",", ":")).encode()).hexdigest()
    print(f"Earlier completed runs: {len(frozen)}. Keeping current #{cutoff[0]} and later runs.")
    if approved is None:
        for item in frozen:
            print(f"PREVIEW run={item[0]} created={item[1]} attempt={item[3]} workflow={item[4]}")
        return digest
    require(approved == digest, "Snapshot differs from the read-only preview")
    done = 0
    try:
        for expected in frozen:
            run_id = expected[0]
            run = api.run(run_id)
            require(run and record(run, cutoff) == expected,
                    f"Run {run_id} missing, restarted, or changed; stopping")
            api.remove(run_id)
            require(api.run(run_id) is None, f"Run {run_id}: removal not confirmed")
            done += 1
            print(f"Verified deleted run {run_id}", flush=True)
            if done < len(frozen):
                pause(1.2)  # Serial writes, no automatic retries.
        require(anchor(api, identity) == cutoff and not snapshot(api, cutoff),
                "History could not be confirmed empty before the cutoff")
    finally:
        print(f"Verified deletions {done}/{len(frozen)}. No other targets attempted.")
    return digest


def main():
    mode, = sys.argv[1:]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    identity = authorize(mode, os.environ, event)
    api = API(os.environ["OWNER_TOKEN"], mode == "delete")
    plan = operate(api, identity, os.environ["OWNER_PLAN"] if mode == "delete" else None)
    if mode == "preview":
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="ascii") as stream:
            stream.write(f"plan={plan}\n")


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        raise SystemExit(f"History cleanup stopped: {exc}") from None
    except Exception:
        raise SystemExit("History cleanup stopped: invalid response or unavailable GitHub API") from None
