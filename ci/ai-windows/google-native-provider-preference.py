"""Exercise a copied native Gemini-provider preference without any API credential.

Only test owned Windows profiles. This is the normal official-account route
with no provider key, no authentication outcome, and no real user state.
"""
import ctypes as c
import json
import msvcrt
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PREF = {"modelProvider": "gemini", "colorScheme": "terminal", "altScreenMode": "default"}
NATIVE = json.dumps(PREF, ensure_ascii=False, separators=(",", ":")).encode()


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def side_environment(folder, win):
    env = win["fixture_environment"](folder)
    env.pop("OPENAI_API_KEY", None)
    for name, relative in {"HOME": "home", "USERPROFILE": "home", "GEMINI_HOME": "home/.gemini",
                           "APPDATA": "config", "LOCALAPPDATA": "local", "PROGRAMDATA": "program",
                           "TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp"}.items():
        dst = folder / relative
        dst.mkdir(parents=True, exist_ok=True)
        env[name] = str(dst)
    system = Path(os.environ["SystemRoot"]) / "System32"
    env.update(PATH=str(system), ComSpec=str(system / "cmd.exe"), TERM="xterm-256color",
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
               AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true")
    return env


def status(args, cwd, env):
    q = subprocess.run([str(x) for x in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=45)
    output = (q.stdout + q.stderr).lower()
    return {"rc": q.returncode, "key_diagnostic": b"gemini_api_key" in output,
            "signed_out_text": b"not logged" in output or b"not signed" in output}


def native_console(core, folder, treatment):
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    menu = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    local = side_environment(folder, win)
    config = Path(local["GEMINI_HOME"]) / "antigravity-cli/settings.json"
    config.parent.mkdir()
    config.write_bytes(NATIVE)
    argv = [str(core), "--sandbox", "--settings",
            json.dumps({"altScreenMode": "always", **({"modelProvider": ""} if treatment == "account-session-override" else {})},
                       separators=(",", ":")),
            "--log-file", str(Path(local["TEMP"]) / "owned-native.log")]
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    key_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    out, key = (c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in (out_fd, key_fd))
    k = native["K"]
    p = None
    observed = {"official_account_picker": False, "provider_key_diagnostic": False, "settings_error": False,
                "process_exit": None, "private_file_unchanged": False}
    try:
        check(k.SetConsoleCP(950) and k.SetConsoleOutputCP(950), "owned Windows CP950 unavailable")
        win["standalone_console_width"](out, 100)
        with menu["console_modes"](k, [key, out, out]):
            p = subprocess.Popen(argv, cwd=folder, env=local, stdin=key_fd, stdout=out_fd, stderr=out_fd)
            until = time.monotonic() + 18
            while time.monotonic() < until:
                shot = native["snapshot"](out, win)
                body = native["text_of"](shot).casefold()
                check("https://accounts.google.com/" not in body, "untouched native menu must not start sign-in")
                observed["official_account_picker"] |= native["classify"](shot)["auth"]
                observed["provider_key_diagnostic"] |= "gemini_api_key" in body
                observed["settings_error"] |= "settings error" in body
                observed["process_exit"] = p.poll()
                if observed["official_account_picker"] or observed["provider_key_diagnostic"] or p.poll() is not None:
                    break
                time.sleep(.2)
    finally:
        if p is not None and p.poll() is None:
            subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                            "/pid", str(p.pid), "/t", "/f"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            p.wait(timeout=6)
        os.close(key_fd)
        os.close(out_fd)
    after = config.read_bytes()
    recorded = json.loads(after.decode("utf-8-sig"))
    observed["private_file_unchanged"] = after == NATIVE
    observed["provider_preference_kept"] = recorded.get("modelProvider") == "gemini"
    observed["nonprovider_settings_kept"] = all(recorded.get(k, v) == v for k, v in PREF.items() if k != "modelProvider")
    observed["any_oauth_slot"] = bool(list(config.parent.rglob("*oauth-token*")))
    observed["any_nonempty_oauth_slot"] = any(p.is_file() and p.stat().st_size
                                            for p in config.parent.rglob("*oauth-token*"))
    print(f"AGY_PROVIDER_NATIVE treatment={treatment} " + json.dumps(observed, sort_keys=True), flush=True)
    check(not observed["any_nonempty_oauth_slot"], "probe created nonempty OAuth state with no account")


def menu_first(root, win, auth, probe):
    host = root.parent / "unrelated"
    host.mkdir()
    env = win["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    package_home = root / "antigravity/home"
    config = package_home / ".gemini/antigravity-cli/settings.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_bytes(NATIVE)
    pref = package_home / "menu.json"
    data = json.dumps(dict(model="", effort="", mode="", proxy="http://127.0.0.1:1",
                           workspace=".", screen="always"), separators=(",", ":")).encode()
    pref.write_bytes(data)
    wrapped_status = status([win["CMD"], "/d", "/v:off", "/c", "启动AI.bat",
                             "--antigravity", "login", "--status"], root, env)
    seen = None
    with win["Console"](root, env, columns=512, codepage=950) as ui:
        ui.need("AI Portable")
        ui.send("2")
        until = time.monotonic() + 42
        with ui.cv:
            while time.monotonic() < until and not ui.closed:
                b = bytes(ui.text[ui.mark:])
                if auth["challenge_metadata"](b, probe) is not None:
                    seen = "manual_official_challenge"
                    break
                if b"[AGY-AUTH-EXIT]" in b:
                    seen = "manual_command_failed"
                    break
                if b"[AGY-AUTH-STATUS]" in b:
                    seen = "status_could_not_confirm"
                    break
                ui.cv.wait(.25)
        check(seen is not None, "no definitive menu result under the migrated provider preference")
        if seen == "manual_official_challenge":
            ui.send("\x1a")
            ui.need("[AGY-AUTH-CANCEL]", timeout=32)
            ui.need("S=重新开始会话")
        elif seen == "manual_command_failed":
            ui.need("重新获取授权网址")
            ui.send("")
            ui.need("S=重新开始会话")
        else:
            ui.need("回车=开始会话")
        ui.send("0")
        ui.need("AI Portable")
        ui.send("0")
        ui.finish()
    check(config.read_bytes() == NATIVE and pref.read_bytes() == data and not list(host.iterdir()) and
          not list(package_home.rglob("*oauth-token*")) and not win["held"](root / ".antigravity.instance.lock"),
          "normal BAT touched unrelated host, native prefs or account content")
    print(f"AGY_PROVIDER_MENU observed={seen} wrapped_signed_out_status={wrapped_status['rc']} "
          "auth_not_submitted=yes prefs_unchanged=yes", flush=True)


def main():
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="agy-owned-native-provider-setting-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, shadow = base / "portable", base / "host-for-build-fixture"
        root.mkdir()
        shadow.mkdir()
        win["fixture"](root, shadow, official=True)
        exe = root / "cores/antigravity/agy.exe"
        for mode in ("original-argv", "account-session-override"):
            stage = base / mode
            stage.mkdir()
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--owned",
                                     str(exe), str(stage), mode], cwd=stage, env=win["fixture_environment"](shadow),
                                    stdin=subprocess.DEVNULL, capture_output=True,
                                    creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=65)
            lines = [line for line in result.stdout.decode("utf-8", "replace").splitlines()
                     if line.startswith("AGY_PROVIDER_NATIVE ")]
            detail = result.stderr.decode("utf-8", "replace")
            guards = [x for x in ("owned Windows CP950", "untouched native menu", "created an OAuth token",
                                  "read actual visible", "standalone") if x in detail]
            check(result.returncode == 0 and len(lines) == 1,
                  f"controlled native settings observation failed {mode}, rc={result.returncode}, fixed={guards}")
            print(lines[0], flush=True)
        menu_first(root, win, auth, probe)
    print("RESULT=ORIGINAL_STALE_PROVIDER_PREFERENCE_ONLY; no credential entry, switch or exchange", flush=True)



def short_controls():
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    trace = runpy.run_path(str(HERE.with_name("login-probe.py")))
    override = ("--settings", '{"modelProvider":""}')
    calls = (
        ("login-base", ("login", "--no-browser")),
        ("login-prefix-override", (*override, "login", "--no-browser")),
        ("login-suffix-override", ("login", "--no-browser", *override)),
        ("status-prefix-override", (*override, "login", "--status")),
        ("models-prefix-override", (*override, "models")),
    )
    with tempfile.TemporaryDirectory(prefix="agy-owned-native-provider-subcommands-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        exe = base / "cores/antigravity/agy.exe"
        exe.parent.mkdir(parents=True)
        win["stage_official"](exe)
        for label, args in calls:
            folder = base / label
            folder.mkdir()
            env = side_environment(folder, win)
            env.update(TERM="dumb", NO_COLOR="1", SSH_CONNECTION="127.0.0.1 49152 127.0.0.1 22")
            file = Path(env["GEMINI_HOME"]) / "antigravity-cli/settings.json"
            file.parent.mkdir()
            file.write_bytes(NATIVE)
            try:
                native = subprocess.run([str(exe), *args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                        capture_output=True, timeout=16)
                raw = native.stdout + native.stderr
                rc = native.returncode
            except subprocess.TimeoutExpired as exp:
                raw = (exp.stdout or b"") + (exp.stderr or b"")
                rc = "timeout"
            lower = raw.lower()
            choices = {"code": rc, "manual_url_generated": auth["challenge_metadata"](raw, trace) is not None,
                       "reports_missing_key": b"gemini_api_key" in lower,
                       "reports_flag_parser_error": any(x in lower for x in (b"unknown flag", b"unknown option",
                                                                             b"flag provided but not defined")),
                       "reports_signed_out": any(x in lower for x in (b"not signed", b"not logged", b"run agy login")),
                       "native_file_unchanged": file.read_bytes() == NATIVE}
            check(not list(file.parent.rglob("*oauth-token*")), "no OAuth slot expected without credential input")
            print(f"AGY_PROVIDER_SHORT case={label} " + json.dumps(choices, sort_keys=True), flush=True)
    print("RESULT=OWNED_STALE_PROVIDER_NATIVE_SUBCOMMANDS; no entered key or authorization", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    if len(sys.argv) == 5 and sys.argv[1] == "--owned":
        native_console(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    elif sys.argv[1:] == ["--short"]:
        short_controls()
    else:
        main()
