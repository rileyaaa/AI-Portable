"""Owner-only cleanup of completed AI Portable history, preserving exact live dependencies."""
import hashlib
import http.client
import json
import os
import re
import sys
import time


REPO, REPO_ID = "rileyaaa/AI-Portable", 1426337408
OWNER, OWNER_ID = "rileyaaa", 122988789
# owner-preview.verified_windows_run and owner-refresh.verify_prior:
REQUIRED_RUNS = {50226943303, 50251555883}
# Independent candidate patches, not ordinary logs or redundant release checksums.
UNIQUE_ARTIFACTS = {17190170084: 50210417621, 17189676541: 50212127670}
KEEP = REQUIRED_RUNS | set(UNIQUE_ARTIFACTS.values())
# Exact duplicate released receipts, or superseded receipts with the same full member mapping.
AUDITED_REDUNDANT_ARTIFACTS = {
    17147167058: (50117937603, "dfe75c40c1ff82e22d37b2a854d03298e69ba70bb99a52a27b6fb1280a1b9ccf"),
    17141179395: (50106651716, "b9c330972267fdce513304f6c1f9f6c05b037903ffc067dc1b90e69fffd131c1"),
    17137360112: (50095499932, "af90eb3fa4e896b0425e0a1f0f38d7e3766cf74aa8645823cf915fc6e70d45cb"),
    17136578652: (50098191395, "9f61a1a87a580c40496405ffdf921c548af5b2b31152ed4e04873ef743244f36"),
}
PAGE_SIZE = 100
BATCH = 36
READBACK_DELAYS = (0, 2, 5, 10, 20)
RUN_PATH = re.compile(r"/actions/runs/([1-9][0-9]*)")
LIST_PATH = re.compile(r"/actions/(?:runs|artifacts)\?per_page=100&page=[1-9][0-9]*")


class InventoryMoving(ValueError):
    """Only a paginated server view of an already acknowledged batch may be re-read."""


def need(value, reason):
    if not value:
        raise ValueError(reason)


def api(method, path):
    ident = RUN_PATH.fullmatch(path)
    if method == "DELETE":
        need(ident and int(ident[1]) not in KEEP and ident[1] != os.environ["GITHUB_RUN_ID"],
             "A protected run or the current run cannot be deleted")
    else:
        need(method == "GET" and (path in ("", "/git/ref/heads/main") or ident or LIST_PATH.fullmatch(path)),
             "Unexpected GitHub API route")
    for attempt in range(2):
        conn = http.client.HTTPSConnection("api.github.com", timeout=35)
        throttle = None
        try:
            conn.request(method, "/repos/" + REPO + path, headers={
                "Accept":"application/vnd.github+json", "User-Agent":"AI-Portable-scoped-history",
                "Cache-Control":"no-cache", "Authorization":"Bearer " + os.environ["GH_TOKEN"],
            })
            response = conn.getresponse()
            allowed = response.status in ((200, 404) if method == "GET" else (204, 404))
            if allowed:
                return response.status, json.loads(response.read()) if response.status == 200 else None
            retry = response.getheader("Retry-After", "")
            reset = response.getheader("X-RateLimit-Reset", "")
            if not attempt and response.status in (403, 429):
                if retry.isdecimal():
                    throttle = int(retry) + 1
                elif response.getheader("X-RateLimit-Remaining") == "0" and reset.isdecimal():
                    throttle = int(reset) - int(time.time()) + 2
            need(throttle is not None and 1 <= throttle <= 3700,
                 f"GitHub {method} {path}: HTTP {response.status}; no retry")
        finally:
            conn.close()
        print(f"GitHub returned an explicit rate limit. Waiting {throttle}s once.", flush=True)
        time.sleep(throttle)
    raise AssertionError("Unreachable")


def context(env, mode):
    sha, current = env["GITHUB_SHA"], env["GITHUB_RUN_ID"]
    need(mode in ("preview", "delete") and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
         and env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REPOSITORY_ID"] == str(REPO_ID)
         and env["GITHUB_ACTOR_ID"] == str(OWNER_ID)
         and env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == OWNER
         and env["GITHUB_REF"] == "refs/heads/main" and re.fullmatch("[0-9a-f]{40}", sha)
         and re.fullmatch("[1-9][0-9]*", current) and int(current) not in KEEP,
         "Not the owner-dispatched workflow on the exact private repository's main")
    if mode == "delete":
        need(env.get("OWNER_CONFIRM") == "true" and env.get("OWNER_MODE") == "delete",
             "No explicit confirmation to remove completed history")
    return sha, int(current)


def fingerprint(row):
    return [row[k] for k in ("id", "head_sha", "workflow_id", "run_attempt", "status", "conclusion")]


class History:
    def __init__(self, request, sha, current, wait=time.sleep):
        self.req, self.sha, self.current, self.wait = request, sha, current, wait
        self.removed = []

    def read(self, path):
        status, obj = self.req("GET", path)
        need(status == 200, "Required read failed: " + path)
        return obj

    def guard(self):
        r = self.read("")
        need(r["id"] == REPO_ID and r["full_name"] == REPO and r["private"] is True
             and r["visibility"] == "private" and not r["archived"] and not r["fork"]
             and r["owner"]["id"] == OWNER_ID and r["owner"]["type"] == "User"
             and r["default_branch"] == "main", "Repository identity or visibility changed")
        need(self.read("/git/ref/heads/main")["object"]["sha"] == self.sha, "main changed after review")

    def pages(self, endpoint, collection, *, allowed=None, floor=None):
        result = {}
        total = None
        page = 1
        while True:
            doc = self.read(f"/actions/{endpoint}?per_page={PAGE_SIZE}&page={page}")
            count, rows = doc["total_count"], doc[collection]
            need(type(count) is int and count >= 0 and isinstance(rows, list), "Bad inventory response")
            if allowed is not None:
                need(floor <= count <= len(allowed), "Unexpected inventory change outside the acknowledged batch")
            if total is None:
                total = count
            # Validate visible identity even when GitHub still has inconsistent page counts.
            page_ids = []
            for row in rows:
                ident = row["id"]
                need(type(ident) is int and ident > 0, "Invalid inventory ID")
                if allowed is not None:
                    need(ident in allowed and row["repository"]["id"] == REPO_ID,
                         "Unexpected run outside the acknowledged batch")
                page_ids.append(ident)
            if (count != total or len(rows) != min(PAGE_SIZE, total - len(result))
                    or len(set(page_ids)) != len(page_ids) or set(page_ids) & result.keys()):
                raise InventoryMoving("Inventory changed during paging (no new writes)")
            result.update(zip(page_ids, rows))
            if len(result) == total:
                return result
            page += 1

    def runs(self, *, allowed=None, floor=None):
        d = self.pages("runs", "workflow_runs", allowed=allowed, floor=floor)
        need(REQUIRED_RUNS <= d.keys(), "A current packaging verification receipt is missing; stop without further edits")
        current = d.get(self.current)
        need(current and current["repository"]["id"] == REPO_ID and
             current["path"] == ".github/workflows/archive-actions-history.yml" and current["event"] == "workflow_dispatch",
             "Current cleanup run not found in the exact repository")
        paused = []
        for row in d.values():
            need(row["repository"]["id"] == REPO_ID, "Run from a different repository")
            if row["id"] != self.current and row["status"] != "completed":
                paused.append(row["id"])
        need(not paused, f"Other runs still queued or active: {sorted(paused)}; none will be cancelled")
        for ident in REQUIRED_RUNS:
            need(d[ident]["conclusion"] == "success", f"Required preflight {ident} is no longer successful")
        return d

    def artifacts(self, candidates):
        rows = self.pages("artifacts", "artifacts")
        for ident, row in rows.items():
            run = (row.get("workflow_run") or {}).get("id")
            if run not in candidates or row.get("expired") is True:
                continue
            allowed = AUDITED_REDUNDANT_ARTIFACTS.get(ident)
            need(allowed and (run, row.get("digest")) == (allowed[0], "sha256:" + allowed[1]),
                 f"Run {run} has an unaudited artifact {ident}; review it before removing any history")
        return rows

    @staticmethod
    def protected_artifacts(rows, targets, audited=()):
        # A surplus artifact can be briefly visible without its deleted run link.
        # Only exclude artifacts proved redundant and attached to an approved run
        # at start; never remove or ignore the pre-existing unassociated artifact.
        return {i: (a.get("digest"), a.get("size_in_bytes"), (a.get("workflow_run") or {}).get("id"))
                for i, a in rows.items() if i not in audited and (a.get("workflow_run") or {}).get("id") not in targets}

    def confirm_batch(self, before, acknowledged):
        allowed, must_remain = set(before), set(before) - set(acknowledged)
        for delay in READBACK_DELAYS:
            if delay:
                self.wait(delay)
            try:
                live = self.runs(allowed=allowed, floor=len(must_remain))
            except InventoryMoving:
                # GitHub may mix pre/post-delete pages while their counts converge.
                continue
            need(must_remain <= live.keys(), "A run outside the acknowledged deletion batch disappeared")
            if set(live) == must_remain:
                return live
        raise ValueError("The acknowledged batch did not reach consistent readback; no further deletions")

    def plan(self):
        self.guard()
        rs = self.runs()
        targets = {i: fingerprint(r) for i, r in rs.items() if i != self.current and i not in KEEP}
        artifacts = self.artifacts(targets)
        digest = hashlib.sha256(json.dumps([self.sha, self.current, targets, sorted(KEEP)],
                                           sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
        return rs, targets, artifacts, digest

    def delete(self, expected):
        original, targets, before_files, digest = self.plan()
        need(digest == expected, "Readonly preview changed; do not delete")
        ids = sorted(targets)
        accepted = []
        reviewed_files = {i for i,a in before_files.items()
                          if i in AUDITED_REDUNDANT_ARTIFACTS and
                          (a.get("workflow_run") or {}).get("id") in targets}
        protected_files = self.protected_artifacts(before_files, targets, reviewed_files)
        last_batch = None
        try:
            for offset in range(0, len(ids), BATCH):
                self.guard()
                live = self.confirm_batch(*last_batch) if last_batch else self.runs()
                need(set(live) == set(original) - set(self.removed), "Run inventory changed since preview")
                now_files = self.artifacts(set(ids[offset:]))
                need(self.protected_artifacts(now_files, targets, reviewed_files) == protected_files,
                     "A preserved artifact changed; stop before further removals")
                batch = ids[offset:offset + BATCH]
                for ident in batch:
                    path = f"/actions/runs/{ident}"
                    row = self.read(path)
                    need(row["repository"]["id"] == REPO_ID and fingerprint(row) == targets[ident],
                         f"Run {ident} was changed or rerun; stop")
                    code, _ = self.req("DELETE", path)
                    need(code == 204, f"Delete {ident} did not return 204; stop without guessing")
                    accepted.append(ident)
                    # Stay below GitHub's mutating-request limits; read back whole pages per batch.
                    self.wait(0.8)
                last_batch = (set(live), batch)
                current = self.confirm_batch(*last_batch)
                self.removed.extend(batch)
                for ident in batch:
                    print(f"ARCHIVE_VERIFIED_DELETED run={ident}", flush=True)
                print(f"ARCHIVE_BATCH verified={len(self.removed)} remaining={len(current)}", flush=True)
            self.guard()
            final = self.confirm_batch(*last_batch) if last_batch else self.runs()
            held = sorted(set(final) & KEEP)
            need(set(final) == set(held) | {self.current}, "Additional history remains; no complete-scope claim")
            need(held == sorted(set(original) & KEEP), "A protected hold changed")
            after_files = self.artifacts(set())
            need(self.protected_artifacts(after_files, targets, reviewed_files) == protected_files,
                 "Protecting artifacts failed verification; inspect before another cleanup")
            print(f"ARCHIVE_RESULTS before={len(original)} after={len(final)} removed={len(self.removed)} "
                  f"holds={held} kept_artifacts={sorted(protected_files)} "
                  f"audited_artifacts_still_listed={sorted(reviewed_files & after_files.keys())} "
                  f"own={self.current} own_is_not_deleted=true")
        except Exception:
            # Best-effort readonly reconciliation; never claim a removal on 204 alone.
            pending = []
            absent = set(self.removed)
            try:
                self.guard()
                live = self.pages("runs", "workflow_runs")
                need(all(r["repository"]["id"] == REPO_ID for r in live.values()), "Unexpected repo in readback")
                absent.update(set(accepted) - live.keys())
                pending = [i for i in ids if i in live]
            except Exception:
                pending = [i for i in ids if i not in absent]
            print(f"ARCHIVE_STOPPED verified_removed={len(absent)} ids={','.join(map(str, sorted(absent)))}",
                  file=sys.stderr)
            print("ARCHIVE_NOT_VERIFIED_OR_REMAINING ids=" + ",".join(map(str, pending)), file=sys.stderr)
            print("After reviewing the failure, the owner may dispatch a new run. It will create a fresh preview.",
                  file=sys.stderr)
            raise


def main():
    need(len(sys.argv) == 2, "Mode is required")
    mode = sys.argv[1]
    sha, current = context(os.environ, mode)
    service = History(api, sha, current)
    if mode == "preview":
        rs, ids, artifacts, proof = service.plan()
        print(f"ARCHIVE_READ_ONLY total={len(rs)} eligible={len(ids)} held={sorted(set(rs)&KEEP)} "
              f"artifacts={len(artifacts)} own={current} writes=0")
        print("Approved snapshot ID list: " + ",".join(map(str, sorted(ids))))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"plan={proof}", file=out)
    else:
        proof = os.environ.get("OWNER_PLAN", "")
        need(re.fullmatch("[0-9a-f]{64}", proof), "Missing exact read-only preview receipt")
        service.delete(proof)


if __name__ == "__main__":
    main()
