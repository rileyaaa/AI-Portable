"""Both adapters share a read-only ADB check. Never launch a native device tool."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


guard = module("portable_guard", "tool/portable-adb.py")
menu = module("portable_guard_menu", "tool/antigravity/menu.py")


class AdbPreflightTest(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "tmp"
        guard.ordinary(scratch, True, allow_missing=True)
        scratch.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(prefix="adb-layout-", dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "雙 AI"
        self.root.mkdir()

    def profile(self, google):
        home = self.root / ("antigravity/home" if google else "home-runtime")
        temp = self.root / ("antigravity/tmp" if google else "tmp") / ("ab" * 16)
        android = home / ".android"
        tools = self.root / "tool/android/platform-tools"
        for path in (android, temp, tools):
            path.mkdir(exist_ok=True, parents=True)
        env = dict(HOME=str(home), USERPROFILE=str(home), TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
                   ANDROID_SDK_HOME=str(home), ANDROID_USER_HOME=str(android), ADB_VENDOR_KEYS=str(android / "adbkey"))
        if google:
            env.update(ANTIGRAVITY_PORTABLE_ROOT=str(self.root), ANTIGRAVITY_PORTABLE_HOME=str(home),
                       ANTIGRAVITY_PORTABLE_ANDROID_TOOLS=str(tools), ANDROID_ADB_LOG_PATH=str(temp / "adb.log"))
        else:
            env["CODEX_INSTALL_DIR"] = str(self.root)
        return home, temp, env

    def test_isolated_homes_and_temp_without_native_launch(self):
        codex, codex_tmp, codex_env = self.profile(False)
        google, temp, env = self.profile(True)
        self.assertEqual(guard.validate_local(self.root, codex_env, codex_tmp), codex)
        self.assertEqual(guard.validate_local(self.root, env, temp), google)
        for key in ("HOME", "USERPROFILE", "ANTIGRAVITY_PORTABLE_ROOT", "ANTIGRAVITY_PORTABLE_HOME",
                    "ANTIGRAVITY_PORTABLE_ANDROID_TOOLS", "ANDROID_USER_HOME", "ANDROID_SDK_HOME",
                    "ADB_VENDOR_KEYS", "ANDROID_ADB_LOG_PATH", "TMP", "TMPDIR", "CODEX_HOME",
                    "CODEX_INSTALL_DIR", *guard.STRIP):
            with self.subTest(key=key), self.assertRaises(ValueError):
                guard.validate_local(self.root, {**env, key: str(codex)}, temp)
        for missing in ("ANTIGRAVITY_PORTABLE_ROOT", "ANDROID_ADB_LOG_PATH"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                guard.validate_local(self.root, {k: v for k, v in env.items() if k != missing}, temp)
        with self.assertRaises(ValueError):
            guard.validate_local(self.root, env, codex_tmp)
        with self.assertRaises(ValueError):
            guard.validate_local(self.root, dict(env, TEMP=str(codex_tmp), TMP=str(codex_tmp),
                                 TMPDIR=str(codex_tmp), ANDROID_ADB_LOG_PATH=str(codex_tmp / "adb.log")), codex_tmp)
        with self.assertRaises(ValueError):
            guard.validate_local(self.root, {**codex_env, "ANTIGRAVITY_PORTABLE_ROOT": str(self.root)}, codex_tmp)
        self.assertFalse(list((google / ".android").iterdir()))
        self.assertFalse(list((codex / ".android").iterdir()))

    def test_dll_pair_is_checked_without_starting_adb(self):
        self.profile(True)
        directory = self.root / "tool/android/platform-tools"
        for name in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"):
            (directory / name).write_bytes((ROOT / "tool/android/platform-tools" / name).read_bytes())
        inventory = self.root / "tool/cli-versions.json"
        inventory.write_bytes((ROOT / "tool/cli-versions.json").read_bytes())
        with patch.object(subprocess, "run", side_effect=AssertionError):
            guard.checked_binary(self.root)
            for name in ("AdbWinApi.dll", "AdbWinUsbApi.dll"):
                path = directory / name
                intact = path.read_bytes()
                path.unlink()
                with self.subTest(missing=name), self.assertRaises(OSError):
                    guard.checked_binary(self.root)
                path.write_bytes(intact[:-1] + bytes([intact[-1] ^ 1]))
                with self.subTest(changed=name), self.assertRaises(ValueError):
                    guard.checked_binary(self.root)
                path.write_bytes(intact)
            guard.checked_binary(self.root)
            inventory.write_bytes(b'{"schemaVersion":1,"runtime_sha256":{}}')
            with self.assertRaises(ValueError):
                guard.checked_binary(self.root)

    def test_shared_binary_identity_and_guard_only(self):
        guard.checked_binary(ROOT)
        _, _, env = self.profile(True)
        (self.root / "tool/portable-adb.py").touch()
        (self.root / "tool/android/platform-tools/adb.exe").write_bytes(b"MZsample")
        with self.assertRaises(ValueError):
            guard.checked_binary(self.root)
        for code, label in ((3, b"BLOCKED_PROFILE"), (4, b"BLOCKED_NATIVE_UNVALIDATED")):
            output = b"ADB_GUARD=" + label + b" config=PASS temp=PASS native=NOT_RUN"
            with patch.object(menu.subprocess, "run", return_value=subprocess.CompletedProcess([], code, output + b"\r\n")) as run:
                self.assertEqual(menu.adb_preflight(self.root, env), output.decode())
                self.assertEqual(run.call_args.args[0], [str(self.root / "tool/python/python.exe"), "-I", "-B",
                                                         str(self.root / "tool/portable-adb.py"), "--check"])
                self.assertEqual(run.call_args.kwargs["env"], env)
            for rc, message in ((0, output), (2, output), (code, b""), (code, b"ADB_GUARD=REFUSED")):
                with patch.object(menu.subprocess, "run", return_value=subprocess.CompletedProcess([], rc, message)), \
                        self.assertRaises(menu.PortableError):
                    menu.adb_preflight(self.root, env)


if __name__ == "__main__":
    unittest.main()
