"""Read-only stable Windows upgrade plan and reproducible private candidate.

Normal operation never pushes, publishes, writes a tag, imports LFS remotely,
downloads a former candidate, or applies an overlay to a maintainer's checkout.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from functools import wraps
import hashlib
from http.client import IncompleteRead
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[2]
GOOGLE = "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/windows_amd64.json"
GOOGLE_EXE = "cores/antigravity/agy.exe"
GOOGLE_LOCK = "cores/antigravity/antigravity-core.json"
CODEX_LOCK = "cores/codex/runtime-manifest.json"
PACKAGER = "tool/package-release.py"
PACKAGE_README = "docs/package/README.md"
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
SHA = re.compile(r"[0-9a-f]{40}")
SCOPE = "rileyaaa/AI-Portable"
SYNTHETIC = (
    "google_oauth_success_and_second_2",
    "google_authenticated_tui_typing_slash_and_ghosting",
    "google_authenticated_model_and_thinking_service",
    "codex_real_account_oauth_device_and_cloud_model",
    "interactive_approval_counts_on_authenticated_web_tasks",
)
TESTS = {
    "google-backup": "synthetic slots, supported sources to candidate, real Windows DPAPI and restricted ACLs",
    "environment-contract": "all portable overrides, defaults, paths, isolated login limits and preset imports",
    "host-isolation": "native child, process and host write observers",
    "launchers": "BAT, signed-out native startup and version, packaged tools smoke",
    "parallel-and-consumption": "real Codex loopback model, synthetic API, parallel native processes and bundled browser",
    "google-transport": "real agy loopback proxy routing and signed-out resume",
    "cleanup-and-chinese": "real auxiliary BAT, reset preservation and ConPTY menu",
    "compatibility": "native Codex schema and package-bound runtime options",
    "r3-settings": "TOML, mixed proxy, account migration, isolated Chromium tabs, native MCP settings",
    "environment-wiring": "synthetic environment load/child delivery; separate from actual consumption",
    "remaining-native": "33 strict native Windows PDF, dispatcher, SOCKS and PyInstaller regressions; one platform-specific case",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def obj(raw):
    def pairs(rows):
        result = {}
        for k, v in rows:
            require(k not in result, "Ambiguous repeated metadata field")
            result[k] = v
        return result
    value = json.loads(raw, object_pairs_hook=pairs)
    require(isinstance(value, dict), "Expected an object")
    return value


def sha_file(path, algorithm="sha256"):
    with path.open("rb") as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


def stable(value):
    require(isinstance(value, str) and VERSION.fullmatch(value), "Provide a stable X.Y.Z version only")
    return tuple(map(int, value.split(".")))


def choose(requested, latest, current):
    stable(latest)
    stable(current)
    value = requested or latest
    require(stable(value) >= stable(current), "Downgrade refused")
    return value


def google_identity(meta):
    require(set(meta) == {"version", "url", "sha512"}, "Unreviewed Google stable feed schema")
    version = meta["version"]
    stable(version)
    url = meta["url"]
    match = re.fullmatch(
        r"https://storage\.googleapis\.com/antigravity-public/antigravity-cli/"
        + re.escape(version) + r"-[0-9]{1,24}/windows-x64/cli_windows_x64\.exe", url
    ) if isinstance(url, str) else None
    require(match and isinstance(meta["sha512"], str) and re.fullmatch(r"[0-9a-f]{128}", meta["sha512"]),
            "Unapproved Google official x64 executable/digest")
    return meta


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        require(parsed.scheme == "https" and parsed.netloc in self.hosts and not parsed.fragment,
                "Unexpected official download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def official_open(url, hosts=()):
    req = urllib.request.Request(url, headers={"User-Agent": "AI-Portable-Stable-Upgrade"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects(hosts))
    return opener.open(req, timeout=80)


def google_feed():
    with official_open(GOOGLE) as response:
        require(response.url == GOOGLE and response.status == 200, "Unexpected Google metadata origin")
        raw = response.read(8193)
    require(len(raw) <= 8192, "Oversize Google metadata")
    return google_identity(obj(raw))


def git(root, *args, raw=False, env=None):
    out = subprocess.check_output(["git", "-C", str(root), *args], env=env)
    return out if raw else out.decode("utf-8").strip()


def head(root):
    value = git(root, "rev-parse", "HEAD")
    require(SHA.fullmatch(value) is not None, "Unrecognized checkout identity")
    return value


def retry_read(fn):
    """Only retry idempotent upstream reads. Never retry validation or writes to GitHub."""
    @wraps(fn)
    def run(*args, **kwargs):
        for attempt in range(3):
            try:
                return fn(*args, **kwargs)
            except (urllib.error.URLError, TimeoutError, ConnectionResetError, IncompleteRead) as error:
                if isinstance(error, urllib.error.HTTPError):
                    error.close()
                    if error.code not in (408, 429, 500, 502, 503, 504):
                        raise
                elif isinstance(error, urllib.error.URLError) and not isinstance(
                        error.reason, (TimeoutError, ConnectionResetError)):
                    raise
                if attempt == 2:
                    raise
                print(f"::warning::上游读取暂时失败，第 {attempt + 1}/2 次重试。", flush=True)
                time.sleep((5, 20)[attempt])
    return run


@retry_read
def discover(root, codex_version, google_version, *, codex=None, feed=None):
    # Fail before contacting either provider on an unstable explicit input.
    for value in (codex_version, google_version):
        if value:
            stable(value)
    codex = codex or module(root / ".github/maintenance/01-upgrade-runtime.py", "locked_codex")
    current_c = obj((root / CODEX_LOCK).read_bytes())
    current_g = google_identity(obj((root / GOOGLE_LOCK).read_bytes()))
    require(current_c.get("target") == "x86_64-pc-windows-msvc", "Unexpected current Codex target")
    old_c = current_c["version"]
    stable(old_c)
    if codex_version:
        next_c = choose(codex_version, codex_version, old_c)
    else:
        metadata = obj(codex.github_request(codex.LATEST_STABLE_API))
        tag = metadata.get("tag_name")
        require(metadata.get("draft") is False and metadata.get("prerelease") is False
                and isinstance(tag, str) and tag.startswith("rust-v"), "Codex feed is not a published stable Rust tag")
        next_c = choose("", tag[6:], old_c)
    # Always re-read the exact selected GitHub release. Equal versions may not silently republish.
    tag = "rust-v" + next_c
    canonical = "https://github.com/openai/codex/releases"
    release_url = canonical + "/tag/" + tag
    if next_c == old_c:
        same = obj(codex.github_request("https://api.github.com/repos/openai/codex/releases/tags/" + tag))
        expected = canonical + "/download/" + tag + "/" + codex.ARCHIVE
        assets = [a for a in same.get("assets", []) if a.get("name") == codex.ARCHIVE]
        require(same.get("tag_name") == tag and same.get("draft") is False and same.get("prerelease") is False
                and len(assets) == 1 and assets[0].get("browser_download_url") == expected
                and current_c.get("archive") == expected and re.fullmatch(r"[0-9a-f]{64}", current_c.get("archive_sha256", ""))
                and assets[0].get("digest") == "sha256:" + current_c["archive_sha256"],
                "Codex same-version official archive differs from current pin")
        c = {"version": old_c, "old_version": old_c, "release_url": release_url,
             "archive": {"url": expected, "sha256": current_c["archive_sha256"]}}
    else:
        c = codex.official_plan(root, release_url)
        require(c["prerelease"] is False and c["version"] == next_c,
                "Candidate must be a published stable Codex release")
    g = google_identity((feed or google_feed)())
    next_g = choose(google_version, g["version"], current_g["version"])
    require(next_g == g["version"],
            "Explicit Google version must match the live official stable Windows feed; no guessed older URLs")
    if next_g == current_g["version"]:
        require(g == current_g, "Google same-version official asset differs from current pin")
    return {"schema": 1, "base": head(root), "codex": c,
            "google": {**g, "old_version": current_g["version"], "metadata": GOOGLE}}


def pending_adapter(root):
    # One reviewed R3 delta. A successful promotion rotates this inventory.
    lock = root / "ci/ai-release/inventory.sha256"
    return lock.is_file() and lock.read_text(encoding="ascii").strip() == "f47f7ac663f67888347959ca93a634465cb4ac36d5f93aa8e0e3cf823ea3c0df"


def changed(plan, name):
    return plan[name]["version"] != plan[name]["old_version"]


@retry_read
def fetch(url, target, digest, *, algorithm="sha256", size=None, hosts=()):
    h = hashlib.new(algorithm)
    written = 0
    maximum = size if size is not None else 512 * 1024**2
    require(0 < maximum <= 1024**3, "Unexpected Windows asset size")
    out = target.open("xb")  # Exclusive; never remove a pre-existing destination.
    try:
        with out, official_open(url, hosts) as response:
            require(response.status == 200, "Unexpected official download status")
            while (block := response.read(1024**2)):
                written += len(block)
                require(written <= maximum, "Official asset exceeded declared size")
                h.update(block)
                out.write(block)
        require(written > 1024 and (size is None or written == size) and h.hexdigest() == digest,
                "Official archive/core size or digest mismatch")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return written


def replace_once(raw, before, after, path):
    before, after = before.encode(), after.encode()
    require(raw.count(before) == 1, "Reconcile changed version marker in " + path)
    return raw.replace(before, after, 1)


def make_updates(root, directory, plan, codex):
    updates = {}
    if changed(plan, "codex"):
        c = plan["codex"]
        # Official metadata is revalidated by the Windows job before this call.
        archive = directory / codex.ARCHIVE
        a = c["archive"]
        fetch(a["url"], archive, a["sha256"], size=a["size"],
              hosts=("release-assets.githubusercontent.com", "objects.githubusercontent.com"))
        timestamp = int(git(root, "show", "-s", "--format=%ct", plan["base"]))
        day = datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()
        updates = codex.compile_updates(root, archive, c, changelog_date=day)
        require(set(updates) <= codex.ALLOWED, "Unreviewed Codex payload paths")
        raw = updates.get(PACKAGE_README, (root / PACKAGE_README).read_bytes())
        updates[PACKAGE_README] = replace_once(raw, "Codex " + c["old_version"], "Codex " + c["version"], PACKAGE_README)
        archive.unlink()
    if changed(plan, "google"):
        new = plan["google"]
        pin = {k: new[k] for k in ("version", "url", "sha512")}
        google_identity(pin)
        download = directory / "agy.exe"
        fetch(pin["url"], download, pin["sha512"], algorithm="sha512")
        data = download.read_bytes()
        codex.verify_pe(GOOGLE_EXE, data)
        updates[GOOGLE_EXE] = data
        download.unlink()
        old = (root / GOOGLE_LOCK).read_bytes()
        updates[GOOGLE_LOCK] = (json.dumps(pin, indent=2) + "\n").encode()
        path = root / PACKAGER
        raw = updates.get(PACKAGER, path.read_bytes())
        old_pin = obj(old)
        pack = module(root / PACKAGER, "backup_policy")
        updates[pack.AGY_BACKUP] = pack.advance_backup_versions(
            (root / pack.AGY_BACKUP).read_bytes(), old_pin["version"], pin["version"])
        # Audit each independent occurrence. No execution-time runtime override.
        for key in ("version", "url", "sha512"):
            raw = replace_once(raw, f'    "{key}": "{old_pin[key]}"',
                               f'    "{key}": "{pin[key]}"', PACKAGER)
        updates[PACKAGER] = raw
        for path, marker in (("README.md", "Google Antigravity CLI "),
                             ("docs/usage.md", "### Google Antigravity "),
                             (PACKAGE_README, "Antigravity CLI ")):
            raw = updates.get(path, (root / path).read_bytes())
            updates[path] = replace_once(raw, marker + new["old_version"], marker + new["version"], path)
    if not updates and pending_adapter(root):
        updates[PACKAGER] = (root / PACKAGER).read_bytes()
    if updates:
        # Reserve the R3 release tag. The tested ZIP keeps its distinct candidate filename.
        raw = updates[PACKAGER]
        old_tag = re.search(rb'"r3": "(v[0-9.]+-portable[.]3-rc[.](0|[1-9][0-9]*))"', raw)
        require(old_tag and old_tag[1].startswith(("v" + plan["codex"]["old_version"] + "-").encode()),
                "Reconcile previous owner tag")
        number = 1 if changed(plan, "codex") else int(old_tag[2]) + 1
        tag = "v{}-portable.3-rc.{}".format(plan["codex"]["version"], number)
        updates[PACKAGER] = replace_once(raw, old_tag[1].decode(), tag, PACKAGER)
    return updates


def stage(root, plan, updates, *, message="AI Portable stable core candidate"):
    require(bool(updates) and head(root) == plan["base"] and not git(root, "status", "--porcelain=v1"),
            "Expected a pristine, exact base checkout")
    require(git(root, "rev-parse", "--symbolic-full-name", "HEAD") == "HEAD", "Candidate must be a detached checkout")
    for rel, data in updates.items():
        path = root / rel
        require(path.is_file() and not path.is_symlink(), "Missing reviewed overlay path: " + rel)
        path.write_bytes(data)
    git(root, "add", "--", *sorted(updates))
    rows = git(root, "diff", "--cached", "--name-status", "-z", raw=True).split(b"\0")
    actual = {rows[i + 1].decode() for i in range(0, len(rows) - 1, 2) if rows[i] == b"M"}
    require(len(rows) == 2 * len(actual) + 1 and actual and actual <= updates.keys(),
            "Candidate includes unreviewed additions/deletions")
    stamp = git(root, "show", "-s", "--format=%ct", plan["base"]) + " +0000"
    env = {**os.environ, "GIT_AUTHOR_NAME": "AI Portable Candidate", "GIT_AUTHOR_EMAIL": "candidate@invalid.local",
           "GIT_COMMITTER_NAME": "AI Portable Candidate", "GIT_COMMITTER_EMAIL": "candidate@invalid.local",
           "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    git(root, "-c", "commit.gpgSign=false", "commit", "--no-verify", "-m",
        message, env=env)
    require(git(root, "rev-parse", "HEAD^") == plan["base"], "Candidate parent mismatch")
    return sorted(actual)


def env_proof(root, plan, updates, codex):
    """Pin-only adapter changes allowed. Native consumers still run in Windows."""
    allowed = {
        "env.ps1", "run-codex.ps1", "login-json.ps1", *codex.MODE_ENVS, *codex.MODE_LAUNCHERS,
    }
    launcher_hashes = {}
    if changed(plan, "codex"):
        old, new = (plan["codex"][k].encode("ascii") for k in ("old_version", "version"))
        for path in sorted(allowed & updates.keys()):
            current = (root / path).read_bytes()
            proposed = updates[path]
            if path in codex.MODE_ENVS:
                # Version-maintenance comments are not evidence a new variable is consumed.
                semantic = lambda x: [line for line in x.splitlines() if not line.lstrip().startswith(b"#")]
                require(semantic(current) == semantic(proposed), "Changed environment setting needs an observed effect: " + path)
            elif path in codex.MODE_LAUNCHERS:
                expr = rb'(\$(?:ExpectedRuntimeManifestSha256|ExpectedCodexSha256|ExpectedCodeModeHostSha256) = ")[A-Fa-f0-9]{64}(")'
                require(re.sub(expr, rb"\1\2", proposed.replace(new, old)) == re.sub(expr, rb"\1\2", current),
                        "Changed launcher contract needs an observed effect: " + path)
            else:
                # The only allowed change is insertion of the new exe/version mapping.
                match = rb"'[a-f0-9]{64}' = '" + re.escape(new) + rb"'\r\n        "
                require(re.sub(match, b"", proposed, count=1) == current, "Changed login contract needs an observed effect")
            launcher_hashes[path] = hashlib.sha256(proposed).hexdigest()
    return launcher_hashes


def package_bundle(root, directory, plan, profile):
    current = head(root)
    pack = module(root / PACKAGER, "portable_builder")
    os.environ["GITHUB_SHA"] = current
    options = {"ai_development": True, "owner_only": True}
    if profile == "upgrade":
        options["owner_candidate_base"] = plan["base"]
    result = pack.build_release(root, "r3", **options)
    paths = [Path(result[k]) for k in ("archive", "manifest", "checksums")]
    meta = obj(paths[1].read_bytes())
    require(result["source_commit"] == meta["source_commit"] == current
            and meta["codex_version"] == plan["codex"]["version"]
            and meta["antigravity"]["version"] == plan["google"]["version"], "Built sources or versions differ")
    require(pack.owner_inventory(meta["files"]) == meta["inventory_sha256"], "Package member map mismatch")
    require(paths[2].read_bytes() == "".join(f"{sha_file(p)}  {p.name}\n" for p in paths[:2]).encode("ascii"),
            "ZIP / manifest / SHA256SUMS disagree")
    target = directory / "便携包 驗證"
    target.mkdir()
    with zipfile.ZipFile(paths[0]) as source:
        # Existing packager has already checked each name, bound, collision and digest,
        # including generated cleaner, before we extract a new disposable copy.
        source.extractall(target)
    moved = directory / "中文 移動"
    target.rename(moved)
    return result, meta, paths, moved / "AI-Portable"


CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def catalog(root, plan, revision="main"):
    """Generate only data in a throwaway tree. Never send a candidate BAT to the writer."""
    require(revision == "main" or SHA.fullmatch(revision), "Invalid Cherry revision")
    before = git(root, "show", "HEAD:" + CHERRY, raw=True)
    helper = root / ".github/maintenance"
    with tempfile.TemporaryDirectory() as tmp:
        bat = Path(tmp) / CHERRY
        bat.parent.mkdir()
        bat.write_bytes(before)
        result = subprocess.run(["node", str(helper / "update-cherry-models.mjs")], cwd=tmp,
                                capture_output=True, timeout=180, env={**os.environ, "CHERRY_REVISION": revision})
        if result.returncode and revision == "main":
            # Independent optional source. Never adopt any bytes from a failed refresh.
            print("::warning::Cherry 目录未通过获取或结构检查，保留原件。可用 04 单独排查。")
            return {"state": "held"}
        result.check_returncode()
        info, _ = json.JSONDecoder().raw_decode(result.stdout.decode("utf-8"))
        source = info["sourceCommit"]
        require(SHA.fullmatch(source) and revision in ("main", source), "Cherry source changed")
        data = bat.read_bytes()
        require(info["changed"] is (data != before), "Cherry change flag mismatch")
        if info["familyChanged"]:
            print("::warning::Cherry 家族规则有变，保留已审核的回退规则。")
        if data == before:
            return {"state": "current", "revision": source}
        if os.name == "nt":
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-File", str(helper / "check-cherry.ps1")], cwd=tmp, check=True, timeout=60)
    # Keep the original package rule: no catalog change within a core commit.
    stage(root, plan, {CHERRY: data}, message="Refresh verified Cherry model catalog")
    git(root, "-c", "core.whitespace=cr-at-eol", "diff", "--check", "HEAD^", "HEAD", "--", CHERRY)
    require(git(root, "show", "HEAD:" + CHERRY, raw=True) == data, "Cherry byte conversion")
    return {"state": "updated", "revision": source, "sha256": sha_file(root / CHERRY)}


def candidate(root, scratch, plan, profile):
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
            "Native Windows Actions only; local fixtures do not count")
    require(head(root) == plan["base"] and SHA.fullmatch(plan["base"]) is not None
            and os.environ["GITHUB_SHA"] == plan["base"], "Base SHA changed")
    rechecked = discover(root, plan["codex"]["version"], plan["google"]["version"])
    require(rechecked == plan, "Official upstream metadata changed between discovery and Windows")
    new_core = any(changed(plan, x) for x in ("codex", "google"))
    require((profile == "upgrade" and (new_core or pending_adapter(root))) or
            (profile == "baseline" and not new_core) or
            (profile == "revalidate" and not new_core and not pending_adapter(root)
             and os.environ.get("INPUT_PROFILE") == "revalidate"), "Windows lane does not match the plan")
    codex = module(root / ".github/maintenance/01-upgrade-runtime.py", "locked_codex")
    updates = make_updates(root, scratch, plan, codex) if profile == "upgrade" else {}
    settings = module(root / "ci/ai-upgrade/settings.py", "settings_contract")
    upstream = retry_read(settings.audit)(root, plan, updates, codex)
    contracts = env_proof(root, plan, updates, codex)
    grammar_before = {}
    native_before = settings.native_names(root, scratch, help_contracts=grammar_before)
    cherry = None
    if os.environ.get("INPUT_PROFILE") == "maintain":
        cherry = catalog(root, plan)
        plan = {**plan, "base": head(root)}
    touched = stage(root, plan, updates) if updates else []
    grammar_after = {} if new_core else grammar_before
    native_after = settings.native_names(root,scratch,help_contracts=grammar_after) if new_core else native_before
    upstream["native_names"] = native_after
    upstream["native_changes"] = settings.native_delta(native_before, native_after)
    upstream["native_declaration_changes"] = settings.native_semantic_changes(grammar_before,grammar_after)
    upstream["native_declaration_hashes"] = grammar_after
    settings.require_native_compatible(native_before, native_after)
    settings.require_managed_native_semantics(grammar_before,grammar_after)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as report:
        report.write("## 配置差异（仅名称，二进制标记不能证明变量生效）\n\n")
        for group, delta in {"codex.schema": upstream["codex_surface"], **upstream["native_changes"],
                **{"declaration."+k:v for k,v in upstream["native_declaration_changes"].items()}}.items():
            for kind, keys in delta.items():
                if keys:
                    names = [key for key in keys if re.fullmatch(r"[-A-Za-z0-9_.]+", key)]
                    report.write(f"- {group} {kind} ({len(keys)}): " + ", ".join(names[:40]) + "\n")
        for group, keys in native_after.items():
            report.write(f"- {group} ({len(keys)})" + ("" if keys else " — 未取得，需核查") + "\n")
        for category,keys in upstream["codex_constraint_and_meaning_changes"].items():
            report.write(f"- Codex {category} ({len(keys)}): " + ", ".join(keys[:30]) + "\n")
        report.write("\n完整名称、默认值/类型/枚举/约束、公开语义与帮助声明差异见收据 upstream_settings；不是实际消费证明。Google 未公开设置需另审。\n")
    for selector in ("--pointers", "--objects"):
        git(root, "lfs", "fsck", selector, "HEAD")
    result, meta, paths, root_unzip = package_bundle(root, scratch, plan, profile)
    runpy.run_path(str(root / "ci/ai-windows/r3.py"))["pristine"](root_unzip, scratch, meta)
    changed_files = {}
    for path in touched:
        f = root / path
        terms = {"sha256": sha_file(f), "size": f.stat().st_size}
        raw = git(root, "show", "HEAD:" + path, raw=True)
        if raw.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
            match = re.fullmatch(rb"version https://git-lfs\.github\.com/spec/v1\noid sha256:([a-f0-9]{64})\nsize ([0-9]+)\n", raw)
            require(match and (match[1].decode(), int(match[2])) == (terms["sha256"], terms["size"]),
                    "Candidate LFS pointer/readback mismatch")
            terms["lfs"] = True
        changed_files[path] = terms
    receipt = {
        "schema": 1, "classification": profile, "platform": "windows-2022/x64/Windows PowerShell",
        "toolchain": {"python": sys.version.split()[0], "zlib": zlib.ZLIB_RUNTIME_VERSION},
        "base": plan["base"], "candidate_commit": result["source_commit"], "sources": plan,
        "tracked_changes": changed_files, "archive_members": result["file_count"],
        "archive_members_sha256": meta["inventory_sha256"],
        "proposed_owner_inventory_sha256": meta.get("proposed_owner_inventory_sha256"),
        "package": {p.name: {"size": p.stat().st_size, "sha256": sha_file(p)} for p in paths},
        "upstream_settings": upstream,
        "env_contract_pin_only": contracts,
        "tests": {case: "NOT_RUN" for case in TESTS},
        "manual_not_tested": list(SYNTHETIC),
    }
    if profile == "revalidate":
        # The standard owner build above has already checked all existing
        # approved members, including the generated cleaner. A same-version
        # reacceptance cannot change or approve a different inventory lock.
        require(not touched and result["source_commit"] == plan["base"]
                and meta["package_kind"] == "owner-local" and not cherry,
                "Revalidation must use the unchanged reviewed owner package.")
        receipt["proposed_owner_inventory_sha256"] = (
            root / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
    if cherry:
        receipt["catalog"] = cherry
    (scratch / "result.json").write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as f:
        for k, v in {
            "AI_ROOT": root_unzip, "AI_VERIFIED_ARCHIVE": paths[0],
            "AI_VERIFIED_MANIFEST": paths[1], "AI_VERIFIED_ARCHIVE_SHA256": sha_file(paths[0]),
            "AI_VERIFIED_SOURCE": result["source_commit"],
            "PROBE_EMPTY_HOME": scratch / "empty-host",
        }.items():
            if k == "PROBE_EMPTY_HOME":
                Path(v).mkdir()
            f.write(f"{k}={v}\n")


def read_result(scratch):
    return obj((scratch / "result.json").read_bytes())


def verify_evidence(evidence):
    sizes = {"defaults": 69, "overrides": 53, "protected": 21}
    require(evidence.keys() == sizes.keys(), "Unexpected settings evidence")
    for key, size in sizes.items():
        values = evidence[key]
        require(isinstance(values, list) and len(values) == len(set(values)) == size and
                all(re.fullmatch(r"[A-Z][A-Z0-9_]*", v) for v in values), "Invalid settings list: " + key)
    defaults, overrides, protected = (set(evidence[k]) for k in sizes)
    require(defaults - overrides == protected and "OPENAI_API_KEY" in overrides,
            "Inconsistent protected settings")


def mark(scratch, case):
    require(case in TESTS, "Unknown receipt case")
    receipt = read_result(scratch)
    require(receipt["tests"][case] == "NOT_RUN", "Duplicate result")
    if case == "environment-contract" and "upstream_settings" in receipt:
        evidence = obj((scratch / "settings-evidence.json").read_bytes())
        verify_evidence(evidence)
        receipt["settings_evidence"] = evidence
    receipt["tests"][case] = "PASS"
    (scratch / "result.json").write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")


def finish(scratch):
    receipt = read_result(scratch)
    require(receipt["tests"] == dict.fromkeys(TESTS, "PASS"), "Candidate matrix incomplete")
    path = scratch / "ai-core-upgrade-receipt.json"
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as f:
        f.write("## Windows validation complete (promotion and release are separate jobs)\n\n")
        f.write(f"- Source: {receipt['base']} → {receipt['candidate_commit']}\n")
        f.write(f"- Receipt SHA-256: {sha_file(path)}\n")
        f.write(f"- Members: {receipt['archive_members']} / {receipt['archive_members_sha256']}\n")
        if "catalog" in receipt:
            f.write(f"- Cherry（候选） {receipt['catalog']['state']}\n")
        if "settings_evidence" in receipt:
            for group, names in receipt["settings_evidence"].items():
                f.write(f"- Settings {group}: {len(names)} (names only in receipt)\n")
            f.write(f"- Codex upstream schema: {receipt['upstream_settings']['codex_schema_fields']} fields\n")
            f.write("- Local request: model, effort, query, authentication, static and child headers\n")
            f.write("- Google: isolated child environment and proxy handshakes. File-token storage with real login remains untested.\n")
        for case, label in TESTS.items():
            f.write(f"- PASS: {case} ({label})\n")
        for case in SYNTHETIC:
            f.write(f"- NOT TESTED (real account): {case}\n")
    if "catalog" in receipt:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
            print("catalog=" + receipt["catalog"]["state"], file=out)
    print("WINDOWS_PRIVATE_CANDIDATE=PASS")


def lane(profile, updates, adapter):
    if profile == "revalidate":
        require(not updates and not adapter, "Revalidation needs the already locked same-version package; use normal maintain for an upgrade")
        return "revalidate"
    if profile == "baseline-test":
        require(not updates, "Run normal check for real upgrades; fixture cannot suppress one")
        return "baseline"
    if updates or adapter:
        return "upgrade"
    # Manual maintenance also verifies the installed package and the catalog.
    return "baseline" if profile == "maintain" else "noop"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("discover", "candidate", "mark", "finish"))
    p.add_argument("--scratch", type=Path)
    p.add_argument("--case")
    opt = p.parse_args()
    if opt.command == "discover":
        versions = [os.environ.get(k, "") for k in ("INPUT_CODEX", "INPUT_GOOGLE")]
        profile = os.environ.get("INPUT_PROFILE")
        require(profile in ("check", "maintain", "release", "baseline-test", "revalidate"), "Unknown profile")
        plan = discover(ROOT, *versions)
        require(os.environ["GITHUB_SHA"] == plan["base"], "Wrong checkout")
        updates = any(changed(plan, x) for x in ("codex", "google"))
        condition = lane(profile, updates, pending_adapter(ROOT))
        if condition == "upgrade" and not updates:
            print("Reviewed portable settings update; upstream versions unchanged")
        brief = " / ".join(f"{name}: {plan[name]['old_version']} → {plan[name]['version']}" for name in ("codex", "google"))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
            out.write(f"lane={condition}\nplan={json.dumps(plan, separators=(',', ':'), ensure_ascii=True)}\n")
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
            out.write(f"## {condition}\n\n{brief}\n")
            if condition == "noop":
                out.write("\n双核心和已审核的适配均无变更，跳过 Windows、入库和发版。\n")
            elif profile == "maintain":
                out.write("\n手动维护会刷新 Cherry、验整包，全部必测项通过且有变更才写回 main。不会创建 Release。\n")
            elif profile == "revalidate":
                out.write("\n同版本重新验收：不更新核心或 Cherry、不改库存锁；全部 Windows 门槛通过才写新收据。不会发版。\n")
    else:
        scratch = opt.scratch.resolve(strict=True)
        require(scratch.parent == Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
                and scratch.name == "ai-core-upgrade", "Only the disposable runner directory is allowed")
        if opt.command == "candidate":
            require(os.environ.get("GITHUB_REPOSITORY") == SCOPE, "Unexpected repository")
            candidate(ROOT, scratch, obj(os.environ["UPGRADE_PLAN"]), os.environ["UPGRADE_LANE"])
        elif opt.command == "mark":
            mark(scratch, opt.case)
        else:
            finish(scratch)


if __name__ == "__main__":
    main()
