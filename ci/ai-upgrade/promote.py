"""Reproduce the accepted Windows tree from upstream and promote in one fast-forward."""
import hashlib
import os
from pathlib import Path
import re
import runpy
import tempfile

ROOT = Path(__file__).resolve().parents[2]
up = runpy.run_path(str(ROOT / "ci/ai-upgrade/upgrade.py"))
require, git, head = (up[k] for k in ("require", "git", "head"))
LOCK = "ci/ai-release/inventory.sha256"
RECORD = "ci/ai-upgrade/accepted.json"


def validate(receipt, plan, base):
    require(receipt["schema"] == 1 and receipt["classification"] == "upgrade"
            and receipt["base"] == plan["base"] == base and receipt["sources"] == plan
            and receipt["tests"] == dict.fromkeys(up["TESTS"], "PASS")
            and receipt["manual_not_tested"] == list(up["SYNTHETIC"])
            and up["SHA"].fullmatch(receipt["candidate_commit"])
            and re.fullmatch("[a-f0-9]{64}", receipt["proposed_owner_inventory_sha256"]),
            "Missing or mismatched Windows acceptance")


def remote(root):
    return git(root, "ls-remote", "--exit-code", "origin", "refs/heads/main").split()[0]


def upload(root, files, cache):
    objects = {name: row["sha256"] for name, row in files.items() if row.get("lfs")}
    require(objects and all(re.fullmatch("[0-9a-f]{64}", oid) for oid in objects.values()),
            "Expected verified LFS objects")
    git(root, "lfs", "push", "--object-id", "origin", *sorted(set(objects.values())))
    require(not cache.exists(), "Expected empty LFS readback")
    git(root, "config", "--local", "lfs.storage", str(cache))
    try:
        git(root, "lfs", "fetch", "--include=" + ",".join(sorted(objects)), "--exclude=", "origin", "HEAD")
    finally:
        git(root, "config", "--local", "--unset", "lfs.storage")
    for oid in set(objects.values()):
        path = cache / "objects" / oid[:2] / oid[2:4] / oid
        require(up["sha_file"](path) == oid, "Remote LFS object mismatch")


def promote(root, receipt, raw, paths, cache):
    base = receipt["base"]
    require(head(root) == receipt["candidate_commit"] and git(root, "rev-parse", "HEAD^") == base
            and sorted(receipt["tracked_changes"]) == paths, "Rebuilt candidate differs")
    for name, row in receipt["tracked_changes"].items():
        path = root / name
        require(path.stat().st_size == row["size"] and up["sha_file"](path) == row["sha256"],
                "Windows file differs: " + name)
        blob = git(root, "show", "HEAD:" + name, raw=True)
        if row.get("lfs"):
            expected = "version https://git-lfs.github.com/spec/v1\noid sha256:{}\nsize {}\n".format(
                row["sha256"], row["size"]).encode()
            require(blob == expected, "LFS identity mismatch")
        else:
            require(hashlib.sha256(blob).hexdigest() == row["sha256"], "Unexpected filter")
    require(remote(root) == base, "main advanced since discovery")
    (root / LOCK).write_bytes((receipt["proposed_owner_inventory_sha256"] + "\n").encode())
    (root / RECORD).write_bytes(raw.replace(b"\r\n", b"\n"))
    git(root, "add", "--", LOCK, RECORD)
    require(set(git(root, "diff", "--cached", "--name-only").splitlines()) == {LOCK, RECORD},
            "Unexpected approval files")
    plan = receipt["sources"]
    message = "Upgrade Codex {} and Antigravity {} after Windows validation".format(
        plan["codex"]["version"], plan["google"]["version"])
    if paths == [up["PACKAGER"]]:
        message = "Promote verified portable settings without changing native cores"
    # Keep the ZIP timestamp identical to the tested candidate. Use a single new parent edge.
    stamp = git(root, "show", "-s", "--format=%ct", base) + " +0000"
    sha = git(root, "-c", "user.name=github-actions[bot]",
              "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
              "commit-tree", git(root, "write-tree"), "-p", base, "-m", message,
              env={**os.environ, "GIT_COMMITTER_DATE": stamp})
    if paths == [up["PACKAGER"]]:
        require(not any(up["changed"](plan, k) for k in ("google", "codex"))
                and git(root, "show", base + ":" + LOCK) == "c7598ce3010df8f65178953b538b32394de946c6034db3f550f9add2eb8c2ba0"
                and not receipt["tracked_changes"][up["PACKAGER"]].get("lfs"),
                "Unexpected adapter-only promotion")
    else:
        upload(root, receipt["tracked_changes"], cache)
    require(remote(root) == base, "main changed before promotion")
    git(root, "push", "origin", sha + ":refs/heads/main")
    require(remote(root) == sha, "Remote main differs after push")
    return sha


def main():
    base = os.environ["GITHUB_SHA"]
    require(os.environ["GITHUB_REPOSITORY"] == up["SCOPE"] and os.environ["GITHUB_REF"] == "refs/heads/main"
            and os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch" and os.environ["GITHUB_ACTOR"] == "rileyaaa"
            and head(ROOT) == remote(ROOT) == base, "Unexpected main or actor")
    folder = Path(os.environ["RUNNER_TEMP"]) / "verified-core"
    raw = (folder / "ai-core-upgrade-receipt.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == os.environ["RECEIPT_SHA256"], "Receipt digest differs")
    receipt, plan = up["obj"](raw), up["obj"](os.environ["UPGRADE_PLAN"])
    validate(receipt, plan, base)
    up["verify_evidence"](receipt["settings_evidence"])
    require(plan == up["discover"](ROOT, plan["codex"]["version"], plan["google"]["version"]),
            "Official sources changed")
    codex = up["module"](ROOT / ".github/maintenance/01-upgrade-runtime.py", "codex")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        updates = up["make_updates"](ROOT, Path(tmp), plan, codex)
        require(up["env_proof"](ROOT, plan, updates, codex) == receipt["env_contract_pin_only"],
                "Adapter proof mismatch")
        paths = up["stage"](ROOT, plan, updates)
        sha = promote(ROOT, receipt, raw, paths, Path(tmp) / "remote-lfs")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print("source=" + sha, file=out)
    print("VERIFIED_MAIN=" + sha)


if __name__ == "__main__":
    main()
