"""Verify the managed Codex manual sign-in keys on Windows with the original app-server."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time
import uuid


HERE = Path(__file__).resolve()
PRODUCT = "tool/codex-manual-login.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
DRIVER_BLOB = "2b1f27ad104801cfd66c0b07cfafdc706d552956"
OLD_OWNER = "e20e26e3ec06905b9c76ef82c64902b41453f74ac8cdaef8f00ac074d78548fc"
OLD_BLOB = "27877528488c16ac7f1f8f9847002bc5946264a3"
NEW_BLOB = "5dcdccd87d1cf1cc3f5c565f278d16075aef76f6"
NEW_SHA = "0cf64699ec8acda803523ba8f61051d6fb69d8141e36753fcb862facbe3f9699"
WAITING = "等待官方本机回调"
RETRY = "已结束上次登录，正在申请新链接"
CANCELED = "已取消官方账号登录"
EXIT_PREFIX = "FIXTURE_CODEX_LOGIN_RC="


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identity(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD_BLOB, "wrong original manual sign-in helper bytes")
    anchor = b"            return char.lower()"
    replacement = """            # The Chinese IME may emit full-width letters at this prompt.
            # Only this two-key menu is normalized, never URL or auth data.
            return char.translate(str.maketrans("ＱｑＲｒ", "QqRr")).lower()""".encode("utf-8")
    check(raw.count(anchor) == 1, "ambiguous console key change")
    data = raw.replace(anchor, replacement, 1)
    check(blob(data) == NEW_BLOB and identity(data)["sha256"] == NEW_SHA, "wrong candidate helper bytes")
    return data


def owned_key(pid, code_unit):
    binding = json.loads((Path.cwd() / ".test-owned-login-console.json").read_text(encoding="utf-8"))
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true" and
          binding == {"target": pid, "nonce": os.environ["AI_PORTABLE_LOGIN_TEST_NONCE"]}
          and chr(code_unit) in "rqＱｑＲｒ", "refuse input outside bound disposable console")
    win = ctypes.WinDLL("kernel32", use_last_error=True)
    win.AttachConsole.argtypes = [wintypes.DWORD]
    win.AttachConsole.restype = wintypes.BOOL
    win.FreeConsole.restype = wintypes.BOOL
    win.GetConsoleProcessList.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
    win.GetConsoleProcessList.restype = wintypes.DWORD
    win.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                               wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    win.CreateFileW.restype = wintypes.HANDLE
    win.CloseHandle.argtypes = [wintypes.HANDLE]
    win.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    win.MapVirtualKeyW.restype = wintypes.UINT

    class Key(ctypes.Structure):
        _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("vk", wintypes.WORD),
                    ("scan", wintypes.WORD), ("code_unit", ctypes.c_uint16), ("controls", wintypes.DWORD)]

    class Input(ctypes.Structure):
        _fields_ = [("type", wintypes.WORD), ("key", Key)]

    win.WriteConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Input), wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD)]
    win.WriteConsoleInputW.restype = wintypes.BOOL
    win.FreeConsole()
    check(win.AttachConsole(pid), "could not attach to the owned child console")
    try:
        pids = (wintypes.DWORD * 32)()
        count = win.GetConsoleProcessList(pids, len(pids))
        check(1 < count <= len(pids) and pid in pids[:count] and os.getpid() in pids[:count],
              "input driver was not in its owned child console")
        keyboard = win.CreateFileW("CONIN$", 0x40000000, 3, None, 3, 0, None)
        check(keyboard and keyboard != ctypes.c_void_p(-1).value, "owned CONIN did not open")
        try:
            # Explicit Unicode key events, without relying on the terminal's
            # UTF-8 byte parser (or echo and an implicit Enter as a workaround).
            virtual = ord(chr(code_unit).upper()) if code_unit < 127 else 0xE7
            scan = win.MapVirtualKeyW(virtual, 0) if code_unit < 127 else 0
            records = (Input * 2)(Input(1, Key(True, 1, virtual, scan, code_unit, 0)),
                                  Input(1, Key(False, 1, virtual, scan, code_unit, 0)))
            written = wintypes.DWORD()
            check(ctypes.sizeof(Input) == 20 and win.WriteConsoleInputW(keyboard, records, 2, ctypes.byref(written))
                  and written.value == 2, "Windows did not enqueue both fixed Unicode key events")
        finally:
            win.CloseHandle(keyboard)
    finally:
        win.FreeConsole()


def press(terminal, tools, root, key):
    with terminal.cv:
        terminal.mark = len(terminal.text)
    win = tools["k"]
    win.GetProcessId.argtypes = (tools["Handle"],)
    win.GetProcessId.restype = wintypes.DWORD
    pid = win.GetProcessId(terminal.proc.process)
    nonce = uuid.uuid4().hex
    bound = root / ".test-owned-login-console.json"
    bound.write_text(json.dumps({"target": pid, "nonce": nonce}), encoding="utf-8")
    try:
        result = subprocess.run([sys.executable, "-I", "-B", str(HERE), "--owned-key", str(pid), str(ord(key))],
                                cwd=root, env=dict(terminal.env, AI_PORTABLE_LOGIN_TEST_NONCE=nonce),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
        check(result.returncode == 0, "only the fixed owned-console key delivery failed")
    finally:
        bound.unlink(missing_ok=True)


def complete_link(terminal, probe, helper):
    _, output = terminal.need_one([WAITING], timeout=65)
    check(probe["has_codex_signin_url"](output, helper), "original app-server authorization link did not validate")
    visible = probe["visible_bytes"](output).replace(b"\r", b"").replace(b"\n", b"")
    left = visible.split(WAITING.encode("utf-8"), 1)[0]
    _, prefix, suffix = left.rpartition(b"https://auth.openai.com/")
    # Never log, follow, retain or submit the link. Compare digests within
    # this temporary test to distinguish a refresh from redrawing old text.
    check(bool(prefix), "missing visible authorization")
    return hashlib.sha256((prefix + suffix).rstrip(b" ")).digest()


def quiet_after(terminal, tools):
    end = time.monotonic() + 2.0
    with terminal.cv:
        while time.monotonic() < end and not terminal.closed:
            terminal.cv.wait(min(0.20, max(0, end - time.monotonic())))
        out = bytes(terminal.text[terminal.mark:])
    return (not terminal.closed and tools["k"].WaitForSingleObject(terminal.proc.process, 0) == 258
            and not any(label.encode("utf-8") in out for label in (RETRY, CANCELED, WAITING, EXIT_PREFIX)))


def prove(root, host, tools, probe, *, codepage, changed):
    helper = runpy.run_path(str(root / PRODUCT))
    env = tools["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    env["AI_PUBLIC_CODEX_IME_LOGIN"] = "manual"
    lock = root / ".codex-portable.instance.lock"
    home = root / "home"
    required = [home / name for name in ("auth.json", "auth-browser.json", "mode")]
    data = {path: path.read_bytes() for path in required}
    transaction = home / "auth-transition.block"
    with tools["Console"](root, env, columns=512, codepage=codepage) as interface:
        first = complete_link(interface, probe, helper)
        check(tools["held"](lock) and transaction.is_file() and not required[0].exists(),
              "expected the original Codex manual transaction to own the in-package lock")
        if changed:
            press(interface, tools, root, "Ｒ" if codepage == 936 else "ｒ")
        else:
            press(interface, tools, root, "Ｒ")
            check(quiet_after(interface, tools), "old helper recognized a full-width retry; do not patch")
            press(interface, tools, root, "r")
        second = complete_link(interface, probe, helper)
        interface.need(RETRY, timeout=2)
        check(first != second and transaction.is_file() and tools["held"](lock),
              "explicit retry did not replace the earlier local authorization attempt")
        if changed:
            press(interface, tools, root, "ｑ" if codepage == 936 else "Ｑ")
        else:
            press(interface, tools, root, "Ｑ")
            check(quiet_after(interface, tools), "old helper recognized a full-width cancel; do not patch")
            press(interface, tools, root, "q")
        interface.need(CANCELED, timeout=15)
        _, exit_screen = interface.need_one([EXIT_PREFIX + "130"], timeout=35)
        check(re.search(rb"FIXTURE_CODEX_LOGIN_RC=130[\r\n]", exit_screen) and
              tools["k"].WaitForSingleObject(interface.proc.process, 15000) == 0,
              "explicit original BAT did not return 130")
    check(not tools["held"](lock) and not transaction.exists() and all(p.read_bytes() == b for p, b in data.items())
          and not list(home.glob("auth.json.invalid-transition-*"))
          and not (home / "auth-account-json.json").exists() and not list(host.iterdir()),
          "cancel failed to restore inert starting snapshots or left extra state")
    print(f"PASS CP{codepage} {'new full-width' if changed else 'old ASCII only'} retry refreshed the original "
          "Codex authorization, cancel rc130, disposable previous files restored", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    staging = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    staging["public_source"]("ci/ai-windows/public-launchers.py", DRIVER_BLOB)
    template = staging["public_source"](CLEANER, staging["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-native-manual-ime-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携登录", base / "fake-host", base / "original.zip"
        host.mkdir()
        staging["download_baseline"](archive)
        files = staging["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identity(template),
                                              CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER and blob((root / PRODUCT).read_bytes()) == OLD_BLOB,
              "unexpected baseline owner package before test")
        (root / "env.local.ps1").write_bytes(
            b'$env:CODEX_AUTH_MODE="browser"\n$env:CODEX_BROWSER_LOGIN_FLOW="manual_url"\n'
            b'$env:CODEX_STARTUP_INTERACTIVE="true"\n$env:CODEX_PROXY_ENABLED="false"\n'
        )
        # These deliberately invalid markers are never submitted; they check
        # exact in-package persistence and an interrupted transaction only.
        inert = b'{"auth_mode":"chatgpt","tokens":{"access_token":"fixture-inert-not-a-token"}}\n'
        for name in ("auth.json", "auth-browser.json"):
            (root / "home" / name).write_bytes(inert)
        (root / "home/mode").write_bytes(b"browser")

        prove(root, host, tools, probe, codepage=936, changed=False)
        path = root / PRODUCT
        data = candidate(path.read_bytes())
        path.write_bytes(data)
        files[PRODUCT] = identity(data)
        for codepage in (936, 950):
            prove(root, host, tools, probe, codepage=codepage, changed=True)
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        staging["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={identity(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={identity(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; native local authorization UI without callback, credentials or artifact", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--owned-key":
        owned_key(int(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
