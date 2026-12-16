"""Measure abnormal alternate-buffer handoff on an actual Windows ConPTY."""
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
BEGIN = b"\x1b[?1049h"
END = b"\x1b[?1049l"
PRIMARY = "PTY_OWNED_PRIMARY_MARKER"
ALT = "PTY_OWNED_RENDERER_ALT_MARKER"
NEXT = "PTY_OWNED_PARENT_NEXT_PROMPT"
OUTER = "PTY_OWNED_CALLER_ALT_MARKER"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def render():
    case = os.environ["PTY_ALT_CASE"]
    if case != "caller-alt-preserved":
        os.write(1, BEGIN)
    os.write(1, ALT.encode("ascii") + b"\r\n")
    deadline = time.monotonic() + 9
    phase = Path.cwd() / "release-renderer"
    while time.monotonic() < deadline and not phase.exists():
        time.sleep(.05)
    check(phase.exists(), "controlled ConPTY renderer did not reach its visible frame")
    if case == "cooperative-leave":
        os.write(1, END)
        return 0
    return 37


def geom(output, helpers):
    fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    try:
        h = c.c_void_p(msvcrt.get_osfhandle(fd))
        info = helpers["ConsoleInfo"]()
        k = helpers["k"]
        check(k.GetConsoleScreenBufferInfo(h, c.byref(info)), "ConPTY server active geometry unavailable")
        pane = info.window
        return [info.size.x, info.size.y, pane.right - pane.left + 1, pane.bottom - pane.top + 1]
    finally:
        os.close(fd)


def wait_view(native, win, output, target):
    until = time.monotonic() + 6
    while time.monotonic() < until:
        body = native["text_of"](native["snapshot"](output, win))
        if target in body:
            return body
        time.sleep(.10)
    raise AssertionError("ConPTY server did not display owned frame")


def attached(cp):
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    native = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    adapter = runpy.run_path(str(REPO / "tool/antigravity/menu.py"))
    dll = win["k"]
    case = os.environ["PTY_ALT_CASE"]
    folder = Path.cwd()
    display, keyfd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY), os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    out, key = (c.c_void_p(msvcrt.get_osfhandle(fd)) for fd in (display, keyfd))
    child = None
    try:
        check(dll.SetConsoleCP(cp) and dll.SetConsoleOutputCP(cp), "ConPTY cold code page setup")
        with adapter["console_modes"](dll, [key, out, out]):
            os.write(display, PRIMARY.encode("ascii") + b"\r\n")
            wait_view(native, win, out, PRIMARY)
            if case == "caller-alt-preserved":
                os.write(display, BEGIN + OUTER.encode("ascii") + b"\r\n")
                wait_view(native, win, out, OUTER)
            before = geom(out, win)
            classic = adapter["classic_console_buffer"]()
            original_active_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
            compare = c.WinDLL("kernelbase", use_last_error=True).CompareObjectHandles
            compare.argtypes = (c.c_void_p, c.c_void_p)
            compare.restype = c.c_int32
            def compare_active():
                current_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
                try:
                    c.set_last_error(0)
                    same = bool(compare(c.c_void_p(msvcrt.get_osfhandle(original_active_fd)),
                                        c.c_void_p(msvcrt.get_osfhandle(current_fd))))
                    return [same, c.get_last_error()]
                finally:
                    os.close(current_fd)
            first_identity = compare_active()
            with adapter["console_modes"](dll, [key, out, out]):
                child = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--render"],
                                         cwd=folder, stdin=subprocess.DEVNULL, stdout=display, stderr=display)
                frame = wait_view(native, win, out, ALT)
                (folder / "release-renderer").touch()
                rc = child.wait(timeout=12)
            after = geom(out, win)
            last_identity = compare_active()
            os.close(original_active_fd)
            os.write(display, NEXT.encode("ascii") + b"\r\n")
            resumed = wait_view(native, win, out, NEXT)
            info = {"case": case, "code_page": cp, "exit": rc, "before": before, "after": after,
                    "visible_classic_detector": classic is not None, "actual_child_frame_visible": ALT in frame,
                    "compare_reopened_before": first_identity, "compare_reopened_after": last_identity,
                    "parent_text_visible_at_next_prompt": PRIMARY in resumed,
                    "caller_alt_visible_at_next_prompt": OUTER in resumed,
                    "child_frame_visible_at_next_prompt": ALT in resumed}
            scratch = folder / "receipt.pending"
            scratch.write_text(json.dumps(info, sort_keys=True), encoding="ascii")
            scratch.replace(folder / "receipt.json")
            # Retain the actual externally visible frame while the owner
            # reads the pipe, so an automatic exit sequence cannot mask it.
            until = time.monotonic() + 10
            while time.monotonic() < until and not (folder / "observer-finished").exists():
                time.sleep(.05)
            check((folder / "observer-finished").is_file(), "external ConPTY did not inspect the live next prompt")
            os.write(display, END)
        check(dll.GetConsoleCP() == cp and dll.GetConsoleOutputCP() == cp,
              "fixture parent codepage was not restored")
        os.write(display, b"FIXTURE_PARENT_CP_RESTORED\r\n")
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child.wait(timeout=6)
        os.close(display)
        os.close(keyfd)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    Console = helper["Console"]
    # Keep the production ConPTY transport: change only the private test
    # driver's script name for the process running inside that pseudoconsole.
    Console.__enter__.__globals__["__file__"] = str(HERE)
    with tempfile.TemporaryDirectory(prefix="owned-conpty-alt-handoff-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        for case, cp in (("cooperative-leave", 950), ("abrupt-child-stays", 950), ("caller-alt-preserved", 936)):
            folder = base / case
            folder.mkdir()
            env = helper["fixture_environment"](folder)
            env.pop("OPENAI_API_KEY", None)
            env["PTY_ALT_CASE"] = case
            try:
                with Console(folder, env, columns=100, codepage=cp) as ui:
                    ui.need(NEXT, timeout=30)
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline and not (folder / "receipt.json").exists():
                        time.sleep(.08)
                    info = json.loads((folder / "receipt.json").read_bytes())
                    with ui.cv:
                        before_exit = bytes(ui.text)
                    i = before_exit.find(ALT.encode("ascii"))
                    j = before_exit.find(NEXT.encode("ascii"))
                    check(0 <= i < j, "external capture did not present child then parent in one terminal")
                    info["enter_alt_before_frame"] = BEGIN in before_exit[:i]
                    info["leave_alt_between_child_and_parent"] = END in before_exit[i:j]
                    (folder / "observer-finished").touch()
                    ui.finish()
            finally:
                (folder / "observer-finished").touch(exist_ok=True)
            print("AGY_CONPTY_ALT_HANDOFF " + json.dumps(info, sort_keys=True), flush=True)
            check(not info["visible_classic_detector"], "hidden pseudoconsole incorrectly counted as visible classic")
    print("RESULT=CONTROLLED_CONPTY_TRANSITIONS_ONLY; no authenticated Google session or Windows Terminal desktop claim", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows only")
    if sys.argv[1:] == ["--render"]:
        raise SystemExit(render())
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture-console":
        attached(int(sys.argv[2]))
    else:
        main()
