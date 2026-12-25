"""Clean R3 release from the one promoted main revision. Never publish candidate artifacts."""
import os
from pathlib import Path
import re
import runpy
import sys

ROOT = Path(__file__).resolve().parents[2]
up = runpy.run_path(str(ROOT / "ci/ai-upgrade/upgrade.py"))
policy = runpy.run_path(str(ROOT / "ci/ai-upgrade/promote.py"))
owner = up["module"](ROOT / ".github/maintenance/owner-preview.py", "owner")
require, git = up["require"], up["git"]


def release_visibility(env):
    visibility = env.get("RELEASE_VISIBILITY")
    require(visibility == "private" or
            (visibility == "public" and env.get("PUBLIC_RELEASE") == "true"),
            "Public release requires explicit redistribution confirmation")
    return visibility


def context():
    release_visibility(os.environ)
    sha = os.environ["ACCEPTED_SHA"]
    require(os.environ["GITHUB_REPOSITORY"] == owner.REPO and os.environ["GITHUB_ACTOR"] == owner.OWNER
            and os.environ["GITHUB_REF"] == "refs/heads/main" and os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
            and up["head"](ROOT) == sha, "Unexpected release context")
    base = git(ROOT, "rev-parse", "HEAD^")
    receipt = up["obj"]((ROOT / policy["RECORD"]).read_bytes())
    plan = receipt["sources"]
    approved = (ROOT / policy["LOCK"]).read_text().strip()
    require(approved == receipt["proposed_owner_inventory_sha256"], "Package acceptance pin changed")
    changed = set(git(ROOT, "-c", "core.quotepath=false", "diff", "--name-only", base, sha).splitlines())
    pkg = up["module"](ROOT / up["PACKAGER"], "packager")
    tag = pkg.OWNER_TAGS["r3"]
    if receipt["classification"] == "revalidate":
        policy["validate_revalidation"](receipt, plan, base, approved, tag)
        require(changed == {policy["RECORD"]}, "Unreviewed change in revalidated revision")
    else:
        policy["validate"](receipt, plan, base)
        require(changed == set(receipt["tracked_changes"]) | {policy["RECORD"], policy["LOCK"]},
                "Unreviewed change in promoted revision")
    for name, row in receipt["tracked_changes"].items():
        require(owner.digest(ROOT / name) == row["sha256"], "Changed accepted file: " + name)
    os.environ["GITHUB_SHA"] = sha  # reusable job context otherwise refers to the pre-upgrade base
    version = plan["codex"]["version"]
    up["stable"](version)
    require(re.fullmatch("v" + re.escape(version) + r"-portable\.3-rc\.[1-9][0-9]*", tag), "Unexpected tag")
    requested = os.environ.get("REQUESTED_TAG")
    require((requested == tag) if requested else os.environ["DISPATCH_SHA"] == base, "Incorrect release request")
    owner.TAG, owner.LABEL = tag, "AI Portable " + tag
    return sha, receipt, pkg


def tested_archive(receipt):
    plan = receipt["sources"]
    if receipt.get("classification") == "revalidate":
        name = "AI-Portable-" + owner.TAG + "-windows-x64.zip"
    else:
        name = "AI-Portable-candidate-codex-{}-agy-{}-windows-x64.zip".format(
            plan["codex"]["version"], plan["google"]["version"])
    require(set(receipt["package"]) == {name, owner.MANIFEST, owner.SUMS},
            "Candidate receipt is missing the exact tested asset set")
    return receipt["package"][name]


def verify(folder, sha, receipt, pkg):
    require(folder.parent == ROOT / "tmp" and re.fullmatch("release-[a-z0-9_]+", folder.name),
            "Unexpected output directory")
    pkg.check_root(folder)
    archive = "AI-Portable-" + owner.TAG + "-windows-x64.zip"
    files = {n: pkg.package_file(folder, n) for n in (archive, owner.MANIFEST, owner.SUMS)}
    require(set(files) == {p.name for p in folder.iterdir()}, "Unexpected output file")
    hashes = {k: owner.digest(v) for k, v in files.items()}
    require(tested_archive(receipt) == {"size": files[archive].stat().st_size, "sha256": hashes[archive]}
            and files[owner.SUMS].read_bytes() ==
            "".join(f"{hashes[n]}  {n}\n" for n in (archive, owner.MANIFEST)).encode("ascii"),
            "Rebuilt ZIP differs from tested bytes or checksums differ")
    m = up["obj"](files[owner.MANIFEST].read_bytes())
    require(m["source_commit"] == sha and m["package_kind"] == "owner-local" and m["archive"] == archive
            and m["release_version"] == owner.TAG and m["target"] == "x86_64-pc-windows-msvc"
            and m["codex_version"] == receipt["sources"]["codex"]["version"]
            and m["antigravity"] == {**pkg.AGY_PIN, "delivery": "bundled"} and m["google_input"] == "git-lfs"
            and m["antigravity"]["version"] == receipt["sources"]["google"]["version"]
            and m["file_count"] == len(m["files"]) == receipt["archive_members"]
            and pkg.verify_owner(ROOT, m["files"]) == m["inventory_sha256"] == receipt["archive_members_sha256"],
            "Release does not match Windows inventory")
    return files, hashes, m


def publish(sha, files, hashes, m):
    tag, request = owner.TAG, owner.request
    archive = m["archive"]
    body = f"""## AI Portable · Windows x64
- Codex {m['codex_version']}、Google Antigravity CLI {m['antigravity']['version']}、Chromium {m['browser_version']}。
- R3 純淨包共 {m['file_count']:,} 個檔案，不含個人登入、工作區、日誌或快取。沿用便攜隔離、雙開與清理保留規則。
- Windows 驗證涵蓋啟動、設定傳遞、原生解析、代理握手、本機模型請求與清理。未驗真人登入、雲端模型及登入後終端重影。

## 使用與校驗
下載 `{archive}`，核對 SHA256SUMS，完整解壓至新的本機 NTFS 目錄，執行 `启动AI.bat`。按 1 啟動 Codex，按 2 啟動 Google。首次使用自動儲存預設設定。

ZIP SHA-256 `{hashes[archive]}`
來源 `{sha}` · [Actions](https://github.com/{owner.REPO}/actions/runs/{os.environ['GITHUB_RUN_ID']})"""
    owner.guard(sha, visibility=release_visibility(os.environ))
    owner.fresh()
    draft = request("/releases", method="POST", body=dict(tag_name=tag, target_commitish=sha,
                    name=owner.LABEL, body=body, draft=True, prerelease=True, make_latest="false"))
    ident = int(draft["id"])
    require(ident > 0 and draft["draft"] and draft["tag_name"] == tag and not draft["assets"]
            and draft["target_commitish"] == sha, "Unexpected draft")
    path = f"/releases/{ident}"
    for name, file in files.items():
        owner.guard(sha, visibility=release_visibility(os.environ))
        with file.open("rb") as stream:
            item = request(path + "/assets?name=" + name, method="POST", upload=stream)
        require(item["name"] == name and item["digest"] == "sha256:" + hashes[name], "Upload differs")
        owner.readback(item, hashes[name])
    private = request(path)
    owner.assets(private, ident, sha, files, hashes, True)
    require(private["body"].replace("\r\n", "\n").strip() == body.strip(), "Draft notes changed")
    owner.guard(sha, visibility=release_visibility(os.environ))
    require(request("/git/ref/tags/" + tag, absent=True) is None, "Concurrent tag exists")
    request(path, method="PATCH", body=dict(draft=False, prerelease=True, make_latest="false"))
    actual = request("/releases/tags/" + tag)
    owner.assets(actual, ident, sha, files, hashes, False)
    ref = request("/git/ref/tags/" + tag)["object"]
    require(ref["type"] == "commit" and ref["sha"] == sha, "Release tag differs")
    print("Verified RC: " + actual["html_url"])


def main():
    sha, receipt, pkg = context()
    if sys.argv[1:] == ["build"]:
        result = pkg.build_release(ROOT, "r3", ai_development=True, owner_only=True)
        folder = Path(result["output_dir"])
        _, hashes, _ = verify(folder, sha, receipt, pkg)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print("folder=" + str(folder), file=out)
            print("digest=" + hashes[owner.SUMS], file=out)
    else:
        require(sys.argv[1:] == ["publish"], "Unrecognized operation")
        files, hashes, meta = verify(Path(os.environ["BUILD_FOLDER"]), sha, receipt, pkg)
        require(hashes[owner.SUMS] == os.environ["SUMS_DIGEST"], "Build handoff changed")
        publish(sha, files, hashes, meta)


if __name__ == "__main__":
    main()
