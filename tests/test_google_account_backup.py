"""No account/network. Synthetic native files; optional real Windows DPAPI."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
B = runpy.run_path(str(ROOT / "tool/antigravity/backup.py"))
Backup, Error = B["AccountBackup"], B["BackupError"]
PROFILE, BOX, PENDING = (B[n] for n in ("PROFILE", "BOX", "PENDING"))
SLOTS = B["SLOTS"]
CURRENT = json.loads((ROOT/"cores/antigravity/antigravity-core.json").read_bytes())["version"]
DEMOS = {SLOTS[0]: b"inert Google fixture - no account", SLOTS[1]: b"second inert native slot"}


def synthetic(data, export):
    if export:
        return b"INERT-TEST:" + bytes(c ^ 147 for c in data)
    if not data.startswith(b"INERT-TEST:"):
        raise Error("wrong synthetic fixture")
    return bytes(c ^ 147 for c in data[11:])


def forbidden():
    raise AssertionError("must not call official status while continuing a transaction")


class AccountBackupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="agy-account-backup-")
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.src = self.tree("旧包")
        self.dst = self.tree("新包")
        self.source = Backup(self.src, protect=synthetic)
        self.receiver = Backup(self.dst, protect=synthetic)
        for name, raw in DEMOS.items():
            (self.src / PROFILE / name).write_bytes(raw)

    def tree(self, name):
        root = self.temp / name
        (root / PROFILE / "antigravity-cli").mkdir(parents=True)
        (root / "home").mkdir()
        (root / BOX).parent.mkdir(parents=True)
        (root / "tool").mkdir()
        shutil.copyfile(ROOT / "tool/portable-reset.py", root / "tool/portable-reset.py")
        return root

    def carry(self, version="1.5.29"):
        self.source.export(version, lambda: 0)
        value = (self.src / BOX).read_bytes()
        (self.dst / BOX).write_bytes(value)
        return value

    def test_current_cli_refusal_order_and_unknown_version(self):
        self.assertIn(CURRENT, B["VERSIONS"])
        with self.assertRaisesRegex(Error, "AGY-BACKUP-STATUS"):
            self.source.export(CURRENT, lambda: 1)
        with self.assertRaisesRegex(Error, "AGY-BACKUP-MISSING"):
            self.receiver.restore(CURRENT, forbidden)
        with self.assertRaisesRegex(Error, "AGY-BACKUP-FORMAT"):
            self.receiver.restore("999.999.999", forbidden)
        with self.assertRaisesRegex(Error, "AGY-BACKUP-SLOTS"):
            self.source.export("999.999.999", lambda: 0)
        self.assertFalse((self.src / BOX).exists())

    def test_one_file_transfers_every_supported_source_to_current_without_other_state(self):
        (self.src / PROFILE / "antigravity-cli/settings.json").write_bytes(b"other settings")
        for version in sorted(B["VERSIONS"]):
            with self.subTest(version=version):
                raw = self.carry(version)
                self.assertTrue(raw.startswith(B["MAGIC"]))
                self.assertNotIn(b"inert Google", raw)
                self.receiver.restore(CURRENT, lambda: 1)
                self.assertFalse((self.dst / PENDING).exists())
                self.assertFalse((self.dst / PROFILE / "antigravity-cli/settings.json").exists())
                self.assertEqual((self.dst / BOX).read_bytes(), raw)
                for slot, content in DEMOS.items():
                    self.assertEqual((self.dst / PROFILE / slot).read_bytes(), content)
                    (self.dst / PROFILE / slot).unlink()
                (self.src / BOX).unlink()
                (self.dst / BOX).unlink()

    def test_previous_box_and_conflicting_new_box(self):
        contents = self.carry()
        old = self.dst / B["LEGACY_BOX"]
        old.write_bytes(contents)
        with self.assertRaisesRegex(Error, "CONFLICT"):
            self.receiver.restore(CURRENT, forbidden)
        self.assertEqual(old.read_bytes(), contents)
        self.assertEqual((self.dst / BOX).read_bytes(), contents)
        (self.dst / BOX).unlink()
        self.receiver.restore(CURRENT, lambda: 1)
        self.assertFalse(old.exists())
        self.assertEqual((self.dst / BOX).read_bytes(), contents)

    def test_export_never_overwrites_and_refuses_unknown_login(self):
        with self.assertRaises(Error):
            self.source.export("1.6.0", lambda: 2)
        original = self.carry()
        with self.assertRaises(Error):
            self.source.export("1.6.0", lambda: 0)
        self.assertEqual((self.src / BOX).read_bytes(), original)
        self.assertEqual((self.src / PROFILE / SLOTS[0]).read_bytes(), DEMOS[SLOTS[0]])

    def test_refuse_existing_keyring_login_or_any_local_native_slot(self):
        self.carry()
        with self.assertRaises(Error):
            self.receiver.restore("1.6.0", lambda: 0)
        self.assertFalse((self.dst / PROFILE / SLOTS[0]).exists())
        for value in (b"", b"existing isolated account sample"):
            fixture = self.dst / PROFILE / SLOTS[0]
            fixture.write_bytes(value)
            with self.assertRaises(Error):
                self.receiver.restore("1.6.0", forbidden)
            self.assertEqual(fixture.read_bytes(), value)
        self.assertFalse((self.dst / PENDING).exists())

    def test_missing_corrupt_wrong_schema_or_other_user_does_not_install(self):
        with self.assertRaises(Error):
            self.receiver.restore("1.6.0", forbidden)
        for value in (b"not the format",
                      B["MAGIC"] + synthetic(b'{"format":2}', True),
                      B["MAGIC"] + synthetic(b'{"format":1,"core":"1.0.0","slots":{"bad":"NA=="}}', True)):
            (self.dst / BOX).write_bytes(value)
            with self.assertRaises(Error):
                self.receiver.restore("1.6.0", forbidden)
        with self.assertRaises(Error):
            self.receiver.restore("unknown", forbidden)
        (self.src / BOX).unlink(missing_ok=True)
        self.carry()
        new_account = Backup(self.dst, protect=lambda *_: (_ for _ in ()).throw(Error("different protector")))
        with self.assertRaises(Error):
            new_account.restore("1.6.0", forbidden)
        self.assertFalse((self.dst / PROFILE / SLOTS[0]).exists())

    def test_resume_a_crash_only_with_original_box_and_exact_slots(self):
        raw = self.carry()
        self.receiver.create(self.dst / PENDING, hashlib.sha256(raw).hexdigest().encode("ascii"))
        self.receiver.create(self.dst / PROFILE / SLOTS[0], DEMOS[SLOTS[0]])
        (self.dst / BOX).write_bytes(raw + b"x")
        with self.assertRaises(Error):
            self.receiver.restore("1.6.0", forbidden)
        self.assertTrue((self.dst / PENDING).exists())
        self.assertFalse((self.dst / PROFILE / SLOTS[1]).exists())
        (self.dst / BOX).write_bytes(raw)
        self.receiver.restore("1.6.0", forbidden)
        self.assertFalse((self.dst / PENDING).exists())
        self.assertEqual((self.dst / PROFILE / SLOTS[1]).read_bytes(), DEMOS[SLOTS[1]])

    def test_install_failure_removes_only_this_transaction_writes(self):
        data = self.carry()
        create = self.receiver.create
        def failing(dest, payload):
            if dest == self.dst / PROFILE / SLOTS[1]:
                raise OSError("synthetic access error")
            return create(dest, payload)
        with patch.object(self.receiver, "create", side_effect=failing), self.assertRaises(OSError):
            self.receiver.restore(CURRENT, lambda: 1)
        self.assertEqual((self.dst / BOX).read_bytes(), data)
        self.assertFalse((self.dst / PROFILE / SLOTS[0]).exists())
        self.assertFalse((self.dst / PENDING).exists())

    @unittest.skipUnless(os.name == "nt", "actual Windows DPAPI / NTFS")
    def test_real_windows_dpapi_roundtrip_private_slot_on_same_user(self):
        code = """
import runpy, sys
from pathlib import Path
from os import environ
helper, package, operation, current = sys.argv[1:]
data = runpy.run_path(helper)
caller = data['AccountBackup'](Path(package))
assert Path(environ['USERPROFILE']) == Path(package) / 'antigravity/home'
if operation == 'export':
    caller.export('1.5.29', lambda: 0)
else:
    caller.restore(current, lambda: 1)
"""
        def run_in_portable_home(package, operation):
            private = package / "antigravity"
            local = dict(os.environ)
            for key, relative in {"HOME": "home", "USERPROFILE": "home", "APPDATA": "appdata/roaming",
                                  "LOCALAPPDATA": "appdata/local", "PROGRAMDATA": "appdata/program",
                                  "GEMINI_HOME": "home/.gemini", "TEMP": "tmp/session", "TMP": "tmp/session"}.items():
                chosen = private / relative
                chosen.mkdir(parents=True, exist_ok=True)
                local[key] = str(chosen)
            run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code,
                                  str(ROOT / "tool/antigravity/backup.py"), str(package), operation, CURRENT],
                                 env=local, stdin=subprocess.DEVNULL, capture_output=True, timeout=35)
            self.assertEqual(run.returncode, 0, "DPAPI operation failed in separate projected portable home: " + operation)
        run_in_portable_home(self.src, "export")
        raw = (self.src / BOX).read_bytes()
        self.assertNotIn(DEMOS[SLOTS[0]], raw)
        (self.dst / BOX).write_bytes(raw)
        run_in_portable_home(self.dst, "restore")
        self.assertEqual((self.dst / PROFILE / SLOTS[0]).read_bytes(), DEMOS[SLOTS[0]])
        self.assertFalse((self.dst / PENDING).exists())
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        args = "$a=Get-Acl -LiteralPath $env:AGY_TEST_OWNED_FILE; " \
               "$u=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value; " \
               "$s=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])" \
               " | ForEach-Object { $_.IdentityReference.Value } | Sort-Object); " \
               "if (!$a.AreAccessRulesProtected -or $s.Count -ne 2 -or 'S-1-5-18' -cnotin $s -or $u -cnotin $s) { exit 2 }"
        for path in (self.src / BOX, self.dst / PROFILE / SLOTS[0]):
            got = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", args],
                                 env=dict(os.environ, AGY_TEST_OWNED_FILE=str(path)),
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=25)
            self.assertEqual(got.returncode, 0, "new backup/native file ACL is not exactly current user + SYSTEM")
        print("WINDOWS_GOOGLE_DPAPI_ROUNDTRIP=PASS same Windows user across two projected homes, restricted ACL; no account")


if __name__ == "__main__":
    unittest.main()
