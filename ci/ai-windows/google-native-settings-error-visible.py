"""Pinned official main TUI: observe settings-error versus signed-out screen."""
import ctypes as c
import json
import msvcrt
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
CONFIGS = {
    "valid": b'{"colorScheme":"terminal"}',
    "truncated": b'{"colorScheme":',
    "unknown_color": b'{"colorScheme":"fixture-unknown-color"}',
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def screen_parts(shot, native):
    body = " ".join(native["text_of"](shot).lower().split())
    choices = {
        "manual_exit": "exit and fix" in body or "exit to fix" in body,
        "session_defaults": "continue with default" in body,
        "overwrite_defaults": "overwrite" in body and "default" in body,
    }
    settings_error = ("settings error" in body or "settings file error" in body or
                      any(choices.values()))
    return settings_error, native["classify"](shot)["auth"], choices


def inside(root, variant):
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    menu = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    folder = root / variant
    folder.mkdir()
    fields = {k: folder / v for k, v in {
        "HOME": "home", "USERPROFILE": "home", "GEMINI_HOME": "home/.gemini", "APPDATA": "app/roaming",
        "LOCALAPPDATA": "app/local", "PROGRAMDATA": "app/program", "XDG_CONFIG_HOME": "app/config",
        "XDG_DATA_HOME": "app/data", "XDG_CACHE_HOME": "cache", "TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp",
    }.items()}
    for path in {*fields.values()}:
        path.mkdir(parents=True, exist_ok=True)
    settings = fields["GEMINI_HOME"] / "antigravity-cli/settings.json"
    settings.parent.mkdir()
    settings.write_bytes(CONFIGS[variant])
    sys32 = Path(os.environ["SystemRoot"]) / "System32"
    env = {k: str(v) for k, v in fields.items()}
    env.update(SYSTEMROOT=str(sys32.parent), WINDIR=str(sys32.parent), SystemDrive=sys32.drive,
               ComSpec=str(sys32 / "cmd.exe"), PATH=str(sys32), TERM="xterm-256color",
               HOMEDRIVE=fields["HOME"].drive, HOMEPATH=str(fields["HOME"])[2:],
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
               AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true")

    k = native["K"]
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    in_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    output, keyboard = [c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in (out_fd, in_fd)]
    proc = None
    try:
        check(k.SetConsoleCP(950) and k.SetConsoleOutputCP(950), "failed to set owned console code page")
        win["standalone_console_width"](output, 112)
        with menu["console_modes"](k, [keyboard, output, output]):
            proc = subprocess.Popen([str(root / "cores/antigravity/agy.exe"),
                                     "--sandbox", "--log-file", str(fields["TEMP"] / "owned.log")],
                                    cwd=folder, env=env, stdin=in_fd, stdout=out_fd, stderr=out_fd)
            classification, options, cols = "NOT_LOCATED", (), 0
            deadline = time.monotonic() + 25
            prev = None
            while time.monotonic() < deadline:
                shot = native["snapshot"](output, win)
                cols = shot[0]
                is_error, is_auth, names = screen_parts(shot, native)
                state = "SETTINGS_ERROR" if is_error else ("SIGNED_OUT_ACCOUNT_SELECTION" if is_auth else "")
                if state and state == prev:
                    classification = state
                    options = tuple(k for k, seen in names.items() if seen)
                    break
                if proc.poll() is not None:
                    classification = state or "EXIT_BEFORE_LOCATED_VIEW"
                    options = tuple(k for k, seen in names.items() if seen)
                    break
                prev = state
                time.sleep(.25)
            print(f"AGY_SETTINGS_MAIN {variant} view={classification} width={cols} choices={options}", flush=True)
            if variant == "valid":
                check(classification == "SIGNED_OUT_ACCOUNT_SELECTION", "valid control lacks official unsigned screen")
    finally:
        if proc is not None and proc.poll() is None:
            stop = subprocess.run([str(sys32 / "taskkill.exe"), "/pid", str(proc.pid), "/t", "/f"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            check(stop.returncode == 0 or proc.poll() is not None, "owned official process not released")
            proc.wait(timeout=8)
        os.close(in_fd)
        os.close(out_fd)
    check(settings.read_bytes() == CONFIGS[variant], "unchosen official recovery changed the original settings fixture")
    check(not list(fields["HOME"].rglob("*oauth-token*")), "no authorization or account expected")
    print(f"AGY_SETTINGS_MAIN_INPUT {variant} unchanged=True account=False no_keys_submitted=True", flush=True)


def main():
    pin = json.loads((REPO / "cores/antigravity/antigravity-core.json").read_bytes())
    check(pin.get("version") == "1.5.29", "must use the pinned official Antigravity")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="agy-main-settings-observation-", dir=os.environ["RUNNER_TEMP"]) as d:
        root = Path(d).resolve()
        exe = root / "cores/antigravity/agy.exe"
        exe.parent.mkdir(parents=True)
        win["stage_official"](exe)
        for variant in CONFIGS:
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--inside", str(root), variant],
                                    cwd=root, env=win["fixture_environment"](root), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NEW_CONSOLE,
                                    timeout=64)
            for line in result.stdout.decode("utf-8", "replace").splitlines():
                if line.startswith(("AGY_SETTINGS_MAIN ", "AGY_SETTINGS_MAIN_INPUT ")):
                    print(line, flush=True)
            error = result.stderr.decode("utf-8", "replace")
            codes = tuple(t for t in ("valid control lacks official unsigned screen", "owned official process not released",
                                      "unchosen official recovery changed", "no authorization or account expected",
                                      "standalone window", "actual standalone width", "failed to set owned console") if t in error)
            check(result.returncode == 0, f"official observer failed in {variant}, exit={result.returncode}, guards={codes}")
    print("RESULT=AGY_MAIN_SETTINGS_SCREEN_OBSERVED; only fixed physical Windows cell classes, no account or chat", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    if len(sys.argv) == 4 and sys.argv[1] == "--inside":
        inside(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
