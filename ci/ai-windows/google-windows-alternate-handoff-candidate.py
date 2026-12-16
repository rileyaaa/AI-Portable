"""Verify the precise, conservative Windows alternate-buffer recovery candidate."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
P = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "8c62efa61f7aaf3f7f3a261db6bf94c503189f78"
ANCHOR = "    def test_redirected_native_and_short_commands_do_not_enter_interactive_console_scope(self):\n"
UNIT = "    def test_failed_interactive_renderer_only_attempts_vt_leave_with_caller_scrollback(self):\n        for interactive, terminal, rc, expected in (\n                (True, (90, 9001, 90, 26), 37, [call(), call(leave_window_sized=True)]),\n                (True, (90, 9001, 90, 26), 0, [call()]),\n                (True, (90, 26, 90, 26), 37, [call()]),\n                (True, None, 37, [call()]),\n                (False, (90, 9001, 90, 26), 37, [])):\n            with (self.subTest(interactive=interactive, terminal=terminal, rc=rc),\n                  patch.object(self.session, \"prepare\"),\n                  patch.object(menu, \"isolated_log_args\", side_effect=lambda argv, private, env: argv),\n                  patch.object(menu, \"interactive_console\", return_value=interactive),\n                  patch.object(menu, \"portable_console\", contextlib.nullcontext),\n                  patch.object(menu, \"classic_console_buffer\", return_value=terminal) as probe,\n                  patch.object(menu.subprocess, \"run\", return_value=subprocess.CompletedProcess([], rc))):\n                self.assertEqual(self.session.native([\"--sandbox\"]), rc)\n                self.assertEqual(probe.call_args_list, expected)\n\n"
EDITS = [["@contextlib.contextmanager\ndef portable_console():\n","def classic_console_buffer(*, leave_window_sized=False):\n    \"\"\"Inspect the actual visible Win32 console, not a hidden pseudoconsole.\"\"\"\n    if os.name != \"nt\":\n        return None\n    import msvcrt\n    from ctypes import wintypes\n\n    class Coord(ctypes.Structure):\n        _fields_ = [(\"x\", wintypes.SHORT), (\"y\", wintypes.SHORT)]\n\n    class Rectangle(ctypes.Structure):\n        _fields_ = [(key, wintypes.SHORT) for key in (\"left\", \"top\", \"right\", \"bottom\")]\n\n    class ScreenInfo(ctypes.Structure):\n        _fields_ = [(\"size\", Coord), (\"cursor\", Coord), (\"attributes\", wintypes.WORD),\n                    (\"view\", Rectangle), (\"max_size\", Coord)]\n\n    kernel = ctypes.WinDLL(\"kernel32\", use_last_error=True)\n    kernel.GetConsoleWindow.restype = wintypes.HWND\n    hwnd = kernel.GetConsoleWindow()\n    if not hwnd:\n        return None\n    user = ctypes.WinDLL(\"user32\", use_last_error=True)\n    user.IsWindowVisible.argtypes = (wintypes.HWND,)\n    user.IsWindowVisible.restype = wintypes.BOOL\n    if not user.IsWindowVisible(hwnd):\n        return None\n    # Reopen the current active buffer: a saved stdout handle can still\n    # address the main buffer while the alternate remains visible.\n    try:\n        fd = os.open(\"CONOUT$\", os.O_RDWR | os.O_BINARY)\n    except OSError:\n        return None\n    try:\n        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))\n        info = ScreenInfo()\n        if not kernel.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)):\n            return None\n        dims = (info.size.x, info.size.y, info.view.right - info.view.left + 1,\n                info.view.bottom - info.view.top + 1)\n        if leave_window_sized and dims[:2] == dims[2:]:\n            mode = wintypes.DWORD()\n            if kernel.GetConsoleMode(handle, ctypes.byref(mode)) and mode.value & 0x0004:\n                os.write(fd, b\"\\x1b[?1049l\")  # restore the main buffer without clearing it\n        return dims\n    except OSError:\n        return None\n    finally:\n        os.close(fd)\n\n\n@contextlib.contextmanager\ndef portable_console():\n"],["        with portable_console() if interactive else contextlib.nullcontext():\n            return subprocess.run(command, cwd=cwd, env=env, timeout=timeout,\n                                  shell=False, **kwargs).returncode","        with portable_console() if interactive else contextlib.nullcontext():\n            caller = classic_console_buffer() if interactive else None\n            rc = subprocess.run(command, cwd=cwd, env=env, timeout=timeout,\n                                shell=False, **kwargs).returncode\n            # A window-sized buffer alone is ambiguous: it may belong to the\n            # caller already. Require proven classic-console scrollback before\n            # the child and a failed child before attempting the VT leave.\n            if rc and caller is not None and caller[1] > caller[3]:\n                classic_console_buffer(leave_window_sized=True)\n            return rc"]]


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def entry(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-portable-classic-display-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        root, archive = base / "郵件受控", base / "original-public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        target = root / P
        data = target.read_bytes()
        check(blob(data) == OLD, "candidate source baseline shifted")
        for before, after in EDITS:
            before, after = before.encode("utf-8"), after.encode("utf-8")
            check(data.count(before) == 1, "candidate insertion anchor shifted")
            data = data.replace(before, after, 1)
        compile(data, P, "exec")
        target.write_bytes(data)
        files[P] = entry(data)

        test_dir = root / "tests"
        test_dir.mkdir()
        test_file = test_dir / "test_antigravity_menu.py"
        raw = (REPO / "tests" / test_file.name).read_bytes().replace(b"\r\n", b"\n")
        marker = ANCHOR.encode("utf-8")
        check(raw.count(marker) == 1, "unit candidate anchor shifted")
        test_file.write_bytes(raw.replace(marker, UNIT.encode("utf-8") + marker, 1))
        subprocess.run([str(root / "tool/python/python.exe"), "-I", "-B", "-X", "utf8", str(test_file),
                        "GoogleMenuTest.test_failed_interactive_renderer_only_attempts_vt_leave_with_caller_scrollback",
                        "GoogleMenuTest.test_interactive_error_restores_console_before_reprompt",
                        "GoogleMenuTest.test_redirected_native_and_short_commands_do_not_enter_interactive_console_scope"],
                       cwd=root, check=True, timeout=25)
        test_file.unlink()
        test_dir.rmdir()

        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: entry(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = entry(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)

        probe = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                str(HERE.with_name("google-windows-alternate-handoff.py")), "--product", str(target)],
                               cwd=root, capture_output=True, timeout=120)
        if probe.returncode:
            for row in probe.stderr.decode("utf-8", "replace").splitlines():
                if row.startswith("AssertionError: bounded Windows alternate-buffer case"):
                    print(row, flush=True)
            raise AssertionError("owned Windows control reported an incomplete before/after observation")
        receipts = {}
        for row in probe.stdout.decode("utf-8", "replace").splitlines():
            if row.startswith("AGY_WIN_ALT_HANDOFF "):
                print(row, flush=True)
                event = json.loads(row.split(" ", 1)[1])
                receipts[event["case"]] = event
        check(len(receipts) == 4, "exact four local console cases were not observed")
        good = receipts["abrupt-in-new-alt"]
        check(good["child_exit"] != 0 and not good["primary_before_prototype"]
              and good["original_primary_returns"] and good["next_prompt_on_primary"] and not good["old_child_frame_stays"],
              "exact candidate did not restore original scrollback after renderer exit")
        check(receipts["caller-alt-still-active"]["original_alternate_stays"] and
              not receipts["caller-alt-still-active"]["original_primary_returns"],
              "candidate incorrectly left the caller's already-active alternate display")
        check(not receipts["abrupt-no-scrollback"]["original_primary_returns"]
              and receipts["cooperative-control"]["next_prompt_on_primary"],
              "candidate overrode a host without positive evidence or a cooperative renderer")
        print(f"CANDIDATE member={P} git={blob(data)} sha256={files[P]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={entry(rendered)['sha256']}", flush=True)
    print("RESULT=EXACT_CLASSIC_ALT_HANDOFF_CANDIDATE; controlled renderer, not authenticated Google chat", flush=True)


if __name__ == "__main__":
    main()
