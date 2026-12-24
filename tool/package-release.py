#!/usr/bin/env python3
"""Build and verify a Portable ZIP from a clean, hydrated checkout."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import zipfile


CHUNK = 1024 * 1024
LFS_HEADER = b"version https://git-lfs.github.com/spec/v1"
RUNTIME_FILES = {
    "cores/codex/codex.exe", "cores/codex/codex-code-mode-host.exe", "cores/codex/codex-command-runner.exe",
    "cores/codex/codex-windows-sandbox-setup.exe", "cores/codex/codex-package.json", "cores/codex/codex-path/rg.exe",
}
STATE_ROOTS = {
    "tmp", "cache", "logs", "sqlite", "appdata", "localappdata", "programdata",
    "home-runtime", "work", "login_json", ".codex", ".agents", "bin",
}
PLACEHOLDERS = {".keep", ".gitkeep"}
AI_PREFIX = "AI-Portable/"
AI_CODEX_VERSION = "0.180.0"
AI_REVISION = "r1"
AGY_MEMBER = "cores/antigravity/agy.exe"
AGY_LOCK = "cores/antigravity/antigravity-core.json"
AGY_PIN = {
    "version": "1.6.3",
    "url": "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.3-6436761342181376/windows-x64/cli_windows_x64.exe",
    "sha512": "b9948976bc16b9afd21d15c049c57402741eabf16510ed892760c706e2474d82004bdf1f72a9adf730b9ace56e01fffd60005a4f11e00f691210c0d87d1b06f8"
}
# Empty source scaffolding only. The core's codex-resources directory is required.
AI_SCAFFOLD = frozenset("""
.agents/.gitkeep .codex/.gitkeep home/.keep home/plugins/.keep
home/plugins/.remote-plugin-install-staging/.gitkeep login_json/.gitkeep
tool/android/cli/.gitkeep tool/android/cli/bin/.gitkeep
tool/git/.gitkeep tool/git/bin/.gitkeep tool/git/cmd/.gitkeep
tool/python/Scripts/.gitkeep tool/uv-tools/.gitkeep
""".split())
AI_SOURCE_LAUNCHERS = {f"Version_History/{mode}专用包-run-codex.ps1" for mode in ("常用模式", "YOLO mode")}
AI_MAINTAINER_FILES = {"tool/setup-tools.ps1", "tool/python-lock.py", "tool/refresh-python-cli-shims.py"}
AI_RUNTIMES = {
    "tool/android/platform-tools/adb.exe", "tool/android/platform-tools/AdbWinApi.dll",
    "tool/android/platform-tools/AdbWinUsbApi.dll",
    "tool/node/node.exe", "tool/bin/7z.exe", "tool/bin/7z.dll", "tool/licenses/7zip/LICENSE.txt",
} | {
    "tool/python/" + name for name in """
    python.exe python3.dll python314.dll python314._pth python314.zip
    vcruntime140.dll vcruntime140_1.dll _ctypes.pyd libffi-8.dll libcrypto-3.dll
    _ssl.pyd libssl-3.dll select.pyd _socket.pyd _sqlite3.pyd sqlite3.dll
    Lib/site-packages/pymupdf/_extra.pyd Lib/site-packages/pymupdf/_mupdf.pyd
    Lib/site-packages/pymupdf/mupdfcpp64.dll
    """.split()
} | {
    "tool/python/Lib/site-packages/" + name for name in """
    pymupdf/__init__.py pymupdf/_build.py pymupdf/_wxcolors.py
    pymupdf/extra.py pymupdf/mupdf.py pymupdf/table.py
    pymupdf/utils.py pymupdf4llm/__init__.py pymupdf4llm/helpers/get_text_lines.py
    pymupdf4llm/helpers/multi_column.py pymupdf4llm/helpers/progress.py pymupdf4llm/helpers/pymupdf_rag.py
    pymupdf4llm/helpers/utils.py pymupdf4llm/versions_file.py
    yaml/__init__.py yaml/composer.py yaml/constructor.py yaml/dumper.py yaml/emitter.py
    yaml/error.py yaml/events.py yaml/loader.py yaml/nodes.py yaml/parser.py
    yaml/reader.py yaml/representer.py yaml/resolver.py yaml/scanner.py yaml/serializer.py
    yaml/tokens.py
    """.split()
}
CHERRY_LEGACY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CLEANER = "清理缓存.ps1"
RESET_TOOL = "tool/portable-reset.py"
AI_REQUIRED = RUNTIME_FILES | AI_RUNTIMES | {
    "config/codex.toml", "config/antigravity.toml", "config/network.toml",
    "system/preferences.py", "system/codex.ps1", "system/public-web.js",
    CHERRY_LEGACY, RESET_TOOL,
    "启动AI.bat", "检查login_json.bat", "检查隔离.bat", "检查隔离.ps1", "清理缓存.bat", "清理缓存.ps1", "run-ai.ps1", "run-codex.ps1",
    "run-antigravity.ps1", "env.ps1", "login-json.ps1", "login-json-http.py",
    AGY_LOCK, "tool/antigravity-core.ps1", "tool/codex-manual-login.py",
    "tool/codex-repair-resume.py", "tool/codex-resolve-resume-title.py",
    "tool/antigravity/menu.py", "tool/antigravity-skills.ps1", "tool/antigravity-skills.py",
    "cores/codex/codex-resources/.gitkeep", "cores/codex/runtime-manifest.json", "tool/portable-process.ps1",
    "b01/chrome.exe", "b01/chrome.dll", "b01/chrome_elf.dll",
    "b01/icudtl.dat", "b01/resources.pak", "b01/v8_context_snapshot.bin",
    "README.md", "tool/node/portable-npm.js",
    "tool/portable-extension-toml.py",
    "tool/portable-adb.py",
    "tool/socks-http-bridge.py",
    "tool/python/_portable_skill.py",
    "tool/cli-versions.json", "tool/bin/fd.exe", "tool/bin/rg.exe", "tool/bin/jq.exe",
    "tool/bin/portable-python-cli.py",
    "tool/bin/pip.cmd",
    "tool/bin/pip3.cmd",
    "tool/python/Lib/site-packages/pip/__init__.py",
    "tool/python/Lib/site-packages/pip-26.1.2.dist-info/entry_points.txt",
    "tool/python/Lib/site-packages/pip/_internal/cli/main.py",
    "tool/python/Lib/site-packages/pip/_internal/cli/main_parser.py",
    "tool/python/Lib/site-packages/pip/_internal/commands/__init__.py",
    "tool/python/Lib/site-packages/pip/_internal/exceptions.py",
    "tool/node/node_modules/corepack/dist/corepack.js",
    "tool/node/node_modules/corepack/dist/lib/corepack.cjs",
    "tool/node/node_modules/corepack/package.json",
    "tool/node/node_modules/npm/package.json",
    "tool/node/node_modules/npm/bin/npm-cli.js",
    "tool/node/node_modules/npm/bin/npx-cli.js",
    "tool/node/node_modules/npm/node_modules/@npmcli/config/lib/index.js",
    "tool/node/node_modules/npm/node_modules/@npmcli/config/lib/definitions/index.js",
    "tool/node/corepack.cmd", "tool/node/npm.cmd", "tool/node/npx.cmd",
    "tool/automation/portable-automation.ps1",
    "tool/automation/start-browser.ps1", "tool/automation/browser-bridge.js",
    "tool/automation/browser-task.js",
    "tool/automation/versions.json",
    "tool/automation/browser-manifest.json",
    "tool/automation/dependency-manifest.json",
    "tool/automation/playwright/node_modules/playwright/package.json",
    "tool/automation/playwright/node_modules/playwright-core/package.json",
    "tool/automation/playwright/node_modules/playwright-core/index.js",
    "tool/automation/playwright/node_modules/playwright-core/browsers.json",
    "tool/automation/playwright/node_modules/playwright-core/lib/bootstrap.js",
    "tool/automation/playwright/node_modules/playwright/index.js",
    "tool/automation/playwright/node_modules/playwright-core/lib/coreBundle.js",
    "tool/automation/playwright/node_modules/playwright-core/lib/utilsBundle.js",
}
HOME_SOURCE_FILES = {
    "home/.agents/plugins/marketplace.json",
    "home/rules/default.rules",
}
# Match only audited first-party development paths. In particular, do not
# remove files named "test" or "docs" from pinned third-party runtime packages:
# those can be imported by tools or covered by their integrity manifests.
DEVELOPMENT_DIRECTORIES = {
    "tests/": "Project regression tests; run from the source checkout.",
    ".github/": "Repository automation and CI configuration.",
    "ci/": "CI receipts and diagnostics; not customer payload.",
    "docs/": "Repository documentation and package source templates; not customer payload.",
    "Version_History/AI account format conversion/test/":
        "Converter development audits, regression tests and synthetic fixtures.",
}
DEVELOPMENT_FILES = {
    ".gitignore": "Git checkout configuration.",
    ".gitattributes": "Git checkout and LFS configuration.",
    ".ac-trigger": "Windows acceptance trigger; not customer payload.",
    ".ac-import": "Source import trigger; not customer payload.",
    "DEVELOPMENT.md": "Development evidence; not customer documentation.",
    "DEVELOPMENT-history-through-08ce8f92.md": "Archived development evidence; not customer documentation.",
    "tool/release-httpx-inputs.py": "Fixed-wheel release resolver; run from the source checkout.",
    "tool/package-release.py": "Release builder; run from the source checkout.",
    "tool/httpx-build-inputs.json": "Fixed wheel build-input specification; generated runtime manifest is shipped.",
}


# The audited .175 review cohort intentionally omits exactly this optional
# historical helper. Keep other releases and unversioned inventory unchanged.
CHERRY_EXCLUDED_CODEX_VERSION = "0.175.0"
CHERRY_EXCLUDED_REASON = "Legacy optional Cherry helper omitted from the reviewed 0.175 customer cohort."
REQUIRED_175_CUSTOMER_ENTRIES = RUNTIME_FILES | {
    "启动Codex.bat", "tool/portable-process.ps1", "tool/portable-extension-toml.py",
    "tool/python/python.exe", "login-json.ps1", "login-json-http.py",
    "tool/python/_portable_skill.py", "tool/python/python314._pth",
    "cores/codex/runtime-manifest.json", "env.ps1", "run-codex.ps1",
    "Version_History/AI account format conversion/index.html",
    "Version_History/AI account format conversion/app/app.js",
    "Version_History/AI account format conversion/app/converter.js",
    "Version_History/AI account format conversion/app/style.css",
    "Version_History/YOLO mode专用包-env.ps1",
    "Version_History/YOLO mode专用包-run-codex.ps1",
    "tool/portable-adb.py", "tool/android/platform-tools/adb.exe",
}


def excludes_cherry_for_version(name: str, codex_version: str | None) -> bool:
    return codex_version == CHERRY_EXCLUDED_CODEX_VERSION and name.casefold() == CHERRY_LEGACY.casefold()


def require_versioned_customer_members(names, codex_version: str | None) -> None:
    if codex_version == CHERRY_EXCLUDED_CODEX_VERSION:
        missing = REQUIRED_175_CUSTOMER_ENTRIES - set(names)
        if missing:
            raise ValueError("Missing required 0.175 customer entries: " + ", ".join(sorted(missing)))


def ordinary(path: Path, directory: bool = False) -> os.stat_result:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Linked/reparse path refused: " + str(path))
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Expected an ordinary directory: " + str(path))
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected a single-link ordinary file: " + str(path))
    return info


def check_root(root: Path) -> None:
    for ancestor in (*reversed(root.parents), root):
        ordinary(ancestor, directory=True)


def safe_name(name: str) -> None:
    parts = name.split("/")
    if not name or "\\" in name or PurePosixPath(name).is_absolute():
        raise ValueError("Invalid archive path.")
    for part in parts:
        if (not part or part in (".", "..") or part.lower() == ".git"
                or part.endswith((" ", ".")) or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)):
            raise ValueError("Path is not portable to Windows: " + name)
    lowered = [part.lower() for part in parts]
    if (lowered[0] in {"data", "extensions", "env.local.ps1", ".codex-portable.instance.lock", ".codex-browser.instance.lock",
                        ".antigravity.instance.lock", "antigravity", "home-api", ".gemini",
                        "gp.local.json", "antigravity.local.json"}
            or lowered[-1] == "agy.exe" or lowered[-1].startswith(".agy-")):
        raise ValueError("Private runtime state cannot be released: " + name)
    if lowered[0] in STATE_ROOTS and lowered[-1] not in PLACEHOLDERS:
        raise ValueError("Private runtime state cannot be released: " + name)
    if lowered[0] == "home" and not (
        len(parts) > 2 and lowered[1] in {"skills", "plugins"}
        or len(parts) == 2 and lowered[1] in PLACEHOLDERS
        or name in HOME_SOURCE_FILES
    ):
        raise ValueError("Private home state cannot be released: " + name)


def package_file(root: Path, name: str) -> Path:
    safe_name(name)  # Reject sensitive names before any filesystem access.
    cursor = root
    for part in name.split("/")[:-1]:
        cursor /= part
        ordinary(cursor, directory=True)
    path = root / name
    info = ordinary(path)
    if name.split("/")[0].lower() in STATE_ROOTS and info.st_size:
        raise ValueError("Runtime directory placeholders must be empty: " + name)
    return path


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)


def unique_windows_names(names: list[str]) -> None:
    folded = {name.casefold() for name in names}
    if len(folded) != len(names):
        raise ValueError("Case-colliding archive paths are not supported on Windows.")
    # A case-sensitive checkout can store a file and a differently cased
    # directory at the same Windows path. Check every ancestor, in either order.
    for name in folded:
        parent = name.rpartition("/")[0]
        while parent:
            if parent in folded:
                raise ValueError("File/directory collision on Windows: " + parent)
            parent = parent.rpartition("/")[0]


def google_input(root: Path) -> Path:
    ordinary(root / "cores", directory=True)
    ordinary(root / "cores/antigravity", directory=True)
    path = root / AGY_MEMBER
    ordinary(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha512").hexdigest() != AGY_PIN["sha512"]:
            raise ValueError("Google CLI build input digest mismatch")
        stream.seek(0)
        oid = hashlib.file_digest(stream, "sha256").hexdigest()
        pointer = LFS_HEADER + f"\noid sha256:{oid}\nsize {path.stat().st_size}\n".encode()
        ref = "HEAD:" + AGY_MEMBER
        if (int(git(root, "cat-file", "-s", ref)) != len(pointer)
                or git(root, "cat-file", "blob", ref) != pointer):
            raise ValueError("Google CLI requires a matching Git LFS pointer")
    return path


def clean_checkout(root: Path) -> tuple[str, int, list[str]]:
    check_root(root)
    ordinary(root / ".git", directory=True)
    commit = git(root, "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise ValueError("Cannot determine the source commit.")
    names = []
    for record in git(root, "ls-tree", "-rz", "--full-tree", "HEAD").split(b"\0"):
        if not record:
            continue
        header, raw_name = record.split(b"\t", 1)
        mode, kind, _ = header.split()
        name = raw_name.decode("utf-8")
        if name != AGY_MEMBER:
            safe_name(name)
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("Links and submodules cannot be released: " + name)
        names.append(name)
    unique_windows_names(names)
    # Validate index names before asking Git to inspect working files. Never scan
    # untracked files, including local credentials and user work directories.
    for record in git(root, "ls-files", "-v", "-z").split(b"\0"):
        if record:
            flag, name = record[:1], record[2:].decode("utf-8")
            if name != AGY_MEMBER:
                safe_name(name)
            if flag != b"H":
                raise ValueError("Release requires a normal, fully checked-out Git index.")
    for name in names:
        if name == AGY_MEMBER:
            google_input(root)
            continue
        with package_file(root, name).open("rb") as stream:
            if stream.read(128).startswith(LFS_HEADER):
                raise ValueError("Unhydrated Git LFS pointer: " + name)
    if git(root, "status", "--porcelain=v1", "--untracked-files=no"):
        raise ValueError("Commit tracked changes before building a release.")
    timestamp = int(git(root, "show", "-s", "--format=%ct", "HEAD"))
    return commit, timestamp, sorted(names)


def customer_files(names: list[str], *, codex_version: str | None = None) -> tuple[list[str], dict[str, str]]:
    """Select customer files without weakening validation of the source tree."""
    unique_windows_names(names)
    included = []
    excluded = {}
    exact = {path.casefold(): reason for path, reason in DEVELOPMENT_FILES.items()}
    prefixes = {path.casefold(): reason for path, reason in DEVELOPMENT_DIRECTORIES.items()}
    for name in sorted(names):
        safe_name(name)
        folded = name.casefold()
        reason = CHERRY_EXCLUDED_REASON if excludes_cherry_for_version(name, codex_version) else exact.get(folded)
        if reason is None:
            reason = next((reason for prefix, reason in prefixes.items()
                           if folded.startswith(prefix)), None)
        if reason is None:
            included.append(name)
        else:
            excluded[name] = reason
    return included, excluded


def digest_stream(stream) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(CHUNK), b""):
        digest.update(block)
    return digest.hexdigest()


def runtime_identity(root: Path, names: list[str]) -> dict:
    manifest_path = package_file(root, "cores/codex/runtime-manifest.json")
    if manifest_path.stat().st_size > CHUNK:
        raise ValueError("Runtime manifest is unexpectedly large.")
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    if (manifest.get("target") != "x86_64-pc-windows-msvc"
            or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", manifest.get("version", ""))
            or set(manifest.get("files", {})) != RUNTIME_FILES):
        raise ValueError("Unexpected portable runtime layout or identity.")
    launcher = package_file(root, "run-codex.ps1").read_text(encoding="utf-8-sig")
    pinned = re.search(r'\$ExpectedRuntimeManifestSha256\s*=\s*"([0-9a-fA-F]{64})"', launcher)
    if not pinned or pinned[1].lower() != hashlib.sha256(raw).hexdigest():
        raise ValueError("Launcher and runtime manifest identities differ.")
    for name, record in manifest["files"].items():
        if name not in names:
            raise ValueError("Runtime file is not committed: " + name)
        path = package_file(root, name)
        with path.open("rb") as stream:
            if digest_stream(stream) != record.get("sha256"):
                raise ValueError("Runtime file is missing, altered or an LFS pointer: " + name)
            if name.endswith((".exe", ".dll")):
                stream.seek(0)
                if stream.read(2) != b"MZ":
                    raise ValueError("Runtime file is not a native Windows binary: " + name)
                stream.seek(0x3C)
                offset = struct.unpack("<I", stream.read(4))[0]
                stream.seek(offset)
                if stream.read(6) != b"PE\0\0\x64\x86":
                    raise ValueError("Runtime file is not Windows x64: " + name)
    metadata = json.loads(package_file(root, "cores/codex/codex-package.json").read_bytes())
    if any(metadata.get(key) != value for key, value in {
        "version": manifest["version"], "target": manifest["target"],
        "entrypoint": "codex.exe", "resourcesDir": "codex-resources", "pathDir": "codex-path",
    }.items()):
        raise ValueError("Codex package metadata does not match the release layout.")
    if "execServer" in metadata or any(Path(n).name.casefold() == "codex-exec-server.exe" for n in names):
        raise ValueError("Standalone exec server is not part of this local-only portable package.")
    ordinary(root / "cores/codex/codex-resources", directory=True)
    return manifest


def browser_identity(root: Path, names: list[str]) -> dict:
    required = {"tool/automation/install-browser.py", "tool/automation/browser-manifest.json",
                "tool/automation/versions.json"}
    if not required.issubset(names):
        raise ValueError("Browser identity and verifier must be committed.")
    versions = json.loads(package_file(root, "tool/automation/versions.json").read_bytes())
    if (versions["browser"].get("payloadBundled") is not True or
            versions["browser"].get("payloadManifest") != "browser-manifest.json"):
        raise ValueError("Customer releases require the pinned browser payload.")
    # Share the installer's strict official-source, inventory and PE checks.
    verifier = package_file(root, "tool/automation/install-browser.py")
    spec = importlib.util.spec_from_file_location("portable_browser_verifier", verifier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    manifest, prefix = module.load_manifest(root)
    for name in manifest["files"]:
        safe_name(name)
    # A clean customer ZIP must contain exactly one physical payload, and
    # cannot accidentally ship the old deep browser tree as a second copy.
    tracked_payload = {name for name in names
                       if name.casefold().startswith((prefix.casefold(), "tool/automation/browsers/"))}
    if tracked_payload != set(manifest["files"]):
        raise ValueError("Committed browser inventory differs from the pinned manifest.")
    module.verify_payload(root, manifest)
    return manifest


def reject_development_archive_member(name: str, *, codex_version: str | None = None) -> None:
    # Independent archive boundary: never trust the selection/manifest to
    # exclude first-party automation, test controls or the .175 legacy helper.
    safe_name(name)
    if excludes_cherry_for_version(name, codex_version):
        raise ValueError("Legacy Cherry helper cannot be archived in the 0.175 customer cohort: " + name)
    folded = name.casefold()
    if (folded in {".ac-trigger", ".ac-import", "ci", ".github", "tests", "docs"}
            or folded.startswith(("ci/", ".github/", "tests/", "docs/"))):
        raise ValueError("Development control cannot be archived: " + name)


def require_ai_members(names) -> None:
    members = set(names)
    if members & AI_MAINTAINER_FILES:
        raise ValueError("Source maintenance script in AI package")
    if members & AI_SOURCE_LAUNCHERS:
        raise ValueError("Duplicate launcher in AI package")
    for name in members:
        if name.casefold() == "antigravity/home/menu.json":
            raise ValueError("User Google menu settings must not be archived")
        parts = name.casefold().split("/")
        # Do not pick up an ad-hoc host runtime. A future app-local deployment
        # needs a reviewed redistributable source and an explicit digest pin.
        if parts[-1] == "msvcp140.dll" and name not in AI_RUNTIMES:
            raise ValueError("Unpinned MSVCP140 runtime in AI Portable: " + name)
        if (set(parts) & {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vs"}
                or parts[-1] in {"thumbs.db", "desktop.ini", ".ds_store"}
                or parts[-1].endswith((".log", ".pyc", ".pyo", ".pdb", ".dmp", ".tmp", ".bak",
                                       ".partial", ".orig", ".swp", ".trace", ".rej", ".whl", "~"))):
            raise ValueError("Unexpected debug or temporary file in AI package: " + name)
    if members & AI_SCAFFOLD:
        raise ValueError("Source scaffolding in AI package")
    core_inputs = RUNTIME_FILES | {AGY_LOCK, "cores/codex/runtime-manifest.json",
                                   "cores/codex/codex-resources/.gitkeep"}
    for path in members:
        folded = path.casefold()
        if (folded.startswith("cores/") and path not in core_inputs or
                folded.startswith(("codex-path/", "codex-resources/", "bin/")) or
                folded in {"codex.exe", "codex-package.json", "codex-code-mode-host.exe",
                           "codex-command-runner.exe", "codex-windows-sandbox-setup.exe"}):
            raise ValueError("Unexpected or legacy core path: " + path)
    missing = AI_REQUIRED - members
    if missing:
        raise ValueError("Missing AI Portable inputs: " + ", ".join(sorted(missing)))
    for name in members:
        safe_name(name)
        if name.casefold() in {"启动codex-维护模式.bat", "启动codex.bat", "启动antigravity.bat", "antigravity.exe"}:
            raise ValueError("Unexpected separate launcher in AI Portable: " + name)
    _, excluded = customer_files(list(members))
    if excluded:
        raise ValueError("Development control cannot be archived: " + min(excluded))


def check_ai_runtime_pins(inventory, files: dict) -> None:
    # Compare the shipped inventory to the ZIP inputs, not a second checkout.
    if (not isinstance(inventory, dict) or inventory.get("schemaVersion") != 1
            or inventory.get("runtime_sha256") != {name: files[name]["sha256"] for name in AI_RUNTIMES}):
        raise ValueError("Shared runtime inventory differs from the AI package.")
    tools = inventory.get("tools")
    if not isinstance(tools, list) or not all(isinstance(row, dict) for row in tools):
        raise ValueError("Malformed CLI tool inventory.")
    for name in ("fd", "rg", "jq"):
        matches = [row for row in tools if row.get("name") == name]
        member = f"tool/bin/{name}.exe"
        if (len(matches) != 1 or matches[0].get("windows_path") != member
                or matches[0].get("windows_sha256") != files[member]["sha256"]):
            raise ValueError("CLI tool inventory differs from the AI package: " + name)


PLAYWRIGHT_TREE = "tool/automation/playwright/"
PLAYWRIGHT_INVENTORY = "tool/automation/dependency-manifest.json"
AUTOMATION_VERSIONS = "tool/automation/versions.json"


PLAYWRIGHT_PACKAGES = {name: PLAYWRIGHT_TREE + "node_modules/" + name + "/package.json"
                       for name in ("playwright", "playwright-core")}


def check_ai_playwright_pins(inventory, versions, payload: dict[str, str], installed: dict) -> None:
    # Read only names selected by the packager, never paths supplied by the inventory.
    # The separately recorded dependency manifest must describe the entire shipped tree.
    if (not isinstance(inventory, dict) or inventory.get("files") != payload
            or not isinstance(versions, dict) or not isinstance(versions.get("playwright"), str)
            or not versions["playwright"] or versions.get("playwrightMcp") != versions["playwright"]
            or versions.get("mcpImplementation") != "playwright-core"):
        raise ValueError("Playwright inventory differs from the AI package.")
    packages = inventory.get("officialPackages")
    for name in PLAYWRIGHT_PACKAGES:
        if (not isinstance(packages, dict) or not isinstance(packages.get(name), dict)
                or packages[name].get("version") != versions["playwright"]
                or not isinstance(installed.get(name), dict)
                or installed[name].get("version") != versions["playwright"]):
            raise ValueError("Unexpected Playwright version: " + name)


def verify_zip(archive: Path, files: dict, *, codex_version: str | None = None,
               ai_development: bool = False) -> None:
    ordinary(archive)
    unique_windows_names(list(files))
    require_versioned_customer_members(files, codex_version)
    prefix = AI_PREFIX if ai_development else "Codex/"
    if ai_development:
        if AGY_MEMBER not in files:
            raise ValueError("Missing bundled Google CLI")
        require_ai_members(set(files) - {AGY_MEMBER})
    for name in files:
        if ai_development and name == AGY_MEMBER:
            continue
        reject_development_archive_member(name, codex_version=codex_version)
    with zipfile.ZipFile(archive) as zipped:
        for member in zipped.namelist():
            if not member.startswith(prefix):
                raise ValueError("Unexpected archive root.")
            if ai_development and member == prefix + AGY_MEMBER:
                continue
            reject_development_archive_member(member[len(prefix):], codex_version=codex_version)
        if zipped.namelist() != [prefix + name for name in files]:
            raise ValueError("Archive member list differs from the release input.")
        if ai_development:
            inventory = prefix + "tool/cli-versions.json"
            if zipped.getinfo(inventory).file_size > CHUNK:
                raise ValueError("Shared runtime inventory too large.")
            check_ai_runtime_pins(json.loads(zipped.read(inventory)), files)
            if any(zipped.getinfo(prefix + entry).file_size > CHUNK
                   for entry in (PLAYWRIGHT_INVENTORY, AUTOMATION_VERSIONS, *PLAYWRIGHT_PACKAGES.values())):
                raise ValueError("Playwright inventory too large.")
            check_ai_playwright_pins(
                json.loads(zipped.read(prefix + PLAYWRIGHT_INVENTORY)),
                json.loads(zipped.read(prefix + AUTOMATION_VERSIONS)),
                {name: info["sha256"] for name, info in files.items() if name.startswith(PLAYWRIGHT_TREE)},
                {key: json.loads(zipped.read(prefix + name)) for key, name in PLAYWRIGHT_PACKAGES.items()},
            )
        for name, expected in files.items():
            info = zipped.getinfo(prefix + name)
            if (ai_development and name in AI_REQUIRED and not info.file_size
                    and name != "cores/codex/codex-resources/.gitkeep"):
                raise ValueError("Empty AI Portable input: " + name)
            if info.file_size != expected["size"]:
                raise ValueError("Archive member size differs: " + name)
            with zipped.open(info) as stream:
                if digest_stream(stream) != expected["sha256"]:
                    raise ValueError("Archive member digest differs: " + name)
            if ai_development and name == AGY_MEMBER:
                with zipped.open(info) as stream:
                    if hashlib.file_digest(stream, "sha512").hexdigest() != AGY_PIN["sha512"]:
                        raise ValueError("Bundled Google CLI digest mismatch")
            # Reading through EOF also checks zipfile's CRC validation.


def ocr_distribution_identity(root: Path, names: list[str]) -> dict | None:
    """The native course OCR payload requires its exact committed notice closure."""
    lockname = "tool/automation/course/ocr-native-lock.json"
    prefix = "tool/automation/course/ocr-native/"
    notices = "tool/licenses/course-ocr/"
    native = {n for n in names if n.startswith(prefix)}
    bundled_notices = {n for n in names if n.startswith(notices)}
    if lockname not in names:
        if native or bundled_notices:
            raise ValueError("Native OCR lock missing.")
        return None
    lock_path = package_file(root, lockname)
    if lock_path.stat().st_size > 4096:
        raise ValueError("Native OCR lock size.")
    lock = json.loads(lock_path.read_bytes())
    if (lock.get("format"), lock.get("engine"), lock.get("modelLanguage")) != (1, "tesseract-5.5.4", "chi_sim"):
        raise ValueError("Native OCR lock identity.")
    if lock.get("distributionQualified") is False:
        if native or bundled_notices or lock.get("exe") is not None:
            raise ValueError("Native OCR redistribution is not qualified.")
        return None
    def identity(name, want, maximum=32 * CHUNK):
        path = package_file(root, name)
        if (not isinstance(want, dict) or type(want.get("size")) is not int
                or not 0 < want["size"] <= maximum
                or not re.fullmatch(r"[0-9a-f]{64}", want.get("sha256", ""))
                or path.stat().st_size != want["size"]):
            raise ValueError("Native OCR identity: " + name)
        with path.open("rb") as f:
            if digest_stream(f) != want["sha256"]:
                raise ValueError("Native OCR digest: " + name)
    model = {"size": 2469156, "sha256": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730"}
    config = {"size": 22, "sha256": "59d079bb75d8b3d7c839a3564580cb559e362c93a9d70f234e421c0c3e767e04"}
    manifest_name = notices + "manifest.json"
    if (lock.get("distributionQualified") is not True
            or lock.get("evidence") != manifest_name
            or native != {prefix+"bin/tesseract.exe", prefix+"tessdata/chi_sim.traineddata", prefix+"tessdata/configs/tsv"}
            or manifest_name not in bundled_notices):
        raise ValueError("Native OCR qualified inventory.")
    identity(prefix+"bin/tesseract.exe", lock.get("exe"))
    identity(prefix+"tessdata/chi_sim.traineddata", model)
    identity(prefix+"tessdata/configs/tsv", config)
    identity(manifest_name, lock.get("noticeManifest"), 2 * CHUNK)
    proof = json.loads(package_file(root, manifest_name).read_bytes())
    required = {"source-map.json", "source-notices.txt", "source-proof.json", "README.txt",
                "upstream/zlib/LICENSE", "upstream/png/LICENSE", "upstream/png/LICENSES/MIT.txt",
                "upstream/png/LICENSES/MIT-0.txt", "upstream/lept/leptonica-license.txt",
                "upstream/tess/LICENSE", "upstream/model/LICENSE", "upstream/llvm/libcxx/LICENSE.TXT",
                "upstream/llvm/libcxxabi/LICENSE.TXT", "upstream/llvm/libunwind/LICENSE.TXT",
                "upstream/llvm/compiler-rt/LICENSE.TXT", "upstream/llvm/libcxx/CREDITS.TXT",
                "upstream/llvm/libcxxabi/CREDITS.TXT", "upstream/llvm/compiler-rt/CREDITS.TXT",
                "upstream/mingw/COPYING", "upstream/mingw/DISCLAIMER.PD", "upstream/mingw/AUTHORS",
                "upstream/mingw/COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt"}
    docs = proof.get("noticeFiles", {})
    if (proof.get("format") != 1 or proof.get("distributionQualified") is not True
            or proof.get("reviewedSourceRun") != 45764713894 or proof.get("linkedNameCount") != 407
            or proof.get("sourceMapGitBlob") != "45c0fe7dc7265a0a2b7d78dbd2aba1b4c592e573"
            or proof.get("unresolved") != [] or proof.get("runtime") != lock["exe"]
            or proof.get("model") != model or proof.get("config") != config
            or not isinstance(docs, dict) or not required <= set(docs)
            or bundled_notices != {manifest_name} | {notices+n for n in docs}):
        raise ValueError("Native OCR notice qualification is incomplete.")
    for name, expected in docs.items():
        identity(notices+name, expected, 16 * CHUNK)
    raw = package_file(root, notices+"source-map.json").read_bytes()
    blob = hashlib.sha1(b"blob "+str(len(raw)).encode("ascii")+b"\0"+raw, usedforsecurity=False).hexdigest()
    if blob != proof["sourceMapGitBlob"]:
        raise ValueError("Native OCR reviewed object map changed.")
    source_proof = json.loads(package_file(root, notices+"source-proof.json").read_bytes())
    if (source_proof.get("source_map_git_blob") != blob or source_proof.get("linked_names") != 407
            or source_proof.get("unresolved") != [] or source_proof.get("exe") != lock["exe"]
            or source_proof.get("source_notice_review_passed") is not True
            or source_proof.get("actual_link_matches_review") is not True):
        raise ValueError("Native OCR source/link proof mismatch.")
    return {"engine": lock["engine"], "exe": lock["exe"], "notice_manifest": lock["noticeManifest"]}


def validate_release_tag(codex_version: str, version: str | None) -> str:
    if version is None:
        raise ValueError("Release version must be explicitly provided (--version).")
    label = re.fullmatch(
        r"v(?P<codex>(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})"
        r"-portable\.(?P<revision>[1-9][0-9]*)", version)
    if label is None or label.group("codex") != codex_version:
        raise ValueError("Release tag must match bundled Codex version and vX.Y.Z-portable.N format.")
    return version


def release_inputs(root: Path, source_names: list[str], version: str, ai_development: bool = False):
    # Resolve the actual runtime and tag before applying the .175-only policy.
    # The legacy helper is not a runtime/browser/OCR dependency. Preserve the
    # unversioned selector for callers and the prior order of normal checks.
    if not ai_development and AGY_MEMBER in source_names:
        raise ValueError("Build this unified checkout with --ai-development --version r1.")
    if ai_development:
        if AGY_MEMBER not in source_names:
            raise ValueError("Missing tracked Google CLI. Restore the pinned Git LFS object.")
        # The verified CLI enters the archive exactly once, after dependency staging.
        source_names = [name for name in source_names if name != AGY_MEMBER]
    names, excluded = customer_files(source_names)
    ocr = ocr_distribution_identity(root, names)
    manifest = runtime_identity(root, names)
    browser = browser_identity(root, names)
    if ai_development:
        if (version, manifest["version"]) != (AI_REVISION, AI_CODEX_VERSION):
            raise ValueError(f"AI Portable development requires revision {AI_REVISION} and Codex {AI_CODEX_VERSION}.")
        for name in AI_SCAFFOLD.intersection(names):
            if package_file(root, name).stat().st_size:
                raise ValueError("Nonempty source placeholder: " + name)
            excluded[name] = "Empty source directory placeholder"
        for name in AI_MAINTAINER_FILES.intersection(names):
            excluded[name] = "Source-only dependency repair and build helpers"
        for name in AI_SOURCE_LAUNCHERS.intersection(names):
            if package_file(root, name).read_bytes() != package_file(root, "run-codex.ps1").read_bytes():
                raise ValueError("Diverging mode launcher: " + name)
            excluded[name] = "Identical launcher retained in source only"
        # Keep the receipt byte-stable across Python hash seeds, not only the ZIP.
        excluded = dict(sorted(excluded.items()))
        names = [name for name in names if name not in excluded]
        require_ai_members(names)
        playwright = {}
        for name in names:
            if name.startswith(PLAYWRIGHT_TREE):
                with package_file(root, name).open("rb") as stream:
                    playwright[name] = digest_stream(stream)
        check_ai_playwright_pins(json.loads(package_file(root, PLAYWRIGHT_INVENTORY).read_bytes()),
                                 json.loads(package_file(root, AUTOMATION_VERSIONS).read_bytes()), playwright,
                                 {k: json.loads(package_file(root, p).read_bytes())
                                  for k, p in PLAYWRIGHT_PACKAGES.items()})
        if json.loads(package_file(root, AGY_LOCK).read_bytes()) != AGY_PIN:
            raise ValueError("Antigravity build input differs from the pinned Google identity.")
    else:
        if AGY_LOCK in names or "启动AI.bat" in names:
            raise ValueError("Build this unified checkout with --ai-development --version r1.")
        version = validate_release_tag(manifest["version"], version)
    if manifest["version"] == CHERRY_EXCLUDED_CODEX_VERSION:
        names, excluded = customer_files(source_names, codex_version=manifest["version"])
        require_versioned_customer_members(names, manifest["version"])
    return names, excluded, ocr, manifest, browser, version


HTTPX_BUILD_SPEC = "tool/httpx-build-inputs.json"


def httpx_build_helper(root, source_names, commit):
    if HTTPX_BUILD_SPEC not in source_names:
        return None
    helper_name = "tool/release-httpx-inputs.py"
    if helper_name not in source_names:
        raise ValueError("HTTPX build resolver must be committed.")
    helper = package_file(root, helper_name)
    # The resolver uses assertions for strict archive/metadata validation.
    import sys
    if sys.flags.optimize:
        raise ValueError("HTTPX wheel validation cannot run optimized.")
    import runpy
    functions = runpy.run_path(str(helper))
    functions["validate_build_inputs"](root, source_names, commit, lambda *args: git(root, *args))
    if AGY_MEMBER in source_names:
        # The unified build never needs an index lookup or a download after checkout.
        for wheel in functions["vendor_input_identity"]()["wheels"]:
            name = ".github/build-inputs/httpx/" + wheel["url"].rsplit("/", 1)[1]
            if name not in source_names or hashlib.sha256(package_file(root, name).read_bytes()).hexdigest() != wheel["sha256"]:
                raise ValueError("Missing or changed tracked wheel: " + name)
    return functions


def checked_overlay_names(names, additions, old_paths):
    """Permit only the exact reviewed dependency roots and two lock files."""
    site = "tool/python/Lib/site-packages/"
    old_dirs = tuple(site + n + "/" for n in ("httpx", "httpx-0.28.1.dist-info",
                                               "rich", "rich-15.0.0.dist-info"))
    new_dirs = tuple(site + n + "/" for n in ("httpx", "httpx-0.29.0.dist-info",
                                               "rich", "rich-14.3.4.dist-info",
                                               "click", "click-8.5.1.dist-info"))
    locks = {"tool/python-packages.in.txt", "tool/python-packages.lock.txt"}
    manifest = "tool/httpx-cli-manifest.json"
    source = set(names)
    if (old_paths != {p for p in source if p.startswith(old_dirs)}
            or not old_paths or not locks <= source or not (locks | {manifest}) <= additions.keys()
            or any(p not in locks | {manifest} and not p.startswith(new_dirs) for p in additions)
            or (source & additions.keys()) - old_paths - locks
            or manifest in source):
        raise ValueError("Unexpected HTTPX overlay scope.")
    new = sorted((source - old_paths) | additions.keys())
    unique_windows_names(new)
    for name in new:
        safe_name(name)
    return new


def prepare_fixed_wheel_stage(root, source_names, commit, names, httpx, stage, wheel_dir=None):
    """Use exactly the production build overlay and its offline byte replay."""
    source_customer_names = set(names)
    stage.mkdir()
    acquisition = stage / "acquisition"
    acquisition.mkdir()
    # The CLI caller expects stdout to be exactly JSON. Keep fixed wheel
    # verification diagnostics in the release manifest, not native stderr.
    import contextlib
    import io
    verification = io.StringIO()
    with contextlib.redirect_stdout(verification):
        overlay, removed, changed = httpx["release_overlay"](
            root, source_names, commit, lambda *args: git(root, *args), acquisition, wheel_dir)
    # Reuse only the three already-verified wheel files for an offline
    # reconstruction. This does not create a second ZIP or download.
    offline = stage / "offline-wheels"
    offline.mkdir()
    for wheel in httpx["vendor_input_identity"]()["wheels"]:
        name = wheel["name"] + "-" + wheel["version"] + "-py3-none-any.whl"
        with (offline / name).open("xb") as stream:
            stream.write((acquisition / name).read_bytes())
    replay = stage / "offline-replay"
    replay.mkdir()
    with contextlib.redirect_stdout(verification):
        offline_result = httpx["release_overlay"](
            root, source_names, commit, lambda *args: git(root, *args), replay, offline)
    if offline_result != (overlay, removed, changed):
        raise ValueError("Offline wheel reconstruction differs from build input.")
    names = checked_overlay_names(names, overlay, removed)
    payload = stage / "payload"
    payload.mkdir()
    for name, data in sorted(overlay.items()):
        target = payload / name
        parent = payload
        for part in name.split("/")[:-1]:
            parent = parent / part
            try:
                ordinary(parent, directory=True)
            except FileNotFoundError:
                parent.mkdir()
            ordinary(parent, directory=True)
        with target.open("xb") as stream:
            stream.write(data)
        if package_file(payload, name).read_bytes() != data:
            raise ValueError("Derived wheel member changed: " + name)
    build_inputs = {"specification": httpx["vendor_input_identity"](),
                    "specification_sha256": hashlib.sha256(
                        package_file(root, HTTPX_BUILD_SPEC).read_bytes()).hexdigest(),
                    "offline_reconstruction": "identical-derived-bytes",
                    "source_customer_file_count": len(source_customer_names),
                    "removed_source_members": sorted(removed),
                    "changed_source_members": sorted(changed),
                    "verification": verification.getvalue().splitlines(),
                    "derived_members": {n: httpx["identity"](v) for n, v in sorted(overlay.items())}}
    return names, payload, overlay, removed, build_inputs


# Local-use assembly of an owner's hydrated checkout, NOT authorization to
# redistribute vendor products. Never take a personal home or a plugin cache
# as a release source. Four short, project-authored guides replace older copies.
OWNER_TAG = "v0.177.3-portable.1-rc.1"
OWNER_TAGS = {"r1": OWNER_TAG, "r2": "v0.180.0-portable.2-rc.1", "r3": "v0.180.0-portable.3-rc.0"}
OWNER_PROJECT = {
    f"home/skills/{name}/SKILL.md" for name in
    ("browser-debug", "course-assistant", "mumu-adb", "pdf-library", "portable-ssh", "windows-desktop")
} | {
    "home/skills/course-assistant/agents/openai.yaml",
    "home/skills/course-assistant/references/usage.md",
    "home/skills/pdf-library/scripts/pdf_library.py",
}
OWNER_MAP = {
    f"home/skills/{name}/SKILL.md": f"docs/package/skills/{name}/SKILL.md"
    for name in ("docx", "pdf", "pptx", "xlsx")
} | {"README.md": "docs/package/README.md", "SKILLS.md": "docs/package/sources.md"}
OWNER_TMP = "tool/python/Lib/site-packages/.lock"
VENDOR_LOCK = "tool/python/Lib/site-packages/setuptools/_vendor/.lock"


def owner_inputs(root, source_names, names):
    source = set(source_names)
    selected = {n for n in names if n.split("/")[0].casefold() != "home"
                and n not in {OWNER_TMP, "README.md"}}
    if (not OWNER_PROJECT.issubset(names) or not set(OWNER_MAP.values()) <= source
            or set(OWNER_MAP) & selected):
        raise ValueError("Missing or conflicting owner package sources.")
    if OWNER_TMP in source and package_file(root, OWNER_TMP).stat().st_size:
        raise ValueError("Unexpected nonempty tool lock.")
    result = sorted(selected | OWNER_PROJECT | OWNER_MAP.keys())
    unique_windows_names(result)
    require_ai_members(result)
    return result


def owner_inventory(files):
    # Bound the full input surface, including vendored dependencies and derived
    # wheel files. New files must receive an explicit review before inclusion.
    if {n for n in files if n.split("/")[0].casefold() == "home"} != (
            OWNER_PROJECT | {n for n in OWNER_MAP if n.startswith("home/")}):
        raise ValueError("Unexpected home file in owner package.")
    if ({n for n in files if n.casefold().endswith(".lock")} != {VENDOR_LOCK}
            or files[VENDOR_LOCK]["size"] != 0):
        raise ValueError("Unexpected lock in owner package.")
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


AGY_BACKUP = "tool/antigravity/backup.py"


def advance_backup_versions(data, old, new):
    """Permit exactly one new confirmed CLI version. Preserve all previous sources and format checks."""
    match = re.findall(rb'^VERSIONS = \{("[0-9.]+?"(?:, "[0-9.]+?")*)\}$', data, re.M)
    if len(match) != 1:
        raise ValueError("Unknown Google backup policy layout")
    versions = json.loads(b"[" + match[0] + b"]")
    if (old not in versions or new in versions or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", new)
            or len(set(versions)) != len(versions)
            or tuple(map(int, new.split("."))) <= tuple(map(int, old.split(".")))):
        raise ValueError("Review Google backup compatibility before changing the pin")
    line = b"VERSIONS = {" + match[0] + b"}"
    return data.replace(line, line[:-1] + b', "' + new.encode("ascii") + b'"}', 1)


# Only these as-shipped paths can differ in a stable-core candidate. Any
# browser, third-party tool, or other runtime difference requires a separate review.
CORE_CANDIDATE_MEMBERS = RUNTIME_FILES | {
    AGY_MEMBER, AGY_LOCK, "cores/codex/runtime-manifest.json",
    "run-codex.ps1", "env.ps1", "login-json.ps1", "README.md",
    "Version_History/常用模式专用包-env.ps1", "Version_History/YOLO mode专用包-env.ps1",
    "tool/licenses/codex/LICENSE", "tool/licenses/codex/NOTICE",
}


# One reviewed delta from the previous 8,726-member release. Both ends of
# every transition are pinned. Once promoted, only the new full lock applies.
SETTINGS_BASE = "c7598ce3010df8f65178953b538b32394de946c6034db3f550f9add2eb8c2ba0"
SETTINGS_DELTA = {
    "env.ps1": [
        {
            "size": 28443,
            "sha256": "64c87774f10c9600186fb9b6400b12d00d89ae5ebb069186bd4862034c88fe7a"
        },
        {
            "size": 29788,
            "sha256": "1e75fee57ef67de3e1e4f5798ebd63a79100965e9b5ede827093ea9f649840aa"
        }
    ],
    "run-codex.ps1": [
        {
            "size": 249910,
            "sha256": "6c365ab08d5457e03cbdd2240951676dd8e05160791d537dc0496812cfa3ffc2"
        },
        {
            "size": 246903,
            "sha256": "725be8fc1000dd3247a2f85e10cd527e32c4ebe1acc39b8619d76f3b1de73a90"
        }
    ],
    "tool/antigravity/menu.py": [
        {
            "size": 100976,
            "sha256": "d176db6d664b13915c62a1f5df755d4ae88ee4948e7e9cd0b94403ad3624c2e0"
        },
        {
            "size": 107243,
            "sha256": "0a90f588bb00496d1ff698edbbdf77fb0da28b60c7afdc6c09dc02808cdf5040"
        }
    ],
    "README.md": [
        {
            "size": 3605,
            "sha256": "05813b550251daa00b750668d391a2df1871b2a917cc8987cbf22c4997f0e403"
        },
        {
            "size": 4602,
            "sha256": "f96056231f75a52bd97b7cc8e5b8662b24194ea79a9e172f3541537472f145dd"
        }
    ],
    "Version_History/YOLO mode专用包-env.ps1": [
        {
            "size": 28440,
            "sha256": "d997f60eba4c66dac932d15f31b089992867d273b0b8b654f68c6b4293c7ddfb"
        },
        {
            "size": 29785,
            "sha256": "66d9709068b7fb3e796177b1a9c46f69607fab6c7bf946b5654d7de021327001"
        }
    ],
    "Version_History/常用模式专用包-env.ps1": [
        {
            "size": 28443,
            "sha256": "64c87774f10c9600186fb9b6400b12d00d89ae5ebb069186bd4862034c88fe7a"
        },
        {
            "size": 29788,
            "sha256": "1e75fee57ef67de3e1e4f5798ebd63a79100965e9b5ede827093ea9f649840aa"
        }
    ],
    "tool/antigravity-skills.py": [
        {
            "size": 16038,
            "sha256": "7355f158ba1d5e92666fefe981c77f0b1f200e9333f2c2c0f863dc4581703bf4"
        },
        {
            "size": 17793,
            "sha256": "a2e445fda145fa58fd43e0832b18d25050f5c130cb345d6aa42736e315e0c1ac"
        }
    ],
    "检查隔离.ps1": [
        {
            "size": 41922,
            "sha256": "9f1675ed15df2cf307475a5814733ba3771b97bfe649c98d6fb55196c820c55b"
        },
        {
            "size": 42308,
            "sha256": "b2e9103222bd923d3c976521de69241bb21f5352defee00a7fd8f63f62cacfef"
        }
    ],
    "login-json.ps1": [
        {
            "size": 155265,
            "sha256": "ce67f37bc9a760146217a1fe9fd3bc15eb2a4b26219bd14de2fe82cd298f153d"
        },
        {
            "size": 155638,
            "sha256": "ac1ba1bd018c9d47a133e7a81d19be63246432771eb3687a8e7669697619ced9"
        }
    ],
    "tool/automation/browser-bridge.js": [
        {
            "size": 23416,
            "sha256": "263898634f37f72aad33ecb09083491fd7df0a8492b343c9d5affd03f79265c9"
        },
        {
            "size": 23448,
            "sha256": "0684702bcef4f8f92b4a6f758decfcef73404d0822d8fe4b98c95b51d31552b0"
        }
    ],
    "tool/portable-reset.py": [
        {
            "size": 35386,
            "sha256": "bb160826897c07d462e24ee038c59a8931999a1ac19f34bf77d53e62ec0d4f9e"
        },
        {
            "size": 35781,
            "sha256": "d9331a8a02e704d1842cc1a5f379ae6c9a138f270f7a0414fa8d7daf27f99df1"
        }
    ],
    "tool/antigravity/backup.py": [
        {
            "size": 14095,
            "sha256": "5bd1d6270c8c843ab265f60c6501e8ca89863c29e59741946e8522c44b5ce82d"
        },
        {
            "size": 14997,
            "sha256": "9aba0e13bcff22e4d32db15ba17c5d027d468a78709a919e0ffcbe2ede21e967"
        }
    ],
    "config/antigravity.toml": [
        None,
        {
            "size": 703,
            "sha256": "4ffc714e367d8aebe85975a150f332bcd0568774e3ce0d7edf41f0f035629801"
        }
    ],
    "config/codex.toml": [
        None,
        {
            "size": 1439,
            "sha256": "0d94db1e9789e79b85b0f5df2a65099b37b907e60a882625b3e65ccc538aa79e"
        }
    ],
    "config/network.toml": [
        None,
        {
            "size": 314,
            "sha256": "7c39085f00d7c1036b0d470760afac743b920c6c2dc035ea0879346753fe0ccb"
        }
    ],
    "system/codex.ps1": [
        None,
        {
            "size": 5832,
            "sha256": "2c039d2433fe4c4ef435cd772e8d51bfb910a4cb47b30d1faf4c1b252db52b32"
        }
    ],
    "system/preferences.py": [
        None,
        {
            "size": 9306,
            "sha256": "2b8798bec4ec968f0578cb021e6e8757b9a58458832d5010e80b7c3d03365f25"
        }
    ],
    "system/public-web.js": [
        None,
        {
            "size": 11922,
            "sha256": "7c5453caeec4f56512e2f6705c2a0b96907c05607288197e751061729543bd18"
        }
    ],
    "检查隔离.bat": [
        {
            "size": 11123,
            "sha256": "a8e888c5234113d7b1b99ffa392fb5115c358000228d62efa56bedd92ac472e1"
        },
        {
            "size": 11681,
            "sha256": "cfa911aafe65c61d67fc6062460761cb06839c629f1540db31f972b08820a98f"
        }
    ]
}


# R3 final reviewed workspace/proxy/TLS fixes; preserve original owner baseline.
SETTINGS_DELTA.update({'run-codex.ps1': [{'sha256': '6c365ab08d5457e03cbdd2240951676dd8e05160791d537dc0496812cfa3ffc2',
                    'size': 249910},
                   {'sha256': '7034ee5b10b23a56c57cabd7a67737aec3cd08bfe8229b08ab77c1021cf20b26',
                    'size': 246911}],
 'system/codex.ps1': [None,
                      {'sha256': 'db8a24eb6bec835a37d2022395ff664a4da48a40aa7f03d3b4cfa93d3c16cccc',
                       'size': 7735}],
 'system/preferences.py': [None,
                           {'sha256': '45504552fad01117c51803b803cf75cde37d6e1f8f5d2024d1b86c1c6803ec56',
                            'size': 13996}],
 'tool/node/corepack.cmd': [{'sha256': 'b458f06acdf71aad01d63a216b36c3514e5337ba45bf9d615291840e82f8f549',
                             'size': 2380},
                            {'sha256': 'b21455d2dafd12921a402234ae0a4d9be15bc771a06bc7767750461d4b4dc906',
                             'size': 2417}],
 'tool/node/corepack.ps1': [{'sha256': 'ad9a24bc31c7edb1dd6b7d2ad33a4352fda4fd1fbfe27d4a2f5794f18228687a',
                             'size': 4592},
                            {'sha256': 'f8b1caf23de90d0124ba55e245c025cfa91ecdf820b3a44aff6d99440896a90c',
                             'size': 4623}],
 'tool/node/npm.cmd': [{'sha256': 'eceac72d40a939fbc23ec78bb2edc4870f80a7119e7b2529707804258ed7a964',
                        'size': 2365},
                       {'sha256': '8a5bc61e5a32c74dc826ebda6d5e0d4f53f5f7703e14795a51ceea8ee58042b2',
                        'size': 2402}],
 'tool/node/npm.ps1': [{'sha256': '3e735975389cb09ab8cdea1d58ea17bbba44d936db032f8bcf39b817331f607b',
                        'size': 4572},
                       {'sha256': 'f86171f19fa48f906f9bfe2952c660d8be463256e0a2a9604ee538522e846a4d',
                        'size': 4603}],
 'tool/node/npx.cmd': [{'sha256': '1bc25466557f06c3d9147d6da0c34ddaae6d19b3b208f98ebe299ddaac599e62',
                        'size': 2365},
                       {'sha256': '286922bd7acd3db515b7e290f14c9975ae2dd3871d83fe411417dd40347ef267',
                        'size': 2402}],
 'tool/node/npx.ps1': [{'sha256': '85395593b17ca820e953d5fbfa4cd0a5715750f07cd4896dc5f21271e856a987',
                        'size': 4572},
                       {'sha256': '255b233a3427fdd5358ff795d775cd6cd2a21e48d03f13765553f5d54a5477b6',
                        'size': 4603}],
 'tool/node/portable-npm.js': [{'sha256': '57f7b6a2393d384ed7053a953dd54fc19357e352a9cb9e5891a97c83dcb94c22',
                                'size': 17854},
                               {'sha256': '0a733dab9cb8892649d30be821a98ca1337fcd5778132af821948030284da31a',
                                'size': 17883}],
 'tool/portable-reset.py': [{'sha256': 'bb160826897c07d462e24ee038c59a8931999a1ac19f34bf77d53e62ec0d4f9e',
                             'size': 35386},
                            {'sha256': 'd7543189b565c382e3f0a29dfd3dcd782b2b79088af2dab0f2cac8b49753db4b',
                             'size': 38363}]})

# R3 final user-facing workspace/proxy contract.
SETTINGS_DELTA.update({
    "README.md": [
        {
            "sha256": "05813b550251daa00b750668d391a2df1871b2a917cc8987cbf22c4997f0e403",
            "size": 3605
        },
        {
            "sha256": "53d0215663535c304360a87c11aebcc50285e8aad7ce59be66c558e1c8f94596",
            "size": 4967
        }
    ]
})

# Reviewed user-facing documentation and persistent settings protection.
SETTINGS_DELTA.update({
    "SKILLS.md": [
        {
            "sha256": "21afd4f3ed8fa4d6b4b48f15a44ce67b916dedb2b46d33fb1f613c63f6ddf5f0",
            "size": 3665
        },
        {
            "sha256": "15efc73c160b7600e0aa44188a031143d16905822e8e2d229604ed282505b796",
            "size": 3680
        }
    ],
    "README.md": [
        {
            "sha256": "05813b550251daa00b750668d391a2df1871b2a917cc8987cbf22c4997f0e403",
            "size": 3605
        },
        {
            "sha256": "18c739beb23b159d869f10d010b1995948b25598f561b7260f236ae56598d0cd",
            "size": 5334
        }
    ],
    "tool/portable-reset.py": [
        {
            "sha256": "bb160826897c07d462e24ee038c59a8931999a1ac19f34bf77d53e62ec0d4f9e",
            "size": 35386
        },
        {
            "sha256": "8fd4c7c31952953810c173fb9fc15171685afcc8a9e9085e6e2cb2b6fae554ca",
            "size": 40527
        }
    ]
})

# R3_RUNTIME_ADOPTION_DELTA: byte reviewed, including unchanged LFS policy.
SETTINGS_DELTA.update({
  "tool/cli-versions.json": [
    {
      "sha256": "47fc12bde1cd337ba3bad1b1c9b05667edd7d0cbef6e94f553a379bde1263bb1",
      "size": 8806
    },
    {
      "sha256": "d47fff21aa2c53955eda7c7a58ca9b0f238d87ccbd36026fe28b6fefabce16a0",
      "size": 8854
    }
  ],
  "tool/node/CHANGELOG.md": [
    {
      "sha256": "67bc458865853d1de90c58758687f1d4f5cbc3c41ac4b483415d0d4ff8563713",
      "size": 56284
    },
    {
      "sha256": "cabc18792cb483013e3c3c1a05d05b7e910f2954d146e05be35dda3daaa42c69",
      "size": 56420
    }
  ],
  "tool/node/LICENSE": [
    {
      "sha256": "cbc91dba25c546898544155e1c0fce897f00e3f1df0afc795b8da891d38f92d9",
      "size": 159309
    },
    {
      "sha256": "3beb78cf1cf99561e707dca09955f16a08daa91fa38a4f13860dd04311f75042",
      "size": 159304
    }
  ],
  "tool/node/node.exe": [
    {
      "sha256": "14c768f33959dd5678c37be4d8c31784f6821dedd3b7fe49831858d6d1345623",
      "size": 99791176
    },
    {
      "sha256": "b1ace379282a421fdd144e7b4b6870bec23daba268f8919e3405b307d7c5500e",
      "size": 100523336
    }
  ],
  "tool/node/node_modules/corepack/CHANGELOG.md": [
    {
      "sha256": "848d6f0a5c321d8118422180319b2b83d227dc598231d10ab32dad541c128712",
      "size": 35940
    },
    {
      "sha256": "19da70ca7920fe2d7ebbb455087fbe3e499c8c492beed8796a70d5ea656ee0be",
      "size": 37435
    }
  ],
  "tool/node/node_modules/corepack/LICENSE.md": [
    {
      "sha256": "517d52969f11b2b587f2e5116069aea3887ff08251689a198a857a115f250dbf",
      "size": 1070
    },
    {
      "sha256": "30a7b8ba5c4483d97d6123f5634da2362d578fb81f42ed6e1dfbb84fb1cd8fe4",
      "size": 1063
    }
  ],
  "tool/node/node_modules/corepack/README.md": [
    {
      "sha256": "0397386c661d71585e7b1deb928bb9b776b9b993d98db0daac20d9f45272b704",
      "size": 15898
    },
    {
      "sha256": "bd7bd6a4d533842e648710fcab235a4241e52fb63b87b08cc936e0143c590c24",
      "size": 17779
    }
  ],
  "tool/node/node_modules/corepack/dist/corepack.js": [
    {
      "sha256": "4bd305443b25ccb4c11b0c3f9eefe65d755af39f3545bfec24af428a1f9451b5",
      "size": 177
    },
    {
      "sha256": "3655bc798f300951f2070fee411b337d626b0c3ae80c2d24c46ccac4595d4bf9",
      "size": 174
    }
  ],
  "tool/node/node_modules/corepack/dist/lib/corepack.cjs": [
    {
      "sha256": "1367b1eabd424ac4a54680c5722f5836c3590a0ec5e6cb5f233bc357b680ff3d",
      "size": 534238
    },
    {
      "sha256": "11ab05a823dc24f852d936dc9c0e2a7d5eba1b936d6cf289c7e3c538c05ea110",
      "size": 440120
    }
  ],
  "tool/node/node_modules/corepack/dist/npm.js": [
    {
      "sha256": "599ca9de4cfea85adc567bf62ab427d46cca48a6fb4ec62b75b75e46d9fdfb45",
      "size": 188
    },
    {
      "sha256": "5d9704326d1ddedc5e0724c440e9052a422e616a3c21633bc955ac4a53013c06",
      "size": 185
    }
  ],
  "tool/node/node_modules/corepack/dist/npx.js": [
    {
      "sha256": "6cf18508540b8b851958645ecc9171fbc162d623f7dd2778bb370c3e4d75dbdb",
      "size": 188
    },
    {
      "sha256": "74d56d596d3449b4d35508227bbd6f371aaa06999e53b261397d43e82655425e",
      "size": 185
    }
  ],
  "tool/node/node_modules/corepack/dist/pnpm.js": [
    {
      "sha256": "ab0e1ca4f3f3059571b8fc7a7efffe010b719644268eb3b3c6a2a36649b2fa9e",
      "size": 189
    },
    {
      "sha256": "7c2a67995976b5b592b611d8b236e3b0633bd654fb49aedd96c6eb7ce04c9cbb",
      "size": 186
    }
  ],
  "tool/node/node_modules/corepack/dist/pnpx.js": [
    {
      "sha256": "9eea7ab28d806a2492885e0521b6a70a2a87ffd648fac1a52265aea69a422b2e",
      "size": 189
    },
    {
      "sha256": "be8a28dbc76a5f76f50b336121237e451530b517d2bde9355c44e4d519ed7f28",
      "size": 186
    }
  ],
  "tool/node/node_modules/corepack/dist/yarn.js": [
    {
      "sha256": "a8f5b916db7870005f6bf2547b42a9b7655be7d2bbbd78ea177f5fbcc608fbcc",
      "size": 189
    },
    {
      "sha256": "9f6dcacd3a256eedf09e382b14c4fd6a9e62e8c8009e64116997621bbd6531dd",
      "size": 186
    }
  ],
  "tool/node/node_modules/corepack/dist/yarnpkg.js": [
    {
      "sha256": "13f1a08371743dd6ede3ef47fe4eb3cf150c84c46cb7e7f953747dc701a470a0",
      "size": 192
    },
    {
      "sha256": "69110596f81458d8d37524b5d70c63b7658e05c954244c5f7658719ca2b7a165",
      "size": 189
    }
  ],
  "tool/node/node_modules/corepack/package.json": [
    {
      "sha256": "b0c77f2717ede265e3b96dcde7b6d8e109a2471f40714c8213f03bf512717d68",
      "size": 2930
    },
    {
      "sha256": "75263c04afcfc2acecfab8baab4e03a11f6f396cff3e83fb375936123fb57dcd",
      "size": 2879
    }
  ],
  "tool/node/node_modules/corepack/shims/corepack.ps1": [
    {
      "sha256": "f5767e669a68bc4b413fc2e29851e35b69bfb8d85ac971ed637ffd718b4dd6c6",
      "size": 817
    },
    {
      "sha256": "42e8c72cd78b14e7cd45f682d0a6eb741d5b0b9e8288ce3f6d2c8b82880c60b7",
      "size": 789
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/corepack": [
    {
      "sha256": "dcef0a787c4654ac5c085fafa3a1e12d60d6f42e0d259c38378b61ef64295fa2",
      "size": 334
    },
    {
      "sha256": "65a34c84c3820cadd8bb3f4aed2a010d2a92c9a4f72f5ea83291f1f65820f0c8",
      "size": 322
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/corepack.ps1": [
    {
      "sha256": "0e574c2f8aa767929d09aa3bfeff1b7c2adb52bf11c4688a84a685dea9d38b37",
      "size": 893
    },
    {
      "sha256": "f9cbe52c92c62ca73ed82fcd2d59e16ff4bbdf9c214f7c2f3ab51c9c098a77fa",
      "size": 865
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/npm": [
    {
      "sha256": "7d0995f8d9f4a38e678581990f91639a994f2f6c408f8ce70c253b523247e6a0",
      "size": 324
    },
    {
      "sha256": "b805432c230b8c711f89aaaf8e9a0f52d3594a40e94f89b580217b0e3eed2bef",
      "size": 312
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/npm.ps1": [
    {
      "sha256": "7d5cf5817176d879ecc1be899df87f4336c6338340fff235bdfe3e2b06f89900",
      "size": 873
    },
    {
      "sha256": "528701fdbb70f298e54c839bf68a3831fdd582740f4fb1231d46da18e2c9fb3f",
      "size": 845
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/npx": [
    {
      "sha256": "7a137d2a6b230820d5cded874efd6ff9f33626c89b6009b8fe860ab4105544ac",
      "size": 324
    },
    {
      "sha256": "05f9721a4e7222958732c14195780cc888ba3bb3143723b2639dbd40f43fa51b",
      "size": 312
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/npx.ps1": [
    {
      "sha256": "46634de44ed20df02cf753511fb4fb9d6981294eacbc65ffac5b2249b8c829c4",
      "size": 873
    },
    {
      "sha256": "9b001ed22cbc0106d571895e2e7fdc7e030cecf182dab269e73cfdc321ce7466",
      "size": 845
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/pnpm": [
    {
      "sha256": "40ee14a59df032dea7e883c53859f5e22ef4c345a3210db8ccddeb90b5e3d081",
      "size": 326
    },
    {
      "sha256": "b2d81ac629b340fe2c7d5bc480ad9441e89a4b4d654fd45a50a4c8843ea47aa6",
      "size": 314
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/pnpm.ps1": [
    {
      "sha256": "01b054af83035c76551ecfc79084d37396f64b3d09093afefba664ed82268a99",
      "size": 877
    },
    {
      "sha256": "20f74dc3a724cae781e4297188028c4b4512c201add63868f9a9852135adf5f5",
      "size": 849
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/pnpx": [
    {
      "sha256": "3af5c30d96e1cb65b5f76ef764e1ec7dfc77ac1a50e7090dbaf5cb4696232e91",
      "size": 326
    },
    {
      "sha256": "52d0200d77b19c890e282562382851dd37e613d236456cef63310b874ba50abf",
      "size": 314
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/pnpx.ps1": [
    {
      "sha256": "cfb36db014ff235957c3c683da4fb5c433a74af543e0ee643241d913b9f305e4",
      "size": 877
    },
    {
      "sha256": "14b0ef6056a55bce9cfaec6454ce6a50141543eef5b7cd9feb832ac30c9ede29",
      "size": 849
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/yarn": [
    {
      "sha256": "80992f79123b7384c0b76cc3a5f3d8a91abe64ab8a1e632976846d5d4bc60f9d",
      "size": 326
    },
    {
      "sha256": "a8f21107b50fec83da4e6495b51f0dad16107d00214a52f305395bcda26e5731",
      "size": 314
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/yarn.ps1": [
    {
      "sha256": "0ad36833606a949e16232c24bc8be79ce952b14ce13a237cc128ba305546d54a",
      "size": 877
    },
    {
      "sha256": "7975e73914107ec48224be53e0a88317cc9595a71d637ef12a7c10ccd61ec53d",
      "size": 849
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/yarnpkg": [
    {
      "sha256": "7ab7608635adc66f1f1bd4eb14e7736ff16f08d2e158da5497b5a0786c23cf0d",
      "size": 332
    },
    {
      "sha256": "0b55e5de871fbaa75a270ed198268c4d9a9b9d86c847823e5ec8eafb51360b08",
      "size": 320
    }
  ],
  "tool/node/node_modules/corepack/shims/nodewin/yarnpkg.ps1": [
    {
      "sha256": "a07806fb214cf9d600589910b8a9a2392c38d9a3362d6dab82a79e200ae42051",
      "size": 889
    },
    {
      "sha256": "750624e85c009d6dcc314f9aceb967c407de2a7ef11c1f67560f8ef6e3091fa0",
      "size": 861
    }
  ],
  "tool/node/node_modules/corepack/shims/npm": [
    {
      "sha256": "ea3aee2dfe4597b57bfb82f0e9b49f7c2cf52fab95a53effef61893dc30a840c",
      "size": 286
    },
    {
      "sha256": "14e8c15fb4da999e0a407f12be3c232b21920c8816c432631e256d2d781c64a0",
      "size": 274
    }
  ],
  "tool/node/node_modules/corepack/shims/npm.ps1": [
    {
      "sha256": "1cbd3bf6b69eef9a3178b91958fc2302d9a9419ed3fc1b56db348e1189fb35c6",
      "size": 797
    },
    {
      "sha256": "d559b49acafd99e65bf27c987fb91245156c7497ba873ba03e6c39214d3cec22",
      "size": 769
    }
  ],
  "tool/node/node_modules/corepack/shims/npx": [
    {
      "sha256": "f8867508d854fe2c54fc6c4ea3ffadd566e4b6c10eefaccafd6ca46e3a2e1d68",
      "size": 286
    },
    {
      "sha256": "807b9b9f523b4b91aaf59925e7bcd26b4507b3c8582623d6eb27b996f7d9b349",
      "size": 274
    }
  ],
  "tool/node/node_modules/corepack/shims/npx.ps1": [
    {
      "sha256": "6a051206ca2f1b098c9145419722bc98e9b06d3a0b8d831eb0973c3288a4104b",
      "size": 797
    },
    {
      "sha256": "4d3b80abc3f7573231ed1fd388b4dc2a343ca2ea8723ffda12f940ec0216d316",
      "size": 769
    }
  ],
  "tool/node/node_modules/corepack/shims/pnpm": [
    {
      "sha256": "e8613ffea821edc3e7e327b5f619af3557b4bd030d1312ec303ba8bfd730a0de",
      "size": 288
    },
    {
      "sha256": "61086ca5dbabc2a49451e282f61954f9c844b6f5631d9246653410f07fe62b03",
      "size": 276
    }
  ],
  "tool/node/node_modules/corepack/shims/pnpm.ps1": [
    {
      "sha256": "8f6b6ef581f5f977602c5baa1f2a915c9c87745e0abb23e828c03ce12b4ecd26",
      "size": 801
    },
    {
      "sha256": "265560053661f4247b1dd8c012ffce9adf6ef6b5038662d3c7162cf15736f204",
      "size": 773
    }
  ],
  "tool/node/node_modules/corepack/shims/pnpx": [
    {
      "sha256": "e8f929a8ef099ac88ff53f6694950d60a2908b8012ca93a225461c616abe950d",
      "size": 288
    },
    {
      "sha256": "10c398eda2e7a2634f74dc6088ac9f2495d4861317f20611374d5412492ddf32",
      "size": 276
    }
  ],
  "tool/node/node_modules/corepack/shims/pnpx.ps1": [
    {
      "sha256": "7297b748ccd8e83c56f2586c626491d120a14d1ff53a92b7a430258d6660793e",
      "size": 801
    },
    {
      "sha256": "fca1f4de4776dd73200173db0c2b10e289bfbfdd7694070a2d1fa55abed6f2c9",
      "size": 773
    }
  ],
  "tool/node/node_modules/corepack/shims/yarn": [
    {
      "sha256": "40f49a6d757ef5e470484610e7c205784b42f4ccf29dfe0c855479fd5ffcfc95",
      "size": 288
    },
    {
      "sha256": "3df00c03dfa6070b135d138a3a16e092e9c53b0e3b4727929947cbfa1670dc26",
      "size": 276
    }
  ],
  "tool/node/node_modules/corepack/shims/yarn.ps1": [
    {
      "sha256": "bae272edd5c4378514fd0394b5f8f244fb26731b8319d22925b12da422124100",
      "size": 801
    },
    {
      "sha256": "92de62489a3714c5f11d9334cbc6f53ac2642d0ccb15ab67b792e296825c6b3b",
      "size": 773
    }
  ],
  "tool/node/node_modules/corepack/shims/yarnpkg": [
    {
      "sha256": "e4952600dc0ee4905588a7c1351d7d240185ca80d4757036eb40cf539e1be978",
      "size": 294
    },
    {
      "sha256": "58732b063df0c3e5636f18628efd287a2ff58594e634dfc17820897b274b3a96",
      "size": 282
    }
  ],
  "tool/node/node_modules/corepack/shims/yarnpkg.ps1": [
    {
      "sha256": "ce1924af4acc79317da0dc382b9d72e68f1198700bd7f7110d33ab8ddb2e3d77",
      "size": 813
    },
    {
      "sha256": "8cc95cc1ef59c81254db932455ab8334e87deca411df67ef5a6f925023717518",
      "size": 785
    }
  ],
  "tool/python/_asyncio.pyd": [
    {
      "sha256": "c833cfdab82da58163acdada02cdb2b92d42bc543e1b5519dbcbe4d3805a98fc",
      "size": 79072
    },
    {
      "sha256": "e0769db6f2f5aa2cdad8d2e92cfa98cbd9b69699f6b523f5073c736c73663be7",
      "size": 79584
    }
  ],
  "tool/python/_bz2.pyd": [
    {
      "sha256": "9590a3f4b7c0801cd379341d40bb89b5dc9a4e232c9498b6f3bc6b5e99d4ae7f",
      "size": 87776
    },
    {
      "sha256": "6a85fcb38e8085ea0d11c43b2507bdbb2b493ce869b6ce0cddb1c027790b8e62",
      "size": 88288
    }
  ],
  "tool/python/_ctypes.pyd": [
    {
      "sha256": "adf71d85781a2fe937fcc44c0961498e2cf30849f9863ff7b5f7510817cea952",
      "size": 143072
    },
    {
      "sha256": "3e934dd40386d47440609a03dc5c6562b237641a3b88ed14ea7fde38148f62e6",
      "size": 143584
    }
  ],
  "tool/python/_decimal.pyd": [
    {
      "sha256": "9605f332fb52636d77a3125abc7e42ba22b3838dcf136d81f37fe5875cbd62d6",
      "size": 290016
    },
    {
      "sha256": "f1afa71cd986fa8c2fa0baf9c06d9c2aa706c441c0b15bc7916d9be37d3646d3",
      "size": 290528
    }
  ],
  "tool/python/_elementtree.pyd": [
    {
      "sha256": "77707cb19dc91eb634d70f31b21022ee4c6ea5ce834c6952bc56ba00c6fd644d",
      "size": 138976
    },
    {
      "sha256": "1de03f0426c753ff3f67ab2ceba79b0c26f5570e3cf9c9c3065b66ff9539552f",
      "size": 146144
    }
  ],
  "tool/python/_hashlib.pyd": [
    {
      "sha256": "9052a85ac9947afbbdfdd62b0cad7501b668e6107832cefaa4b76377d710dae0",
      "size": 68832
    },
    {
      "sha256": "d6c1a2850a0c82244213342c4a033428a2ce81c77c295635b6f244d95671e5b3",
      "size": 68832
    }
  ],
  "tool/python/_lzma.pyd": [
    {
      "sha256": "9ff9f63ad79f161722106e029b4c3afc6494848fd73f9bcc2ed5434a15c71bde",
      "size": 160992
    },
    {
      "sha256": "805b2ed6207e859d848aa5e2e5cf555aefdbebef4a4b914738b2d881abbba078",
      "size": 160480
    }
  ],
  "tool/python/_multiprocessing.pyd": [
    {
      "sha256": "7606f4044ffc923eac208f5bc5acb1dea14fe8edf2efe08a63e11177f4c7a016",
      "size": 38624
    },
    {
      "sha256": "fc2e984d22fdd1f988046a539b5b96fb633d007a60b9192e487b472aa6e846bb",
      "size": 38624
    }
  ],
  "tool/python/_overlapped.pyd": [
    {
      "sha256": "8f35ff35e76a2308ce0a50200fb01b55569f30952098239f7e000f3da1393a61",
      "size": 58080
    },
    {
      "sha256": "e6b106707d0745fa860d29371483ce97122af3fe4d3a88234e640c1c5a3132ab",
      "size": 58080
    }
  ],
  "tool/python/_queue.pyd": [
    {
      "sha256": "51a3d8e40b061db4fc77f9a3b18e6c2f912c4edf467e46c95ac325d35f2be4df",
      "size": 36576
    },
    {
      "sha256": "e2771e7aaa765480b4be7cff81d96c8ce743c11006b89ade05f2f7036065db5c",
      "size": 36576
    }
  ],
  "tool/python/_remote_debugging.pyd": [
    {
      "sha256": "d4351e7236bd94e0a3242fdb6f26b914b9629b567ab63ec5f2a3661bcc1b7041",
      "size": 105184
    },
    {
      "sha256": "acaa1edd7c324873735e456bebb05d7933acebb0d3414f5c7546e26e3d58acb5",
      "size": 104672
    }
  ],
  "tool/python/_socket.pyd": [
    {
      "sha256": "11f2ace2a37e59bf0f2fcfcc2523307408fa2e7f0aec561bc7531a8db130a83c",
      "size": 87776
    },
    {
      "sha256": "6a0c05b2d54cf20ebe5acc0975cd485af88a681f88b83acaa8006b1e12794589",
      "size": 88288
    }
  ],
  "tool/python/_sqlite3.pyd": [
    {
      "sha256": "33e91d0de7924180012c86efb17611ec589b93f90b321ed9ec3c2f4c99fae5be",
      "size": 133344
    },
    {
      "sha256": "4d2afe883ed1903443dcf84d2284c101ab43d11f66ffb834e06450035a0585ad",
      "size": 133344
    }
  ],
  "tool/python/_ssl.pyd": [
    {
      "sha256": "56fdbe70896e4b3c6d4e8897fad1d011129354172566832371289edca0d85a21",
      "size": 193248
    },
    {
      "sha256": "0c60e5bed939f140a2e121cbb06fe4ee2e5cd02ae1e0ade26ea644059f9326ce",
      "size": 193248
    }
  ],
  "tool/python/_uuid.pyd": [
    {
      "sha256": "ad949327a9730feefc7f2c14db9b1b43f4351df1aad3688dc1e68e4a23f7e81c",
      "size": 28384
    },
    {
      "sha256": "6b9cbe06acffb155224e5f5c0dd02cc1761784ecbe3dcbd2cd1fb9bb95875352",
      "size": 28384
    }
  ],
  "tool/python/_wmi.pyd": [
    {
      "sha256": "c8f6705d2da1be12b10050a1311b7c865fd79f11404cfad1a70b3f8962051056",
      "size": 40160
    },
    {
      "sha256": "6a9bd388eac7bca294c2f4518fd818e1c99977d2969f7a62e564a78b04525b2f",
      "size": 40160
    }
  ],
  "tool/python/_zoneinfo.pyd": [
    {
      "sha256": "cbc875a462df36415e17c1ef182e50b541697e4d5ef9199c38737888de4317ad",
      "size": 51936
    },
    {
      "sha256": "c34e122879b42f3b6aa3bce31b2b22241379d746e72372bc874aba3dd5d78353",
      "size": 51936
    }
  ],
  "tool/python/_zstd.pyd": [
    {
      "sha256": "7a7b50c580428daf3d43c87b121988d2e8c7af9533fa2195f1aef8652fc2c489",
      "size": 503520
    },
    {
      "sha256": "4350b3d141131c0359e431a293f5b313ba7bad0374425d1a53e0bc34b2b22e31",
      "size": 503008
    }
  ],
  "tool/python/libcrypto-3.dll": [
    {
      "sha256": "75495fe0e079ab00d49be740d3c710a0b94e3f74f9648cb7cc9f768fc7f52319",
      "size": 6021880
    },
    {
      "sha256": "2e9c9fc7863e9eeb8bc5a75b6e149425fe89e55bd6215928daeedba495baa01a",
      "size": 6060280
    }
  ],
  "tool/python/libssl-3.dll": [
    {
      "sha256": "8957182a9c385bfd9f3f790921de2ddc614cf91f99edbed4e9e5446a46504e32",
      "size": 1308920
    },
    {
      "sha256": "bb341d208efc9bd568ee39200c7fe590057a4ffc08f1553978e11cd740e0caa9",
      "size": 1323768
    }
  ],
  "tool/python/libtommath.dll": [
    {
      "sha256": "b1834c6e5a2789cff054bafe96d6c96db18b3a9d72c4df88711ef9c7c8bc45d9",
      "size": 95456
    },
    {
      "sha256": "ae752c3ee3c36c5d9c299c45fca44ab1250130d6aa7908f9544a6d735c05270f",
      "size": 95456
    }
  ],
  "tool/python/pyexpat.pyd": [
    {
      "sha256": "87b0f7401749bd19bddf8872c17965a99142928fdefab0b513ded9c116f3da6b",
      "size": 202464
    },
    {
      "sha256": "9f8236e40300835922004375e1994400903d706021c67d0630822d02641542a2",
      "size": 213216
    }
  ],
  "tool/python/python.cat": [
    {
      "sha256": "1621ec5a5ade1c57d38c1a0ef26535c878fcbfd260205e8335177a35d31d13b2",
      "size": 602294
    },
    {
      "sha256": "ef1abe6d66712ee12ea47a39758fe0a788cb1ce5219a35efa843f593e6fb1d57",
      "size": 609247
    }
  ],
  "tool/python/python.exe": [
    {
      "sha256": "d718435b892db4ad5b547d12fec61be7baa7faf7a58d857ea58053be24c7a000",
      "size": 106208
    },
    {
      "sha256": "fc50e7da042c5afdf66de615ddeb8aeea12bbfe098edd81b82340dbd9d8d0da6",
      "size": 106208
    }
  ],
  "tool/python/python3.dll": [
    {
      "sha256": "7bb0a7df2d5cb829319dd8d122039843e2a762361bb5a61bb5d24ca34f4040b5",
      "size": 73952
    },
    {
      "sha256": "8077ff03aeee45e0c74e27be7444d5daab05912072446cd6a574fc7b95d81243",
      "size": 73952
    }
  ],
  "tool/python/python314.dll": [
    {
      "sha256": "d8a06cc6ca3348925ea29e343e1c5c5895fe0bb433ff913e1cee44caf358aa6a",
      "size": 6816992
    },
    {
      "sha256": "b197419fe856549a3615d2040de386aca089b8c4a76905079dd2fed2bad528b4",
      "size": 6824160
    }
  ],
  "tool/python/python314.zip": [
    {
      "sha256": "4e97b321fe7f470c5a2cda0414f2b9caa896835edadf03eef251a0ebc3c24cc3",
      "size": 4158438
    },
    {
      "sha256": "d0290f279047beb72b5fa10df41d20c7ea375bf0028bdd19454def713f9a2fd9",
      "size": 4167228
    }
  ],
  "tool/python/pythonw.exe": [
    {
      "sha256": "36392dade900489423a15686340bf5f95a64d661d9322bb4c0e0f1d4e6a84cb7",
      "size": 104672
    },
    {
      "sha256": "ded23cc34eed29089e009f385faa0e94eb85d3a46d19a909a48679807cf0b73f",
      "size": 104672
    }
  ],
  "tool/python/select.pyd": [
    {
      "sha256": "0da869c017fd3231cfc1c1e4c4bef1bb7bf5cba38236e6d7bf1630c3507c5a1d",
      "size": 33504
    },
    {
      "sha256": "aa93f8e8ba90cddf92d27e5462794f4ee36e0b30b112167267492c08cb49d9af",
      "size": 33504
    }
  ],
  "tool/python/sqlite3.dll": [
    {
      "sha256": "679cac0aa7dc1f9ba3c188565884c29a954b64f8bfbcc3b0e2163ee05b492b45",
      "size": 1584864
    },
    {
      "sha256": "c39b0d6e555064a36fe84a1584c770fd06aca67b754bf37747a20b2df26f602e",
      "size": 1584864
    }
  ],
  "tool/python/unicodedata.pyd": [
    {
      "sha256": "4c4e9f9e71e299a7e0093830e79f955f2b12b4eb0a6bb45003d42256b6e5985d",
      "size": 758496
    },
    {
      "sha256": "c7c354a1543d76580816ecac6b078b282ab3146c7370ea8d58b274098b33a761",
      "size": 758496
    }
  ],
  "tool/python/winsound.pyd": [
    {
      "sha256": "df409ab34d986e3379b55a42f88e3879f903be7dc952cf8c066f704b69511723",
      "size": 32992
    },
    {
      "sha256": "64742b2f1dd0d1fb1451ba291d20efd11a2ea66b86f1685e7d2bc630fdc76066",
      "size": 32992
    }
  ]
})

# R3 final review: actual Corepack/Node startup proxy transport.
SETTINGS_DELTA.update({
  "tool/node/portable-npm.js": [
    {
      "sha256": "57f7b6a2393d384ed7053a953dd54fc19357e352a9cb9e5891a97c83dcb94c22",
      "size": 17854
    },
    {
      "sha256": "aa7ac957860c96a8b209413db3d16aff487ab688ec54968cc1690581b932c0eb",
      "size": 20374
    }
  ],
  "tool/node/corepack.cmd": [
    {
      "sha256": "b458f06acdf71aad01d63a216b36c3514e5337ba45bf9d615291840e82f8f549",
      "size": 2380
    },
    {
      "sha256": "3269b6c5fc74d92361882e80d76934070dd26c47dc04985dee9983f6fd25be51",
      "size": 2444
    }
  ],
  "tool/node/corepack.ps1": [
    {
      "sha256": "ad9a24bc31c7edb1dd6b7d2ad33a4352fda4fd1fbfe27d4a2f5794f18228687a",
      "size": 4592
    },
    {
      "sha256": "ef5c3b2981a7f10dbc36e510e4c152af777b6147efde6fe95239279f7c47de01",
      "size": 4644
    }
  ],
  "tool/node/npm.cmd": [
    {
      "sha256": "eceac72d40a939fbc23ec78bb2edc4870f80a7119e7b2529707804258ed7a964",
      "size": 2365
    },
    {
      "sha256": "b6bce8b6ea2b3d095533d63e398cca299df1b1fbed0bc303957c9dc38c9489b8",
      "size": 2429
    }
  ],
  "tool/node/npm.ps1": [
    {
      "sha256": "3e735975389cb09ab8cdea1d58ea17bbba44d936db032f8bcf39b817331f607b",
      "size": 4572
    },
    {
      "sha256": "6b478b4b88acad1c11fc2c5ae9a765dc3243bb9816a76c915c6dddfcc0325fb8",
      "size": 4624
    }
  ],
  "tool/node/npx.cmd": [
    {
      "sha256": "1bc25466557f06c3d9147d6da0c34ddaae6d19b3b208f98ebe299ddaac599e62",
      "size": 2365
    },
    {
      "sha256": "a01213cd7957eee07442dc5ce515071bd60854f2c938260731e737ccfe17bff5",
      "size": 2429
    }
  ],
  "tool/node/npx.ps1": [
    {
      "sha256": "85395593b17ca820e953d5fbfa4cd0a5715750f07cd4896dc5f21271e856a987",
      "size": 4572
    },
    {
      "sha256": "8ef033c919d3cba61e20cf9904f34180c003a745de2ed8b4b10c27d87af6b90e",
      "size": 4624
    }
  ]
})

def reviewed_settings_baseline(files, approved):
    if approved != SETTINGS_BASE:
        return files
    prior = files.copy()
    for name, (previous, expected) in SETTINGS_DELTA.items():
        if files.get(name) != expected:
            raise ValueError("Unreviewed portable settings change: " + name)
        if previous is None:
            del prior[name]
        else:
            prior[name] = previous
    return prior


def candidate_baseline_inventory(root, files, base, current):
    """Recover the prior approved map from the candidate map and precise Git blobs.

    Only the read-only developer lane calls this. All other package bytes are
    bound to the prior approved SHA, including derived dependencies.
    """
    if (not re.fullmatch(r"[0-9a-f]{40}", base)
            or git(root, "rev-parse", "HEAD^").decode().strip() != base):
        raise ValueError("Candidate requires its exact reviewed parent.")
    old_pin = git(root, "cat-file", "blob", base + ":ci/ai-release/inventory.sha256")
    if old_pin != package_file(root, "ci/ai-release/inventory.sha256").read_bytes():
        raise ValueError("A candidate cannot approve its own package lock.")
    raw = git(root, "diff", "--no-renames", "--name-status", "-z", base, current).split(b"\0")
    if len(raw) < 3 or len(raw) % 2 != 1 or raw[-1] != b"" or any(raw[i] != b"M" for i in range(0, len(raw)-1, 2)):
        raise ValueError("Candidate must modify existing tracked files, never add or remove them.")
    touched = {raw[i].decode("utf-8") for i in range(1, len(raw), 2)}
    if CHERRY_LEGACY in touched or CLEANER in touched:
        raise ValueError("Candidate cannot change the pinned Cherry file or cleaner source.")
    if not ({AGY_MEMBER, "cores/codex/codex.exe"} & touched):
        if touched != {"tool/package-release.py"} or old_pin.strip() != SETTINGS_BASE.encode():
            raise ValueError("Candidate does not change a core.")
        before = git(root, "cat-file", "blob", base + ":tool/package-release.py")
        after = git(root, "cat-file", "blob", current + ":tool/package-release.py")
        expected = before.replace(b"-portable.3-rc.0" + bytes([34]), b"-portable.3-rc.1" + bytes([34]), 1)
        if expected == before or expected != after:
            raise ValueError("Adapter-only candidate must only advance the R3 tag")
    baseline = files.copy()
    for name in baseline:
        path = OWNER_MAP.get(name, name)
        if path not in touched:
            continue
        if name == AGY_BACKUP:
            old_pin = json.loads(git(root, "cat-file", "blob", base + ":" + AGY_LOCK))
            previous = git(root, "cat-file", "blob", base + ":" + AGY_BACKUP)
            expected = advance_backup_versions(previous, old_pin["version"], AGY_PIN["version"])
            if git(root, "cat-file", "blob", current + ":" + AGY_BACKUP) != expected:
                raise ValueError("Google backup code changed beyond the version entry")
        elif name not in CORE_CANDIDATE_MEMBERS:
            raise ValueError("Unreviewed candidate runtime member: " + name)
        data = git(root, "cat-file", "blob", base + ":" + path)
        if data.startswith(LFS_HEADER):
            pointer = re.fullmatch(
                rb"version https://git-lfs\.github\.com/spec/v1\noid sha256:([a-f0-9]{64})\nsize ([0-9]+)\n", data)
            if not pointer:
                raise ValueError("Unrecognized baseline core pointer: " + name)
            baseline[name] = {"size": int(pointer[2]), "sha256": pointer[1].decode("ascii")}
        else:
            baseline[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    return baseline


def verify_owner(root, files, *, candidate_base=None):
    approved = package_file(root, "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
    # Only Cherry is maintained separately. Bind it to the exact checked-out
    # commit, not a working copy, moving ref, download or manually supplied hash.
    if not {CHERRY_LEGACY, CLEANER} <= files.keys():
        raise ValueError("Missing reset or Cherry member.")
    sha = git(root, "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or os.environ.get("GITHUB_SHA", sha) != sha:
        raise ValueError("Unexpected release source revision.")

    def identify(data):
        return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    template = git(root, "cat-file", "blob", sha + ":" + CLEANER)
    reviewed = {**files, CLEANER: identify(template), CHERRY_LEGACY: {"git_blob": "HEAD:" + CHERRY_LEGACY}}
    baseline = (reviewed if candidate_base is None else
                candidate_baseline_inventory(root, reviewed, candidate_base, sha))
    baseline = reviewed_settings_baseline(baseline, approved)
    if owner_inventory(baseline) != approved:
        raise ValueError("Local package inventory is not the exact reviewed revision.")
    cherry = git(root, "cat-file", "blob", sha + ":" + CHERRY_LEGACY)
    if files[CHERRY_LEGACY] != identify(cherry):
        raise ValueError("Cherry differs from the release commit.")

    # Reconstruct the generated PS1 independently of ZIP bytes, including
    # the complete inventory and all embedded factory restore files.
    def read(name):
        if name == CLEANER:
            return template
        if name == CHERRY_LEGACY:
            return cherry
        return package_file(root, OWNER_MAP.get(name, name)).read_bytes()

    expected = render_cleaner({n: v for n, v in files.items() if n != CLEANER}, read)
    if files[CLEANER] != identify(expected):
        raise ValueError("Generated reset script differs from the release commit.")
    return owner_inventory(files)  # Receipt covers real bytes, not the policy pin.


def render_cleaner(files, read):
    """Pin the actual ZIP members in the cleaner, not a mutable runtime manifest."""
    import base64

    template = read("清理缓存.ps1").decode("utf-8-sig")
    payload = {}
    bootstrap = []
    seen = set()
    for name, entry in sorted(files.items()):
        key = name.casefold()
        if (not name or key in seen or key == "清理缓存.ps1"
                or re.search(r'[<>:"\\|?*\x00-\x1f\x7f]', name)
                or any(not part or part.endswith((" ", ".")) or
                       re.fullmatch(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", part, re.I)
                       for part in name.split("/"))
                or type(entry["size"]) is not int or entry["size"] < 0
                or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
            raise ValueError("Invalid cleanup inventory member")
        seen.add(key)
        record = [entry["size"], entry["sha256"]]
        if (name.startswith("home/skills/") or name in
                ("Version_History/AI_API_Get_Models_Cherry_Rules.bat", "README.md", "SKILLS.md",
                 "config/codex.toml", "config/antigravity.toml", "config/network.toml")):
            data = read(name)
            if len(data) != record[0] or hashlib.sha256(data).hexdigest() != record[1]:
                raise ValueError("Factory restore content mismatch: " + name)
            record.append(base64.b64encode(data).decode("ascii"))
        if (key in (RESET_TOOL, "tool/python/lib/site-packages/distutils-precedence.pth")
                or key.startswith("tool/python/") and key.count("/") == 2):
            bootstrap.append("    '" + name.replace("'", "''") + "' = '" + record[1] + "'")
        payload[name] = record
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(raw).hexdigest()),
                          ("# @@BOOTSTRAP@@", "\n".join(bootstrap)),
                          ("@@FACTORY_DATA@@", base64.b64encode(raw).decode("ascii"))):
        if template.count(marker) != 1:
            raise ValueError("Missing or duplicate cleaner template marker")
        template = template.replace(marker, value)
    return template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")


def build_release(root: Path, version: str, wheel_dir: Path | None = None, *,
                  ai_development: bool = False, owner_only: bool = False,
                  owner_candidate_base: str | None = None) -> dict:
    # Validate every tracked input, including excluded development files, before
    # filtering. Exclusion must not hide linked paths, private state or LFS stubs.
    commit, timestamp, source_names = clean_checkout(root)
    owner_tag = None
    if owner_candidate_base is not None and not owner_only:
        raise ValueError("Candidate verification requires the private owner package layout.")
    if owner_only:
        if not ai_development or version not in OWNER_TAGS:
            raise ValueError("An explicitly supported owner RC revision is required.")
        owner_tag = OWNER_TAGS[version]
    # An owner RC increments the distribution revision, not the pinned
    # underlying runtime, payload policy, or non-owner development profile.
    runtime_version = AI_REVISION if owner_tag is not None else version
    names, excluded, ocr_identity, manifest, browser, version = release_inputs(
        root, source_names, runtime_version, ai_development)
    remap = {}
    if owner_only:
        if not ai_development or "ci/ai-release/inventory.sha256" not in source_names:
            raise ValueError("Owner package requires reviewed unified inputs.")
        names = owner_inputs(root, source_names, names)
        remap = OWNER_MAP
        used = {remap.get(n, n) for n in names} | {AGY_MEMBER}
        excluded = {n: "Not an owner runtime input" for n in source_names if n not in used}
    if ai_development:
        google = root / AGY_MEMBER
    source_customer_names = set(names)
    httpx = httpx_build_helper(root, source_names, commit)
    if wheel_dir is not None:
        if httpx is None:
            raise ValueError("No fixed-wheel build specification in this source.")
        wheel_dir = Path(os.path.abspath(wheel_dir))
        if not wheel_dir.is_relative_to(root / "tmp") or wheel_dir == root / "tmp":
            raise ValueError("Offline wheels must be in a dedicated package tmp directory.")
        check_root(wheel_dir)
    elif ai_development and httpx is not None:
        wheel_dir = root / ".github/build-inputs/httpx"
    scratch = root / "tmp"
    try:
        ordinary(scratch, directory=True)
    except FileNotFoundError:
        scratch.mkdir()
    output = Path(tempfile.mkdtemp(prefix="release-", dir=scratch))
    try:
        product = "AI-Portable" if ai_development else "Codex-Portable"
        prefix = AI_PREFIX if ai_development else "Codex/"
        stem = f"{product}-{owner_tag or version}-windows-x64"
        if owner_candidate_base is not None:
            stem = f"{product}-candidate-codex-{manifest['version']}-agy-{AGY_PIN['version']}-windows-x64"
        archive = output / (stem + ".zip")
        files = {}
        overlay = {}
        removed = set()
        build_inputs = None
        stage = output / "fixed-wheel-stage"
        if httpx is not None:
            names, payload, overlay, removed, build_inputs = prepare_fixed_wheel_stage(
                root, source_names, commit, names, httpx, stage, wheel_dir)
        if ai_development:
            names = sorted([*names, AGY_MEMBER])
            source_customer_names.add(AGY_MEMBER)
            unique_windows_names(names)
        stamp = time.gmtime(max(315532800, min(timestamp, 4354819199)))[:6]
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zipped:
            for name in names:
                if ai_development and name == CLEANER:
                    continue  # Render from the exact archive inventory after all other writes.
                path = google if ai_development and name == AGY_MEMBER else package_file(
                    payload if name in overlay else root, remap.get(name, name))
                before = ordinary(path)
                digest = hashlib.sha256()
                info = zipfile.ZipInfo(prefix + name, date_time=stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                with path.open("rb") as source:
                    first = source.read(CHUNK)
                    if first.startswith(LFS_HEADER):
                        raise ValueError("Unhydrated Git LFS pointer: " + name)
                    with zipped.open(info, "w", force_zip64=True) as destination:
                        block = first
                        while block:
                            destination.write(block)
                            digest.update(block)
                            block = source.read(CHUNK)
                after = ordinary(path)
                if (before.st_ino, before.st_size, before.st_mtime_ns) != (
                        after.st_ino, after.st_size, after.st_mtime_ns):
                    raise ValueError("Source file changed while packaging: " + name)
                files[name] = {"size": before.st_size, "sha256": digest.hexdigest()}
            if ai_development:
                # Never use a personal checkout, live package or an unverified
                # path as a reset source. The cleaner itself is not self-hashed.
                def read_clean_file(name):
                    if name == CLEANER:
                        return package_file(root, name).read_bytes()
                    if name not in files:
                        raise ValueError("Not a shipped reset source: " + name)
                    return zipped.read(prefix + name)

                data = render_cleaner(files, read_clean_file)
                info = zipfile.ZipInfo(prefix + CLEANER, date_time=stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                zipped.writestr(info, data, compresslevel=6)
                files[CLEANER] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        if clean_checkout(root)[0] != commit:
            raise ValueError("Source checkout changed while packaging.")
        verify_zip(archive, files, codex_version=manifest["version"], ai_development=ai_development)
        if build_inputs is not None:
            if set(files) != (source_customer_names - removed) | overlay.keys():
                raise ValueError("ZIP member accounting differs from approved overlay.")
            if any(files[n] != record for n, record in build_inputs["derived_members"].items()):
                raise ValueError("ZIP wheel overlay identity differs from staging.")
            shutil.rmtree(stage)
        metadata = {
            "format": 1, "source_commit": commit, "release_version": version,
            "package_kind": "development" if ai_development else "customer", "source_file_count": len(source_names),
            "excluded_file_count": len(excluded), "excluded_files": excluded,
            "codex_version": manifest["version"],
            "browser_version": browser["browserVersion"], "browser_revision": browser["revision"],
            "browser_archive_sha256": browser["archive"]["sha256"],
            "target": manifest["target"], "archive": archive.name, "file_count": len(files),
            "uncompressed_bytes": sum(record["size"] for record in files.values()),
            "files": files,
            "course_ocr": ocr_identity,
        }
        if ai_development:
            metadata["product"] = "AI Portable"
            metadata["google_input"] = "git-lfs"
            metadata["antigravity"] = {**AGY_PIN, "delivery": "bundled"}
        if build_inputs is not None:
            metadata["httpx_build_inputs"] = build_inputs
        if owner_only:
            metadata["package_kind"] = "owner-local"
            metadata["release_version"] = owner_tag
            if owner_candidate_base is None:
                metadata["inventory_sha256"] = verify_owner(root, files)
            else:
                metadata["package_kind"] = "owner-core-candidate"
                metadata["release_version"] = None
                metadata["inventory_sha256"] = verify_owner(root, files, candidate_base=owner_candidate_base)
                submitted = dict(files)
                template = package_file(root, CLEANER).read_bytes()
                submitted[CLEANER] = {"size": len(template), "sha256": hashlib.sha256(template).hexdigest()}
                submitted[CHERRY_LEGACY] = {"git_blob": "HEAD:" + CHERRY_LEGACY}
                metadata["proposed_owner_inventory_sha256"] = owner_inventory(submitted)
            # No historical paths or build diagnostics in the verification receipt.
            metadata.pop("excluded_files")
            metadata.pop("httpx_build_inputs", None)
        metadata_path = output / "release-manifest.json"
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                 newline="\n" if owner_only else None)
        hashes = {}
        for path in (archive, metadata_path):
            with path.open("rb") as stream:
                hashes[path.name] = digest_stream(stream)
        checksum = output / "SHA256SUMS"
        checksum.write_text("".join(f"{digest}  {name}\n" for name, digest in hashes.items()), encoding="ascii",
                            newline="\n" if owner_only else None)
        return {"output_dir": str(output), "archive": str(archive), "manifest": str(metadata_path),
                "checksums": str(checksum), "source_commit": commit, "file_count": len(files),
                "source_file_count": len(source_names), "excluded_file_count": len(excluded),
                "uncompressed_bytes": metadata["uncompressed_bytes"], "archive_bytes": archive.stat().st_size,
                "archive_sha256": hashes[archive.name]}
    except BaseException as primary:
        # Preserve the build failure even if owned-directory cleanup fails.
        # Never clean shared tmp/user data or follow a substituted link.
        try:
            check_root(output)
            shutil.rmtree(output)
        except BaseException as cleanup_error:
            note = "Release build cleanup also failed: " + type(cleanup_error).__name__
            primary.add_note(note)
            print(note, file=sys.stderr, flush=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check committed inputs without creating an archive")
    parser.add_argument("--version", required=True, help="AI development revision r1 or explicit legacy Codex tag")
    parser.add_argument("--ai-development", action="store_true", help="build the unified AI Portable development ZIP")
    parser.add_argument("--wheel-dir", type=Path, help="offline exact wheel input directory below package tmp (build only)")
    parser.add_argument("--owner-only", action="store_true", help="local personal build from reviewed unified inputs")
    args = parser.parse_args()
    if args.owner_only and (not args.ai_development or args.check or args.wheel_dir):
        parser.error("--owner-only requires an offline --ai-development build with the tracked wheel set")
    root = Path(os.path.abspath(__file__)).parent.parent
    if args.check:
        commit, _, source_names = clean_checkout(root)
        names, excluded, _, manifest, browser, _ = release_inputs(root, source_names, args.version, args.ai_development)
        if args.wheel_dir is not None:
            raise ValueError("--wheel-dir is for the build, not source-only --check.")
        httpx_build_helper(root, source_names, commit)
        result = {"source_commit": commit, "codex_version": manifest["version"],
                  "browser_version": browser["browserVersion"],
                  "file_count": len(names) + int(args.ai_development), "source_file_count": len(source_names),
                  "excluded_file_count": len(excluded)}
        if args.ai_development:
            result.update(product="AI Portable", package_kind="development",
                          revision=AI_REVISION, antigravity_version=AGY_PIN["version"])
        print(json.dumps(result))
    else:
        # ASCII JSON remains parseable through Windows legacy-codepage pipes;
        # JSON readers recover the original Unicode path from escaped strings.
        print(json.dumps(build_release(root, args.version, args.wheel_dir,
                                       ai_development=args.ai_development, owner_only=args.owner_only),
                         ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AssertionError, struct.error, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        raise SystemExit("Release packaging failed: " + str(error))
