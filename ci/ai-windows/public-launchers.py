"""Public Windows launcher checks: synthetic by default, pinned upstream pre-auth opt-in only."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import runpy
import urllib.request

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
    def __init__(self, root, env, *, columns=100):
        self.root, self.env, self.columns = root, env, columns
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
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--fixture-console"]))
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
                          rb"Safety stop:|Failed to start", self.text)
        raise AssertionError(f"Missing console marker {marker!r}; fixed diagnostics={tags[:8]}")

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

    def send(self, text):
        with self.cv:
            self.mark = len(self.text)
        os.write(self.keys, text.encode("ascii") + b"\r")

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


def attached():
    check(k.SetConsoleCP(936) and k.SetConsoleOutputCP(936), "legacy code page fixture")
    display = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    try:
        rc = subprocess.call([str(CMD), "/d", "/v:off", "/c", "启动AI.bat"],
                             stdin=keyboard, stdout=display, stderr=display)
        check(rc == 0 and k.GetConsoleCP() == 936 and k.GetConsoleOutputCP() == 936, "restore parent code page")
        os.write(display, b"FIXTURE_PARENT_CP_RESTORED\r\n")
    finally:
        os.close(keyboard)
        os.close(display)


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


def test(root, host):
    env = fixture_environment(host)
    with Console(root, env) as agy:
        agy.need("AI Portable")
        agy.send("2")
        agy.need("复制下方完整网址")
        agy.need("FIXTURE_MANUAL_AUTH_READY")
        agy.send("synthetic-only")
        agy.need("FIXTURE_SESSION model=default proxy=off")
        agy.send("finish")
        agy.finish()
        check(b"FIXTURE_MANUAL_AUTH_DONE" in agy.text, "first launch did not complete synthetic auth")
    print("PASS public WinPS launcher: Chinese manual login, default session and original code page")

    with Console(root, env) as settings:
        settings.need("AI Portable")
        settings.send("G")
        settings.need("模型与思考强度")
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
    prefs = root / "antigravity/home/menu.json"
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
    check(not any((root / "antigravity/tmp").iterdir()), "Google per-session temp not cleaned")
    check(not list(host.iterdir()), "host sentinel tree modified")
    check(not (root / "home/auth.json").exists(), "Codex credential unexpectedly created")
    print("PASS real CMD/WinPS, UTF-8 under redirected I/O, custom proxy/off, temp cleanup, and no host sentinel writes")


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
    for i in range(2):
        with Console(root, env, columns=512) as agy:
            agy.need("AI Portable")
            agy.send("2")
            agy.need("复制下方完整网址")
            agy.need_google_link(ready)
            # Close the private test terminal instead of attempting authorization.
        print(f"PASS official agy start {i + 1}: BAT version, fresh status, Chinese CP936 entry and complete manual link; no code sent",
              flush=True)

    catalog = command("models", "--help")
    check(catalog.returncode == 0 and b"models" in (catalog.stdout + catalog.stderr).lower(), "Pinned native models subcommand help")
    assert_signed_out(command("login", "--status"), "status after cancellation")
    check(not list(host.iterdir()), "Host sentinel directory modified by the official run")
    print("PASS official models help and auth remains signed out; live model catalog/unlocked TUI not tested", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture-console"]:
        attached()
    elif sys.argv[1:] in ([], ["--official-agy"]):
        official = bool(sys.argv[1:])
        with tempfile.TemporaryDirectory(prefix="ai-public-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
            folder = Path(sandbox)
            root, host = folder / "AI 中文驗收", folder / "absent-host-state"
            root.mkdir()
            host.mkdir()
            fixture(root, host, official=official)
            (official_test if official else test)(root, host)
    else:
        raise SystemExit("Unsupported fixture arguments")

