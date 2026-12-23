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
    stage = runpy.run_path('ci/ai-windows/google-account-recovery.py')['stage']
    root = stage(archive, temp / '移动 R3', meta['archive_sha256'])
    for member in ('config/codex.toml','config/antigravity.toml','config/network.toml',
                   'system/codex.ps1','system/public-web.js','system/preferences.py'):
        if (root / member).read_bytes() != Path(member).read_bytes():
            raise ValueError('R3 package mismatch ' + member)
    host = temp / 'r3-empty'
    host.mkdir()
    with open(os.environ['GITHUB_ENV'], 'a', encoding='utf8') as env:
        print(f'AI_ROOT={root}\nAI_VERIFIED_ARCHIVE={archive}\nPROBE_EMPTY_HOME={host}', file=env)
    print(meta['source_commit'], meta['file_count'], meta['archive_sha256'])


if __name__ == '__main__':
    main()
