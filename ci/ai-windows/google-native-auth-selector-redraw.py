"""Exercise actual native selector redraws while signed out, using only arrow keys."""
import ctypes as c
from ctypes import wintypes as wt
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
MAPPINGS = {0x26: 0x48, 0x28: 0x50}  # up, down; intentionally no Enter
SELECTOR_LABELS = ("continue with google", "google oauth", "google account", "google cloud project",
                   "use a google cloud project", "sso endpoint", "advanced sso",
                   "sign-in method", "authentication method", "login method")


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def pressed(key, keyboard, native):
    win = native["K"]
    structure = native["Record"]
    fields = native["Key"]
    win.WriteConsoleInputW.argtypes = (c.c_void_p, c.POINTER(structure), wt.DWORD, c.POINTER(wt.DWORD))
    win.WriteConsoleInputW.restype = wt.BOOL
    records = (structure * 2)(
        structure(1, fields(True, 1, key, MAPPINGS[key], 0, 0x0100)),
        structure(1, fields(False, 1, key, MAPPINGS[key], 0, 0x0100)),
    )
    encoded = wt.DWORD()
    check(win.WriteConsoleInputW(keyboard, records, len(records), c.byref(encoded)) and encoded.value == len(records),
          "could not queue native up/down events")


def frame(output, native, helpers):
    text = native["snapshot"](output, helpers)
    kernel = native["K"]
    # Read actual foreground/background cells from the active buffer. Arrow
    # selection may only change attributes and not the terminal characters.
    fd = os.open("CONOUT$", os.O_RDONLY | os.O_BINARY)
    try:
        handle = c.c_void_p(msvcrt.get_osfhandle(fd))
        info = helpers["ConsoleInfo"]()
        check(kernel.GetConsoleScreenBufferInfo(handle, c.byref(info)), "native attribute geometry unavailable")
        rect = info.window
        cols = rect.right - rect.left + 1
        rows = rect.bottom - rect.top + 1
        check(cols == text[0] and rows == len(text[1]), "native view changed during attribute capture")
        kernel.ReadConsoleOutputAttribute.argtypes = (c.c_void_p, c.POINTER(wt.WORD), wt.DWORD,
                                                       helpers["Coord"], c.POINTER(wt.DWORD))
        kernel.ReadConsoleOutputAttribute.restype = wt.BOOL
        signature = []
        known_rows = 0
        for index, line in enumerate(text[1]):
            if not any(word in line.casefold() for word in SELECTOR_LABELS):
                continue
            known_rows += 1
            values = (wt.WORD * cols)()
            result = wt.DWORD()
            check(kernel.ReadConsoleOutputAttribute(handle, values, cols, helpers["Coord"](rect.left, rect.top + index),
                                                   c.byref(result)) and result.value == cols,
                  "native attribute row read failed")
            signature.append((line, tuple(values)))
    finally:
        os.close(fd)

    details = native["classify"](text)
    body = native["text_of"](text)
    check("https://accounts.google.com/" not in body, "arrow-only fixture unexpectedly started online authorization")
    return {"columns": cols, "signature": signature, "label_rows": known_rows,
            "duplicate_long_rows": details["duplicated_long_row_kinds"], "account_selection": details["auth"],
            "chat_hint": details["chat_hint"]}


def cycle(output, keyboard, native, helpers, keys):
    frames = [frame(output, native, helpers)]
    for key in keys:
        pressed(keyboard=keyboard, key=key, native=native)
        time.sleep(.55)
        frames.append(frame(output, native, helpers))
    return {"columns": frames[0]["columns"],
            "active_changes": sum(x["signature"] != y["signature"] for x, y in zip(frames, frames[1:])),
            "key_presses": len(keys), "latest_label_rows": frames[-1]["label_rows"],
            "peak_duplicate_long_rows": max(x["duplicate_long_rows"] for x in frames),
            "all_auth_picker": all(x["account_selection"] and not x["chat_hint"] for x in frames),
            "size_stable": all(x["columns"] == frames[0]["columns"] for x in frames)}


def child(root, mode):
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    menu = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    folder = root / mode
    folder.mkdir()
    paths = {k: folder / subpath for k, subpath in {
        "HOME": "home", "USERPROFILE": "home", "GEMINI_HOME": "home/.gemini", "APPDATA": "appdata/roaming",
        "LOCALAPPDATA": "appdata/local", "PROGRAMDATA": "appdata/program", "XDG_CONFIG_HOME": "appdata/config",
        "XDG_DATA_HOME": "appdata/data", "XDG_CACHE_HOME": "cache", "TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp",
    }.items()}
    for p in paths.values():
        p.mkdir(parents=True, exist_ok=True)
    system = Path(os.environ["SystemRoot"]) / "System32"
    environment = {k: str(p) for k, p in paths.items()}
    environment.update(SYSTEMROOT=str(system.parent), WINDIR=str(system.parent), SystemDrive=system.drive,
                       ComSpec=str(system / "cmd.exe"), PATH=str(system), TERM="xterm-256color",
                       HOMEDRIVE=paths["HOME"].drive, HOMEPATH=str(paths["HOME"])[2:],
                       HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
                       AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true")
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    key_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    output, keyboard = (c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in [out_fd, key_fd])
    kernel = native["K"]
    app = None
    try:
        check(kernel.SetConsoleCP(950) and kernel.SetConsoleOutputCP(950), "owned CP950 console unavailable")
        helpers["standalone_console_width"](output, 72)
        with menu["console_modes"](kernel, [keyboard, output, output]):
            app = subprocess.Popen([str(root / "cores/antigravity/agy.exe"),
                                    "--sandbox", "--settings", json.dumps({"altScreenMode": mode}),
                                    "--log-file", str(paths["TEMP"] / "owned-view.log")],
                                   cwd=folder, env=environment, stdin=key_fd, stdout=out_fd, stderr=out_fd)
            native["wait_prelogin"](app, output, helpers)
            narrow = cycle(output, keyboard, native, helpers, (0x28, 0x26))
            maxed, action, _ = native["widen"](output, helpers, 72)
            time.sleep(.70)
            wide = cycle(output, keyboard, native, helpers, (0x28, 0x26, 0x28, 0x26, 0x28, 0x26))
            check(narrow["columns"] == 72 and wide["columns"] > narrow["columns"]
                  and narrow["size_stable"] and wide["size_stable"] and app.poll() is None,
                  "native redraw did not hold constant geometry or preserve the auth chooser process")
            print(f"AGY_NATIVE_NAV mode={mode} action={action} genuine_maximize={maxed} "
                  f"narrow={json.dumps(narrow,sort_keys=True)} wide={json.dumps(wide,sort_keys=True)}", flush=True)
    finally:
        if app is not None and app.poll() is None:
            subprocess.run([str(system / "taskkill.exe"), "/pid", str(app.pid), "/t", "/f"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            app.wait(timeout=8)
        os.close(key_fd)
        os.close(out_fd)
    check(not list(paths["HOME"].rglob("*oauth-token*")), "selector-only observation has unexpected credentials")


def main():
    pin = json.loads((REPO / "cores/antigravity/antigravity-core.json").read_bytes())
    check(pin.get("version") == "1.5.29", "must measure the exact pinned original Windows executable")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="agy-actual-selector-redraw-", dir=os.environ["RUNNER_TEMP"]) as d:
        root = Path(d).resolve()
        exe = root / "cores/antigravity/agy.exe"
        exe.parent.mkdir(parents=True)
        win["stage_official"](exe)
        for mode in ("default", "always"):
            run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--owned", str(root), mode],
                                 cwd=root, env=win["fixture_environment"](root), stdin=subprocess.DEVNULL,
                                 capture_output=True, creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=75)
            output = [x for x in run.stdout.decode("utf-8", "replace").splitlines() if x.startswith("AGY_NATIVE_NAV ")]
            error = run.stderr.decode("utf-8", "replace").replace("\r\n", "\n")
            types = re.findall(r"(?m)^([A-Za-z]+(?:Error|Exception)):", error)
            guards = tuple(x for x in ("owned CP950", "stand-alone initial size", "resize isolated",
                                       "did not reach its signed-out", "native view changed", "native attribute row read",
                                       "standalone window geometry", "unexpectedly started online authorization", "could not queue")
                           if x in error)
            check(run.returncode == 0 and len(output) == 1,
                  f"owned Windows native selector failed: {mode}, rc={run.returncode}, errors={types[-2:]}, guards={guards}")
            print(output[0], flush=True)
    print("RESULT=AGY_NATIVE_SIGNED_OUT_SELECTOR_NAVIGATION; no Enter, credentials or authenticated composer", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    if len(sys.argv) == 4 and sys.argv[1] == "--owned":
        child(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
