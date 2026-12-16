"""Probe actual agy startup with truncated/BOM native settings, not the wrapper's menu.json."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve()
BAD = b'{"colorScheme":'
UTF8_BOM = b'\xef\xbb\xbf{"colorScheme":"terminal"}\n'
CASES = (("truncated-native-json", BAD, 936), ("windows-utf8-bom", UTF8_BOM, 950))


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def status(argv, env, cwd):
    run = subprocess.run([str(x) for x in argv], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
    text = (run.stdout + run.stderr).lower()
    settings_reported = b"settings" in text and re.search(
        rb"parse|invalid|unexpected|decode|unmarshal|malformed|corrupt|failed", text)
    return run.returncode, bool(settings_reported), b"not logged" in text or b"not signed" in text


def manual(root, env, helpers, auth, probe, cp):
    with helpers["Console"](root, env, columns=512, codepage=cp) as t:
        t.need("AI Portable")
        t.send("G")
        t.need("Google 设置")
        t.send("4")
        t.need("选择 [1] >")
        t.send("4")
        t.need("复制下方完整网址")
        until = time.monotonic() + 40
        with t.cv:
            result = None
            while time.monotonic() < until and not t.closed and len(t.text) < 65536:
                raw = bytes(t.text[t.mark:])
                # Only fixed classifications leave the fixture. No sign-in
                # URL is printed, opened, saved, or copied to another service.
                if auth["challenge_metadata"](raw, probe) is not None:
                    result = "native_link_present"
                    break
                if b"[AGY-AUTH-EXIT]" in raw or b"[AGY-AUTH-DISPLAY]" in raw:
                    result = "native_login_stopped_before_link"
                    break
                t.cv.wait(.2)
        check(result, "bounded native startup supplied neither a complete link nor an error")
        if result == "native_login_stopped_before_link":
            t.need("重新获取授权网址")
            t.send("")   # never start another attempt spontaneously
            t.need("选择 [1] >")
            t.send("0")
            t.need("AI Portable")
            t.send("0")
            t.finish()
        # In the link case deliberately close the disposable console without
        # submitting anything to the waiting native executable.
        return result


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="google-native-settings-startup-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        prefs = json.dumps({"model": "", "effort": "", "mode": "", "proxy": "http://127.0.0.1:1",
                            "workspace": ".", "screen": "always"}).encode()
        pref.write_bytes(prefs)
        settings = pref.parent / ".gemini/antigravity-cli/settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        check(not settings.exists(), "test expects no user configuration")
        agy = root / "cores/antigravity/agy.exe"
        cli = [helpers["CMD"], "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "login", "--status"]
        for name, data, cp in CASES:
            settings.write_bytes(data)
            separate = base / f"native-{cp}"
            raw_state = separate / ".gemini/antigravity-cli/settings.json"
            raw_state.parent.mkdir(parents=True)
            raw_state.write_bytes(data)
            native_env = helpers["fixture_environment"](separate)
            native_env.pop("OPENAI_API_KEY", None)
            native_env.update(PATH=os.environ["SystemRoot"] + r"\System32",
                              GEMINI_HOME=str(separate / ".gemini"), AGY_CLI_DISABLE_AUTO_UPDATE="true",
                              AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", NO_COLOR="1", TERM="dumb",
                              HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")
            native, warning, signed_out = status([agy, "login", "--status"], native_env, separate)
            wrapped, _, _ = status(cli, env, root)
            check(wrapped in (1, 2), "unused fixture returned signed-in or an unrelated wrapper status")
            observable = manual(root, env, helpers, auth, probe, cp)
            unchanged = settings.is_file() and settings.read_bytes() == data
            check(pref.read_bytes() == prefs and not list(pref.parent.rglob("*oauth-token*"))
                  and not helpers["held"](root / ".antigravity.instance.lock"),
                  "native settings experiment changed the wrapper preferences, account or lock")
            print(f"GOOGLE_NATIVE_SETTINGS case={name} native_status={native} native_parse_warning={warning} "
                  f"native_signed_out_text={signed_out} wrapper_status={wrapped} manual={observable} "
                  f"native_file_unchanged={unchanged}", flush=True)
        check(not list(host.iterdir()), "tested launcher wrote into unrelated host home")
        stage["assert_unchanged"](root, files)
    print("RESULT=GOOGLE_NATIVE_SETTINGS_PREAUTH_ONLY; no authorization input, account or model output", flush=True)


if __name__ == "__main__":
    main()
