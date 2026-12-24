"""Read-only Windows validation. No credentials, release, or upload."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


def main():
    temp = Path(os.environ['RUNNER_TEMP'])
    out = subprocess.check_output([sys.executable, '-I', '-B', '-X', 'utf8',
                                   'tool/package-release.py', '--ai-development', '--version', 'r3', '--owner-only'])
    meta = json.loads(out)
    if meta['source_commit'] != os.environ['GITHUB_SHA']:
        raise ValueError('unexpected source')
    archive = Path(meta['archive'])
    manifest = json.loads(Path(meta['manifest']).read_bytes())
    if (manifest['package_kind'] != 'owner-local'
            or any(name.split('/')[0] in {'work','cache','tmp','logs','data','extensions'} for name in manifest['files'])):
        raise RuntimeError('Unexpected R3 package state')
    print('OWNER_INVENTORY',manifest['inventory_sha256'])
    stage = runpy.run_path('ci/ai-windows/google-account-recovery.py')['stage']
    root = stage(archive, temp / '移动 R3', meta['archive_sha256'])
    # Compare extracted bytes to the checked-out source, including the
    # owner-specific README and the legacy presets retained for migration.
    package = runpy.run_path('tool/package-release.py')
    members = set(package['SETTINGS_DELTA']) | {'run-ai.ps1', 'run-antigravity.ps1'}
    for member in sorted(members):
        source = Path(package['OWNER_MAP'].get(member,member))
        if (root / member).read_bytes() != source.read_bytes():
            raise ValueError('R3 package mismatch ' + member)
    # The actual BAT must inspect a clean extraction without creating work,
    # HOME/state/cache, or scanning the Windows runner's real profile.
    win_cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    names = {p.name for p in root.iterdir()}
    scan = subprocess.run([str(win_cmd), "/d", "/v:off", "/c", "检查隔离.bat", "-PackageOnly"],
                          cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    expected = (b"PACKAGE_PROFILES=VALID_STATIC", b"PACKAGE_PATH_SNAPSHOT=READ_ONLY_FIXED_PATHS_ONLY",
                b"HOST_RESIDUE_SCOPE=NOT_SCANNED", b"PACKAGE_CHECK=OK")
    if scan.returncode or any(x not in scan.stdout for x in expected) or names != {p.name for p in root.iterdir()}:
        raise RuntimeError("Read-only packaged inspection failed on pristine tree")
    print("R3_PACKAGED_ISOLATION_READONLY_FIRST_RUN=PASS")
    # The clean ZIP must not include a workspace. Reproduce the first
    # launcher's empty-directory bootstrap before resolving workspace=".".
    (root / 'work').mkdir()
    profiles = runpy.run_path(str(root/'system/preferences.py'))
    for name in ('codex','antigravity','network'):
        profiles['load'](name, root)
    print('PASS extracted profile defaults and source comparison',len(members))
    host = temp / 'r3-empty'
    host.mkdir()
    with open(os.environ['GITHUB_ENV'], 'a', encoding='utf8') as env:
        print(f'AI_ROOT={root}\nAI_VERIFIED_ARCHIVE={archive}\nPROBE_EMPTY_HOME={host}', file=env)
    print(meta['source_commit'], meta['file_count'], meta['archive_sha256'])


if __name__ == '__main__':
    main()
