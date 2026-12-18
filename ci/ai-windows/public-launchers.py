"""Public Windows launcher checks: synthetic by default, pinned upstream pre-auth opt-in only."""
import base64
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tarfile
import threading
import tomllib
import time
import runpy
import urllib.request
import zipfile
from urllib.parse import parse_qs, urlsplit

if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true" or c.sizeof(c.c_void_p) != 8:
    raise SystemExit("Disposable Windows x64 runner required")

import msvcrt

ROOT = Path(__file__).resolve().parents[2]
k = c.WinDLL("kernel32", use_last_error=True)
Handle = c.c_void_p
k.GetStdHandle.restype = Handle
k.GetStdHandle.argtypes = (c.c_int,)
k.SetStdHandle.argtypes = (c.c_int, Handle)
k.WaitForSingleObject.argtypes = (Handle, c.c_uint32)
k.GetExitCodeProcess.argtypes = (Handle, c.POINTER(c.c_uint32))
k.CloseHandle.argtypes = (Handle,)
k.ClosePseudoConsole.argtypes = (Handle,)
k.ResizePseudoConsole.argtypes = (Handle, c.c_uint32)
k.ResizePseudoConsole.restype = c.c_long
WIN = Path(os.environ["SystemRoot"])
CMD = WIN / "System32/cmd.exe"
PS = WIN / "System32/WindowsPowerShell/v1.0/powershell.exe"


class Startup(c.Structure):
    # x64 STARTUPINFOEXW.
    _fields_ = [("cb", c.c_uint32), ("unused", c.c_byte * 100), ("attributes", Handle)]


class Process(c.Structure):
    _fields_ = [("process", Handle), ("thread", Handle), ("pid", c.c_uint32), ("tid", c.c_uint32)]


def check(ok, name):
    if not ok:
        raise AssertionError(name)


def fixture(root, host, *, official=False):
    for name in (
        "启动AI.bat", "run-ai.ps1", "run-antigravity.ps1", "tool/portable-process.ps1",
        "tool/automation/portable-automation.ps1", "tool/antigravity-core.ps1",
        "tool/antigravity-skills.ps1", "tool/antigravity/menu.py",
    ):
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    # Copy only runner Python's public interpreter and standard library into
    # the fixture; the tested launcher cannot resolve the host Python.
    pybase, pyout = Path(sys.base_prefix), root / "tool/python"
    pyout.mkdir()
    shutil.copyfile(sys.executable, pyout / "python.exe")
    for glob in ("python*.dll", "vcruntime*.dll"):
        for dll in pybase.glob(glob):
            shutil.copyfile(dll, pyout / dll.name)
    for name in ("Lib", "DLLs"):
        shutil.copytree(pybase / name, pyout / name,
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test", "tests", "ensurepip"))
    node = root / "tool/node/node.exe"
    node.parent.mkdir()
    node.write_bytes(b"This inert marker must never execute")
    # Keep the actual skill entry path validation, but don't require PyYAML or
    # import the bundled skill space in this public integration probe.
    (root / "tool/antigravity-skills.py").write_text(
        "import os,sys\nfrom pathlib import Path\n"
        "assert Path(sys.argv[1]) == Path(os.environ['HOME'])\n"
        "assert Path(sys.executable) == Path(__file__).parent / 'python/python.exe'\n", encoding="utf-8")
    # The actual Codex selector/auth functions run in their own PS tests. Its
    # concurrent BAT slot has an inert adapter, never the upstream Codex binary.
    (root / "run-codex.ps1").write_text("""
$ErrorActionPreference = 'Stop'
if ($env:CODEX_HOME -ne (Join-Path $PSScriptRoot 'home') -or $env:GEMINI_HOME) { exit 3 }
$lock = [IO.File]::Open((Join-Path $PSScriptRoot '.codex-portable.instance.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    Write-Host 'FIXTURE_CODEX_READY'
    if ((Read-Host 'Fixture Codex wait') -cne 'finish') { exit 3 }
} finally { $lock.Dispose() }
exit 0
""", encoding="utf-8-sig")
    exe = root / "cores/antigravity/agy.exe"
    exe.parent.mkdir(parents=True)
    if official:
        stage_official(exe)
        return
    csc = WIN / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(csc), "/nologo", "/noconfig", "/platform:x64", "/target:exe",
                    "/out:" + str(exe), str(Path(__file__).with_name("fixture-agy.cs"))],
                   check=True, cwd=host, stdin=subprocess.DEVNULL, timeout=30)
    # The manifest is disposable. Do not ship or modify cores/antigravity.
    (exe.parent / "antigravity-core.json").write_text(json.dumps({
        "version": "1.0.0", "sha512": hashlib.file_digest(exe.open("rb"), "sha512").hexdigest(),
        "url": "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.0.0-1/windows-x64/cli_windows_x64.exe",
    }), encoding="utf-8")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Official CLI download must not redirect")


def stage_official(exe):
    """Direct publisher download; runtime binary is never stored or uploaded."""
    pin_src = ROOT / "cores/antigravity/antigravity-core.json"
    pin = json.loads(pin_src.read_bytes())
    version = pin.get("version", "")
    digest = pin.get("sha512", "")
    url = pin.get("url", "")
    check(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) and re.fullmatch(r"[a-f0-9]{128}", digest)
          and re.fullmatch(r"https://storage\.googleapis\.com/antigravity-public/antigravity-cli/" + re.escape(version)
                           + r"-[0-9]+/windows-x64/cli_windows_x64\.exe", url),
          "Pinned official Google release URL or SHA-512")
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    seen, hashed = 0, hashlib.sha512()
    until = time.monotonic() + 120
    partial = exe.with_suffix(".partial")
    try:
        with opener.open(url, timeout=25) as source, partial.open("xb") as target:
            check(source.status == 200 and source.geturl() == url, "Official download source/status")
            while part := source.read(1 << 20):
                seen += len(part)
                check(seen <= 384 * (1 << 20) and time.monotonic() <= until, "Official CLI transfer budget")
                target.write(part)
                hashed.update(part)
        check(hashed.hexdigest() == digest, "Official CLI SHA-512 mismatch")
        partial.replace(exe)
        shutil.copyfile(pin_src, exe.with_name(pin_src.name))
    finally:
        partial.unlink(missing_ok=True)
    print("PASS official Google CLI download pinned to " + version + " SHA-512; not redistributed", flush=True)


class Console:
    def __init__(self, root, env, *, columns=100, codepage=936):
        self.root, self.env, self.columns, self.codepage = root, env, columns, codepage
        self.pty = Handle()
        self.proc = Process()
        self.text = bytearray()
        self.cv = threading.Condition()
        self.mark = 0
        self.closed = False

    def __enter__(self):
        self.read, self.keys = os.pipe()
        self.out, self.screen = os.pipe()
        self.attrs = None
        try:
            check(k.CreatePseudoConsole((35 << 16) | self.columns, Handle(msvcrt.get_osfhandle(self.read)),
                                        Handle(msvcrt.get_osfhandle(self.screen)), 0, c.byref(self.pty)) == 0, "CreatePseudoConsole")
            self.drain = threading.Thread(target=self.collect, daemon=True)
            self.drain.start()
            size = c.c_size_t()
            k.InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
            buf = c.create_string_buffer(size.value)
            check(k.InitializeProcThreadAttributeList(buf, 1, 0, c.byref(size)), "attribute list")
            self.attrs = buf
            check(k.UpdateProcThreadAttribute(buf, 0, 0x20016, self.pty, c.sizeof(Handle), None, None), "ConPTY attribute")
            startup = Startup(cb=c.sizeof(Startup), attributes=c.addressof(buf))
            line = c.create_unicode_buffer(subprocess.list2cmdline(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--fixture-console", str(self.codepage)]))
            block = c.create_unicode_buffer("".join(f"{key}={value}\0" for key, value in sorted(
                self.env.items(), key=lambda kv: kv[0].upper())) + "\0")
            saved = {i: k.GetStdHandle(i) for i in (-10, -11, -12)}
            try:
                for i in saved:
                    check(k.SetStdHandle(i, None), "detach runner pipe")
                check(k.CreateProcessW(sys.executable, line, None, None, False, 0x80400,
                                       block, str(self.root), c.byref(startup), c.byref(self.proc)), "create fixture console")
            finally:
                for i, h in saved.items():
                    k.SetStdHandle(i, Handle(h))
        except BaseException:
            self.__exit__(None, None, None)
            raise
        finally:
            os.close(self.read)
            os.close(self.screen)
        return self

    def collect(self):
        try:
            while chunk := os.read(self.out, 4096):
                with self.cv:
                    self.text.extend(chunk)
                    self.cv.notify_all()
        except OSError:
            pass
        finally:
            with self.cv:
                self.closed = True
                self.cv.notify_all()

    def need(self, marker, timeout=45):
        needle = marker.encode("utf-8")
        until = time.monotonic() + timeout
        with self.cv:
            while len(self.text) <= 131072:
                # Strip CSI positioning and colour; do not decode cursor
                # controls or expose an arbitrary failing terminal transcript.
                cleaned = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", self.text[self.mark:])
                if needle in cleaned:
                    return
                if self.closed or k.WaitForSingleObject(self.proc.process, 0) != 258 or time.monotonic() >= until:
                    break
                self.cv.wait(min(1.0, max(0, until - time.monotonic())))
        tags = re.findall(rb"FIXTURE_FAILURE [A-Za-z0-9_ -]{1,50}|\[AGY-[A-Z0-9-]{1,25}\]|"
                          rb"Safety stop:|Failed to start|Session ended with exit code -?[0-9]+", self.text)
        raise AssertionError(f"Missing console marker {marker!r}; fixed diagnostics={tags[:8]}")

    def bootstrap_observation(self):
        until = time.monotonic() + 18
        with self.cv:
            while len(self.text) <= 131072:
                current = bytes(self.text)
                # Official sign-in UI only; never open a URL or enter any key.
                cleared = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", current).lower()
                signedout = any(label in cleared for label in (
                    b"continue with google", b"google oauth", b"sign in", b"sign-in",
                    b"select an authentication", b"login method"))
                if signedout or self.closed or time.monotonic() >= until:
                    return signedout, b"\x1b[?1049h" in current, b"\xef\xbf\xbd" not in current
                self.cv.wait(0.25)
        raise AssertionError("Exceeded native bootstrap display budget")

    def official_code_prompt(self):
        until = time.monotonic() + 8
        with self.cv:
            while len(self.text) <= 131072 and not self.closed:
                body = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", self.text[self.mark:]).lower()
                # At narrow widths the native console can wrap inside these
                # phrases; don't log, expose or follow the OAuth link itself.
                body = re.sub(rb"\s+", b"", body)
                if b"authorizationcode" in body:
                    return "callback announced" if b"fullcallbackurl" in body or b"fullurlofthepage" in body else "code announced"
                if time.monotonic() >= until:
                    break
                self.cv.wait(min(.25, max(0, until - time.monotonic())))
        return "native prompt wording not recognized"

    def interrupt_manual_login(self):
        with self.cv:
            self.mark = len(self.text)
        os.write(self.keys, b"\x03")
        until = time.monotonic() + 8
        with self.cv:
            while time.monotonic() < until:
                fresh = self.text[self.mark:]
                if b"[AGY-AUTH-CANCEL]" in fresh:
                    return "adapter cancel receipt"
                if b"Terminate batch job" in fresh:
                    return "Windows batch interrupt prompt"
                if self.closed or k.WaitForSingleObject(self.proc.process, 0) != 258:
                    return "console exited after Ctrl+C"
                self.cv.wait(.25)
        return "no explicit interrupt receipt before controlled close"

    def manual_link_evidence(self, auth_helper):
        # Compare a full wrapped URL against its visible native prompt without
        # printing, following, retaining or making any request to that link.
        # The simple parser remains the normal path; the bounded reconstruction
        # handles console hosts that wrap an OAuth parameter at a narrow column.
        until = time.monotonic() + 16
        with self.cv:
            while len(self.text) <= 131072:
                buf = bytes(self.text[self.mark:])
                if auth_helper["has_google_signin_url"](buf, streaming=True):
                    return "standard parser"
                visible = auth_helper["visible_bytes"](buf)
                joined = re.sub(rb"\s+", b"", visible)
                prefix = b"https://accounts.google.com/"
                for found in re.finditer(re.escape(prefix), joined):
                    tail = joined[found.start():]
                    end = re.search(
                        rb"(?i:thenpaste(?:the)?authorizationcode|paste(?:the)?authorizationcode|"
                        rb"enter(?:the)?authorizationcode|or,pastetheauthorizationcode)", tail)
                    if not end:
                        continue
                    candidate = tail[:end.start()]
                    if not re.fullmatch(rb"https://accounts\.google\.com/[\x21-\x7e]+", candidate):
                        continue
                    try:
                        url = urlsplit(candidate.decode("ascii"))
                        parts = parse_qs(url.query, keep_blank_values=True, strict_parsing=True, errors="strict")
                    except (UnicodeError, ValueError):
                        continue
                    if (url.netloc == "accounts.google.com"
                            and url.path in ("/o/oauth2/v2/auth", "/o/oauth2/auth")
                            and parts.get("response_type") == ["code"]
                            and all(len(parts.get(key, [])) == 1 and parts[key][0].strip()
                                    for key in ("client_id", "redirect_uri", "scope"))):
                        return "bounded wrapped URL"
                if self.closed or k.WaitForSingleObject(self.proc.process, 0) != 258 or time.monotonic() >= until:
                    terminal = re.sub(rb"\s+", b"", visible).lower()
                    markers = {
                        "https": b"https://" in terminal, "google_authority": b"accounts.google.com/" in terminal,
                        "client_id": b"client_id=" in terminal, "redirect_uri": b"redirect_uri=" in terminal,
                        "scope": b"scope=" in terminal, "code_prompt": b"authorizationcode" in terminal,
                        "auth_exit": b"[agy-auth-exit]" in terminal, "auth_cancel": b"[agy-auth-cancel]" in terminal,
                    }
                    return "not observed (" + ", ".join(k for k, v in markers.items() if v) + ")"
                self.cv.wait(.25)
        return "not observed (diagnostic cutoff)"

    def need_one(self, markers, timeout=55):
        until = time.monotonic() + timeout
        with self.cv:
            while len(self.text) <= 131072:
                body = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", self.text[self.mark:])
                for marker in markers:
                    if marker.encode("utf-8") in body:
                        return marker, body
                if self.closed or k.WaitForSingleObject(self.proc.process, 0) != 258 or time.monotonic() >= until:
                    break
                self.cv.wait(min(0.5, max(0, until - time.monotonic())))
        raise AssertionError("Expected native launcher choice not shown: " + ", ".join(markers))

    def need_google_link(self, is_complete):
        until = time.monotonic() + 30
        with self.cv:
            while len(self.text) <= 131072 and not self.closed:
                if is_complete(bytes(self.text), streaming=True):
                    return
                if k.WaitForSingleObject(self.proc.process, 0) != 258 or time.monotonic() >= until:
                    break
                self.cv.wait(min(0.5, max(0, until - time.monotonic())))
        raise AssertionError("Pinned official executable did not render a complete manual Google link")

    def resize(self, width):
        with self.cv:
            self.mark = len(self.text)
        check(k.ResizePseudoConsole(self.pty, (35 << 16) | width) == 0, "ResizePseudoConsole")

    def repaint_metrics(self, seconds=1):
        until = time.monotonic() + seconds
        with self.cv:
            while time.monotonic() < until and not self.closed:
                self.cv.wait(max(0, until - time.monotonic()))
            chunk = bytes(self.text[self.mark:])
        return (len(chunk), len(re.findall(rb"\x1b\[[0-?]*[ -/]*[JKHf]", chunk)),
                b"\x1b[?1049h" in chunk, b"\xef\xbf\xbd" in chunk)

    def send(self, text):
        with self.cv:
            self.mark = len(self.text)
        os.write(self.keys, text.encode("utf-8") + b"\r")

    def finish(self):
        self.need("FIXTURE_PARENT_CP_RESTORED")
        check(k.WaitForSingleObject(self.proc.process, 15000) == 0, "fixture console did not exit")
        rc = c.c_uint32()
        check(k.GetExitCodeProcess(self.proc.process, c.byref(rc)) and rc.value == 0, "fixture console exit")

    def __exit__(self, *_):
        if self.pty.value:
            k.ClosePseudoConsole(self.pty)
        os.close(self.keys)
        if self.proc.process:
            k.WaitForSingleObject(self.proc.process, 12000)
            k.CloseHandle(self.proc.thread)
            k.CloseHandle(self.proc.process)
        if self.attrs is not None:
            k.DeleteProcThreadAttributeList(self.attrs)
        os.close(self.out)


def attached(codepage):
    check(k.SetConsoleCP(codepage) and k.SetConsoleOutputCP(codepage), "initial code page fixture")
    display = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    try:
        bootstrap = os.environ.pop("AI_PUBLIC_AGY_BOOTSTRAP", "")
        if bootstrap == "stream":
            return attached_stream_fixture(display, keyboard)
        if bootstrap:
            return attached_native_bootstrap(display, keyboard, bootstrap)
        argv = [str(CMD), "/d", "/v:off", "/c"]
        factory_case = os.environ.pop("AI_PUBLIC_FACTORY_RESET_CASE", "")
        if factory_case:
            check(factory_case in ("refuse", "keep", "all", "menu-work-refuse", "menu-work-ok"),
                  "owned factory reset test mode")
            argv.append("清理缓存.bat")
            if factory_case.startswith("menu-work-"):
                # Same three prompts as the default BAT, but no final cmd pause.
                argv.append("-InteractiveMode")
            else:
                argv.extend(("-CleanAll",) if factory_case == "all" else ("-PreserveWork", "-PreservePlugins", "-PreserveSkills"))
        elif os.environ.pop("AI_PUBLIC_MIXED_RESET", "") == "1":
            argv.extend(("清理缓存.bat", "-InteractiveMode", "-PreserveWork", "-CleanSkills"))
        elif os.environ.pop("AI_PUBLIC_OLD_AGY_LOG_RESET", "") == "1":
            argv.extend(("清理缓存.bat", "-PreserveWork", "-PreservePlugins", "-PreserveSkills"))
        else:
            argv.append("启动AI.bat")
            if os.environ.pop("AI_PUBLIC_GOOGLE_DIRECT_RESUME", "") == "1":
                argv.extend(("--antigravity", "--continue"))
        resume_test = os.environ.pop("AI_PUBLIC_CODEX_TUI_RESUME", "")
        if resume_test:
            check(resume_test in ("last-draft", "last-history", "new-draft"), "owned TUI resume fixture mode")
            argv.append("--codex")
            if resume_test != "new-draft":
                argv.extend(("resume", "--last"))
            if resume_test in ("last-draft", "new-draft"):
                argv.append("Active fixture conversation: A19.")
            rc = subprocess.call(argv, stdin=keyboard, stdout=display, stderr=display)
            os.write(display, f"FIXTURE_DIRECT_CODEX_TUI_RC={rc}\r\n".encode("ascii"))
            return
        color_override = os.environ.pop("AI_PUBLIC_AGY_COLOR_FILE", "")
        if color_override:
            check(color_override == "theme", "unknown renderer fixture")
            argv.extend(("--antigravity", "--settings", "theme.fixture.json"))
            rc = subprocess.call(argv, stdin=keyboard, stdout=display, stderr=display)
            check(rc == 0 and k.GetConsoleCP() == codepage and k.GetConsoleOutputCP() == codepage,
                  "color setting fixture did not return or restore codepage")
            os.write(display, b"FIXTURE_PARENT_CP_RESTORED\r\n")
            return
        manual_codex = os.environ.pop("AI_PUBLIC_CODEX_CTRL_C_LOGIN", "")
        if manual_codex:
            import signal
            check(manual_codex == "manual", "explicit owned Codex authorization fixture")
            argv.extend(("--codex", "login"))
            with subprocess.Popen(argv, stdin=keyboard, stdout=display, stderr=display) as owned:
                previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
                try:
                    rc = owned.wait()
                finally:
                    signal.signal(signal.SIGINT, previous)
            os.write(display, f"FIXTURE_CODEX_LOGIN_CTRL_C_RC={rc}\r\n".encode("ascii"))
            return
        direct_login = os.environ.pop("AI_PUBLIC_AGY_DIRECT_LOGIN", "")
        if direct_login:
            import signal
            check(direct_login in ("login", "no-browser"), "explicit fixture login mode")
            if direct_login == "login":
                argv.extend(("--antigravity", "login"))
            else:
                argv.extend(("--antigravity", "login", "--no-browser"))
            with subprocess.Popen(argv, stdin=keyboard, stdout=display, stderr=display) as owned:
                # Only the driver ignores Ctrl+C, after CMD inherited the
                # original control-event disposition in its own child.
                previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
                try:
                    rc = owned.wait()
                finally:
                    signal.signal(signal.SIGINT, previous)
            os.write(display, f"FIXTURE_DIRECT_AGY_RC={rc}\r\n".encode("ascii"))
            return
        rc = subprocess.call(argv, stdin=keyboard, stdout=display, stderr=display)
        if factory_case:
            os.write(display, f"FIXTURE_FACTORY_RESET_EXIT={rc}\r\n".encode("ascii"))
        check(rc == (2 if factory_case in ("refuse", "menu-work-refuse") else 0), f"Launcher exit rc={rc}")
        check(k.GetConsoleCP() == codepage and k.GetConsoleOutputCP() == codepage, "restore parent code page")
        os.write(display, b"FIXTURE_PARENT_CP_RESTORED\r\n")
    finally:
        os.close(keyboard)
        os.close(display)


def attached_stream_fixture(display, keyboard):
    # Controlled stream of mixed-width text. This exercises the console
    # transport under resize; it is not output from Antigravity or a model.
    sys.path.insert(0, str(Path.cwd() / "tool/antigravity"))
    import menu
    native = Handle(msvcrt.get_osfhandle(display))
    with (menu.console_modes(k, [Handle(msvcrt.get_osfhandle(keyboard)), native, native]),
          os.fdopen(os.dup(keyboard), "r", encoding="utf-8") as keys):
        def stream(value):
            os.write(display, value.encode("utf-8"))
        stream("FIXTURE_STREAM_READY\r\n")
        for seq, width in enumerate((54, 128, 54), 1):
            check(keys.readline().strip() == str(width), "synthetic resize synchronization")
            info = ConsoleInfo()
            check(k.GetConsoleScreenBufferInfo(native, c.byref(info)) and info.size.x == width,
                  "synthetic child did not observe resized console")
            stream("\x1b[?1049h\x1b[2J\x1b[H生成第" + str(seq) + "段（简体／繁體）\r\n")
            for n in range(6):
                stream("\r\x1b[2K" + ("進度：测试" * (n + 1)) + f"{n + 1}/6\r\n")
                time.sleep(0.04)
            stream("\r\x1b[2KFIXTURE_STREAM_END_" + str(seq) + "\r\n")
            # ConPTY batches presents. Keep the alternate screen visible
            # until the consumer has observed its final status frame.
            check(keys.readline().strip() == "seen", "synthetic final frame synchronization")
            stream("\x1b[?1049lFIXTURE_STREAM_BACK_" + str(seq) + "\r\n")
        stream("FIXTURE_RESIZE_STREAM_CLEAN_EXIT\r\n")


def test_resized_console_transport(root, env):
    with Console(root, dict(env, AI_PUBLIC_AGY_BOOTSTRAP="stream"), columns=110, codepage=950) as con:
        con.need("FIXTURE_STREAM_READY")
        for seq, width in enumerate((54, 128, 54), 1):
            con.resize(width)
            con.send(str(width))
            con.need("生成第" + str(seq) + "段（简体／繁體）")
            con.need("FIXTURE_STREAM_END_" + str(seq))
            con.send("seen")
            con.need("FIXTURE_STREAM_BACK_" + str(seq))
        con.need("FIXTURE_RESIZE_STREAM_CLEAN_EXIT")
        check(k.WaitForSingleObject(con.proc.process, 15000) == 0 and b"\xef\xbf\xbd" not in con.text,
              "synthetic UTF-8 stream or cleanup")
    print("PASS synthetic Chinese stream 54→128→54 cols: begin/end after each resize, ANSI alternate buffer, clean exit; not native model output",
          flush=True)


def attached_native_bootstrap(display, keyboard, mode):
    check(mode in ("inline", "alt", "relocation"), "unknown bootstrap mode")
    root = Path.cwd()
    stage = root / ("signedout-" + mode)
    stage.mkdir()
    session = "antigravity/tmp/" + ("a" * 32)
    home = "antigravity/home" if mode == "relocation" else "home"
    paths = {name: stage / value for name, value in {
        "HOME": home, "USERPROFILE": home, "GEMINI_HOME": home + "/.gemini",
        "APPDATA": "config", "LOCALAPPDATA": "local", "PROGRAMDATA": "data",
        "XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "data", "XDG_CACHE_HOME": "cache",
        "TEMP": session, "TMP": session, "TMPDIR": session,
    }.items()}
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    env = {"SYSTEMROOT": str(WIN), "WINDIR": str(WIN), "ComSpec": str(CMD),
           "PATH": str(WIN / "System32"), "TERM": "xterm-256color",
           "HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1",
           "AGY_CLI_DISABLE_AUTO_UPDATE": "true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1",
           **{k: str(v) for k, v in paths.items()}}
    sys.path.insert(0, str(root / "tool/antigravity"))
    import menu
    exe = root / "cores/antigravity/agy.exe"
    # Pinned original, separate fresh profile, don't submit anything to it.
    args = menu.session_args([], menu.Preferences(), interactive_display=mode == "alt")
    if mode == "alt":
        args = menu.isolated_log_args(args, stage / "antigravity", env)
    with menu.console_modes(k, [Handle(msvcrt.get_osfhandle(keyboard)),
                                Handle(msvcrt.get_osfhandle(display)), Handle(msvcrt.get_osfhandle(display))]):
        proc = subprocess.Popen([str(exe), *args], cwd=stage, env=env, stdin=keyboard,
                                stdout=display, stderr=display)
        # Give the signed-out UI time to render. Reap the original process
        # tree while the console is still open before Windows removes files.
        try:
            proc.wait(timeout=11)
        except subprocess.TimeoutExpired:
            stopped = subprocess.run([str(WIN / "System32/taskkill.exe"), "/pid", str(proc.pid), "/t", "/f"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     timeout=10)
            check(stopped.returncode == 0 or proc.poll() is not None, "Stop the owned native bootstrap process")
            proc.wait(timeout=5)


def test_original_bootstrap(root, env):
    for mode in ("inline", "alt"):
        with Console(root, dict(env, AI_PUBLIC_AGY_BOOTSTRAP=mode), codepage=936) as console:
            auth, alt, valid = console.bootstrap_observation()
            trace = []
            if auth:
                for width in (54, 128, 54):
                    console.resize(width)
                    # Move among the original sign-in choices only; no Enter,
                    # prompt, auth request, or real credentials.
                    os.write(console.keys, b"\x1b[B\x1b[A")
                    trace.append((width, *console.repaint_metrics()))
            check(k.WaitForSingleObject(console.proc.process, 25000) == 0, "native test process tree still running")
            returncode = c.c_uint32()
            check(k.GetExitCodeProcess(console.proc.process, c.byref(returncode)) and returncode.value == 0,
                  "native bootstrap helper failed")
        stage = root / ("signedout-" + mode)
        check(stage.is_dir(), "official bootstrap did not start")
        dirs = [stage]
        links = []
        count = 0
        while dirs:
            for entry in dirs.pop().iterdir():
                i = entry.lstat()
                count += 1
                check(count < 2000, "official bootstrap state metadata budget")
                if getattr(i, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or (
                        stat.S_ISREG(i.st_mode) and i.st_nlink != 1):
                    name = entry.name if re.fullmatch(r"(?:agy|jetski|latest|current|cli)(?:[.-][a-z]{1,8}){0,2}", entry.name, re.I) else "other"
                    links.append((name, getattr(i, "st_reparse_tag", 0), i.st_nlink))
                elif stat.S_ISDIR(i.st_mode):
                    dirs.append(entry)
        print(f"Official signed-out bootstrap {mode}: signin_screen={auth}; alternate_buffer={alt}; "
              f"no_utf8_replacement={valid}; entries={count}; link_metadata={links}", flush=True)
        print(f"Native signed-out resize {mode} (columns, bytes, cursor/erase, switched buffer, replacement): {trace}",
              flush=True)
        check(auth and len(trace) == 3 and all(not item[-1] for item in trace), "native pre-auth resize trace incomplete")

        sys.path.insert(0, str(root / "tool/antigravity"))
        import menu
        if mode == "inline":
            alias = stage / "home/.gemini/antigravity-cli/cli.log"
            if alias.is_symlink() or (alias.exists() and alias.stat().st_nlink == 2):
                logs = alias.parent / "log"
                receipts = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in logs.glob("cli-*.log")
                            if not p.is_symlink() and p.is_file()}
                check(bool(receipts), "real legacy alias lacks dated log")
                try:
                    menu.check_profile(stage / "home")
                except menu.PortableError as exc:
                    check("AGY-PROFILE-LINK" in str(exc), "old-launch gate must cite a link")
                else:
                    raise AssertionError("Default native CLI log did not reproduce the old launch failure")
                menu.drop_legacy_log_alias(stage / "home")
                check(not alias.exists() and not alias.is_symlink(), "recognized native alias was not cleaned")
                menu.check_profile(stage / "home")
                check(all(hashlib.sha256((logs / name).read_bytes()).hexdigest() == sha for name, sha in receipts.items()),
                      "legacy original log was modified")
                print("PASS actual default agy log reproduced the legacy startup block; fixed startup keeps the log content",
                      flush=True)
            else:
                raise AssertionError("Default official startup did not create the observed legacy alias")
        else:
            target = stage / "antigravity/tmp" / ("a" * 32) / "agy.log"
            if not target.is_file():
                raise AssertionError("Official per-session log flag produced no normal log")
            else:
                check(target.stat().st_nlink == 1, "redirected original log has a second link")
                menu.check_profile(stage / "home")
                print("PASS official per-session log is a single ordinary file and the profile passes the unchanged gate",
                      flush=True)


def fixture_environment(host):
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "COMMONPROGRAMFILES",
        "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "COMPUTERNAME", "USERNAME",
        "OS", "PATH", "GITHUB_ACTIONS",
    }}
    env.update(USERPROFILE=str(host), HOME=str(host), APPDATA=str(host), LOCALAPPDATA=str(host),
               TEMP=str(host), TMP=str(host), HTTP_PROXY="http://127.0.0.1:1", OPENAI_API_KEY="fixture-only",
               HOST_SENTINEL="fixture-only")
    return env


def save_default_google_settings(terminal, prefs, *, verify_cancel=False):
    terminal.need("AI Portable")
    terminal.send("2")
    terminal.need("请先按 G 配置并保存")
    terminal.need("AI Portable")
    if verify_cancel:
        terminal.send("G")
        terminal.need("请先保存设置（D=保存默认）")
        terminal.send("0")
        terminal.need("AI Portable")
        check(not prefs.exists(), "Opening Google settings without saving created a settings file")
    terminal.send("G")
    terminal.need("保存默认模型")
    terminal.send("D")
    terminal.need("已保存设置")
    terminal.need("回车=开始会话")
    terminal.send("0")
    terminal.need("AI Portable")
    check(prefs.is_file(), "Explicit defaults weren't saved")


def real_short_directory(root):
    # Ask Windows for its real alias of this owned directory; do not create a
    # link or change NTFS policy when no short name was generated.
    short = k.GetShortPathNameW
    short.argtypes = (c.c_wchar_p, c.c_wchar_p, c.c_uint32)
    short.restype = c.c_uint32
    path = root.resolve()
    text = c.create_unicode_buffer(1024)
    written = short(str(path), text, len(text))
    check(0 < written < len(text), "read native short spelling of fixture")
    alias = Path(text.value)
    if alias == path:
        return None
    check(alias.resolve() == path and not alias.is_symlink(), "expected the same regular Windows directory")
    return alias


def verify_native_short_directory(root, host, alias):
    env = fixture_environment(host)
    version = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()
    command = subprocess.list2cmdline([str(CMD), "/d", "/v:off", "/s", "/c"])
    command += f' "call "{alias / "启动AI.bat"}" --antigravity --version"'
    result = subprocess.run(command, executable=str(CMD), cwd=alias, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
    output = result.stdout + result.stderr
    denied = "请从便携包客户端选择入口启动 Antigravity".encode() in output
    check(result.returncode == 0 and version in output,
          f"Native short launch failed: exit={result.returncode}, version={version in output}, "
          f"adapter_gate={denied}, bootstrap_stop={b'Safety stop:' in output}")
    check(not list(host.iterdir()), "short path test wrote to the synthetic host")
    print("PASS original Google version through real Windows BAT with an OS-issued short alias", flush=True)


def official_moved_work_file_options(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    prefs = profile / "menu.json"
    saved = b'{"model":"","effort":"","mode":"","proxy":"","workspace":"old-moved-project"}'
    prefs.write_bytes(saved)
    other = root / "work/display.json"
    other.parent.mkdir(parents=True, exist_ok=True)
    raw = b"unrelated document in the parent project"
    other.write_bytes(raw)

    def invoke(*args):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)

    task = invoke("--continue", "--settings", other.name)
    check(task.returncode == 2 and "按 W 重新选择".encode() in task.stderr,
          "moved work was not reported before processing its relative file option")
    check(b"--settings" not in task.stderr and other.read_bytes() == raw, "resume inspected another work directory")
    original = invoke("--version")
    pin = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()
    check(original.returncode == 0 and pin in original.stdout + original.stderr,
          "official version probe should still work for a moved project")
    check(prefs.read_bytes() == saved and not list(host.iterdir()), "diagnostic altered the profile or host")
    print("PASS Windows BAT rejects a moved work directory before relative file validation; "
          "original Google version remains readable without an account", flush=True)


def workspace_moved_during_settings(root, host):
    env = fixture_environment(host)
    home = root / "antigravity/home"
    home.mkdir(parents=True)
    work = root / "work"
    before, after = work / "before", work / "after"
    before.mkdir(parents=True)
    kept = b"project contents are not a launcher setting"
    (before / "keep.txt").write_bytes(kept)
    prefs = home / "menu.json"
    original = {"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1080",
                "workspace": before.name, "screen": "default"}
    prefs.write_text(json.dumps(original), encoding="utf-8")
    with Console(root, env, columns=92, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("回车=开始会话")
        before.rename(after)
        terminal.send("")
        terminal.need("保存的项目不可用")
        terminal.need("[W] 原工作目录已移动")
        terminal.send("W")
        terminal.need("work 下的项目目录")
        terminal.send(after.name)
        terminal.need("已保存设置。")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
        check(b"FIXTURE_MANUAL_AUTH_READY" not in terminal.text and b"FIXTURE_SESSION" not in terminal.text,
              "workspace reselection must not start authorization or a session")
    expected = dict(original, workspace=after.name)
    check(json.loads(prefs.read_bytes()) == expected, "reselection changed more than the project")
    check(not before.exists() and (after / "keep.txt").read_bytes() == kept,
          "reselection recreated or modified project files")
    check(not list(host.iterdir()) and not any((root / "antigravity/tmp").iterdir()),
          "reselection left host data or session temp")
    print("PASS real Windows BAT in CP936: project renamed with G open, same G offered W, no reauthorization or fallback project")


def fullwidth_menu_input(root, host):
    env = fixture_environment(host)
    home = root / "antigravity/home"
    with Console(root, env, columns=105, codepage=950) as term:
        term.need("AI Portable")
        term.send("２")
        term.need("请先按 G 配置")
        term.need("AI Portable")
        term.send("Ｇ")
        term.need("请先保存设置")
        term.send("Ｄ")
        term.need("已保存设置")
        term.send("４")
        term.need("查看登录状态")
        term.send("Ｗ")
        term.need("work 下的项目目录")
        term.send("版本２")
        term.need("已保存设置")
        term.send("Ｔ")
        term.need("Google 官方终端显示方式")
        term.send("２")
        term.need("已保存设置")
        term.send("０")
        term.need("AI Portable")
        term.send("１")
        term.need("FIXTURE_CODEX_READY")
        term.send("finish")
        term.finish()
    saved = json.loads((home / "menu.json").read_bytes())
    check(saved["screen"] == "default" and saved["workspace"] == "版本２"
          and (root / "work/版本２").is_dir() and not (root / "work/版本2").exists(),
          "menu key normalisation changed a user project name or missed terminal preference")
    check(not any((root / "antigravity/tmp").iterdir()) and not list(host.iterdir()) and
          not (root / "home/auth.json").exists() and not list(home.rglob("*oauth-token*")),
          "full-width settings opened an account or left scratch/host state")
    print("PASS Windows WinPS/CMD with CP950 ConPTY: full-width selector and Google settings keys work; full-width workspace text stayed exact",flush=True)


def google_extra_effort(root, host):
    env = fixture_environment(host)
    home = root / "antigravity/home"
    home.mkdir(parents=True)
    (home / "synthetic-login.fixture").write_bytes(b"not an account")
    (home / "synthetic-extra-effort.fixture").touch()
    prefs = home / "menu.json"
    with Console(root, env, columns=105, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("请先保存设置")
        terminal.send("2")
        terminal.need("来源：Google 官方 agy models")
        terminal.send("2")
        terminal.need("思考强度（Fixture Model）")
        terminal.need("很高 (xhigh)")
        terminal.send("3")
        terminal.need("已保存设置")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("2")
        terminal.need("FIXTURE_SESSION model=fixture-xhigh")
        terminal.send("finish")
        terminal.finish()
    saved = json.loads(prefs.read_bytes())
    check(saved["model"] == "fixture-xhigh" and saved["effort"] == "",
          "advertised slug not preserved exactly after model/effort selection")
    check(not any((root / "antigravity/tmp").iterdir()), "model selection left session files")
    print("PASS real Windows BAT with synthetic catalog: Extra High offered under the model, preserved and replayed as exact -xhigh slug", flush=True)

    # Separately ask the publisher-pinned Windows executable what its listing
    # returns on a new, isolated, signed-out profile. Do not attempt auth or
    # log raw provider output, and do not equate this to an account catalog.
    native = root / "official-offline-catalog"
    native.mkdir()
    exe = native / "agy.exe"
    stage_official(exe)
    fresh_home = native / "home"
    fresh_home.mkdir()
    for part in ("roaming", "local", "tmp"):
        (native / part).mkdir()
    fresh_env = dict(env, HOME=str(fresh_home), USERPROFILE=str(fresh_home),
                     GEMINI_HOME=str(fresh_home / ".gemini"), APPDATA=str(native / "roaming"),
                     LOCALAPPDATA=str(native / "local"), TEMP=str(native / "tmp"), TMP=str(native / "tmp"),
                     AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true",
                     HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                     ALL_PROXY="http://127.0.0.1:1", NO_COLOR="1", TERM="dumb")
    fresh_env.pop("OPENAI_API_KEY", None)
    result = subprocess.run([str(exe), "models"], cwd=native, env=fresh_env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=35, creationflags=subprocess.CREATE_NO_WINDOW)
    merged = (result.stdout + result.stderr).lower()
    check(b"accounts.google.com/" not in merged, "offline catalogue unexpectedly started a login flow")
    explicit_auth = bool(re.search(rb"not (?:logged|signed) in|no (?:valid |saved )?(?:credentials|token)|"
                                   rb"please (?:log|sign) in|authentication (?:required|failed)|agy login", merged))
    rows = re.findall(rb"(?m)^\s*(?:gemini|claude|orchestrator)[a-z0-9._-]*[ \t]+[^\r\n]+", result.stdout)
    check(not list(fresh_home.rglob("*oauth-token*")) and not list(host.iterdir()),
          "offline catalogue created a credential or wrote into host profile")
    print(f"Native signed-out models with outbound proxy unavailable: exit={result.returncode}; "
          f"auth diagnostic={explicit_auth}; plausible catalog rows={len(rows)}; no browser/code/credential", flush=True)


def execution_mode_selection(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "synthetic-login.fixture").write_bytes(b"inert auth status")
    prefs = profile / "menu.json"
    saved = {"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1080",
             "workspace": ".", "screen": "default"}
    original = json.dumps(saved).encode()
    prefs.write_bytes(original)

    # Same real launcher, same profile: Enter keeps plan; explicit 1 resets it.
    for answer, chosen in (("", "plan"), ("1", "default")):
        with Console(root, env, columns=110, codepage=936) as console:
            console.need("AI Portable")
            console.send("G")
            console.need("执行模式：plan")
            console.send("3")
            console.need("仅规划 (plan)")
            console.need("回车=2")
            console.send(answer)
            if chosen == "plan":
                console.need("已保留当前执行模式")
                check(prefs.read_bytes() == original, "preserving mode rewrote the saved profile")
            else:
                console.need("已保存设置")
                check(json.loads(prefs.read_bytes()) == dict(saved, mode=""), "mode reset changed other settings")
            console.send("0")
            console.need("AI Portable")
            console.send("2")
            console.need("FIXTURE_MODE " + chosen)
            console.need("FIXTURE_SESSION model=default proxy=http://127.0.0.1:1080")
            console.send("finish")
            console.finish()
            check(b"FIXTURE_MANUAL_AUTH_READY" not in console.text, "mode selection triggered login")
    check(not list(host.iterdir()), "mode selection wrote to the synthetic host")
    print("PASS Windows BAT: Enter retained plan with no profile write and passed --mode plan; "
          "explicit official default removed the mode flag only; no live account or session", flush=True)


def model_catalog_selection(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "synthetic-login.fixture").write_bytes(b"inert auth status")
    prefs = profile / "menu.json"
    saved = {"model": "fixture-high", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1080",
             "workspace": ".", "screen": "default"}
    original = json.dumps(saved).encode()
    prefs.write_bytes(original)
    with Console(root, env, columns=110, codepage=936) as console:
        console.need("AI Portable")
        console.send("G")
        console.need("模型与思考强度：fixture-high")
        console.send("2")
        console.need("Google 官方 agy models")
        console.need("回车=0")
        console.send("")
        console.need("模型与思考强度：fixture-high")
        check(prefs.read_bytes() == original, "browsing the loaded catalog changed the current model")
        console.send("2")
        console.need("Fixture Model")
        console.need("回车=0")
        console.send("2")
        console.need("较快 (low)")
        console.need("回车=2")
        console.send("")
        console.need("已保存设置")
        check(json.loads(prefs.read_bytes()) == saved, "retaining the previously saved reasoning level changed preferences")
        console.send("0")
        console.need("AI Portable")
        console.send("0")
        console.finish()
        check(b"FIXTURE_SESSION" not in console.text and b"FIXTURE_MANUAL_AUTH_READY" not in console.text,
              "model selection must not open an authenticated session or a login")
    check(not list(host.iterdir()), "model menu wrote to the synthetic host")
    print("PASS Windows BAT reachable catalog keeps saved model on Enter and keeps saved high effort "
          "when reselecting its model family; offline catalog fixture", flush=True)


def model_catalog_unavailable(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "synthetic-login.fixture").write_bytes(b"inert auth status")
    (profile / "synthetic-catalog-unavailable.fixture").write_bytes(b"return an offline list error")
    prefs = profile / "menu.json"
    saved = {"model":"fixture-high", "effort":"high", "mode":"plan", "proxy":"http://127.0.0.1:1080",
             "workspace":".", "screen":"default"}
    original = json.dumps(saved, ensure_ascii=True).encode()
    prefs.write_bytes(original)
    with Console(root, env, columns=110, codepage=936) as console:
        console.need("AI Portable")
        console.send("G")
        console.need("模型与思考强度")
        console.send("2")
        console.need("未更改已保存的模型")
        console.need("回车=0")
        console.send("")
        console.need("模型与思考强度：fixture-high")
        check(prefs.read_bytes() == original, "Enter while the catalog was unavailable reset the previous model")
        console.send("2")
        console.need("回车=0")
        console.send("1")
        console.need("已保存设置")
        check(json.loads(prefs.read_bytes()) == dict(saved, model="", effort=""),
              "Explicit default choice changed unrelated settings or failed to clear the model")
        console.send("0")
        console.need("AI Portable")
        console.send("0")
        console.finish()
        check(b"FIXTURE_SESSION" not in console.text and b"FIXTURE_MANUAL_AUTH_READY" not in console.text,
              "Catalog recovery must not start a model session or login")
    check(not list(host.iterdir()), "catalog recovery wrote to the synthetic host")
    print("PASS Windows BAT keeps the chosen model on catalog failure and Enter; explicit default resets only "
          "the model and thinking level; offline provider fixture", flush=True)


def stage_public_cleaner(root):
    # A disposable package, not the distributable archive: stage its real
    # BAT/PS/Python reset sources and a copy of the runner's Python runtime.
    files = {}

    def put(name, data):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        files[name] = [len(data), hashlib.sha256(data).hexdigest()]
        return path

    for name in ("清理缓存.bat", "tool/portable-reset.py"):
        put(name, (ROOT / name).read_bytes())
    for name in ("env.ps1", "run-ai.ps1", "run-codex.ps1", "run-antigravity.ps1"):
        put(name, b"# synthethic launcher or local preference; not executed\r\n")
    for name, data in (("Version_History/AI_API_Get_Models_Cherry_Rules.bat", b"@rem harmless Cherry fixture\r\n"),
                       ("home/skills/builtin/SKILL.md", b"ordinary fixture guide")):
        put(name, data)
        files[name].append(base64.b64encode(data).decode("ascii"))

    base = Path(sys.base_prefix)
    runtime = root / "tool/python"
    put("tool/python/python.exe", Path(sys.executable).read_bytes())
    for entry in list(base.glob("python*.dll")) + list(base.glob("vcruntime*.dll")) + list((base / "DLLs").iterdir()):
        if entry.is_file() and entry.suffix.lower() in (".dll", ".pyd"):
            put("tool/python/" + entry.name, entry.read_bytes())
    library = runtime / "portable-test-stdlib.zip"
    with zipfile.ZipFile(library, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        standard = base / "Lib"
        for entry in standard.rglob("*.py"):
            relative = entry.relative_to(standard)
            if not set(relative.parts) & {"site-packages", "test", "tests", "ensurepip", "idlelib"}:
                archive.write(entry, relative.as_posix())
    data = library.read_bytes()
    files["tool/python/portable-test-stdlib.zip"] = [len(data), hashlib.sha256(data).hexdigest()]
    put(f"tool/python/python{sys.version_info.major}{sys.version_info.minor}._pth", b"portable-test-stdlib.zip\r\n.\r\n")
    put("tool/python/Lib/site-packages/fixture-root.txt", b"ordinary directory sentinel")
    raw = json.dumps(files, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")
    bootstrap = "\n".join(f"    '{name}' = '{pin[1]}'" for name, pin in sorted(files.items())
                           if name == "tool/portable-reset.py" or (name.startswith("tool/python/") and name.count("/") == 2))
    cleaner = (ROOT / "清理缓存.ps1").read_text(encoding="utf-8-sig")
    cleaner = cleaner.replace("@@FACTORY_SHA@@", hashlib.sha256(raw).hexdigest())
    cleaner = cleaner.replace("# @@BOOTSTRAP@@", bootstrap)
    cleaner = cleaner.replace("@@FACTORY_DATA@@", base64.b64encode(raw).decode("ascii"))
    (root / "清理缓存.ps1").write_bytes(cleaner.replace("\n", "\r\n").encode("utf-8-sig"))
    return put


def verify_mixed_reset(root, host):
    env = fixture_environment(host)
    put = stage_public_cleaner(root)
    work = put("work/project/note.txt", b"work explicitly protected")
    plugin = put("home/plugins/sample.txt", b"keep via interactive response")
    custom = put("home/skills/user-made/SKILL.md", b"selected for cleaning")
    changed = root / "home/skills/builtin/SKILL.md"
    changed.write_bytes(b"locally edited guide")
    transient = put("tmp/sample.log", b"cache noise")
    credential = put("home/auth-browser.json", b"synthetic inert slot; not a credential")
    with Console(root, dict(env, AI_PUBLIC_MIXED_RESET="1"), columns=110, codepage=936) as terminal:
        terminal.need("插件 plugins：还原为发布状态")
        terminal.send("n")
        terminal.need("CLEANUP_PREVIEW")
        terminal.need("work 保留")
        terminal.need("plugins 保留")
        terminal.need("skills 还原")
        terminal.need("输入 RESET")
        check(all(path.is_file() for path in (work, plugin, custom, transient, credential)),
              "preview mutated the fixture before explicit confirmation")
        terminal.send("RESET")
        terminal.need("CLEANUP_RESET_OK")
        terminal.finish()
        check("工作区 work：还原为发布状态".encode() not in terminal.text and
              "技能 skills：还原为发布状态".encode() not in terminal.text,
              "a fixed retention/cleanup group was prompted again")
    check(work.read_bytes() == b"work explicitly protected" and plugin.read_bytes() == b"keep via interactive response"
          and credential.read_bytes() == b"synthetic inert slot; not a credential",
          "explicit preservation or normal excluded credential slot was touched")
    check(not custom.exists() and not transient.exists() and changed.read_bytes() == b"ordinary fixture guide",
          "real reset did not clean the explicitly selected skills or ordinary cache")
    check(not list(host.iterdir()), "reset modified the synthetic host profile")
    print("PASS actual Windows cleanup BAT: mixed retention/clean flags select only undecided plugins; "
          "explicit RESET preserves work and credentials, removes cache and restores skills", flush=True)



CHERRY_RESET_MEMBER = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def verify_factory_reset_transaction(root, host):
    """Offline real BAT/ConPTY against a disposable inventory and Win32 locks."""
    import contextlib
    from ctypes import wintypes as w

    env = fixture_environment(host)
    env.pop("OPENAI_API_KEY", None)
    put = stage_public_cleaner(root)
    cleaner = root / "清理缓存.ps1"
    rendered = cleaner.read_bytes()
    factory_cherry = (root / CHERRY_RESET_MEMBER).read_bytes()
    cherry = root / CHERRY_RESET_MEMBER
    cherry.write_bytes(b"REM local fixture edit; never executed\r\n")
    bundled_skill = root / "home/skills/builtin/SKILL.md"
    original_skill = bundled_skill.read_bytes()
    bundled_skill.write_bytes(b"user edited builtin skill")
    (root / "env.ps1").write_bytes(b"# user edit to shipped PS1, never run")
    changed = {
        "aaa-first-cache.bin": b"untouched if anything is blocked",
        "tmp/held-directory/held.log": b"normal open file; no deletion allowed",
        "logs/cache.log": b"ordinary disposable log",
        "cache/browser/profile/fixture-cookie": b"inert website state",
        "home/config.toml": b"inert old generated settings",
        "home/sessions/fixture.jsonl": b"inert session",
        "antigravity/home/menu.json": b'{"model":"inert-custom-model"}',
    }
    user_groups = {
        "work/fixture/project.txt": b"explicit work retention",
        "home/plugins/user-made/plugin.txt": b"explicit plugin retention",
        "home/.agents/plugins/user-made/metadata.txt": b"explicit marketplace retention",
        "home/skills/custom/SKILL.md": b"explicit skills retention",
    }
    kept = {
        "env.ps1": b"# user edit to shipped PS1, never run",
        "tmp/user-local.ps1": b"# complete reset still retains user PS1",
        "home/auth.json": b"inert active auth marker; not a credential",
        "home/auth-account-json.json": b"inert imported slot; not a credential",
        "home/auth-browser.json": b"inert official Codex slot; not a credential",
        "home/mode": b"browser",
        "home/logout-browser.block": b"inert logout marker",
        "home/logout-account_json.block": b"inert logout marker",
        "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token":
            b"inert Google slot; not a credential",
        "antigravity/home/.gemini/jetski-standalone-oauth-token-unified-session":
            b"inert Google legacy slot; not a credential",
        "login_json/import-fixture.json": b'{"refresh_token":"synthetic fixture; never used"}',
    }
    for name, data in (changed | user_groups | {k: v for k, v in kept.items() if k != "env.ps1"}).items():
        put(name, data)
    host_marker = host / "outside.bin"
    host_marker.write_bytes(b"unrelated host sentinel")

    def tree():
        # Compare paths and content, not directory mtimes from the temporary
        # locks and BAT startup leaf that must be gone when it exits.
        entries = {}
        for path in root.rglob("*"):
            key = path.relative_to(root).as_posix()
            check(not path.is_symlink(), "unexpected link in owned reset fixture")
            if path.is_dir():
                entries[key] = None
            else:
                with path.open("rb") as stream:
                    entries[key] = hashlib.file_digest(stream, "sha256").hexdigest()
        return entries

    def redirected(*args):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "清理缓存.bat", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=75)

    create = k.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE

    @contextlib.contextmanager
    def held(path, *, share=3):
        # Use real data access, not attribute-only access (which would not
        # take part in sharing). The descriptor denies DELETE sharing.
        file = create(str(path), 0x80000000, share, None, 3, 0x02200000, None)
        check(file != w.HANDLE(-1).value, "failed to hold disposable fixture path")
        try:
            yield
        finally:
            k.CloseHandle(file)

    def launch(mode):
        return Console(root, dict(env, AI_PUBLIC_FACTORY_RESET_CASE=mode), columns=210, codepage=936)

    baseline = tree()
    cleaner.write_bytes((ROOT / "清理缓存.ps1").read_bytes())
    try:
        source_tree = tree()
        rejected = redirected("-WhatIf")
        check(rejected.returncode != 0 and b"CLEANUP_NOT_PACKAGED" in rejected.stdout + rejected.stderr
              and tree() == source_tree, "raw source cleanup must refuse preview without mutation")
    finally:
        cleaner.write_bytes(rendered)
    check(tree() == baseline, "source qualification changed a package file")
    for args, expected in ((("-WhatIf",), b"CLEANUP_PREVIEW"),
                           (("-Yes",), b"CLEANUP_CANCELLED"),
                           (("-Yes", "-CleanAll"), b"CLEANUP_CANCELLED")):
        result = redirected(*args)
        check(result.returncode == 0 and expected in result.stdout + result.stderr
              and b"CLEANUP_RESET_OK" not in result.stdout + result.stderr and tree() == baseline,
              "redirected preview or legacy Yes changed the package")
    print("PASS source refuses cleanup; packaged -WhatIf and redirected -Yes never mutate", flush=True)

    active = root / ".antigravity.instance.lock"
    with active.open("xb"):
        pass
    try:
        with held(active, share=0):
            refused = redirected("-WhatIf")
        check(refused.returncode == 2 and b"CLEANUP_STOPPED stage=LOCK_GOOGLE" in refused.stdout + refused.stderr,
              "preview did not refuse an active Google package owner")
    finally:
        active.unlink()

    # An interrupted authorization must be resolved by the launcher rather
    # than being deleted or attributed to the wrong user account.
    transition = put("home/auth-transition.block", b"synthetic interrupted state")
    try:
        dirty = tree()
        refused = redirected("-WhatIf")
        check(refused.returncode == 2 and b"CLEANUP_STOPPED stage=INVENTORY" in refused.stdout + refused.stderr
              and tree() == dirty, "pending auth transition not protected")
    finally:
        transition.unlink()
    check(tree() == baseline, "active-owner or auth guard changed the package")
    print("PASS real Google owner lock and pending auth block both stop preview", flush=True)

    for relative in ("tmp/held-directory/held.log", "tmp/held-directory"):
        with held(root / relative):
            with launch("refuse") as terminal:
                terminal.need("CLEANUP_PREVIEW")
                terminal.need("输入 RESET")
                terminal.send("RESET")
                terminal.need("CLEANUP_STOPPED stage=RESET")
                terminal.need("FIXTURE_FACTORY_RESET_EXIT=2")
                terminal.finish()
        check(tree() == baseline, "busy file/directory caused a partial factory reset")
    print("PASS genuine busy file and folder both refuse RESET before any file changes", flush=True)

    # A changed scheduled item after the preview requires a new confirmation.
    # It must not partially apply changes to earlier planned files.
    race = root / "logs/cache.log"
    with launch("refuse") as terminal:
        terminal.need("CLEANUP_PREVIEW")
        terminal.need("输入 RESET")
        race.write_bytes(b"a different length owned test file")
        # The BAT owns one temporary directory while its console is still
        # open. Compare exact snapshot contents once it has removed that leaf.
        expected = dict(baseline)
        expected["logs/cache.log"] = hashlib.sha256(race.read_bytes()).hexdigest()
        terminal.send("RESET")
        terminal.need("CLEANUP_STOPPED stage=RECHECK")
        terminal.need("FIXTURE_FACTORY_RESET_EXIT=2")
        terminal.finish()
    check(tree() == expected, "a new plan silently applied after preview changed")
    race.write_bytes(changed["logs/cache.log"])
    check(tree() == baseline, "fixture drift controls changed unrelated bytes")
    print("PASS confirmed RESET refuses a stale preview and performs no partial writes", flush=True)

    with launch("keep") as terminal:
        terminal.need("CLEANUP_PREVIEW")
        terminal.need("输入 RESET")
        check(all((root / name).read_bytes() == data for name, data in changed.items()),
              "retry preview changed runtime fixtures")
        terminal.send("RESET")
        terminal.need("CLEANUP_RESET_OK")
        terminal.need("FIXTURE_FACTORY_RESET_EXIT=0")
        terminal.finish()
    check(all(not (root / name).exists() for name in changed)
          and cherry.read_bytes() == factory_cherry and bundled_skill.read_bytes() == b"user edited builtin skill"
          and all((root / name).read_bytes() == data for name, data in (kept | user_groups).items()),
          "after releasing the handles, real RESET must restore Cherry, remove runtime and preserve the selected groups")
    print("PASS released retry restores factory members and preserves both AI slots, PS1 and chosen groups", flush=True)

    with launch("all") as terminal:
        terminal.need("CLEANUP_PREVIEW")
        terminal.need("输入 RESET")
        terminal.send("RESET")
        terminal.need("CLEANUP_RESET_OK")
        terminal.need("FIXTURE_FACTORY_RESET_EXIT=0")
        terminal.finish()
    check(all(not (root / name).exists() for name in user_groups)
          and bundled_skill.read_bytes() == original_skill
          and all((root / name).read_bytes() == data for name, data in kept.items())
          and not any((root / name).exists() for name in (
              ".codex-portable.instance.lock", ".antigravity.instance.lock", ".codex-browser.instance.lock"))
          and not list(root.glob(".codex-cleanup-startup-*"))
          and host_marker.read_bytes() == b"unrelated host sentinel"
          and [p for p in host.rglob("*") if p.is_file()] == [host_marker],
          "full RESET did not restore chosen groups or modified protected/outside data")
    print("PASS explicit CleanAll restores selected groups and leaves protected and outside bytes unchanged", flush=True)


def verify_work_reset_link_diagnostics(root, host):
    put = stage_public_cleaner(root)
    kept = {put(name, b"synthetic state") for name in (
        "env.ps1", "work/keep.ps1", "home/plugins/user.txt", "home/skills/user.txt",
        "home/auth-browser.json", "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token")}
    cleared = {put(name, b"disposable test data") for name in ("work/change.txt", "tmp/one.tmp", "log/run.log")}
    witness = host / "unrelated.txt"
    witness.write_bytes(b"untouched sibling")
    snapshots = {path: path.read_bytes() for path in kept | cleared | {witness}}
    work_link = root / "work" / "测试-link"
    plugin_link = root / "home/plugins" / "opaque-link"

    def junction(path):
        subprocess.run([str(CMD), "/d", "/c", "mklink", "/J", str(path), str(host)],
                       check=True, capture_output=True, timeout=15)
        check(bool(getattr(path.lstat(), "st_reparse_tag", 0) == 0xA0000003), "fixture is not an NTFS junction")

    def select(terminal):
        for group, response in (("工作区 work", "Y"), ("插件 plugins", "N"), ("技能 skills", "N")):
            terminal.need(group + "：还原为发布状态")
            terminal.send(response)

    env = fixture_environment(host)
    junction(plugin_link)
    try:
        junction(work_link)
        try:
            with Console(root, dict(env, AI_PUBLIC_FACTORY_RESET_CASE="menu-work-refuse"),
                         columns=210, codepage=936) as terminal:
                select(terminal)
                terminal.need("CLEANUP_STOPPED stage=INVENTORY code=Stop")
                terminal.need("CLEANUP_BLOCKED_ENTRY kind=JUNCTION_OR_MOUNT scope=work path='work/测试-link'")
                terminal.need("FIXTURE_FACTORY_RESET_EXIT=2")
                terminal.finish()
                check(b"CLEANUP_PREVIEW" not in terminal.text and str(host).encode() not in terminal.text,
                      "unsafe Y/N/N scan prompted for deletion or leaked a link target")
            check(all(p.read_bytes() == data for p, data in snapshots.items()),
                  "unsafe Y/N/N scan changed an unrelated fixture")
        finally:
            work_link.rmdir()  # Test-owned junction itself, never its destination.

        with Console(root, dict(env, AI_PUBLIC_FACTORY_RESET_CASE="menu-work-ok"),
                     columns=210, codepage=936) as terminal:
            select(terminal)
            terminal.need("CLEANUP_PREVIEW")
            for label in ("work 还原", "plugins 保留", "skills 保留", "输入 RESET"):
                terminal.need(label)
            check(all(p.read_bytes() == data for p, data in snapshots.items()),
                  "normal preview changed files before RESET")
            terminal.send("RESET")
            terminal.need("CLEANUP_RESET_OK")
            terminal.need("FIXTURE_FACTORY_RESET_EXIT=0")
            terminal.finish()
        check(getattr(plugin_link.lstat(), "st_reparse_tag", 0) == 0xA0000003 and all(p.read_bytes() == snapshots[p] for p in kept | {witness})
              and all(not p.exists() for p in cleared) and sorted(host.iterdir()) == [witness],
              "confirmed Y/N/N failed the ordinary cleanup or protected data boundary")
        check(not list(root.glob(".codex-cleanup-startup-*")), "unexpected isolated BAT startup residue")
    finally:
        plugin_link.rmdir()
    print("PASS Windows cleanup BAT Y/N/N: selected NTFS link blocked before mutation, diagnostics relative; "
          "ordinary work/temp/logs clear only after RESET, preserved paths untouched", flush=True)


def verify_old_agy_log_reset(root, host):
    put = stage_public_cleaner(root)
    private = "antigravity/home/.gemini/antigravity-cli/"
    dated = put(private + "log/cli-20261008_121314.log", b"old ordinary CLI log")
    alias = dated.parent.parent / "cli.log"
    dangling = dated.parent.parent / "cli.log.tmp"
    alias.symlink_to(Path("log") / dated.name)
    dangling.symlink_to(Path("log/cli-20261007_010203.log"))
    check(alias.is_symlink() and alias.is_file() and dangling.is_symlink() and not dangling.exists(),
          "NTFS fixtures must include live and dangling file symlinks")
    google = put(private + "antigravity-oauth-token", b"not a credential: Google fixture")
    codex = put("home/auth-browser.json", b"not a credential: Codex fixture")
    user_script = put("tmp/user.ps1", b"# User-maintained PowerShell script")
    tmp = put("tmp/new-cache.bin", b"ordinary temporary data")
    outer = host / "untouched.txt"
    outer.write_bytes(b"sibling disposable sentinel")
    unrelated = alias.with_name("another.log")
    unrelated.symlink_to(Path("log") / dated.name)
    env = fixture_environment(host)
    bad = subprocess.run([str(CMD), "/d", "/v:off", "/c", "清理缓存.bat", "-WhatIf"],
                         cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
    check(bad.returncode != 0 and b"CLEANUP_STOPPED" in bad.stdout + bad.stderr and
          unrelated.is_symlink() and tmp.is_file(),
          "unrelated file symlink must still stop the full reset before deletion")
    unrelated.unlink()
    with Console(root, dict(env, AI_PUBLIC_OLD_AGY_LOG_RESET="1"), columns=110, codepage=936) as terminal:
        terminal.need("CLEANUP_PREVIEW")
        terminal.need("cli.log.tmp")
        terminal.need("输入 RESET")
        check(alias.is_symlink() and dangling.is_symlink() and dated.is_file() and tmp.is_file(),
              "known log aliases or ordinary cache were mutated before confirmation")
        terminal.send("RESET")
        terminal.need("CLEANUP_RESET_OK")
        terminal.finish()
    check(not (alias.is_symlink() or dangling.is_symlink() or dated.exists() or tmp.exists()),
          "confirmed NTFS reset left the known old log aliases or ordinary cache")
    check(google.read_bytes() == b"not a credential: Google fixture" and
          codex.read_bytes() == b"not a credential: Codex fixture" and
          user_script.read_bytes() == b"# User-maintained PowerShell script" and
          list(host.iterdir()) == [outer] and outer.read_bytes() == b"sibling disposable sentinel",
          "reset modified protected files or sibling directory")
    print("PASS Windows cleanup BAT: unrelated NTFS link still rejected; live/dangling known agy log links and cache removed only after RESET; login and PS1 files kept")


def official_single_google_state_slots(root, host):
    # Unlike the earlier six-at-once check, change exactly one inert local
    # file at a time and compare the original signed-out classification.
    # Neither the publisher executable nor the wrapper starts an OAuth flow.
    profile = root / "antigravity/home"
    gemini = profile / ".gemini"
    profile.mkdir(parents=True)
    prefs = profile / "menu.json"
    original = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
    prefs.write_bytes(original)
    wrapped_env = fixture_environment(host)
    wrapped_env["GEMINI_HOME"] = str(host / ".gemini")
    probe_root = root / "private-native-probe"
    probe_root.mkdir()
    closed = "http://127.0.0.1:1"
    native_env = dict(wrapped_env, HOME=str(profile), USERPROFILE=str(profile), GEMINI_HOME=str(gemini),
                      AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", AGY_CLI_DISABLE_AUTO_UPDATE="true",
                      HTTP_PROXY=closed, HTTPS_PROXY=closed, ALL_PROXY=closed,
                      NO_COLOR="1", TERM="dumb")
    native_env.pop("OPENAI_API_KEY", None)
    for key in ("APPDATA","LOCALAPPDATA","PROGRAMDATA","TEMP","TMP","XDG_CACHE_HOME",
                "XDG_CONFIG_HOME","XDG_DATA_HOME","XDG_STATE_HOME"):
        path = probe_root / key
        path.mkdir()
        native_env[key] = str(path)
    agy = root / "cores/antigravity/agy.exe"
    blob = b"{synthetic truncated local marker; does not contain credential fields"
    relatives = tuple(Path(stem + ending)
                      for stem in ("antigravity-cli/antigravity-oauth-token","jetski-standalone-oauth-token")
                      for ending in ("","-unified","-unified-session"))

    def view(program, env):
        result = subprocess.run(program, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=40)
        visible = result.stdout + result.stderr
        check(result.returncode != 0 and b"accounts.google.com/" not in visible.lower(),
              "inert state must not become an authenticated session or trigger OAuth")
        return result.returncode, visible

    def native():
        rc, raw = view([str(agy), "login", "--status"], native_env)
        raw = raw.lower()
        signed_out = any(word in raw for word in
                         (b"not logged in", b"not signed in", b"no credentials", b"not authenticated", b"logged out"))
        local_error = any(word in raw for word in
                          (b"invalid", b"malformed", b"unexpected end", b"error", b"could not", b"failed", b"parse"))
        return rc, signed_out, local_error

    def wrapped():
        rc, raw = view([str(CMD), "/d", "/v:off", "/c", "启动AI.bat",
                        "--antigravity", "login", "--status"], wrapped_env)
        return rc, "尚未登录".encode() in raw, b"[AGY-AUTH-STATUS]" in raw

    baseline = native()
    check(baseline[:2] == (1, True) and wrapped() == (1, True, False), "fresh profile must be signed out")
    classifications = []
    for rel in relatives:
        portable = gemini / rel
        portable.parent.mkdir(parents=True, exist_ok=True)
        with portable.open("xb") as stream:
            stream.write(blob)
        try:
            abi = native()
            portable_status = wrapped()
            check(portable_status == (2, False, True) and portable.read_bytes() == blob,
                  "portable wrapper did not retain an ambiguous file safely")
            classifications.append((rel.as_posix(), abi))
        finally:
            portable.unlink()
    check(native() == baseline and wrapped() == (1, True, False),
          "disposing of test files did not restore empty-profile baseline")
    expected_host = {}
    for rel in relatives:
        inert = host / ".gemini" / rel
        inert.parent.mkdir(parents=True, exist_ok=True)
        inert.write_bytes(blob)
        expected_host[inert] = blob
    check(wrapped() == (1, True, False) and all(p.read_bytes() == v for p,v in expected_host.items()),
          "inherited external profile changed the portable status or was modified")
    check({p for p in host.rglob("*") if p.is_file()} == set(expected_host) and
          not list(gemini.rglob("*oauth-token*")) and prefs.read_bytes() == original,
          "status created unplanned state in portable/host profiles")
    for name, (rc, signed_out, local_error) in classifications:
        print(f"Native single-file classification: {name}; rc={rc}; signed-out={signed_out}; local-error={local_error}; wrapper=unknown",flush=True)
    print("PASS six separate inert portable slot cases and inherited-profile control: no OAuth, no credential, no host changes", flush=True)


def official_damaged_google_state(root, host):
    # Only structurally invalid local files: no token, account, fake exchange,
    # remote callback or secret to process. Other hosts are unavailable by proxy.
    portable = root / "antigravity"
    profile = portable / "home"
    gemini = profile / ".gemini"
    env = fixture_environment(host)
    probe_env = {**env, "HOME": str(profile), "USERPROFILE": str(profile), "GEMINI_HOME": str(gemini),
                 "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1", "AGY_CLI_DISABLE_AUTO_UPDATE": "true",
                 "HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1",
                 "ALL_PROXY": "http://127.0.0.1:1", "NO_PROXY": "localhost,127.0.0.1,::1",
                 "NO_COLOR": "1", "TERM": "dumb"}
    for key, rel in (("APPDATA","roaming"),("LOCALAPPDATA","local"),("TEMP","tmp"),("TMP","tmp"),
                     ("XDG_CACHE_HOME","cache"),("XDG_CONFIG_HOME","config"),("XDG_DATA_HOME","data"),
                     ("XDG_STATE_HOME","state")):
        path = portable / "probe" / rel
        path.mkdir(parents=True, exist_ok=True)
        probe_env[key] = str(path)
    profile.mkdir(parents=True)
    setup = profile / "menu.json"
    prefs = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
    setup.write_bytes(prefs)
    origin = root / "cores/antigravity/agy.exe"
    candidate_slots = (gemini / "antigravity-cli/antigravity-oauth-token", gemini / "jetski-standalone-oauth-token")
    slots = [stem.with_name(stem.name + variant) for stem in candidate_slots
             for variant in ("", "-unified", "-unified-session")]

    def observe(label):
        direct = subprocess.run([str(origin), "login", "--status"], cwd=root, env=probe_env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        wrapped = subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat",
                                  "--antigravity", "login", "--status"], cwd=root, env=env,
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
        raw = (direct.stdout + direct.stderr).lower()
        failed = any(word in raw for word in (b"failed", b"could not", b"invalid", b"malformed",
                                               b"unexpected end", b"permission denied", b"parse"))
        signed_out = any(word in raw for word in (b"not logged in", b"not signed in", b"no credentials",
                                                  b"not authenticated", b"logged out"))
        check(not any(word in raw for word in (b"accounts.google.com/", b"oauth2.googleapis.com")),
              "native status emitted an unexpected external login location")
        view = wrapped.stdout + wrapped.stderr
        warning = "无法确认 Google 登录状态".encode() in view
        no_account = "尚未登录".encode() in view
        print(f"Native {label}: exit={direct.returncode} error_words={failed} signed_out_words={signed_out}; "
              f"BAT exit={wrapped.returncode} signed_out={no_account} unknown={warning}", flush=True)
        check(direct.returncode != 0 and wrapped.returncode != 0, "an unauthenticated fixture must not be signed in")
        return direct.returncode, raw, wrapped.returncode

    blank = observe("fresh profile")
    verify = {}
    for path in slots:
        path.parent.mkdir(parents=True, exist_ok=True)
        damaged = b"{truncated and deliberately invalid fixture data; never an authorization token"
        path.write_bytes(damaged)
        verify[path] = hashlib.sha256(damaged).digest()
    malformed = observe("six ordinary malformed native account-file candidates")
    check(blank[0] == 1 and blank[2] == 1 and malformed[0] == 1 and malformed[2] == 2 and blank[1] != malformed[1],
          "wrapper did not distinguish original signed-out reply from native local read failure")
    with Console(root, env, columns=110, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("2")
        terminal.need("[AGY-AUTH-STATUS]")
        terminal.need("Google 设置")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
        check("复制下方完整网址".encode() not in terminal.text and b"https://accounts.google.com/" not in terminal.text,
              "a local native credential error triggered automatic authorization")
    preserved = sum(path.is_file() and hashlib.sha256(path.read_bytes()).digest() == checksum
                    for path,checksum in verify.items())
    check(preserved == len(verify) and setup.read_bytes() == prefs,
          "signed-out detection modified or removed existing local files")
    check(not list(host.iterdir()), "native state probe touched synthetic host")
    print(f"PASS same native exit 1 but BAT distinguishes missing login vs unreadable state; interactive 2 does not "
          f"request authorization for a native read error; {preserved} test files unchanged; no true login tested", flush=True)


def official_busy_google_window(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    prefs = profile / "menu.json"
    raw = b'{"model":"","effort":"","mode":"","proxy":"","workspace":".","screen":"default"}'
    prefs.write_bytes(raw)
    signin = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))["has_google_signin_url"]

    def status():
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "login", "--status"],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)

    # The first process is the company executable itself, waiting for manual
    # Google authorization in a separate console. Never provide an auth code.
    with Console(root, env, columns=512, codepage=950) as original:
        original.need("AI Portable")
        original.send("2")
        original.need_google_link(signin)
        blocked = status()
        check(blocked.returncode == 81 and b"[AGY-BUSY]" in blocked.stdout + blocked.stderr,
              "direct commands must distinguish contention from ordinary startup failure")
        with Console(root, env, columns=110, codepage=936) as second:
            second.need("AI Portable")
            for duplicate in ("2", "G"):
                second.send(duplicate)
                second.need("[AGY-BUSY]")
                second.need("AI Portable")
            check(b"Failed to start" not in second.text and b"Session ended with exit code" not in second.text, "busy message was rendered as a crash")
            second.send("1")
            second.need("FIXTURE_CODEX_READY")
            check(k.WaitForSingleObject(original.proc.process, 0) == 258,
                  "contention or opening the other provider interrupted native Google")
            second.send("finish")
            second.finish()
        check(k.WaitForSingleObject(original.proc.process, 0) == 258,
              "exiting the other selector interrupted native Google")
        original.interrupt_manual_login()
    idle = status()
    check(idle.returncode == 1 and "尚未登录".encode() in idle.stderr,
          "Google lock did not release to the native status command")
    check(prefs.read_bytes() == raw and not list(host.iterdir()), "busy route changed user preferences or host")
    print("PASS original agy holds the real Win32 instance lock; duplicate 2/G returns to the same BAT picker, "
          "the Codex fixture can open there, direct status sees busy until release, and no authorization code was sent",
          flush=True)


def official_maintenance_skills(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    pin = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()
    # Exercise the actual package helper and released bundled YAML sources.
    tool = root / "tool"
    shutil.copyfile(ROOT / "tool/antigravity-skills.py", tool / "antigravity-skills.py")
    yaml_files = ROOT / "tool/python/Lib/site-packages/yaml"
    target = tool / "python/Lib/site-packages/yaml"
    target.mkdir(parents=True)
    for source in yaml_files.glob("*.py"):
        shutil.copyfile(source, target / source.name)
    check((target / "__init__.py").is_file(), "bundled YAML source must be present")
    shared = root / "home/skills"
    source = shared / "diagnostic-guide/SKILL.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    raw = b"---\nname: diagnostic-guide\ndescription: Harmless fixture guide\n---\n"
    source.write_bytes(raw)
    generated = profile / ".gemini/config/skills/antigravity-diagnostic-guide/SKILL.md"
    state = profile / ".portable-skills.json"

    def invoke(*args):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)

    def verify_maintenance():
        ver = invoke("--version")
        check(ver.returncode == 0 and pin in ver.stdout + ver.stderr, "real version requires no shared skill sync")
        status = invoke("login", "--status")
        check(status.returncode == 1 and "尚未登录".encode() in status.stderr, "real status requires no shared skill sync")
        attempt = invoke("login", "--no-browser")
        check(attempt.returncode == 2 and b"[AGY-TTY]" in attempt.stderr and
              b"https://accounts.google.com/" not in attempt.stdout + attempt.stderr,
              "redirected login should refuse without skills or emitting a URL")

    verify_maintenance()
    check(not generated.exists() and not state.exists() and source.read_bytes() == raw,
          "diagnostics or account commands published a skill")
    print("PASS original Google CLI version and signed-out status do not publish skills; redirected login refuses safely",
          flush=True)

    # A temporary ordinary-file conflict in home/skills must not block the
    # maintenance entry point; the next actual interactive launch still syncs.
    held = root / "home/test-held-skills"
    shared.rename(held)
    shared.write_bytes(b"ordinary temporary file occupying the skills directory name")
    verify_maintenance()
    shared.unlink()
    held.rename(shared)
    with Console(root, env, columns=110, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("请先保存设置")
        terminal.send("D")
        terminal.need("已保存设置")
        terminal.need("回车=开始会话")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
    check(not generated.exists() and not state.exists(), "opening or saving G published guides before any session")
    task = subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"],
                          cwd=root, env=env, input=b"1\r\n0\r\n", capture_output=True, timeout=60)
    check(task.returncode == 0 and "尚未登录".encode() in task.stdout + task.stderr,
          "after G save the real task route should reach native signed-out handling")
    check(b"Harmless fixture guide" in generated.read_bytes() and state.is_file() and source.read_bytes() == raw,
          "real interactive startup did not publish the otherwise valid portable skill")
    check(not list(host.iterdir()), "maintenance or interactive fixture wrote into the host")
    print("PASS actual BAT diagnostics survive a conflicting shared skill path; subsequent interactive G still syncs "
          "the unchanged ordinary package guide; no live Google account used", flush=True)


def official_busy_preferences(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    prefs = profile / "menu.json"
    raw = b'{"model":"","effort":"","mode":"plan","proxy":"","workspace":".","screen":"default"}'
    prefs.write_bytes(raw)
    pin = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()

    def invoke(*args):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)

    with prefs.open("r+b", buffering=0) as handle:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 16)
        try:
            with prefs.open("rb") as second:
                try:
                    second.read(8)
                except PermissionError:
                    pass
                else:
                    raise AssertionError("test did not reproduce a native NTFS settings read lock")
            with Console(root, env, columns=110, codepage=936) as terminal:
                terminal.need("AI Portable")
                for action in ("2", "G"):
                    terminal.send(action)
                    terminal.need("[AGY-PREFS-IO]")
                    terminal.need("AI Portable")
                terminal.send("0")
                terminal.finish()
                check(b"Failed to start" not in terminal.text and b"Session ended with exit code" not in terminal.text and
                      "复制下方完整网址".encode() not in terminal.text,
                      "busy preferences triggered a launcher failure or unnecessary login")
            diagnostic = invoke("--version")
            check(diagnostic.returncode == 0 and pin in diagnostic.stdout + diagnostic.stderr
                  and b"[AGY-PREFS-IO]" in diagnostic.stderr, "pinned native version unavailable during profile lock")
            blocked = invoke("login", "--status")
            check(blocked.returncode == 2 and b"[AGY-PREFS-IO]" in blocked.stderr,
                  "account command used unconfirmed settings during the lock")
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 16)

    with Console(root, env, columns=110, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("执行模式：plan")
        terminal.need("回车=开始会话")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
    check(prefs.read_bytes() == raw, "unlock recovery rewrote the saved settings")
    check(not list(host.iterdir()), "profile-lock recovery wrote to the synthetic host")
    print("PASS Windows BAT: actual NTFS preference read lock returns 2/G to the menu; pinned native version remains "
          "available; unlocking restores the unchanged saved plan without account actions", flush=True)


def official_diagnostics_recovery(root, host):
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    prefs = profile / "menu.json"
    damaged = b'{"screen":broken}'
    prefs.write_bytes(damaged)
    version = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()

    def command(flag):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", flag],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)

    for flag in ("--version", "--help"):
        result = command(flag)
        output = result.stdout + result.stderr
        expected = version if flag == "--version" else b"--sandbox"
        check(result.returncode == 0 and expected.lower() in output.lower()
              and "只查询版本或帮助".encode() in output, "Real pinned Google diagnostics unavailable")
    blocked = command("--continue")
    check(blocked.returncode == 2 and b"menu.json" in blocked.stderr,
          "Corrupt preferences no longer protect session startup")
    check(prefs.read_bytes() == damaged, "Read-only diagnostics rewrote user settings")
    check(not any((profile / ".gemini").rglob("*oauth-token*")) and not list(host.iterdir()),
          "Read-only diagnostics created account or host data")
    print("PASS original Google CLI version and help through Windows BAT with corrupt settings; "
          "interactive launch remains blocked and the broken settings stay unchanged", flush=True)


def interactive_console_after_failure(root, host):
    home = root / "antigravity/home"
    home.mkdir(parents=True)
    prefs = home / "menu.json"
    original = b'{"model":"","effort":"","mode":"","proxy":"","workspace":".","screen":"default"}'
    prefs.write_bytes(original)
    auth = home / "synthetic-login.fixture"
    auth.write_bytes(b"fixture-only, no account")
    (home / "synthetic-console-error.fixture").touch()
    env = fixture_environment(host)
    with Console(root, env, columns=92, codepage=950) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("回车=开始会话")
        terminal.send("")
        terminal.need("Google CLI 已退出（代码 37）")
        terminal.need("回车=开始会话")
        terminal.send("4")
        terminal.need("查看登录状态")
        terminal.send("5")
        result, _ = terminal.need_one(("Google 官方账号已登录。", "[AGY-AUTH-STATUS]"))
        state = (home / "synthetic-console-mode-after.fixture").read_text(encoding="ascii")
        check(result == "Google 官方账号已登录。" and state == "restored",
              "fixture console mode or code pages remained mutated at the next settings prompt")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
    check(prefs.read_bytes() == original and auth.read_bytes() == b"fixture-only, no account",
          "console recovery changed preferences or inert state")
    check(not list(host.iterdir()) and not any((root / "antigravity/tmp").iterdir()),
          "console recovery left host data or session temp")
    print("PASS Windows CP950 ConPTY: failed synthetic renderer restored UTF-8 and input echo before the next menu; CP950 restored after exit")


def direct_resume_display(root, host):
    # Real Windows BAT invocation with only synthetic account state.
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    token = profile / "synthetic-login.fixture"
    token.write_bytes(b"inert auth status")
    prefs = profile / "menu.json"
    original = b'{"model":"","effort":"","mode":"","proxy":"","workspace":".","screen":"default"}'
    prefs.write_bytes(original)
    with Console(root, dict(env, AI_PUBLIC_GOOGLE_DIRECT_RESUME="1"), columns=72, codepage=936) as console:
        console.need("FIXTURE_RENDERER default")
        console.need("FIXTURE_RESUME")
        console.need("FIXTURE_SESSION model=default proxy=off")
        console.send("finish")
        console.finish()
        check(b"FIXTURE_MANUAL_AUTH_READY" not in console.text, "Direct resume reauthenticated account fixture")
    check(prefs.read_bytes() == original and token.read_bytes() == b"inert auth status",
          "Direct resume rewrote settings or account fixture")
    check(not list(host.iterdir()), "direct resume wrote to the host")
    print("PASS real Windows BAT direct interactive resume applies saved renderer at process start; "
          "preference and synthetic account state unchanged; renderer is an inert fixture", flush=True)


def display_preference(root, host):
    # Real BAT and PowerShell launch in a private Windows console. The
    # inert app prints its argv; it cannot authenticate or draw a real TUI.
    env = fixture_environment(host)
    profile = root / "antigravity/home"
    settings = profile / ".gemini/antigravity-cli/settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    native = b'{"colorScheme":"dark"}'
    settings.write_bytes(native)
    token = profile / "synthetic-login.fixture"
    token.write_bytes(b"inert auth status")
    prefs = profile / "menu.json"
    prefs.write_text('{"model":"","effort":"","mode":"","proxy":"","workspace":"."}', encoding="utf-8")
    for key, expected in (("2", "default"), ("1", "always")):
        with Console(root, env, columns=70, codepage=950) as console:
            console.need("AI Portable")
            console.send("G")
            console.need("Google 设置")
            console.send("4")
            console.need("[T] 终端显示")
            console.send("T")
            console.need("Google 官方终端显示方式")
            console.send(key)
            console.need("已保存设置")
            console.need("[T] 终端显示")
            console.send("0")
            console.need("AI Portable")
            console.send("2")
            console.need("FIXTURE_RENDERER " + expected)
            console.need("FIXTURE_SESSION model=default proxy=off")
            console.send("finish")
            console.finish()
            check(b"FIXTURE_MANUAL_AUTH_READY" not in console.text, "Display change prompted for a new login")
        check(json.loads(prefs.read_bytes())["screen"] == expected, "Screen choice not stored in the package")
        check(settings.read_bytes() == native and token.read_bytes() == b"inert auth status",
              "Display change rewrote native settings or fabricated authorization state")
    check(not list(host.iterdir()), "renderer switch wrote into the test host profile")
    print("PASS real Windows BAT CP950 70 columns persists both renderer choices, applies argv before next start, "
          "preserves the native theme and leaves account state alone; renderer is an inert fixture", flush=True)


def test(root, host):
    env = fixture_environment(host)
    prefs = root / "antigravity/home/menu.json"
    with Console(root, env) as agy:
        save_default_google_settings(agy, prefs, verify_cancel=True)
        agy.send("2")
        agy.need("复制下方完整网址")
        agy.need("FIXTURE_MANUAL_AUTH_READY")
        agy.send("synthetic-only")
        agy.need("FIXTURE_SESSION model=default proxy=off")
        agy.send("finish")
        agy.finish()
        check(b"FIXTURE_MANUAL_AUTH_DONE" in agy.text, "first launch did not complete synthetic auth")
    print("PASS public WinPS launcher: cold gate, cancelled setup, explicit defaults, Chinese manual login and restored code page")

    cli_dir = root / "antigravity/home/.gemini/antigravity-cli"
    dated_log = cli_dir / "log/cli-20261216_120512.log"
    dated_log.parent.mkdir(parents=True)
    dated_log.write_bytes(b"prior log")
    legacy_name = cli_dir / "cli.log"
    legacy_name.hardlink_to(dated_log)
    check(legacy_name.stat().st_nlink == 2, "NTFS legacy alias not created")
    with Console(root, env) as settings:
        settings.need("AI Portable")
        settings.send("G")
        settings.need("已移除旧版 Google 日志的重复文件名")
        settings.need("模型与思考强度")
        check(not legacy_name.exists() and dated_log.read_bytes() == b"prior log", "legacy material preserved")
        settings.send("1")
        settings.need("本地代理（仅")
        settings.send("2")
        settings.need("端口或完整代理地址")
        settings.send("")
        settings.need("已保存设置")
        settings.need("模型与思考强度")
        settings.send("2")
        settings.need("Fixture Model")
        settings.send("2")
        settings.need("较快 (low)")
        settings.send("2")
        settings.need("已保存设置")
        settings.need("模型与思考强度")
        settings.send("0")
        settings.need("AI Portable")
        settings.send("0")
        settings.finish()
    wanted = json.loads(prefs.read_bytes())
    check(wanted["model"] == "fixture-high" and wanted["proxy"] == "http://127.0.0.1:1080"
          and not wanted["effort"], "stored model/effort/proxy not selected")
    print("PASS official-list fixture: supported model+effort slug and default proxy persisted in package")

    with Console(root, env) as agy, Console(root, env) as codex:
        agy.need("AI Portable")
        agy.send("2")
        agy.need("FIXTURE_SESSION model=fixture-high proxy=http://127.0.0.1:1080")
        codex.need("AI Portable")
        codex.send("1")
        codex.need("FIXTURE_CODEX_READY")
        check(k.WaitForSingleObject(agy.proc.process, 0) == 258, "Google exited while opening Codex fixture")
        codex.send("finish")
        codex.finish()
        check(k.WaitForSingleObject(agy.proc.process, 0) == 258, "Codex exit interrupted Google fixture")
        agy.send("finish")
        agy.finish()
        check(b"FIXTURE_MANUAL_AUTH_READY" not in agy.text, "second launch required login")
    print("PASS second Windows start reused auth/model/proxy before process creation; fixture clients coexist")

    for inputs, expected in ((b"1\r\n2\r\n18765\r\n0\r\n", "http://127.0.0.1:18765"), (b"1\r\n1\r\n0\r\n", "")):
        result = subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "--antigravity-menu"],
                                cwd=root, env=env, input=inputs, capture_output=True, timeout=40)
        check(result.returncode == 0 and "本地代理".encode() in result.stdout
              and json.loads(prefs.read_bytes())["proxy"] == expected, "redirected UTF-8/proxy run")
    synthetic_auth = root / "antigravity/home/synthetic-login.fixture"
    before = synthetic_auth.read_bytes()
    damaged = b"{invalid fixture"
    prefs.write_bytes(damaged)
    with Console(root, env) as settings:
        settings.need("AI Portable")
        settings.send("2")
        settings.need("Google 设置无法读取")
        settings.need("AI Portable")
        settings.send("G")
        settings.need("仅在你明确选择保存")
        settings.need("保存默认模型")
        settings.send("0")
        settings.need("AI Portable")
        settings.send("0")
        settings.finish()
    check(prefs.read_bytes() == damaged and synthetic_auth.read_bytes() == before, "Cancelled recovery modified state")
    print("PASS corrupt settings block launch, G cancellation preserves preferences and separate login")
    check(not any((root / "antigravity/tmp").iterdir()), "Google per-session temp not cleaned")
    check(not list(host.iterdir()), "host sentinel tree modified")
    check(not (root / "home/auth.json").exists(), "Codex credential unexpectedly created")
    print("PASS real CMD/WinPS, UTF-8 under redirected I/O, custom proxy/off, temp cleanup, and no host sentinel writes")


class Coord(c.Structure):
    _fields_ = [("x", c.c_short), ("y", c.c_short)]


class Rect(c.Structure):
    _fields_ = [(name, c.c_short) for name in ("left", "top", "right", "bottom")]


class ConsoleInfo(c.Structure):
    _fields_ = [("size", Coord), ("cursor", Coord), ("attrs", c.c_ushort),
                ("window", Rect), ("maximum", Coord)]


def visible_console():
    # Read characters from the stand-alone Windows console's active screen
    # buffer, not a synthetic stream or an assumption about the font/rendering.
    handle = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    try:
        native = Handle(msvcrt.get_osfhandle(handle))
        info = ConsoleInfo()
        check(k.GetConsoleScreenBufferInfo(native, c.byref(info)), "read Windows console geometry")
        cols, rows = info.size.x, min(info.size.y, info.cursor.y + 1)
        check(cols > 0 and rows > 0 and cols * rows <= 131072, "bounded native screen")
        buffer = c.create_unicode_buffer(cols * rows + 1)
        count = c.c_uint32()
        k.ReadConsoleOutputCharacterW.argtypes = (Handle, c.c_void_p, c.c_uint32, Coord, c.POINTER(c.c_uint32))
        check(k.ReadConsoleOutputCharacterW(native, buffer, cols * rows, Coord(0, 0), c.byref(count)),
              "read Windows console characters")
        chars = buffer[:count.value]
        return "\n".join(chars[i:i+cols].rstrip() for i in range(0, len(chars), cols)).encode("utf-8")
    finally:
        os.close(handle)


def standalone_console_width(handle, columns):
    k.SetConsoleWindowInfo.argtypes = (Handle, c.c_int, c.POINTER(Rect))
    k.SetConsoleScreenBufferSize.argtypes = (Handle, Coord)
    info = ConsoleInfo()
    check(k.GetConsoleScreenBufferInfo(handle, c.byref(info)), "stand-alone initial size")
    if info.size.x < columns:
        check(k.SetConsoleScreenBufferSize(handle, Coord(columns, info.size.y)), "grow isolated console buffer")
    pane = Rect(0, 0, columns - 1, min(info.window.bottom - info.window.top, 25))
    check(k.SetConsoleWindowInfo(handle, True, c.byref(pane)), "resize isolated console viewport")
    check(k.SetConsoleScreenBufferSize(handle, Coord(columns, info.size.y)), "resize isolated console buffer")
    check(k.GetConsoleScreenBufferInfo(handle, c.byref(info)) and info.size.x == columns and
          info.window.right - info.window.left + 1 == columns, "confirm actual standalone width")


def native_console_host(codepage, columns=None):
    check(k.SetConsoleCP(codepage) and k.SetConsoleOutputCP(codepage), "stand-alone console code page")
    decode = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))["has_google_signin_url"]
    display = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    proc = None
    try:
        if columns is not None:
            standalone_console_width(Handle(msvcrt.get_osfhandle(display)), columns)
        # Explicit portable login command, without an account or a code. This
        # helper itself is started in its own console by the disposable suite.
        proc = subprocess.Popen([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "login", "--no-browser"],
                                stdin=keyboard, stdout=display, stderr=display)
        until = time.monotonic() + 50
        while time.monotonic() < until and proc.poll() is None:
            time.sleep(0.20)
            view = visible_console()
            if "复制下方完整网址".encode() in view and decode(view, streaming=True):
                check(k.GetConsoleCP() == 65001 and k.GetConsoleOutputCP() == 65001,
                      "UTF-8 not scoped to live stand-alone console")
                if columns is not None:
                    print(f"PASS standalone CP{codepage} {columns} columns: full native URL in the screen buffer", flush=True)
                else:
                    print(f"PASS console-host CP{codepage}: correct wrapper text and native Google manual link in screen buffer",
                          flush=True)
                return
        if columns is not None:
            flat = re.sub(rb"\s+", b"", visible_console()).lower()
            word = lambda x: x in flat
            print(f"Standalone CP{codepage} {columns} columns: authority={word(b'accounts.google.com/')}; "
                  f"client_id={word(b'client_id=')}; redirect={word(b'redirect_uri=')}; "
                  f"scope={word(b'scope=')}; code_prompt={word(b'authorizationcode')}", flush=True)
        raise AssertionError(f"Stand-alone console CP{codepage} did not show expected pre-auth text/link")
    finally:
        os.close(keyboard)
        os.close(display)
        if proc is not None and proc.poll() is None:
            # Terminate only this disposable fixture's owned process tree so
            # no official dialog, wait or authentication state can linger.
            stopped = subprocess.run([str(WIN / "System32/taskkill.exe"), "/pid", str(proc.pid), "/t", "/f"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     timeout=15)
            check(stopped.returncode == 0, "Terminate fixture console tree")
            proc.wait(timeout=10)


class OfficialCodexAssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, dest = urlsplit(req.full_url), urlsplit(newurl)
        check(old.netloc == "github.com" and dest.scheme == "https" and
              dest.netloc in {"release-assets.githubusercontent.com", "objects.githubusercontent.com"} and
              dest.username is None and dest.password is None,
              "Unexpected Codex release asset redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def stage_real_codex(root):
    for name in ("run-codex.ps1", "env.ps1", "login-json.ps1",
                 "tool/codex-instruct.py", "tool/codex-manual-login.py", "tool/portable-extension-toml.py",
                 "cores/codex/runtime-manifest.json", "cores/codex/codex-package.json"):
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    pin = root / "cores/codex/runtime-manifest.json"
    digest = hashlib.sha256(pin.read_bytes()).hexdigest()
    check(digest == "6e75e2c41a09d81eae6f4c693fd94aebdce57ee0c73127a884766e8791da278a",
          "Exact source-pinned Codex bundle manifest")
    meta = json.loads(pin.read_bytes())
    url = meta["archive"]
    check(meta["version"] == "0.177.3" and url ==
          "https://github.com/openai/codex/releases/download/rust-v0.177.3/codex-package-x86_64-pc-windows-msvc.tar.gz",
          "Official Codex release archive")
    needs = {entry["upstream_path"]: (name, entry["sha256"]) for name, entry in meta["files"].items()
             if "adaptation" not in entry}
    metadata = meta["files"]["cores/codex/codex-package.json"]
    check(hashlib.sha256((root / "cores/codex/codex-package.json").read_bytes()).hexdigest() == metadata["sha256"],
          "Exact repo-compatible Codex package metadata")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), OfficialCodexAssetRedirect())
    asset = root.parent / "official-codex.tgz"
    received = 0
    budget = 512 * (1 << 20)
    expires = time.monotonic() + 130
    hashed = hashlib.sha256()
    try:
        with opener.open(url, timeout=25) as response, asset.open("xb") as output:
            check(response.status == 200, "Official Codex download HTTP status")
            while part := response.read(1 << 20):
                received += len(part)
                check(received <= budget and time.monotonic() <= expires, "Official Codex download budget")
                hashed.update(part)
                output.write(part)
        check(hashed.hexdigest() == meta["archive_sha256"], "Official Codex bundle SHA-256 mismatch")
        found = set()
        with tarfile.open(asset, "r|gz") as archive:
            for member in archive:
                if not member.isfile():
                    continue
                name = member.name.removeprefix("./")
                selected = [path for path in needs if name == path or name.endswith("/" + path)]
                if not selected:
                    continue
                check(len(selected) == 1 and selected[0] not in found and member.size <= budget,
                      "Ambiguous Codex bundle member")
                relative, expected = needs[selected[0]]
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as src, path.open("xb") as output:
                    actual = hashlib.sha256()
                    while chunk := src.read(1 << 20):
                        actual.update(chunk)
                        output.write(chunk)
                check(actual.hexdigest() == expected, "Pinned original Codex runtime member")
                found.add(selected[0])
        check(found == needs.keys(), "Original Codex runtime bundle incomplete")
    finally:
        asset.unlink(missing_ok=True)
    print("PASS official Codex 0.177.3 archive and all runtime digests; core not redistributed", flush=True)


def held(path):
    # Check the OS sharing contract for a disposable lock; do not take
    # ownership or alter an existing file.
    native_open = k.CreateFileW
    native_open.argtypes = (c.c_wchar_p, c.c_uint32, c.c_uint32, Handle, c.c_uint32, c.c_uint32, Handle)
    native_open.restype = Handle
    result = Handle(native_open(str(path), 0x80000000, 7, None, 3, 0, None))
    if result.value != Handle(-1).value:
        k.CloseHandle(result)
        return False
    err = c.get_last_error()
    check(err in (2, 3, 32, 33), f"Read lock status: Win32 {err}")
    return err in (32, 33)


def official_codex_standalone_info(root, host):
    env = fixture_environment(host)
    portable_home = root / "home"
    portable_home.mkdir(parents=True, exist_ok=True)
    portable_env = root / "env.ps1"

    def invoke(flag):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--codex", flag],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=55)

    minimal = invoke("--help")
    check(minimal.returncode == 0 and b"usage:" in (minimal.stdout + minimal.stderr).lower(),
          "fresh unconfigured Codex did not show upstream help")
    check(not (portable_home / "config.toml").exists(), "unconfigured help created a session config")

    # An inert incomplete previous transaction stays byte-for-byte intact
    # during help/version while the package is configured for an account.
    pending = portable_home / "auth-transition.block"
    active = portable_home / "auth.json"
    used = portable_home / "mode"
    before = {pending: b"inert pending marker", active: b"{not an actual credential",
              used: b"account_json"}
    for path,data in before.items():
        path.write_bytes(data)
    with portable_env.open("a", encoding="utf-8") as output:
        output.write("\n$env:CODEX_AUTH_MODE = 'browser'\n$env:OPENAI_API_KEY = 'fixture-not-a-key'\n")
    for flag, expected in (("--version", b"0.177.3"), ("-V", b"0.177.3"), ("-h", b"usage:")):
        result = invoke(flag)
        visible = result.stdout + result.stderr
        check(result.returncode == 0 and expected in visible.lower(),
              "configured standalone Codex information command failed: " + flag)
        check(b"https://auth.openai.com/" not in visible
              and "官方账号登录凭证已独立保存".encode() not in visible,
              "standalone help/version unexpectedly started sign-in")
        check(all(path.read_bytes() == data for path,data in before.items())
              and not (portable_home / "config.toml").exists()
              and not (portable_home / "auth-browser.json").exists()
              and not list(portable_home.glob("*.invalid-transition-*")),
              "standalone information command changed local auth/session state")
    check(not list(host.iterdir()), "Codex diagnostics wrote outside the fixture")
    print("PASS original Codex help on a fresh package and native help/version with browser mode configured: "
          "no account login, generated config, credential recovery or host writes", flush=True)


def official_pair(root, host):
    env = fixture_environment(host)
    prefs = root / "antigravity/home/menu.json"
    probe = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))
    codex_helper = runpy.run_path(str(root / "tool/codex-manual-login.py"))
    codex_lock = root / ".codex-portable.instance.lock"
    google_lock = root / ".antigravity.instance.lock"
    with Console(root, env, columns=512, codepage=936) as agy:
        save_default_google_settings(agy, prefs, verify_cancel=True)
        preference_bytes = prefs.read_bytes()
        agy.send("2")
        agy.need("复制下方完整网址")
        agy.need_google_link(probe["has_google_signin_url"])
        check(held(google_lock), "Real Antigravity launch lock")
        with Console(root, env, columns=512, codepage=65001) as codex:
            codex.need("AI Portable")
            codex.send("1")
            codex.need("请选择登录方式", timeout=90)
            codex.send("3")
            codex.need("是否使用設定檔模型")
            codex.send("2")
            _, listing = codex.need_one(["請選擇模型 ("])
            one = re.search(rb"  1\) ([A-Za-z0-9._/-]+)", listing)
            check(one is not None, "Actual Codex built-in catalog first choice")
            remembered_model = one.group(1).decode()
            codex.send("1")
            label, selection = codex.need_one(["请选择思考强度", "官方目录未列出可选思考强度"])
            effort = ""
            if label == "请选择思考强度":
                match = re.search(rb"  1\) [^\r\n]+\(([a-z][a-z0-9_-]*)\)", selection)
                check(match is not None, "Actual official model effort case")
                effort = match.group(1).decode()
                codex.send("1")
            codex.need("请选择联网")
            codex.send("1")
            codex.need("请选择是否走本地代理")
            codex.send("1")
            codex.need("等待官方本机回调", timeout=90)
            complete, contents = codex.need_one(["等待官方本机回调"])
            check(probe["has_codex_signin_url"](contents, codex_helper), "Pinned Codex manual OAuth URL")
            config = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8"))
            check(config.get("model") == remembered_model and config.get("model_reasoning_effort", "") == effort,
                  "Selected official model/effort not in the actual launcher config")
            check(held(codex_lock) and held(google_lock), "Original launchers did not overlap in independent locks")
            print("PASS simultaneous pinned official pre-auth clients through the current BAT and both original adapters; "
                  "actual Codex official catalog and matching effort persisted, both private auth waits active",
                  flush=True)

            with codex.cv:
                codex.mark = len(codex.text)
            os.write(codex.keys, b"q")
            codex.need("已取消官方账号登录")
            codex.need("AI Portable")
            check(b"Failed to start." not in codex.text[codex.mark:]
                  and b"Session ended with exit code" not in codex.text[codex.mark:]
                  and not held(codex_lock) and held(google_lock)
                  and k.WaitForSingleObject(agy.proc.process, 0) == 258,
                  "Provider cancellation did not return cleanly or affected the other live provider")
            codex.send("0")
            codex.finish()
            print("PASS actual Codex cancellation returns to the menu, releases only Codex lock and leaves Antigravity live",
                  flush=True)
        cancelled = agy.interrupt_manual_login()
        print(f"Original Google cancel receipt: {cancelled}", flush=True)
    until = time.monotonic() + 8
    while held(google_lock) and time.monotonic() < until:
        time.sleep(.10)
    check(not held(google_lock), "Antigravity lock remained after closing its window")
    check(prefs.read_bytes() == preference_bytes, "Two live native clients modified Google preferences")
    check(not (root / "home/auth.json").exists() and not (root / "home/auth-browser.json").exists(),
          "Unexpected Codex credentials")
    home = root / "antigravity/home/.gemini"
    check(not any(home.rglob("*oauth-token*")), "Unexpected Google credentials")
    check(not list(host.iterdir()), "Pair wrote into the fake host profile")
    print("PASS original pre-auth pairing left prefs and no credential files; neither account was authenticated",
          flush=True)


def official_moved_log(root, host):
    with Console(root, dict(fixture_environment(host), AI_PUBLIC_AGY_BOOTSTRAP="relocation"),
                 codepage=936) as console:
        signed_out, _, _ = console.bootstrap_observation()
        closed = k.WaitForSingleObject(console.proc.process, 25000) == 0
        result = c.c_uint32()
        exited = bool(closed and k.GetExitCodeProcess(console.proc.process, c.byref(result)) and result.value == 0)
        check(signed_out and exited,
              f"original relocation fixture: signed_out={signed_out}, closed={closed}, rc={result.value}")
    stage = root / "signedout-relocation"
    relative = Path("antigravity/home/.gemini/antigravity-cli")
    alias = stage / relative / "cli.log"
    check(alias.is_symlink(), "original agy did not produce an NTFS file shortcut")
    raw = os.readlink(alias)
    reference = Path(raw[4:] if raw.startswith(chr(92) * 2 + "?" + chr(92)) else raw)
    target = reference if reference.is_absolute() else alias.parent / reference
    check(target.parent == alias.parent / "log" and re.fullmatch(r"cli-[0-9]{8}_[0-9]{6}\.log", target.name),
          "unexpected fixture log path")
    check(target.is_file() and not target.is_symlink() and target.stat().st_nlink == 1,
          "fixture log must be an ordinary local file")
    expected = hashlib.sha256(target.read_bytes()).hexdigest()
    renamed = root / "已移動 portable profile"
    stage.rename(renamed)
    current = renamed / relative / "log" / target.name
    previous_link = current.parent.parent / alias.name
    check(previous_link.is_symlink() and previous_link.exists() != reference.is_absolute(),
          "native shortcut did not retain its original format after folder move")
    menu = runpy.run_path(str(ROOT / "tool/antigravity/menu.py"))
    home = renamed / "antigravity/home"
    menu["drop_legacy_log_alias"](home)
    menu["check_profile"](home)
    check(not previous_link.is_symlink() and not stage.exists() and
          hashlib.sha256(current.read_bytes()).hexdigest() == expected,
          "moving the portable profile lost or changed its dated log")
    check(not list(host.iterdir()), "relocation touched the synthetic host profile")
    kind = "absolute and dangling" if reference.is_absolute() else "relative"
    print(f"PASS pinned original agy created a {kind} log shortcut after folder move; "
          "current profile passes its startup check and the dated log is unchanged", flush=True)


def official_expired_log(root, host):
    env = fixture_environment(host)
    with Console(root, dict(env, AI_PUBLIC_AGY_BOOTSTRAP="inline"), codepage=936) as console:
        signed_out, _, _ = console.bootstrap_observation()
        check(signed_out and k.WaitForSingleObject(console.proc.process, 25000) == 0,
              "original signed-out process did not leave a closed fixture profile")
    stage = root / "signedout-inline/home"
    alias = stage / ".gemini/antigravity-cli/cli.log"
    check(alias.is_symlink(), "original agy did not create its legacy log symlink")
    raw = os.readlink(alias)
    target = Path(raw[4:] if raw.startswith(chr(92) * 2 + "?" + chr(92)) else raw)
    if not target.is_absolute():
        target = alias.parent / target
    logs = alias.parent / "log"
    check(target.parent == logs and re.fullmatch(r"cli-[0-9]{8}_[0-9]{6}\.log", target.name),
          "original log target not in the expected fixture directory")
    check(target.is_file() and not target.is_symlink() and target.stat().st_nlink == 1,
          "original log target not a regular owned fixture file")
    control = logs / "retained.log"
    control.write_bytes(b"previous local diagnostic")
    target.unlink()  # simulate expiration of just the fixture's dated log
    check(alias.is_symlink() and not alias.exists(), "fixture must reproduce a dangling NTFS file symlink")
    menu = runpy.run_path(str(ROOT / "tool/antigravity/menu.py"))
    try:
        menu["check_profile"](stage)
    except menu["PortableError"] as exc:
        check("AGY-PROFILE-LINK" in str(exc), "expected old gate to reject the dangling alias")
    else:
        raise AssertionError("dangling alias did not reproduce the old startup failure")
    menu["drop_legacy_log_alias"](stage)
    menu["check_profile"](stage)
    check(not alias.is_symlink() and not target.exists() and control.read_bytes() == b"previous local diagnostic",
          "expired legacy log recovery modified unrelated files")
    check(not list(host.iterdir()), "original log recovery wrote outside the fixture")
    print("PASS expired original agy NTFS log shortcut no longer blocks the portable profile; other logs retained",
          flush=True)


def official_login_output_origin(root, host):
    # Compare the pinned CLI before the terminal renders anything with a real
    # isolated Console Host screen buffer. Never log or follow either URL.
    probe = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))
    raw_home = root / "source-auth-output"
    raw_home.mkdir()
    env = fixture_environment(host)
    raw_env = {**env, "HOME": str(raw_home), "USERPROFILE": str(raw_home), "TEMP": str(raw_home),
               "TMP": str(raw_home), "LOCALAPPDATA": str(raw_home), "APPDATA": str(raw_home),
               "GEMINI_HOME": str(raw_home / ".gemini"), "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1",
               "AGY_CLI_DISABLE_AUTO_UPDATE": "true", "TERM": "dumb", "NO_COLOR": "1"}
    ready, stop = threading.Event(), threading.Event()
    # Existing pre-auth observer reads only stdout and never sends stdin.
    with __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(probe["google"], root, ready, stop, raw_env)
        try:
            check(ready.wait(30), "pinned CLI did not produce complete OAuth link before rendering")
        finally:
            stop.set()
        future.result(timeout=8)
    print("PASS original Google CLI emits complete OAuth fields before terminal display; no code or callback sent", flush=True)
    for columns in (72, 120):
        con = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--host-console-sized", str(columns)],
                             cwd=root, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=85,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        # Pass through only fixed non-sensitive diagnostic lines from our helper.
        for line in con.stdout.decode("utf-8", errors="replace").splitlines():
            if line.startswith(("PASS standalone CP950", "Standalone CP950")):
                print(line, flush=True)
        if con.returncode:
            raise AssertionError(f"Standalone CP950 {columns}: original manual URL was not complete in screen buffer")
    check(not list(host.iterdir()), "native display tests touched the fake host profile")


def official_manual_cancel(root, host):
    env = fixture_environment(host)
    prefs = root / "antigravity/home/menu.json"
    helper = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))

    def redirected(*args):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=35)

    noninteractive = redirected("login", "--no-browser")
    check(noninteractive.returncode == 2 and b"[AGY-TTY]" in noninteractive.stderr and
          b"https://accounts.google.com/" not in (noninteractive.stdout + noninteractive.stderr),
          "redirected login must not start authorization")
    print("PASS real BAT: redirected manual login refuses safely without generating a link", flush=True)
    with Console(root, env, columns=72, codepage=936) as fresh:
        fresh.need("AI Portable")
        fresh.send("G")
        fresh.need("请先保存设置")
        fresh.send("2")  # Model discovery requires login, not saving model settings first.
        fresh.need("复制下方完整网址")
        fresh.need("不回显字符")
        first_link = fresh.manual_link_evidence(helper)
        first = fresh.official_code_prompt()
        cancel = fresh.interrupt_manual_login()
    check(not first_link.startswith("not observed"), "First manual Google link: " + first_link)
    check(not prefs.exists(), "Cancelled first-run catalog saved settings before a user choice")
    print(f"PASS native narrow CP936: G→models can reach manual Google auth without saved settings; {first}; {first_link}; "
          f"Ctrl+C: {cancel}; no code sent and no preferences written", flush=True)

    status = redirected("login", "--status")
    check(status.returncode == 1 and "尚未登录".encode() in status.stderr,
          "cancelled G auth must leave the official profile signed out")
    with Console(root, env, columns=72, codepage=950) as second:
        save_default_google_settings(second, prefs, verify_cancel=True)
        original = prefs.read_bytes()
        second.send("2")
        second.need("复制下方完整网址")
        second.need("不回显字符")
        second_link = second.manual_link_evidence(helper)
        after_default = second.official_code_prompt()
        pause = second.interrupt_manual_login()
    print(f"Native reopen CP950 72 columns: link={second_link}; prompt={after_default}; Ctrl+C={pause}", flush=True)
    if second_link.startswith("not observed"):
        # One differential test, not a retry in the same condition. Hold the
        # profile, code page and pinned executable constant and change width.
        with Console(root, env, columns=512, codepage=950) as wide:
            wide.need("AI Portable")
            wide.send("2")
            wide.need("不回显字符")
            comparison = wide.manual_link_evidence(helper)
            prompt = wide.official_code_prompt()
            wide.interrupt_manual_login()
        print(f"Native reopen CP950 512 columns: link={comparison}; prompt={prompt}", flush=True)
    status = redirected("login", "--status")
    check(status.returncode == 1 and "尚未登录".encode() in status.stderr and prefs.read_bytes() == original,
          "manual exit changed saved preferences or upstream auth state")
    check(not list(host.iterdir()), "official cancel or reopen wrote outside the test package")
    agyhome = root / "antigravity/home/.gemini"
    # Metadata only. Never inspect or emit auth files or any identity info.
    slots = (agyhome / "antigravity-cli/antigravity-oauth-token", agyhome / "jetski-standalone-oauth-token")
    check(not any(f.with_name(f.name + suffix).exists() for f in slots
                  for suffix in ("", "-unified", "-unified-session")), "Cancelled flow created credentials")
    check(not second_link.startswith("not observed"), "Second narrow manual Google link: " + second_link)
    print(f"PASS native narrow CP950: defaults saved with no login; 2 generates the complete official URL again; "
          f"{after_default}; Ctrl+C: {pause}; no provider token files created", flush=True)


def official_test(root, host):
    # Probe only pre-authentication. Don't inject a real/fake authorization
    # code, send a model prompt or open the generated authorization link.
    env = fixture_environment(host)
    version = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"].encode()
    ready = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))["has_google_signin_url"]

    def command(*args):
        return subprocess.run([str(CMD), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=35)

    def assert_signed_out(result, label):
        # The production adapter emits account status via say(), to stderr.
        signed_out = "尚未登录".encode() in result.stderr
        unknown = "无法确认 Google 登录状态".encode() in result.stderr
        check(result.returncode == 1 and signed_out,
              f"Pinned native {label}: rc={result.returncode}, signed_out={signed_out}, unknown={unknown}")

    probed = command("--version")
    check(probed.returncode == 0 and version in probed.stdout + probed.stderr,
          "Pinned native version through actual BAT")
    print("PASS version of the pinned original Google executable through the current launcher", flush=True)
    assert_signed_out(command("login", "--status"), "fresh login status")
    for i, codepage in enumerate((936, 950, 65001)):
        with Console(root, env, columns=512, codepage=codepage) as agy:
            if not i:
                save_default_google_settings(agy, root / "antigravity/home/menu.json")
            agy.need("AI Portable")
            agy.send("2")
            agy.need("复制下方完整网址")
            agy.need_google_link(ready)
            # Close the private test terminal instead of attempting authorization.
        print(f"PASS ConPTY CP{codepage}, official start {i + 1}: wrapper Chinese and complete native manual link; no code sent",
              flush=True)
    prefs = (root / "antigravity/home/menu.json").read_bytes()
    # CREATE_NEW_CONSOLE exercises a real stand-alone Windows console host
    # separately from the ConPTY above. Report screen-buffer bytes, not
    # graphical display or any post-authenticated TUI claim.
    for codepage in (936, 950, 65001):
        con = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--host-console", str(codepage)],
                             cwd=root, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=80,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        marker = f"PASS console-host CP{codepage}: correct wrapper text and native Google manual link in screen buffer"
        check(con.returncode == 0 and marker.encode() in con.stdout,
              f"Stand-alone official console CP{codepage}: rc={con.returncode}")
        print(marker, flush=True)
    check((root / "antigravity/home/menu.json").read_bytes() == prefs, "Official starts changed user choices")

    catalog = command("models", "--help")
    check(catalog.returncode == 0 and b"models" in (catalog.stdout + catalog.stderr).lower(), "Pinned native models subcommand help")
    assert_signed_out(command("login", "--status"), "status after cancellation")
    check(not list(host.iterdir()), "Host sentinel directory modified by the official run")
    print("PASS official models help and auth remains signed out; live model catalog/unlocked TUI not tested", flush=True)
    test_original_bootstrap(root, env)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--host-console-sized" and sys.argv[2] in ("72", "120"):
        native_console_host(950, int(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] in ("--fixture-console", "--host-console") and sys.argv[2] in ("936", "950", "65001"):
        (attached if sys.argv[1] == "--fixture-console" else native_console_host)(int(sys.argv[2]))
    elif sys.argv[1:] == ["--resize-stream-only"]:
        with tempfile.TemporaryDirectory(prefix="ai-resize-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            root = Path(sandbox)
            target = root / "tool/antigravity/menu.py"
            target.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / "tool/antigravity/menu.py", target)
            host = root / "no-host-state"
            host.mkdir()
            test_resized_console_transport(root, fixture_environment(host))
            check(not list(host.iterdir()), "synthetic console wrote into host profile")
    elif sys.argv[1:] == ["--factory-reset-transaction"]:
        with tempfile.TemporaryDirectory(prefix="portable-reset-transaction-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            folder = Path(sandbox).resolve()
            root, host = folder / "AI 清理验收", folder / "untouched-host"
            root.mkdir()
            host.mkdir()
            verify_factory_reset_transaction(root, host)
    elif sys.argv[1:] == ["--mixed-reset-selection"]:
        with tempfile.TemporaryDirectory(prefix="portable-reset-selection-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            folder = Path(sandbox).resolve()
            root, host = folder / "AI 清理驗收", folder / "untouched-host"
            root.mkdir()
            host.mkdir()
            verify_mixed_reset(root, host)
    elif sys.argv[1:] == ["--work-reset-link-diagnostics"]:
        with tempfile.TemporaryDirectory(prefix="portable-reset-work-links-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            folder = Path(sandbox).resolve()
            root, host = folder / "AI 清理验收", folder / "untouched-host"
            root.mkdir()
            host.mkdir()
            verify_work_reset_link_diagnostics(root, host)
    elif sys.argv[1:] == ["--old-agy-log-reset"]:
        with tempfile.TemporaryDirectory(prefix="portable-old-logs-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            folder = Path(sandbox).resolve()
            root, host = folder / "AI 日誌驗收", folder / "untouched-host"
            root.mkdir()
            host.mkdir()
            verify_old_agy_log_reset(root, host)
    elif sys.argv[1:] == ["--official-short-path-system-temp"]:
        check(os.environ.get("GITHUB_ACTIONS") == "true", "disposable hosted Windows only")
        system_temp = Path(os.environ["LOCALAPPDATA"]) / "Temp"
        check(system_temp.is_dir() and system_temp.drive == WIN.drive,
              "runner-local temporary directory on the system drive")
        with tempfile.TemporaryDirectory(prefix="portable-short-", dir=system_temp) as sandbox:
            folder = Path(sandbox)
            root, host = folder / "AI 中文驗收", folder / "empty-host-profile"
            root.mkdir()
            host.mkdir()
            alias = real_short_directory(root)
            check(alias is not None, "system-drive fixture cannot test 8.3; no Windows short alias")
            fixture(root, host, official=True)
            verify_native_short_directory(root, host, alias)
    elif sys.argv[1:] in ([], ["--official-agy"], ["--official-agy-resize"], ["--official-agy-manual-cancel"],
                          ["--official-agy-login-origin"], ["--official-portable-pair"], ["--official-expired-log"],
                          ["--official-moved-log"], ["--renderer-selector"], ["--direct-resume-renderer"],
                          ["--official-diagnostics-recovery"], ["--catalog-unavailable"], ["--catalog-selection"],
                          ["--official-moved-work-file-options"], ["--execution-mode-selection"], ["--official-busy-preferences"],
                          ["--official-maintenance-skills"], ["--official-busy-google-window"], ["--official-codex-info"],
                          ["--official-damaged-google-state"], ["--console-after-failed-renderer"],
                          ["--workspace-moved-during-settings"], ["--google-extra-effort"],
                          ["--fullwidth-menu-input"], ["--official-single-google-slots"]):
        official = bool(sys.argv[1:]) and sys.argv[1] not in (
            "--renderer-selector", "--direct-resume-renderer", "--catalog-unavailable", "--catalog-selection",
            "--execution-mode-selection", "--official-codex-info", "--console-after-failed-renderer",
            "--workspace-moved-during-settings", "--google-extra-effort", "--fullwidth-menu-input")
        with tempfile.TemporaryDirectory(prefix="ai-public-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            folder = Path(sandbox)
            root, host = folder / "AI 中文驗收", folder / "absent-host-state"
            root.mkdir()
            host.mkdir()
            fixture(root, host, official=official)
            if sys.argv[1:] == ["--official-moved-work-file-options"]:
                official_moved_work_file_options(root, host)
            elif sys.argv[1:] == ["--fullwidth-menu-input"]:
                fullwidth_menu_input(root, host)
            elif sys.argv[1:] == ["--google-extra-effort"]:
                google_extra_effort(root, host)
            elif sys.argv[1:] == ["--workspace-moved-during-settings"]:
                workspace_moved_during_settings(root, host)
            elif sys.argv[1:] == ["--execution-mode-selection"]:
                execution_mode_selection(root, host)
            elif sys.argv[1:] == ["--catalog-selection"]:
                model_catalog_selection(root, host)
            elif sys.argv[1:] == ["--catalog-unavailable"]:
                model_catalog_unavailable(root, host)
            elif sys.argv[1:] == ["--console-after-failed-renderer"]:
                interactive_console_after_failure(root, host)
            elif sys.argv[1:] == ["--official-single-google-slots"]:
                official_single_google_state_slots(root, host)
            elif sys.argv[1:] == ["--official-damaged-google-state"]:
                official_damaged_google_state(root, host)
            elif sys.argv[1:] == ["--official-busy-google-window"]:
                official_busy_google_window(root, host)
            elif sys.argv[1:] == ["--official-maintenance-skills"]:
                official_maintenance_skills(root, host)
            elif sys.argv[1:] == ["--official-busy-preferences"]:
                official_busy_preferences(root, host)
            elif sys.argv[1:] == ["--official-diagnostics-recovery"]:
                official_diagnostics_recovery(root, host)
            elif sys.argv[1:] == ["--direct-resume-renderer"]:
                direct_resume_display(root, host)
            elif sys.argv[1:] == ["--renderer-selector"]:
                display_preference(root, host)
            elif sys.argv[1:] == ["--official-codex-info"]:
                stage_real_codex(root)
                official_codex_standalone_info(root, host)
            elif sys.argv[1:] == ["--official-portable-pair"]:
                stage_real_codex(root)
                official_pair(root, host)
            elif sys.argv[1:] == ["--official-moved-log"]:
                official_moved_log(root, host)
            elif sys.argv[1:] == ["--official-expired-log"]:
                official_expired_log(root, host)
            elif sys.argv[1:] == ["--official-agy-login-origin"]:
                official_login_output_origin(root, host)
            elif sys.argv[1:] == ["--official-agy-manual-cancel"]:
                official_manual_cancel(root, host)
            elif sys.argv[1:] == ["--official-agy-resize"]:
                env = fixture_environment(host)
                test_original_bootstrap(root, env)
                test_resized_console_transport(root, env)
                check(not list(host.iterdir()), "resize tests wrote into the fake host profile")
            else:
                (official_test if official else test)(root, host)
    else:
        raise SystemExit("Unsupported fixture arguments")

