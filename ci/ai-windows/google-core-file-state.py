"""Official Windows agy startup: distinguish temporary occupancy from incomplete extraction."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()
VERSION = "1.5.29"


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


@contextmanager
def exclusively_read(path):
    win = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = win.CreateFileW
    open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                         wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_file.restype = wintypes.HANDLE
    close_file = win.CloseHandle
    close_file.argtypes = [wintypes.HANDLE]
    close_file.restype = wintypes.BOOL
    handle = open_file(str(path), 0x80000000, 0, None, 3, 0x80, None)
    check(handle not in (None, ctypes.c_void_p(-1).value), "failed to establish ordinary exclusive fixture lock")
    try:
        yield
    finally:
        check(close_file(handle), "fixture lock close failed")


def hash512(p):
    with p.open("rb") as source:
        return hashlib.file_digest(source, "sha512").hexdigest()


def verify(root, host, ctl):
    cmd = ctl["CMD"]
    env = ctl["fixture_environment"](host)
    work = root / "work" / "選定 專案"
    home = root / "antigravity/home"
    work.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    prefs = home / "menu.json"
    keep = {"model": "", "effort": "", "mode": "", "proxy": "", "workspace": work.name, "screen": "always"}
    saved = json.dumps(keep, ensure_ascii=False).encode("utf-8")
    prefs.write_bytes(saved)
    marker = host / "unrelated.txt"
    marker.write_bytes(b"unaltered test host file\n")
    exe = root / "cores/antigravity/agy.exe"
    pin = exe.with_name("antigravity-core.json")
    pin_before = pin.read_bytes()
    identity = json.loads(pin_before)
    check(identity["version"] == VERSION and hash512(exe) == identity["sha512"], "expected original upstream input")

    def launch(label, argument="--version"):
        with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", argument],
                              cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as p:
            try:
                raw = p.communicate(timeout=65)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(p.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=8)
                raise AssertionError(f"{label}: owned runner timed out") from None
        shown_version = bool(re.search(rb"(?<![0-9.])" + re.escape(VERSION.encode("ascii")) + rb"(?![0-9.])", raw))
        verify_codes = re.findall(rb"\[AGY-[A-Z-]+\]", raw)
        busy = b"[AGY-VERIFY-BUSY]" in verify_codes
        incomplete = "请重新解压完整便携包".encode() in raw
        missing = "缺少内置 cores/antigravity/agy.exe".encode() in raw
        check(prefs.read_bytes() == saved and pin.read_bytes() == pin_before and work.is_dir(),
              f"{label}: settings, source pin, or saved project changed")
        check(not ctl["held"](root / ".antigravity.instance.lock"), f"{label}: entry lock not released")
        check(not any((root / "antigravity/tmp").iterdir()) and b"accounts.google.com/" not in raw,
              f"{label}: unexpected session scratch, or online login")
        print(f"AGY_FILE case={label} rc={p.returncode} version={shown_version} "
              f"incomplete_advice={incomplete} missing={missing} busy={busy}", flush=True)
        return p.returncode, shown_version, incomplete, missing, busy

    check(launch("original-verified") == (0, True, False, False, False), "original program does not report its pinned version")
    with exclusively_read(exe):
        occupied = launch("temporary-exclusive-reader")
        check(occupied[0] != 0 and not occupied[1], "occupied executable did not fail closed")
    check(launch("reader-released") == (0, True, False, False, False),
          "release of the reader was not enough to restore normal startup")
    check(hash512(exe) == identity["sha512"], "temporary reader changed executable bytes")
    check(occupied == (2, False, False, False, True), "busy executable was not distinguished from damaged bytes")
    print(f"AGY_OCCUPIED classified_as_damaged={occupied[2]} classified_as_temporary={occupied[4]}", flush=True)

    parked = exe.with_name("original-runner-fixture.exe")
    exe.rename(parked)
    try:
        absent = launch("missing-check", "--antigravity-check")
        check(absent[0] == 2 and not absent[1] and absent[2] and absent[3] and not exe.exists(),
              "offline diagnostic failed to identify a genuinely missing executable without filling it")
        partial = b"incomplete extraction, not an executable\n"
        exe.write_bytes(partial)
        damaged = launch("truncated-version")
        check(damaged[0] == 2 and not damaged[1] and damaged[2] and exe.read_bytes() == partial,
              "partially extracted core was not rejected or was changed")
    finally:
        exe.unlink(missing_ok=True)
        parked.rename(exe)
    check(launch("restored-original") == (0, True, False, False, False) and hash512(exe) == identity["sha512"],
          "restoring the original bytes did not recover startup")
    check(marker.read_bytes() == b"unaltered test host file\n"
          and not any(p.is_file() and p != marker for p in host.rglob("*")), "owned host marker or host file changed")
    print("PASS shipped agy recovered without settings changes, account actions or replacement of missing bytes", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-agy-file-state-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host = parent / "AI Portable", parent / "fake-host"
        root.mkdir()
        host.mkdir()
        helper["fixture"](root, host, official=True)
        verify(root, host, helper)


if __name__ == "__main__":
    main()
