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
    exercise(root, harness)


def exercise(root, harness):
    # Called on a fresh, disposable checkout or freshly verified ZIP only.
    if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Windows CI fixture required")
    profiles = {p: p.read_bytes() for p in (root / "config").glob("*.toml")}
    prefs = root/'antigravity/home/menu.json'
    if prefs.exists():
        raise AssertionError('Unexpected persistent settings')
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as tmp:
        env = harness['fixture_environment'](Path(tmp))
        with harness['Console'](root, env, columns=220, codepage=950) as terminal:
            terminal.need('AI Portable')
            for visit, mode in enumerate(("1", "2", "3")):
                terminal.send('２')
                terminal.need('历史与账号管理')
                snapshot = (prefs.read_bytes(),prefs.stat().st_mtime_ns)
                if visit and snapshot != saved:
                    raise AssertionError('Google changed saved settings on second launch')
                saved = snapshot
                terminal.send('1')
                terminal.need('YOLO')
                terminal.send(mode)
                terminal.need('启用代理')
                terminal.send('0')
                terminal.need('AI Portable')
            # A fresh install must explain the missing API key before asking
            # for permissions. Cancel subsequent sessions before any connection.
            terminal.send('１')
            terminal.need('请选择登录方式')
            terminal.send('1')
            terminal.need('CODEX-API-KEY')
            terminal.need('AI Portable')
            api = root / 'config/api.env'
            original = api.read_bytes() if api.exists() else None
            fixture = (b"base_url = https://menu.invalid/v1\n"
                       b"api_key = inert-menu-fixture\nmodel = menu-fixture\n")
            try:
                api.write_bytes(fixture)
                for mode in ('1','2','3'):
                    terminal.send('１')
                    terminal.need('请选择登录方式')
                    terminal.send('1')
                    terminal.need('YOLO（全权限）')
                    terminal.send(mode)
                    terminal.need('使用代理')
                    terminal.send('0')
                    terminal.need('AI Portable')
                if api.read_bytes() != fixture:
                    raise AssertionError("Cancelled startup modified API settings")
            finally:
                if original is None:
                    api.unlink(missing_ok=True)
                else:
                    api.write_bytes(original)
            terminal.send('0')
            terminal.finish()
        if list(Path(tmp).iterdir()):
            raise AssertionError('Unexpected host writes')
    if any(p.read_bytes() != data for p, data in profiles.items()):
        raise AssertionError("Cancelled startup modified a launch profile")
    print("R3_MENU_CANCEL=PASS both providers, all three modes, profile preservation, no login")


if __name__ == '__main__':
    main()
