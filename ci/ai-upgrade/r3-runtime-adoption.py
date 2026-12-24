"""One reviewed R3 update: official sources -> exact Windows candidate -> same Git commit."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
UP = runpy.run_path(str(ROOT / "ci/ai-upgrade/upgrade.py"))
QUAL = runpy.run_path(str(ROOT / "ci/ai-upgrade/qualify-tools.py"))
PACKAGER = "tool/package-release.py"
RUNTIME = "tool/cli-versions.json"
PLAN = "ci/ai-upgrade/r3-runtime-adoption.json"
NODE, PYTHON, COREPACK, NPM = "26.15.1", "3.14.11", "0.37.0", "11.21.3"
# Only these reviewed, redistributable upstream inputs can enter the write job.
SOURCES = {
    "node-zip": (*QUAL["UPSTREAM"]["node-zip"], f"node-v{NODE}-win-x64"),
    "python-patch-zip": (*QUAL["UPSTREAM"]["python-patch-zip"], ""),
    "corepack-0.37.0": (
        "https://registry.npmjs.org/corepack/-/corepack-0.37.0.tgz", 115242,
        "6d6d915f2ff791d251248003ba839842735be525adec278f7058755c51f5ef60", "package"),
}
COREPACK_INTEGRITY = "UUwGVbTx7z3torUdJiXulXyhbU5T1KCpXamE5ol0COoO17+brpf26jy5ehZvG0Lo4tj2KRI1/c7oQkhYGWrTiw=="
SHA = re.compile(r"[0-9a-f]{64}")
REPO = "rileyaaa/AI-Portable"
REPO_ID, OWNER_ID = 1426337408, 122988789
AGREEMENT = "adopt-r3-runtime"
require, git, head = (UP[k] for k in ("require", "git", "head"))


def record(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def file_record(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400, "Not an ordinary file")
    return {"size": info.st_size, "sha256": QUAL["digest"](path).hex()}


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()


def extract(folder, local=None):
    import urllib.request
    result = {}
    for name, (url, size, sha, prefix) in SOURCES.items():
        archive = (local or folder) / (name + ".raw")
        if local is None:
            with urllib.request.urlopen(url, timeout=55) as src, archive.open("xb") as dst:
                require(src.geturl() == url and src.status == 200, "Unexpected upstream URL")
                remaining = size
                while remaining:
                    data = src.read(min(remaining, 1024 * 1024))
                    require(data, "Truncated upstream archive")
                    dst.write(data)
                    remaining -= len(data)
                require(not src.read(1), "Oversized upstream archive")
        require(file_record(archive) == {"size": size, "sha256": sha}, "Upstream hash differs: " + name)
        if name.startswith("corepack-"):
            require(base64.b64encode(QUAL["digest"](archive, "sha512")).decode() == COREPACK_INTEGRITY,
                    "Corepack registry integrity differs")
        result[name] = folder / name
        QUAL["unpack"](archive, result[name], prefix, is_tar=name.startswith("corepack-"))
    return result


def build_updates(root, archives):
    node, python, corepack = (archives[key] for key in SOURCES)
    previous = lambda name: root / name
    py_files = {p.name for p in python.iterdir()}
    require(all(p.is_file() for p in python.iterdir()) and "LICENSE.txt" in py_files
            and all((previous("tool/python") / n).is_file() for n in py_files), "Python embed layout changed")
    require((python / "LICENSE.txt").read_bytes() == previous("tool/python/LICENSE.txt").read_bytes(),
            "Unexpected Python license change")
    QUAL["pe_arch"](node / "node.exe", 0x8664)
    QUAL["pe_arch"](python / "python.exe", 0x8664)
    for name in sorted(py_files):
        if name.lower().startswith("vcruntime"):
            require((python / name).read_bytes() == previous("tool/python/" + name).read_bytes(),
                    "Unexpected redistribution scope change for Microsoft runtime")
    npm_prefix = "tool/node/node_modules/npm/"
    npm = node / "node_modules/npm"
    npm_tracked = [n.removeprefix(npm_prefix) for n in git(root, "ls-files", npm_prefix).splitlines()]
    require(set(npm_tracked) == {p.relative_to(npm).as_posix() for p in npm.rglob("*") if p.is_file()}
            and len(npm_tracked) == 1927 and json.loads((npm / "package.json").read_bytes())["version"] == NPM
            and all(file_record(npm / n) == file_record(previous(npm_prefix + n)) for n in npm_tracked),
            "The Node release does not contain the exact unchanged npm installation")
    corepack_prefix = "tool/node/node_modules/corepack/"
    cp = json.loads((corepack / "package.json").read_bytes())
    corepack_paths = {p.relative_to(corepack).as_posix() for p in corepack.rglob("*") if p.is_file()}
    require(cp["name"] == "corepack" and cp["version"] == COREPACK and cp["license"] == "MIT"
            and "LICENSE.md" in corepack_paths and len(corepack_paths) == 54
            and {n.removeprefix(corepack_prefix) for n in git(root, "ls-files", corepack_prefix).splitlines()} == corepack_paths,
            "Unexpected official Corepack layout or licence")
    candidates = {f"tool/node/{n}": node / n for n in ("node.exe", "CHANGELOG.md", "LICENSE", "README.md")}
    candidates.update({"tool/python/" + n: python / n for n in py_files if n != "python314._pth"})
    candidates.update({corepack_prefix + n: corepack / n for n in corepack_paths})
    changed = {n: p.read_bytes() for n, p in candidates.items()
               if file_record(previous(n)) != file_record(p)}
    runtime = UP["obj"](previous(RUNTIME).read_bytes())
    for name, expected in runtime["runtime_sha256"].items():
        require(file_record(previous(name))["sha256"] == expected, "Base runtime pin differs: " + name)
        if name in changed:
            runtime["runtime_sha256"][name] = record(changed[name])["sha256"]
    require(runtime["runtime_versions"]["node"] == "26.14.0" and runtime["runtime_versions"]["python"] == "3.14.10"
            and "corepack" not in runtime["runtime_versions"], "Unexpected runtime base versions")
    runtime["runtime_versions"].update(node=NODE, python=PYTHON, corepack=COREPACK, npm=NPM)
    changed[RUNTIME] = json_bytes(runtime)
    return changed


def describe(root, updates):
    return {n: [file_record(root / n), record(data)] for n, data in sorted(updates.items())}


def packager_update(original, changes):
    # Add an explicit byte-for-byte delta against the original approved owner
    # inventory. Never change the approved digest, layout, allowlist, or release tag.
    token = b"\n\ndef reviewed_settings_baseline("
    require(original.count(token) == 1 and b"R3_RUNTIME_ADOPTION_DELTA" not in original,
            "Original inventory adapter changed")
    guard = json_bytes(changes).rstrip(b"\n")
    return original.replace(token, b"\n\n# R3_RUNTIME_ADOPTION_DELTA: byte reviewed, including unchanged LFS policy.\n"
                            b"SETTINGS_DELTA.update(" + guard + b")" + token)


def plan_for(root):
    return UP["obj"]((root / PLAN).read_bytes())


def stage(root, folder, plan, local=None):
    base = head(root)
    require(not git(root, "status", "--porcelain") and
            file_record(root / PACKAGER)["sha256"] == plan["packager_before"], "Unreviewed checkout or packager")
    updates = build_updates(root, extract(folder, local))
    changes = describe(root, updates)
    require(changes == plan["members"], "Source differs from the narrowly approved manifest")
    updates[PACKAGER] = packager_update((root / PACKAGER).read_bytes(), changes)
    require(record(updates[PACKAGER])["sha256"] == plan["packager_after"], "Inventory adapter not byte reviewed")
    paths = sorted(updates)
    tracked = set(git(root, "ls-files", "--", *paths).splitlines())
    require(tracked == set(paths), "Unexpected new or missing source member")
    for name, data in updates.items():
        progress = root / name
        for parent in progress.parents:
            if parent == root:
                break
            st = parent.lstat()
            require(stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 0x400,
                    "Unexpected linked source ancestor")
        require(not progress.is_symlink(), "Unexpected linked product file")
        progress.write_bytes(data)
    git(root, "add", "--", *paths)
    require(set(git(root, "diff", "--cached", "--name-only").splitlines()) == set(paths),
            "Unexpected staged source")
    for name, data in updates.items():
        staged = git(root, "show", ":" + name, raw=True)
        if name == "tool/node/node.exe":
            oid = changes[name][1]["sha256"]
            pointer = ("version https://git-lfs.github.com/spec/v1\noid sha256:" + oid +
                       "\nsize " + str(len(data)) + "\n").encode()
            require(staged == pointer, "Node must retain the checked Git LFS object")
        else:
            require(staged == data, "Unexpected content filter: " + name)
    # Same reviewed commit on Windows and Linux, without issuing any remote write.
    stamp = git(root, "show", "-s", "--format=%ct", base) + " +0000"
    env = dict(os.environ, **{f"GIT_{role}_{key}": value
               for role in ("AUTHOR", "COMMITTER")
               for key, value in (("DATE", stamp), ("NAME", "github-actions[bot]"),
                                  ("EMAIL", "41898282+github-actions[bot]@users.noreply.github.com"))})
    tree = git(root, "write-tree")
    candidate = git(root, "-c", "commit.gpgsign=false", "commit-tree", tree, "-p", base,
                    "-m", "Adopt reviewed R3 Node, Python and Corepack runtime bytes", env=env)
    git(root, "reset", "--soft", candidate)
    require(head(root) == candidate and not git(root, "status", "--porcelain"), "Candidate checkout differs")
    return candidate, tree


def auth(event, env):
    repo = event["repository"]
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_REF"] == "refs/heads/main"
            and env["GITHUB_REPOSITORY"] == repo["full_name"] == REPO
            and repo["id"] == REPO_ID and repo["owner"]["id"] == OWNER_ID
            and repo["private"] is True and event["sender"]["id"] == OWNER_ID
            and env["GITHUB_ACTOR"] == "rileyaaa" == env["GITHUB_TRIGGERING_ACTOR"]
            and env["GITHUB_RUN_ATTEMPT"] == "1"
            and event["inputs"] == {"authorization": AGREEMENT}, "Fresh owner-only private dispatch required")
    sha = env["GITHUB_SHA"]
    require(re.fullmatch(r"[a-f0-9]{40}", sha), "Expected exact base source")
    return sha


def receipt(root, plan, archive, manifest, checksums, base):
    candidate = head(root)
    result = UP["obj"](manifest.read_bytes())
    require(git(root, "rev-parse", "HEAD^") == base and result["package_kind"] == "owner-local"
            and result["source_commit"] == candidate and result["archive"] == archive.name
            and result["file_count"] == len(result["files"]) == plan["package_members"],
            "Package source, standard structure or file count differs")
    require(all(result["files"].get(name) == pair[1] for name, pair in plan["members"].items()), "ZIP runtime bytes differ")
    require(SHA.fullmatch(result["inventory_sha256"]), "Invalid package inventory")
    hashes = {p.name: file_record(p)["sha256"] for p in (archive, manifest)}
    require(checksums.read_bytes() == "".join(f"{sha}  {name}\n" for name, sha in hashes.items()).encode("ascii"),
            "Three-part package checksum differs")
    return {"candidate": candidate, "tree": git(root, "rev-parse", "HEAD^{tree}"),
            "archive_sha256": hashes[archive.name], "manifest_sha256": hashes[manifest.name],
            "sums_sha256": file_record(checksums)["sha256"], "inventory_sha256": result["inventory_sha256"]}


def approve(root, candidate, tree, plan, expected, cache, *, get_remote, upload):
    base = os.environ["GITHUB_SHA"]
    require(get_remote(root) == base and git(root, "rev-parse", "HEAD^") == base, "main moved after dispatch")
    require(expected["candidate"] == candidate and expected["tree"] == tree
            and all(SHA.fullmatch(expected[key]) for key in ("archive_sha256", "manifest_sha256", "sums_sha256", "inventory_sha256")),
            "Cannot reproduce exact Windows acceptance")
    upload(root, {"tool/node/node.exe": dict(plan["members"]["tool/node/node.exe"][1], lfs=True)}, cache)
    require(get_remote(root) == base, "main moved before Git push")
    git(root, "push", "origin", candidate + ":refs/heads/main")
    require(get_remote(root) == candidate, "Remote main readback differs")


def main():
    base = auth(UP["obj"](Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()), os.environ)
    plan = plan_for(ROOT)
    if sys.argv[1:] == ["verify-programs"]:
        require(os.name == "nt" and git(ROOT, "rev-parse", "HEAD^") == base
                and head(ROOT) == os.environ["AI_R3_CANDIDATE_COMMIT"], "Expected tested runtime candidate")
        package = Path(os.environ["AI_ROOT"])
        versions = UP["obj"]((package / RUNTIME).read_bytes())["runtime_versions"]
        require(all(versions[name] == value for name, value in
                    (("node", NODE), ("python", PYTHON), ("corepack", COREPACK), ("npm", NPM))),
                "The extracted package doesn't have the frozen runtime versions")
        QUAL["native"](package, ROOT, runtime_only=True)
        return
    if sys.argv[1:] == ["receipt"]:
        require(os.name == "nt", "Windows package acceptance only")
        archive = Path(os.environ["AI_VERIFIED_ARCHIVE"])
        accepted = receipt(ROOT, plan, archive, Path(os.environ["AI_VERIFIED_MANIFEST"]),
                           archive.with_name("SHA256SUMS"), base)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            for key, value in accepted.items():
                print(key + "=" + value, file=file)
        print("R3_RUNTIME_FINAL_WINDOWS=PASS " + json.dumps(accepted, sort_keys=True))
        return
    write = sys.argv[1:] == ["promote"]
    require((sys.argv[1:] == ["stage"] and os.name == "nt") or (write and os.name == "posix"),
            "Unexpected platform or operation")
    require(head(ROOT) == base, "Wrong workflow checkout")
    with tempfile.TemporaryDirectory(prefix="r3-official-runtime-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        folder = Path(tmp)
        candidate, tree = stage(ROOT, folder, plan)
        if write:
            expected = {k: os.environ["VERIFIED_" + k.upper()] for k in
                        ("candidate", "tree", "archive_sha256", "manifest_sha256", "sums_sha256", "inventory_sha256")}
            promote = runpy.run_path(str(ROOT / "ci/ai-upgrade/promote.py"))
            approve(ROOT, candidate, tree, plan, expected, folder / "remote-lfs",
                    get_remote=promote["remote"], upload=promote["upload"])
            print("R3_RUNTIME_PROMOTED=" + candidate)
        else:
            with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
                print("AI_R3_CANDIDATE_COMMIT=" + candidate, file=f)
            print("R3_RUNTIME_NATIVE_TEST_SOURCE=" + candidate)


if __name__ == "__main__":
    main()
