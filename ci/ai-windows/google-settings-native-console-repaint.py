"""Physical Windows console paint comparison for the Google launcher settings, not the signed-in TUI."""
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
H = wt.HANDLE
K.WriteConsoleInputW.restype = wt.BOOL
K.GetConsoleWindow.restype = H
U = c.WinDLL("user32", use_last_error=True)
U.ShowWindow.argtypes = (H, c.c_int)
U.IsZoomed.argtypes = (H,)


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def key_string(handle, physical, chars):
    scan = {"2": (0x32, 3), "4": (0x34, 5), "0": (0x30, 11),
            "G": (0x47, 0x22), "T": (0x54, 0x14), "z": (0x5A, 0x2C),
            "/": (0xBF, 0x35), "\r": (13, 0x1C), "\b": (8, 0x0E)}
    key, record = physical["Key"], physical["Record"]
    records = []
    for char in chars:
        vk, sc = scan[char]
        controls = 0x10 if char in ("T", "G") else 0
        for down in (True, False):
            records.append(record(1, key(down, 1, vk, sc, ord(char), controls)))
    rows = (record * len(records))(*records)
    K.WriteConsoleInputW.argtypes = (H, c.POINTER(record), wt.DWORD, c.POINTER(wt.DWORD))
    count = wt.DWORD()
    check(K.WriteConsoleInputW(handle, rows, len(rows), c.byref(count)) and count.value == len(rows),
          "fixture menu input failed")


def modules():
    return (runpy.run_path(str(HERE.with_name("public-launchers.py"))),
            runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py"))))


def inside(root, cp):
    helper, screen = modules()
    infd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    outfd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    inp = H(msvcrt.get_osfhandle(infd))
    out = H(msvcrt.get_osfhandle(outfd))
    check(K.SetConsoleCP(cp) and K.SetConsoleOutputCP(cp), "initial console codepage")
    hwnd = K.GetConsoleWindow()
    check(hwnd, "fixture has no standalone window")
    U.ShowWindow(hwnd, 5)
    helper["standalone_console_width"](out, 72)
    command = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    child = subprocess.Popen([str(command), "/d", "/v:off", "/c", "启动AI.bat"], cwd=root,
                             stdin=infd, stdout=outfd, stderr=outfd)

    def press(seq):
        key_string(inp, screen, seq)

    def cols():
        info = helper["ConsoleInfo"]()
        check(K.GetConsoleScreenBufferInfo(out, c.byref(info)), "fixture cannot read geometry")
        return info.window.right - info.window.left + 1

    def wait(label, predicate):
        until = time.monotonic() + 22
        while time.monotonic() < until and child.poll() is None:
            body = helper["visible_console"]().decode("utf-8")
            if predicate(body):
                return cols(), body
            time.sleep(.15)
        raise AssertionError("fixture paint stage missing: " + label)

    try:
        wait("picker", lambda s: "AI Portable" in s and "请选择" in s)
        press("G\r")
        wait("settings", lambda s: "Google 设置" in s and "回车=开始会话" in s)
        press("4\r")
        small, body = wait("small menu", lambda s: "终端显示" in s and "选择 [1] >" in s)
        check(small == 72 and "\ufffd" not in body, "narrow wrapper cells invalid")
        press("zzzz")
        wait("small literal", lambda s: s.count("zzzz") == 1)
        press("\b" * 4)
        wait("small erase", lambda s: "zzzz" not in s)
        U.ShowWindow(hwnd, 3)
        until = time.monotonic() + 3
        while cols() <= small and time.monotonic() < until:
            time.sleep(.1)
        maxed = bool(U.IsZoomed(hwnd))
        method = "native-maximize" if cols() > small else "native-width-fallback"
        if method != "native-maximize":
            helper["standalone_console_width"](out, 120)
        wide = cols()
        check(wide > small, "dedicated console failed to widen")
        big, before = wait("large menu", lambda s: "选择 [1] >" in s)
        check(big == wide and "\ufffd" not in before, "wide wrapper cells invalid")
        press("zzzz")
        after, s = wait("large literal", lambda s: "zzzz" in s)
        check(after == big and s.count("zzzz") == 1, "duplicated or resized ordinary input")
        press("\b" * 4)
        _, clear = wait("large erase", lambda s: "zzzz" not in s)
        press("/")
        after, s = wait("large slash", lambda s: s.count("/") > clear.count("/"))
        check(after == big and s.count("/") == clear.count("/") + 1 and "\ufffd" not in s,
              "visible slash duplicated or Chinese degraded")
        press("\b")
        wait("large slash erased", lambda s: s.count("/") == clear.count("/"))
        print(f"WRAPPER_NATIVE_PAINT cp={cp} width={small}->{big} "
              f"action={method} maximized={maxed} ordinary=one slash=one", flush=True)

        press("T\r")
        wait("renderer chooser", lambda s: "Google 官方终端显示方式" in s and "终端原位显示" in s)
        press("2\r")
        wait("renderer saved", lambda s: "已保存设置" in s and "终端显示：终端原位显示" in s)
        press("0\r")
        wait("back to picker", lambda s: "AI Portable" in s and "请选择" in s and "终端原位显示" in s)
        press("0\r")
        check(child.wait(timeout=16) == 0, "settings exit failed")
        check(K.GetConsoleCP() == cp and K.GetConsoleOutputCP() == cp, "host codepage not restored")
        print(f"WRAPPER_NATIVE_SETTINGS cp={cp} renderer_saved=True codepages_restored=True", flush=True)
    finally:
        if child.poll() is None:
            subprocess.run([str(command.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=9)
            child.wait(timeout=5)
        os.close(infd)
        os.close(outfd)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helper, _ = modules()
    with tempfile.TemporaryDirectory(prefix="portable-google-settings-cells-", dir=os.environ["RUNNER_TEMP"]) as directory:
        base = Path(directory).resolve()
        root, archive = base / "便携", base / "existing-public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        data = {"model": "inert-existing-model", "effort": "", "mode": "plan",
                "proxy": "http://127.0.0.1:1", "workspace": ".", "screen": "always"}
        for cp in (936, 950):
            pref.write_text(json.dumps(data), encoding="utf-8")
            host = base / str(cp)
            host.mkdir()
            env = helper["fixture_environment"](host)
            env.pop("OPENAI_API_KEY", None)
            proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE),
                                   "--owned-console", str(root), str(cp)], cwd=root, env=env,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=100)
            receipts = [line for line in proc.stdout.decode("utf-8", "replace").splitlines()
                        if line.startswith(("WRAPPER_NATIVE_PAINT ", "WRAPPER_NATIVE_SETTINGS "))]
            for line in receipts:
                print(line, flush=True)
            # Fixture errors may be classified without exposing raw terminal text.
            failure = proc.stderr.decode("utf-8", "replace")
            tags = tuple(tag for tag in ("fixture paint stage missing", "stand-alone initial size",
                        "grow isolated console buffer", "resize isolated console viewport",
                        "resize isolated console buffer", "bounded visible-only window",
                        "duplicated or resized ordinary input", "visible slash duplicated",
                        "settings exit failed", "host codepage not restored", "confirm actual standalone width",
                        "fixture has no standalone window", "fixture cannot read geometry",
                        "read Windows console geometry", "bounded native screen", "read Windows console characters",
                        "narrow wrapper cells invalid", "wide wrapper cells invalid") if tag in failure)
            steps = tuple(failure.split("fixture paint stage missing: ")[-1].splitlines()[:1]) if "fixture paint stage missing: " in failure else ()
            frames = tuple((int(line), name) for line, name in __import__("re").findall(
                r"line ([0-9]+), in ([a-zA-Z_]+)", failure)[-7:])
            check(proc.returncode == 0 and len(receipts) == 2,
                  f"owned console failed cp={cp}; tags={tags}; phase={steps}; frames={frames}")
            check(json.loads(pref.read_bytes()) == {**data, "screen": "default"},
                  "display setting did not persist on its own")
        check(not list(pref.parent.rglob("*oauth-token*")) and not helper["held"](root / ".antigravity.instance.lock"),
              "settings path entered an account flow or retained a lock")
        stage["assert_unchanged"](root, files)
        print("RESULT=WINDOWS_WRAPPER_CELLS_ONLY; no signed-in Google composer or model output", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--owned-console":
        inside(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
