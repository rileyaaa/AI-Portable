"""Drive the real Windows BAT under ConPTY. Stop before authentication."""
import os
from pathlib import Path
import runpy
import tempfile


def main():
    root = Path(os.environ['AI_ROOT']).resolve()
    if (os.name != 'nt' or os.environ.get('GITHUB_ACTIONS') != 'true' or
            root != Path(os.environ['GITHUB_WORKSPACE']).resolve()):
        raise RuntimeError('Disposable Windows checkout required')
    harness = runpy.run_path(str(root/'ci/ai-windows/public-launchers.py'))
    prefs = root/'antigravity/home/menu.json'
    if prefs.exists():
        raise AssertionError('Unexpected persistent settings')
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as tmp:
        env = harness['fixture_environment'](Path(tmp))
        with harness['Console'](root, env, columns=220, codepage=950) as terminal:
            terminal.need('AI Portable')
            for visit in range(2):
                terminal.send('２')
                terminal.need('历史与账号管理')
                snapshot = (prefs.read_bytes(),prefs.stat().st_mtime_ns)
                if visit and snapshot != saved:
                    raise AssertionError('Google changed saved settings on second launch')
                saved = snapshot
                terminal.send('1')
                terminal.need('YOLO')
                terminal.send('2')
                terminal.need('启用代理')
                terminal.send('0')
                terminal.need('AI Portable')
            for mode in ('1','2','3'):
                terminal.send('１')
                terminal.need('请选择登录方式')
                terminal.send('1')
                terminal.need('YOLO（全权限）')
                terminal.send(mode)
                terminal.need('使用代理')
                terminal.send('0')
                terminal.need('AI Portable')
            terminal.send('0')
            terminal.finish()
        if list(Path(tmp).iterdir()):
            raise AssertionError('Unexpected host writes')
    print('PASS ConPTY: Google first/repeat, Codex three modes, cancel before network, restore code page')


if __name__ == '__main__':
    main()
