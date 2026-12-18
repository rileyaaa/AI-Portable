"""Test the existing private R2 release and current cleanup on hosted Windows."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import tempfile
import zipfile

TAG = "v0.177.3-portable.2-rc.1"
RELEASE = f"AI-Portable-{TAG}-windows-x64.zip"
ZIP_SHA = "a6905f669a4c7e0605a695d0002653db557ff1bce6e4c21d8b2eef645f309372"
MANIFEST_SHA = "816068dba02d0137a998bd8bffdd10595dcf34149491ec01fe504d1da8fe23d4"
PREFIX = "AI-Portable/"
CHECKOUT = Path(__file__).resolve().parents[2]


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def read_and_extract(download, output):
    archive = download / RELEASE
    receipt = download / "release-manifest.json"
    require(sha(archive) == ZIP_SHA and archive.stat().st_size == 619071319, "old release ZIP identity")
    require(sha(receipt) == MANIFEST_SHA, "old release manifest identity")
    manifest = json.loads(receipt.read_bytes())
    require(manifest["source_commit"] == "99646f191f4ea118e89f94ef1c964d10671cf933" and
            manifest["release_version"] == TAG and manifest["archive"] == RELEASE, "old release receipt binding")
    entries = manifest["files"]
    with zipfile.ZipFile(archive) as source:
        names, found = set(), {}
        for item in source.infolist():
            relative = item.filename.removeprefix(PREFIX).rstrip("/")
            require(item.filename.startswith(PREFIX) and not any(c in relative for c in "\\:") and
                    (bool(relative) and all(p not in ("", ".", "..") and not p.endswith((" ", "."))
                                            for p in relative.split("/")) or
                     item.is_dir() and item.filename == PREFIX), "old release member shape")
            key = relative.casefold()
            require(key not in names and not stat.S_ISLNK(item.external_attr >> 16), "duplicate or linked release member")
            names.add(key)
            if not item.is_dir():
                case = entries.get(relative)
                require(case is not None and case["size"] == item.file_size, "baselined member size")
                found[relative] = case
        require(found == entries and len(found) == 8725, "old release 8,725-file inventory")
        source.extractall(output)
    root = output / PREFIX.rstrip("/")
    for name, record in found.items():
        require(sha(root / name) == record["sha256"], "old release member digest: " + name)
    require(not any(n.casefold().startswith(("tmp/", "log/", "logs/", "antigravity/", "work/", "cache/"))
                    for n in found), "old archive has runtime residue")
    require({"清理缓存.bat", "检查隔离.bat", "env.ps1", "Version_History/AI_API_Get_Models_Cherry_Rules.bat"}
            <= found.keys(), "old archive misses a maintained entry")
    print(f"R2_BASELINE_ZIP_PASS sha256={ZIP_SHA} manifest={MANIFEST_SHA} files={len(found)}; "
          "all extracted members matched", flush=True)
    return root


def baseline_isolation(root, host, tools):
    def inspect(*markers):
        p = subprocess.run([str(tools["CMD"]), "/d", "/v:off", "/c", "检查隔离.bat", "-PackageOnly"],
                           cwd=root, env=tools["fixture_environment"](host), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=90)
        text = p.stdout + p.stderr
        if p.returncode or not all(v.encode("ascii") in text for v in ("HOST_RESIDUE_SCOPE=NOT_SCANNED", *markers)):
            raise AssertionError(f"R2 isolation entry exit={p.returncode}, expected={markers}, "
                                 f"status={[l for l in text.splitlines() if l.startswith((b'PACKAGE_', b'HOST_', b'SHARED_', b'CODEX_', b'ANTIGRAVITY_'))][:30]}")
    inspect("CODEX_CORE=VERIFIED", "ANTIGRAVITY_CORE=VERIFIED", "SHARED_RUNTIME=OK", "PACKAGE_CHECK=OK")
    blocked = root / "antigravity/home/menu.json"
    blocked.parent.mkdir(parents=True, exist_ok=True)
    blocked.mkdir()
    try:
        inspect("PACKAGE_STATE_INVALID=antigravity/home/menu.json", "PACKAGE_CHECK=WARN")
        require(blocked.is_dir() and not list(blocked.iterdir()), "isolation inspection modified test settings")
    finally:
        blocked.rmdir()
    print("R2_ISOLATION_BAT_PASS: package-only healthy report and a known invalid Google settings slot; "
          "does not scan the host or read credentials", flush=True)


def baseline_reset(root, host, tools):
    note = root / "work/control.txt"
    note.parent.mkdir(exist_ok=True)
    temp = root / "tmp/outside-work-fixture.log"
    temp.parent.mkdir(exist_ok=True)
    for p in (note, temp):
        with p.open("xb") as f:
            f.write(b"fixture data unchanged")
    peer = host / "untouched.txt"
    peer.write_bytes(b"outside package untouched")
    link = note.parent / "回归-联接点"
    subprocess.run([str(tools["CMD"]), "/d", "/c", "mklink", "/J", str(link), str(host)],
                   check=True, capture_output=True, timeout=20)
    try:
        env = dict(tools["fixture_environment"](host), AI_PUBLIC_FACTORY_RESET_CASE="menu-work-refuse")
        with tools["Console"](root, env, columns=210, codepage=936) as console:
            for label, answer in (("工作区 work", "Y"), ("插件 plugins", "N"), ("技能 skills", "N")):
                console.need(label + "：还原为发布状态")
                console.send(answer)
            console.need("CLEANUP_STOPPED stage=INVENTORY code=Stop")
            console.need("检测到链接、联接点、硬链接或特殊文件。")
            console.need("FIXTURE_FACTORY_RESET_EXIT=2")
            console.finish()
            require(b"CLEANUP_BLOCKED_ENTRY" not in console.text and b"CLEANUP_PREVIEW" not in console.text,
                    "released reset unexpectedly names the entry or offered confirmation")
        require(note.read_bytes() == temp.read_bytes() == b"fixture data unchanged" and
                peer.read_bytes() == b"outside package untouched", "R2 stop did not preserve every witness")
    finally:
        link.rmdir()
    print("R2_CLEANUP_BAT_REPRODUCED Y/N/N: original message before RESET, no fixture modified", flush=True)


def main():
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "hosted Windows test only")
    tools = runpy.run_path(str(CHECKOUT / "ci/ai-windows/public-launchers.py"))
    download = Path(os.environ["R2_DOWNLOAD"])
    with tempfile.TemporaryDirectory(prefix="ai-r2-check-", dir=os.environ["RUNNER_TEMP"]) as value:
        base = Path(value)
        root = read_and_extract(download, base / "baseline")
        host = base / "synthetic-host"
        host.mkdir()
        baseline_isolation(root, host, tools)
        baseline_reset(root, host, tools)
        candidate, outside = base / "AI 清理候选", base / "candidate-synthetic-host"
        candidate.mkdir()
        outside.mkdir()
        tools["verify_work_reset_link_diagnostics"](candidate, outside)
    print("MAINTENANCE_STAGE=R2_BASELINE_AND_REAL_WINDOWS_BATS_PASS", flush=True)


if __name__ == "__main__":
    main()
