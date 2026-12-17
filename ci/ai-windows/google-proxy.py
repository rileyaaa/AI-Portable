"""Run the unmodified BAT login inside an isolated Windows x64 pseudo-console.

Only synthetic input, never sign in. A loopback listener rejects connections at
the protocol greeting. No forwarding, TLS interception or terminal transcript.
"""
from contextlib import contextmanager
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


@contextmanager
def console(root, action):
    codex = action == "codex-login"
    settings = action == "settings"
    empty_resume = action == "--continue"
    drained = threading.Event()
    empty_seen, auth_seen = threading.Event(), threading.Event()
    restored = threading.Event()
    checks = runpy.run_path(str(Path(__file__).with_name("login-probe.py")))
    helper = runpy.run_path(str(root / "tool/codex-manual-login.py")) if codex else None

    def check_url(buf):
        if codex:
            return checks["has_codex_signin_url"](buf, helper)
        return checks["has_google_signin_url"](buf, streaming=True)

    reader, writer = os.pipe()
    output, screen = os.pipe()
    terminal = handle()
    process = Process()
    attrs = None
    ready = threading.Event()
    login_changed = threading.Event()
    milestones = set()

    def drain():
        buf = b""
        try:
            while chunk := os.read(output, 8192):
                if settings:
                    buf = (buf + chunk)[-8192:]
                    visible = re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", buf)
                    if "模型与思考强度".encode() in visible and "本地代理".encode() in visible:
                        ready.set()
                    if b"CONSOLE_RESTORED" in visible:
                        restored.set()
                    continue
                if empty_resume:
                    buf = (buf + chunk)[-32768:]
                    visible = re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", buf).replace(b"\r", b"").replace(b"\n", b"")
                    if b"[AGY-RESUME-EMPTY]" in visible:
                        empty_seen.set()
                    if (check_url(buf) or b"accounts.google.com" in visible or
                            "复制下方完整网址".encode() in visible or "重新获取授权网址".encode() in visible):
                        auth_seen.set()
                    continue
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
                    if check_url(buf):
                        ready.set()
                        buf = b""
                elif codex:
                    buf = (buf + chunk)[-2048:]
                    if "已结束上次登录".encode() in buf or "已取消官方账号登录".encode() in buf:
                        login_changed.set()
        except OSError:
            pass
        finally:
            drained.set()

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
                if empty_resume:
                    check(rc.value == 2, f"Empty resume exit {rc.value}, expected 2")
                    break
                raise RuntimeError(f"login exited before URL (exit {rc.value}, stages {sorted(milestones)})")
            check(time.monotonic() < until, f"no {action} link on interactive console: {sorted(milestones)}")
        provider = "Codex" if codex else "Google"
        if empty_resume:
            # Closing ConPTY flushes pending output. Validate after drain EOF,
            # not a racy process-exit snapshot. No input is sent in this path.
            kernel.ClosePseudoConsole(terminal)
            terminal = handle()
            check(drained.wait(10), "Empty resume console output did not drain")
            check(empty_seen.is_set(), "Missing empty-history rejection marker")
            check(not auth_seen.is_set(), "Empty resume started or retried sign-in")
        elif not settings:
            print(f"PASS interactive BAT displayed {provider} URL with required fields", action, flush=True)
        time.sleep(1)
        if codex:
            # Exercise Page Down / Insert in this disposable ConPTY only.
            os.write(writer, b"\x1b[6~\x1b[2~")
            check(not login_changed.wait(3) and kernel.WaitForSingleObject(handle(process.process), 0) == 258,
                  "Navigation cancelled or restarted the Codex login")
            print("PASS Codex manual wait survived console navigation", flush=True)
        yield writer, handle(process.process)
        if settings:
            check(restored.wait(15), "Google settings did not restore its original console")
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


def cancel_codex(client):
    writer, process = client
    os.write(writer, b"q")
    check(kernel.WaitForSingleObject(process, 20000) == 0, "Codex BAT cancellation timed out")
    rc = c.c_uint32()
    check(kernel.GetExitCodeProcess(process, c.byref(rc)) and rc.value == 130, f"Codex cancellation exit {rc.value}")


def reject_google(client, sent, hit):
    writer, process = client
    sent.set()
    os.write(writer, b"synthetic-invalid-input\r")
    check(hit.wait(35), "No Google proxy greeting")
    for _ in range(15):
        if kernel.WaitForSingleObject(process, 1000) == 0:
            return
        os.write(writer, b"\r")  # decline retry, not a second sign-in
    raise RuntimeError("Google BAT did not exit after declining retry")


def paired_login(root, action, sent, hit, *, google_first=False):
    # Exercise the same, unmodified BAT twice in distinct consoles. The direct
    # app-server and agy tests do not cover launcher locks, routing or CONIN$.
    def alive(client):
        check(kernel.WaitForSingleObject(client[1], 0) == 258, "Other login did not survive")

    mode = root / "home/mode"
    before = mode.read_bytes() if mode.is_file() else None
    if not google_first:
        with console(root, "codex-login") as codex, console(root, action) as google:
            alive(codex)
            cancel_codex(codex)
            alive(google)
            reject_google(google, sent, hit)
    else:
        with console(root, action) as google, console(root, "codex-login") as codex:
            alive(google)
            reject_google(google, sent, hit)
            alive(codex)
            cancel_codex(codex)
    check((mode.read_bytes() if mode.is_file() else None) == before, "Cancelled Codex login changed account mode")
    for name in ("auth.json", "auth-browser.json", "auth-account-json.json", "auth-transition.block"):
        check(not (root / "home" / name).exists(), "Unexpected Codex login state")
    print("PASS dual BAT authorization waits and independent exits, first:",
          "Google" if google_first else "Codex", flush=True)


def probe(root, scheme, marker, action="login", *, google_first=False):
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
            if scheme == "http":
                paired_login(root, action, sent, hit, google_first=google_first)
            else:
                with console(root, action) as google:
                    reject_google(google, sent, hit)
            print("PASS Google login reached rejecting proxy", scheme, flush=True)
        finally:
            config.unlink()


def empty_history_probe(root):
    config = root / "antigravity/home/menu.json"
    check(not config.exists(), "requires fresh preferences")
    accepted, stopped, observer_failed = threading.Event(), threading.Event(), threading.Event()
    owns_config = False
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(.1)

        def reject():
            while not stopped.is_set():
                try:
                    conn, _ = listener.accept()
                    accepted.set()  # any TCP connect is failure, before greeting
                    conn.close()
                except TimeoutError:
                    continue
                except OSError:
                    observer_failed.set()
                    return

        worker = threading.Thread(target=reject, daemon=True)
        worker.start()
        proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
        try:
            with config.open("x", encoding="utf-8") as stream:
                owns_config = True
                json.dump({"proxy": proxy}, stream)
            with console(root, "--continue"):
                pass
            check(not accepted.wait(.2), "Empty resume contacted its proxy")
        finally:
            stopped.set()
            worker.join(2)
            check(not worker.is_alive(), "Empty resume proxy observer did not stop")
            if owns_config:
                config.unlink()
        check(not observer_failed.is_set(), "Empty resume proxy observer failed")
        check(not accepted.is_set(), "Empty resume contacted its proxy")
    print("PASS empty-history BAT resume exits 2 with marker; no sign-in, retry or proxy connection", flush=True)


if __name__ == "__main__":
    root = Path(os.environ["AI_ROOT"])
    check(os.environ.get("GITHUB_ACTIONS") == "true" and root.is_relative_to(Path(os.environ["RUNNER_TEMP"]))
          and not (root / ".git").exists() and c.sizeof(handle) == 8, "disposable x64 runner only")
    if sys.argv[1:] in (["--attached", "login"], ["--attached", "--continue"], ["--attached", "codex-login"], ["--attached", "settings"]):
        cmd = str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")
        # Use native descriptors. WindowsConsoleIO rejects a bidirectional
        # file object even though Win32 console devices support both rights.
        display = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
        try:
            os.write(display, b"CONSOLE_READY\r\n")
            keyboard = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
            try:
                action = sys.argv[2]
                if action == "settings":
                    # Legacy code page in a private ConPTY, not a host setting.
                    check(kernel.SetConsoleCP(936) and kernel.SetConsoleOutputCP(936), "Fixture code page")
                    args = ["--antigravity", "--antigravity-menu"]
                else:
                    args = ["--codex", "login"] if action == "codex-login" else ["--antigravity", action]
                rc = subprocess.call([cmd, "/d", "/c", "启动AI.bat", *args],
                                     stdin=keyboard, stdout=display, stderr=display, cwd=root)
                if action == "settings":
                    check(not rc and kernel.GetConsoleCP() == 936 and kernel.GetConsoleOutputCP() == 936,
                          "Wrong exit or parent terminal code page changed")
                    os.write(display, b"CONSOLE_RESTORED\r\n")
            finally:
                os.close(keyboard)
        finally:
            os.close(display)
        sys.exit(rc)
    if sys.argv[1:] == ["--settings-only"]:
        for _ in range(2):
            with console(root, "settings") as (keys, proc):
                os.write(keys, b"q\r")
                check(kernel.WaitForSingleObject(proc, 20000) == 0, "Google settings exit timed out")
                rc = c.c_uint32()
                check(kernel.GetExitCodeProcess(proc, c.byref(rc)) and not rc.value, "Google settings exit failed")
        print("PASS Google menu UTF-8 on two Windows ConPTY starts; original code page restored")
        sys.exit(0)
    for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP", "GEMINI_HOME", "CODEX_HOME"):
        os.environ[key] = os.environ["PROBE_EMPTY_HOME"]
    os.environ.update(NO_PROXY="*", ALL_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1")
    for scheme, marker in (("http", b"C"), ("socks5", b"\x05"), ("https", b"\x16")):
        probe(root, scheme, marker)
    # Both launcher orders still exercise real official authorization waits.
    probe(root, "http", b"C", google_first=True)
    # Fresh profiles have no conversation to resume and must not start login.
    empty_history_probe(root)
