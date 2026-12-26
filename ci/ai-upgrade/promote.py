"""Reproduce the accepted Windows tree from upstream and promote in one fast-forward."""
import hashlib
import os
from pathlib import Path
import re
import runpy
import subprocess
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


def replay_catalog(root, plan, receipt, mode):
    """Only a freshly reconstructed data-only commit may precede a core update."""
    require(head(root) == plan["base"], "Wrong dispatch base")
    row = receipt.get("catalog")
    if mode == "maintain":
        require(isinstance(row, dict) and row.get("state") in {"held", "current", "updated"},
                "Missing catalog status")
        if row["state"] == "updated":
            require(up["SHA"].fullmatch(row["revision"]) and
                    up["catalog"](root, plan, row["revision"]) == row, "Catalog replay differs")
    else:
        require(mode in {"release", "revalidate"} and row is None, "Unexpected write mode or catalog")
    return {**plan, "base": head(root)}


def verify_visibility(visibility):
    if visibility is not None:
        visibility, token = visibility
        actual = subprocess.check_output(["gh", "api", "repos/" + up["SCOPE"], "--jq", ".visibility"],
                                         text=True, timeout=30, env={**os.environ, "GH_TOKEN": token}).strip()
        require(actual == visibility and actual in {"private", "public"}, "Visibility changed before write")


def push_verified(root, expected, sha, visibility=None):
    verify_visibility(visibility)
    require(remote(root) == expected, "main changed before promotion")
    git(root, "push", "origin", sha + ":refs/heads/main")
    require(remote(root) == sha, "Remote main differs after push")
    return sha


def promote(root, receipt, raw, paths, cache, *, dispatch=None, visibility=None):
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
    expected = dispatch or base
    if expected != base:
        require(git(root, "rev-parse", base+"^") == expected and
                git(root, "diff", "--name-only", expected, base) == up["CHERRY"],
                "Unexpected intermediate commit")
    require(remote(root) == expected, "main advanced since discovery")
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
                and git(root, "show", base + ":" + LOCK) == "f47f7ac663f67888347959ca93a634465cb4ac36d5f93aa8e0e3cf823ea3c0df"
                and not receipt["tracked_changes"][up["PACKAGER"]].get("lfs"),
                "Unexpected adapter-only promotion")
    else:
        verify_visibility(visibility)
        upload(root, receipt["tracked_changes"], cache)
    return push_verified(root, expected, sha, visibility)


def catalog_only(root, receipt, plan, dispatch, visibility):
    sha = head(root)
    require(sha == receipt["base"] == plan["base"] == receipt["candidate_commit"] and
            receipt["classification"] == "baseline" and receipt["sources"] == plan and
            receipt["schema"] == 1 and receipt["tests"] == dict.fromkeys(up["TESTS"], "PASS") and
            receipt["manual_not_tested"] == list(up["SYNTHETIC"]) and not receipt["tracked_changes"]
            and not up["pending_adapter"](root) and not any(up["changed"](plan, k) for k in ("codex","google")),
            "Not a verified unchanged core baseline")
    if sha == dispatch:
        require(remote(root) == dispatch, "main advanced during verification")
        return sha
    require(git(root, "rev-parse", "HEAD^") == dispatch and
            git(root, "diff", "--name-only", dispatch, sha) == up["CHERRY"], "Catalog must be isolated")
    return push_verified(root, dispatch, sha, visibility)


def validate_revalidation(receipt, plan, base, approved, tag):
    # A new full native Windows receipt, not an old acceptance copied to a
    # different revision. The ordinary owner build must have accepted the
    # existing locked inventory before this receipt could be sealed.
    require(receipt["schema"] == 1 and receipt["classification"] == "revalidate"
            and re.fullmatch("[a-f0-9]{40}", base)
            and receipt["base"] == plan["base"] == receipt["candidate_commit"] == base
            and receipt["sources"] == plan and receipt["tests"] == dict.fromkeys(up["TESTS"], "PASS")
            and receipt["manual_not_tested"] == list(up["SYNTHETIC"])
            and receipt["tracked_changes"] == {} and receipt["env_contract_pin_only"] == {}
            and "catalog" not in receipt
            and not any(up["changed"](plan, k) for k in ("codex", "google"))
            and re.fullmatch("[a-f0-9]{64}", approved)
            and receipt["proposed_owner_inventory_sha256"] == approved
            and type(receipt["archive_members"]) is int and receipt["archive_members"] > 0
            and re.fullmatch("[a-f0-9]{64}", receipt["archive_members_sha256"]),
            "Missing or mismatched same-version Windows acceptance")
    require(re.fullmatch(r"v" + re.escape(plan["codex"]["version"]) + r"-portable\.3-rc\.[1-9][0-9]*", tag),
            "Unexpected revalidation tag")
    expected = {"AI-Portable-" + tag + "-windows-x64.zip", "release-manifest.json", "SHA256SUMS"}
    require(set(receipt["package"]) == expected and all(
        isinstance(row, dict) and set(row) == {"size", "sha256"}
        and type(row["size"]) is int and row["size"] > 0
        and isinstance(row["sha256"], str) and re.fullmatch("[a-f0-9]{64}", row["sha256"])
        for row in receipt["package"].values()), "Missing or invalid standard ZIP receipt")


def reseal(root, receipt, raw, plan, dispatch, tag, visibility=None):
    approved = (root / LOCK).read_text(encoding="ascii").strip()
    validate_revalidation(receipt, plan, dispatch, approved, tag)
    require(not up["pending_adapter"](root) and head(root) == dispatch
            and remote(root) == dispatch and not git(root, "status", "--porcelain=v1")
            and git(root, "rev-parse", "--symbolic-full-name", "HEAD") == "HEAD",
            "Expected the pristine, exact reviewed main checkout")
    require(receipt == up["obj"](raw), "Windows receipt bytes differ")
    # The new commit is a single receipt-only child of the Windows-tested
    # revision. Keep timestamp and all package inputs byte-identical to
    # that tested revision. Never rotate the lock or upload native objects.
    (root / RECORD).write_bytes(raw.replace(b"\r\n", b"\n"))
    git(root, "add", "--", RECORD)
    require(git(root, "diff", "--cached", "--name-only") == RECORD,
            "Same-version acceptance can change only its receipt")
    stamp = git(root, "show", "-s", "--format=%ct", dispatch) + " +0000"
    sha = git(root, "-c", "user.name=github-actions[bot]",
              "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
              "commit-tree", git(root, "write-tree"), "-p", dispatch,
              "-m", "Revalidate locked AI Portable after complete Windows regression",
              env={**os.environ, "GIT_COMMITTER_DATE": stamp})
    require(git(root, "diff", "--name-only", dispatch, sha) == RECORD,
            "Unexpected revalidation commit")
    return push_verified(root, dispatch, sha, visibility)


def main():
    base = os.environ["GITHUB_SHA"]
    require(os.environ["GITHUB_REPOSITORY"] == up["SCOPE"] and os.environ["GITHUB_REF"] == "refs/heads/main"
            and os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch" and os.environ["GITHUB_ACTOR"] == "rileyaaa"
            and head(ROOT) == remote(ROOT) == base, "Unexpected main or actor")
    folder = Path(os.environ["RUNNER_TEMP"]) / "verified-core"
    raw = (folder / "ai-core-upgrade-receipt.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == os.environ["RECEIPT_SHA256"], "Receipt digest differs")
    receipt, plan = up["obj"](raw), up["obj"](os.environ["UPGRADE_PLAN"])
    mode, visibility = os.environ["INPUT_PROFILE"], os.environ["EXPECTED_VISIBILITY"]
    require(visibility in {"private", "public"} and
            (visibility == "private" or mode in {"maintain", "revalidate"} or os.environ.get("PUBLIC_RELEASE") == "true"),
            "Invalid visibility or missing public release confirmation")
    visibility = (visibility, os.environ.pop("GH_TOKEN"))
    up["verify_evidence"](receipt["settings_evidence"])
    plan = replay_catalog(ROOT, plan, receipt, mode)
    require(plan == up["discover"](ROOT, plan["codex"]["version"], plan["google"]["version"]),
            "Official sources changed")
    tag = ""
    if mode == "maintain" and receipt["classification"] == "baseline":
        sha = catalog_only(ROOT, receipt, plan, base, visibility)
    elif mode == "revalidate":
        tag = up["module"](ROOT / up["PACKAGER"], "packager").OWNER_TAGS["r3"]
        sha = reseal(ROOT, receipt, raw, plan, base, tag, visibility)
    else:
        validate(receipt, plan, plan["base"])
        codex = up["module"](ROOT / ".github/maintenance/01-upgrade-runtime.py", "codex")
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            updates = up["make_updates"](ROOT, Path(tmp), plan, codex)
            require(up["env_proof"](ROOT, plan, updates, codex) == receipt["env_contract_pin_only"],
                    "Adapter proof mismatch")
            paths = up["stage"](ROOT, plan, updates)
            tag = up["module"](ROOT / up["PACKAGER"], "packager").OWNER_TAGS["r3"]
            require(re.fullmatch(r"v[0-9.]+-portable\.3-rc\.[1-9][0-9]*", tag), "Invalid R3 tag")
            sha = promote(ROOT, receipt, raw, paths, Path(tmp) / "remote-lfs", dispatch=base, visibility=visibility)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print("source=" + sha, file=out)
        print("tag=" + tag, file=out)
    print("VERIFIED_MAIN=" + sha)


if __name__ == "__main__":
    main()
