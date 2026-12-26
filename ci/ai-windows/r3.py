"""Read-only Windows validation. No credentials, release, or upload."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys


def pristine(root, temp, manifest):
    """Check the same factory state on 01 candidates and 02 packages before first launch."""
    package = runpy.run_path('tool/package-release.py')
    if any(name.split('/')[0] in {'work','cache','tmp','logs','data','extensions','login_json'}
           and name not in package['FACTORY'] and name != 'login_json/.gitkeep' for name in manifest['files']):
        raise RuntimeError('Unexpected R3 package state')
    # Compare extracted bytes to the checked-out source, including the
    # owner-specific README and the legacy presets retained for migration.
    members = set(package['settings_delta'](Path.cwd())) | set(package['usability_delta'](Path.cwd())) | {'run-ai.ps1', 'run-antigravity.ps1'}
    for member in sorted(members):
        source = Path(package['OWNER_MAP'].get(member,member))
        if (root / member).read_bytes() != source.read_bytes():
            raise ValueError('R3 package mismatch ' + member)
    api = (root / "config/api.env").read_text(encoding="utf-8-sig")
    if [s.strip() for s in api.splitlines() if s.strip() and not s.lstrip().startswith("#")] != [
            "base_url =", "api_key =", "model ="]:
        raise ValueError("API template must be blank")
    # The actual BAT must inspect a clean extraction without creating work,
    # HOME/state/cache, or scanning the Windows runner's real profile.
    win_cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    # Include both streams, lengths and a bounded receipt for failures. The
    # smoke only uses an owner-verified factory ZIP, never an account tree.
    def snapshot():
        found = {}
        for p in root.rglob("*"):
            meta = p.lstat()
            found[p.relative_to(root).as_posix()] = (meta.st_mode, meta.st_size, meta.st_mtime_ns)
        return found

    command = [str(win_cmd), "/d", "/v:off", "/c", "检查隔离.bat", "-PackageOnly"]
    names = snapshot()
    outside = temp / "r3-isolation-host-fixture"
    outside.mkdir()
    launch_env = dict(os.environ)
    launch_env.update({k: str(outside) for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                               "PROGRAMDATA", "ALLUSERSPROFILE", "TEMP", "TMP", "TMPDIR")})
    scan = subprocess.run(command, cwd=root, env=launch_env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=120)
    untouched_fixture = not any(outside.iterdir())
    expected = (b"PACKAGE_PROFILES=VALID_STATIC", b"PACKAGE_PATH_SNAPSHOT=READ_ONLY_FIXED_PATHS_ONLY",
                b"HOST_RESIDUE_SCOPE=NOT_SCANNED", b"PACKAGE_CHECK=OK")
    scan_output = scan.stdout + scan.stderr
    after = snapshot()
    failed = bool(scan.returncode or any(x not in scan_output for x in expected) or names != after or not untouched_fixture)
    print(f"R3_PACKAGED_ISOLATION_READONLY_FIRST_RUN={'FAIL' if failed else 'PASS'} "
          f"exit={scan.returncode} host_fixture_unchanged={untouched_fixture} "
          f"added={sorted(after.keys() - names.keys())[:12]} removed={sorted(names.keys() - after.keys())[:12]} "
          f"changed={sorted(x for x in names.keys() & after.keys() if names[x] != after[x])[:12]}", flush=True)
    if failed:
        print("PRISTINE_MISSING_MARKERS", [x.decode() for x in expected if x not in scan_output], flush=True)
        for line in scan_output.decode("utf-8", errors="replace").splitlines():
            if re.match(r"^(?:PACKAGE_|HOST_|CODEX_CORE=|ANTIGRAVITY_CORE=|SHARED_RUNTIME|PDF_CPP_RUNTIME=|.*Safety stop)", line):
                print("PRISTINE", line[:240], flush=True)
        if scan.stderr:
            diagnosis = scan.stderr.decode("utf-8", errors="replace").replace(str(root), "<package>")
            print("PRISTINE_STDERR", diagnosis[-1800:], flush=True)

    if failed:
        raise RuntimeError("Windows factory isolation failed")
    # The clean ZIP must not include a workspace. Reproduce the first
    # launcher's empty-directory bootstrap before resolving workspace=".".
    (root / 'work').mkdir()
    profiles = runpy.run_path(str(root/'system/preferences.py'))
    for name in ('codex','antigravity','network'):
        profiles['load'](name, root)
    print('PASS extracted profile defaults and source comparison',len(members))


def main():
    temp = Path(os.environ['RUNNER_TEMP'])
    out = subprocess.check_output([sys.executable, '-I', '-B', '-X', 'utf8',
                                   'tool/package-release.py', '--ai-development', '--version', 'r3', '--owner-only'])
    meta = json.loads(out)
    if meta['source_commit'] != os.environ['GITHUB_SHA']:
        raise ValueError('unexpected source')
    archive = Path(meta['archive'])
    manifest = json.loads(Path(meta['manifest']).read_bytes())
    if manifest['package_kind'] != 'owner-local':
        raise RuntimeError('Unexpected R3 package state')
    print('OWNER_INVENTORY',manifest['inventory_sha256'])
    stage = runpy.run_path('ci/ai-windows/google-account-recovery.py')['stage']
    root = stage(archive, temp / '移动 R3', meta['archive_sha256'])
    pristine(root, temp, manifest)
    # Separate, disposable tool overlay. This run exercises new official
    # binaries without installing them in the checkout or rebinding R3 pins.
    candidate = None
    if os.environ.get("R3_TOOL_PROBE") == "1":
        candidate = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "ci/ai-upgrade/qualify-tools.py",
             "--archive", str(archive), "--sha256", meta["archive_sha256"],
             "--component","adb","--component","browser"], timeout=1200).returncode
    if candidate:
        raise RuntimeError(f"Windows tool candidate failed: {candidate}")
    host = temp / 'r3-empty'
    host.mkdir()
    with open(os.environ['GITHUB_ENV'], 'a', encoding='utf8') as env:
        print(f'AI_ROOT={root}\nAI_VERIFIED_ARCHIVE={archive}\nPROBE_EMPTY_HOME={host}', file=env)
        print(f'AI_VERIFIED_MANIFEST={meta["manifest"]}\nAI_VERIFIED_ARCHIVE_SHA256={meta["archive_sha256"]}',
              file=env)
    print(meta['source_commit'], meta['file_count'], meta['archive_sha256'])


if __name__ == '__main__':
    main()
