"""Bind the readback to the current upload, then verify the local owner ZIP."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import sys
import zipfile

FIRST = "verification-first"
RETRY = "verification-retry"
NAMES = {"release-manifest.json", "SHA256SUMS"}


def require_upload(artifact_id, digest):
    # The action treats a blank ID as download-all and parses IDs as JS numbers.
    if (not re.fullmatch("[1-9][0-9]{0,15}", artifact_id) or int(artifact_id) >= 2**53
            or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("Missing or invalid verification upload identity")


def entries(directory):
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Invalid artifact directory")
    return list(directory.iterdir())


def require_empty_first(base):
    first = base / FIRST
    if os.path.lexists(first) and entries(first):
        raise ValueError("First download produced a payload; refusing retry")


def stage(base, built, digest, first, retry):
    if (first, retry) == ("success", "skipped"):
        directory = base / FIRST
    elif (first, retry) == ("failure", "success"):
        require_empty_first(base)
        directory = base / RETRY
    else:
        raise ValueError("No unambiguous download outcome")
    # The service supplies the outer filename. Never extract arbitrary names.
    files = entries(directory)
    if len(files) != 1:
        raise ValueError("Expected one raw verification archive")
    info = files[0].lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Invalid artifact file")
    folder = base / "readback"
    with files[0].open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("Download differs from this attempt's upload digest")
        stream.seek(0)
        with zipfile.ZipFile(stream) as receipt:
            if len(receipt.namelist()) != len(NAMES) or set(receipt.namelist()) != NAMES:
                raise ValueError("Unexpected artifact contents")
            folder.mkdir()
            for name in NAMES:
                original = built / name
                if receipt.getinfo(name).file_size != original.stat().st_size:
                    raise ValueError("Artifact size differs for " + name)
                data = receipt.read(name)
                if data != original.read_bytes():
                    raise ValueError("Artifact round-trip failed for " + name)
                with (folder / name).open("xb") as f:
                    f.write(data)
    return folder


def verify_identity(built, folder, packager, revision, commit):
    owner_tag = packager["OWNER_TAGS"].get(revision)
    if owner_tag is None:
        raise ValueError("Unknown owner RC revision")
    archive_name = f"AI-Portable-{owner_tag}-windows-x64.zip"
    manifest_data = (folder / "release-manifest.json").read_bytes()
    m = json.loads(manifest_data.decode("utf-8"))
    if (m["source_commit"] != commit or m["package_kind"] != "owner-local"
            or m["archive"] != archive_name or m["release_version"] != owner_tag
            or m["codex_version"] != packager["AI_CODEX_VERSION"]
            or m["antigravity"] != {**packager["AGY_PIN"], "delivery": "bundled"}
            or m["inventory_sha256"] != packager["verify_owner"](Path.cwd(), m["files"])
            or m["google_input"] != "git-lfs" or "excluded_files" in m or "httpx_build_inputs" in m):
        raise ValueError("Artifact identity mismatch")
    if {item.name for item in entries(built)} != NAMES | {archive_name}:
        raise ValueError("Expected exactly the owner ZIP, manifest and checksums")
    archive = folder / archive_name
    shutil.copyfile(built / archive_name, archive)
    with archive.open("rb") as stream:
        archive_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    manifest_sha256 = hashlib.sha256(manifest_data).hexdigest()
    expected = f"{archive_sha256}  {archive_name}\n{manifest_sha256}  release-manifest.json\n"
    if (folder / "SHA256SUMS").read_bytes() != expected.encode("ascii"):
        raise ValueError("Local ZIP or manifest differs from checksum receipt")
    return archive, m


def main():
    base = Path(os.environ["RUNNER_TEMP"])
    if sys.argv[1:] == ["before-retry"]:
        require_empty_first(base)
        if os.path.lexists(base / RETRY):
            raise ValueError("Retry directory already exists")
        return
    artifact_id, digest = os.environ["UPLOAD_ID"], os.environ["UPLOAD_SHA256"]
    require_upload(artifact_id, digest)
    if sys.argv[1:] == ["preflight"]:
        if any(os.path.lexists(base / name) for name in (FIRST, RETRY, "readback")):
            raise ValueError("Stale verification paths")
        return
    if sys.argv[1:]:
        raise ValueError("Invalid readback command")
    first, retry = os.environ["FETCH_OUTCOME"], os.environ["RETRY_OUTCOME"]
    folder = stage(base, Path(os.environ["BUILT"]), digest, first, retry)
    print(f"PASS verification upload ID={artifact_id} sha256={digest} first={first} retry={retry}")
    packager = runpy.run_path("tool/package-release.py")
    archive, m = verify_identity(Path(os.environ["BUILT"]), folder, packager,
                                 os.environ["OWNER_RELEASE_REVISION"], os.environ["GITHUB_SHA"])
    packager["verify_zip"](
        archive, m["files"], codex_version=m["codex_version"], ai_development=True)
    for name in ("cores/codex/codex.exe", "cores/antigravity/agy.exe"):
        with Path(name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != m["files"][name]["sha256"]:
                raise ValueError("Packed core differs from checkout: " + name)
    print("PASS both packed core digests match LFS checkout")
    dest = base / "移动 测试"
    dest.mkdir()
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
        print("AI_ROOT=" + str(dest / "AI-Portable"), file=f)
        print("AI_VERIFIED_ARCHIVE=" + str(archive), file=f)
    print("PASS readback and extracted members", len(m["files"]))


if __name__ == "__main__":
    main()
