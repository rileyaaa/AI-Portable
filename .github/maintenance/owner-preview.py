"""Single owner-dispatched preview. No automatic publishing or replacement."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys


REPO = "rileyaaa/AI-Portable"
OWNER = "rileyaaa"
OWNER_ID = 122988789
REPO_ID = 1426337408
REVISION = "r2"
TAG = "v0.179.0-portable.2-rc.1"
LABEL = "AI Portable 0.179.0 - Portable r2 (RC 1)"
SOURCE = "5072c01879bb18cd3301c51a718e03d15c4a87ec"
WINDOWS_RUN = 50226943303
WINDOWS_CONTROL = "9f64c23cffa295f11dbbc78568a5e65d3fc6e1dc"
WINDOWS_WORKFLOW = 458785370
WINDOWS_JOB = 154907611561
WINDOWS_WORKFLOW_PATH = '.github/workflows/temporary-environment-audit.yml'
WINDOWS_STEPS = {
    'Private-only provenance and exact marker',
    'Build and verify the exact audited ZIP without publishing',
    'Browser lock, packaged BAT preview and no implicit legacy confirmation',
}
WINDOWS_ZIP = "91638db1c13e467a47eaca00b97585907438fe87ba37491a55e2a9b5ee5b8f3f"
WINDOWS_MEMBERS = "da0b924958cd032d17419b11f49447702e3f3ff3488f5af59722216ae59fdcc0"
ZIP = "AI-Portable-" + TAG + "-windows-x64.zip"
MANIFEST = "release-manifest.json"
SUMS = "SHA256SUMS"
ROOT = Path(__file__).resolve().parents[2]
RELEASE_CONTROL_ONLY = {
    ".github/workflows/owner-preview.yml", ".github/maintenance/owner-preview.py",
    ".github/maintenance/02-compatibility.py", "tests/test_owner_package.py",
    "docs/environment-audit.md",
    "docs/maintenance.md", "docs/releases/" + TAG + ".md",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def request(path, *, method="GET", body=None, upload=None, absent=False):
    # Fixed hosts and fixed repository paths; never follow redirects with a credential.
    host = "uploads.github.com" if upload is not None else "api.github.com"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AI-Portable-owner",
               "Authorization": "Bearer " + os.environ["GH_TOKEN"]}
    if body is not None:
        body = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if upload is not None:
        headers["Content-Type"] = "application/octet-stream"
        headers["Content-Length"] = str(os.fstat(upload.fileno()).st_size)
        body = upload
    conn = http.client.HTTPSConnection(host, timeout=300)
    try:
        conn.request(method, "/repos/" + REPO + path, body=body, headers=headers)
        response = conn.getresponse()
        if absent and response.status == 404:
            return None
        if response.status != (201 if method == "POST" else 200):
            # Report only recognized classes and a validated correlation ID.
            # Do not log the body, authorization header, upload URL or tokens.
            try:
                message = json.loads(response.read(4096)).get("message", "")
            except (ValueError, AttributeError):
                message = ""
            hint = ""
            for prefix in ("Resource not accessible by integration", "API rate limit exceeded",
                           "You have exceeded a secondary rate limit", "Bad credentials",
                           "Repository rule violations"):
                if isinstance(message, str) and message.startswith(prefix):
                    hint = " (" + prefix + ")"
                    break
            request_id = response.getheader("X-GitHub-Request-Id", "")
            if re.fullmatch(r"[0-9a-fA-F:]{8,64}", request_id):
                hint += " [request " + request_id + "]"
            raise ValueError(f"GitHub {method} {path}: HTTP {response.status}{hint}")
        result = json.loads(response.read())
        if 'rel="next"' in response.getheader("Link", ""):
            require(re.fullmatch(r"/releases[?]per_page=100(?:&page=[0-9]+)?", path)
                    and isinstance(result, list) and len(result) == 100, "Incomplete paginated result")
        return result
    finally:
        conn.close()


def context(env):
    sha = env["GITHUB_SHA"]
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["OWNER_CONFIRM"] == "true"
            and env["REQUESTED_TAG"] == TAG
            and env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REPOSITORY_ID"] == str(REPO_ID)
            and env["GITHUB_REF"] == "refs/heads/main"
            and env["GITHUB_TRIGGERING_ACTOR"] == env["GITHUB_ACTOR"] == OWNER
            and env["GITHUB_ACTOR_ID"] == str(OWNER_ID)
            and re.fullmatch("[0-9a-f]{40}", sha)
            and re.fullmatch("[1-9][0-9]+", env["GITHUB_RUN_ID"])
            and re.fullmatch("[0-9a-f]{64}", env["RECEIPT_DIGEST"]),
            "Owner, reference, confirmation or receipt missing")
    return sha


def guard(sha, *, visibility="private"):
    require(visibility in ("public", "private"), "Unexpected release visibility")
    data = request("")
    require(data["id"] == REPO_ID and data["full_name"] == REPO and data["private"] is (visibility == "private")
            and data["visibility"] == visibility and not data["archived"] and not data["fork"]
            and data["owner"]["type"] == "User" and data["owner"]["id"] == OWNER_ID
            and data["default_branch"] == "main", "Owner or repository visibility changed")
    require(request("/git/ref/heads/main")["object"]["sha"] == sha, "main changed")
    if visibility == "private":
        others = request("/collaborators?affiliation=all&per_page=100")
        require(isinstance(others, list) and all(u["id"] == OWNER_ID and u["login"] == OWNER for u in others),
                "The private repository has other readers")
    require(request("/collaborators/" + OWNER + "/permission")["permission"] == "admin",
            "Repository owner authorization not confirmed")


def verified_windows_run():
    # This was the isolated, private, read-only Windows validation run.
    # It uploaded no artifact; do not replace it with any other successful run.
    prior = request(f"/actions/runs/{WINDOWS_RUN}")
    require(prior["id"] == WINDOWS_RUN and prior["workflow_id"] == WINDOWS_WORKFLOW
            and prior["path"] == WINDOWS_WORKFLOW_PATH and prior["run_attempt"] == 1
            and prior["head_sha"] == WINDOWS_CONTROL and prior["head_branch"] == "main"
            and prior["event"] == "push" and prior["status"] == "completed"
            and prior["conclusion"] == "success" and prior["actor"]["id"] == OWNER_ID
            and prior["actor"]["login"] == OWNER and prior["triggering_actor"]["id"] == OWNER_ID
            and prior["repository"]["id"] == prior["head_repository"]["id"] == REPO_ID
            and prior["repository"]["private"] is True and prior["head_repository"]["private"] is True,
            "The exact private Windows receipt run is missing or does not match")
    jobs = request(f"/actions/runs/{WINDOWS_RUN}/jobs?filter=latest&per_page=100")
    require(jobs["total_count"] == 1 and len(jobs["jobs"]) == 1, "Unexpected Windows receipt job set")
    job, = jobs["jobs"]
    require(job["id"] == WINDOWS_JOB and job["run_id"] == WINDOWS_RUN
            and job["status"] == "completed" and job["conclusion"] == "success"
            and {s["name"] for s in job["steps"] if s["conclusion"] == "success"} >= WINDOWS_STEPS,
            "Windows receipt job or an exact acceptance step differs")


def verify_control_source(sha):
    # Fail closed if main now has product changes that have not been approved.
    # The detached verified source is a parent of the review merge.
    compare = request(f"/compare/{SOURCE}...{sha}")
    files = compare.get("files")
    require(compare["merge_base_commit"]["sha"] == SOURCE and compare["behind_by"] == 0
            and compare["status"] == "ahead" and isinstance(files, list) and files
            and all(row["filename"] in RELEASE_CONTROL_ONLY
                    and row["status"] in ("added", "modified") for row in files),
            "Current control commit differs in untested product paths")


def fresh():
    # Include drafts not visible at /tags/{tag}. Never reuse an old or partial release.
    history = []
    for page in range(1, 101):
        batch = request("/releases?per_page=100" + (f"&page={page}" if page > 1 else ""))
        require(isinstance(batch, list) and all(r["tag_name"] != TAG and r["name"] != LABEL for r in batch),
                "Previous release or draft exists")
        history.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError("Release history exceeded review limit")
    require(request("/git/ref/tags/" + TAG, absent=True) is None
            and request("/releases/tags/" + TAG, absent=True) is None, "Tag or release exists")
    return history


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs(root, folder, fingerprint=None):
    require(folder.parent == root / "tmp" and re.fullmatch(r"release-[a-z0-9_]+", folder.name),
            "Not a build output")
    pkg = runpy.run_path(str(root / "tool/package-release.py"))
    pkg["check_root"](folder)
    files = {name: pkg["package_file"](folder, name) for name in (ZIP, MANIFEST, SUMS)}
    require(set(files) == {p.name for p in folder.iterdir()}, "Unexpected release directory")
    hashes = {name: digest(path) for name, path in files.items()}
    require(hashes[ZIP] == WINDOWS_ZIP and (fingerprint is None or hashes[SUMS] == fingerprint)
            and files[SUMS].read_bytes() ==
            "".join(f"{hashes[n]}  {n}\n" for n in (ZIP, MANIFEST)).encode("ascii"),
            "Rebuilt assets differ from the tested ZIP or receipt")
    record = json.loads(files[MANIFEST].read_bytes())
    members = record["files"]
    member_hash = hashlib.sha256(json.dumps(members, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
    require(record["source_commit"] == SOURCE and record["package_kind"] == "owner-local"
            and record["release_version"] == TAG == pkg["OWNER_TAGS"][REVISION]
            and record["archive"] == ZIP and record["codex_version"] == "0.179.0"
            and record["browser_version"] == "158.0.8127.88"
            and record["target"] == "x86_64-pc-windows-msvc" and record["google_input"] == "git-lfs"
            and record["antigravity"] == {**pkg["AGY_PIN"], "delivery": "bundled"}
            and record["antigravity"]["version"] == "1.6.0"
            and record["file_count"] == len(members) == 8725
            and member_hash == WINDOWS_MEMBERS and record["inventory_sha256"] == WINDOWS_MEMBERS,
            "Unverified package inputs")
    # The packager compares its own checkout SHA to this environment field.
    # The manual publish guard keeps using the separate dispatch SHA.
    previous = os.environ.get("GITHUB_SHA")
    os.environ["GITHUB_SHA"] = SOURCE
    try:
        require(pkg["verify_owner"](root, members) == WINDOWS_MEMBERS, "Owner inventory differs")
    finally:
        if previous is None:
            del os.environ["GITHUB_SHA"]
        else:
            os.environ["GITHUB_SHA"] = previous
    return files, hashes


def notes(sha, tag_commit, run, checksum):
    template = ROOT / "docs/releases" / (TAG + ".md")
    text = template.read_text(encoding="utf-8")
    for key, value in {"@SHA@": sha, "@TAG_SHA@": tag_commit, "@RUN@": run,
                       "@ZIP_SHA@": checksum, "@ARCHIVE@": ZIP}.items():
        require(key in text, "Missing release-note field")
        text = text.replace(key, value)
    require(not re.search("@[A-Z_]+@", text), "Unexpected release-note field")
    return text


def assets(release, release_id, sha, files, hashes, draft):
    require(release["id"] == release_id and release["tag_name"] == TAG and release["name"] == LABEL
            and release["target_commitish"] == sha and release["prerelease"] is True
            and release["draft"] is draft, "Release identity differs")
    items = release["assets"]
    require(len(items) == len(files) and {x["name"] for x in items} == set(files), "Wrong asset set")
    for item in items:
        name = item["name"]
        require(item["state"] == "uploaded" and item["size"] == files[name].stat().st_size
                and item["digest"] == "sha256:" + hashes[name], "Asset identity differs")


def readback(item, expected):
    # gh handles private asset redirects; stream to a digest, never print bytes or URLs.
    asset = int(item["id"])
    require(asset > 0, "Invalid asset ID")
    cmd = ["gh", "api", f"repos/{REPO}/releases/assets/{asset}", "-H", "Accept: application/octet-stream"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        checksum = hashlib.file_digest(child.stdout, "sha256").hexdigest()
        require(child.wait() == 0 and checksum == expected, "Private asset readback failed")


def publish(dispatch, run, files, hashes):
    body = notes(SOURCE, dispatch, run, hashes[ZIP])
    guard(dispatch)
    verify_control_source(dispatch)
    verified_windows_run()
    fresh()
    # The Actions token cannot tag a historical revision whose workflow
    # differs from the default branch. Tag the verified current main commit
    # using GitHub's normal contents-write permission. The bundle still comes
    # only from immutable SOURCE and must match its already accepted receipt.
    # Using the exact SHA, not a floating "main", prevents tagging a newer
    # commit if another push races this request.
    guard(dispatch)
    draft = request("/releases", method="POST",
                    body=dict(tag_name=TAG, target_commitish=dispatch, name=LABEL, body=body,
                              draft=True, prerelease=True, make_latest="false"))
    ident = int(draft["id"])
    require(ident > 0 and draft["draft"] is True and draft["tag_name"] == TAG
            and not draft["assets"] and draft["target_commitish"] == dispatch, "Unexpected draft identity")
    path = f"/releases/{ident}"
    for name, file in files.items():
        guard(dispatch)
        with file.open("rb") as stream:
            item = request(path + "/assets?name=" + name, method="POST", upload=stream)
        require(item["name"] == name and item["digest"] == "sha256:" + hashes[name], "Upload differs")
        readback(item, hashes[name])
    private = request(path)
    assets(private, ident, dispatch, files, hashes, True)
    require(private["body"].replace("\r\n", "\n").strip() == body.strip(), "Release notes changed")
    guard(dispatch)
    require(request("/git/ref/tags/" + TAG, absent=True) is None, "Tag created by another operation")
    # Only finish the draft returned by this invocation, and only after every byte was read back.
    request(path, method="PATCH", body=dict(draft=False, prerelease=True, make_latest="false"))
    actual = request("/releases/tags/" + TAG)
    assets(actual, ident, dispatch, files, hashes, False)
    ref = request("/git/ref/tags/" + TAG)["object"]
    require(ref["type"] == "commit" and ref["sha"] == dispatch, "Tag does not match the guarded main commit")
    require(request("/releases/latest")["id"] != ident, "Prerelease incorrectly marked latest")
    guard(dispatch)
    print(f"Verified https://github.com/{REPO}/releases/tag/{TAG} tag_commit={dispatch} "
          f"package_source={SOURCE} ZIP SHA256={hashes[ZIP]}")


def source_checkout(root):
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"]).decode("ascii").strip()
    require(actual == SOURCE, "Checkout differs from the Windows-verified product commit")


def prepare(root):
    require(not ({"GH_TOKEN", "GITHUB_TOKEN"} & os.environ.keys()),
            "The offline build must not have publication credentials")
    source_checkout(root)
    for mode in ("--pointers", "--objects"):
        subprocess.run(["git", "lfs", "fsck", mode, "HEAD"], cwd=root, check=True)
    clean_env = {**os.environ, "GITHUB_SHA": SOURCE}
    info = json.loads(subprocess.check_output(
        [sys.executable, "-I", "-B", "-X", "utf8", "tool/package-release.py",
         "--ai-development", "--version", REVISION, "--owner-only"], cwd=root, env=clean_env))
    require(info["source_commit"] == SOURCE and info["archive_sha256"] == WINDOWS_ZIP,
            "This Windows build did not reproduce the accepted ZIP")
    folder = Path(info["output_dir"])
    _, hashes = inputs(root, folder)
    require(not any(c in str(folder) for c in "\r\n"), "Invalid build output")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as status:
        status.write(f"folder={folder}\ndigest={hashes[SUMS]}\n")
    print(f"WINDOWS_RELEASE_RECEIPT_MATCH source={SOURCE} files=8725 zip={hashes[ZIP]} (no release)")


if __name__ == "__main__":
    root = Path(os.environ["GITHUB_WORKSPACE"]) / "release-source"
    if sys.argv[1:] == ["prepare"]:
        prepare(root)
    elif sys.argv[1:] == ["verify-prepared"]:
        source_checkout(root)
        _, hashes = inputs(root, Path(os.environ["BUILD_FOLDER"]), os.environ["RECEIPT_DIGEST"])
        print(f"WINDOWS_RELEASE_OUTPUT_HANDOFF_MATCH source={SOURCE} zip={hashes[ZIP]} sums={hashes[SUMS]} (no release)")
    elif sys.argv[1:] == ["verify-accepted"]:
        verified_windows_run()
        fresh()
        print(f"WINDOWS_ACCEPTED_RECEIPT run={WINDOWS_RUN} job={WINDOWS_JOB}; new Tag absent (no release)")
    else:
        require(sys.argv[1:] == ["publish"], "Manual private workflow only")
        dispatch = context(os.environ)
        source_checkout(root)
        paths, sums = inputs(root, Path(os.environ["BUILD_FOLDER"]), os.environ["RECEIPT_DIGEST"])
        publish(dispatch, os.environ["GITHUB_RUN_ID"], paths, sums)
