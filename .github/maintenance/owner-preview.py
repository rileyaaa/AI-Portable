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
TAG = "v0.177.3-portable.2-rc.1"
LABEL = "AI Portable 0.177.3 - Portable r2 (RC 1)"
ZIP = "AI-Portable-" + TAG + "-windows-x64.zip"
MANIFEST = "release-manifest.json"
SUMS = "SHA256SUMS"
ROOT = Path(__file__).resolve().parents[2]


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
        require(response.status == (201 if method == "POST" else 200),
                f"GitHub {method} {path}: HTTP {response.status}")
        require('rel="next"' not in response.getheader("Link", ""), "Incomplete paginated result")
        return json.loads(response.read())
    finally:
        conn.close()


def context(env):
    sha = env["GITHUB_SHA"]
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["OWNER_CONFIRM"] == "true"
            and env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REPOSITORY_ID"] == str(REPO_ID)
            and env["GITHUB_REF"] == "refs/heads/main"
            and env["GITHUB_TRIGGERING_ACTOR"] == env["GITHUB_ACTOR"] == OWNER
            and env["GITHUB_ACTOR_ID"] == str(OWNER_ID)
            and re.fullmatch("[0-9a-f]{40}", sha)
            and re.fullmatch("[1-9][0-9]+", env["GITHUB_RUN_ID"])
            and env["VERIFIED_RUN"] == env["GITHUB_RUN_ID"]
            and re.fullmatch("[0-9a-f]{64}", env["RECEIPT_DIGEST"]),
            "Owner, reference, confirmation or receipt missing")
    return sha


def guard(sha):
    data = request("")
    require(data["id"] == REPO_ID and data["full_name"] == REPO and data["private"] is True
            and data["visibility"] == "private" and not data["archived"] and not data["fork"]
            and data["owner"]["type"] == "User" and data["owner"]["id"] == OWNER_ID
            and data["default_branch"] == "main", "Expected the owner's private repository")
    require(request("/git/ref/heads/main")["object"]["sha"] == sha, "main changed")
    others = request("/collaborators?affiliation=all&per_page=100")
    require(isinstance(others, list) and all(u["id"] == OWNER_ID and u["login"] == OWNER for u in others),
            "The private repository has other readers")
    require(request("/collaborators/" + OWNER + "/permission")["permission"] == "admin",
            "Repository owner authorization not confirmed")


def fresh():
    # Include drafts not visible at /tags/{tag}. Never reuse an old or partial release.
    history = request("/releases?per_page=100")
    require(isinstance(history, list) and all(r["tag_name"] != TAG and r["name"] != LABEL for r in history),
            "Previous release or draft exists")
    require(request("/git/ref/tags/" + TAG, absent=True) is None
            and request("/releases/tags/" + TAG, absent=True) is None, "Tag or release exists")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs(root, folder, sha, fingerprint):
    require(folder.parent == root / "tmp" and re.fullmatch(r"release-[a-z0-9_]+", folder.name),
            "Not a build output")
    pkg = runpy.run_path(str(root / "tool/package-release.py"))
    pkg["check_root"](folder)
    files = {name: pkg["package_file"](folder, name) for name in (ZIP, MANIFEST, SUMS)}
    require(set(files) == {p.name for p in folder.iterdir()}, "Unexpected release directory")
    hashes = {name: digest(path) for name, path in files.items()}
    require(hashes[SUMS] == fingerprint and files[SUMS].read_bytes() ==
            "".join(f"{hashes[n]}  {n}\n" for n in (ZIP, MANIFEST)).encode("ascii"),
            "Rebuilt assets differ from the tested ZIP or receipt")
    record = json.loads(files[MANIFEST].read_bytes())
    require(record["source_commit"] == sha and record["package_kind"] == "owner-local"
            and record["release_version"] == TAG == pkg["OWNER_TAGS"][REVISION]
            and record["archive"] == ZIP and record["codex_version"] == "0.177.3"
            and record["browser_version"] == "158.0.8127.88"
            and record["antigravity"] == {**pkg["AGY_PIN"], "delivery": "bundled"}
            and record["inventory_sha256"] == pkg["verify_owner"](root, record["files"]),
            "Unverified package inputs")
    return files, hashes


def notes(sha, run, checksum):
    template = ROOT / ".github/release-notes" / (TAG + ".md")
    text = template.read_text(encoding="utf-8")
    for key, value in {"@SHA@": sha, "@RUN@": run, "@ZIP_SHA@": checksum, "@ARCHIVE@": ZIP}.items():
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


def publish(sha, run, files, hashes):
    body = notes(sha, run, hashes[ZIP])
    guard(sha)
    fresh()
    draft = request("/releases", method="POST",
                    body=dict(tag_name=TAG, target_commitish=sha, name=LABEL, body=body,
                              draft=True, prerelease=True, make_latest="false"))
    ident = int(draft["id"])
    require(ident > 0 and draft["draft"] is True and draft["tag_name"] == TAG
            and not draft["assets"] and draft["target_commitish"] == sha, "Unexpected draft identity")
    path = f"/releases/{ident}"
    for name, file in files.items():
        guard(sha)
        with file.open("rb") as stream:
            item = request(path + "/assets?name=" + name, method="POST", upload=stream)
        require(item["name"] == name and item["digest"] == "sha256:" + hashes[name], "Upload differs")
        readback(item, hashes[name])
    private = request(path)
    assets(private, ident, sha, files, hashes, True)
    require(private["body"].replace("\r\n", "\n").strip() == body.strip(), "Release notes changed")
    guard(sha)
    require(request("/git/ref/tags/" + TAG, absent=True) is None, "Tag created by another operation")
    # Only finish the draft returned by this invocation, and only after every byte was read back.
    request(path, method="PATCH", body=dict(draft=False, prerelease=True, make_latest="false"))
    actual = request("/releases/tags/" + TAG)
    assets(actual, ident, sha, files, hashes, False)
    ref = request("/git/ref/tags/" + TAG)["object"]
    require(ref["type"] == "commit" and ref["sha"] == sha, "Tag does not match tested commit")
    require(request("/releases/latest")["id"] != ident, "Prerelease incorrectly marked latest")
    guard(sha)
    print(f"Verified https://github.com/{REPO}/releases/tag/{TAG} ZIP SHA256={hashes[ZIP]}")


if __name__ == "__main__":
    require(sys.argv[1:] == ["publish"], "Manual private workflow only")
    revision = context(os.environ)
    paths, sums = inputs(ROOT, Path(os.environ["BUILD_FOLDER"]), revision, os.environ["RECEIPT_DIGEST"])
    publish(revision, os.environ["VERIFIED_RUN"], paths, sums)
