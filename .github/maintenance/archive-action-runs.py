"""One-time private cleanup. Only the independently reviewed completed runs can be removed."""
import hashlib
import http.client
import json
import os
import re
import sys
import time


REPO = "rileyaaa/AI-Portable"
REPO_ID = 1426337408
OWNER = "rileyaaa"
OWNER_ID = 122988789

# (workflow path, workflow ID, exact source, event, attempt, preserved replacement ID)
CANDIDATES = {
    49821529688: (".github/workflows/ai-windows.yml", 451182084,
                 "91440d8cab77078cde5503d8d77839a1c2b2bb18", "push", 1, 49821840146),
    49825460071: (".github/workflows/ai-windows.yml", 451182084,
                 "93f38a0abe429f1874f1eb62406dee79ee233b2a", "push", 1, 49825687754),
    49863296477: (".github/workflows/ai-windows.yml", 451182084,
                 "61fc0cfd5ae5d243d5976c52c06a07ac5ff4d87b", "push", 1, 49863941341),
    49863558739: (".github/workflows/ai-windows.yml", 451182084,
                 "aef9a456880aba88c499ea87177356e52133ec22", "push", 1, 49863941341),
    49920388142: (".github/workflows/ai-windows.yml", 451182084,
                 "080e6a33ba1e291a82ce1a35291547646796de48", "push", 1, 49920577301),
    49939749720: (".github/workflows/ai-windows.yml", 451182084,
                 "0b9ae3889a5832611b08846a86cf873fddf0c809", "push", 1, 49939849250),
    49948470831: (".github/workflows/ai-windows.yml", 451182084,
                 "5731de460083be4f6f5ef03c322724393aa163e7", "push", 1, 49948659817),
    49950656387: (".github/workflows/ai-windows.yml", 451182084,
                 "11ac2f84d9302b373e85e82ab150ea345ad9def3", "push", 1, 49950867420),
    49951880283: (".github/workflows/ai-windows.yml", 451182084,
                 "13fd8e670b858afa299427bbf380b202664586c1", "push", 1, 49952017710),
    50223886385: (".github/workflows/temporary-environment-audit.yml", 458785370,
                 "ae5828f49bfd5cfc97a8565653c1c2387fb7c6d2", "push", 1, 50226620229),
    50257552285: (".github/workflows/owner-refresh.yml", 458977177,
                 "662352afa9e34146886b5183d0c6be057eec5142", "workflow_dispatch", 1, 50259553416),
    50258212133: (".github/workflows/owner-refresh.yml", 458977177,
                 "d23474c5bff618ee926a40316d0362aa68d9264e", "workflow_dispatch", 1, 50259553416),
}
KEEP = {
    50260520112, 50259553416, 50251555883, 50244979907, 50242170621,
    50228116860, 50226943303, 50226620229, 50225822307, 50224719909,
    50222631355, 50220680127, 50218194385, 50215489537, 50214533290,
    50212127670, 50210417621, 50209526223, 50202907724,
    50117937603, 50106651716, 50098191395, 50095499932,
} | {row[-1] for row in CANDIDATES.values()}


def need(value, problem):
    if not value:
        raise ValueError(problem)


def api(method, suffix):
    # No arbitrary URL, no redirect-following, no other delete method or endpoint.
    run = re.fullmatch("/actions/runs/([1-9][0-9]*)", suffix)
    if method == "DELETE":
        need(run and int(run[1]) in CANDIDATES and int(run[1]) not in KEEP, "Outside approved delete list")
    else:
        need(method == "GET" and (suffix in ("", "/git/ref/heads/main", "/actions/runs?per_page=1")
                                  or run or re.fullmatch(r"/actions/runs/[1-9][0-9]*/artifacts\?per_page=1", suffix)),
             "Unsupported read target")
    conn = http.client.HTTPSConnection("api.github.com", timeout=35)
    try:
        conn.request(method, "/repos/" + REPO + suffix, headers={
            "Accept": "application/vnd.github+json", "User-Agent": "AI-Portable-approved-run-cleanup",
            "Cache-Control": "no-cache", "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        })
        response = conn.getresponse()
        allowed = response.status in ((200, 404) if method == "GET" else (204, 404))
        need(allowed, f"GitHub {method} {suffix}: HTTP {response.status}; no retry")
        return response.status, json.loads(response.read()) if response.status == 200 else None
    finally:
        conn.close()


def context(e, mode):
    sha = e["GITHUB_SHA"]
    need(mode in ("preview", "delete") and e["GITHUB_EVENT_NAME"] == "workflow_dispatch"
         and e["GITHUB_REPOSITORY"] == REPO and e["GITHUB_REPOSITORY_ID"] == str(REPO_ID)
         and e["GITHUB_ACTOR_ID"] == str(OWNER_ID) and e["GITHUB_ACTOR"] == e["GITHUB_TRIGGERING_ACTOR"] == OWNER
         and e["GITHUB_REF"] == "refs/heads/main" and re.fullmatch("[0-9a-f]{40}", sha)
         and re.fullmatch("[1-9][0-9]*", e["GITHUB_RUN_ID"])
         and int(e["GITHUB_RUN_ID"]) not in set(CANDIDATES) | KEEP,
         "This run is not an owner dispatch of the exact private repository main")
    if mode == "delete":
        need(e.get("OWNER_CONFIRM") == "true" and e.get("OWNER_MODE") == "delete", "No explicit cleanup approval")
    return sha


class Cleanup:
    def __init__(self, request, sha, wait=time.sleep):
        self.req, self.sha, self.wait = request, sha, wait
        self.deleted = []
        need(not set(CANDIDATES) & KEEP, "Candidate overlaps retained evidence")

    def read(self, route):
        status, obj = self.req("GET", route)
        need(status == 200, "Required evidence unavailable: " + route)
        return obj

    def guard(self):
        d = self.read("")
        need(d["id"] == REPO_ID and d["full_name"] == REPO and d["private"] is True
             and d["visibility"] == "private" and not d["archived"] and not d["fork"]
             and d["owner"]["type"] == "User" and d["owner"]["id"] == OWNER_ID
             and d["default_branch"] == "main", "Repository identity or private setting changed")
        need(self.read("/git/ref/heads/main")["object"]["sha"] == self.sha, "main changed after review")

    @staticmethod
    def same_run(run, ident):
        return (run["id"] == ident and run["repository"]["id"] == REPO_ID
                and run["head_repository"]["id"] == REPO_ID and run["status"] == "completed")

    def anchors(self):
        for ident in sorted(KEEP):
            r = self.read(f"/actions/runs/{ident}")
            need(self.same_run(r, ident), f"Protected run {ident} no longer matches")
            if ident in {row[-1] for row in CANDIDATES.values()}:
                need(r["conclusion"] == "success", f"Replacement acceptance {ident} not successful")

    def candidate(self, ident):
        need(ident in CANDIDATES and ident not in KEEP, "Unreviewed action run")
        stat, r = self.req("GET", f"/actions/runs/{ident}")
        if stat == 404:
            return False
        need(stat == 200, f"Could not read target {ident}")
        path, workflow, sha, event, attempt, _ = CANDIDATES[ident]
        need(self.same_run(r, ident) and r["conclusion"] == "failure"
             and r["path"] == path and r["workflow_id"] == workflow and r["head_sha"] == sha
             and r["event"] == event and r["run_attempt"] == attempt, f"Reviewed run {ident} changed")
        a = self.read(f"/actions/runs/{ident}/artifacts?per_page=1")
        need(a["total_count"] == 0 and a["artifacts"] == [], f"Run {ident} has artifacts; retained")
        return True

    def plan(self):
        self.guard()
        self.anchors()
        waiting = tuple(i for i in sorted(CANDIDATES) if self.candidate(i))
        token = hashlib.sha256(json.dumps({"main": self.sha, "pending": waiting, "preserved": sorted(KEEP)},
                                             separators=(",", ":")).encode("ascii")).hexdigest()
        return waiting, token

    def count(self):
        return self.read("/actions/runs?per_page=1")["total_count"]

    def delete(self, approved):
        waiting, calculated = self.plan()
        need(calculated == approved, "Preflight receipt changed; no deletions")
        before = self.count()
        try:
            for ident in waiting:
                self.guard()
                need(self.candidate(ident), f"Plan changed for {ident}; not attempting additional removal")
                path = f"/actions/runs/{ident}"
                res, _ = self.req("DELETE", path)
                need(res == 204, f"Deletion of {ident} was not accepted; no blind retry")
                # The delete acknowledgement and list APIs can update at different times.
                for delay in (0, 1, 2, 4):
                    if delay:
                        self.wait(delay)
                    if self.req("GET", path)[0] == 404:
                        self.deleted.append(ident)
                        print(f"ARCHIVE_VERIFIED_DELETED run={ident}", flush=True)
                        break
                else:
                    raise ValueError(f"Run {ident} deletion was acknowledged but 404 is not confirmed; stop")
            self.guard()
            self.anchors()
            after = self.count()
            print(f"ARCHIVE_RESULTS before={before} after={after} verified_removed={len(self.deleted)} "
                  f"preexisting_absent={len(CANDIDATES) - len(waiting)} protected={len(KEEP)}")
        except Exception:
            print(f"ARCHIVE_STOPPED verified_removed={len(self.deleted)}; inspect before retry", file=sys.stderr)
            raise


def main():
    need(len(sys.argv) == 2, "Mode is required")
    mode = sys.argv[1]
    sha = context(os.environ, mode)
    svc = Cleanup(api, sha)
    if mode == "preview":
        waiting, digest = svc.plan()
        print(f"ARCHIVE_READ_ONLY before={svc.count()} eligible={len(waiting)} protected={len(KEEP)} no_mutation=true")
        for ident in waiting:
            print(f"Run {ident} eligible; retained proof run {CANDIDATES[ident][-1]}")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"plan={digest}", file=out)
    else:
        approved = os.environ.get("OWNER_PLAN", "")
        need(re.fullmatch("[0-9a-f]{64}", approved), "Verified preview digest is missing")
        svc.delete(approved)


if __name__ == "__main__":
    main()
