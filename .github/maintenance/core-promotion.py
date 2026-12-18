"""Single owner-only promotion of the already Windows-verified core pair."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

REPO = "rileyaaa/AI-Portable"
REPO_ID = 1426337408
OWNER_ID = 122988789
ORIGIN = f"https://github.com/{REPO}"
BASE = "615f9e5c50eb1c85ad8b694d953c6c47ab265bc7"
HANDOFF = "72da7360e6b4957b62d294cefdd85e7fed4d01fe"
WORKFLOW = ".github/workflows/import-antigravity.yml"
MAINT = ".github/maintenance/"
DRIVER = MAINT + "core-promotion.py"
PATCH = MAINT + "core-promotion.patch"
TEST = MAINT + "test-core-promotion.py"
PREP = {WORKFLOW, DRIVER, PATCH, TEST}
PRODUCT = set("""
README.md
Version_History/YOLO mode专用包-env.ps1
Version_History/YOLO mode专用包-run-codex.ps1
Version_History/常用模式专用包-env.ps1
Version_History/常用模式专用包-run-codex.ps1
ci/ai-release/inventory.sha256
cores/antigravity/agy.exe
cores/antigravity/antigravity-core.json
cores/codex/codex-code-mode-host.exe
cores/codex/codex-command-runner.exe
cores/codex/codex-package.json
cores/codex/codex-windows-sandbox-setup.exe
cores/codex/codex.exe
cores/codex/runtime-manifest.json
docs/package/README.md
docs/usage.md
env.ps1
login-json.ps1
run-codex.ps1
tests/check_r4_launcher_policy.py
tests/test_antigravity_menu.py
tests/test_runtime_preflight.ps1
tool/antigravity/menu.py
tool/package-release.py
""".strip().splitlines())
PATCH_HASH = "9c94fa6aef3ab135c9eac744ec383517acc7ebcbe52f3b7c91f1417fb75ed0a3"
PACKAGE_FILES_HASH = "7902b17fbf28eb44d860e20bb56727497319414d2e9a8e2bd6ac7409ec685b01"
COD = "cores/codex/"
AGY = "cores/antigravity/agy.exe"
PAYLOADS = {
    COD + "codex.exe": ("bin/codex.exe", 406134576, "a6820f2e507da17ca63f7d27b0ab1dae8481895f99f8f3192924c6c0fddd2213"),
    COD + "codex-code-mode-host.exe": ("bin/codex-code-mode-host.exe", 67982128, "99dda69333934211bbe36af14bd281dfd9627f82926bb383dd48d40758217cfa"),
    COD + "codex-command-runner.exe": ("codex-resources/codex-command-runner.exe", 2282288, "3ad337c73777210c366cb95898b62e95bcc131fb37025088b1780d9ec71f6eb4"),
    COD + "codex-windows-sandbox-setup.exe": ("codex-resources/codex-windows-sandbox-setup.exe", 8767280, "234e98f05228836f1702e1fa0046f1a30d5222ad20ebda6f76b3ed76d18b5040"),
    AGY: (None, 322088240, "74f83a9df9cfde4fa04a9c76fe60ab421bfc9f47d067bd0ca8d0b873f098a054"),
}
CODEX_URL = (
    "https://github.com/openai/codex/releases/download/rust-v0.179.0/"
    "codex-package-x86_64-pc-windows-msvc.tar.gz"
)
GOOGLE_URL = (
    "https://storage.googleapis.com/antigravity-public/antigravity-cli/"
    "1.6.0-6289397793030144/windows-x64/cli_windows_x64.exe"
)
CODEX_SHA = "8de841b1c6a3615a95f573ea20825d8b1f7f3c545a8dc6ebc5c1e0fcb0c1cf16"
GOOGLE_SHA512 = (
    "46ee993d922181586014b1a216a3463fd7fab42e6d13403bd3a6211472284ba4ecf61"
    "bb6c7d26aa3fa1c5f885a2fcfb1e5c27e6886800a86a5ca782d3881d130"
)


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def proc(*args, env=None):
    return subprocess.check_output(args, env=env)


def git(*args, env=None):
    return proc("git", *args, env=env)


def digest(path, algorithm="sha256"):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, algorithm).hexdigest()


def valid(path, size, oid):
    return path.is_file() and path.stat().st_size == size and digest(path) == oid


def pointer(size, oid):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {size}\n".encode("ascii")


def paths(blob):
    return set(blob.decode("utf-8").rstrip("\0").split("\0")) if blob else set()


def require_product_delta(raw):
    changed = paths(raw)
    require(changed == PRODUCT and not any(p.startswith(".github/") for p in changed),
            "Runner can only advance verified product files; workflows must remain unchanged")


def checkout_sha(rev="HEAD"):
    return git("rev-parse", rev).decode("ascii").strip()


def invoker(expected):
    e = os.environ
    require(all(e.get(k) == v for k, v in {
        "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY": REPO, "GITHUB_REPOSITORY_ID": str(REPO_ID),
        "GITHUB_ACTOR": "rileyaaa", "GITHUB_ACTOR_ID": str(OWNER_ID),
        "GITHUB_TRIGGERING_ACTOR": "rileyaaa", "GITHUB_REF": "refs/heads/main",
    }.items()), "Not the manual private owner invocation")
    data = json.loads(Path(e["GITHUB_EVENT_PATH"]).read_bytes())
    repo = data["repository"]
    require(data["inputs"].get("authorized") in (True, "true") and repo["id"] == REPO_ID
            and repo["full_name"] == REPO and repo["private"] is True
            and repo["owner"]["id"] == OWNER_ID, "Explicit private-owner authorization missing")
    require(git("remote", "get-url", "--all", "origin").decode().splitlines() == [ORIGIN]
            and git("remote", "get-url", "--push", "--all", "origin").decode().splitlines() == [ORIGIN],
            "Unexpected checkout remote")
    actual = checkout_sha(expected)
    require(actual == e["GITHUB_SHA"] and checkout_sha(actual + "^") == HANDOFF,
            "Not the exact prepared source successor")
    return actual


def source_patch(path):
    require(digest(path) == PATCH_HASH, "Promotion patch differs from verified Windows candidate")
    require(paths(git("diff", "--name-only", "-z", BASE, "HEAD")) == PREP,
            "Unexpected changes between the Windows-proven source base and owner handoff")
    git("apply", "--check", "--cached", "--whitespace=nowarn", str(path))


def download(url, target, size, oid, redirects):
    proc("curl.exe", "--fail", "--silent", "--show-error", "--proto", "=https",
         "--proto-redir", "=https", "--location", "--max-redirs", str(redirects),
         "--max-time", "360", "--max-filesize", str(size), "--output", str(target), url)
    require(valid(target, size, oid), "Official download size or checksum changed")


def extract_codex(archive, directory, members):
    """Copy only the exact verified optional-free Windows package members."""
    seen = set()
    with tarfile.open(archive, "r|gz") as upstream:
        for item in upstream:
            for rel, (origin, size, oid) in members.items():
                name = item.name.removeprefix("./")
                if name != origin and not name.endswith("/" + origin):
                    continue
                require(rel not in seen and item.isfile() and item.size == size,
                        "Duplicate or unexpected Codex member")
                target = directory / Path(rel).name
                with upstream.extractfile(item) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, length=2**20)
                require(valid(target, size, oid), "Official Codex member hash mismatch: " + rel)
                seen.add(rel)
    require(seen == set(members), "Missing Codex package member")


def check_index(rev):
    for rel, (_, size, oid) in PAYLOADS.items():
        require(git("cat-file", "blob", f"{rev}:{rel}") == pointer(size, oid),
                "Missing verified Git LFS pointer: " + rel)


def prepare(temp, sha):
    require(not git("status", "--porcelain"), "Dirty Actions checkout")
    source_patch(Path(PATCH))
    archive = temp / "codex.tar.gz"
    google = temp / "agy.exe"
    download(CODEX_URL, archive, 207424517, CODEX_SHA, 3)
    _, size, oid = PAYLOADS[AGY]
    download(GOOGLE_URL, google, size, oid, 0)
    require(digest(google, "sha512") == GOOGLE_SHA512, "Google publisher SHA-512 mismatch")
    extract_codex(archive, temp, {p: row for p, row in PAYLOADS.items() if p != AGY})
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    git("apply", "--cached", "--whitespace=nowarn", PATCH)
    require_product_delta(git("diff", "--cached", "--name-only", "-z"))
    check_index("")
    git("checkout-index", "--force", "--", *sorted(PRODUCT), env=env)
    for rel in PAYLOADS:
        require(git("check-attr", "filter", "--", rel).decode().strip() == f"{rel}: filter: lfs",
                "Core no longer configured for Git LFS")
        shutil.copyfile(temp / Path(rel).name, rel)
    git("add", "--", *sorted(PAYLOADS))
    check_index("")
    # The Actions token may write product contents and LFS, not workflow
    # files. Archive the temporary owner handoff separately after success.
    require_product_delta(git("diff", "--cached", "--name-only", "-z"))
    git("-c", "user.name=github-actions[bot]",
        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "-m", "Import verified Codex 0.179.0 and Antigravity 1.6.0 in private Git LFS")
    candidate = checkout_sha()
    require(checkout_sha("HEAD^") == sha and not git("status", "--porcelain"),
            "Candidate must be a single clean fast-forward commit")
    git("lfs", "fsck", "--objects", candidate)
    env.pop("GIT_LFS_SKIP_SMUDGE", None)
    env["GITHUB_SHA"] = candidate
    info = json.loads(proc(sys.executable, "-I", "-B", "-X", "utf8", "tool/package-release.py",
                           "--ai-development", "--version", "r2", "--owner-only", env=env))
    manifest = json.loads(Path(info["manifest"]).read_bytes())
    package = Path(info["archive"])
    receipt = verify_package(info, manifest, package, candidate)
    (temp / "verified.json").write_text(json.dumps(receipt), encoding="utf-8")
    for file in (archive, google, *(temp / Path(rel).name for rel in PAYLOADS if rel != AGY)):
        file.unlink()
    print(f"WINDOWS_PACKAGE_MEMBER_MATCH=8725 ZIP_SHA256={receipt['zip']} SOURCE={candidate}")


def verify_package(info, manifest, package, candidate):
    files = manifest["files"]
    identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(len(files) == 8725 and identity == PACKAGE_FILES_HASH
            and manifest["source_commit"] == candidate == info["source_commit"]
            and manifest["codex_version"] == "0.179.0" and manifest["antigravity"]["version"] == "1.6.0"
            and manifest["browser_version"] == "158.0.8127.88"
            and manifest["package_kind"] == "owner-local"
            and digest(package) == info["archive_sha256"], "The package differs from the Windows-verified candidate")
    return {"source": candidate, "zip": info["archive_sha256"], "archive": str(package)}


def owner_api(endpoint, env):
    return json.loads(proc("gh", "api", "--hostname", "github.com", f"repos/{REPO}{endpoint}", env=env))


def confirm_owner(sha, env):
    repo = owner_api("", env)
    require(repo["private"] is True and repo["visibility"] == "private"
            and repo["default_branch"] == "main" and repo["id"] == REPO_ID
            and repo["full_name"] == REPO and repo["owner"]["id"] == OWNER_ID
            and repo["owner"]["type"] == "User" and not repo["archived"] and not repo["fork"],
            "Repository is no longer the owner's private repository")
    users = owner_api("/collaborators?affiliation=all&per_page=100", env)
    require(isinstance(users, list) and len(users) <= 1 and
            all(x["id"] == OWNER_ID and x["login"] == "rileyaaa" for x in users)
            and owner_api("/collaborators/rileyaaa/permission", env)["permission"] == "admin",
            "Repository owner is not its sole authorized reader")
    require(owner_api("/git/ref/heads/main", env)["object"]["sha"] == sha, "main advanced; nothing moved")


def store_and_promote(sha, temp, env):
    rec = json.loads((temp / "verified.json").read_bytes())
    candidate = checkout_sha()
    require(rec["source"] == candidate and checkout_sha("HEAD^") == sha
            and digest(Path(rec["archive"])) == rec["zip"] and not git("status", "--porcelain"),
            "No exact local verified candidate to promote")
    require_product_delta(git("diff", "--name-only", "-z", sha, candidate))
    check_index(candidate)
    confirm_owner(sha, env)
    git("lfs", "fsck", "--objects", candidate)
    git("lfs", "push", "--object-id", "origin", *(row[2] for row in PAYLOADS.values()), env=env)
    # Check every one of the five remote objects against a fresh cache, not
    # the files we just added. main still points at the old release here.
    readback = temp / "remote-lfs"
    readback.mkdir()
    git("-c", f"lfs.storage={readback}", "lfs", "fetch", "--include=" + ",".join(PAYLOADS),
        "--exclude=", "origin", candidate, env=env)
    for rel, (_, size, oid) in PAYLOADS.items():
        require(valid(readback / "objects" / oid[:2] / oid[2:4] / oid, size, oid),
                "Remote Git LFS readback did not verify: " + rel)
    print("LFS_OBJECTS_VERIFIED=5 BEFORE_MAIN_PUSH", flush=True)
    confirm_owner(sha, env)
    git("push", "origin", f"{candidate}:refs/heads/main", env=env)
    require(owner_api("/git/ref/heads/main", env)["object"]["sha"] == candidate,
            "Remote main readback differs; check main before any retry")
    return candidate, rec["zip"]


def main():
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    os.chdir(root)
    mode = sys.argv[1:]
    require(mode in (["prepare"], ["promote"]), "Expected prepare or promote")
    sha = invoker("HEAD" if mode == ["prepare"] else "HEAD^")
    temp = Path(os.environ["RUNNER_TEMP"]).resolve() / "ai-verified-pair"
    if mode == ["prepare"]:
        require("PROMOTION_TOKEN" not in os.environ, "Unexpected write credential in verification")
        temp.mkdir()
        prepare(temp, sha)
        return
    token = os.environ.pop("PROMOTION_TOKEN")
    require(bool(token), "No owner workflow credential")
    auth = base64.b64encode(("x-access-token:" + token).encode()).decode("ascii")
    env = dict(os.environ, GH_TOKEN=token, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="1",
               GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
               GIT_CONFIG_VALUE_0="AUTHORIZATION: basic " + auth)
    final, zip_sha = store_and_promote(sha, temp, env)
    line = f"LFS_CORES_IMPORTED=2 LFS_OBJECTS_VERIFIED=5 SOURCE={final} ZIP_SHA256={zip_sha} RELEASE=NO"
    print(line)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as step_summary:
        step_summary.write(line + "\n")


if __name__ == "__main__":
    main()
