"""Windows native proof for an indented Antigravity inline display value."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "tool/antigravity/menu.py"
TEST = "tests/test_antigravity_menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "44ff16f95033aa79d5a98075ec7b3b0391f1710c"
PATCHES = {PRODUCT: ["        if name == \"--settings\" and inline_settings(value):\n            snapshot = display_with_saved_screen(value, saved_screen)\n            normalized[option_index if sep else option_index + 1] = name + \"=\" + snapshot if sep else snapshot\n            continue\n","        if name == \"--settings\":\n            # Indented JSON pasted from PowerShell is still an inline object.\n            # Trim only in this branch; a relative filename is not rewritten.\n            inline = value.strip()\n            if inline_settings(inline):\n                snapshot = display_with_saved_screen(inline, saved_screen)\n                normalized[option_index if sep else option_index + 1] = name + \"=\" + snapshot if sep else snapshot\n                continue\n"], TEST: ["    def test_display_file_is_checked_and_passed_as_a_fixed_snapshot(self):\n","    def test_inline_display_settings_ignore_outer_whitespace_without_trimming_paths(self):\n        form = '{ \"colorScheme\":\"terminal\" }'\n        padded = \" \\t\\r\\n  \" + form + \" \\r\\n\"\n        combined = '{\"colorScheme\":\"terminal\",\"altScreenMode\":\"always\"}'\n        for wanted in (None, \"always\"):\n            expected = combined if wanted else form\n            for argument, vetted in (([\"--settings\", padded], [\"--settings\", expected]),\n                                     ([\"--settings=\" + padded], [\"--settings=\" + expected])):\n                with self.subTest(argument=argument, mode=wanted):\n                    self.assertEqual(menu.check_file_options(argument, self.work, saved_screen=wanted), vetted)\n        for invalid in ('{\"modelProvider\":\"gemini\"}', '{\"showTips\":true,\"showTips\":false}'):\n            with self.assertRaises(menu.PortableError):\n                menu.check_file_options([\"--settings\", \" \\n\" + invalid + \"\\n \"], self.work)\n        lead = \" leading display.json\"\n        (self.work / lead).write_text('{\"showTips\":false}', encoding=\"utf-8\")\n        self.assertEqual(menu.check_file_options([\"--settings\", lead], self.work),\n                         [\"--settings\", '{\"showTips\":false}'])\n\n    def test_display_file_is_checked_and_passed_as_a_fixed_snapshot(self):\n"]}
THEME = '{"colorScheme":"terminal","altScreenMode":"always"}'
PADDED = "  " + THEME + "  "


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def revise(before, path):
    a, b = (s.encode("utf-8") for s in PATCHES[path])
    check(before.count(a) == 1, "candidate source anchor changed: " + path)
    return before.replace(a, b, 1)


def bat(root, win, env, phase, label, args, *, rc):
    cmd = win["CMD"]
    out = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args, "--version"],
                         cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, timeout=78)
    data = out.stdout
    real = b"1.5.29" in data
    saw_switch = b"--settings" in data
    print(f"AGY_PADDED_DISPLAY phase={phase} case={label} rc={out.returncode} native_version={real} "
          f"wrapper_diagnostic={saw_switch}", flush=True)
    check(out.returncode == rc and real == (rc == 0) and (not rc or saw_switch)
          and b"https://accounts.google.com/" not in data,
          "packaged BAT did not distinguish the allowed display JSON or touched sign-in: " + label)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="agy-padded-display-owned-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "owned", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        for key in ("OPENAI_API_KEY","GOOGLE_API_KEY","GEMINI_API_KEY"):
            env.pop(key, None)
        product = root / PRODUCT
        original = product.read_bytes()
        check(blob(original) == OLD, "product baseline changed")
        updated = revise(original, PRODUCT)
        bat(root, win, env, "baseline", "tight-control", ["--settings", THEME], rc=0)
        bat(root, win, env, "baseline", "padded", ["--settings", PADDED], rc=2)
        product.write_bytes(updated)
        bat(root, win, env, "candidate", "padded-separate", ["--settings", PADDED], rc=0)
        bat(root, win, env, "candidate", "padded-attached", ["--settings=" + PADDED], rc=0)
        bat(root, win, env, "candidate", "padded-non-display", ["--settings", '  {"modelProvider":"gemini"}  '], rc=2)
        runtime = root / "tool/python/python.exe"
        suite = revise((REPO / TEST).read_bytes().replace(b"\r\n", b"\n"), TEST)
        (root / TEST).parent.mkdir(exist_ok=True)
        (root / TEST).write_bytes(suite)
        out = subprocess.run([str(runtime), "-I", "-B", "-X", "utf8", str(root / TEST),
            "GoogleMenuTest.test_inline_display_settings_ignore_outer_whitespace_without_trimming_paths",
            "GoogleMenuTest.test_settings_accept_session_appearance_without_reading_or_writing_files"],
            cwd=root, env={**env, "TEMP":str(root / "antigravity/tmp"), "TMP":str(root / "antigravity/tmp")},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
        check(out.returncode == 0 and b"Ran 2 tests" in out.stderr,
              "focused package-Python validation failed: " + out.stderr.decode("utf-8","replace")[-1400:])
        print(f"AGY_PADDED_SETTINGS_PYTHON unit=2/2 source_test_git={blob(suite)}", flush=True)
        check(not list(host.iterdir()) and not list((root / "antigravity/home").rglob("*oauth-token*")),
              "display options accessed real auth or host")
        files[PRODUCT] = item(updated)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"AGY_PADDED_DISPLAY_PRODUCT blob={blob(updated)} sha256={item(updated)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)


if __name__ == "__main__":
    main()
