"""Complete a real Windows factory reset once a user-closed directory is reachable."""
from contextlib import contextmanager
import ctypes as c
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
DRIVER = "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def driver(stage, base):
    raw = stage["public_source"]("ci/ai-windows/public-launchers.py", DRIVER)
    batch = "清理缓存.bat"
    a = f'argv.extend(("{batch}", "-InteractiveMode", "-PreserveWork", "-CleanSkills"))'.encode()
    b = f'argv.extend(("{batch}", "-PreserveWork", "-PreservePlugins", "-PreserveSkills"))'.encode()
    check(raw.count(a) == 1, "test-only BAT invocation anchor did not match")
    source = base / "test-reset-after-release.py"
    source.write_bytes(raw.replace(a, b, 1))
    return runpy.run_path(str(source))


@contextmanager
def held(helpers, directory):
    from ctypes import wintypes as w
    k = helpers["k"]
    create = k.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    file = create(str(directory), 0x80000000, 3, None, 3, 0x02200000, None)
    check(file != w.HANDLE(-1).value, "test could not hold the disposable directory")
    try:
        yield
    finally:
        k.CloseHandle(file)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-reset-directory-release-", dir=os.environ["RUNNER_TEMP"]) as t:
        base = Path(t).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        helpers = driver(stage, base)
        env = dict(helpers["fixture_environment"](host), AI_PUBLIC_MIXED_RESET="1")
        env.pop("OPENAI_API_KEY", None)

        def fixture(name, data):
            leaf = root / name
            check(not leaf.exists(), "fixture conflicts with a stock release member")
            leaf.parent.mkdir(parents=True, exist_ok=True)
            leaf.write_bytes(data)
            return leaf

        cache = fixture("tmp/reset-test/old-runtime.log", b"temporary log")
        marker = fixture("logs/user-test-runtime.log", b"temporary application log")
        google_pref = fixture("antigravity/home/menu.json", b'{"model":"synthetic preference to reset"}')
        retained_values = {
            "tmp/user-test-tool.ps1": b"# synthetic script; never run",
            "work/user-test-project/readme.txt": b"test-owned work",
            "home/plugins/user-test-plugin/kept.txt": b"test-owned plugin",
            "home/skills/user-test-skill/kept.txt": b"test-owned skill",
            "home/auth-browser.json": b"not a credential: Codex test sentinel",
            "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token": b"not a credential: Google test sentinel",
        }
        protected = {fixture(name, value): value for name, value in retained_values.items()}
        cherry = root / CHERRY
        check(CHERRY in files and cherry.is_file(), "existing portable package is missing retained Cherry script")
        factory_cherry = cherry.read_bytes()
        cherry.write_bytes(b"REM synthetic local change for this test only; never executed\r\n")

        with helpers["Console"](root, env, columns=210, codepage=950) as term:
            with held(helpers, cache.parent):
                term.need("CLEANUP_PREVIEW", timeout=70)
                term.need("old-runtime.log")
                term.need("AI_API_Get_Models_Cherry_Rules.bat")
                term.need("输入 RESET")
                check(cache.exists() and marker.exists() and google_pref.exists()
                      and cherry.read_bytes() != factory_cherry, "preview unexpectedly changed test files")
            # The other program closes the test directory after preview and
            # before the test supplies the unchanged, explicit ASCII confirmation.
            term.send("RESET")
            term.need("CLEANUP_RESET_OK", timeout=70)
            term.finish()
        check(not cache.parent.exists() and not marker.exists() and not google_pref.exists(),
              "released cache directory, logs or stale preferences were not removed")
        check(cherry.read_bytes() == factory_cherry and all(p.read_bytes() == v for p,v in protected.items())
              and not list(host.iterdir()), "factory restore lost the Cherry script, kept items or unrelated host")
        for lock in (".codex-portable.instance.lock", ".antigravity.instance.lock", ".codex-browser.instance.lock"):
            check(not helpers["held"](root / lock), "cleaner left a runtime lock held")
        stage["assert_unchanged"](root, files)
    print("RESET_DIRECTORY_RELEASE=PASS; real Windows BAT; closed before RESET; tmp/log cleaned; "
          "Cherry restored byte-for-byte; scripts, groups and inert login sentinels retained", flush=True)


if __name__ == "__main__":
    main()
