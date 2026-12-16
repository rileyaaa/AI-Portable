"""Classify active Windows buffers after a controlled renderer exits abruptly."""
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
PRIMARY = "PORTABLE_PARENT_TEXT_7C"
ALT = "PORTABLE_CHILD_ALT_TEXT_8D"
OUTER = "PORTABLE_CALLER_ALT_TEXT_9E"
RETURNED = "PORTABLE_RETURN_PROMPT_4F"
ENTER_ALT = b"\x1b[?1049h"
LEAVE_ALT = b"\x1b[?1049l"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def renderer(signal, case):
    # This fixed renderer is a terminal-state fixture, not Antigravity or an
    # impersonated authenticated provider. It never reads stdin or networks.
    if case != "caller-alt-still-active":
        os.write(1, ENTER_ALT)
    os.write(1, ALT.encode("ascii") + b"\r\n")
    cutoff = time.monotonic() + 15
    while not signal.is_file() and time.monotonic() < cutoff:
        time.sleep(.05)
    check(signal.is_file(), "owned observer never released its renderer")
    if case == "cooperative-control":
        os.write(1, LEAVE_ALT)
        return 0
    return 37


def wait_view(native, w, out, predicate, label):
    until = time.monotonic() + 7
    while time.monotonic() < until:
        shot = native["snapshot"](out, w)
        body = native["text_of"](shot)
        if predicate(body):
            return body
        time.sleep(.12)
    raise AssertionError(label)



def geometry(win, native):
    fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    try:
        info = win["ConsoleInfo"]()
        handle = c.c_void_p(msvcrt.get_osfhandle(fd))
        check(native["K"].GetConsoleScreenBufferInfo(handle, c.byref(info)), "active buffer geometry unavailable")
        w = info.window
        return info.size.x, info.size.y, w.right - w.left + 1, w.bottom - w.top + 1
    finally:
        os.close(fd)


def owned(folder, case, product=None):
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    menu = runpy.run_path(str(product or REPO / "tool/antigravity/menu.py"))
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    key_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    out, key = (c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in (out_fd, key_fd))
    dll = native["K"]
    child = None
    signal = folder / "release-owned-renderer"
    try:
        check(dll.SetConsoleCP(950) and dll.SetConsoleOutputCP(950), "owned CP950 console unavailable")
        win["standalone_console_width"](out, 90)
        if case == "abrupt-no-scrollback":
            config = win["ConsoleInfo"]()
            check(dll.GetConsoleScreenBufferInfo(out, c.byref(config)), "owned fixture shape unavailable")
            pane = config.window
            check(dll.SetConsoleScreenBufferSize(out, win["Coord"](config.size.x, pane.bottom - pane.top + 1)),
                  "could not set the owned zero-scrollback control")
        with menu["console_modes"](dll, [key, out, out]):
            os.write(out_fd, PRIMARY.encode("ascii") + b"\r\n")
            wait_view(native, win, out, lambda b: PRIMARY in b, "ordinary caller text never appeared")
            if case == "caller-alt-still-active":
                os.write(out_fd, ENTER_ALT + OUTER.encode("ascii") + b"\r\n")
                wait_view(native, win, out, lambda b: OUTER in b and PRIMARY not in b,
                          "pre-existing caller alternate screen not established")

            start = native["text_of"](native["snapshot"](out, win))
            before = geometry(win, native)
            caller = menu["classic_console_buffer"]() if product else None
            dll.GetConsoleWindow.restype = c.c_void_p
            hwnd = dll.GetConsoleWindow()
            native["U"].IsWindowVisible.argtypes = (c.c_void_p,)
            native["U"].IsWindowVisible.restype = wt.BOOL
            visible_classic = bool(hwnd and native["U"].IsWindowVisible(hwnd))
            with menu["console_modes"](dll, [key, out, out]):
                child = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--render",
                                          str(signal), case], cwd=folder, stdin=subprocess.DEVNULL,
                                         stdout=out_fd, stderr=out_fd)
                inside = wait_view(native, win, out, lambda b: ALT in b and PRIMARY not in b,
                                   "actual alternate buffer with child text never appeared")
                signal.touch()
                exit_status = child.wait(timeout=13)
            time.sleep(.25)
            before_recovery = native["text_of"](native["snapshot"](out, win))
            after = geometry(win, native)
            # Only a visible classic console with demonstrable caller
            # scrollback and a now-window-sized buffer establishes a change.
            activated = bool(exit_status and visible_classic and before[1] > before[3] and after[:2] == after[2:])
            if product:
                if exit_status and caller is not None and caller[1] > caller[3]:
                    menu["classic_console_buffer"](leave_window_sized=True)
            elif activated:
                os.write(out_fd, LEAVE_ALT)
            time.sleep(.25)
            recovered = native["text_of"](native["snapshot"](out, win))
            os.write(out_fd, RETURNED.encode("ascii") + b"\r\n")
            visible = native["text_of"](native["snapshot"](out, win))
            if case == "cooperative-control":
                check(exit_status == 0 and PRIMARY in recovered and ALT not in recovered,
                      "control renderer's cooperative leave did not restore the ordinary buffer")
            if case == "caller-alt-still-active":
                check(OUTER in start and OUTER in inside, "inherited alternate state was not carried through the renderer")
            print("AGY_WIN_ALT_HANDOFF " + json.dumps({
                "case": case, "child_exit": exit_status,
                "caller_started_alternate": OUTER in start,
                "child_alt_visible": ALT in inside and PRIMARY not in inside,
                "original_primary_returns": PRIMARY in recovered,
                "primary_before_prototype": PRIMARY in before_recovery,
                "visible_classic": visible_classic,
                "caller_geom": before, "after_exit_geom": after,
                "only_proven_alt_restored": activated,
                "original_alternate_stays": OUTER in recovered,
                "old_child_frame_stays": ALT in recovered,
                "next_prompt_visible": RETURNED in visible,
                "next_prompt_on_primary": RETURNED in visible and PRIMARY in visible and ALT not in visible,
            }, sort_keys=True), flush=True)
            # Stop only the scratch terminal's alternate display before exit.
            os.write(out_fd, LEAVE_ALT)
    finally:
        if child is not None and child.poll() is None:
            signal.touch(exist_ok=True)
            child.kill()
            child.wait(timeout=6)
        os.close(out_fd)
        os.close(key_fd)


def main(product=None):
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows only")
    cases = ("cooperative-control", "abrupt-in-new-alt", "caller-alt-still-active", "abrupt-no-scrollback")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="owned-alt-handoff-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        for name in cases:
            folder = base / name
            folder.mkdir()
            argv = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--owned", str(folder), name]
            if product:
                argv.append(str(product))
            proc = subprocess.run(argv, cwd=folder, env=win["fixture_environment"](folder),
                                  stdin=subprocess.DEVNULL, capture_output=True,
                                  creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=45)
            output = [x for x in proc.stdout.decode("utf-8", "replace").splitlines()
                      if x.startswith("AGY_WIN_ALT_HANDOFF ")]
            raw = proc.stderr.decode("utf-8", "replace")
            guard = [q for q in ("caller text", "alternate screen not established", "child text never appeared",
                                 "cooperative leave", "inherited alternate state", "released its renderer",
                                 "CP950", "console geometry", "zero-scrollback", "buffer geometry") if q in raw]
            types = re.findall(r"(?m)^([A-Za-z]+(?:Error|Exception)):", raw)
            check(proc.returncode == 0 and len(output) == 1,
                  f"bounded Windows alternate-buffer case {name}: rc={proc.returncode} guards={guard} types={types[-3:]}")
            print(output[0], flush=True)
    print("RESULT=WINDOWS_CONTROLLED_VT_BUFFER_HANDOFF; no fake credential, official chat or model response", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--render":
        raise SystemExit(renderer(Path(sys.argv[2]), sys.argv[3]))
    if len(sys.argv) in (4, 5) and sys.argv[1] == "--owned":
        owned(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]) if len(sys.argv) == 5 else None)
    else:
        main(Path(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "--product" else None)
