"""Exercise the real dispatcher with inert PS adapters. No account or runtime initialization."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell.exe" if os.name == "nt" else "pwsh")


@unittest.skipUnless(POWERSHELL, "PowerShell required")
class Dispatcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="AI 入口 ")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.entry = self.dir / "run-ai.ps1"
        shutil.copyfile(ROOT / self.entry.name, self.entry)
        for name in ("codex", "antigravity"):
            (self.dir / f"run-{name}.ps1").write_text(
                "$record = @{provider='" + name + "'; argv=@($args)}\n"
                "[IO.File]::WriteAllText((Join-Path $PSScriptRoot 'seen.json'), "
                "(ConvertTo-Json -InputObject $record -Compress))\n"
                "if ($args.Count -eq 1 -and $args[0] -eq '--antigravity-menu') { exit 80 }; "
                "if ($args.Count) { exit 17 }; exit 80\n", encoding="utf-8-sig")

    def invoke(self, *args, feed="", cwd=None, env=None):
        result = self.dir / "seen.json"
        result.unlink(missing_ok=True)
        proc = subprocess.run([POWERSHELL, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
                               "-File", str(self.entry), *args], input=feed.encode(), capture_output=True,
                              cwd=cwd or self.dir, env=env, timeout=20)
        if proc.returncode not in (0, 17, 80, 130):
            self.fail(proc.stderr.decode(errors="replace"))
        record = json.loads(result.read_text(encoding="utf-8-sig")) if result.exists() else None
        return proc.returncode, record

    def test_google_global_npm_commands_follow_bundled_and_windows_tools(self):
        # Exercise the launcher's actual PATH construction without starting either AI.
        fixture = self.dir / "path.ps1"
        fixture.write_text("""
$ErrorActionPreference = 'Stop'
$repo = $args[0]
. (Join-Path $repo 'tool/automation/portable-automation.ps1')
$Root = $PSScriptRoot
$env:SystemRoot = Join-Path $Root 'test-system'
$system = Join-Path $env:SystemRoot 'System32'
$env:NPM_CONFIG_PREFIX = Join-Path $Root 'antigravity/cache/npm-prefix'
$env:Path = Join-Path $Root 'cache/npm-prefix'
$ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $repo 'run-antigravity.ps1'),[ref]$null,[ref]$null)
$parts = $ast.FindAll({param($node) $node -is [Management.Automation.Language.AssignmentStatementAst] -and
    $node.Left.Extent.Text -in @('$paths','$env:Path')},$true)
if ($parts.Count -ne 2) { throw 'Unexpected PATH construction' }
. ([scriptblock]::Create((($parts | ForEach-Object { $_.Extent.Text }) -join [Environment]::NewLine)))
[IO.File]::WriteAllText((Join-Path $Root 'path.txt'),$env:Path)
""", encoding="utf-8-sig")
        for directory, value, names in (
            ("tool/bin", "bundled", ("fixture-shared",)),
            ("test-system/System32", "system", ("fixture-system",)),
            ("cache/npm-prefix", "codex", ("fixture-google",)),
            ("antigravity/cache/npm-prefix", "google", ("fixture-google", "fixture-shared", "fixture-system")),
        ):
            folder = self.dir / directory
            folder.mkdir(parents=True)
            for name in names:
                if os.name == "nt":
                    (folder / (name + ".cmd")).write_text("@echo " + value + "\n", encoding="ascii")
                else:
                    (folder / name).write_text("#!/bin/sh\necho " + value + "\n", encoding="ascii")
                    (folder / name).chmod(0o700)
        subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(fixture), str(ROOT)], check=True, cwd=self.dir, timeout=15)
        entries = (self.dir / "path.txt").read_text(encoding="utf-8-sig").split(";")
        self.assertNotIn(self.dir / "cache/npm-prefix", list(map(Path, entries)))
        env = {"PATH": os.pathsep.join(entries), "NoDefaultCurrentDirectoryInExePath": "1"}
        if os.name == "nt":
            env.update(SystemRoot=os.environ["SystemRoot"], PATHEXT=".COM;.EXE;.BAT;.CMD")
        for name, expected in (("fixture-google", "google"), ("fixture-shared", "bundled"), ("fixture-system", "system")):
            cmd = [os.environ["ComSpec"], "/d", "/c", name] if os.name == "nt" else [name]
            out = subprocess.check_output(cmd, env=env, cwd=self.dir, timeout=10)
            self.assertEqual(out.strip(), expected.encode())

    def test_selector_and_back(self):
        self.assertEqual(self.invoke(feed="0\n"), (0, None))
        for name, key in (("codex", "1"), ("antigravity", "2")):
            self.assertEqual(self.invoke(feed="9\n" + key + "\n"), (80, dict(provider=name, argv=[])))
            self.assertEqual(self.invoke("--" + name), (0, dict(provider=name, argv=[])))

    def test_google_quick_settings_leave_ordinary_start_and_codex_alone(self):
        for key in ("G", "g"):
            self.assertEqual(self.invoke(feed=key+"\n"),
                             (80, dict(provider="antigravity", argv=["--antigravity-menu"])))
        self.assertEqual(self.invoke("--antigravity", "--antigravity-menu"),
                         (0, dict(provider="antigravity", argv=["--antigravity-menu"])))

    @unittest.skipIf(os.name == "nt", "Windows full-width input is exercised via a real ConPTY, not redirected bytes")
    def test_fullwidth_keys_select_the_same_launcher_in_chinese_ime(self):
        self.assertEqual(self.invoke(feed="０\n"), (0, None))
        for key, name, argv in (("１","codex",[]), ("２","antigravity",[]),
                                ("Ｇ","antigravity",["--antigravity-menu"]),
                                ("ｇ","antigravity",["--antigravity-menu"])):
            with self.subTest(key=key):
                self.assertEqual(self.invoke(feed=key+"\n"), (80, {"provider":name,"argv":argv}))
        self.assertEqual(self.invoke("--antigravity", "版本２"),
                         (17, {"provider":"antigravity","argv":["版本２"]}))

    def test_only_the_first_selector_routes(self):
        for flags, provider in (([], "codex"), (["--codex"], "codex"), (["--antigravity"], "antigravity")):
            args = ["exec", "一 二", "--antigravity", "--codex", "a&b", "x=y"]
            self.assertEqual(self.invoke(*flags, *args), (17, dict(provider=provider, argv=args)))

    def test_user_cancel_returns_to_menu_but_keeps_cli_exit(self):
        for name, key in (("codex", "1"), ("antigravity", "2"), ("antigravity", "G")):
            with self.subTest(name=name, key=key):
                (self.dir / f"run-{name}.ps1").write_text("exit 130\n", encoding="ascii")
                self.assertEqual(self.invoke(feed=key + "\n"), (80, None))
                self.assertEqual(self.invoke("--" + name), (130, None))
        self.assertEqual(self.invoke("--antigravity", "--antigravity-menu"), (130, None))

    def test_codex_explicit_login_keeps_normal_status_and_arguments(self):
        for args in (["login"], ["login", "status"], ["login", "--device-auth"]):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("--codex", *args),
                                 (17, dict(provider="codex", argv=args)))

    def test_session_display_settings_survive_selector_quoting(self):
        # Use a separate value: PowerShell -File can split a named argument
        # at the first colon before the dispatcher gets any control.
        args = ["--settings", '{"colorScheme":"tokyo night","usageIndicators":["context"]}']
        self.assertEqual(self.invoke("--antigravity", *args),
                         (17, dict(provider="antigravity", argv=args)))

    def test_moved_legacy_settings_survive_instruction_install(self):
        old = self.dir / "Codex Portable 舊"
        moved = self.dir / "AI 新版 [2026] O'Neil"
        (old / "tool").mkdir(parents=True)
        for name in ("run-ai.ps1", "run-antigravity.ps1", "run-codex.ps1"):
            shutil.copyfile(self.dir / name, old / name)
        for name in ("env.ps1", "tool/codex-instruct.py"):
            shutil.copyfile(ROOT / name, old / name)
        # Run the real settings loader before the inert Codex adapter.
        adapter = old / "run-codex.ps1"
        adapter.write_text(
            ". (Join-Path $PSScriptRoot 'env.ps1')\n"
            "if ($env:CODEX_AUTH_MODE -cne 'last' -or $env:CODEX_MODEL -cne 'fixture' -or "
            "$env:PORTABLE_TEST_LABEL -cne $env:EXPECTED_LABEL -or "
            "$env:CODEX_INSTALL_DIR -ne $PSScriptRoot -or "
            "$env:CODEX_MODEL_INSTRUCTIONS_FILE -cne $env:EXPECTED_FILE) { throw 'settings mismatch' }\n"
            + adapter.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")
        label = "舊\u2028跨\u2029行\x85文字"
        settings = ("$env:CODEX_AUTH_MODE = 'last'\r\n$env:CODEX_MODEL = 'fixture'\r\n"
                    f"$env:PORTABLE_TEST_LABEL = '{label}'\r\n"
                    "$env:CODEX_MODEL_INSTRUCTIONS_FILE = 'old.md' # keep this\r\n")
        (old / "env.local.ps1").write_bytes(settings.encode())
        (old / "input.md").write_bytes(b"fixture only")
        old.rename(moved)
        old.mkdir()
        sentinel = old / "env.local.ps1"
        sentinel.write_bytes(b"# untouched")
        self.dir, self.entry = moved, moved / "run-ai.ps1"
        env = dict(os.environ, CODEX_INSTALL_DIR=str(old), CODEX_HOME=str(moved / "home"),
                   EXPECTED_LABEL=label, EXPECTED_FILE="old.md")
        codex = (17, dict(provider="codex", argv=["--version"]))
        self.assertEqual(self.invoke("--version", cwd=old, env=env), codex)
        subprocess.run([sys.executable, "-IB", "-X", "utf8", str(moved / "tool/codex-instruct.py"),
                        "-f", "input.md", "-n", "新 O'Neil"], cwd=old, env=env,
                       check=True, capture_output=True, timeout=20)
        env["EXPECTED_FILE"] = "新 O'Neil.md"
        self.assertEqual(self.invoke("--CoDeX", "--version", cwd=old, env=env), codex)
        self.assertEqual(self.invoke("--AnTiGrAvItY", "--version", cwd=old, env=env),
                         (17, dict(provider="antigravity", argv=["--version"])))
        self.assertEqual((moved / "home" / env["EXPECTED_FILE"]).read_bytes(), b"fixture only")
        self.assertEqual((moved / "env.local.ps1").read_bytes(),
                         settings.replace("old.md", "新 O''Neil.md").encode())
        self.assertEqual(list(old.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"# untouched")


if __name__ == "__main__":
    unittest.main()
