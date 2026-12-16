"""Discover whether a native Windows EOF can cancel login without interrupting CMD."""
import ctypes as c
from ctypes import wintypes as wt
import hashlib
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
PRODUCT = "tool/antigravity/menu.py"
OLD = "41d819d790ab1c5b4a1bffba7c2ba344f5648b25"
NEW = "4f2d3236dc7a2fde9af1e8789934edefefcef82b"
EDITS = [["    plain = dict(env, TERM=\"dumb\", NO_COLOR=\"1\")\n    with subprocess.Popen(command, cwd=cwd, env=plain, stdout=subprocess.PIPE,\n","    plain = dict(env, TERM=\"dumb\", NO_COLOR=\"1\")\n    # Exact final diagnostic verified in the pinned 1.5.29 login command.\n    closed_input_line = \"Error: login cancelled: no authorization code was entered\"\n    closed_input = False\n    with subprocess.Popen(command, cwd=cwd, env=plain, stdout=subprocess.PIPE,\n"],["            pending = \"\"\n\n            def write(text, final=False):\n                nonlocal pending\n                text = pending + text\n                pending = \"\"\n                if not final and text.endswith(\"\\r\"):\n                    pending, text = \"\\r\", text[:-1]\n                if text:\n                    # Python's Windows text writer inserts CR for newlines.\n                    # Normalize CRLF even when requests split a UTF-8 chunk.\n                    stream.write(text.replace(\"\\r\\n\", \"\\n\"))\n                    stream.flush()\n","            pending = \"\"\n            prefix = \"\"\n\n            def write(text, final=False):\n                nonlocal pending, prefix, closed_input\n                text = pending + text\n                pending = \"\"\n                if not final and text.endswith(\"\\r\"):\n                    pending, text = \"\\r\", text[:-1]\n                # Normalize CRLF even when a native chunk splits the pair.\n                text = text.replace(\"\\r\\n\", \"\\n\")\n                # Retain only a matching prefix of the fixed diagnostic, not\n                # the sign-in URL, other output lines or any console input.\n                parts = text.split(\"\\n\")\n                for index, part in enumerate(parts):\n                    if prefix is not None:\n                        prefix = (prefix + part if len(prefix) + len(part) <= len(closed_input_line)\n                                  and closed_input_line.startswith(part, len(prefix)) else None)\n                    if final or index < len(parts) - 1:\n                        if prefix != \"\":\n                            closed_input = prefix == closed_input_line\n                        prefix = \"\"\n                if text:\n                    stream.write(text)\n                    stream.flush()\n"],["        return rc\n\n\ndef local_path","        return 130 if closed_input and rc == 1 else rc\n\n\ndef local_path"],["                    say(\"在 Windows 终端也可按 Ctrl+Z、Enter 结束输入，再在重试提示按 Enter 返回。\")","                    say(\"在 Windows 终端也可按 Ctrl+Z，再按 Enter 取消并返回，不用关闭窗口。\")"]]
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
HINT = "Ctrl+Z，再按 Enter 取消并返回"
CANCEL = "[AGY-AUTH-CANCEL]"
EXIT = "[AGY-AUTH-EXIT]"
RETURN = "重新获取授权网址"
SETTINGS = "Google 设置"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def modules():
    return (runpy.run_path(str(HERE.with_name("public-launchers.py"))),
            runpy.run_path(str(HERE.with_name("google-native-preauth-key-repaint.py"))),
            runpy.run_path(str(HERE.with_name("google-native-window-close-reopen.py"))))


def send_ordinary_keys(physical, fd, keys):
    dll = physical["K"]
    record, key = physical["Record"], physical["Key"]
    dll.WriteConsoleInputW.argtypes = (c.c_void_p, c.POINTER(record), wt.DWORD, c.POINTER(wt.DWORD))
    dll.WriteConsoleInputW.restype = wt.BOOL
    events = []
    for vk, scan, character, controls in keys:
        events.extend((record(1, key(True, 1, vk, scan, character, controls)),
                       record(1, key(False, 1, vk, scan, character, controls))))
    array = (record * len(events))(*events)
    n = wt.DWORD()
    hwnd = c.c_void_p(msvcrt.get_osfhandle(fd))
    check(dll.WriteConsoleInputW(hwnd, array, len(events), c.byref(n)) and n.value == len(events),
          "could not send standard EOF keys to the owned console")


def classic(root):
    win, physical, hostutil = modules()
    dll = physical["K"]
    in_fd = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    out_fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    app = None
    expected_eof_marker = "".join(HINT.split())
    def wait(label, predicate, timeout=35):
        until = time.monotonic() + timeout
        while time.monotonic() < until and app.poll() is None:
            view = win["visible_console"]().decode("utf-8", "replace")
            if predicate(view):
                return view
            time.sleep(.20)
        raise AssertionError("missing owned classic console state: " + label)
    def keys(*sequence):
        send_ordinary_keys(physical, in_fd, sequence)
    enter = (0x0D, 0x1C, 13, 0)
    try:
        check(dll.SetConsoleCP(950) and dll.SetConsoleOutputCP(950), "owned CP950 unavailable")
        # EOF recovery does not require changing the user's window geometry.
        app = subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat"], cwd=root,
                               stdin=in_fd, stdout=out_fd, stderr=out_fd)
        wait("AI picker", lambda v: "AI Portable" in v)
        keys((0x32, 3, ord("2"), 0), enter)
        wait("actual official manual challenge and new hint",
             lambda v: expected_eof_marker in "".join(v.split()) and "https://accounts.google.com/" in v
             and len(hostutil["current_core"]()) == 1)
        keys((0x5A, 0x2C, 0x1A, 0x0008), enter)  # Ctrl+Z followed by Enter
        stage = wait("EOF returns without a retry confirmation",
                     lambda v: CANCEL in v and SETTINGS in v and "回车=开始会话" in v
                     and not hostutil["current_core"](), timeout=27)
        check("Terminate batch job" not in stage and "終止批次" not in stage and "终止批处理" not in stage
              and RETURN not in stage and EXIT not in stage,
              "EOF was misclassified or activated CMD's global interrupt flow")
        keys((0x30, 0x0B, ord("0"), 0), enter)
        wait("parent picker without old provider lock",
             lambda v: "AI Portable" in v and not win["held"](root / ".antigravity.instance.lock"))
        keys((0x30, 0x0B, ord("0"), 0), enter)
        check(app.wait(timeout=12) == 0, "classic BAT did not exit normally")
        print("AGY_CANCEL_CLASSIC cp=950 EOF_returns_without_retry_or_cmd_interrupt", flush=True)
    finally:
        if app is not None and app.poll() is None:
            subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(app.pid), "/t", "/f"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            app.wait(timeout=8)
        os.close(in_fd)
        os.close(out_fd)


def main(*, classic_only=False):
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    retry = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    native = runpy.run_path(str(HERE.with_name("login-probe.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-owned-eof-recovery-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD, "wrong product baseline")
        for before, after in EDITS:
            before, after = before.encode(), after.encode()
            check(data.count(before) == 1, "candidate anchor differs")
            data = data.replace(before, after, 1)
        check(blob(data) == NEW, "wrong tested helper")
        compile(data, PRODUCT, "exec")
        product.write_bytes(data)
        files[PRODUCT] = item(data)

        with retry["rejecting_proxy"]() as (proxy, sent, hit):
            prefs = root / "antigravity/home/menu.json"
            prefs.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps({"model": "", "effort": "", "mode": "", "proxy": proxy,
                              "workspace": ".", "screen": "default"}).encode()
            prefs.write_bytes(raw)
            if not classic_only:
                with win["Console"](root, env, columns=512, codepage=936) as ui:
                    for _ in range(2):
                        ui.need("AI Portable")
                        ui.send("2")
                        ui.need(HINT)
                        retry["wait_current_attempt"](ui, win, native)
                        sent.set()
                        ui.send("\x1a")
                        ui.need(CANCEL, timeout=22)
                        ui.need(SETTINGS)
                        check(not hit.is_set() and RETURN.encode() not in ui.text[ui.mark:]
                              and EXIT.encode() not in ui.text[ui.mark:],
                              "EOF attempted an exchange, showed a retry or was misclassified")
                        ui.send("0")
                        ui.need("AI Portable")
                        check(not win["held"](root / ".antigravity.instance.lock"), "returned picker retains Google lock")
                    ui.send("0")
                    ui.finish()
                check(prefs.read_bytes() == raw, "settings changed during a cancelled prompt")
                print("AGY_CANCEL_CONPTY cp=936 same_picker_two_times_without_retry_or_cmd_interrupt", flush=True)
            sent.set()
            proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(HERE), "--classic", str(root)],
                                  cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                  creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=125)
            stdout = proc.stdout.decode("utf-8", "replace")
            for line in stdout.splitlines():
                if line.startswith("AGY_CANCEL_CLASSIC "):
                    print(line, flush=True)
            known = tuple(s for s in ("owned CP950 unavailable", "could not send standard EOF keys",
                                      "actual official manual challenge and new hint", "EOF returns without a retry confirmation",
                                      "Google settings back", "parent picker without old provider lock",
                                      "ordinary EOF activated CMD's global interrupt flow", "classic BAT did not exit normally",
                                      "AI picker", "read Windows console geometry", "bounded native screen",
                                      "read Windows console characters", "dedicated Console Host process list")
                          if s in proc.stderr.decode("utf-8", "replace"))
            safe_stderr = proc.stderr.decode("utf-8", "replace").replace("\r\n", "\n")
            safe_errors = re.findall(r"(?m)^([A-Za-z][A-Za-z0-9_]*(?:Error|Exception)):", safe_stderr)
            safe_frames = re.findall(r"(?m)line \d+, in ([A-Za-z_][A-Za-z0-9_]*)$", safe_stderr)
            check(proc.returncode == 0 and "AGY_CANCEL_CLASSIC " in stdout and not hit.is_set(),
                  f"classic EOF return not verified, rc={proc.returncode}, known={known}, "
                  f"error_types={safe_errors[-2:]}, frames={safe_frames[-4:]}")
            with win["Console"](root, env, columns=512, codepage=950) as ui:
                ui.need("AI Portable")
                ui.send("2")
                ui.need(HINT)
                retry["wait_current_attempt"](ui, win, native)
                ui.send(retry["MARKER"])
                check(hit.wait(30), "fixture did not reach the non-forwarding proxy")
                ui.need(EXIT, timeout=28)
                ui.need(RETURN)
                check(CANCEL.encode() not in ui.text[ui.mark:], "real exchange failure was mislabeled a cancellation")
                ui.send("")
                ui.need(SETTINGS)
                ui.send("0")
                ui.need("AI Portable")
                ui.send("0")
                ui.finish()
            print("AGY_CANCEL_NEGATIVE denied_exchange_keeps_explicit_retry_and_is_not_cancelled", flush=True)
        check(prefs.read_bytes() == raw and not list(host.iterdir()) and not list(prefs.parent.rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"), "unexpected account, settings, host or lock update")
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=AGY_MANUAL_EOF_CLASSIFIED; native Windows authorization input and local refusal only", flush=True)


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows only")
    if len(sys.argv) == 3 and sys.argv[1] == "--classic":
        classic(Path(sys.argv[2]))
    else:
        main(classic_only=sys.argv[1:] == ["--classic-only"])
