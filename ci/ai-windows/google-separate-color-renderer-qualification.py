"""Real Windows portable launch with a synthetic Google renderer argument receiver."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "5104d7d02ae42821e469b7bca48bcc812c6b7efaa85df87ca75582d3ff615d53"
OLD = "a815ea1002a531938e997d7f164826357e517864"
NEW = "6fe417d04a6724d75d3bda0149c2095b42b391b4"
NEW_SHA = "24c9f0e32f9a9be21620dea9cac0fb2dd231eaab2fceb563f8c586ab642d4e4c"
FIXTURE = "102aaaff0c016496c9bf113168d00f76a6c52730"
CONSOLE = "7e939b25f0e9d18561e9d8366f51ecdeeaba50ab"
EDITS = json.loads(r'''[["def check_file_options(args, work, *, check_workspace=None):","def display_with_saved_screen(snapshot, saved_screen):\n    if saved_screen is None:\n        return snapshot\n    settings = json.loads(snapshot)  # This is already a validated display-only object.\n    if \"altScreenMode\" in settings:\n        return snapshot\n    settings[\"altScreenMode\"] = saved_screen\n    return json.dumps(settings, ensure_ascii=True, separators=(\",\", \":\"))\n\n\ndef check_file_options(args, work, *, check_workspace=None, saved_screen=None):"],["        if name == \"--settings\" and inline_settings(value):\n            continue","        if name == \"--settings\" and inline_settings(value):\n            snapshot = display_with_saved_screen(value, saved_screen)\n            normalized[option_index if sep else option_index + 1] = name + \"=\" + snapshot if sep else snapshot\n            continue"],["            snapshot = display_settings_file(path)\n","            snapshot = display_with_saved_screen(display_settings_file(path), saved_screen)\n"],["        args = check_file_options(args, self.work, check_workspace=self.require_workspace)\n        flags, position = flags_and_command(args)","        flags, position = flags_and_command(args)\n        # A prompt value of \"-h\" is not help. Print and redirected commands\n        # never request automatic sign-in or the saved terminal renderer.\n        interactive = position is None and not flags & (HELP_FLAGS | PRINT_FLAGS) and interactive_console()\n        saved_screen = self.prefs.screen if interactive and self.saved else None\n        args = check_file_options(args, self.work, check_workspace=self.require_workspace, saved_screen=saved_screen)"],["        interactive = False\n        if not local and not flags & HELP_FLAGS and not command_help:\n            # A prompt whose value is \"-h\" is not help. Never turn a print task\n            # or a redirected invocation into a blocking sign-in.\n            interactive = position is None and not flags & PRINT_FLAGS and interactive_console()\n            rc = self.authorized(interactive)","        if not local and not flags & HELP_FLAGS and not command_help:\n            rc = self.authorized(interactive)"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identify(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected baseline adapter")
    source = raw.decode("utf-8")
    for before, after in EDITS:
        check(source.count(before) == 1, "display-setting merge anchor changed")
        source = source.replace(before, after, 1)
    data = source.encode("utf-8")
    check(blob(data) == NEW and identify(data)["sha256"] == NEW_SHA, "exact candidate identity mismatch")
    return data


def start(root, env, helpers, case, expected):
    prefs = root / "antigravity/home/menu.json"
    theme = root / "work/theme.fixture.json"
    before = prefs.read_bytes(), theme.read_bytes()
    with helpers["Console"](root, env, columns=110, codepage=950) as terminal:
        try:
            terminal.need(f"FIXTURE_COLOR_OVERRIDE renderer={expected}")
        except AssertionError:
            sample = bytes(terminal.text)
            clues = ("unsafe package", "FIXTURE_FAILURE ", "设置 请", "显示设置", "工作目录",
                     "缺少", "文件", "选择", "renderer=always", "renderer=unset", "run-ai.ps1")
            signs = [label for label in clues if label.encode("utf-8") in sample]
            print("FIXED_CONSOLE_CLUES " + json.dumps(signs, ensure_ascii=True), flush=True)
            raise
        terminal.need("FIXTURE_SESSION model=default proxy=http://127.0.0.1:1080")
        terminal.send("finish")
        terminal.finish()
        check(b"FIXTURE_MANUAL_AUTH_READY" not in terminal.text and
              b"https://accounts.google.com/" not in terminal.text,
              "fixture display options started a real sign-in")
    check(before == (prefs.read_bytes(), theme.read_bytes()), "theme or saved preferences changed without consent")
    print(f"GOOGLE_COLOR {case} theme=terminal renderer={expected} "
          "prefs_and_theme_unchanged=yes parent_cp_restored=yes", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    stage["public_source"]("ci/ai-windows/fixture-agy.cs", FIXTURE)
    stage["public_source"]("ci/ai-windows/public-launchers.py", CONSOLE)
    with tempfile.TemporaryDirectory(prefix="agy-color-renderer-split-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        stock, fixture, host = base / "原始包", base / "显示设置测例", base / "unrelated-host"
        fixture.mkdir()
        host.mkdir()
        archive = base / "public-existing.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, stock)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identify(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = stock / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "stock package/adapter mismatch")
        helpers["fixture"](fixture, host, official=False)
        dest = fixture / PRODUCT
        dest.write_bytes(old)
        profile = fixture / "antigravity/home"
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "synthetic-login.fixture").write_bytes(b"fixture-only state")
        (profile / "synthetic-color-override.fixture").touch()
        (profile / "menu.json").write_bytes(json.dumps({"workspace": ".", "model": "", "effort": "",
                                                      "proxy": "http://127.0.0.1:1080",
                                                      "mode": "", "screen": "always"}).encode("utf-8"))
        # The original and candidate color-only traces are already recorded
        # by the earlier Windows proof. Isolate explicit priority on a fresh
        # workspace instead of repeating those two launch cases.
        data = candidate(old)
        dest.write_bytes(data)
        product.write_bytes(data)
        files[PRODUCT] = identify(data)
        theme = fixture / "work/theme.fixture.json"
        theme.parent.mkdir(parents=True, exist_ok=True)
        theme.write_bytes(b'{"colorScheme":"terminal","altScreenMode":"default"}')
        env = dict(helpers["fixture_environment"](host), AI_PUBLIC_AGY_COLOR_FILE="theme")
        start(fixture, env, helpers, "explicit_renderer", "default")
        check(not list(host.iterdir()) and not helpers["held"](fixture / ".antigravity.instance.lock"),
              "test changed unrelated profile or leaked work lock")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (stock / n).read_bytes())
        (stock / CLEANER).write_bytes(rendered)
        files[CLEANER] = identify(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](stock, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={identify(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={identify(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; Windows BAT/PowerShell/Python + fixture renderer argv, not native repaint", flush=True)


if __name__ == "__main__":
    main()
