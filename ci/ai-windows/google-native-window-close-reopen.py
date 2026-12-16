"""Close only a disposable classic Console Host during real signed-out Google login."""
import ctypes as c
from ctypes import wintypes as wt
import json
import msvcrt
import os
from pathlib import Path
import queue
import re
import runpy
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve()
H = wt.HANDLE
K = c.WinDLL("kernel32", use_last_error=True)
U = c.WinDLL("user32", use_last_error=True)
K.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
K.OpenProcess.restype = H
K.CloseHandle.argtypes = (H,)
K.WaitForSingleObject.argtypes = (H, wt.DWORD)
K.WaitForSingleObject.restype = wt.DWORD
K.GetConsoleWindow.restype = H
K.GetConsoleProcessList.argtypes = (c.POINTER(wt.DWORD), wt.DWORD)
K.GetConsoleProcessList.restype = wt.DWORD
K.QueryFullProcessImageNameW.argtypes = (H, wt.DWORD, c.c_wchar_p, c.POINTER(wt.DWORD))
U.IsWindowVisible.argtypes = (H,)
U.GetClassNameW.argtypes = (H, c.c_wchar_p, c.c_int)
U.ShowWindow.argtypes = (H, c.c_int)
U.PostMessageW.argtypes = (H, wt.UINT, c.c_size_t, c.c_ssize_t)


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def modules():
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    physical = runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py")))
    return tools, physical


def current_core():
    processes = (wt.DWORD * 32)()
    count = K.GetConsoleProcessList(processes, len(processes))
    check(0 < count <= len(processes), "dedicated Console Host process list")
    core = []
    for pid in processes[:count]:
        proc = K.OpenProcess(0x1000, False, pid)
        if not proc:
            continue
        try:
            chars = c.create_unicode_buffer(1024)
            size = wt.DWORD(len(chars))
            if K.QueryFullProcessImageNameW(proc, 0, chars, c.byref(size)) and Path(chars.value).name.lower() == "agy.exe":
                core.append(pid)
        finally:
            K.CloseHandle(proc)
    return core


def enter_google(keyboard, physical):
    key = physical["Key"]
    record = physical["Record"]
    K.WriteConsoleInputW.argtypes = (H, c.POINTER(record), wt.DWORD, c.POINTER(wt.DWORD))
    chars = (record * 4)(
        record(1, key(True, 1, 0x32, 3, ord("2"), 0)),
        record(1, key(False, 1, 0x32, 3, ord("2"), 0)),
        record(1, key(True, 1, 0x0D, 0x1C, 13, 0)),
        record(1, key(False, 1, 0x0D, 0x1C, 13, 0)))
    n = wt.DWORD()
    check(K.WriteConsoleInputW(keyboard, chars, len(chars), c.byref(n)) and n.value == len(chars),
          "could not type the app selection in the owned console")


def child(root, cp):
    tools, physical = modules()
    window = K.GetConsoleWindow()
    console_class = c.create_unicode_buffer(80)
    check(window and U.GetClassNameW(window, console_class, len(console_class))
          and console_class.value == "ConsoleWindowClass", "standalone classic Console Host unavailable")
    U.ShowWindow(window, 5)
    check(U.IsWindowVisible(window), "owned classic Console Host could not be shown")
    kfd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    ofd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard, output = (H(msvcrt.get_osfhandle(fd)) for fd in (kfd, ofd))
    check(K.SetConsoleCP(cp) and K.SetConsoleOutputCP(cp), "fixture Chinese codepage")
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    app = subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat"],
                           cwd=root, stdin=kfd, stdout=ofd, stderr=ofd)
    try:
        cutoff = time.monotonic() + 45
        selected = False
        while time.monotonic() < cutoff and app.poll() is None:
            body = tools["visible_console"]()
            if not selected and b"AI Portable" in body:
                enter_google(keyboard, physical)
                selected = True
            if selected and b"https://accounts.google.com/" in body:
                cores = current_core()
                if len(cores) == 1:
                    # Report only our test window/process IDs to the parent.
                    # The actual sign-in URL from visible cells stays in memory.
                    print(f"READY {window} {app.pid} {cores[0]}", flush=True)
                    app.wait(timeout=45)
                    return
            time.sleep(.2)
        raise AssertionError("real Google manual preauthorization not reached in the owned console")
    finally:
        if app.poll() is None:
            subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(app.pid), "/t", "/f"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        os.close(kfd)
        os.close(ofd)


def trial(root, stage, tools, cp):
    host = stage / str(cp)
    host.mkdir()
    env = tools["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    lock = root / ".antigravity.instance.lock"
    proc = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(HERE),
                             "--owned-console", str(root), str(cp)], cwd=root, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=subprocess.CREATE_NEW_CONSOLE)
    receipt = queue.Queue()
    threading.Thread(target=lambda: receipt.put(proc.stdout.readline()), daemon=True).start()
    processes = []
    killer = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
    try:
        raw = receipt.get(timeout=65)
        found = re.fullmatch(rb"READY ([0-9]+) ([0-9]+) ([0-9]+)\r?\n", raw)
        if not found:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
            why = proc.stderr.read(8192) if proc.poll() is not None else b""
            labels = tuple(word for word in (
                "standalone classic Console Host unavailable", "owned classic Console Host could not be shown",
                "real Google manual preauthorization not reached", "read Windows console geometry",
                "bounded native screen", "read Windows console characters",
                "dedicated Console Host process list", "could not type the app selection", "fixture Chinese codepage")
                           if word.encode() in why)
            types = tuple(kind for kind in ("KeyError", "TypeError", "ValueError", "OSError",
                                              "FileNotFoundError", "NameError", "AssertionError")
                          if (kind + ":").encode() in why)
            frames = tuple((int(num), fn.decode("ascii")) for num, fn in re.findall(
                rb"line ([0-9]+), in ([A-Za-z_]+)", why)[-6:])
            raise AssertionError(f"missing dedicated Console Host receipt, exit={proc.poll()}, "
                                 f"output_bytes={len(raw)}, known_errors={types}, labels={labels}, frames={frames}")
        wid, bat, agy = (int(x) for x in found.groups())
        check(len({proc.pid, bat, agy}) == 3 and U.IsWindowVisible(H(wid)), "owned visible window no longer present")
        check(tools["held"](lock), "Google lock not held during native authorization")
        for pid in (bat, agy):
            handle = K.OpenProcess(0x100000, False, pid)
            check(handle and K.WaitForSingleObject(handle, 0) == 258, "owned BAT/core not active")
            processes.append((pid, handle))
        # Deliver the same close request as X, not Ctrl+C or a forced kill.
        check(U.PostMessageW(H(wid), 0x10, 0, 0), "owned Windows WM_CLOSE could not be posted")
        proc.wait(timeout=16)
        check(all(K.WaitForSingleObject(handle, 12000) == 0 for _, handle in processes),
              "owned app/core survived standard window closure")
        check(not tools["held"](lock), "Google lock still held after closing actual Console Host")
        print(f"GOOGLE_NATIVE_WINDOW_CLOSE codepage={cp} active_original=True action=WM_CLOSE "
              "bat_exited=True original_exited=True lock_released=True", flush=True)
    finally:
        if proc.poll() is None:
            subprocess.run([str(killer), "/pid", str(proc.pid), "/t", "/f"], timeout=8,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            proc.wait(timeout=5)
        for pid, handle in processes:
            if K.WaitForSingleObject(handle, 0) == 258:
                # Failure cleanup is limited to the captured owned process.
                subprocess.run([str(killer), "/pid", str(pid), "/t", "/f"], timeout=8,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            K.CloseHandle(handle)
        proc.stdout.close()
        proc.stderr.close()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools, _ = modules()
    with tempfile.TemporaryDirectory(prefix="google-window-close-", dir=os.environ["RUNNER_TEMP"]) as fn:
        tmp = Path(fn).resolve()
        root, archive = tmp / "便携", tmp / "public-source.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        check(not pref.exists(), "owned clean Google profile required")
        data = json.dumps({"model": "", "effort": "", "mode": "",
                           "proxy": "http://127.0.0.1:1", "workspace": ".", "screen": "always"}).encode()
        pref.write_bytes(data)
        trial(root, tmp, tools, 936)
        trial(root, tmp, tools, 950)
        check(pref.read_bytes() == data and not list(pref.parent.rglob("*oauth-token*")), "unexpected profile or token transition")
        stage["assert_unchanged"](root, files)
        print("RESULT=GOOGLE_REAL_REOPEN_AFTER_WINDOW_CLOSE; still signed out, no typed authorization input", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--owned-console":
        check(os.environ.get("GITHUB_ACTIONS") == "true", "owned CI-only console")
        child(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
