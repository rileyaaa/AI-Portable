"""Run the unmodified BAT login inside an isolated Windows x64 pseudo-console.

Only synthetic input, never sign in. A loopback listener rejects connections at
the protocol greeting. No forwarding, TLS interception or terminal transcript.
"""
import ctypes as c
import json
import msvcrt
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys
import threading
import time

kernel = c.WinDLL("kernel32", use_last_error=True)
handle = c.c_void_p


class Startup(c.Structure):
    # Windows x64 STARTUPINFOEXW (zero-filled STARTUPINFOW except cb).
    _fields_ = [("cb", c.c_uint32), ("unused", c.c_byte * 100), ("attributes", handle)]


class Process(c.Structure):
    _fields_ = [("process", handle), ("thread", handle), ("pid", c.c_uint32), ("tid", c.c_uint32)]


def check(value, label):
    if not value:
        raise RuntimeError(label)


def console(root, events, hit, action):
    check_url = runpy.run_path(str(Path(__file__).with_name("login-probe.py")))["has_google_signin_url"]
    reader, writer = os.pipe()
    output, screen = os.pipe()
    terminal = handle()
    process = Process()
    attrs = None
    ready = threading.Event()
    milestones = set()

    def drain():
        buf = b""
        try:
            while chunk := os.read(output, 8192):
                if not ready.is_set():
                    buf = (buf + chunk)[-32768:]
                    visible = re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", buf).replace(b"\r", b"").replace(b"\n", b"")
                    for label, phrase in (("console", "CONSOLE_READY"), ("no-tty", "需要交互终端"),
                                          ("echo-error", "无法关闭输入回显"), ("start", "复制下方完整网址"),
                                          ("retry", "重新获取授权网址"), ("failed", "Failed to start")):
                        if phrase.encode() in visible:
                            milestones.add(label)
                    for tag in re.findall(rb"AGY-(?:VERIFY|ECHO|RESTORE|TTY|OS-[0-9]+)", visible):
                        milestones.add(tag.decode("ascii"))
                    if b"Ctrl+C" in visible:
                        milestones.add("notice")
                    if check_url(buf, streaming=True):
                        ready.set()
                        buf = b""
        except OSError:
            pass

    try:
        check(kernel.CreatePseudoConsole((50 << 16) | 512, handle(msvcrt.get_osfhandle(reader)),
                                         handle(msvcrt.get_osfhandle(screen)), 0, c.byref(terminal)) == 0, "ConPTY")
        threading.Thread(target=drain, daemon=True).start()
        size = c.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
        attrs = c.create_string_buffer(size.value)
        check(kernel.InitializeProcThreadAttributeList(attrs, 1, 0, c.byref(size)), "attribute list")
        check(kernel.UpdateProcThreadAttribute(attrs, 0, 0x20016, terminal, c.sizeof(handle), None, None), "terminal attribute")
        startup = Startup(cb=c.sizeof(Startup), attributes=c.addressof(attrs))
        # Reopen the pseudoconsole devices for both reading and writing like
        # a normal terminal. cmd redirection opens one-way handles instead.
        line = c.create_unicode_buffer(subprocess.list2cmdline(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--attached", action]))
        kernel.GetStdHandle.restype = handle
        saved = {key: kernel.GetStdHandle(key) for key in (-10, -11, -12)}
        try:
            for key in saved:
                check(kernel.SetStdHandle(key, None), "detach runner stream")
            check(kernel.CreateProcessW(sys.executable, line, None, None, False, 0x80000, None, str(root),
                                        c.byref(startup), c.byref(process)), "launch BAT")
        finally:
            for key, original in saved.items():
                kernel.SetStdHandle(key, handle(original))
            os.close(reader)
            os.close(screen)
        until = time.monotonic() + 80
        while not ready.wait(.2):
            if kernel.WaitForSingleObject(handle(process.process), 0) != 258:
                rc = c.c_uint32()
                kernel.GetExitCodeProcess(handle(process.process), c.byref(rc))
                raise RuntimeError(f"login exited before URL (exit {rc.value}, stages {sorted(milestones)})")
            check(time.monotonic() < until, f"no Google link on interactive console: {sorted(milestones)}")
        print("PASS interactive BAT displayed Google URL with required fields", action, flush=True)
        time.sleep(1)
        events.set()
        os.write(writer, b"synthetic-invalid-input\r")
        if not hit.wait(35):
            raise RuntimeError(f"no proxy greeting; stages {sorted(milestones)}")
        # Decline the launcher's retry prompt. The terminal is disposable.
        for _ in range(15):
            if kernel.WaitForSingleObject(handle(process.process), 1000) == 0:
                break
            os.write(writer, b"\r")
    finally:
        if terminal.value:
            kernel.ClosePseudoConsole(terminal)
        if attrs is not None:
            kernel.DeleteProcThreadAttributeList(attrs)
        if process.process:
            check(kernel.WaitForSingleObject(handle(process.process), 12000) == 0, "console cleanup")
            kernel.CloseHandle(handle(process.thread))
            kernel.CloseHandle(handle(process.process))
        os.close(writer)
        os.close(output)


def probe(root, scheme, marker, action="login"):
    config = root / "antigravity/home/menu.json"
    check(not config.exists(), "requires fresh preferences")
    print("Testing Google login via", scheme, flush=True)
    sent, hit = threading.Event(), threading.Event()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(.5)

        def reject():
            while listener.fileno() >= 0:
                try:
                    conn, _ = listener.accept()
                    with conn:
                        conn.settimeout(2)
                        if conn.recv(1) == marker and sent.is_set():
                            hit.set()
                except TimeoutError:
                    continue
                except OSError:
                    if listener.fileno() < 0:
                        return

        threading.Thread(target=reject, daemon=True).start()
        proxy = f"{scheme}://127.0.0.1:{listener.getsockname()[1]}"
        with config.open("x", encoding="utf-8") as stream:
            json.dump({"proxy": proxy}, stream)
        try:
            console(root, sent, hit, action)
            print("PASS Google login reached rejecting proxy", scheme, flush=True)
        finally:
            config.unlink()


if __name__ == "__main__":
    root = Path(os.environ["AI_ROOT"])
    check(os.environ.get("GITHUB_ACTIONS") == "true" and root.is_relative_to(Path(os.environ["RUNNER_TEMP"]))
          and not (root / ".git").exists() and c.sizeof(handle) == 8, "disposable x64 runner only")
    if sys.argv[1:] in (["--attached", "login"], ["--attached", "--continue"]):
        cmd = str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")
        # Use native descriptors. WindowsConsoleIO rejects a bidirectional
        # file object even though Win32 console devices support both rights.
        display = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
        try:
            os.write(display, b"CONSOLE_READY\r\n")
            keyboard = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
            try:
                rc = subprocess.call([cmd, "/d", "/c", "启动AI.bat", "--antigravity", sys.argv[2]],
                                     stdin=keyboard, stdout=display, stderr=display, cwd=root)
            finally:
                os.close(keyboard)
        finally:
            os.close(display)
        sys.exit(rc)
    for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP", "GEMINI_HOME", "CODEX_HOME"):
        os.environ[key] = os.environ["PROBE_EMPTY_HOME"]
    os.environ.update(NO_PROXY="*", ALL_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1")
    for scheme, marker in (("http", b"C"), ("socks5", b"\x05"), ("https", b"\x16")):
        probe(root, scheme, marker)
    # Signed-out interactive resume must reach the same official manual path.
    probe(root, "http", b"C", "--continue")
