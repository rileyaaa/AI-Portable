"""Release tests use tiny synthetic repositories; never package user state."""
import hashlib
import importlib.util
import json
import os
import re
import runpy
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).absolute().parents[1]
spec = importlib.util.spec_from_file_location("portable_release", ROOT / "tool/package-release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
CONVERTER = "Version_History/AI account format conversion/"
PROJECT_DOCS = {"README.md"}
MODE_COPIES = {
    f"Version_History/{mode}专用包-{script}.ps1"
    for mode in ("YOLO mode", "常用模式") for script in ("env", "run-codex")
}
CONVERTER_RUNTIME = {CONVERTER + name for name in (
    "index.html", "app/app.js", "app/converter.js", "app/style.css",
)}


def native_exe():
    body = bytearray(128)
    body[:2] = b"MZ"
    struct.pack_into("<I", body, 0x3C, 64)
    body[64:70] = b"PE\0\0\x64\x86"
    return bytes(body)


class ReleasePackageTests(unittest.TestCase):
    def setUp(self):
        release.check_root(ROOT)
        scratch = ROOT / "tmp"
        if not scratch.exists() and not scratch.is_symlink():
            scratch.mkdir()
        release.ordinary(scratch, directory=True)
        self.temp = tempfile.TemporaryDirectory(prefix="release-test-", dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "便携 package"
        self.root.mkdir()
        self.git("init", "--quiet")
        self.git("config", "user.name", "Synthetic release test")
        self.git("config", "user.email", "release-test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.write(".gitignore", b"/tmp/\nenv.local.ps1\n/home/auth.json\n")
        self.write("env.ps1", b"# synthetic default configuration\n")
        self.write("README.md", "synthetic 便携\n".encode())
        for name in (PROJECT_DOCS - {"README.md"}) | MODE_COPIES | CONVERTER_RUNTIME:
            self.write(name, b"synthetic customer content\n")
        self.development_files = {
            ".gitignore", ".gitattributes", ".github/workflows/release.yml",
            ".ac-trigger", ".ac-import", "ci/last-run-summary.md", "ci/diagnostics/synthetic.json",
            "DEVELOPMENT.md", "DEVELOPMENT-history-through-08ce8f92.md",
            "tool/release-httpx-inputs.py",
            "tests/test_synthetic.py", "tests/fixtures/synthetic.json",
            CONVERTER + "test/smoke.js", CONVERTER + "test/static-audit.js",
            CONVERTER + "test/multi-array-sample.json",
        }
        for name in self.development_files - {".gitignore"}:
            self.write(name, b"synthetic development content\n")
        # A third-party file with a test-like name must remain byte-for-byte intact.
        self.write("tool/vendor/runtime/test.js", b"synthetic vendor runtime\n")
        self.write("cores/codex/codex-resources/.gitkeep", b"")
        self.write("home/.keep", b"")
        self.write("home/.agents/plugins/marketplace.json", b'{"synthetic":true}\n')
        self.write("home/rules/default.rules", b"# synthetic committed policy\n")
        self.write("login_json/.gitkeep", b"")
        for name in release.RUNTIME_FILES - {"cores/codex/codex-package.json"}:
            self.write(name, native_exe())
        self.write("cores/codex/codex-package.json", json.dumps({
            "version": "0.163.0", "target": "x86_64-pc-windows-msvc", "entrypoint": "codex.exe",
            "resourcesDir": "codex-resources", "pathDir": "codex-path",
        }).encode())
        manifest = json.dumps({"version": "0.163.0", "target": "x86_64-pc-windows-msvc", "files": {
            name: {"sha256": hashlib.sha256((self.root / name).read_bytes()).hexdigest()}
            for name in sorted(release.RUNTIME_FILES)
        }}, indent=2).encode()
        self.write("cores/codex/runtime-manifest.json", manifest)
        self.write("run-codex.ps1", ('$ExpectedRuntimeManifestSha256 = "' + hashlib.sha256(manifest).hexdigest() + '"\n').encode())
        self.browser_executable = "b01/chrome.exe"
        self.write(self.browser_executable, native_exe())
        self.write("tool/automation/install-browser.py", (ROOT / "tool/automation/install-browser.py").read_bytes())
        self.write("tool/automation/versions.json", json.dumps({"schemaVersion": 2, "browser": {
            "version": "155.0.8059.12", "revision": "1247", "payloadBundled": True,
            "payloadManifest": "browser-manifest.json",
            "executable": "b01/chrome.exe", "payloadDirectory": "b01",
        }}).encode())
        self.write("tool/automation/browser-manifest.json", json.dumps({
            "schemaVersion": 2, "browserVersion": "155.0.8059.12", "revision": "1247", "platform": "win32-x64",
            "payloadDirectory": "b01",
            "archive": {
                "sourceUrl": "https://cdn.playwright.dev/builds/cft/155.0.8059.12/win64/chrome-win64.zip",
                "resolvedUrl": "https://storage.googleapis.com/chrome-for-testing-public/155.0.8059.12/win64/chrome-win64.zip",
                "sha256": "0" * 64, "size": 128,
            },
            "fileCount": 1, "uncompressedBytes": len(native_exe()), "files": {
                self.browser_executable: {"sha256": hashlib.sha256(native_exe()).hexdigest(), "size": len(native_exe())},
            },
        }).encode())
        self.commit()

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)

    def git(self, *arguments):
        return subprocess.check_output(["git", "-C", str(self.root), *arguments], stderr=subprocess.PIPE)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "Synthetic fixture")

    def test_fixed_wheel_overlay_scope_rejects_unrelated_overwrite_and_missing_removal(self):
        site = "tool/python/Lib/site-packages/"
        locks = {"tool/python-packages.in.txt", "tool/python-packages.lock.txt"}
        old = {site+"httpx/a.py", site+"httpx-0.28.1.dist-info/RECORD",
               site+"rich/a.py", site+"rich-15.0.0.dist-info/RECORD"}
        names = sorted(old | locks | {"README.md", site+"other/a.py"})
        added = {n:b"new" for n in locks | {"tool/httpx-cli-manifest.json",
                 site+"httpx/a.py", site+"httpx-0.29.0.dist-info/RECORD",
                 site+"rich/a.py", site+"rich-14.3.4.dist-info/RECORD", site+"click/a.py"}}
        actual = release.checked_overlay_names(names, added, old)
        self.assertEqual(set(actual), (set(names)-old) | added.keys())
        for bad in ("README.md", site+"other/a.py", site+"click/../escape.py",
                    site+"click/A.py", site+"click/NUL.py"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                release.checked_overlay_names(names, dict(added, **{bad:b"x"}), old)
        with self.assertRaises(ValueError):
            release.checked_overlay_names(names, added, old-{site+"httpx/a.py"})
        with self.assertRaises(ValueError):
            release.checked_overlay_names(names, added, old|{"README.md"})

    def test_tracked_google_requires_both_official_digest_and_matching_pointer(self):
        sample = b"MZ-google-test"
        self.write(release.AGY_MEMBER, sample)
        pointer = (release.LFS_HEADER + b"\noid sha256:" + hashlib.sha256(sample).hexdigest().encode()
                   + f"\nsize {len(sample)}\n".encode())
        with patch.dict(release.AGY_PIN, sha512=hashlib.sha512(sample).hexdigest()):
            for blob in (sample, pointer.replace(b"oid", b"bad"), pointer):
                with self.subTest(blob=blob), patch.object(release, "git", side_effect=[str(len(blob)), blob]):
                    if blob == pointer:
                        self.assertEqual(release.google_input(self.root), self.root / release.AGY_MEMBER)
                    else:
                        with self.assertRaisesRegex(ValueError, "matching Git LFS pointer"):
                            release.google_input(self.root)
            self.write(release.AGY_MEMBER, pointer)
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                release.google_input(self.root)

    def test_required_package_inputs_cover_every_fixed_runtime_check(self):
        source = (ROOT / "检查隔离.ps1").read_text(encoding="utf-8-sig")
        block = source.split("function Get-InvalidSharedRuntimeFiles {", 1)[1].split(
            "foreach ($member in $required)", 1)[0]
        # PowerShell includes hash-map keys in the required paths, but not
        # the digests. Parse literal lists and map entries independently.
        embedded = block.split("$embedded = @(\n", 1)[1].split("\n    )", 1)[0]
        required = block.split("$required = $embedded + @($pinnedHistoryHelpers.Keys) + @(\n", 1)[1].split("\n    )", 1)[0]
        pins = block.split("$pinnedHistoryHelpers = @{\n", 1)[1].split("\n    }", 1)[0]
        checks = set(re.findall(r"'([^'\n]+)'", embedded + "\n" + required))
        for line in pins.splitlines():
            match = re.fullmatch(r"\s*'([^']+)' = '([a-f0-9]{64})'", line)
            self.assertIsNotNone(match, line)
            name, digest = match.groups()
            checks.add(name)
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest)
        for name in ("tool/python/python314.zip", "tool/python/Lib/site-packages/yaml/__init__.py",
                     "tool/bin/portable-python-cli.py", "tool/portable-extension-toml.py",
                     "tool/portable-adb.py", "tool/socks-http-bridge.py",
                     "tool/cli-versions.json", "tool/bin/fd.exe", "tool/bin/rg.exe", "tool/bin/jq.exe",
                     "tool/automation/versions.json",
                     "tool/automation/browser-manifest.json",
                     "tool/automation/dependency-manifest.json",
                     "tool/automation/playwright/node_modules/playwright/package.json",
                     "tool/automation/playwright/node_modules/playwright-core/package.json",
                     "tool/automation/playwright/node_modules/playwright-core/index.js",
                     "tool/automation/playwright/node_modules/playwright-core/browsers.json",
                     "tool/automation/playwright/node_modules/playwright-core/lib/bootstrap.js",
                     "tool/node/node_modules/npm/bin/npm-cli.js", "tool/node/node_modules/corepack/dist/corepack.js"):
            with self.subTest(name=name):
                self.assertIn(name, checks)
        self.assertTrue(release.AI_RUNTIMES <= checks)
        self.assertTrue({"启动AI.bat", "检查隔离.bat", "检查隔离.ps1", "清理缓存.bat",
                         "清理缓存.ps1", "检查login_json.bat"} <= checks)
        google = runpy.run_path(str(ROOT / "tool/antigravity/menu.py"))
        commands = {name for name in release.AI_REQUIRED
                    if name.startswith(("tool/bin/", "tool/node/", "tool/python/Lib/site-packages/pip/",
                                         "tool/python/Lib/site-packages/pip-"))
                    and not name.endswith((".exe", ".dll"))}
        commands.add("tool/antigravity-skills.py")
        self.assertEqual(google["SHARED_COMMAND_FILES"], commands)
        self.assertTrue(commands <= checks)
        lock = (ROOT / "tool/python-packages.lock.txt").read_text(encoding="utf-8-sig")
        version, = re.findall(r"^pip==([^\s]+)", lock, re.MULTILINE)
        self.assertIn(f"tool/python/Lib/site-packages/pip-{version}.dist-info/entry_points.txt", commands)
        # Regenerating a partial inventory must not drop runtime files from the package contract.
        startup = {"b01/chrome.exe", "b01/chrome.dll", "b01/chrome_elf.dll",
                   "b01/icudtl.dat", "b01/resources.pak", "b01/v8_context_snapshot.bin"}
        self.assertTrue(startup <= checks)
        inventory = json.loads((ROOT / "tool/automation/browser-manifest.json").read_bytes())
        self.assertTrue(startup <= inventory["files"].keys())
        for name in sorted(checks):
            with self.subTest(missing=name), self.assertRaisesRegex(ValueError, "Missing AI Portable"):
                release.require_ai_members(release.AI_REQUIRED - {name})

    def test_package_rejects_google_personal_menu_even_if_tracked(self):
        for rel in ("antigravity/home/menu.json", "antigravity/HOME/Menu.JSON"):
            with self.subTest(rel=rel), self.assertRaisesRegex(ValueError, "User Google menu settings"):
                release.require_ai_members(release.AI_REQUIRED | {rel})

    def test_packager_rejects_unpinned_cpp_runtime_not_wheel_private_names(self):
        for path in ("tool/python/msvcp140.dll", "tool/python/Lib/site-packages/pymupdf/MSVCP140.DLL"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unpinned MSVCP140"):
                release.require_ai_members(release.AI_REQUIRED | {path})
        private = "tool/python/Lib/site-packages/numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll"
        release.require_ai_members(release.AI_REQUIRED | {private})

    def test_development_workflow_roles_are_checked_independently(self):
        check = runpy.run_path(str(ROOT / ".github/maintenance/02-compatibility.py"))["check_workflows"]
        directory = self.root / ".github/workflows"
        for workflow in (ROOT / ".github/workflows").iterdir():
            (directory / workflow.name).write_bytes(workflow.read_bytes())
        # Our synthetic checkout includes an unrelated release workflow.
        with self.assertRaisesRegex(RuntimeError, "Unexpected workflow set"):
            check(self.root)
        (directory / "release.yml").unlink()
        maintenance = directory.parent / "maintenance"
        maintenance.mkdir(exist_ok=True)
        controllers = {"owner-preview": "owner-preview.py",
                       "owner-refresh": "owner-refresh.py",
                       "update-cherry-models": "update-cherry-models.mjs"}
        for script in controllers.values():
            (maintenance / script).write_bytes((ROOT / ".github/maintenance" / script).read_bytes())
        check(self.root)
        for name, controller in controllers.items():
            for script in (directory / (name + ".yml"), maintenance / controller):
                before = script.read_bytes()
                script.write_bytes(before + b"\n# unreviewed change\n")
                with self.subTest(script=script.name), self.assertRaisesRegex(RuntimeError, "Unexpected owner-dispatch"):
                    check(self.root)
                script.write_bytes(before)
        for retired in ("codex-native-login.yml", "owner-refresh-rc1.yml", "owner-history.yml", "archive-actions-history.yml"):
            old = directory / retired
            old.write_bytes(b"name: retired\n")
            with self.subTest(retired=retired), self.assertRaisesRegex(RuntimeError, "Unexpected workflow set"):
                check(self.root)
            old.unlink()
        windows = directory / "ai-windows.yml"
        source = windows.read_bytes()
        for before, after, error in (
            (b"contents: read", b"contents: write", "Expected manual read-only"),
            (b"workflow_dispatch:", b"workflow_call:", "Unexpected workflow trigger"),
            (b"inputs.validation_scope == 'full'", b"inputs.validation_scope == 'launchers'",
             "Unexpected manual Windows job boundary"),
            (b"inputs.validation_scope != 'agy-recovery'", b"inputs.validation_scope == 'agy-recovery'",
             "Unexpected manual Windows job boundary"),
            (b"steps.recovery-build.outputs.archive", b"steps build changed", "Unexpected private Windows recovery lane"),
            (b"github.event.repository.private", b"true", "Unexpected manual Windows job boundary"),
            (b"python -I -B -X utf8 tests/test_ai_dispatcher.py", b"Get-Content -LiteralPath .ac-trigger",
             "Retired Windows doorbell"),
            (b"lfs: false", b"lfs: true", "Unexpected public Windows lane scope"),
            (b"/cores/codex/codex-package.json", b"/cores/codex/codex.exe",
             "Unexpected public Windows sparse source selection"),
            (b"/tool/python/Lib/site-packages/yaml/*.py", b"/tool/python/Lib/site-packages/yaml/*",
             "Unexpected public Windows sparse source selection"),
            (b"/ci/ai-windows/fixture-agy.cs", b"/b01/chrome.exe",
             "Unexpected public Windows sparse source selection"),
            (b"if ($LASTEXITCODE) { throw 'Public Windows launcher fixture' }",
             b"python tool/package-release.py --owner-only", "Unexpected public Windows lane scope"),
            (b"if ($LASTEXITCODE) { throw 'Public Windows launcher fixture' }",
             b"python tool/package-release.py --help", "Unexpected public Windows lane scope"),
            (b"workflow_dispatch:", b"workflow_dispatch:\n  push:", "Unexpected workflow trigger"),
            (b"workflow_dispatch:", b"schedule:", "Unexpected workflow trigger"),
            (b"  windows:\n", b"  windows:\n    uses: ./.github/workflows/other.yml\n",
             "Unexpected reusable workflow reference"),
        ):
            with self.subTest(change=after):
                windows.write_bytes(source.replace(before, after))
                with self.assertRaisesRegex(RuntimeError, error):
                    check(self.root)
        windows.write_bytes(source)
        (directory / "update-cherry-models.yml").unlink()
        with self.assertRaisesRegex(RuntimeError, "Unexpected workflow set"):
            check(self.root)

    def test_manual_entry_points_and_bound_release_receipt(self):
        import yaml
        manual = {"owner-preview.yml", "owner-refresh.yml", "import-antigravity.yml",
                  "update-cherry-models.yml", "ai-windows.yml", "core-upgrade.yml",
                  "r3-windows.yml", "r3-runtime-adoption.yml"}
        paths = {p.name: p for p in (ROOT / ".github/workflows").iterdir()}
        self.assertEqual(set(paths), manual)
        callers = []
        for name, path in paths.items():
            wf = yaml.load(path.read_bytes(), Loader=yaml.BaseLoader)
            self.assertEqual(set(wf["on"]), {"workflow_dispatch", "workflow_call"}
                             if name == "owner-preview.yml" else {"workflow_dispatch"}, name)
            if name == "ai-windows.yml":
                scope = wf["on"]["workflow_dispatch"]["inputs"]["validation_scope"]
                self.assertEqual((scope["type"], scope["default"], scope["options"]),
                                 ("choice", "full", ["full", "launchers", "agy-recovery"]))
                self.assertEqual(wf["permissions"], {"contents": "read"})
                private = wf["jobs"]["windows"]
                public = wf["jobs"]["windows-public"]
                self.assertIn("github.event.repository.private == true", private["if"])
                self.assertIn("toJSON(github.event.repository.private) == 'false'", public["if"])
                self.assertEqual(len(public["steps"]), 2)
                self.assertEqual(public["steps"][0]["with"]["lfs"], "false")
                sparse = public["steps"][0]["with"]["sparse-checkout"].splitlines()
                self.assertIn("/tests/fixtures/codex-auth-startup.ps1", sparse)
                build = next(step for step in private["steps"] if step.get("id") == "build")
                self.assertEqual(build["env"]["OWNER_RELEASE_REVISION"], "${{ inputs.owner_release_revision || 'r1' }}")
                self.assertIn("inputs.validation_scope == 'full'", private["if"])
                recovery = wf["jobs"]["windows-agy-recovery"]
                self.assertNotIn("write", str(recovery.get("permissions", {})))
                self.assertIn("inputs.validation_scope == 'agy-recovery'", recovery["if"])
                self.assertIn("github.event.repository.private == true", recovery["if"])
                self.assertIn("github.actor_id == '122988789'", recovery["if"])
                self.assertNotIn("upload-artifact", str(recovery["steps"]))
                self.assertIn("inputs.validation_scope == 'launchers'", public["if"])
                self.assertIn("github.event_name == 'workflow_dispatch'", public["if"])
                self.assertNotIn(".ac-trigger", path.read_text(encoding="utf-8"))
                self.assertIn("github.event_name == 'workflow_dispatch'", private["if"])
                self.assertEqual(wf["on"]["workflow_dispatch"]["inputs"]["owner_release_revision"]["default"], "r1")

                self.assertEqual({name for name in sparse if
                                  name.startswith(("/cores/", "/b01/", "/tool/python/"))},
                                 {"/cores/antigravity/antigravity-core.json",
                                  "/cores/codex/runtime-manifest.json", "/cores/codex/codex-package.json",
                                  "/tool/python/Lib/site-packages/yaml/*.py"})
                self.assertTrue({"/启动AI.bat", "/run-ai.ps1", "/run-antigravity.ps1",
                                 "/ci/ai-windows/public-launchers.py"}.issubset(sparse))
            for job, spec in wf["jobs"].items():
                if "uses" in spec:
                    callers.append((name, job, spec["uses"]))
        markers = {".ac-trigger", "docs/usage.md", "docs/package/README.md"}
        included, excluded = release.customer_files(sorted(markers))
        self.assertFalse(included)
        self.assertEqual(set(excluded), markers)
        for member in markers:
            with self.assertRaisesRegex(ValueError, "Development control"):
                release.reject_development_archive_member(member)
        self.assertEqual(callers, [("core-upgrade.yml", "release", "./.github/workflows/owner-preview.yml")])
        adoption = yaml.load(paths["r3-runtime-adoption.yml"].read_bytes(), Loader=yaml.BaseLoader)
        self.assertEqual(adoption["permissions"], {"contents": "read"})
        self.assertNotIn("upload-artifact", str(adoption["jobs"]["windows"]))
        self.assertEqual(adoption["jobs"]["promote"]["needs"], "windows")
        self.assertIn("needs.windows.result == 'success'", adoption["jobs"]["promote"]["if"])
        for job in adoption["jobs"].values():
            self.assertIn("github.event.repository.private == true", job["if"])
            self.assertIn("github.actor_id == '122988789'", job["if"])
            self.assertIn("github.run_attempt == '1'", job["if"])
            self.assertIn("inputs.authorization == 'adopt-r3-runtime'", job["if"])
        owner = yaml.load(paths["owner-preview.yml"].read_bytes(), Loader=yaml.BaseLoader)
        steps = owner["jobs"]["publish"]["steps"]
        build = next(i for i, step in enumerate(steps) if step.get("id") == "build")
        self.assertIn("ci/ai-upgrade/release.py build", steps[build]["run"])
        self.assertIn("ci/ai-upgrade/release.py publish", steps[build + 1]["run"])
        refresh = yaml.load(paths["owner-refresh.yml"].read_bytes(), Loader=yaml.BaseLoader)
        self.assertEqual(refresh["jobs"]["preflight"]["permissions"], {"contents": "read", "actions": "read"})
        self.assertEqual(refresh["jobs"]["replace"]["needs"], "preflight")
        self.assertIn("inputs.mode == 'rollback'", refresh["jobs"]["rollback"]["if"])
        self.assertFalse((ROOT / ".github/maintenance/archive-action-runs.py").exists())
        self.assertFalse((ROOT / "tests/test_archive_action_runs.py").exists())
        self.assertEqual(steps[build + 1]["env"]["BUILD_FOLDER"], "${{ steps.build.outputs.folder }}")
        self.assertEqual(steps[build + 1]["env"]["SUMS_DIGEST"], "${{ steps.build.outputs.digest }}")
        for retired in (".github/maintenance/refresh-rc1.py", ".github/scripts/release-draft.ps1",
                        "tests/test_refresh_rc1.py", "tests/test_release_publish_guard.ps1"):
            self.assertFalse((ROOT / retired).exists(), retired)

    def test_google_skill_imports_are_required_by_both_package_and_inspection(self):
        # cyaml and its native accelerator are optional for safe_load.
        required = {"tool/python/Lib/site-packages/yaml/" + name + ".py" for name in (
            "__init__", "composer", "constructor", "dumper", "emitter", "error", "events",
            "loader", "nodes", "parser", "reader", "representer", "resolver", "scanner",
            "serializer", "tokens")}
        inventory = json.loads((ROOT / "tool/cli-versions.json").read_bytes())
        shell = (ROOT / "检查隔离.ps1").read_text(encoding="utf-8-sig")
        embedded = shell.split("$embedded = @(", 1)[1].split("$required =", 1)[0]
        for name in sorted(required):
            with self.subTest(module=name):
                with self.assertRaisesRegex(ValueError, "Missing AI Portable inputs"):
                    release.require_ai_members(release.AI_REQUIRED - {name})
                self.assertIn("'" + name + "'", embedded)
                self.assertEqual(inventory["runtime_sha256"][name], hashlib.sha256((ROOT / name).read_bytes()).hexdigest())

    def test_shared_runtime_pins_cover_non_optional_imports_and_detect_drift(self):
        inventory = json.loads((ROOT / "tool/cli-versions.json").read_bytes())
        required = inventory["runtime_sha256"]
        self.assertEqual(set(required), release.AI_RUNTIMES)
        for name in ("python3.dll", "vcruntime140.dll", "vcruntime140_1.dll", "_ctypes.pyd", "libffi-8.dll",
                     "libcrypto-3.dll", "_ssl.pyd", "libssl-3.dll", "select.pyd", "_socket.pyd",
                     "_sqlite3.pyd", "sqlite3.dll", "Lib/site-packages/pymupdf/mupdfcpp64.dll",
                     "Lib/site-packages/pymupdf/__init__.py", "Lib/site-packages/pymupdf4llm/__init__.py",
                     "Lib/site-packages/pymupdf4llm/helpers/pymupdf_rag.py"):
            self.assertIn("tool/python/" + name, required)
        platform = (ROOT / "tool/android/platform-tools/source.properties").read_text(encoding="utf-8").splitlines()
        self.assertIn("Pkg.Revision=" + inventory["runtime_versions"]["platform_tools"], platform)
        self.assertEqual(runpy.run_path(str(ROOT / "tool/antigravity/menu.py"))["SHARED_RUNTIMES"],
                         release.AI_RUNTIMES)
        for name in ("tool/bin/7z.exe", "tool/bin/7z.dll", "tool/licenses/7zip/LICENSE.txt",
                     "tool/android/platform-tools/adb.exe", "tool/android/platform-tools/AdbWinApi.dll",
                     "tool/android/platform-tools/AdbWinUsbApi.dll"):
            self.assertIn(name, required)
            self.assertEqual(required[name], hashlib.sha256((ROOT / name).read_bytes()).hexdigest())
        files = {name: {"sha256": digest} for name, digest in required.items()}
        tools = inventory["tools"]
        files.update({row["windows_path"]: {"sha256": row["windows_sha256"]} for row in tools})
        release.check_ai_runtime_pins(inventory, files)
        for bad in (None, {}, [None], tools[1:], tools + [tools[0]],
                    [dict(tools[0], windows_path=tools[1]["windows_path"]), *tools[1:]]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "CLI tool inventory"):
                release.check_ai_runtime_pins(dict(inventory, tools=bad), files)
        for name in files:
            with self.subTest(changed=name), self.assertRaisesRegex(ValueError, "inventory"):
                release.check_ai_runtime_pins(inventory, {**files, name: {"sha256": "0" * 64}})
        for bad in (None, {}, {"schemaVersion": 1}, dict(inventory, runtime_sha256={})):
            with self.assertRaisesRegex(ValueError, "runtime inventory"):
                release.check_ai_runtime_pins(bad, files)

    def test_playwright_pins_cover_the_shipped_tree_not_only_the_launcher(self):
        inventory = json.loads((ROOT / release.PLAYWRIGHT_INVENTORY).read_bytes())
        versions = json.loads((ROOT / release.AUTOMATION_VERSIONS).read_bytes())
        payload = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in (ROOT / release.PLAYWRIGHT_TREE).rglob("*") if path.is_file()}
        installed = {key: json.loads((ROOT / name).read_bytes()) for key, name in release.PLAYWRIGHT_PACKAGES.items()}
        release.check_ai_playwright_pins(inventory, versions, payload, installed)
        for key in installed:
            with self.subTest(wrong_package=key), self.assertRaisesRegex(ValueError, "Playwright"):
                release.check_ai_playwright_pins(inventory, versions, payload, {**installed, key: {"version": "0.0.0"}})
        for name in payload:
            with self.subTest(drift=name), self.assertRaisesRegex(ValueError, "Playwright"):
                release.check_ai_playwright_pins(inventory, versions, {**payload, name: "0" * 64}, installed)
        for bad in ({}, {**payload, release.PLAYWRIGHT_TREE + "extra.js": "0" * 64}):
            with self.assertRaisesRegex(ValueError, "Playwright"):
                release.check_ai_playwright_pins(inventory, versions, bad, installed)
        for broken in (None, {}, dict(versions, playwrightMcp="0.0.0"), dict(versions, mcpImplementation="wrong"),
                       dict(versions, playwright="0.0.0", playwrightMcp="0.0.0")):
            with self.assertRaisesRegex(ValueError, "Playwright"):
                release.check_ai_playwright_pins(inventory, broken, payload, installed)

    def test_unified_development_package_preserves_both_cores_and_excludes_state(self):
        # Use synthetic Windows files and a synthetic Git history; no installer or CLI is run.
        self.write("cores/codex/codex-resources/.gitkeep", b"")
        for name in release.AI_REQUIRED:
            if not (self.root / name).exists():
                self.write(name, b"synthetic fixture\n")
        versions = json.loads((self.root / release.AUTOMATION_VERSIONS).read_bytes())
        versions.update(playwright="1.0.0", playwrightMcp="1.0.0", mcpImplementation="playwright-core")
        for name in release.PLAYWRIGHT_PACKAGES.values():
            self.write(name, b'{"version":"1.0.0"}')
        self.write(release.AUTOMATION_VERSIONS, json.dumps(versions).encode())
        driver_files = {name: hashlib.sha256((self.root / name).read_bytes()).hexdigest()
                        for name in release.AI_REQUIRED if name.startswith(release.PLAYWRIGHT_TREE)}
        self.write(release.PLAYWRIGHT_INVENTORY, json.dumps({
            "files": driver_files,
            "officialPackages": {k: {"version": "1.0.0"} for k in ("playwright", "playwright-core")},
        }).encode())
        browser = "tool/automation/browser-manifest.json"
        lock = json.loads((self.root / browser).read_bytes())
        for name in sorted(item for item in release.AI_REQUIRED if item.startswith("b01/") and item not in lock["files"]):
            payload = (self.root / name).read_bytes()
            lock["files"][name] = {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
            lock["fileCount"] += 1
            lock["uncompressedBytes"] += len(payload)
        self.write(browser, json.dumps(lock).encode())
        tools = [{"name": n, "windows_path": f"tool/bin/{n}.exe",
                  "windows_sha256": hashlib.sha256((self.root / f"tool/bin/{n}.exe").read_bytes()).hexdigest()}
                 for n in ("fd", "rg", "jq")]
        self.write("tool/cli-versions.json", json.dumps({"schemaVersion": 1, "tools": tools, "runtime_sha256": {
            name: hashlib.sha256((self.root / name).read_bytes()).hexdigest() for name in release.AI_RUNTIMES
        }}).encode())
        metadata = json.loads((self.root / "cores/codex/codex-package.json").read_bytes())
        metadata["version"] = release.AI_CODEX_VERSION
        metadata_bytes = json.dumps(metadata).encode()
        self.write("cores/codex/codex-package.json", metadata_bytes)
        manifest = json.loads((self.root / "cores/codex/runtime-manifest.json").read_bytes())
        manifest["version"] = metadata["version"]
        manifest["files"]["cores/codex/codex-package.json"]["sha256"] = hashlib.sha256(metadata_bytes).hexdigest()
        manifest_bytes = json.dumps(manifest).encode()
        self.write("cores/codex/runtime-manifest.json", manifest_bytes)
        script = '$ExpectedRuntimeManifestSha256 = "' + hashlib.sha256(manifest_bytes).hexdigest() + '"'
        self.write("run-codex.ps1", script.encode())
        for name in release.AI_SOURCE_LAUNCHERS:
            self.write(name, script.encode())
        sample = b"MZ-synthetic-google-cli"
        pins = patch.dict(release.AGY_PIN, sha512=hashlib.sha512(sample).hexdigest())
        pins.start()
        self.addCleanup(pins.stop)
        for name in release.AI_SCAFFOLD:
            self.write(name, b"")
        self.write(release.AGY_LOCK, json.dumps(release.AGY_PIN).encode())
        self.write(release.CHERRY_LEGACY, (ROOT / release.CHERRY_LEGACY).read_bytes())
        self.write(release.CLEANER, (ROOT / release.CLEANER).read_bytes())
        self.write(release.RESET_TOOL, b"# synthetic helper; must never execute during assembly\nraise RuntimeError()\n")
        self.write(".gitattributes", b"cores/antigravity/agy.exe filter=lfs diff=lfs merge=lfs -text\n")
        self.git("lfs", "install", "--local")
        self.commit()
        private = ("antigravity/home/menu.json", "cores/antigravity/agy.exe", "cores/antigravity/.agy-download-fixture.partial",
                   ".antigravity.instance.lock")
        for name in private:
            self.write(name, b"untracked synthetic runtime data")
        self.write(release.AGY_MEMBER, sample)
        with self.assertRaisesRegex(ValueError, "Missing tracked Google CLI"):
            release.build_release(self.root, "r1", ai_development=True)
        self.git("add", "--", release.AGY_MEMBER)
        self.git("commit", "-qm", "Synthetic Google LFS object")
        self.write(release.AGY_MEMBER, b"broken")
        with self.assertRaisesRegex(ValueError, "Google CLI build input digest mismatch"):
            release.build_release(self.root, "r1", ai_development=True)
        self.write(release.AGY_MEMBER, sample)
        built = release.build_release(self.root, "r1", ai_development=True)
        self.assertEqual(Path(built["archive"]).name, "AI-Portable-r1-windows-x64.zip")
        info = json.loads(Path(built["manifest"]).read_bytes())
        self.assertEqual(info["package_kind"], "development")
        # The embedded interpreter ignores PYTHONHASHSEED; vary set iteration explicitly.
        class ReverseScaffold(frozenset):
            def intersection(self, names):
                return sorted(super().intersection(names), reverse=True)

        with patch.object(release, "AI_SCAFFOLD", ReverseScaffold(release.AI_SCAFFOLD)):
            rebuilt = release.build_release(self.root, "r1", ai_development=True)
        for key in ("archive", "manifest", "checksums"):
            with self.subTest(reproducible=key):
                self.assertEqual(Path(built[key]).read_bytes(), Path(rebuilt[key]).read_bytes())
        self.assertEqual(list(info["excluded_files"]), sorted(info["excluded_files"]))
        self.assertEqual(info["antigravity"], {**release.AGY_PIN, "delivery": "bundled"})
        self.assertEqual(info["google_input"], "git-lfs")
        self.assertIn(release.CHERRY_LEGACY, info["files"])
        self.assertNotIn(release.CHERRY_LEGACY, info["excluded_files"])
        self.assertTrue(release.AI_SCAFFOLD.isdisjoint(info["files"]))
        self.assertTrue(all((self.root / name).is_file() for name in release.AI_SCAFFOLD))
        self.assertIn("cores/codex/codex-resources/.gitkeep", info["files"])
        with self.assertRaisesRegex(ValueError, "Source scaffolding"):
            release.require_ai_members(set(info["files"]) | {"login_json/.gitkeep"})
        self.assertTrue(release.AI_REQUIRED.issubset(info["files"]))
        self.assertTrue((set(private) - {release.AGY_MEMBER}).isdisjoint(info["files"]))
        with zipfile.ZipFile(built["archive"]) as z:
            self.assertEqual(z.namelist(), ["AI-Portable/" + name for name in info["files"]])
            self.assertEqual(z.read("AI-Portable/cores/antigravity/agy.exe"), sample)
            self.assertEqual(z.read(release.AI_PREFIX + release.CHERRY_LEGACY),
                             (ROOT / release.CHERRY_LEGACY).read_bytes())
            self.assertNotEqual(z.read(release.AI_PREFIX + release.CLEANER),
                                (ROOT / release.CLEANER).read_bytes())
        # A fresh ZIP manifest alone cannot prove the bytes still match the driver lock.
        driver = release.PLAYWRIGHT_TREE + "node_modules/playwright-core/browsers.json"
        bad_bytes = b"!" + (self.root / driver).read_bytes()[1:]
        records = {**info["files"], driver: {"size": len(bad_bytes), "sha256": hashlib.sha256(bad_bytes).hexdigest()}}
        with zipfile.ZipFile(built["archive"]) as source, zipfile.ZipFile(self.root / "drift.zip", "w") as target:
            for member in source.namelist():
                target.writestr(member, bad_bytes if member == release.AI_PREFIX + driver else source.read(member))
        with self.assertRaisesRegex(ValueError, "Playwright"):
            release.verify_zip(self.root / "drift.zip", records, ai_development=True)
        # An empty source file still has a valid SHA in its generated manifest.
        for name in (release.CHERRY_LEGACY, release.RESET_TOOL, "检查login_json.bat", "清理缓存.ps1", "tool/node/npm.cmd", "tool/bin/pip.cmd",
                     "b01/icudtl.dat", "b01/resources.pak", "b01/v8_context_snapshot.bin"):
            records = {**info["files"], name: {"size": 0, "sha256": hashlib.sha256(b"").hexdigest()}}
            damaged = self.root / "synthetic.zip"
            with zipfile.ZipFile(built["archive"]) as source, zipfile.ZipFile(damaged, "w") as target:
                for member in source.namelist():
                    target.writestr(member, b"" if member == release.AI_PREFIX + name else source.read(member))
            with self.subTest(empty=name), self.assertRaisesRegex(ValueError, "Empty AI Portable input"):
                release.verify_zip(damaged, records, ai_development=True)
            damaged.unlink()
        with patch.dict(release.AGY_PIN, sha512="0" * 128), self.assertRaisesRegex(ValueError, "Bundled Google CLI"):
            release.verify_zip(Path(built["archive"]), info["files"], ai_development=True)
        for name in private:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Private runtime state"):
                release.safe_name(name)
        for invalid in ("debug.LOG", "tool/trace.dmp", "tool/debug.pdb", "tool/x.whl", "tool/temp.tmp",
                        "tool/__pycache__/data", "tool/x.bak", "tool/setup-tools.ps1", "启动Codex-维护模式.bat", "启动Codex.bat", "启动Antigravity.bat", "ci/private-receipt.json",
                        "codex.exe", "bin/agy.exe", "cores/antigravity/menu.json", "cores/codex/other.exe"):
            with self.subTest(name=invalid), self.assertRaises(ValueError):
                release.require_ai_members(release.AI_REQUIRED | {invalid})
        for missing in (release.CHERRY_LEGACY, release.RESET_TOOL, "run-antigravity.ps1", "tool/node/portable-npm.js",
                        "tool/automation/playwright/node_modules/playwright/index.js", "tool/python/python314.dll"):
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "Missing AI Portable"):
                release.require_ai_members(release.AI_REQUIRED - {missing})
        with self.assertRaisesRegex(ValueError, "revision r1"):
            release.build_release(self.root, "r2", ai_development=True)
        with self.assertRaisesRegex(ValueError, "--ai-development"):
            release.build_release(self.root, "v0.172.0-portable.1")
        # Change only the fixed download input. Never stage synthetic runtime data.
        self.write(release.AGY_LOCK, json.dumps(dict(release.AGY_PIN, sha512="0" * 128)).encode())
        self.git("add", "--", release.AGY_LOCK)
        self.git("commit", "-qm", "Synthetic altered pin")
        with self.assertRaisesRegex(ValueError, "pinned Google identity"):
            release.build_release(self.root, "r1", ai_development=True)

    def test_archive_is_reproducible_and_excludes_untracked_private_state(self):
        script = self.root / "tool/package-release.py"
        script.write_bytes(Path(release.__file__).read_bytes())
        self.commit()
        self.write("env.local.ps1", b"synthetic private value")
        self.write("home/auth.json", b"synthetic credential fixture")
        first = release.build_release(self.root, "v0.163.0-portable.1")
        second = release.build_release(self.root, "v0.163.0-portable.1")
        self.assertEqual(first["archive_sha256"], second["archive_sha256"])
        self.assertEqual(Path(first["archive"]).name, "Codex-Portable-v0.163.0-portable.1-windows-x64.zip")
        metadata = json.loads(Path(first["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual(metadata["source_commit"], self.git("rev-parse", "HEAD").decode().strip())
        self.assertNotIn("env.local.ps1", metadata["files"])
        self.assertNotIn("home/auth.json", metadata["files"])
        self.assertEqual(metadata["file_count"], len(metadata["files"]))
        self.assertEqual(metadata["package_kind"], "customer")
        self.assertEqual(metadata["browser_version"], "155.0.8059.12")
        self.assertIn(self.browser_executable, metadata["files"])
        self.assertNotIn("codex-exec-server.exe", metadata["files"])
        excluded = self.development_files | {"tool/package-release.py"}
        self.assertEqual(set(metadata["excluded_files"]), excluded)
        self.assertTrue(all(metadata["excluded_files"].values()))
        self.assertEqual(metadata["excluded_file_count"], len(excluded))
        self.assertEqual(metadata["source_file_count"], metadata["file_count"] + len(excluded))
        self.assertTrue(excluded.isdisjoint(metadata["files"]))
        self.assertTrue((PROJECT_DOCS | MODE_COPIES | CONVERTER_RUNTIME | release.RUNTIME_FILES)
                        .issubset(metadata["files"]))
        with zipfile.ZipFile(first["archive"]) as archive:
            self.assertEqual(set(archive.namelist()), {"Codex/" + name for name in metadata["files"]})
            self.assertEqual(archive.read("Codex/README.md"), "synthetic 便携\n".encode())
            self.assertEqual(archive.read("Codex/cores/codex/codex.exe"), native_exe())
            self.assertEqual(archive.read("Codex/home/.agents/plugins/marketplace.json"), b'{"synthetic":true}\n')
            self.assertEqual(archive.read("Codex/home/rules/default.rules"), b"# synthetic committed policy\n")
            self.assertEqual(archive.read("Codex/tool/vendor/runtime/test.js"), b"synthetic vendor runtime\n")
        self.assertTrue(Path(first["checksums"]).read_text(encoding="ascii").startswith(first["archive_sha256"]))
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "ascii"
        # Embedded Windows Python ignores PYTHON* variables under ._pth isolation;
        # configure the same ASCII pipe explicitly so both platforms exercise it.
        result = subprocess.run([
            sys.executable, "-B", "-c",
            "import runpy,sys; sys.stdout.reconfigure(encoding='ascii'); "
            "sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')",
            str(script), "--version", "v0.163.0-portable.1",
        ], env=environment, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout.decode("ascii"))
        self.assertTrue(Path(output["archive"]).is_file())
        self.assertEqual(Path(output["output_dir"]).parent, self.root / "tmp")

    def test_release_label_cannot_claim_a_different_codex_version(self):
        with self.assertRaisesRegex(ValueError, "Release tag must match bundled Codex version"):
            release.build_release(self.root, "v0.169.0-portable.1")
        with self.assertRaisesRegex(ValueError, "Release tag must match bundled Codex version"):
            release.build_release(self.root, "freeform-build")

    def test_cli_version_check_matches_build_without_creating_output(self):
        script = self.root / "tool/package-release.py"
        script.write_bytes(Path(release.__file__).read_bytes())
        self.commit()
        cwd = self.root / "\u4e2d\u6587 work"
        cwd.mkdir()

        def cli(*args):
            return subprocess.run([sys.executable, "-B", str(script), *args],
                                  cwd=cwd, capture_output=True, timeout=30)

        for mode in (("--check",), ()):
            with self.subTest(missing_version=mode):
                result = cli(*mode)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b"--version", result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertFalse((self.root / "tmp").exists())
        for args in (("--version", "v0.163.0-portable.1"), ("--version", "v0.163.0-portable.2")):
            with self.subTest(check=args):
                result = cli("--check", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["codex_version"], "0.163.0")
                self.assertFalse((self.root / "tmp").exists())
        for version in ("v0.169.0-portable.1", "freeform-build", "v0.163.0-portable.0", ""):
            # Check first; on the old source only the last empty-label build
            # creates an archive, so it cannot contaminate later error cases.
            for mode in (("--check",), ()):
                with self.subTest(version=version, mode=mode):
                    result = cli(*mode, "--version", version)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertIn(b"Release tag must match bundled Codex version", result.stderr)
                    self.assertFalse((self.root / "tmp").exists())
        # Both explicitly requested labels must retain their exact revision.
        for args, revision in ((("--version", "v0.163.0-portable.1"), 1), (("--version", "v0.163.0-portable.2"), 2)):
            with self.subTest(build=args):
                result = cli(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                output = json.loads(result.stdout.decode("ascii"))
                archive = Path(output["archive"])
                self.assertEqual(archive.name, f"Codex-Portable-v0.163.0-portable.{revision}-windows-x64.zip")
                self.assertEqual(archive.parent.parent, self.root / "tmp")
                self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), output["archive_sha256"])
                metadata = json.loads(Path(output["manifest"]).read_bytes())
                self.assertEqual(metadata["release_version"], f"v0.163.0-portable.{revision}")
                release.verify_zip(archive, metadata["files"])
        self.assertEqual(list(cwd.iterdir()), [])

    def test_dirty_checkout_and_lfs_pointer_are_refused(self):
        self.write("README.md", b"uncommitted update\n")
        with self.assertRaisesRegex(ValueError, "Commit tracked changes"):
            release.build_release(self.root, "v0.163.0-portable.1")
        self.commit()
        self.write("extra.bin", release.LFS_HEADER + b"\noid sha256:synthetic\nsize 1\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "Unhydrated Git LFS pointer"):
            release.build_release(self.root, "v0.163.0-portable.1")
        self.assertFalse((self.root / "tmp").exists())

    def test_private_paths_collisions_and_links_are_rejected_before_content_read(self):
        for name in ("env.local.ps1", "home/auth.json", "home/.agents/local.json", "home/rules/private.rules",
                     "work/user.sql", "../outside", "C:/outside", "NUL.txt", "foo/../outside"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.safe_name(name)
        with self.assertRaisesRegex(ValueError, "Case-colliding"):
            release.unique_windows_names(["README.md", "README.MD"])
        target = self.root / "README.md"
        other = self.root.parent / "synthetic-outside.txt"
        other.write_bytes(b"synthetic outside")
        target.unlink()
        try:
            os.link(other, target)
        except OSError as error:
            self.skipTest(f"Hard links unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "single-link"):
            release.build_release(self.root, "v0.163.0-portable.1")

    def test_windows_file_directory_collisions_are_rejected_in_either_order(self):
        for leaf, child in (("Manual", "MANUAL/guide.txt"),
                            ("tool/說明/PDF", "TOOL/說明/pdf/範例/doc.txt")):
            for pair in ([leaf, child], [child, leaf]):
                with self.subTest(pair=pair), self.assertRaisesRegex(ValueError, "File/directory collision"):
                    release.customer_files(pair)
        valid = ["Manuals", "MANUAL/guide.txt", "Manual/說明.txt", "manual.txt"]
        self.assertEqual(release.customer_files(valid), (sorted(valid), {}))

    def test_matching_zip_and_manifest_cannot_mask_file_directory_collision(self):
        archive = self.root / "case-conflict.zip"
        body = b"synthetic manual"
        names = ["Manual", "MANUAL/guide.txt"]
        with zipfile.ZipFile(archive, "w") as z:
            for name in names:
                z.writestr("Codex/" + name, body)
        records = {name: {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()}
                   for name in names}
        with self.assertRaisesRegex(ValueError, "File/directory collision"):
            release.verify_zip(archive, records)

    def test_runtime_identity_and_archive_integrity_are_checked(self):
        self.write("cores/codex/codex-code-mode-host.exe", native_exe() + b"modified")
        self.commit()
        with self.assertRaisesRegex(ValueError, "Runtime file is missing, altered"):
            release.build_release(self.root, "v0.163.0-portable.1")
        self.write("cores/codex/codex-code-mode-host.exe", native_exe())
        self.commit()
        built = release.build_release(self.root, "v0.163.0-portable.1")
        metadata = json.loads(Path(built["manifest"]).read_text(encoding="utf-8"))
        metadata["files"]["README.md"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Archive member digest differs"):
            release.verify_zip(Path(built["archive"]), metadata["files"])

    def test_excluded_inputs_are_still_validated_before_filtering(self):
        name = "tests/test_synthetic.py"
        self.write(name, release.LFS_HEADER + b"\noid sha256:synthetic\nsize 1\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "Unhydrated Git LFS pointer"):
            release.build_release(self.root, "v0.163.0-portable.1")
        self.write(name, b"synthetic development content\n")
        self.commit()
        other = self.root.parent / "synthetic-excluded-source.txt"
        other.write_bytes((self.root / name).read_bytes())
        (self.root / name).unlink()
        try:
            os.link(other, self.root / name)
        except OSError as error:
            self.skipTest(f"Hard links unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "single-link"):
            release.build_release(self.root, "v0.163.0-portable.1")
        self.assertFalse((self.root / "tmp").exists())

    def test_browser_inventory_and_payload_are_required(self):
        self.write(self.browser_executable, native_exe() + b"modified")
        self.commit()
        with self.assertRaisesRegex(ValueError, "Pinned browser payload has changed"):
            release.build_release(self.root, "v0.163.0-portable.1")
        self.write(self.browser_executable, native_exe())
        for extra in ("tool/automation/browsers/unpinned/extra.bin", "b01/unpinned.bin"):
            self.write(extra, b"synthetic extra browser")
            self.commit()
            with self.assertRaisesRegex(ValueError, "browser inventory differs"):
                release.build_release(self.root, "v0.163.0-portable.1")
            (self.root / extra).unlink()
        (self.root / self.browser_executable).unlink()
        self.commit()
        with self.assertRaisesRegex(ValueError, "browser inventory differs"):
            release.build_release(self.root, "v0.163.0-portable.1")

    def test_development_exclusion_is_case_insensitive_and_fails_closed(self):
        excluded = ["DEVELOPMENT.MD", "DEVELOPMENT-history-through-08ce8f92.md",
                    "Ci/diagnostics/log.txt", "Tests/fixture.json", ".GITHUB/workflows/a.yml",
                    ".AC-TRIGGER", ".AC-IMPORT", "TOOL/RELEASE-HTTPX-INPUTS.PY"]
        retained = ["README.md", "tool/vendor/runtime/test.js", "home/skills/example/SKILL.md",
                    "tool/httpx-cli-manifest.json", "tool/python-packages.lock.txt", "login_json/.gitkeep"]
        actual, omitted = release.customer_files(excluded + retained)
        self.assertEqual(set(actual), set(retained))
        self.assertEqual(set(omitted), set(excluded))
        for name in ("ci/../env.local.ps1", "tests/CON.txt", "logs/private.log", "work/ssh/keys/private"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.customer_files([name])

    def test_archive_control_boundary_independent_of_manifest(self):
        # Even an internally consistent manifest cannot admit a control.
        for name in (".ac-trigger", ".AC-IMPORT", "ci/receipt.json",
                     ".GitHub/workflows/a.yml", "Tests/fixture.json"):
            with self.subTest(name=name):
                archive = self.root / "synthetic.zip"
                data = b"same bytes as dishonest manifest"
                with zipfile.ZipFile(archive, "w") as zipped:
                    zipped.writestr("Codex/" + name, data)
                records = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}}
                with self.assertRaisesRegex(ValueError, "Development control cannot be archived"):
                    release.verify_zip(archive, records)
                archive.unlink()
        name = "tool/vendor/runtime/test.js"
        data = b"retained dependency"
        archive = self.root / "synthetic.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("Codex/" + name, data)
        records = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}}
        release.verify_zip(archive, records)
        with zipfile.ZipFile(archive, "a") as zipped:
            zipped.writestr("Codex/.ac-import", b"unlisted control")
        with self.assertRaisesRegex(ValueError, "Development control cannot be archived"):
            release.verify_zip(archive, records)
        archive.unlink()

    def test_build_cleanup_error_does_not_replace_primary_failure(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        primary = ValueError("synthetic build failure")
        diagnostic = StringIO()
        with patch.object(release.zipfile, "ZipFile", side_effect=primary), \
             patch.object(release.shutil, "rmtree", side_effect=PermissionError("synthetic cleanup")), \
             redirect_stderr(diagnostic):
            with self.assertRaises(ValueError) as caught:
                release.build_release(self.root, "v0.163.0-portable.1")
        self.assertIs(caught.exception, primary)
        self.assertIn("Release build cleanup also failed: PermissionError", diagnostic.getvalue())
        self.assertIn("Release build cleanup also failed: PermissionError", primary.__notes__)

    def test_cherry_is_required_in_ai_portable_but_excluded_by_legacy_codex_policy(self):
        cherry = release.CHERRY_LEGACY
        self.assertIn(cherry, release.AI_REQUIRED)
        for version in (None, release.AI_CODEX_VERSION):
            with self.subTest(version=version):
                self.assertEqual(release.customer_files([cherry], codex_version=version), ([cherry], {}))
        self.assertEqual(release.customer_files([cherry], codex_version=release.CHERRY_EXCLUDED_CODEX_VERSION),
                         ([], {cherry: release.CHERRY_EXCLUDED_REASON}))

    def test_customer_selection_keeps_actual_runtime_and_documentation(self):
        # Exercise the real AI selector; agy.exe is added only after verifying the LFS input.
        names = [name.decode("utf-8") for name in release.git(ROOT, "ls-files", "-z").split(b"\0") if name]
        self.assertIn(release.AGY_MEMBER, names)
        release.google_input(ROOT)
        included, excluded, *_ = release.release_inputs(ROOT, names, release.AI_REVISION, True)
        self.assertNotIn(release.AGY_MEMBER, included)
        included.append(release.AGY_MEMBER)
        self.assertTrue(release.AI_SCAFFOLD <= excluded.keys())
        self.assertIn(release.CHERRY_LEGACY, included)
        self.assertNotIn(release.CHERRY_LEGACY, excluded)
        self.assertEqual(set(included) | set(excluded), set(names))
        self.assertTrue(set(included).isdisjoint(excluded))
        self.assertNotIn("codex-exec-server.exe", included)
        self.assertTrue((release.AI_SOURCE_LAUNCHERS | release.AI_MAINTAINER_FILES) <= excluded.keys())
        self.assertTrue((PROJECT_DOCS | (MODE_COPIES - release.AI_SOURCE_LAUNCHERS) | CONVERTER_RUNTIME | release.RUNTIME_FILES
                         | {"env.ps1", "run-codex.ps1", "cores/codex/runtime-manifest.json"})
                        .issubset(included))
        self.assertTrue({name for name in names if name.endswith(".bat")}.issubset(included))
        self.assertTrue({".gitignore", ".gitattributes", "tool/package-release.py",
                         "tests/test_release_package.py", "docs/development.md",
                         "tool/httpx-build-inputs.json", "tool/release-httpx-inputs.py",
                         CONVERTER + "test/smoke.js", CONVERTER + "test/static-audit.js",
                         CONVERTER + "test/multi-array-sample.json"}.issubset(excluded))
        self.assertFalse(any(name.casefold().startswith(("tests/", ".github/", "ci/", "docs/", (CONVERTER + "test/").casefold()))
                             for name in included))
        self.assertFalse({".ac-trigger", "development.md", "development-history-through-08ce8f92.md"}
                         & {name.casefold() for name in included})
        # Preserve all pinned tool payloads, functional skills and their licenses.
        self.assertEqual({name for name in names if name.startswith(("home/skills/", "home/plugins/"))} - release.AI_SCAFFOLD,
                         {name for name in included if name.startswith(("home/skills/", "home/plugins/"))})
        self.assertEqual({name for name in names if name.startswith("tool/")} - release.AI_SCAFFOLD
                         - release.AI_MAINTAINER_FILES
                         - {"tool/package-release.py", "tool/httpx-build-inputs.json", "tool/release-httpx-inputs.py"},
                         {name for name in included if name.startswith("tool/")})
        for name in ("env.local.ps1", "home/auth.json", "tests/../home/auth.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.customer_files([name])


if __name__ == "__main__":
    unittest.main()
