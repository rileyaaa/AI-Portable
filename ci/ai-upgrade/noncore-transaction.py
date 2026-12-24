"""Review a component upgrade and prove rollback in a runner-owned clean tree.

No in-place upgrade of a user's portable installation. Inputs are complete
owner-verified clean ZIPs, or the existing fixed official candidate stager.
No publishing, GitHub write, account access, or general-purpose overlay.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import tempfile
import zipfile

HERE=Path(__file__).resolve()
SCOPES={
    "runtime": ("tool/node/node.exe","tool/node/CHANGELOG.md","tool/node/LICENSE","tool/node/README.md",
                "tool/python/*","tool/cli-versions.json"),
    "adb": ("tool/android/platform-tools/","tool/portable-adb.py","tool/cli-versions.json"),
    "browser": ("b01/","tool/automation/playwright/","tool/automation/browser-manifest.json",
                "tool/automation/dependency-manifest.json","tool/automation/versions.json"),
    "python-dependencies": ("tool/python/Lib/site-packages/","tool/python-packages.in.txt",
                            "tool/python-packages.lock.txt","tool/cli-versions.json"),
    "skills": ("home/skills/","SKILLS.md"),
}


def selected_path(name,component):
    if component not in SCOPES:
        raise ValueError("Unknown reviewed component")
    for pattern in SCOPES[component]:
        if pattern.endswith("/*"):
            if name.startswith(pattern[:-1]) and "/" not in name[len(pattern)-1:] and not name.endswith("._pth"):
                return True
        elif pattern.endswith("/"):
            if name.startswith(pattern):
                return True
        elif name==pattern:
            return True
    return False


def ordinary(path, directory):
    info=path.lstat()
    good=stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink==1
    if not good or getattr(info,"st_file_attributes",0)&0x400:
        raise ValueError("Candidate contains a link or special entry")


def snapshot(root):
    ordinary(root,True)
    result={}
    for folder,dirs,files in os.walk(root,followlinks=False):
        folder=Path(folder)
        for name in dirs:
            ordinary(folder/name,True)
        for name in files:
            item=folder/name
            ordinary(item,False)
            rel=item.relative_to(root).as_posix()
            with item.open("rb") as f:
                result[rel]={"size":item.stat().st_size,"sha256":hashlib.file_digest(f,"sha256").hexdigest()}
    return result


def compare(before,after,component, *, generated_cleaner=False):
    changes={"added":sorted(after.keys()-before.keys()),
             "removed":sorted(before.keys()-after.keys()),
             "changed":sorted(k for k in before.keys()&after.keys() if before[k]!=after[k])}
    for name in (name for group in changes.values() for name in group):
        if generated_cleaner and name=="清理缓存.ps1" and name in before and name in after:
            continue  # Generated factory map, verified by the normal packager/manifest.
        if not selected_path(name,component):
            raise ValueError("Component modified an unrelated package member: "+name)
    return changes


def hash_map(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def rollback(lab,location,archive,sha,original,stage):
    # location is a new extraction created in this TemporaryDirectory,
    # never the user's source. Move the entire candidate away and restore
    # the checksum-verified, full original product at the same path.
    if location.parent!=lab or not location.is_dir() or location.is_symlink():
        raise ValueError("Only the disposable clean extraction may be rolled back")
    quarantine=lab/"old-candidate"
    if quarantine.exists():
        raise ValueError("Already used rollback slot")
    location.rename(quarantine)
    restored=stage(archive,location,sha)
    if snapshot(restored)!=original:
        raise ValueError("Rollback did not recreate the exact original byte map")
    return restored


def archive_digest(path):
    ordinary(path,False)
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def trusted_extract(archive,location,sha):
    # Only review an original complete clean package at the specified known
    # checksum. Reject unexpected path types and private/development state
    # before extracting; no interpretation of links or nonstandard entries.
    if archive_digest(archive)!=sha:
        raise ValueError("Clean package archive digest mismatch")
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    names=[]
    prefix="AI-Portable/"
    with zipfile.ZipFile(archive) as z:
        total=0
        for info in z.infolist():
            if (not info.filename.startswith(prefix) or info.is_dir() or info.flag_bits&1 or
                    stat.S_IFMT(info.external_attr>>16) not in (0,stat.S_IFREG)):
                raise ValueError("Invalid clean archive member type/root")
            total+=info.file_size
            if total>5*1024**3:
                raise ValueError("Clean candidate exceeds bounded size")
            name=info.filename[len(prefix):]
            if name!=pack["AGY_MEMBER"]:
                pack["reject_development_archive_member"](name)
            names.append(name)
        pack["unique_windows_names"](names)
        if len(names)!=len(set(names)) or "启动AI.bat" not in names:
            raise ValueError("Unexpected clean archive entries")
    stage=runpy.run_path(str(HERE.parents[1]/"ai-windows/google-account-recovery.py"))["stage"]
    return stage(archive,location,sha)


def verify_manifest(archive,sha,manifest,manifest_sha):
    if archive_digest(manifest)!=manifest_sha:
        raise ValueError("Owner manifest digest mismatch")
    meta=json.loads(manifest.read_bytes())
    if (meta["package_kind"] not in ("owner-local","owner-core-candidate","owner-release")
            or not isinstance(meta.get("files"),dict)):
        raise ValueError("Clean owner manifest required")
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    if archive_digest(archive)!=sha:
        raise ValueError("Owner package digest mismatch")
    pack["verify_zip"](archive,meta["files"],codex_version=meta["codex_version"],ai_development=True)
    return meta["files"]


def review_pair(original,original_sha,candidate,candidate_sha,component,
                original_manifest,original_manifest_sha,candidate_manifest,candidate_manifest_sha):
    # A separately approved Python lock/skill update can be built by the
    # existing packager, then qualified against its preceding clean ZIP.
    # This command does not create or approve the candidate.
    if component not in SCOPES:
        raise ValueError("Unknown reviewed component")
    before_expected=verify_manifest(original,original_sha,original_manifest,original_manifest_sha)
    after_expected=verify_manifest(candidate,candidate_sha,candidate_manifest,candidate_manifest_sha)
    stage=trusted_extract
    with tempfile.TemporaryDirectory(prefix="r3-component-review-",dir=os.environ.get("RUNNER_TEMP")) as d:
        lab=Path(d)
        before=snapshot(stage(original,lab/"before",original_sha))
        location=lab/"active"
        after=snapshot(stage(candidate,location,candidate_sha))
        if before!=before_expected or after!=after_expected:
            raise ValueError("Extracted member map differs from the owner manifests")
        changes=compare(before,after,component,generated_cleaner=True)
        rollback(lab,location,original,original_sha,before,stage)
        print("R3_COMPONENT_PACKAGE_DIFF_ROLLBACK=PASS",
              json.dumps({"component":component,"counts":{k:len(v) for k,v in changes.items()},
                          "before":hash_map(before),"candidate":hash_map(after)},sort_keys=True))
        print("Full native candidate tests still required. No installed package or release modified.")
    return changes


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original",type=Path,required=True)
    p.add_argument("--original-sha256",required=True)
    p.add_argument("--candidate",type=Path,required=True)
    p.add_argument("--candidate-sha256",required=True)
    p.add_argument("--component",choices=tuple(SCOPES),required=True)
    p.add_argument("--original-manifest",type=Path,required=True)
    p.add_argument("--original-manifest-sha256",required=True)
    p.add_argument("--candidate-manifest",type=Path,required=True)
    p.add_argument("--candidate-manifest-sha256",required=True)
    a=p.parse_args()
    review_pair(a.original,a.original_sha256,a.candidate,a.candidate_sha256,a.component,
                a.original_manifest,a.original_manifest_sha256,a.candidate_manifest,a.candidate_manifest_sha256)


if __name__=="__main__":
    main()
