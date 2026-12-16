"""Compare real agy native text-field redraws without authentication.

Use only the documented, still-unsubmitted SSO endpoint field. Its editable
text is a renderer control, not an endpoint to contact or a chat composer.
"""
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
FIELD = ("sso endpoint:", "sso endpoint url:", "sso endpoint url", "enter the sso endpoint")
SMALL = "qzxvis"
WIDE = "mjkt"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def key(native, handle, vk, value, *, extended=0):
    k = native["K"]
    r, f = native["Record"], native["Key"]
    k.WriteConsoleInputW.argtypes = (c.c_void_p, c.POINTER(r), wt.DWORD, c.POINTER(wt.DWORD))
    k.WriteConsoleInputW.restype = wt.BOOL
    pair = (r * 2)(r(1, f(True, 1, vk, 0, value, extended)),
                   r(1, f(False, 1, vk, 0, value, extended)))
    count = wt.DWORD()
    check(k.WriteConsoleInputW(handle, pair, len(pair), c.byref(count)) and count.value == len(pair),
          "owned native keyboard did not receive fixed key")


def letters(native, handle, value):
    check(value in (SMALL, WIDE, "/"), "unexpected native fixture text")
    for ch in value:
        key(native, handle, 0xBF if ch == "/" else ord(ch.upper()), ord(ch))


def wait_native(native, win, proc, output, predicate, label):
    until = time.monotonic() + 9
    while time.monotonic() < until and proc.poll() is None:
        shot = native["snapshot"](output, win)
        body = native["text_of"](shot)
        check("https://accounts.google.com/" not in body and "code_challenge=" not in body,
              "editing the local field must not start any authorization")
        if predicate(shot, body):
            return shot
        time.sleep(.18)
    raise AssertionError(label)


def signature(selector, output, native, win, words):
    page = selector["frame"](output, native, win)
    bands = [(line.casefold(), attrs) for line, attrs in page["signature"] if
             any(term in line.casefold() for term in words)]
    check(len(bands) == 1, "could not isolate the exact named local chooser row")
    return bands[0]


def down_to(selector, output, keyboard, native, win, words, name):
    before = signature(selector, output, native, win, words)
    selector["pressed"](0x28, keyboard, native)
    time.sleep(.50)
    after = signature(selector, output, native, win, words)
    # Real conhost may move a pointer glyph while the row attributes remain
    # identical, so the evidence must include both character and color cells.
    check(before != after, "named local selection was not positively identified: " + name)
    print(f"AGY_PREAUTH_LOCAL_NAV {name} chars_changed={before[0] != after[0]} "
          f"attributes_changed={before[1] != after[1]}", flush=True)
    key(native, keyboard, 0x0D, 0x0D)  # never called in the populated field


def visible_count(body, value):
    return body.count(value)


def owned(root, mode):
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    selector = runpy.run_path(str(HERE.with_name("google-native-auth-selector-redraw.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    menu = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    folder = root / mode
    folder.mkdir()
    subpaths = {"HOME": "home", "USERPROFILE": "home", "GEMINI_HOME": "home/.gemini",
                "APPDATA": "appdata/roaming", "LOCALAPPDATA": "appdata/local", "PROGRAMDATA": "appdata/program",
                "XDG_CONFIG_HOME": "appdata/config", "XDG_DATA_HOME": "appdata/data", "XDG_CACHE_HOME": "cache",
                "TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp"}
    paths = {k: folder / path for k, path in subpaths.items()}
    for directory in set(paths.values()):
        directory.mkdir(parents=True, exist_ok=True)
    system = Path(os.environ["SystemRoot"]) / "System32"
    env = {k: str(v) for k, v in paths.items()}
    env.update(SYSTEMROOT=str(system.parent), WINDIR=str(system.parent), SystemDrive=system.drive,
               ComSpec=str(system / "cmd.exe"), PATH=str(system), TERM="xterm-256color",
               HOMEDRIVE=paths["HOME"].drive, HOMEPATH=str(paths["HOME"])[2:],
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
               AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true",
               SSH_CONNECTION="127.0.0.1 49152 127.0.0.1 22")
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    key_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    output, keyboard = (c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in (out_fd, key_fd))
    k = native["K"]
    proc = None
    try:
        check(k.SetConsoleCP(950) and k.SetConsoleOutputCP(950), "owned CP950 unavailable")
        win["standalone_console_width"](output, 72)
        with menu["console_modes"](k, [keyboard, output, output]):
            proc = subprocess.Popen([str(root / "cores/antigravity/agy.exe"),
                                     "--sandbox", "--settings", json.dumps({"altScreenMode": mode}),
                                     "--log-file", str(paths["TEMP"] / "owned-editor.log")],
                                    cwd=folder, env=env, stdin=key_fd, stdout=out_fd, stderr=out_fd)
            native["wait_prelogin"](proc, output, win)
            # In the pinned older CLI, Google documents the advanced SSO
            # choice inside the Google Cloud sign-in submenu, not at root.
            down_to(selector, output, keyboard, native, win, ("use a google cloud project",), "cloud")
            wait_native(native, win, proc, output,
                        lambda _, body: "continue with google cloud" in body.casefold()
                        and "advanced sso" in body.casefold(), "documented Cloud submenu did not appear")
            down_to(selector, output, keyboard, native, win, ("advanced sso",), "sso")
            wait_native(native, win, proc, output, lambda _, body: any(s in body.casefold() for s in FIELD),
                        "native local SSO input was not presented")
            letters(native, keyboard, SMALL)
            narrow = wait_native(native, win, proc, output, lambda _, body: SMALL in body,
                                 "native field did not accept actual narrow-window text")
            maxed, action, _ = native["widen"](output, win, narrow[0])
            widened = wait_native(native, win, proc, output, lambda shot, body: shot[0] > narrow[0] and SMALL in body,
                                  "entered text not visible across owned Windows maximize")
            letters(native, keyboard, WIDE)
            typed = wait_native(native, win, proc, output, lambda _, body: SMALL + WIDE in body,
                                "native field did not accept actual maximized-window text")
            letters(native, keyboard, "/")
            slashed = wait_native(native, win, proc, output, lambda _, body: SMALL + WIDE + "/" in body,
                                  "native field did not accept the literal slash")
            key(native, keyboard, 0x08, 0x08)
            erased = wait_native(native, win, proc, output,
                                 lambda _, body: SMALL + WIDE in body and SMALL + WIDE + "/" not in body,
                                 "native field did not erase the slash after backspace")
            samples = (narrow, widened, typed, slashed, erased)
            check(typed[0] == slashed[0] == erased[0] == widened[0], "windows shrank after native maximize")
            no_duplicates = all(visible_count(native["text_of"](shot), SMALL) == 1 for shot in samples)
            peak = max(native["classify"](shot)["duplicated_long_row_kinds"] for shot in samples)
            print(f"AGY_REAL_PREAUTH_TEXT mode={mode} actual_maximize={maxed} action={action} "
                  f"columns={narrow[0]}->{widened[0]} narrow_text=yes wide_text=yes literal_slash=yes erased=yes "
                  f"same_text_single_copy={no_duplicates} duplicated_long_row_kinds_max={peak} "
                  "input_still_unsubmitted=yes", flush=True)
    finally:
        if proc is not None and proc.poll() is None:
            subprocess.run([str(system / "taskkill.exe"), "/pid", str(proc.pid), "/t", "/f"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            proc.wait(timeout=8)
        os.close(key_fd)
        os.close(out_fd)
    check(not list(paths["HOME"].rglob("*oauth-token*")), "credential files from an unsubmitted text field")


def main():
    pin = json.loads((REPO / "cores/antigravity/antigravity-core.json").read_bytes())
    check(pin.get("version") == "1.5.29", "must use the pinned original Windows CLI")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="agy-owned-native-edit-redraw-", dir=os.environ["RUNNER_TEMP"]) as d:
        root = Path(d).resolve()
        exe = root / "cores/antigravity/agy.exe"
        exe.parent.mkdir(parents=True)
        win["stage_official"](exe)
        for mode in ("default", "always"):
            run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--owned", str(root), mode],
                                 cwd=root, env=win["fixture_environment"](root), stdin=subprocess.DEVNULL,
                                 capture_output=True, creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=85)
            captured = run.stdout.decode("utf-8", "replace").splitlines()
            lines = [line for line in captured if line.startswith("AGY_REAL_PREAUTH_TEXT ")]
            for line in captured:
                if line.startswith("AGY_PREAUTH_LOCAL_NAV "):
                    print(line, flush=True)
            error = run.stderr.decode("utf-8", "replace")
            known = tuple(x for x in (
                "native keyboard", "exact named local chooser", "named local selection was not positively identified: cloud",
                "named local selection was not positively identified: sso", "documented Cloud submenu",
                "native local SSO input", "native field did not", "entered text not visible",
                "must not start any authorization", "shrunk", "credential files", "did not reach its signed-out")
                          if x in error)
            safe_types = re.findall(r"(?m)^([A-Za-z]+(?:Error|Exception)):", error)
            check(run.returncode == 0 and len(lines) == 1,
                  f"native text redraw observation unavailable mode={mode} types={safe_types[-3:]} guards={known}")
            print(lines[0], flush=True)
    print("RESULT=ORIGINAL_NATIVE_PREAUTH_ACTIVE_TEXT; not the signed-in chat editor, command menu or response stream", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    if len(sys.argv) == 4 and sys.argv[1] == "--owned":
        owned(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
