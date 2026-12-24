"""Check real relocation across two NTFS volumes, for the old RC or exact new development ZIP."""
import argparse
import ctypes
import hashlib
from ctypes import wintypes
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve()
WORKSPACE = "資料 專案"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def volume(path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    path_fn = kernel.GetVolumePathNameW
    path_fn.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    path_fn.restype = wintypes.BOOL
    info = kernel.GetVolumeInformationW
    info.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
                     ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                     ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD]
    info.restype = wintypes.BOOL
    guid_fn = kernel.GetVolumeNameForVolumeMountPointW
    guid_fn.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    guid_fn.restype = wintypes.BOOL
    mount = ctypes.create_unicode_buffer(512)
    fs = ctypes.create_unicode_buffer(512)
    guid = ctypes.create_unicode_buffer(512)
    check(path_fn(str(path), mount, len(mount)) and info(mount.value, None, 0, None, None, None, fs, len(fs))
          and guid_fn(mount.value, guid, len(guid)), "could not attest the runner's physical volume mount")
    return guid.value, fs.value.upper()


def verify(source, dest, host, h, tree, files, common, expected_agy=None):
    cmd = h["CMD"]
    env = h["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), GEMINI_HOME=str(host))
    sentinel = host / "unrelated.txt"
    sentinel.write_bytes(b"owned test-only host data\n")
    doc = "work/" + WORKSPACE + "/fixture.txt"
    sample = "DBA 測試資料：简体与繁體\n".encode()
    saved_prefs = json.dumps({"model": "", "effort": "", "mode": "plan", "proxy": "",
                              "workspace": WORKSPACE, "screen": "default"}, ensure_ascii=False).encode()
    (source / doc).parent.mkdir(parents=True, exist_ok=True)
    (source / doc).write_bytes(sample)
    prefs = "antigravity/home/menu.json"
    (source / prefs).parent.mkdir(parents=True, exist_ok=True)
    (source / prefs).write_bytes(saved_prefs)

    # Verify the real R3 data namespaces on the moved tree, but never
    # let inert credential bytes be consumed by a native login.
    auth = ("data/codex/auth/auth-browser.json", "data/codex/auth/auth-account-json.json",
            "data/antigravity/auth/auth-google-antigravity.dat", "home/auth.json")
    extensions = ("extensions/skills/fixture-note.txt", "extensions/plugins/fixture-note.txt",
                  "extensions/mcp/fixture-note.txt")
    witness = {}
    if "config/codex.toml" in files:
        for rel in (*auth, *extensions):
            p = source / rel
            check(not p.exists(), "clean package must not ship a user auth or extension record")
            p.parent.mkdir(parents=True, exist_ok=True)
            payload = ("owned cross-volume fixture: " + rel).encode()
            p.write_bytes(payload)
            witness[rel] = hashlib.sha256(payload).hexdigest()

    def invoke(label, entry, *args):
        with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", entry, *args], cwd=dest, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            try:
                out = child.communicate(timeout=110)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=8)
                raise AssertionError(f"{label}: owned Windows process did not finish") from None
        print(f"CROSS_VOLUME {label} rc={child.returncode}", flush=True)
        check(child.returncode == 0, f"{label}: relocated package command failed")
        return out

    with common["local_api"]() as (endpoint, receipts):
        settings = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                    "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint,
                    "CODEX_MODEL": common["MODELS"][0], "CODEX_DISABLE_WEBSOCKET": "true",
                    "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false",
                    "CODEX_PROXY_ENABLED": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        raw = "".join(f'$env:{key} = "{value}"\n' for key, value in settings.items()).encode()
        (source / "env.local.ps1").write_bytes(raw)
        shutil.copytree(source, dest)
        parked = source.with_name("retired-owned-source")
        source.rename(parked)
        check(not source.exists() and dest.is_dir(), "the original absolute source was still available")
        tree["assert_unchanged"](dest, files)
        print(f"PASS {len(files)} package member identities matched before running on the new NTFS volume", flush=True)
        if witness:
            for rel, digest in witness.items():
                check(all(hashlib.sha256((place/rel).read_bytes()).hexdigest()==digest for place in (parked,dest)),
                      "R3 data or extension identity changed while relocating")
            # Preserve the old parked witnesses for the final check; remove
            # only owned inert destination credentials prior to real startup.
            for rel in auth:
                (dest/rel).unlink()
            print("PASS moved R3 data/auth, active home/auth and extension hashes (inert credentials not consumed)", flush=True)

        out = invoke("package-only-check", "检查隔离.bat", "-PackageOnly")
        check(all(marker in out for marker in (b"PACKAGE_CHECK=OK", b"CODEX_CORE=VERIFIED",
                                               b"ANTIGRAVITY_CORE=VERIFIED")),
              "offline isolation report did not accept both pinned cores at the new path")
        agy = invoke("google-offline-check", "启动AI.bat", "--antigravity", "--antigravity-check")
        check(b"ANTIGRAVITY_OFFLINE_CHECK=OK" in agy and b"native=NOT_RUN" in agy
              and b"accounts.google.com/" not in agy, "Google offline checks did not reuse relocated settings cleanly")
        version = invoke("official-agy-version", "启动AI.bat", "--antigravity", "--version")
        check((expected_agy or "1.5.29").encode("ascii") in version,
              "expected publisher-pinned Google core did not launch")

        with h["Console"](dest, env, columns=128, codepage=950) as ui:
            ui.need("AI Portable")
            ui.send("G")
            ui.need("回车=开始会话")
            ui.send("4")
            ui.need("工作目录：work/" + WORKSPACE)
            ui.need("选择 [1]")
            ui.send("0")
            ui.need("AI Portable")
            ui.send("0")
            ui.finish()
            check(b"accounts.google.com/" not in ui.text, "viewing the stored workspace unexpectedly initiated sign-in")

        answer = "new-volume-answer.txt"
        visible = invoke("codex-local-request", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check",
                         "--json", "--output-last-message", answer, common["PROMPTS"][0])
        common["assert_receipts"](visible, dest / "work" / answer, want_success=True)
        check(receipts.qsize() == 1 and receipts.get_nowait() == (common["MODELS"][0], (common["PROMPTS"][0],), True, True),
              "Codex portable provider did not use the moved configuration")
        check(not source.exists() and not (parked / "work" / answer).exists()
              and not list((parked / "home/sessions").rglob("*.jsonl"))
              and len(list((dest / "home/sessions").rglob("*.jsonl"))) == 1,
              "a new Codex session or output was written outside the destination")

    for place in (parked, dest):
        check((place / prefs).read_bytes() == saved_prefs and (place / doc).read_bytes() == sample
              and (place / "env.local.ps1").read_bytes() == raw, "portable options or workspace input changed")
    if witness:
        for rel, digest in witness.items():
            check(hashlib.sha256((parked/rel).read_bytes()).hexdigest() == digest, "parked fixture changed")
            if rel in extensions:
                check(hashlib.sha256((dest/rel).read_bytes()).hexdigest() == digest, "relocated extension changed")
    check(not any((dest / path).exists() for path in (*auth,"home/auth-browser.json", "home/auth-account-json.json","home/auth-google-antigravity.dat"))
          and not any("oauth-token" in p.name for p in (dest / "antigravity/home").rglob("*"))
          and not h["held"](dest / ".antigravity.instance.lock") and not h["held"](dest / ".codex-portable.instance.lock"),
          "an account was written or a portable application lock remained open")
    check(sentinel.read_bytes() == b"owned test-only host data\n"
          and not any(p.is_file() and p != sentinel for p in host.rglob("*")), "unrelated simulated host files changed")
    tree["assert_unchanged"](dest, files)
    print("PASS old path unavailable; Google reused its relative workspace and Codex wrote only to the new package", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if any((args.archive, args.manifest, args.sha256)) and not all((args.archive, args.manifest, args.sha256)):
        parser.error("A development ZIP requires its manifest and expected SHA-256")
    tree = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    # Hosted Windows provides the runner workspace and its test-user directory
    # on separate local volumes. Verify actual volume identity, not just path aliases.
    with (tempfile.TemporaryDirectory(prefix="ai-drive-old-", dir=os.environ["RUNNER_TEMP"]) as first,
          tempfile.TemporaryDirectory(prefix="ai-drive-new-", dir=os.environ["USERPROFILE"]) as second):
        old, new = Path(first).resolve(), Path(second).resolve()
        src_vol, src_fs = volume(old)
        dst_vol, dst_fs = volume(new)
        check(src_vol != dst_vol and src_fs == dst_fs == "NTFS",
              "requires two genuinely different NTFS volumes; no substitute alias or same-volume claim")
        print("PASS different real NTFS volume IDs (no drive or machine identifier printed)", flush=True)
        source, dest, host = old / "AI Portable", new / "便携 工具", old / "fake-host"
        archive = old / "original-public.zip"
        host.mkdir()
        expected_agy = None
        if args.archive:
            manifest = json.loads(args.manifest.read_bytes())
            candidate = os.environ.get("AI_VERIFIED_SOURCE")
            expected = candidate or os.environ["GITHUB_SHA"]
            kinds = {"owner-local","owner-core-candidate"} if candidate else {"owner-local"}
            check(manifest["package_kind"] in kinds
                  and manifest["source_commit"] == expected, "unexpected source/package provenance")
            loader = runpy.run_path(str(HERE.with_name("google-account-recovery.py")))
            source = loader["stage"](args.archive, source, args.sha256)
            files = manifest["files"]
            expected_agy = manifest["antigravity"]["version"]
        else:
            tree["download_baseline"](archive)
            files = tree["stage_tree"](archive, source)
            archive.unlink()
        verify(source, dest, host, helper, tree, files, common, expected_agy)
    print("PASS both runner-local trees reclaimed; no private archive or artifact published", flush=True)


if __name__ == "__main__":
    main()
