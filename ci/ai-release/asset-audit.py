#!/usr/bin/env python3
"""Inventory an immutable Git tree and optionally read back an existing release.

No runtime is executed or hydrated. Do not use a working-tree walk: local
profiles, credentials and work files never enter the inventory.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import zipfile


LFS = re.compile(
    rb"version https://git-lfs\.github\.com/spec/v1\n"
    rb"oid sha256:([0-9a-f]{64})\nsize (0|[1-9][0-9]*)\n"
)
SHA256 = re.compile(r"[0-9a-f]{64}")
BINARIES = {".exe", ".dll", ".pyd", ".sys", ".ocx", ".com"}
CODE = {".ps1", ".psm1", ".py", ".js", ".mjs", ".cjs", ".cmd", ".bat", ".sh"}
SCOPES = (
    ("tool/python/Lib/site-packages/", "python-wheels"),
    ("tool/python/", "python-runtime"),
    ("tool/node/", "node-runtime-and-npm"),
    ("tool/android/", "android"),
    ("tool/automation/playwright/", "playwright"),
    ("tool/automation/course/", "ocr-and-course"),
    ("tool/automation/", "browser-and-desktop-adapters"),
    ("tool/git/", "git-bootstrap"),
    ("tool/bin/", "shared-cli"),
    ("tool/licenses/", "third-party-notices"),
    ("tool/", "shared-adapters"),
    ("cores/codex/", "codex-core"),
    ("cores/antigravity/", "antigravity-core"),
    ("b01/", "chromium"),
    ("home/skills/", "skills"),
    ("home/plugins/", "plugin-source"),
    ("home/.agents/plugins/", "plugin-catalog"),
    ("config/", "profiles"),
    ("system/", "launch-adapters"),
    ("docs/package/", "package-authored-docs"),
    ("docs/", "repository-docs"),
    ("Version_History/", "compatibility-presets-and-model-tools"),
    ("tests/", "tests"),
    ("ci/", "verification"),
    (".github/", "maintenance"),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def scope(path):
    return next((label for prefix, label in SCOPES if path.startswith(prefix)), "root-and-scaffolding")


def kind(path):
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in BINARIES:
        return "native"
    if suffix in CODE:
        return "script"
    if suffix in {".wim", ".whl", ".cab", ".pak", ".zip", ".jar", ".7z"}:
        return "archive-or-runtime-data"
    if suffix in {".md", ".txt", ".rst", ".html", ".pdf"}:
        return "documentation-or-text"
    return "resource"


def git(root, *argv):
    return subprocess.check_output(["git", "-C", str(root), *argv])


@dataclass(frozen=True)
class Entry:
    name: str
    blob: str
    size: int
    sha256: str | None = None


def valid_path(path):
    parts = path.split("/")
    require(parts and all(p and p not in {".", ".."} and "\\" not in p
                         and not any(ord(c) < 32 for c in p) for p in parts),
            "Unexpected tree or ZIP member path")


def source_inventory(root, ref):
    commit = git(root, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "Unexpected source commit")
    entries = []
    lfs_oids = {}
    for row in git(root, "ls-tree", "-r", "-z", "-l", commit).split(b"\0"):
        if not row:
            continue
        info, raw_path = row.split(b"\t", 1)
        mode, typ, oid, raw_size = info.split()
        require(typ == b"blob" and mode in {b"100644", b"100755"},
                "Unexpected non-regular Git member")
        name, blob, size = raw_path.decode("utf-8"), oid.decode("ascii"), int(raw_size)
        valid_path(name)
        # A supported LFS pointer is a small Git blob. Never hydrate it or
        # look inside the user's working-tree paths to know its payload identity.
        if 120 <= size <= 160:
            if blob not in lfs_oids:
                lfs_oids[blob] = LFS.fullmatch(git(root, "cat-file", "blob", blob))
            pointer = lfs_oids[blob]
            if pointer:
                entries.append(Entry(name, blob, int(pointer[2]), pointer[1].decode("ascii")))
                continue
        entries.append(Entry(name, blob, size))
    require(len({x.name.casefold() for x in entries}) == len(entries),
            "Windows case-colliding tree")
    return commit, entries


def identity(f):
    return hashlib.file_digest(f, "sha256").hexdigest()


def strict_json(data):
    def pairs(items):
        value = {}
        for k, v in items:
            require(k not in value, "Duplicate manifest key")
            value[k] = v
        return value
    return json.loads(data, object_pairs_hook=pairs)


def release_inventory(manifest):
    raw = manifest.read_bytes()
    require(len(raw) <= 12 * 1024**2, "Unexpectedly large release manifest")
    d = strict_json(raw)
    entries = d["files"]
    require(type(entries) is dict and len(entries) == d["file_count"], "Manifest file count differs")
    require(len(set(n.casefold() for n in entries)) == len(entries), "Manifest case collision")
    for name, meta in entries.items():
        valid_path(name)
        require(type(meta["size"]) is int and meta["size"] >= 0 and SHA256.fullmatch(meta["sha256"]),
                "Malformed release file descriptor")
    return d, entries, hashlib.sha256(raw).hexdigest()


def check_archive(archive, expected, entries):
    require(SHA256.fullmatch(expected or ""), "Provide known official archive SHA-256")
    with archive.open("rb") as f:
        require(identity(f) == expected, "Release ZIP SHA-256 differs")
    with zipfile.ZipFile(archive) as zipped:
        items = {}
        for info in zipped.infolist():
            path = info.filename
            prefix = "AI-Portable/"
            require(path.startswith(prefix) and not info.is_dir() and not info.flag_bits & 1,
                    "Unexpected ZIP root, directory or encryption")
            mode = info.external_attr >> 16
            require(not stat.S_ISLNK(mode), "Unexpected symlink in ZIP")
            relative = path[len(prefix):]
            valid_path(relative)
            require(relative not in items, "Duplicate ZIP member")
            items[relative] = info
        require(set(items) == set(entries), "ZIP paths differ from manifest")
        for name, file in items.items():
            pin = entries[name]
            require(file.file_size == pin["size"], "ZIP member size differs: " + name)
            with zipped.open(file) as inp:
                require(identity(inp) == pin["sha256"], "ZIP member digest differs: " + name)
    return expected


def grouped(files, namesize):
    groups = {}
    for value in files:
        name, size = namesize(value)
        g = groups.setdefault(scope(name), {"files": 0, "bytes": 0, "kinds": Counter()})
        g["files"] += 1
        g["bytes"] += size
        g["kinds"][kind(name)] += 1
    return groups


def audit(root, ref, manifest, archive, expected, include_members=False):
    commit, files = source_inventory(root, ref)
    out = {"source_commit": commit, "tracked_files": len(files),
           "tracked_lfs_objects": sum(f.sha256 is not None for f in files),
           "source_groups": grouped(files, lambda f: (f.name, f.size))}
    if include_members:
        out["tracked"] = {f.name: {"blob": f.blob, "size": f.size, "lfs_sha256": f.sha256,
                                  "scope": scope(f.name), "kind": kind(f.name)} for f in files}
    if manifest is not None:
        release, entries, manifest_hash = release_inventory(manifest)
        out["release"] = {"source_commit": release["source_commit"], "members": len(entries),
                          "manifest_sha256": manifest_hash,
                          "groups": grouped(entries.items(), lambda value: (value[0], value[1]["size"]))}
        if archive is not None:
            out["release"]["archive_sha256"] = check_archive(archive, expected, entries)
        aliases = {f.name: f for f in files}
        out["release"]["present_under_same_source_path"] = len(set(aliases) & entries.keys())
        out["release"]["lfs_payloads_matching_source_by_name"] = sum(
            name in aliases and aliases[name].sha256 == meta["sha256"]
            and aliases[name].size == meta["size"] for name, meta in entries.items()
        )
        if include_members:
            out["release"]["members_by_path"] = entries
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--members", action="store_true")
    args = parser.parse_args()
    if bool(args.archive) != bool(args.archive_sha256) or args.archive and not args.manifest:
        parser.error("--archive requires --manifest and --archive-sha256")
    print(json.dumps(audit(args.repo, args.ref, args.manifest, args.archive,
                           args.archive_sha256, args.members), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
