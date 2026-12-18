"""Prepare an exact, local-only AI Portable upgrade; no network writes."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import zipfile

EXPECTED = "0.179.0"
GOOGLE = {
    "version": "1.6.0",
    "url": "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.0-6289397793030144/windows-x64/cli_windows_x64.exe",
    "sha512": "46ee993d922181586014b1a216a3463fd7fab42e6d13403bd3a6211472284ba4ecf61bb6c7d26aa3fa1c5f885a2fcfb1e5c27e6886800a86a5ca782d3881d130",
}
AGY_SHA = "74f83a9df9cfde4fa04a9c76fe60ab421bfc9f47d067bd0ca8d0b873f098a054"
CODEX_ARCHIVE = "codex-package-x86_64-pc-windows-msvc.tar.gz"
CODEX_SHA = "8de841b1c6a3615a95f573ea20825d8b1f7f3c545a8dc6ebc5c1e0fcb0c1cf16"
BASELINE_RECEIPT_SHA = "816068dba02d0137a998bd8bffdd10595dcf34149491ec01fe504d1da8fe23d4"
TMP_SOURCES = {".ac-trigger", ".github/workflows/ai-candidate-check.yml",
               "ci/ai-windows/temporary-r2-baseline.py", "ci/ai-windows/temporary-upgrade-preflight.py"}


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def sha(path, name="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, name).hexdigest()


def row(path):
    return {"size": path.stat().st_size, "sha256": sha(path)}


def cmd(*args, cwd, env=None, response=False):
    if response:
        return subprocess.check_output([str(x) for x in args], cwd=cwd, env=env)
    subprocess.run([str(x) for x in args], cwd=cwd, env=env, check=True)


def git(repo, *args, response=False):
    return cmd("git", "-c", "core.fsmonitor=false", *args, cwd=repo, response=response)


def edit(path, changes):
    raw = path.read_bytes()
    eol = b"\r\n" if b"\r\n" in raw else b"\n"
    for old, new in changes:
        a,b=[v.encode("utf-8").replace(b"\n", eol) for v in (old,new)]
        require(raw.count(a)==1, "unexpected update anchor: " + path.name)
        raw=raw.replace(a,b,1)
    path.write_bytes(raw)


def main():
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "hosted Windows only")
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    inputs = Path(os.environ["CANDIDATE_INPUTS"]).resolve()
    repo_commit = git(root, "rev-parse", "HEAD", response=True).decode().strip()
    require(repo_commit == os.environ["GITHUB_SHA"], "unexpected exact GitHub commit")
    require(git(root, "status", "--porcelain", response=True) == b"", "preflight starts from clean workspace")
    old_manifest = inputs / "release-manifest.json"
    require(sha(old_manifest) == BASELINE_RECEIPT_SHA, "wrong privately released R2 manifest")
    baseline = json.loads(old_manifest.read_bytes())
    require(baseline["source_commit"] == "99646f191f4ea118e89f94ef1c964d10671cf933" and
            len(baseline["files"]) == 8725, "wrong R2 inventory")
    base_files = baseline["files"]
    current = dict(base_files)
    packer = runpy.run_path(str(root / "tool/package-release.py"))
    cleanup = "tool/portable-reset.py"
    cleaner = "清理缓存.ps1"
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    current[cleanup] = row(root / cleanup)
    current[cleaner] = row(root / cleaner)
    current[cherry] = {"git_blob": "HEAD:" + cherry}
    pin = root / "ci/ai-release/inventory.sha256"
    require(packer["owner_inventory"](current) == pin.read_text(encoding="ascii").strip(),
            "baseline differences exceed the already validated cleanup")
    old_browser = (baseline["browser_version"], baseline["browser_revision"], baseline["browser_archive_sha256"])

    manifest = json.loads((inputs / "google.json").read_bytes())
    require(all(manifest.get(key)==value for key,value in GOOGLE.items()), "Google Windows stable pointer changed")
    agy = inputs / "agy-1.6.0.exe"
    require(agy.stat().st_size == 322088240 and sha(agy) == AGY_SHA and
            sha(agy, "sha512") == GOOGLE["sha512"], "Google SHA-512 and source-side SHA-256 disagree")
    archive = inputs / CODEX_ARCHIVE
    require(archive.stat().st_size == 207424517 and sha(archive) == CODEX_SHA, "Codex upstream archive changed")
    upgrade = root / ".github/maintenance/01-upgrade-runtime.py"
    mod = runpy.run_path(str(upgrade))
    script = [sys.executable, "-I", "-B", "-X", "utf8", upgrade]
    plan = inputs / "codex-plan.json"
    candidate = inputs / "sealed-codex-overlay"
    cmd(*script, "--repo", root, "--metadata", "--release-url",
        "https://github.com/openai/codex/releases/tag/rust-v0.179.0", "--plan", plan, cwd=root)
    identity = json.loads(plan.read_bytes())
    require(identity["version"] == EXPECTED and not identity["prerelease"] and
            identity["archive"]["sha256"] == CODEX_SHA, "Codex official plan differs")
    cmd(*script, "--repo", root, "--apply", "--version", EXPECTED, "--plan", plan,
        "--archive", archive, "--candidate-dir", candidate, cwd=root)
    rec = json.loads((candidate / "candidate.json").read_bytes())
    require(rec["base"] == repo_commit and set(rec["files"]) == set(mod["ALLOWED"]), "Codex sealed source layout")
    for rel, data in rec["files"].items():
        changed = candidate / "payload" / rel
        original = root / rel
        require(row(changed)==data["after"] and row(original)==data["before"], "Codex sealed member mismatch " + rel)
        shutil.copyfile(changed, original)
    git(root, "add", "--", *rec["files"])
    cmd(*script, "--repo", root, "--check-index", "--candidate-dir", candidate, cwd=root)
    print("CODEX_OFFICIAL_ARCHIVE_AND_INDEX_PASS", flush=True)

    googlepaths = {"cores/antigravity/agy.exe", "cores/antigravity/antigravity-core.json"}
    shutil.copyfile(agy, root / "cores/antigravity/agy.exe")
    (root / "cores/antigravity/antigravity-core.json").write_text(
        json.dumps(GOOGLE, indent=2) + "\n", encoding="ascii", newline="\n")
    print(f"GOOGLE_OFFICIAL_SHA512_PASS version={GOOGLE['version']} SHA256={AGY_SHA}", flush=True)
    agy_script = root / "tool/antigravity/menu.py"
    edit(agy_script, [
        ('''        if cmd in ("install", "update"):
''', '''        if cmd == "server" or flags & {"--server", "--hub", "--hub-port"}:
            raise PortableError("便携包只在当前窗口运行，不启用 Google 后台服务或网页模式。[AGY-STANDALONE]")
        if cmd in ("install", "update"):
'''),
        ('''        args = isolated_log_args(args, self.root / "antigravity", env)
        command = [str(self.exe), *self.account_args(args)]
''', '''        args = isolated_log_args(args, self.root / "antigravity", env)
        # Google 1.6 can spawn a persistent shared server. Managed chats stay
        # in this invocation even if the official profile has it enabled.
        options, position = option_tokens_and_command(args)
        flags = {x.partition("=")[0] for x in options}
        if position is None and not flags & HELP_FLAGS:
            if any(x.startswith("--no-server=") for x in options):
                raise PortableError("便携会话必须在当前窗口独立运行。[AGY-STANDALONE]")
            if "--no-server" not in flags:
                args = ["--no-server", *args]
        command = [str(self.exe), *self.account_args(args)]
'''),
    ])
    agy_test = root / "tests/test_antigravity_menu.py"
    edit(agy_test, [('''    def test_cold_menu_and_navigation_do_not_download(self):
''', '''    def test_google_16_managed_session_cannot_start_shared_server_or_hub(self):
        with patch.object(self.session, "authorized", side_effect=AssertionError("must not sign in")):
            for argv in (["server", "start"], ["--server"], ["--hub"], ["--hub-port=4400"]):
                with self.subTest(argv=argv), self.assertRaisesRegex(menu.PortableError, "AGY-STANDALONE"):
                    self.session.dispatch(argv)
        with (patch.object(self.session, "prepare"),
              patch.object(menu, "isolated_log_args", side_effect=lambda argv, private, env: argv),
              patch.object(menu, "interactive_console", return_value=False),
              patch.object(menu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run):
            self.assertEqual(self.session.native(["--print", "--server"]), 0)
            self.assertEqual(run.call_args.args[0], [str(self.session.exe), "--no-server", "--print", "--server"])
            self.assertEqual(self.session.native(["login", "--status"], quiet=True), 0)
            self.assertEqual(run.call_args.args[0], [str(self.session.exe), "login", "--status"])
            with self.assertRaisesRegex(menu.PortableError, "AGY-STANDALONE"):
                self.session.native(["--no-server=false", "--print", "synthetic"])

    def test_cold_menu_and_navigation_do_not_download(self):
''')])
    ast.parse(agy_script.read_bytes(), str(agy_script))
    edit(root / "docs/package/README.md", [(
        "按 1 使用 Codex 0.177.3，按 2 使用 Antigravity CLI 1.5.29",
        "按 1 使用 Codex 0.179.0，按 2 使用 Antigravity CLI 1.6.0")])
    edit(root / "docs/usage.md", [("### Google Antigravity 1.5.29", "### Google Antigravity 1.6.0")])
    before_text = (root / "tool/package-release.py").read_text(encoding="utf-8")
    before_pin = re.search(r"(?ms)^AGY_PIN = \{\n.*?^\}", before_text)
    require(before_pin is not None and packer["AGY_PIN"]["version"]=="1.5.29", "unexpected baseline Google pin")
    edit(root / "tool/package-release.py", [
        (before_pin.group(), "AGY_PIN = " + json.dumps(GOOGLE, indent=4)),
        ('OWNER_TAGS = {"r1": OWNER_TAG, "r2": "v0.177.3-portable.2-rc.1"}',
         'OWNER_TAGS = {"r1": OWNER_TAG, "r2": "v0.179.0-portable.2-rc.1"}'),
    ])

    # Only update reviewed ZIP member identities for the approved delta. The
    # packager must still build from its exact normal clean-checkout path.
    additions = googlepaths | {"tool/antigravity/menu.py", "docs/package/README.md", "tests/test_antigravity_menu.py"}
    allow = set(rec["files"]) | additions
    for name in current:
        source = packer["OWNER_MAP"].get(name, name)
        if source in allow:
            current[name] = row(root / source)
    pin.write_text(packer["owner_inventory"](current) + "\n", encoding="ascii", newline="\n")

    # Test the final intended manual-only source tree. Removals are local on
    # this disposable runner; these files never enter the owner package.
    git(root, "add", "--", *sorted(additions | {"tool/package-release.py", "docs/usage.md",
                                               "ci/ai-release/inventory.sha256"}))
    git(root, "rm", "--", *sorted(TMP_SOURCES))
    paths = set(git(root, "diff", "--cached", "--name-only", "-z", response=True).decode("utf-8").strip("\0").split("\0"))
    require((googlepaths | {"tool/antigravity/menu.py", "ci/ai-release/inventory.sha256"} | TMP_SOURCES) <= paths
            and paths <= allow | TMP_SOURCES | {"ci/ai-release/inventory.sha256"}, "unexpected local candidate Git delta")
    git(root, "-c", "user.name=AI Portable source preflight", "-c", "user.email=preflight@invalid",
        "commit", "-m", "Prepare verified Codex 0.179.0 and Antigravity 1.6.0 portable candidate")
    local_commit = git(root, "rev-parse", "HEAD", response=True).decode().strip()
    require(os.environ["GITHUB_SHA"] != local_commit and re.fullmatch("[a-f0-9]{40}", local_commit) is not None,
            "local candidate identity missing")
    require(git(root, "status", "--porcelain", response=True)==b"", "dirty upgrade checkout")
    git(root, "lfs", "fsck", "--objects", "HEAD")
    dir_receipt = inputs / "receipt"
    dir_receipt.mkdir()
    (dir_receipt / "candidate.patch").write_bytes(git(root, "diff", "--no-ext-diff", "--full-index", repo_commit, local_commit, response=True))

    env = dict(os.environ, GITHUB_SHA=local_commit)
    env.pop("GH_TOKEN", None)
    pack = json.loads(cmd(sys.executable, "-I", "-B", "-X", "utf8", "tool/package-release.py",
                          "--ai-development", "--version", "r2", "--owner-only", cwd=root, env=env, response=True))
    package = json.loads(Path(pack["manifest"]).read_bytes())
    require(package["source_commit"]==local_commit and set(package["files"])==set(base_files),
            "candidate must have the exact released R2 package file paths")
    require((package["browser_version"], package["browser_revision"], package["browser_archive_sha256"])==old_browser,
            "browser changed unexpectedly")
    changed_set={n for n in package["files"] if package["files"][n] != base_files[n]}
    permissible={n for n in base_files if packer["OWNER_MAP"].get(n,n) in allow}
    require(changed_set <= permissible | {cleaner, cleanup} and
            {cleanup, cleaner, "cores/antigravity/agy.exe", "cores/codex/codex.exe"} <= changed_set,
            "packaged diff exceeds reviewed delta")
    zipped = Path(pack["archive"])
    require(sha(zipped)==pack["archive_sha256"], "candidate ZIP sha")
    # The prior private job already validated native core/model schema,
    # environment isolation, and three proxy/authorization boundaries. Test
    # the remaining flows only after the current extracted bytes match it.
    prior_folder = Path(os.environ["PRIOR_PRIVATE_RECEIPT"])
    receipts = [p for p in prior_folder.rglob("*.zip") if p.is_file()]
    require(len(receipts)==1 and sha(receipts[0])==
            "f6cb1f5b9e11e6ed22916282c95c3abaeb777dec9a1a394d33ce51c90bb6f69b",
            "unexpected prior CI artifact fingerprint")
    with zipfile.ZipFile(receipts[0]) as z:
        require(set(z.namelist())=={"candidate-source.json","candidate.patch","SHA256SUMS","release-manifest.json"},
                "unexpected prior CI receipt members")
        prior_manifest = z.read("release-manifest.json")
        sums = z.read("SHA256SUMS").decode("ascii")
        earlier = json.loads(prior_manifest)
        require(sums == "c34ff463471e69d07398f823a7a261bcb6c332b55f7e6bb6abee688186790d15  "
                        "AI-Portable-v0.179.0-portable.2-rc.1-windows-x64.zip\n"
                        + hashlib.sha256(prior_manifest).hexdigest() + "  release-manifest.json\n",
                "unexpected prior CI release checksum receipt")
    require(package["files"] == earlier["files"] and len(package["files"]) == 8725,
            "fresh staged ZIP members differ from native preflight evidence")
    print("SAME_PREVIOUS_NATIVE_PREFLIGHT=50210417621 EXACT_MEMBER_SHA256_MATCH=8725", flush=True)

    package_root = inputs / "便携移位验收"
    with zipfile.ZipFile(zipped) as z:
        z.extractall(package_root)  # built and fully checked by package-release.py
    ai = package_root / "AI-Portable"
    for member in ("tool/portable-reset.py", "cores/codex/codex.exe", "cores/antigravity/agy.exe", "检查隔离.bat"):
        require(sha(ai / member) == package["files"][member]["sha256"], "native testing wrong extracted member")
    print(f"CANDIDATE_ZIP_PASS files={len(base_files)} unchanged_paths=all sha256={pack['archive_sha256']} "
          f"bytes={pack['archive_bytes']} release_version={package['release_version']} local_commit={local_commit}", flush=True)
    for key in ("manifest","checksums"):
        shutil.copyfile(pack[key], dir_receipt / Path(pack[key]).name)
    (dir_receipt / "candidate-source.json").write_text(json.dumps({
        "test_workflow_commit": repo_commit, "ephemeral_source_commit": local_commit, "package": zipped.name,
        "candidate_zip_bytes": pack["archive_bytes"], "candidate_sha256": pack["archive_sha256"],
        "source_paths": sorted(paths), "changed_zip_paths": sorted(changed_set),
        "google": GOOGLE, "google_sha256": AGY_SHA, "codex_archive_sha256": CODEX_SHA,
    }, indent=2)+"\n", encoding="utf-8")
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as f:
        f.write(f"AI_ROOT={ai}\nAI_BASE_TEST_SOURCE={local_commit}\nAI_VERIFIED_ARCHIVE={zipped}\n")


if __name__ == "__main__":
    main()
