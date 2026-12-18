"""Use the packaged vendor parser and an offline synthetic wheel; no apps or network."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import runpy
import shutil
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).absolute().parents[1]
HELPER = Path("tool/bin/portable-python-cli.py")
SITE = ROOT / "tool/python/Lib/site-packages"
MODULE = "portable_qa_marker/__init__.py"
MARKER = b"# test data only\n"
RESTRICTIONS = ("--no-deps", "--no-compile", "--disable-pip-version-check")
DRIVER = """
import json, os, runpy, sys
from pathlib import Path
site, root, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(site))
import pip
assert Path(pip.__file__).resolve().is_relative_to(site.resolve())
args=sys.argv[4:]
helper=root/'tool/bin/portable-python-cli.py'
try:
    if mode=='maintenance':
        sys.argv=['pip',*args]
        runpy.run_module('pip',run_name='__main__')
    else:
        sys.argv=[str(helper), mode, *args]
        runpy.run_path(str(helper),run_name='__main__')
finally:
    print('QA_ENV='+json.dumps({k:k in os.environ for k in
        ('PIP_TARGET','PIP_REPORT','PIP_NO_INDEX','PIP_BUILD_TRACKER')},sort_keys=True))
"""


class PackagedPipPathTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "tmp"
        for p in (*reversed(scratch.parents), scratch):
            if p.is_symlink() or (p.exists() and getattr(p.lstat(), "st_file_attributes", 0) & 0x400):
                raise RuntimeError("unsafe test scratch ancestor")
        scratch.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="pip-output-paths-", dir=scratch)
        self.addCleanup(temp.cleanup)
        global_dir = Path(temp.name).absolute()
        self.package = global_dir / "synthetic package"
        self.foreign = global_dir / "synthetic host"
        self.foreign.mkdir()
        (self.package / HELPER.parent).mkdir(parents=True)
        shutil.copyfile(ROOT / HELPER, self.package / HELPER)
        self.config = self.foreign / "host-pip.ini"
        self.config.write_text("[install]\ntarget = " + str(self.foreign / "outside-from-config") + "\n")
        self.wheel = self.package / "portable_qa_marker-0.0.1-py3-none-any.whl"
        info = "portable_qa_marker-0.0.1.dist-info/"
        parts = {
            MODULE: MARKER,
            info + "METADATA": b"Metadata-Version: 2.1\nName: portable-qa-marker\nVersion: 0.0.1\n\n",
            info + "WHEEL": b"Wheel-Version: 1.0\nGenerator: owned-qa\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        }
        rows = [
            f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')},{len(data)}"
            for name, data in parts.items()
        ]
        parts[info + "RECORD"] = ("\n".join(rows + [info + "RECORD,,"]) + "\n").encode()
        with ZipFile(self.wheel, "x") as z:
            for name, data in parts.items():
                z.writestr(name, data)

    def real_pip(self, *args, env=None, mode="pip", expected=0):
        allowed = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE") if k in os.environ}
        allowed.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_CONFIG_FILE=str(self.config))
        allowed.update({k: str(self.foreign / k.lower()) for k in
                        ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "PIP_CACHE_DIR")})
        allowed.update(env or {})
        child = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", DRIVER, str(SITE), str(self.package), mode, *map(str, args)],
            env=allowed, cwd=self.package, capture_output=True, timeout=20,
        )
        self.assertEqual(child.returncode, expected, child.stderr.decode("utf-8", "replace").splitlines()[-1:])
        rows = [line for line in child.stdout.splitlines() if line.startswith(b"QA_ENV=")]
        self.assertEqual(len(rows), 1)
        if expected == 3:
            self.assertIn(b"unsafe pip path or mode", child.stderr)
        return child.stdout, json.loads(rows[0].split(b"=", 1)[1])

    def test_standalone_pip_backend_uses_this_python_not_an_old_installation(self):
        # The shim's -E -s flags protect the first process only. Exercise a
        # real offline metadata child; the marker executables are never run.
        source = self.package / "local wheel source"
        python = self.package / "tool/python"
        source.mkdir()
        python.mkdir()
        name = "python.exe" if os.name == "nt" else "python"
        for directory in (self.foreign, source, python):
            marker = directory / name
            marker.write_bytes(b"lookup marker only")
            marker.chmod(0o700)
        (source / "pyproject.toml").write_text(
            '[build-system]\nrequires=[]\nbuild-backend="qa_backend"\nbackend-path=["."]\n',
            encoding="utf-8")
        (source / "qa_backend.py").write_text("""
import json, os, shutil, sys
from pathlib import Path

def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    info = Path(metadata_directory) / "routing_marker-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\\nName: routing-marker\\nVersion: 1.0\\n\\n")
    state = {key: os.environ.get(key) for key in
             ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "PYTHONPYCACHEPREFIX",
              "PYTHONNOUSERSITE", "PIP_CACHE_DIR", "PATH", "PROGRAMDATA", "ALLUSERSPROFILE",
              "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
              "HOMEDRIVE", "HOMEPATH")}
    state.update(selected=shutil.which("python"), imports=sys.path)
    Path("observed.json").write_text(json.dumps(state), encoding="utf-8")
    return info.name
""", encoding="utf-8")
        for alias in ("pip", "pip3"):
            google = alias == "pip3"
            local = self.package / "antigravity" if google else self.package
            state = local / "cache" if google else local / "tmp" / ("session-state-" + "1" * 32)
            inherited = dict(PATH=os.pathsep.join((".", str(self.foreign), "", str(python))),
                             PYTHONPATH=str(self.foreign), PYTHONUSERBASE=str(self.foreign / "usersite"),
                             PIP_CACHE_DIR=str(state / "pip"), PYTHONPYCACHEPREFIX=str(state / "pycache"))
            inherited.update({name: str(self.foreign / name) for name in
                              ("PROGRAMDATA", "ALLUSERSPROFILE", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                               "XDG_CACHE_HOME", "XDG_STATE_HOME", "HOMEDRIVE", "HOMEPATH")})
            if not google:
                inherited.update(XDG_STATE_HOME=str(state / "xdg-state"),
                                 XDG_CACHE_HOME=str(state / "xdg-cache"))
            if google:
                inherited.update(ANTIGRAVITY_PORTABLE_ROOT=str(self.package),
                    ANTIGRAVITY_PORTABLE_HOME=str(local / "home"), HOME=str(local / "home"),
                    XDG_CACHE_HOME=str(local / "cache/xdg"), PYTHONHOME=str(self.foreign / "old-python"))
            with self.subTest(alias=alias):
                observation = source / "observed.json"
                observation.unlink(missing_ok=True)
                self.real_pip("install", "--dry-run", "--no-index", "--no-build-isolation",
                              *RESTRICTIONS, source, env=inherited, mode=alias)
                actual = json.loads(observation.read_text(encoding="utf-8"))
                self.assertEqual(Path(actual["selected"]), python / name)
                self.assertIsNone(actual["PYTHONPATH"])
                self.assertIsNone(actual["PYTHONHOME"])
                self.assertNotIn(str(self.foreign), actual["PATH"].split(os.pathsep))
                self.assertNotIn(str(self.foreign), actual["imports"])
                self.assertEqual(actual["PYTHONNOUSERSITE"], "1")
                self.assertEqual(actual["PYTHONUSERBASE"], str(local / "cache/python-userbase"))
                self.assertEqual(actual["PYTHONPYCACHEPREFIX"], str(state / "pycache"))
                expected = {
                    "PROGRAMDATA": "appdata/program" if google else "programdata",
                    "ALLUSERSPROFILE": "appdata/program" if google else "programdata",
                    "XDG_CONFIG_HOME": "appdata/config" if google else "appdata",
                    "XDG_DATA_HOME": "appdata/data" if google else "localappdata",
                    "XDG_STATE_HOME": "appdata/state" if google else state / "xdg-state",
                    "XDG_CACHE_HOME": "cache/xdg" if google else state / "xdg-cache",
                }
                for key, path in expected.items():
                    self.assertEqual(actual[key], str(local / path), key)
                home = local / ("home" if google else "home-runtime")
                if os.name == "nt":
                    self.assertEqual(actual["HOMEDRIVE"] + actual["HOMEPATH"], str(home))
                else:
                    self.assertIsNone(actual["HOMEDRIVE"])
                    self.assertIsNone(actual["HOMEPATH"])
                self.assertEqual(actual["PIP_CACHE_DIR"], str(state / "pip"))

    def test_python_keeps_only_current_profile_directories_and_tools(self):
        configure = runpy.run_path(str(self.package / HELPER))["_configure_portable_environment"]
        google = self.package / "antigravity"
        script = Path("cache/python-userbase/Scripts")
        tool = self.package / "tool/git/cmd"
        for path in (tool, google / script, self.package / script):
            path.mkdir(parents=True)
        for active, other in ((google, self.package), (self.package, google)):
            with self.subTest(active=active.name):
                env = {"Path": os.pathsep.join(map(str, (self.foreign, other / script, tool, active / script))),
                       "PYTHONUSERBASE": str(other / "cache/python-userbase"),
                       "PIP_CACHE_DIR": str(other / "cache/pip"),
                       "PYTHONPYCACHEPREFIX": str(other / "cache/pycache")}
                if active == google:
                    env.update(ANTIGRAVITY_PORTABLE_ROOT=str(self.package),
                               ANTIGRAVITY_PORTABLE_HOME=str(google / "home"))
                configure(self.package, env)
                self.assertEqual(env["PIP_CACHE_DIR"], str(active / "cache/pip"))
                self.assertEqual(env["PYTHONUSERBASE"], str(active / "cache/python-userbase"))
                self.assertEqual(env["PYTHONPYCACHEPREFIX"], str(active / "cache/pycache"))
                self.assertEqual(env["PATH"].split(os.pathsep), list(map(str, (
                    self.package / "tool/bin", tool, active / script))))
                self.assertNotIn("Path", env)

    def test_two_helpers_can_initialize_the_same_fresh_profile(self):
        configure = runpy.run_path(str(ROOT / HELPER))["_configure_portable_environment"]
        original = Path.mkdir
        boundary = Barrier(2)
        # Force both real calls past lstat before either creates the home.
        def synchronized_mkdir(path, *args, **kwargs):
            if path == self.package / "home-runtime":
                boundary.wait(timeout=5)
            return original(path, *args, **kwargs)
        first, second = {}, {}
        with patch.object(Path, "mkdir", synchronized_mkdir), ThreadPoolExecutor(2) as pool:
            workers = [pool.submit(configure, self.package, env) for env in (first, second)]
            for worker in workers:
                worker.result(timeout=10)
        self.assertEqual(first, second)
        self.assertTrue((self.package / "home-runtime").is_dir())

    def test_competing_regular_file_does_not_become_a_profile(self):
        configure = runpy.run_path(str(ROOT / HELPER))["_configure_portable_environment"]
        original = Path.mkdir
        target = self.package / "home-runtime"

        def contested_mkdir(path, *args, **kwargs):
            if path == target:
                target.write_bytes(b"unrelated")
            return original(path, *args, **kwargs)

        with patch.object(Path, "mkdir", contested_mkdir), self.assertRaises(RuntimeError):
            configure(self.package, {})
        self.assertEqual(target.read_bytes(), b"unrelated")

    def test_stale_work_paths_are_not_profile_defaults(self):
        configure = runpy.run_path(str(ROOT / HELPER))["_configure_portable_environment"]
        for google in (False, True):
            local = self.package / "antigravity" if google else self.package
            with self.subTest(google=google):
                stale = local / "work/notes"
                env = {key: str(stale) for key in
                       ("HOME", "TEMP", "TMP", "TMPDIR", "ProgramData", "XDG_CACHE_HOME",
                        "XDG_DATA_HOME", "PIP_CACHE_DIR", "PYTHONUSERBASE", "PYTHONPYCACHEPREFIX")}
                session = local / "tmp"
                if google:
                    session /= "a" * 32
                    env.update(ANTIGRAVITY_PORTABLE_ROOT=str(self.package),
                               ANTIGRAVITY_PORTABLE_HOME=str(local / "home"), TEMP=str(session))
                configure(self.package, env)
                self.assertFalse(stale.exists())
                self.assertNotIn("ProgramData", env)
                self.assertEqual(env["PIP_CACHE_DIR"], str(local / "cache/pip"))
                self.assertEqual(env["XDG_CACHE_HOME"], str(local / "cache/xdg"))
                for key in ("TEMP", "TMP", "TMPDIR"):
                    self.assertEqual(env[key], str(session))

    def test_early_help_uses_the_public_command_not_the_dispatch_helper(self):
        for mode, args, usage in (
            ("pip", [], b"pip <command>"),
            ("pip", ["--help"], b"pip <command>"),
            ("pip3", ["install", "--help"], b"pip3 install "),
            ("pip", ["cache", "--help"], b"pip cache dir"),
        ):
            with self.subTest(mode=mode, args=args):
                text, _ = self.real_pip(*args, mode=mode)
                self.assertIn(usage, text)
                self.assertNotIn(b"portable-python-cli.py", text)

    def test_preserve_valid_local_report_and_remove_stale_environment(self):
        inside, report = self.package / "installation", self.package / "approved-report.json"
        before = set(self.foreign.iterdir())
        _, flags = self.real_pip(
            "install", *RESTRICTIONS, "--target", inside, "--report", report, self.wheel,
            env={"PIP_TARGET": str(self.foreign / "outside"),
                 "PIP_REPORT": str(self.foreign / "outside-report.json"),
                 "PIP_BUILD_TRACKER": str(self.foreign / "outside-build-tracker")},
        )
        self.assertEqual((inside / MODULE).read_bytes(), MARKER)
        self.assertEqual(json.loads(report.read_bytes())["install"][0]["metadata"]["name"], "portable-qa-marker")
        self.assertEqual(flags, {"PIP_TARGET": False, "PIP_REPORT": False,
                                 "PIP_NO_INDEX": True, "PIP_BUILD_TRACKER": False})
        self.assertEqual(set(self.foreign.iterdir()), before)

    def test_pip_parser_checks_abbreviations_and_distinct_cli_modes(self):
        local = self.package / "place"
        candidate = [
            ["install", "--tar=" + str(self.foreign / "bad-target"), self.wheel],
            ["install", "--target", local, "--rep=" + str(self.foreign / "bad-report"), self.wheel],
            ["download", "-d", self.foreign / "bad-download", self.wheel],
            ["--cache-dir", self.foreign / "bad-cache", "cache", "dir"],
            ["--pyth=" + sys.executable, "--version"],
            ["install", "--user", self.wheel],
        ]
        before = set(self.foreign.iterdir())
        for args in candidate:
            with self.subTest(args=[str(x) for x in args]):
                self.real_pip(*args, expected=3)
        self.assertFalse(local.exists())
        self.assertEqual(set(self.foreign.iterdir()), before)

    def test_linked_report_does_not_modify_its_other_name(self):
        sentinel = self.foreign / "sentinel"
        sentinel.write_bytes(b"do not change")
        linked = self.package / "existing-report.json"
        try:
            os.link(sentinel, linked)
        except OSError as exc:
            self.skipTest("Hardlink fixture unavailable: " + type(exc).__name__)
        self.real_pip("install", *RESTRICTIONS, "--target", self.package / "untouched", "--report",
                      linked, self.wheel, expected=3)
        self.assertEqual(sentinel.read_bytes(), b"do not change")

    def test_platform_path_spelling_before_normalization(self):
        helpers = runpy.run_path(str(ROOT / HELPER))
        check = helpers["_check_pip_path_spelling"]
        for raw in (r"C:\Package\sub\..\report.json", r"C:\Package\out. ",
                    r"C:\Package\out.json:stream", r"C:\Package\CON .txt",
                    r"C:\Package\LPT¹.txt", r"C:report.json", r"\report.json",
                    r"\\?\C:\Package\report.json", r"\\.\C:\Package\report.json"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                check(raw, PureWindowsPath(raw))
        for raw in (r"C:\Portable Package\work\report.json", r".\中文報告.json",
                    r"\\server\share\Portable\report.json"):
            with self.subTest(raw=raw):
                check(raw, PureWindowsPath(raw))

    def test_report_rejects_parent_alias_and_linked_literal_home(self):
        self.real_pip("install", *RESTRICTIONS, "--target", self.package / "untouched",
                      "--report", "unused/../report.json", self.wheel, expected=3)
        try:
            (self.package / "~").symlink_to(self.foreign, target_is_directory=True)
        except OSError as exc:
            self.skipTest("Directory symlink fixture unavailable: " + type(exc).__name__)
        self.real_pip("install", *RESTRICTIONS, "--target", self.package / "untouched",
                      "--report", "~/reported.json", self.wheel, expected=3)
        self.assertFalse((self.foreign / "reported.json").exists())

    def test_relative_report_inside_package_remains_supported(self):
        self.real_pip("install", *RESTRICTIONS, "--target", "relative-install",
                      "--report", "./relative-report.json", self.wheel)
        self.assertEqual((self.package / "relative-install" / MODULE).read_bytes(), MARKER)
        self.assertTrue((self.package / "relative-report.json").is_file())

    def test_explicit_packaged_cache_mode_and_stdout_are_preserved(self):
        cache = self.package / "explicit-cache"
        text, _ = self.real_pip("--isolated", "--cache-dir", cache, "cache", "dir", mode="pip3.14")
        reported = [os.path.normcase(os.path.normpath(line))
                    for line in text.decode("utf-8").splitlines() if not line.startswith("QA_ENV=")]
        self.assertIn(os.path.normcase(os.path.normpath(cache)), reported)
        text, _ = self.real_pip("install", *RESTRICTIONS, "--target", self.package / "report-test",
                                "--report", "-", self.wheel)
        self.assertIn(b'"portable-qa-marker"', text)

    def test_maintenance_direct_module_bypasses_only_the_new_shim(self):
        sandbox = self.package / "maintenance-state"
        sandbox.mkdir()
        explicit = {k: str(sandbox) for k in
                    ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "PIP_CACHE_DIR")}
        explicit.update(PIP_CONFIG_FILE=os.devnull, PIP_REPORT=str(self.foreign / "unexpected-report"))
        installed = sandbox / "site"
        self.real_pip("--isolated", "--cache-dir", sandbox, "install", "--no-index",
                      *RESTRICTIONS, "--only-binary=:all:", "--target", installed, self.wheel,
                      env=explicit, mode="maintenance")
        self.assertEqual((installed / MODULE).read_bytes(), MARKER)
        self.assertFalse((self.foreign / "unexpected-report").exists())


if __name__ == "__main__":
    unittest.main()
