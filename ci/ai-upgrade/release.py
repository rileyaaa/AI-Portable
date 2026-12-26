"""Clean R3 release from the one promoted main revision. Never publish candidate artifacts."""
import base64
import http.client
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


def previous_cores(history):
    """Compare against the published tag, even after a receipt-only revalidation."""
    prior = max((r for r in history if not r["draft"] and r.get("published_at")
                 and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-portable\.[23]-rc\.[1-9][0-9]*", r["tag_name"])),
                key=lambda r: r["published_at"], default=None)
    if not prior:
        return None
    tag = prior["tag_name"]
    try:
        versions = {}
        for key, path in (("codex", "cores/codex/runtime-manifest.json"),
                          ("google", "cores/antigravity/antigravity-core.json")):
            data = owner.request(f"/contents/{path}?ref={tag}")
            require(data["type"] == "file" and data["encoding"] == "base64"
                    and len(data["content"]) <= 131072, "Invalid previous core metadata")
            raw = base64.b64decode("".join(data["content"].split()), validate=True)
            versions[key] = up["obj"](raw)["version"]
            up["stable"](versions[key])
        require(tag.startswith("v" + versions["codex"] + "-"), "Previous version mismatch")
        return tag, versions
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
        print("::warning::无法核实上版核心清单，说明仅使用本次验收数据。")
        return None


def changes(tag, receipt, history):
    plan = receipt["sources"]
    versions = {k: plan[k]["version"] for k in ("codex", "google")}
    for value in versions.values():
        up["stable"](value)
    require(re.fullmatch("v" + re.escape(versions["codex"]) + r"-portable\.3-rc\.[1-9][0-9]*", tag),
            "Invalid release note tag")
    note = ROOT / "docs/releases" / (tag + ".md")
    if not history and not note.exists():
        note = ROOT / "docs/releases/v0.180.0-portable.3-rc.2.md"
    if note.exists():
        require(note.is_file() and not note.is_symlink() and note.stat().st_size <= 60000,
                "Invalid release note file")
        marker, _, text = note.read_text(encoding="utf-8").partition("\n")
        if marker == "<!-- append-auto -->":
            require(text.strip(), "Empty supplemental release notes")
            return core_changes(plan, versions, history) + "\n\n" + text.strip()
        require(marker == "<!-- codex={codex} google={google} -->".format(**versions)
                and text.strip(), "Release note versions or text do not match this build")
        return text.strip()

    return core_changes(plan, versions, history)


def core_changes(plan, versions, history):
    prior = previous_cores(history)
    if prior:
        ref, old = prior
        title = f"## 相比 [{ref}](https://github.com/{owner.REPO}/releases/tag/{ref})"
    else:
        old = {k: plan[k]["old_version"] for k in versions}
        title = "## 本次入库的核心变更"
    rows = []
    for key, label in (("codex", "Codex"), ("google", "Google Antigravity CLI")):
        up["stable"](old[key])
        if old[key] != versions[key]:
            rows.append(f"- {label} 从 {old[key]} 更新至 {versions[key]}。")
    if rows:
        return title + "\n\n" + "\n".join(rows)
    if prior:
        return title + "\n\n两个核心版本均未变化。本次发布已通过 Windows 验收的便携包。"
    return "## 本版内容\n\n本次发布已通过 Windows 验收的便携包，组件版本见下方清单。"


def release_body(sha, hashes, m, receipt, history):
    tag, archive = owner.TAG, m["archive"]
    repo = "https://github.com/" + owner.REPO
    body = f"""{changes(tag, receipt, history)}

## Windows x64 下载与校验

- 下载 `{archive}`，对照 `SHA256SUMS` 核对摘要。GitHub 自动生成的源码压缩包不能直接运行。
- 完整解压到新的本地 NTFS 目录，用 Windows PowerShell 5.1 环境运行 `启动AI.bat`。[使用与迁移说明]({repo}/blob/{sha}/docs/usage.md)
- Codex {m['codex_version']} · Google Antigravity CLI {m['antigravity']['version']} · Chromium {m['browser_version']} · {m['file_count']:,} 个文件。逐项清单见 `release-manifest.json`。

ZIP SHA-256　`{hashes[archive]}`

[源码 {sha[:8]}]({repo}/commit/{sha}) · [发布核验]({repo}/actions/runs/{os.environ['GITHUB_RUN_ID']})"""
    require(len(body) <= 125000, "Release notes too long")
    return body


def publish(sha, files, hashes, m, receipt):
    tag, request = owner.TAG, owner.request
    owner.guard(sha, visibility=release_visibility(os.environ))
    history = owner.fresh()
    body = release_body(sha, hashes, m, receipt, history)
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
    require(actual["body"].replace("\r\n", "\n").strip() == body.strip(), "Published notes changed")
    ref = request("/git/ref/tags/" + tag)["object"]
    require(ref["type"] == "commit" and ref["sha"] == sha, "Release tag differs")
    print("Verified RC: " + actual["html_url"])
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as report:
        print(f"## 已发布 [{tag}]({actual['html_url']})\n\n三件资产及发布说明已回读核对。\n\n" + body, file=report)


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
        publish(sha, files, hashes, meta, receipt)


if __name__ == "__main__":
    main()
