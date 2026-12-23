"""Same Windows account; only one encrypted file survives a disposable original."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile


CHILD = r"""
import os, runpy, sys
from pathlib import Path
helper, root, op, current = sys.argv[1:]
b = runpy.run_path(helper)
root = Path(root)
assert Path(os.environ['USERPROFILE']) == root / 'antigravity/home'
assert Path(os.environ['GEMINI_HOME']) == root / 'antigravity/home/.gemini'
actor = b['AccountBackup'](root)
if op == 'export':
    actor.export(current, lambda: 0)
elif op == 'restore':
    actor.restore(current, lambda: 1)
elif op == 'active':
    try:
        actor.restore(current, lambda: 0)
    except b['BackupError'] as e:
        assert 'AGY-BACKUP-STATUS' in str(e)
    else:
        raise AssertionError('Existing account was not protected')
elif op == 'on_disk':
    def must_not_consult_status():
        raise AssertionError('Local native slot should be protected before status')
    try:
        actor.restore(current, must_not_consult_status)
    except b['BackupError'] as e:
        assert 'AGY-BACKUP-EXISTS' in str(e)
    else:
        raise AssertionError('Existing native slot was not protected')
"""

PROFILE = "antigravity/home/.gemini/antigravity-cli"
SLOT = "antigravity-oauth-token"
INERT = b"DPAPI fixture native slot; no actual Google account"
EXISTING = b"disposable existing credential marker"
BOX = "data/antigravity/auth/auth-google-antigravity.dat"


def fixture(parent, name, checkout):
    p = parent / name
    (p / PROFILE).mkdir(parents=True)
    (p / "home").mkdir()
    (p / BOX).parent.mkdir(parents=True)
    (p / "tool").mkdir()
    shutil.copyfile(checkout / "tool/portable-reset.py", p / "tool/portable-reset.py")
    return p


def call(root, checkout, op):
    local = dict(os.environ)
    for key, rel in {"HOME": "home", "USERPROFILE": "home", "APPDATA": "appdata/roaming",
                     "LOCALAPPDATA": "appdata/local", "PROGRAMDATA": "appdata/program",
                     "GEMINI_HOME": "home/.gemini", "TEMP": "tmp/session", "TMP": "tmp/session"}.items():
        chosen = root / "antigravity" / rel
        chosen.mkdir(parents=True, exist_ok=True)
        local[key] = str(chosen)
    current = json.loads((checkout / "cores/antigravity/antigravity-core.json").read_bytes())["version"]
    r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", CHILD,
                        str(checkout / "tool/antigravity/backup.py"), str(root), op, current],
                       env=local, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
    if r.returncode:
        raise RuntimeError(f"Native backup unit operation {op!r} failed: {r.stderr.decode('utf-8', errors='replace')}")


def exercise(checkout, operation):
    with tempfile.TemporaryDirectory(prefix="agy-original-removed-") as d:
        temp = Path(d)
        source = fixture(temp, "拋棄原包", checkout)
        (source / PROFILE / SLOT).write_bytes(INERT)
        operation(source, checkout, "export")
        # Move exactly one encrypted file out; do not keep the old profile,
        # old home/session/cache or any duplicate ciphertext in the old tree.
        staged = temp / "carry"
        staged.mkdir()
        isolated_file = staged / "auth-google-antigravity.dat"
        os.replace(source / BOX, isolated_file)
        assert list(staged.iterdir()) == [isolated_file]
        assert INERT not in isolated_file.read_bytes()
        shutil.rmtree(source)
        assert not source.exists()
        assert set(temp.iterdir()) == {staged}

        target = fixture(temp, "乾淨新版", checkout)
        os.replace(isolated_file, target / BOX)
        assert not list(staged.iterdir())
        operation(target, checkout, "active")
        assert not (target / PROFILE / SLOT).exists()
        (target / PROFILE / SLOT).write_bytes(EXISTING)
        operation(target, checkout, "on_disk")
        assert (target / PROFILE / SLOT).read_bytes() == EXISTING
        (target / PROFILE / SLOT).unlink()
        operation(target, checkout, "restore")
        assert (target / PROFILE / SLOT).read_bytes() == INERT
        assert not (target / "home/.agy-google-restore.pending").exists()
        assert not source.exists()


def main(checkout):
    assert os.name == "nt", "Real Windows is required; this is not a portable stub"
    exercise(checkout, call)
    print("WINDOWS_GOOGLE_BACKUP_ORIGINAL_GONE=PASS original_absent=true carried_files=1"
          " current_user_dpapi=true existing_login_preserved=true no_real_account=true")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
