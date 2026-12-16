"""Probe real classic Console Host clipboard paste at the hidden Google login prompt.

Only use an owned Windows Actions desktop, a known inert clipboard sentinel and
an existing deny-only local proxy. If this run has no foreground desktop, no
clipboard APIs or synthetic keystrokes are used and product behavior is unknown.
"""
import ctypes as c
from ctypes import wintypes as wt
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
K = c.WinDLL("kernel32", use_last_error=True)
U = c.WinDLL("user32", use_last_error=True)
K.GetConsoleWindow.restype = wt.HWND
K.GlobalAlloc.argtypes = (wt.UINT, c.c_size_t)
K.GlobalAlloc.restype = wt.HANDLE
K.GlobalLock.argtypes = (wt.HANDLE,)
K.GlobalLock.restype = c.c_void_p
K.GlobalUnlock.argtypes = (wt.HANDLE,)
K.GlobalFree.argtypes = (wt.HANDLE,)
U.IsWindowVisible.argtypes = (wt.HWND,)
U.SetForegroundWindow.argtypes = (wt.HWND,)
U.GetForegroundWindow.restype = wt.HWND
U.OpenClipboard.argtypes = (wt.HWND,)
U.SetClipboardData.argtypes = (wt.UINT, wt.HANDLE)
U.SetClipboardData.restype = wt.HANDLE
U.keybd_event.argtypes = (c.c_ubyte, c.c_ubyte, wt.DWORD, c.c_size_t)
K.GetConsoleMode.argtypes = (wt.HANDLE, c.POINTER(wt.DWORD))


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def got_focus(hwnd):
    if not hwnd or not U.IsWindowVisible(hwnd):
        return False
    U.SetForegroundWindow(hwnd)
    return U.GetForegroundWindow() == hwnd


def owned_clipboard(hwnd, data=None):
    check(U.GetForegroundWindow() == hwnd, "owned console lost focus before clipboard operation")
    check(U.OpenClipboard(hwnd), "owned runner clipboard not available")
    handle = None
    try:
        check(U.EmptyClipboard(), "cannot empty owned clipboard")
        if data is None:
            return
        exact = (data + "\0").encode("utf-16-le")
        handle = K.GlobalAlloc(0x0002, len(exact))
        check(handle, "cannot allocate fixture clipboard")
        target = K.GlobalLock(handle)
        check(target, "cannot write fixture clipboard")
        try:
            c.memmove(target, exact, len(exact))
        finally:
            K.GlobalUnlock(handle)
        check(U.SetClipboardData(13, handle), "cannot set fixture clipboard")
        handle = None  # successful transfer owns the buffer
    finally:
        if handle is not None:
            K.GlobalFree(handle)
        U.CloseClipboard()


def paste(hwnd):
    check(U.GetForegroundWindow() == hwnd, "owned console lost focus before paste")
    for vk, state in ((0x11, 0), (0x56, 0), (0x56, 2), (0x11, 2)):
        U.keybd_event(vk, 0, state, 0)


def main_child(root, cp):
    owned = runpy.run_path(str(HERE.with_name("google-native-window-close-reopen.py")))
    eof = runpy.run_path(str(HERE.with_name("google-manual-login-eof-cancel.py")))
    retry = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    win, physical = owned["modules"]()
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    window = K.GetConsoleWindow()
    if not got_focus(window):
        print(f"AGY_CLIPBOARD cp={cp} status=NO_FOREGROUND_WINDOW nothing_sent=1", flush=True)
        return
    kfd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    ofd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard = wt.HANDLE(msvcrt.get_osfhandle(kfd))
    current = None
    touched = False
    enter = (0x0D, 0x1C, 13, 0)
    quit_key = (0x30, 0x0B, ord("0"), 0)
    mode = wt.DWORD()
    control_marker = "OWNED-CONHOST-CLIPBOARD-CONTROL-ONLY"
    marker = retry["MARKER"]
    profile = root / "antigravity/home"
    prefs = profile / "menu.json"

    def keys(*sequence):
        eof["send_ordinary_keys"](physical, kfd, sequence)

    def wait(predicate, seconds=27):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            seen = win["visible_console"]().decode("utf-8", "replace")
            if predicate(seen):
                return seen
            if current.poll() is not None:
                break
            time.sleep(.18)
        return ""

    def run_batch(name):
        return subprocess.Popen([str(cmd), "/d", "/v:off", "/c", name], cwd=root,
                                stdin=kfd, stdout=ofd, stderr=ofd)

    try:
        check(K.SetConsoleCP(cp) and K.SetConsoleOutputCP(cp), "cannot set fixture codepage")
        control_path = root / "owned-clipboard-control.bat"
        control_path.write_bytes(('@echo off\r\nsetlocal\r\nset "X="\r\n'
            'set /p "X=OWNED_PASTE_READY: "\r\n'
            f'if "%X%"=="{control_marker}" (echo OWNED_PASTE_OK) else echo OWNED_PASTE_EMPTY\r\n').encode("ascii"))
        current = run_batch(control_path.name)
        check(wait(lambda v: "OWNED_PASTE_READY" in v), "classic control did not display its input prompt")
        if not got_focus(window):
            print(f"AGY_CLIPBOARD cp={cp} status=NO_FOREGROUND_AT_CONTROL nothing_sent=1", flush=True)
            return
        owned_clipboard(window, control_marker)
        touched = True
        paste(window)
        time.sleep(.6)
        keys(enter)
        base = wait(lambda v: "OWNED_PASTE_OK" in v or "OWNED_PASTE_EMPTY" in v, seconds=8)
        check(current.wait(timeout=9) == 0, "CMD clipboard control did not exit normally")
        if "OWNED_PASTE_OK" not in base:
            print(f"AGY_CLIPBOARD cp={cp} status=CLASSIC_CTRL_V_NOT_SUPPORTED control=0 no_google_trial=1", flush=True)
            return
        # Remove control contents before checking the hidden input's visible
        # cells. Keep the real auth URL solely in memory, never print it.
        os.write(ofd, b"\r\n" * 48)
        with retry["rejecting_proxy"]() as (proxy, sent, hit):
            profile.mkdir(parents=True, exist_ok=True)
            conf = json.dumps({"model":"","effort":"","mode":"","proxy":proxy,
                               "workspace":".","screen":"always"}).encode()
            prefs.write_bytes(conf)
            current = run_batch("启动AI.bat")
            check(wait(lambda v: "AI Portable" in v), "classic launcher picker unavailable")
            owned["enter_google"](keyboard, physical)
            check(wait(lambda v: "https://accounts.google.com/" in v and "不回显字符" in v
                            and len(owned["current_core"]()) == 1, seconds=38), "native signed-out prompt unavailable")
            check(K.GetConsoleMode(keyboard, c.byref(mode)), "cannot read actual prompt modes")
            hidden = not mode.value & 4
            check(got_focus(window), "owned input window lost foreground")
            check(marker not in win["visible_console"]().decode("utf-8", "replace"),
                  "auth-only marker present in old scrollback before paste")
            owned_clipboard(window, marker)
            sent.set()
            paste(window)
            time.sleep(.6)
            visible_before = win["visible_console"]().decode("utf-8", "replace")
            keys(enter)
            result = wait(lambda v: "AGY-AUTH-EXIT" in v or "AGY-AUTH-CANCEL" in v, seconds=45)
            observed = "AGY-AUTH-EXIT" in result and hit.is_set()
            pre_submit_echo = marker in visible_before
            refusal_echo = marker in result
            unprinted = not (pre_submit_echo or refusal_echo)
            print(f"AGY_CLIPBOARD cp={cp} status=NATIVE_RESULT baseline_control=1 native_proxy={observed} "
                  f"hidden_input={hidden} pre_submit_echo={pre_submit_echo} refusal_echo={refusal_echo} "
                  f"auth_marker_not_echoed={unprinted}", flush=True)
            if "AGY-AUTH-EXIT" in result:
                keys(enter)
            check(wait(lambda v: "Google 设置" in v and "S=重新开始会话" in v, seconds=15),
                  "native refusal or cancel did not return to ordinary settings")
            keys(quit_key, enter)
            check(wait(lambda v: "AI Portable" in v and not win["held"](root / ".antigravity.instance.lock"), seconds=15),
                  "settings did not return to picker")
            keys(quit_key, enter)
            check(current.wait(timeout=8) == 0, "classic BAT did not exit")
            check(prefs.read_bytes() == conf and not list(profile.rglob("*oauth-token*")),
                  "owned rejected input should leave preferences and account state unchanged")
            print(f"AGY_CLIPBOARD cp={cp} status=CLEAN_RETURN output_has_no_synthetic_input={unprinted}", flush=True)
    finally:
        if touched and got_focus(window):
            owned_clipboard(window)
        if current is not None and current.poll() is None:
            subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(current.pid), "/t", "/f"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=7)
            current.wait(timeout=8)
        os.close(kfd)
        os.close(ofd)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="agy-clipboard-proof-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "owned", base / "unrelated", base / "public-rc.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        for key in ("OPENAI_API_KEY","GEMINI_API_KEY","GOOGLE_API_KEY"):
            env.pop(key, None)
        child = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--classic", str(root), "950"],
                               cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                               creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=155)
        safe_output = [line for line in child.stdout.decode("utf-8", "replace").splitlines()
                       if line.startswith("AGY_CLIPBOARD ") and "http" not in line]
        for line in safe_output:
            print(line, flush=True)
        if child.returncode:
            known = child.stderr.decode("utf-8", "replace").splitlines()
            safe = [line for line in known if line.startswith("AssertionError: ") and "http" not in line]
            raise AssertionError("owned classic child: " + (safe[-1] if safe else "unclassified failure"))
        check(safe_output, "missing bounded clipboard receipt")
        plain = root / "owned-clipboard-control.bat"
        plain.unlink(missing_ok=True)
        stage["assert_unchanged"](root, files)
        check(not list(host.iterdir()), "probe wrote to the fixture host profile")
        print("AGY_CLIPBOARD official_oauth_success=NOT_TESTED signed_in_rendering=NOT_TESTED", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--classic":
        check(os.environ.get("GITHUB_ACTIONS") == "true" and sys.argv[3] == "950", "owned classic probe only")
        main_child(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
