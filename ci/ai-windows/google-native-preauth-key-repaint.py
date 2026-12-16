"""Original Google Windows CLI: visible standalone console cells after widening and unsubmitted keys."""
import ctypes as c
from ctypes import wintypes as wt
import hashlib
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
AUTH_MENU = ("continue with google", "google oauth", "sign in", "sign-in", "authentication method", "login method")
TUI_MENU = ("/model", "/resume", "/config", "type a message", "type your prompt", "ask anything")
LABELS = {
    "google-option": ("continue with google", "google oauth", "google account"),
    "cloud-option": ("google cloud project", "use a google cloud project"),
    "sso-option": ("advanced sso", "sso endpoint"),
    "authorization-hint": ("sign in", "sign-in", "login method", "authentication method"),
    "color-setup": ("color scheme", "color theme"),
}
SCREEN_MODES = ("default", "always")
INPUT_MARKER = "zzzz"
K = c.WinDLL("kernel32", use_last_error=True)
U = c.WinDLL("user32", use_last_error=True)
HANDLE = c.c_void_p


class Key(c.Structure):
    _fields_ = [("down", wt.BOOL), ("repeat", wt.WORD), ("virtual", wt.WORD),
                ("scan", wt.WORD), ("unicode", c.c_uint16), ("control", wt.DWORD)]


class Record(c.Structure):
    _fields_ = [("kind", wt.WORD), ("key", Key)]


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def send_fixed_keys(keyboard, text):
    # The keys are text only. No Enter, browser, callback, credential,
    # authorization choice, or slash command is submitted to the original CLI.
    check(text in (INPUT_MARKER, "/"), "unknown fixture keystroke")
    K.WriteConsoleInputW.argtypes = (HANDLE, c.POINTER(Record), wt.DWORD, c.POINTER(wt.DWORD))
    K.WriteConsoleInputW.restype = wt.BOOL
    U.MapVirtualKeyW.argtypes = (wt.UINT, wt.UINT)
    U.MapVirtualKeyW.restype = wt.UINT
    records = []
    for ch in text:
        vk = 0xBF if ch == "/" else ord(ch.upper())
        scan = U.MapVirtualKeyW(vk, 0)
        records.extend((Record(1, Key(True, 1, vk, scan, ord(ch), 0)),
                        Record(1, Key(False, 1, vk, scan, ord(ch), 0))))
    data = (Record * len(records))(*records)
    n = wt.DWORD()
    check(c.sizeof(Record) == 20 and K.WriteConsoleInputW(keyboard, data, len(data), c.byref(n))
          and n.value == len(data), f"native host did not queue {len(data)} fixed key events")


def snapshot(_output, helpers):
    # Reopen CONOUT$ each time so an alternate buffer switch cannot leave
    # the observation tied to the old inactive buffer.
    fd = os.open("CONOUT$", os.O_RDONLY | os.O_BINARY)
    try:
        return window_cells(HANDLE(msvcrt.get_osfhandle(fd)), helpers)
    finally:
        os.close(fd)


def window_cells(output, helpers):
    info = helpers["ConsoleInfo"]()
    check(K.GetConsoleScreenBufferInfo(output, c.byref(info)), "standalone window geometry unavailable")
    view = info.window
    cols, rows = view.right - view.left + 1, view.bottom - view.top + 1
    check(10 <= cols <= 320 and 5 <= rows <= 100, "bounded visible-only window")
    coord = helpers["Coord"]
    K.ReadConsoleOutputCharacterW.argtypes = (HANDLE, c.c_void_p, wt.DWORD, coord, c.POINTER(wt.DWORD))
    K.ReadConsoleOutputCharacterW.restype = wt.BOOL
    readback = []
    for line in range(view.top, view.bottom + 1):
        buf = c.create_unicode_buffer(cols + 1)
        n = wt.DWORD()
        check(K.ReadConsoleOutputCharacterW(output, buf, cols, coord(view.left, line), c.byref(n)) and n.value == cols,
              "cannot read actual visible Win32 console cells")
        readback.append(buf[:n.value].rstrip())
    return cols, tuple(readback)


def text_of(shot):
    return "\n".join(shot[1])


def classify(shot, before=None):
    body = text_of(shot)
    rows = shot[1]
    clean_rows = [re.sub(r"\s+", " ", x).strip() for x in rows]
    duplicates = sorted({x for x in clean_rows if len(x) >= 14 and clean_rows.count(x) > 1})
    words = body.lower()
    prior = "" if before is None else text_of(before)
    labels = [name for name, group in LABELS.items() if any(item in words for item in group)]
    return {
        "cols": shot[0], "view_rows": len(rows), "screen_changed": before is not None and shot != before,
        "auth": any(item in words for item in AUTH_MENU), "known_labels": labels,
        "chat_hint": any(item in words for item in TUI_MENU),
        "fixed_text_copies": body.count(INPUT_MARKER),
        "additional_slash_cells": body.count("/") - prior.count("/") if before is not None else 0,
        "duplicated_long_row_kinds": len(duplicates),
        "nonempty_rows": sum(bool(x) for x in clean_rows),
        "digest": hashlib.sha256(body.encode("utf-8", "replace")).hexdigest()[:12],
    }


def wait_prelogin(proc, output, helpers):
    now = time.monotonic()
    prev = None
    while time.monotonic() - now < 30 and proc.poll() is None:
        shot = snapshot(output, helpers)
        status = classify(shot)
        if status["auth"] and shot == prev:
            return shot
        prev = shot
        time.sleep(.22)
    raise AssertionError("original CLI did not reach its signed-out selection screen")


def widen(output, helpers, small):
    K.GetConsoleWindow.restype = HANDLE
    window = K.GetConsoleWindow()
    U.ShowWindow.argtypes = (HANDLE, c.c_int)
    U.IsZoomed.argtypes = (HANDLE,)
    if window:
        U.ShowWindow(window, 3)  # SW_MAXIMIZE, never subsequently shrink.
        until = time.monotonic() + 2
        while time.monotonic() < until:
            seen = snapshot(output, helpers)
            if seen[0] > small:
                return bool(U.IsZoomed(window)), "native-maximize", seen
            time.sleep(.1)
    # Remote hosted desktops may not honor GUI maximization. Widen the
    # actual standalone viewport, never describe this fallback as a GUI zoom.
    fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    try:
        helpers["standalone_console_width"](HANDLE(msvcrt.get_osfhandle(fd)), 120)
    finally:
        os.close(fd)
    return False, "native-viewport-resize", snapshot(output, helpers)


def print_stage(mode, name, shot, previous=None):
    print(f"AGY_NATIVE_CELLS mode={mode} stage={name} " +
          json.dumps(classify(shot, previous), sort_keys=True), flush=True)


def inside(root, mode):
    check(mode in SCREEN_MODES and os.environ.get("GITHUB_ACTIONS") == "true" and os.name == "nt",
          "owned Windows console only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    menu = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    stage = root / mode
    stage.mkdir()
    paths = {k: stage / name for k, name in {
        "HOME": "home", "USERPROFILE": "home", "GEMINI_HOME": "home/.gemini", "APPDATA": "appdata/roaming",
        "LOCALAPPDATA": "appdata/local", "PROGRAMDATA": "appdata/program", "XDG_CONFIG_HOME": "appdata/config",
        "XDG_DATA_HOME": "appdata/data", "XDG_CACHE_HOME": "cache", "TEMP": "tmp", "TMP": "tmp",
        "TMPDIR": "tmp",
    }.items()}
    for dst in set(paths.values()):
        dst.mkdir(parents=True, exist_ok=True)
    system = Path(os.environ["SystemRoot"]) / "System32"
    environment = {k: str(v) for k, v in paths.items()}
    environment.update(SYSTEMROOT=str(system.parent), WINDIR=str(system.parent), SystemDrive=system.drive,
                       ComSpec=str(system / "cmd.exe"), PATH=str(system), HOMEDRIVE=paths["HOME"].drive,
                       HOMEPATH=str(paths["HOME"])[2:],
                       TERM="xterm-256color", HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                       AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true")
    output_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    output = HANDLE(msvcrt.get_osfhandle(output_fd))
    keyboard = HANDLE(msvcrt.get_osfhandle(keyboard_fd))
    proc = None
    try:
        check(K.SetConsoleCP(950) and K.SetConsoleOutputCP(950), "standalone Chinese code page")
        helpers["standalone_console_width"](output, 72)
        setting = json.dumps({"altScreenMode": mode}, separators=(",", ":"))
        with menu["console_modes"](K, [keyboard, output, output]):
            proc = subprocess.Popen([str(root / "cores/antigravity/agy.exe"), "--sandbox", "--settings", setting,
                                     "--log-file", str(paths["TEMP"] / "visible-screen.log")],
                                    cwd=stage, env=environment, stdin=keyboard_fd, stdout=output_fd, stderr=output_fd)
            narrow = wait_prelogin(proc, output, helpers)
            print_stage(mode, "narrow_start", narrow)
            send_fixed_keys(keyboard, INPUT_MARKER)
            time.sleep(.7)
            typed_small = snapshot(output, helpers)
            print_stage(mode, "narrow_plain_keys", typed_small, narrow)

            maxed, change, after_width = widen(output, helpers, narrow[0])
            time.sleep(.65)
            wide = snapshot(output, helpers)
            check(wide[0] > narrow[0], "actual standalone window did not expand")
            print(f"AGY_NATIVE_WIDTH mode={mode} action={change} gui_maximized={maxed} "
                  f"from={narrow[0]} to={wide[0]}", flush=True)
            print_stage(mode, "wide_before_input", wide, typed_small)

            send_fixed_keys(keyboard, INPUT_MARKER)
            time.sleep(.7)
            plain = snapshot(output, helpers)
            print_stage(mode, "wide_plain_keys", plain, wide)
            send_fixed_keys(keyboard, "/")
            time.sleep(.7)
            slash = snapshot(output, helpers)
            print_stage(mode, "wide_literal_slash", slash, plain)
            check(wide[0] == plain[0] == slash[0], "resized back between typing and slash")
            auth_only = all(classify(shot)["auth"] and not classify(shot)["chat_hint"]
                            for shot in (narrow, wide, plain, slash))
            print(f"AGY_NATIVE_BOUNDARY mode={mode} signed_out_selection_only={auth_only} "
                  f"text_entered_chat_input=NOT_VERIFIED slash_command_opened=NOT_VERIFIED "
                  f"model_output=NOT_RUN", flush=True)
            check(proc.poll() is None, "the original process exited during unsubmitted input sampling")
    finally:
        if proc is not None and proc.poll() is None:
            stopping = subprocess.run([str(system / "taskkill.exe"), "/pid", str(proc.pid), "/t", "/f"],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=12)
            check(stopping.returncode == 0 or proc.poll() is not None, "owned original process cleanup")
            proc.wait(timeout=8)
        os.close(keyboard_fd)
        os.close(output_fd)
    check(not list(paths["HOME"].rglob("*oauth-token*")), "pre-login test unexpectedly produced a provider token")


def main():
    pin = json.loads((REPO / "cores/antigravity/antigravity-core.json").read_bytes())
    check(pin.get("version") == "1.5.29", "test must use the exact version under discussion")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="agy-real-visible-input-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        root = Path(tmp).resolve()
        exe = root / "cores/antigravity/agy.exe"
        exe.parent.mkdir(parents=True)
        helpers["stage_official"](exe)
        for mode in SCREEN_MODES:
            con = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE),
                                  "--inside-owned-console", str(root), mode],
                                 cwd=root, env=helpers["fixture_environment"](root),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=75)
            for line in con.stdout.decode("utf-8", "replace").splitlines():
                if line.startswith(("AGY_NATIVE_CELLS ", "AGY_NATIVE_WIDTH ", "AGY_NATIVE_BOUNDARY ")):
                    print(line, flush=True)
            # The native screen and arbitrary error strings remain private.
            # Expose only names of our fixed guard failures if a case stops.
            fixed = con.stderr.decode("utf-8", "replace")
            known = tuple(msg for msg in (
                "original CLI did not reach its signed-out selection screen", "native host did not queue",
                "actual standalone window did not expand", "confirm actual standalone width",
                "cannot read actual visible Win32 console cells", "owned original process cleanup",
                "the original process exited during unsubmitted input sampling") if msg in fixed)
            check(con.returncode == 0, f"owned native screen observation failed rc={con.returncode}, fixed={known}")
        print("RESULT=MEASURED_NATIVE_PREAUTH_ONLY; no captured VT, synthetic rendering, login, or model request", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    if len(sys.argv) == 4 and sys.argv[1] == "--inside-owned-console":
        inside(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
