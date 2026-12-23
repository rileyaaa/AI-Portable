"""Offline adapter regressions, including synthetic upstream status and URL handling."""
import contextlib
import hashlib
import json
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch


MODULE = Path(__file__).resolve().parents[1] / "tool/antigravity/menu.py"
SPEC = importlib.util.spec_from_file_location("portable_google_menu", MODULE)
menu = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = menu
SPEC.loader.exec_module(menu)


class GoogleMenuTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "antigravity/home"
        self.home.mkdir(parents=True)
        self.logtmp = self.root / "antigravity/tmp" / ("b" * 32)
        self.logtmp.mkdir(parents=True)
        self.log_args = ["--log-file", str(self.logtmp / "agy.log")]
        self.enterContext(patch.dict(os.environ, {"TEMP": str(self.logtmp)}))
        self.work = self.root / "work"
        self.work.mkdir()
        self.session = menu.Session(self.root, self.home, self.work)
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.skill_sync = self.enterContext(patch.object(menu.Session, "prepare_menu_skills", autospec=True))
        self.native_history_probe = self.session.known_empty_history
        self.history_empty = self.enterContext(patch.object(menu.Session, "known_empty_history", return_value=False))

    def test_google_backup_is_an_explicit_settings_action_not_a_login(self):
        with (patch.object(self.session, "backup_action", return_value=0) as backup,
              patch.object(self.session, "native", side_effect=AssertionError("unexpected native process")),
              patch("builtins.input", side_effect=["4", "b", "1", "b", "2", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(backup.call_args_list, [call("export"), call("restore")])
        self.assertIn("data/antigravity/auth/auth-google-antigravity.dat", self.output.getvalue())
        with patch.object(self.session, "backup_action", return_value=0) as direct:
            self.assertEqual(self.session.dispatch(["--antigravity-backup-restore"]), 0)
            direct.assert_called_once_with("restore")
        self.assertFalse(self.session.config.exists())

    def test_google_settings_can_be_saved_while_session_skill_sync_is_unavailable(self):
        self.skill_sync.side_effect = menu.PortableError("skills unavailable [AGY-SKILLS-START]")
        with (patch.object(self.session, "authorized", side_effect=AssertionError("no auth on blocked start")),
              patch.object(self.session, "native", side_effect=AssertionError("no session or catalog")),
              patch("builtins.input", side_effect=["1", "2", "11080", "", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(menu.Preferences.read(self.session.config).proxy, "http://127.0.0.1:11080")
        self.skill_sync.assert_called_once_with(self.session)
        self.assertIn("[AGY-SKILLS-START]", sys.stderr.getvalue())
        reopened = menu.Session(self.root, self.home, self.work)
        self.skill_sync.side_effect = None
        with (patch.object(reopened, "native", side_effect=[0, 0]) as native,
              patch.object(menu, "interactive_console", return_value=True)):
            self.assertEqual(reopened.guided(), 0)
            self.assertEqual(native.call_args_list[0].args[0], ["login", "--status"])
        self.assertEqual(self.skill_sync.call_count, 2)

    def test_interactive_start_twice_only_prompts_for_first_google_login(self):
        self.session.save(menu.Preferences())
        before = self.session.config.read_bytes()
        events = []
        authenticated = False
        fullscreen = ["--sandbox", "--settings", '{"altScreenMode":"always"}']

        def native(args, **kw):
            nonlocal authenticated
            events.append(args)
            if args == ["login", "--status"]:
                self.assertEqual(kw, dict(quiet=True, timeout=menu.STATUS_SECONDS))
                return 0 if authenticated else 1
            if args == ["login", "--no-browser"]:
                authenticated = True
                return 0
            self.assertEqual(args, fullscreen)
            return 0

        with (patch("builtins.input", side_effect=AssertionError("no setup questionnaire")),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(menu.Session, "prepare"),
              patch.object(menu.Session, "native", side_effect=native)):
            for _ in range(2):
                self.assertEqual(menu.Session(self.root, self.home, self.work).guided(), 0)
        self.assertEqual(events, [["login", "--status"], ["login", "--no-browser"],
                                  ["login", "--status"], fullscreen,
                                  ["login", "--status"], fullscreen])
        self.assertEqual(self.session.config.read_bytes(), before)
        self.assertNotIn("[8]", self.output.getvalue())

    def test_google_cancelled_login_requires_an_explicit_choice_after_repeat_enter(self):
        for settings_only in (False, True):
            with self.subTest(advanced=settings_only):
                if not self.session.saved:
                    self.session.save(menu.Preferences())
                self.session.explicit_start = False
                before = self.session.config.read_bytes()
                events = []
                answers = iter(("4", "", "１", "0") if settings_only else ("", "Ｓ", "0"))
                prompts = []

                def native(args, **_):
                    events.append(args)
                    if args == ["login", "--status"]:
                        return 1
                    if args == ["login", "--no-browser"]:
                        return 130
                    raise AssertionError("cancelled login must not start the interactive CLI")

                def answer(prompt):
                    prompts.append((prompt, events.count(["login", "--no-browser"])))
                    return next(answers)

                with (patch("builtins.input", side_effect=answer),
                      patch.object(menu, "interactive_console", return_value=True),
                      patch.object(menu, "hidden_input", contextlib.nullcontext),
                      patch.object(self.session, "prepare"), patch.object(self.session, "native", side_effect=native)):
                    result = self.session.menu() if settings_only else self.session.guided()
                    self.assertEqual(result, menu.BACK)
                self.assertEqual([count for _, count in prompts], [0, 1, 1, 2] if settings_only else [1, 1, 2])
                self.assertIn("1=新会话" if settings_only else "S=重新开始会话", prompts[-2][0])
                self.assertEqual(events.count(["login", "--no-browser"]), 2)
                self.assertEqual(self.session.config.read_bytes(), before)

    def test_migrated_native_gemini_provider_is_overridden_only_for_official_account_invocations(self):
        config = self.home / ".gemini/antigravity-cli/settings.json"
        config.parent.mkdir(parents=True)
        data = b'{"modelProvider":"gemini","colorScheme":"terminal"}\n'
        config.write_bytes(data)
        for args in (["login", "--status"], ["login", "--no-browser"], ["models"], ["logout"]):
            result = self.session.account_args(args)
            self.assertEqual(result, ["--settings", '{"modelProvider":""}', *args])
        for args in (["--version"], ["login", "--help"], ["models", "-h"], ["conversations", "list"]):
            self.assertEqual(self.session.account_args(args), args)
        for flag in ("--settings", "--settings="):
            theme = '{"altScreenMode":"default","colorScheme":"terminal"}'
            args = ["--prompt-interactive", "--settings", "--sandbox"]
            args.extend([flag, theme] if flag == "--settings" else [flag + theme])
            output = self.session.account_args(args)
            self.assertEqual(output[:3], args[:3], "a prompt which looks like an option is still text")
            value = output[-1] if flag == "--settings" else output[-1].partition("=")[2]
            self.assertEqual(json.loads(value), {"altScreenMode": "default", "colorScheme": "terminal",
                                                 "modelProvider": ""})
        with (patch.object(self.session, "prepare"), patch.object(menu, "interactive_console", return_value=True),
              patch.object(menu, "relay_manual_console", return_value=130) as relay):
            self.assertEqual(self.session.native(["login", "--no-browser"]), 130)
            self.assertEqual(relay.call_args.args[0], [str(self.session.exe), "--settings",
                                                     '{"modelProvider":""}', *self.log_args, "login", "--no-browser"])
        with (patch.object(self.session, "prepare"),
              patch.object(menu.subprocess, "run", return_value=SimpleNamespace(returncode=1)) as native):
            self.assertEqual(self.session.available_models(), {})
            self.assertEqual(native.call_args.args[0], [str(self.session.exe), "--settings",
                                                        '{"modelProvider":""}', *self.log_args, "models"])
        self.assertEqual(config.read_bytes(), data)
        for unknown in (b'{broken', b'{"modelProvider":""}', b'{"modelProvider":"unknown"}'):
            config.write_bytes(unknown)
            self.assertEqual(self.session.account_args(["login", "--status"]), ["login", "--status"])
            self.assertEqual(config.read_bytes(), unknown)

    def test_unknown_status_does_not_trigger_browser_logout_or_native_ui(self):
        self.session.save(menu.Preferences())
        with (patch.object(self.session, "native", return_value=3) as call_cli,
              patch("builtins.input", side_effect=["0"])):
            self.assertEqual(self.session.guided(), menu.BACK)
        call_cli.assert_called_once_with(["login", "--status"], quiet=True, timeout=menu.STATUS_SECONDS)

    def test_execution_mode_enter_preserves_selected_mode_until_explicit_reset(self):
        for mode in ("plan", "accept-edits", "auto", ""):
            with self.subTest(mode=mode):
                prefs = menu.Preferences(mode=mode, proxy="http://127.0.0.1:1080", screen="default")
                # Distinct original formatting detects unnecessary writes.
                original = json.dumps(menu.asdict(prefs)).encode()
                self.session.config.write_bytes(original)
                # Model a new G window reading its real saved snapshot, not a
                # different writer changing the file during the current G menu.
                self.session = menu.Session(self.root, self.home, self.work)
                self.session.native = Mock(return_value=0)
                for answer in ("", "0"):
                    with patch("builtins.input", side_effect=["3", answer, "0"]):
                        self.assertEqual(self.session.guided(settings=True), menu.BACK)
                    self.assertEqual(self.session.config.read_bytes(), original)
                    self.assertEqual(self.session.prefs, prefs)
                self.session.native.assert_not_called()
        self.session.save(menu.replace(prefs, mode="plan"))
        with patch("builtins.input", side_effect=["3", "1", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(menu.Preferences.read(self.session.config), prefs)
        self.session.native.assert_not_called()

    def test_google_settings_save_does_not_overwrite_newer_saved_profile(self):
        self.session.save(menu.Preferences())
        older = self.session.prefs
        updated = menu.Preferences(screen="default", mode="plan")
        updated.save(self.session.config)
        recent = self.session.config.read_bytes()
        with self.assertRaisesRegex(menu.PortableError, "AGY-PREFS-CHANGED"):
            self.session.save(menu.replace(older, proxy="http://127.0.0.1:1080"))
        self.assertEqual(self.session.config.read_bytes(), recent)
        self.assertEqual(self.session.prefs, older)
        reopened = menu.Session(self.root, self.home, self.work)
        selected = menu.replace(reopened.prefs, proxy="http://127.0.0.1:1080")
        reopened.save(selected)
        self.assertEqual(menu.Preferences.read(reopened.config), menu.replace(updated, proxy=selected.proxy))

    def test_execution_mode_enter_explicitly_saves_first_run_defaults(self):
        self.assertFalse(self.session.config.exists())
        with patch("builtins.input", side_effect=["3", "", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(menu.Preferences.inspect(self.session.config), (menu.Preferences(), True))

    def test_official_status_exit_one_does_not_mean_every_profile_is_signed_out(self):
        slot = self.home / ".gemini/antigravity-cli/antigravity-oauth-token"
        slot.parent.mkdir(parents=True)
        cases = ((1, None, 1), (1, b"", 1), (1, b"invalid local account file", 2),
                 (27, None, 2), (0, b"synthetic account file", 0))
        for code, data, expected in cases:
            with self.subTest(code=code, expected=expected):
                slot.unlink(missing_ok=True)
                if data is not None:
                    slot.write_bytes(data)
                result = subprocess.CompletedProcess([], code, b"native output is not shared", b"")
                with (patch.object(self.session, "prepare"), patch.object(menu.subprocess, "run", return_value=result) as run,
                      patch.object(self.session, "login", return_value=19) as login,
                      contextlib.redirect_stderr(io.StringIO()) as messages):
                    self.assertEqual(self.session.authorized(True), 19 if expected == 1 else expected)
                    self.assertEqual(login.call_count, int(expected == 1))
                    self.assertEqual(run.call_args.kwargs.get("stdout"), subprocess.DEVNULL)
                    self.assertEqual(run.call_args.kwargs.get("stderr"), subprocess.DEVNULL)
                    self.assertNotIn("native output", messages.getvalue())
                    if expected == 2:
                        self.assertIn("[AGY-AUTH-STATUS]", messages.getvalue())

    def test_google_status_keeps_existing_local_slots_without_reading_them(self):
        slot = self.home / ".gemini/antigravity-cli/antigravity-oauth-token-unified-session"
        slot.parent.mkdir(parents=True)
        data = b"deliberately invalid local state"
        slot.write_bytes(data)
        result = subprocess.CompletedProcess([], 1, b"", b"")
        with (patch.object(self.session, "prepare"), patch.object(menu.subprocess, "run", return_value=result),
              patch.object(self.session, "login", side_effect=AssertionError("do not start authorization")),
              patch.object(Path, "read_bytes", side_effect=AssertionError("do not read credential slots"))):
            self.assertEqual(self.session.authorized(True), 2)
        self.assertEqual(slot.read_bytes(), data)

    def test_google_list_is_live_private_and_follows_selected_proxy(self):
        sample = b"demo-high    Demo (High)\r\ndemo-low    Demo (Low)\r\n"
        with (patch.object(self.session, "prepare"),
              patch.dict(os.environ, {"HTTP_PROXY": "bad", "OPENAI_API_KEY": "not-sent"}),
              patch.object(menu.subprocess, "run", return_value=Mock(returncode=0, stdout=sample)) as run):
            self.session.prefs = menu.Preferences(proxy="http://127.0.0.1:1080")
            groups = self.session.available_models()
            self.assertEqual(groups, {("demo", "Demo"): {"high": "demo-high", "low": "demo-low"}})
            self.assertEqual(run.call_args.args[0], [str(self.session.exe), *self.log_args, "models"])
            opts = run.call_args.kwargs
            self.assertEqual(opts["env"]["HTTP_PROXY"], self.session.prefs.proxy)
            self.assertNotIn("OPENAI_API_KEY", opts["env"])
            self.assertEqual(opts["cwd"], self.work)
            self.assertEqual(opts["stdin"], opts["stderr"])
            self.assertEqual(opts["stderr"], subprocess.DEVNULL)
            self.assertEqual(opts["timeout"], menu.STATUS_SECONDS)
            self.assertFalse(opts.get("shell"))

    def test_select_proxy_model_and_tier_restart_without_manual_input(self):
        listing = menu.model_groups("demo-high   Demo (High)\ndemo-low    Demo (Low)\nsingle    Single\n")
        with (patch.object(self.session, "native", return_value=0),
              patch.object(self.session, "available_models", return_value=listing),
              patch("builtins.input", side_effect=["1", "2", "", "2", "2", "2", "3", "2", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        restored = menu.Session(self.root, self.home, self.work)
        self.assertEqual(restored.prefs, menu.Preferences("demo-high", "", "plan", "http://127.0.0.1:1080"))
        self.assertIn("较快 (low)", self.output.getvalue())
        self.assertNotIn("xhigh", self.output.getvalue())
        with (patch.object(restored, "native", return_value=0) as run,
              patch.object(restored, "available_models", return_value=listing),
              patch("builtins.input", side_effect=AssertionError)):
            self.assertEqual(restored.guided(), 0)
        run.assert_called_with(["--sandbox", "--model", "demo-high", "--mode", "plan"])

    def test_model_choices_never_invent_variants_and_never_send_a_prompt(self):
        listing = menu.model_groups("\x1b[32mdemo-max\x1b[0m    Demo (Max)\nsolo    Single\n"
                                    "router-fast    Router (Fast)\nother-high     Other\n")
        for number, expected in enumerate(("", "demo-max", "solo", "router-fast", "other-high"), 1):
            with (self.subTest(slug=expected), patch("builtins.input", side_effect=[str(number)]),
                  patch.object(self.session, "available_models", return_value=listing)):
                self.assertEqual(self.session.model_choice(), expected)
        self.assertFalse(menu.model_groups("--help Bad\nbad! Bad\nline Text\x1b[2J\nhttps://example.invalid login"))
        self.assertFalse(menu.model_groups("x Title\nx Other\n"))
        self.assertFalse(menu.model_groups("".join(f"x{i} Title\n" for i in range(257))))

    def test_google_extra_label_matches_only_explicit_xhigh_variant(self):
        for label in ("XHigh", "Extra", "Extra High", "Extra-High"):
            with self.subTest(label=label):
                listing = menu.model_groups(
                    f"sample-high    Example Model (High)\n"
                    f"sample-xhigh   Example Model ({label})\n"
                    "another-high Another (Extra)\n"
                    "third-exp   Third (Extra)\n"
                    "fixed   Orchestrator (Extra)\n")
                self.assertEqual(listing[("sample", "Example Model")],
                                 {"high": "sample-high", "xhigh": "sample-xhigh"})
                self.assertEqual(listing[("another-high", "Another (Extra)")], {"": "another-high"})
                self.assertEqual(listing[("third-exp", "Third (Extra)")], {"": "third-exp"})
                self.assertEqual(listing[("fixed", "Orchestrator (Extra)")], {"": "fixed"})
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(self.session, "available_models", return_value=listing),
              patch.object(self.session, "native", return_value=0),
              patch("builtins.input", side_effect=["2", "2", "2", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        saved = menu.Session(self.root, self.home, self.work)
        self.assertEqual((saved.prefs.model, saved.prefs.effort), ("sample-xhigh", ""))
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(saved, "available_models", return_value=listing),
              patch.object(saved, "native", return_value=0) as native):
            self.assertEqual(saved.guided(), 0)
        native.assert_called_with(["--sandbox", "--settings", '{"altScreenMode":"always"}',
                                   "--model", "sample-xhigh"])
        self.assertIn("xhigh", self.output.getvalue())

    def test_open_catalog_and_reselect_group_keeps_saved_model_and_effort(self):
        prefs = menu.Preferences("demo-high", "", "plan", "http://127.0.0.1:1080", screen="default")
        groups = menu.model_groups("demo-low  Demo (Low)\ndemo-high  Demo (High)\nsolo  Another model")
        self.session.native = Mock(return_value=0)
        for keys in (["2", "", "0"], ["2", "2", "", "0"]):
            with self.subTest(keys=keys):
                self.session.save(prefs)
                old = self.session.config.read_bytes()
                with (patch.object(self.session, "available_models", return_value=groups),
                      patch("builtins.input", side_effect=keys)):
                    self.assertEqual(self.session.guided(settings=True), menu.BACK)
                self.assertEqual(self.session.config.read_bytes(), old)
        with (patch.object(self.session, "available_models", return_value=groups),
              patch("builtins.input", side_effect=["2", "2", "1", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(menu.Preferences.read(self.session.config), menu.replace(prefs, model="demo-low"))

    def test_resolve_old_model_and_effort_only_to_an_advertised_variant(self):
        listing = menu.model_groups(
            "demo-low  Demo (Low)\n"
            "demo-high  Demo (High)\n"
            "demo-xhigh  Demo (Extra High)\n"
            "another-high  Another (Default)")
        for model, effort, expected in (
                ("demo", "high", "demo-high"), ("demo", "xhigh", "demo-xhigh"),
                ("demo-high", "", "demo-high"), ("demo-high", "low", ""),
                ("demo", "medium", ""), ("another", "high", ""), ("", "high", "")):
            with self.subTest(model=model, effort=effort):
                self.assertEqual(menu.confirmed_model_slug(menu.Preferences(model, effort), listing), expected)

    def test_model_failure_or_legacy_conflict_never_replays_broken_arguments(self):
        for reply in (Mock(returncode=1, stdout=b"private details"),
                      Mock(returncode=0, stdout=b"invalid\xff"),
                      Mock(returncode=0, stdout=b"x-high  X (High)"),
                      subprocess.TimeoutExpired("models", 20), OSError("not available")):
            with (self.subTest(reply=reply), patch.object(self.session, "prepare"),
                  patch.object(self.session, "native", return_value=0) as run,
                  patch.object(menu.subprocess, "run", side_effect=[reply]),
                  patch("builtins.input", side_effect=AssertionError)):
                self.session.save(menu.Preferences("x-high", "low"))
                self.assertEqual(self.session.guided(), 0)
                run.assert_called_with(["--sandbox"])
        self.assertNotIn("private details", self.output.getvalue())
        self.assertEqual(menu.session_args(["--effort", "high"], menu.Preferences("demo-low")),
                         ["--sandbox", "--effort", "high"])
        self.assertEqual(menu.session_args(["--model=z"], menu.Preferences("demo", "high")),
                         ["--sandbox", "--model=z"])

    def test_catalog_failure_only_clears_saved_model_on_explicit_choice(self):
        prefs = menu.Preferences("demo-high", "high", "plan", "http://127.0.0.1:1080", screen="default")
        self.session.save(prefs)
        before = self.session.config.read_bytes()
        self.session.native = Mock(return_value=0)
        for default in ("", "0"):
            self.session.save(prefs)
            with (self.subTest(read=default),
                  patch.object(self.session, "available_models", return_value={}),
                  patch("builtins.input", side_effect=["2", default, "0"])):
                self.assertEqual(self.session.guided(settings=True), menu.BACK)
                self.assertEqual(self.session.config.read_bytes(), before)
        with (patch.object(self.session, "available_models", return_value={}),
              patch("builtins.input", side_effect=["2", "1", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(menu.Preferences.read(self.session.config), menu.replace(prefs, model="", effort=""))
        self.assertTrue(all(c.args[0] == ["login", "--status"] for c in self.session.native.call_args_list))

    def test_proxy_custom_port_url_cancel_and_disable(self):
        for inputs, expected in ((["2", "65536", "7890"], "http://127.0.0.1:7890"),
                                 (["2", "socks5://127.0.0.1:1080"], "socks5://127.0.0.1:1080"),
                                 (["2", "http://u:p@localhost:90", "localhost:9000"], "http://localhost:9000"),
                                 (["1"], "")):
            with self.subTest(expected=expected), patch("builtins.input", side_effect=inputs):
                self.assertEqual(self.session.proxy_choice(), expected)
        with patch("builtins.input", side_effect=["1", "2", "0", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertFalse(self.session.config.exists())
        self.assertNotIn("u:p@", self.output.getvalue())

    def test_proxy_ime_port_preserves_url_validation_and_cancel_semantics(self):
        prefs = menu.Preferences(proxy="http://127.0.0.1:11880")
        self.session.save(prefs)
        before = self.session.config.read_bytes()
        with patch("builtins.input", side_effect=["1", "2", "０", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(self.session.config.read_bytes(), before)
        with patch("builtins.input", side_effect=["1", "2", "６５５３６",
                                                  "http://localhost:１０８０", "１２3４５", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        updated = menu.Preferences.read(self.session.config)
        self.assertEqual(updated, menu.replace(prefs, proxy="http://127.0.0.1:12345"))

    def test_failed_tui_returns_to_settings_without_restarting_or_forgetting_login(self):
        self.session.save(menu.Preferences())
        with (patch.object(self.session, "native", side_effect=[0, 3]) as run,
              patch("builtins.input", side_effect=["0"])):
            self.assertEqual(self.session.guided(), menu.BACK)
        self.assertEqual(run.call_count, 2)
        self.assertIn("Google 设置", self.output.getvalue())

    def test_invalid_preferences_are_distinct_from_unsafe_paths(self):
        for contents in (b"{", b'{"effort": "wrong"}', b'{"model": 3}'):
            self.session.config.write_bytes(contents)
            with self.assertRaises(menu.InvalidPreferences):
                menu.Session(self.root, self.home, self.work)
            temp = menu.Session(self.root, self.home, self.work, recover=True)
            with patch("builtins.input", side_effect=["0"]):
                self.assertEqual(temp.guided(settings=True), menu.BACK)
            self.assertEqual(self.session.config.read_bytes(), contents)
            with patch("builtins.input", side_effect=["d", "0"]):
                self.assertEqual(temp.guided(settings=True), menu.BACK)
            self.assertEqual(menu.Preferences.inspect(self.session.config), (menu.Preferences(), True))
        self.session.config.unlink()
        self.session.config.mkdir()
        with self.assertRaises(menu.PortableError) as error:
            menu.Session(self.root, self.home, self.work)
        self.assertNotIsInstance(error.exception, menu.InvalidPreferences)

    def test_corrupt_preferences_do_not_block_read_only_version_or_help(self):
        data = b'{"screen":broken}'
        self.session.config.write_bytes(data)
        # Windows runner temp may be represented by a DOS short name even
        # though the running script resolves its path to the long spelling.
        env = {"ANTIGRAVITY_PORTABLE_ROOT": str(self.root.resolve()), "HOME": str(self.home.resolve()),
               "ANTIGRAVITY_PORTABLE_WORK": str(self.work.resolve())}
        host = Mock(wraps=menu.os, name="isolated OS")
        host.name = "nt"
        host.environ = env
        with (patch.object(menu, "__file__", str(self.root / "tool/antigravity/menu.py")),
              patch.object(menu, "os", host),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(menu.Session, "native", side_effect=[0, 0, 0, 0]) as native,
              patch.object(menu.Session, "check", return_value=2) as check):
            for flag in ("--version", "--help", "-v", "-h"):
                self.assertEqual(menu.main([flag]), 0)
            self.assertEqual(menu.main(["--antigravity-check"]), 2)
            check.assert_called_once_with(settings_available=False)
            for argv in (["login", "--no-browser"], ["login", "--status"], ["logout"],
                         ["--continue"], ["--version", "--continue"]):
                with self.subTest(argv=argv), self.assertRaises(menu.InvalidPreferences):
                    menu.main(argv)
            self.assertEqual(menu.main([]), menu.BACK)
            self.assertEqual([c.args[0] for c in native.call_args_list],
                             [["--version"], ["--help"], ["-v"], ["-h"]])
        self.assertEqual(self.session.config.read_bytes(), data)

    def test_unreadable_saved_profile_allows_version_but_not_account_or_menu_action(self):
        data = json.dumps(menu.asdict(menu.Preferences(mode="plan", proxy="http://127.0.0.1:1080"))).encode()
        self.session.config.write_bytes(data)
        root = self.root.resolve()
        private = root / "antigravity/home"
        selected = private / "menu.json"
        original_open = Path.open

        def blocked_read(path, *args, **kwargs):
            if path == selected:
                return contextlib.nullcontext(Mock(read=Mock(side_effect=PermissionError(13, "busy"))))
            return original_open(path, *args, **kwargs)

        host = Mock(wraps=menu.os, name="isolated OS")
        host.name = "nt"
        host.environ = {"ANTIGRAVITY_PORTABLE_ROOT": str(root), "HOME": str(private),
                        "ANTIGRAVITY_PORTABLE_WORK": str(root / "work")}
        with (patch.object(menu, "__file__", str(root / "tool/antigravity/menu.py")),
              patch.object(menu, "os", host),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(Path, "open", blocked_read),
              patch.object(menu.Session, "native", return_value=0) as native,
              patch.object(menu.Session, "check", return_value=2) as check,
              patch("builtins.input", side_effect=AssertionError("locked settings entered the wizard"))):
            self.assertEqual(menu.main(["--version"]), 0)
            self.assertEqual(menu.main(["--antigravity-check"]), 2)
            check.assert_called_once_with(settings_available=False)
            self.assertEqual(menu.main([]), menu.BACK)
            self.assertEqual(menu.main(["--antigravity-menu"]), menu.BACK)
            with self.assertRaisesRegex(menu.PortableError, "AGY-PREFS-IO"):
                menu.main(["login", "--status"])
            native.assert_called_once_with(["--version"])
        self.assertEqual(self.session.config.read_bytes(), data)
        self.assertTrue(menu.Session(self.root, self.home, self.work).saved)

    def test_open_settings_retry_after_read_lock_uses_the_same_saved_preferences(self):
        prefs = menu.Preferences(mode="plan", proxy="http://127.0.0.1:1080")
        self.session.save(prefs)
        original_open = Path.open

        def blocked_read(path, *args, **kwargs):
            if path == self.session.config:
                raise PermissionError(13, "busy")
            return original_open(path, *args, **kwargs)

        with patch.object(self.session, "native", return_value=0) as native:
            with patch.object(Path, "open", blocked_read):
                self.assertIsNone(self.session.start([]))
                native.assert_not_called()
                self.assertTrue(self.session.saved)
            self.assertEqual(self.session.start([]), 0)
            self.assertEqual([item.args[0] for item in native.call_args_list],
                             [["login", "--status"], ["--sandbox", "--mode", "plan"]])
        self.assertEqual(menu.Preferences.read(self.session.config), prefs)

    def test_cold_partial_or_cancelled_setup_blocks_start_before_auth(self):
        self.session.native = Mock(side_effect=AssertionError("must not check the account or open the main program"))
        self.assertEqual(self.session.guided(), menu.BACK)
        with patch("builtins.input", side_effect=["", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertFalse(self.session.config.exists())
        self.session.config.write_text('{"proxy":"http://127.0.0.1:1080"}')
        saved = menu.Session(self.root, self.home, self.work)
        with patch.object(saved, "native", side_effect=AssertionError("partial file must not start")):
            self.assertEqual(saved.guided(), menu.BACK)
        self.assertFalse(saved.saved)
        self.assertEqual(saved.prefs.proxy, "http://127.0.0.1:1080")

    def test_g_d_saves_complete_defaults_without_touching_google_auth(self):
        token = self.home / "synthetic-auth.fixture"
        token.write_bytes(b"simulated user state")
        with patch("builtins.input", side_effect=["d", "0"]), patch.object(self.session, "native", side_effect=AssertionError):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        new = menu.Session(self.root, self.home, self.work)
        self.assertTrue(new.saved)
        self.assertEqual(new.prefs, menu.Preferences())
        self.assertEqual(token.read_bytes(), b"simulated user state")

    def test_g_can_reset_only_model_and_effort_without_authorizing(self):
        prefs = menu.Preferences(model="saved-model", effort="high", mode="plan",
                                 proxy="http://127.0.0.1:11180", screen="default")
        self.session.save(prefs)
        with (patch("builtins.input", side_effect=["Ｍ", "0"]),
              patch.object(self.session, "authorized") as auth,
              patch.object(self.session, "available_models") as models,
              patch.object(self.session, "prepare") as core):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        auth.assert_not_called()
        models.assert_not_called()
        core.assert_not_called()
        self.assertEqual(menu.Preferences.read(self.session.config),
                         menu.replace(prefs, model="", effort=""))
        self.assertEqual(self.output.getvalue().count("[M]"), 1)

    def test_g_save_defaults_after_setting_proxy_does_not_disable_it(self):
        with (patch("builtins.input", side_effect=["1", "2", "", "d", "0"]),
              patch.object(self.session, "native", side_effect=AssertionError("prefs must not require auth"))):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        restored = menu.Session(self.root, self.home, self.work)
        self.assertTrue(restored.saved)
        self.assertEqual(restored.prefs, menu.Preferences(proxy="http://127.0.0.1:1080"))
        self.assertNotIn("授权码", self.output.getvalue())

    def test_cold_g_catalog_can_cancel_then_save_default_without_auth(self):
        with (patch("builtins.input", side_effect=["2", "d", "0"]),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(self.session, "status", return_value=1),
              patch.object(self.session, "login", return_value=130) as login,
              patch.object(self.session, "available_models") as catalog):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        login.assert_called_once_with()
        catalog.assert_not_called()
        self.assertTrue(menu.Session(self.root, self.home, self.work).saved)

    def test_google_failed_manual_login_needs_fresh_choice_but_allows_r_retry(self):
        self.session.save(menu.Preferences())
        before = self.session.config.read_bytes()
        prompts, events = [], []
        answers = iter(("", "", "Ｓ", "r", "", "0"))

        def native(args, **_):
            events.append(args)
            if args == ["login", "--status"]:
                return 1
            if args == ["login", "--no-browser"]:
                return 7
            raise AssertionError("failed sign-in must never start the interactive CLI")

        def answer(prompt):
            prompts.append((prompt, events.count(["login", "--no-browser"])))
            return next(answers)

        with (patch("builtins.input", side_effect=answer),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(self.session, "prepare"), patch.object(self.session, "native", side_effect=native)):
            self.assertEqual(self.session.guided(), menu.BACK)
        self.assertEqual([count for _, count in prompts], [1, 1, 1, 2, 3, 3])
        self.assertIn("重新获取授权网址", prompts[0][0])
        self.assertIn("S=重新开始会话", prompts[1][0])
        self.assertIn("重新获取授权网址", prompts[3][0])
        self.assertEqual(self.session.config.read_bytes(), before)

    def test_login_completion_without_verified_state_never_reopens_oauth(self):
        for status in (1, 2, 19):
            with (self.subTest(status=status),
                  patch.object(menu, "interactive_console", return_value=True),
                  patch.object(menu, "hidden_input", contextlib.nullcontext),
                  patch.object(self.session, "prepare"),
                  patch.object(self.session, "native", side_effect=[0, status]) as native,
                  patch("builtins.input", side_effect=AssertionError("no automatic login retry")),
                  contextlib.redirect_stderr(io.StringIO()) as errors):
                self.session.explicit_start = False
                self.assertEqual(self.session.login(), 2)
                self.assertTrue(self.session.explicit_start)
                self.assertIn("[AGY-AUTH-STATE]", errors.getvalue())
                self.assertIn("不回显字符", errors.getvalue())
                self.assertEqual([c.args[0] for c in native.call_args_list], [
                    ["login", "--no-browser"], ["login", "--status"]])

    def test_native_login_cancellation_is_distinct_from_failure(self):
        for code, result, label in ((0xC000013A, 130, "CANCEL"), (7, 1, "EXIT")):
            with (self.subTest(code=code), patch.object(menu, "interactive_console", return_value=True),
                  patch.object(menu, "hidden_input", contextlib.nullcontext), patch.object(self.session, "prepare"),
                  patch.object(self.session, "native", return_value=code) as native,
                  patch("builtins.input", return_value="") as retry,
                  contextlib.redirect_stderr(io.StringIO()) as errors):
                self.assertEqual(self.session.login(), result)
                self.assertIn("[AGY-AUTH-" + label + "]", errors.getvalue())
                self.assertEqual(retry.call_count, 0 if result == 130 else 1)
                native.assert_called_once_with(["login", "--no-browser"], timeout=menu.LOGIN_SECONDS)

    def test_plain_manual_relay_keeps_utf8_and_exit_code(self):
        target = io.StringIO()
        source = ("import os, sys, time; "
                  "assert os.environ['TERM']=='dumb' and os.environ['NO_COLOR']=='1'; "
                  "text=bytes.fromhex('e4b8ad'); os.write(1,text[:2]); time.sleep(.06); "
                  "os.write(1,text[2:]+b'\\r'); time.sleep(.06); "
                  "os.write(2,b'\\nfixed signed-out prompt'); sys.exit(7)")
        rc = menu.relay_manual_console([sys.executable, "-I", "-c", source],
                                       cwd=self.work, env=dict(os.environ), timeout=5, stream=target)
        self.assertEqual(rc, 7)
        self.assertEqual(target.getvalue(), "中\nfixed signed-out prompt")
        self.assertEqual(list(self.work.iterdir()), [])

    def test_plain_manual_relay_aborts_when_the_prompt_cannot_be_displayed(self):
        class ClosedDisplay(io.StringIO):
            def write(self, text):
                raise BrokenPipeError("test output closed")

        source = "import time; print('test-only prompt', flush=True); time.sleep(16)"
        with self.assertRaisesRegex(menu.PortableError, r"\[AGY-AUTH-DISPLAY\]"):
            menu.relay_manual_console([sys.executable, "-I", "-c", source],
                                      cwd=self.work, env=dict(os.environ), timeout=4, stream=ClosedDisplay())

    def test_plain_manual_relay_has_same_cancel_deadline(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            menu.relay_manual_console([sys.executable, "-I", "-c", "import time; time.sleep(16)"],
                                      cwd=self.work, env=dict(os.environ), timeout=.13, stream=io.StringIO())

    def test_pref_change_during_auth_cannot_launch_with_stale_config(self):
        self.session.save(menu.Preferences())
        def auth(_):
            self.session.config.write_text("{}")
            return 0
        with (patch.object(self.session, "authorized", side_effect=auth),
              patch.object(self.session, "native", side_effect=AssertionError("using stale config")),
              patch("builtins.input", side_effect=["0"])):
            self.assertEqual(self.session.guided(), menu.BACK)

    def test_unicode_vt_and_console_modes_restore_after_ctrl_c(self):
        kernel = Mock()
        kernel.GetConsoleCP.return_value = 936
        kernel.GetConsoleOutputCP.return_value = 950
        def get_mode(handle, ptr):
            ptr._obj.value = {"in": 7, "out": 2, "err": 3}[handle]
            return True
        kernel.GetConsoleMode.side_effect = get_mode
        with self.assertRaises(KeyboardInterrupt):
            with menu.console_modes(kernel, ["in", "out", "err"]):
                kernel.SetConsoleCP.assert_called_once_with(65001)
                kernel.SetConsoleOutputCP.assert_called_once_with(65001)
                self.assertEqual(kernel.SetConsoleMode.call_args_list, [call("out", 7), call("err", 7)])
                raise KeyboardInterrupt
        kernel.SetConsoleCP.assert_called_with(936)
        kernel.SetConsoleOutputCP.assert_called_with(950)
        self.assertEqual(kernel.SetConsoleMode.call_args_list[-3:], [call("err", 3), call("out", 2), call("in", 7)])


    def test_console_restores_captured_cursor_before_prompt_or_skips_an_unsupported_console(self):
        for supported in (True, False):
            kernel = Mock()
            kernel.GetConsoleCP.return_value = 936
            kernel.GetConsoleOutputCP.return_value = 950
            observed = []
            def current_cursor(handle, target):
                self.assertEqual(handle, "out")
                target._obj.size = 47
                target._obj.visible = 0
                return supported
            def restore_cursor(handle, target):
                observed.append((handle, target._obj.size, target._obj.visible))
            kernel.GetConsoleCursorInfo.side_effect = current_cursor
            kernel.SetConsoleCursorInfo.side_effect = restore_cursor
            with menu.console_modes(kernel, ("in", "out", "err")):
                self.assertFalse(observed)
            self.assertEqual(observed, [("out", 47, 0)] if supported else [])

    def test_interactive_error_restores_console_before_reprompt(self):
        self.session.save(menu.Preferences())
        state = {"codepage": 65001, "echo": True}
        good = dict(state)
        events = []

        @contextlib.contextmanager
        def track_console():
            snapshot = dict(state)
            events.append("begin")
            try:
                yield
            finally:
                state.update(snapshot)
                events.append("restore")

        def run_child(argv, **kwargs):
            if argv[1:] == ["login", "--status"]:
                self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
                return subprocess.CompletedProcess(argv, 0)
            events.append("spawn")
            state.update(codepage=437, echo=False)
            return subprocess.CompletedProcess(argv, 37)

        def answer(*_args):
            self.assertEqual(state, good, "the native display left a raw console at the next menu prompt")
            return "0"

        with (patch.object(self.session, "prepare"),
              patch.object(menu, "isolated_log_args", side_effect=lambda argv, private, env: argv),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(menu, "portable_console", track_console),
              patch.object(menu.subprocess, "run", side_effect=run_child),
              patch("builtins.input", side_effect=answer)):
            self.assertEqual(self.session.guided(), menu.BACK)
        self.assertEqual(events, ["begin", "spawn", "restore"])

    def test_failed_interactive_renderer_only_attempts_vt_leave_with_caller_scrollback(self):
        for interactive, terminal, rc, expected in (
                (True, (90, 9001, 90, 26), 37, [call(), call(leave_window_sized=True)]),
                (True, (90, 9001, 90, 26), 0, [call()]),
                (True, (90, 26, 90, 26), 37, [call()]),
                (True, None, 37, [call()]),
                (False, (90, 9001, 90, 26), 37, [])):
            with (self.subTest(interactive=interactive, terminal=terminal, rc=rc),
                  patch.object(self.session, "prepare"),
                  patch.object(menu, "isolated_log_args", side_effect=lambda argv, private, env: argv),
                  patch.object(menu, "interactive_console", return_value=interactive),
                  patch.object(menu, "portable_console", contextlib.nullcontext),
                  patch.object(menu, "classic_console_buffer", return_value=terminal) as probe,
                  patch.object(menu.subprocess, "run", return_value=subprocess.CompletedProcess([], rc))):
                self.assertEqual(self.session.native(["--sandbox"]), rc)
                self.assertEqual(probe.call_args_list, expected)

    def test_redirected_native_and_short_commands_do_not_enter_interactive_console_scope(self):
        with (patch.object(self.session, "prepare"),
              patch.object(menu, "isolated_log_args", side_effect=lambda argv, private, env: argv),
              patch.object(menu, "interactive_console", return_value=False) as interactive,
              patch.object(menu, "portable_console", side_effect=AssertionError("unexpected terminal scope")),
              patch.object(menu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0))):
            self.assertEqual(self.session.native(["--sandbox"]), 0)
            interactive.return_value = True
            self.assertEqual(self.session.native(["--sandbox", "--print", "text"]), 0)
            self.assertEqual(self.session.native(["--version"]), 0)
            self.assertEqual(self.session.native(["login", "--status"], quiet=True), 0)

    def test_google_16_managed_session_cannot_start_shared_server_or_hub(self):
        with patch.object(self.session, "authorized", side_effect=AssertionError("must not sign in")):
            for argv in (["server", "start"], ["--server"], ["--hub"], ["--hub-port=4400"]):
                with self.subTest(argv=argv), self.assertRaisesRegex(menu.PortableError, "AGY-STANDALONE"):
                    self.session.dispatch(argv)
        with (patch.object(self.session, "prepare"),
              patch.object(menu, "isolated_log_args", side_effect=lambda argv, private, env: argv),
              patch.object(menu, "interactive_console", return_value=False),
              patch.object(menu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run):
            self.assertEqual(self.session.native(["--print", "--server"]), 0)
            self.assertEqual(run.call_args.args[0], [str(self.session.exe), "--no-server", "--print", "--server"])
            self.assertEqual(self.session.native(["login", "--status"], quiet=True), 0)
            self.assertEqual(run.call_args.args[0], [str(self.session.exe), "login", "--status"])
            with self.assertRaisesRegex(menu.PortableError, "AGY-STANDALONE"):
                self.session.native(["--no-server=false", "--print", "synthetic"])

    def test_cold_menu_and_navigation_do_not_download(self):
        with patch.object(self.session, "prepare", side_effect=AssertionError), patch("builtins.input", return_value="0"):
            self.assertEqual(self.session.menu(), 80)
        with patch("builtins.input", return_value="q"):
            self.assertEqual(self.session.menu(), 0)
        self.assertIn("Google Antigravity CLI", self.output.getvalue())

    def test_restore_and_continue_use_same_profile(self):
        self.session.save(menu.Preferences())
        self.session.native = Mock(side_effect=[0, 9])
        with patch("builtins.input", return_value="2"):
            self.assertEqual(self.session.menu(), 9)
        self.assertEqual(self.session.native.call_args_list,
                         [call(["login", "--status"], quiet=True, timeout=menu.STATUS_SECONDS),
                          call(["--sandbox", "--continue"])])
        self.assertEqual(self.session.environment()["GEMINI_HOME"], str(self.home / ".gemini"))

    def test_empty_history_menu_does_not_ask_for_an_id_or_authorize(self):
        with (patch.object(self.session, "known_empty_history", wraps=self.native_history_probe),
              patch.object(self.session, "prepare"),
              patch.object(menu.subprocess, "run",
                           return_value=Mock(returncode=0, stdout=b"No saved conversations found.\r\n", stderr=b"")) as run,
              patch.object(self.session, "native") as native,
              patch.object(self.session, "authorized") as auth,
              patch("builtins.input", side_effect=["3", "0"]) as prompts):
            self.assertEqual(self.session.menu(), menu.BACK)
            self.assertNotIn("会话 ID", "".join(c.args[0] for c in prompts.call_args_list))
            native.assert_not_called()
            auth.assert_not_called()
            self.skill_sync.assert_not_called()
            self.assertEqual(run.call_args.args[0][-4:], ["conversations", "list", "--limit", "1"])
            self.assertIn("[AGY-HISTORY-EMPTY]", sys.stderr.getvalue())

    def test_history_passes_one_selected_id(self):
        self.session.save(menu.Preferences())
        self.session.native = Mock(side_effect=[0, 0, 0])
        with patch("builtins.input", side_effect=["3", "id A"]):
            self.assertEqual(self.session.menu(), 0)
        self.assertEqual(self.session.native.call_args_list[0], call(["conversations", "list"]))
        self.assertEqual(self.session.native.call_args_list[-1], call(["--sandbox", "--conversation", "id A"]))

    def test_sensitive_auth_actions_are_not_logged_or_forwarded(self):
        self.session.native = Mock(return_value=5)
        with patch.object(self.session, "login", return_value=43) as login:
            self.assertEqual(self.session.dispatch(["login"]), 43)
            self.assertEqual(self.session.dispatch(["login", "--no-browser"]), 43)
            self.assertEqual(login.call_count, 2)
        for args in (["--antigravity-auth", "api"], ["login", "--browser"], ["login", "--log-file", "x"],
                     ["--model", "g", "login"], ["update"], ["--sandbox", "install"]):
            with self.subTest(args=args), self.assertRaises(menu.PortableError):
                self.session.dispatch(args)
        self.session.native.assert_not_called()

    def test_commands_values_do_not_enter_menu_or_request_a_login(self):
        self.session.native = Mock(return_value=7)
        for argv in (["--help"], ["--version"], ["help", "login"], ["conversations", "list"], ["login", "-h"]):
            self.assertEqual(self.session.dispatch(argv), 7)
            self.session.native.assert_called_with(argv)
        prefs = menu.Preferences(model="default", effort="medium", mode="plan")
        self.session.prefs = prefs
        argv = ["-p", "login", "--model", "other", "--effort=low", "--output-format", "json"]
        self.session.native.side_effect = [0, 17]
        self.assertEqual(self.session.dispatch(argv), 17)
        self.session.native.assert_called_with(["--sandbox", "--mode", "plan", *argv])

    def test_noninteractive_signed_out_and_unknown_fail_closed(self):
        self.session.native = Mock()
        with patch.object(menu, "interactive_console", return_value=False):
            self.assertEqual(self.session.dispatch(["login"]), 2)
            self.session.native.assert_not_called()
        for reply, expected in [(1, 1), (42, 2), (subprocess.TimeoutExpired("agy", 1), 2)]:
            self.session.native.side_effect = [reply]
            self.assertEqual(self.session.dispatch(["-p", "prompt"]), expected)
            self.session.native.assert_called_with(["login", "--status"], quiet=True, timeout=menu.STATUS_SECONDS)

    def test_missing_start_value_stops_before_any_sign_in(self):
        for flag in ("--conversation", "--model", "--effort", "--mode"):
            with (self.subTest(flag=flag),
                  patch.object(menu, "interactive_console", return_value=True),
                  patch.object(self.session, "authorized") as auth,
                  patch.object(self.session, "native") as native):
                with self.assertRaisesRegex(menu.PortableError, r"\[AGY-OPTION-VALUE\]"):
                    self.session.dispatch([flag])
                auth.assert_not_called()
                native.assert_not_called()
        self.assertEqual(menu.check_file_options(["--prompt-interactive", "--model"], self.work),
                         ["--prompt-interactive", "--model"])
        self.assertEqual(menu.check_file_options(["--mode=plan", "--effort", "high"], self.work),
                         ["--mode=plan", "--effort", "high"])

    def test_explicit_resume_requires_an_id_without_misattributing_prompt_text(self):
        invalid = (["--conversation="], ["--conversation= \t"], ["--conversation", ""],
                   ["--conversation", "-c"], ["--conversation", "--continue"])
        for argv in invalid:
            with (self.subTest(argv=argv),
                  patch.object(menu, "interactive_console", return_value=True),
                  patch.object(self.session, "authorized") as auth,
                  patch.object(self.session, "native") as native):
                with self.assertRaisesRegex(menu.PortableError, r"\[AGY-OPTION-VALUE\]"):
                    self.session.dispatch(argv)
                auth.assert_not_called()
                native.assert_not_called()
        for forms, expected in ((["--conversation= opaque-id "], ["--conversation=opaque-id"]),
                                (["--conversation", " opaque-id "], ["--conversation", "opaque-id"]),
                                (["--print", "--conversation="], ["--print", "--conversation="])):
            self.assertEqual(menu.check_file_options(forms, self.work), expected)

    def test_history_menu_cannot_authorize_after_a_flag_is_entered_as_an_id(self):
        self.session.save(menu.Preferences())
        with (patch.object(self.session, "authorized") as auth,
              patch.object(self.session, "native") as native,
              self.assertRaisesRegex(menu.PortableError, r"\[AGY-OPTION-VALUE\]")):
            self.session.start(["--conversation", "-c"])
        auth.assert_not_called()
        native.assert_not_called()

    def test_google_project_is_a_name_not_the_local_working_directory(self):
        self.session.native = Mock(side_effect=[0, 11, 0, 12])
        for expected, argv in enumerate((["--project", "项目 A"], ["--project=team-42"]), 11):
            self.assertEqual(self.session.dispatch(argv), expected)
            self.session.native.assert_called_with(["--sandbox", *argv])
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertEqual(self.session.work, self.work)
        for argv in (["--project"], ["--project="], ["--project", "  "], ["--project", "C:/other"]):
            with self.subTest(argv=argv), self.assertRaises(menu.PortableError):
                menu.check_file_options(argv, self.work)

    def test_alternate_screen_is_scoped_to_interactive_launch(self):
        prefs = menu.Preferences()
        for args in (["--settings", '{"altScreenMode":"default"}'], ["--settings=presentation.json"],
                     ["-p", "synthetic"], ["--version"], ["login", "--status"]):
            with self.subTest(args=args):
                self.assertEqual(menu.session_args(args, prefs, interactive_display=True), menu.session_args(args, prefs))
        self.assertEqual(menu.session_args([], prefs), ["--sandbox"])
        self.assertEqual(menu.session_args([], prefs, interactive_display=True),
                         ["--sandbox", "--settings", '{"altScreenMode":"always"}'])

    def test_legacy_ready_profile_keeps_current_screen_behavior(self):
        original = b'{"model":"","effort":"","mode":"","proxy":"","workspace":"."}'
        self.session.config.write_bytes(original)
        session = menu.Session(self.root, self.home, self.work)
        self.assertTrue(session.saved)
        self.assertEqual(session.prefs.screen, "always")
        self.assertEqual(session.config.read_bytes(), original)

    def test_renderer_choice_is_reversible_without_touching_native_state(self):
        original = menu.Preferences("demo-high", "", "plan", "http://127.0.0.1:1080")
        self.session.save(original)
        official = self.home / ".gemini/antigravity-cli/settings.json"
        official.parent.mkdir(parents=True)
        content = b'{"colorScheme":"dark"}'
        official.write_bytes(content)
        for choice, screen in (("2", "default"), ("1", "always")):
            with (patch.object(self.session, "native", side_effect=AssertionError("do not start or sign in")),
                  patch("builtins.input", side_effect=["4", "t", "0", "t", choice, "0"])):
                self.assertEqual(self.session.guided(settings=True), menu.BACK)
            reopened = menu.Session(self.root, self.home, self.work)
            self.assertEqual(reopened.prefs, menu.replace(original, screen=screen))
            with (patch.object(menu, "interactive_console", return_value=True),
                  patch.object(reopened, "native", side_effect=[0, 0]) as run,
                  patch.object(reopened, "available_models", return_value=menu.model_groups("demo-high  Demo (High)"))):
                self.assertEqual(reopened.start([]), 0)
                self.assertEqual(run.call_args.args[0], ["--sandbox", "--settings",
                    '{"altScreenMode":"' + screen + '"}', "--model", "demo-high", "--mode", "plan"])
                self.assertEqual(run.call_args_list[0].args[0], ["login", "--status"])
        with (patch.object(self.session, "native", side_effect=AssertionError),
              patch("builtins.input", side_effect=["4", "t", "2", "0"])):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        with patch("builtins.input", side_effect=["d","0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        self.assertEqual(self.session.prefs.screen, "default")
        self.assertEqual(self.session.prefs.proxy, original.proxy)
        self.assertEqual(official.read_bytes(), content)

    def test_usage_menu_persists_without_auth_or_server(self):
        self.session.save(menu.Preferences(mode="plan"))
        self.assertNotIn("display", json.loads((self.home / "menu.json").read_bytes()))
        with patch.object(self.session, "native", side_effect=AssertionError), patch(
                "builtins.input", side_effect=["4", "u", "0", "u", "4", "0"]):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        session = menu.Session(self.root, self.home, self.work)
        self.assertTrue(session.saved)
        self.assertEqual(session.prefs.display, "quiet")
        self.assertEqual(session.prefs.mode, "plan")
        self.assertEqual(menu.session_args(["--print", "task"], session.prefs, interactive_display=True),
                         ["--sandbox", "--mode", "plan", "--print", "task"])
        with self.assertRaises(menu.PortableError):
            menu.Preferences(display="untrusted").validate()

    def test_indicators_do_not_override_explicit_values_or_enter_print_mode(self):
        for mode, expected in (("all", ["context", "quota", "reset"]), ("context", ["context"]),
                               ("off", []), ("quiet", ["context", "quota", "reset"])):
            prefs = menu.Preferences(display=mode)
            args = menu.session_args([], prefs, interactive_display=True)
            values = json.loads(args[2])
            self.assertEqual(values["usageIndicators"], expected)
            self.assertEqual(values["altScreenMode"], "always")
            self.assertEqual(menu.session_args([], prefs), ["--sandbox"])
        explicit = '{"usageIndicators":[],"verbosity":"high"}'
        args = menu.check_file_options(["--settings", explicit], self.work, saved_screen="always", display="quiet")
        settings = json.loads(args[1])
        self.assertEqual(settings, dict(usageIndicators=[], verbosity="high", runningLightSpeed="off",
                                        altScreenMode="always", showTips=False))
        self.assertEqual(menu.display_with_saved_screen(explicit, None, "quiet"), explicit)

    def test_settings_accept_session_appearance_without_reading_or_writing_files(self):
        # CLI 1.5.29 accepts both an inline settings object and a file name.
        for value in ('{"colorScheme":"tokyo night"}', '{"showTips":true,"usageIndicators":["context"]}',
                      '{"runningLightSpeed":"off"}', '{"verbosity":"low","showFeedbackSurvey":false}'):
            for argv in (["--settings", value], ["--settings=" + value]):
                with self.subTest(argv=argv):
                    self.session.native = Mock(side_effect=[0, 17])
                    self.assertEqual(self.session.dispatch([*argv, "-p", "test"]), 17)
                    self.session.native.assert_called_with(["--sandbox", *argv, "-p", "test"])
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertFalse(self.session.config.exists())
        menu.check_file_options(["--print", "--settings", "--", "--settings={bad}"], self.work)
        self.session.native = Mock()
        for value in ('{bad}', '{"colorScheme":[]}', '{"showTips":1}', '{"usageIndicators":[{}]}',
                      '{"showTips":false,"showTips":true}', '{"verbosity":"../name"}',
                      '{"modelProvider":"gemini"}', '{"enableTerminalSandbox":false}',
                      '{"editor":"other"}', '{"showTips":3}', '{"account":"synthetic"}',
                      '{"proxy":"other"}', '{"apiKey":"synthetic"}', '{"toolPermission":"unknown"}',
                      '{"logFile":"other"}', '{"allowNonWorkspaceAccess":true}', '{"notifications":true}',
                      '{"showTips":true,"other":null}', '{"showTips":NaN}', '{"showTips":true} extra'):
            with self.subTest(value=value), self.assertRaises(menu.PortableError):
                self.session.dispatch(["--settings", value, "--version"])
        self.session.native.assert_not_called()

    def test_inline_display_settings_ignore_outer_whitespace_without_trimming_paths(self):
        form = '{ "colorScheme":"terminal" }'
        padded = " \t\r\n  " + form + " \r\n"
        combined = '{"colorScheme":"terminal","altScreenMode":"always"}'
        for wanted in (None, "always"):
            expected = combined if wanted else form
            for argument, vetted in ((["--settings", padded], ["--settings", expected]),
                                     (["--settings=" + padded], ["--settings=" + expected])):
                with self.subTest(argument=argument, mode=wanted):
                    self.assertEqual(menu.check_file_options(argument, self.work, saved_screen=wanted), vetted)
        for invalid in ('{"modelProvider":"gemini"}', '{"showTips":true,"showTips":false}'):
            with self.assertRaises(menu.PortableError):
                menu.check_file_options(["--settings", " \n" + invalid + "\n "], self.work)
        lead = " leading display.json"
        (self.work / lead).write_text('{"showTips":false}', encoding="utf-8")
        self.assertEqual(menu.check_file_options(["--settings", lead], self.work),
                         ["--settings", '{"showTips":false}'])

    def test_display_file_is_checked_and_passed_as_a_fixed_snapshot(self):
        settings = self.work / "presentation.json"
        settings.write_bytes(b'\xef\xbb\xbf { "altScreenMode":"always", "showTips":false }\r\n')
        approved = '{"altScreenMode":"always","showTips":false}'
        for args, vetted in (
                (["--settings", "presentation.json"], ["--settings", approved]),
                (["--settings=presentation.json"], ["--settings=" + approved])):
            self.session.native = Mock(side_effect=[0, 0])
            self.assertEqual(self.session.dispatch([*args, "-p", "synthetic"]), 0)
            self.session.native.assert_called_with(["--sandbox", *vetted, "-p", "synthetic"])
        for invalid in (b'{"showTips":true,"showTips":false}', b'["dark"]', b'{"unknown":true}',
                        b'{' + b' ' * menu.DISPLAY_SETTINGS_LIMIT + b'}', b'\xff'):
            with self.subTest(size=len(invalid)):
                settings.write_bytes(invalid)
                self.session.native = Mock()
                with self.assertRaises(menu.PortableError):
                    self.session.dispatch(["--settings", "presentation.json"])
                self.session.native.assert_not_called()

    def test_display_file_compares_change_time_only_within_one_stat_api(self):
        settings = self.work / "presentation-ctime.json"
        settings.write_bytes(b'{"showTips":false}')
        named = settings.lstat()
        fields = {key: getattr(named, key) for key in (
            "st_mode", "st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")}
        # The Windows descriptor API may report metadata change time when
        # path stats retain the file's creation time for compatibility.
        opened = SimpleNamespace(**{**fields, "st_ctime_ns": named.st_ctime_ns + 1000})
        changed = SimpleNamespace(**{**fields, "st_ctime_ns": named.st_ctime_ns + 2000})
        with patch.object(menu.os, "fstat", side_effect=[opened, opened]):
            self.assertEqual(menu.display_settings_file(settings), '{"showTips":false}')
        # A revision change within the same open descriptor must still stop.
        with patch.object(menu.os, "fstat", side_effect=[opened, changed]):
            with self.assertRaisesRegex(menu.PortableError, "已变更"):
                menu.display_settings_file(settings)

    def test_unsafe_security_options_rejected_before_auth_or_process(self):
        self.session.native = Mock()
        for flag in ("--no-sandbox", "--dangerously-skip-permissions", "--sandbox=false", "--sandbox=invalid"):
            with self.subTest(flag=flag), self.assertRaisesRegex(menu.PortableError, "AGY-PERMISSION"):
                self.session.dispatch([flag])
        self.session.native.assert_not_called()
        self.session.native = Mock(side_effect=[0, 0])
        self.assertEqual(self.session.dispatch(["--sandbox=true", "-p", "synthetic"]), 0)
        self.session.native.assert_called_with(["--sandbox=true", "-p", "synthetic"])
        # Literal prompt contents stay opaque and are not parsed as options.
        self.session.native = Mock(side_effect=[0, 0])
        self.assertEqual(self.session.dispatch(["-p", "--sandbox=false"]), 0)
        self.session.native.assert_called_with(["--sandbox", "-p", "--sandbox=false"])

    def test_inline_or_local_schema_with_opaque_prompt_values(self):
        (self.work / "schema file.json").write_text("{}")
        for value in ('{"type":"object"}', ' {"properties":{"name":{"type":"string"}}} ',
                      'true', 'false', 'schema file.json'):
            for argv in (["--json-schema=" + value], ["--json-schema", value]):
                with self.subTest(argv=argv):
                    menu.check_file_options(["-p", "--project", *argv], self.work)
        menu.check_file_options(["--prompt", "--json-schema", "--", "--json-schema=../test.json"], self.work)
        outside = self.root / "untouched.json"
        outside.write_bytes(b"unchanged")
        (self.work / "linked.json").hardlink_to(outside)
        self.session.native = Mock(return_value=0)
        for argv in (["--json-schema"], ["--json-schema="], ["--json-schema", "../untouched.json"],
                     ["--json-schema=linked.json"], ["--json-schema", "C:/external.json"],
                     ["--json-schema", "missing.json"], ["--json-schema", "{invalid}"],
                     ["--json-schema", "."], ["--json-schema", "  "]):
            with self.subTest(argv=argv), self.assertRaises(menu.PortableError):
                self.session.dispatch(["--print", "hello", *argv])
        self.session.native.assert_not_called()
        self.assertEqual(outside.read_bytes(), b"unchanged")

    def test_interactive_continue_uses_manual_reauth_then_rechecks_before_session(self):
        self.session.native = Mock(side_effect=[1, 0, 0, 12])
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(menu, "hidden_input", contextlib.nullcontext), patch.object(self.session, "prepare")):
            self.assertEqual(self.session.dispatch(["--continue"]), 12)
        self.assertEqual([args.args[0] for args in self.session.native.call_args_list],
                         [["login", "--status"], ["login", "--no-browser"], ["login", "--status"],
                          ["--sandbox", "--continue"]])

    def test_noninteractive_and_print_do_not_prompt_or_take_prompt_value_as_help(self):
        self.session.native = Mock(return_value=1)
        with patch.object(self.session, "login", side_effect=AssertionError):
            for argv, tty in ((["--continue"], False), (["-p", "--help"], True), (["--print", "-h"], True),
                              (["--prompt=hello"], True), (["-p", "hello"], True)):
                with self.subTest(argv=argv), patch.object(menu, "interactive_console", return_value=tty):
                    self.assertEqual(self.session.dispatch(argv), 1)
                    self.session.native.assert_called_once_with(["login", "--status"], quiet=True,
                                                                timeout=menu.STATUS_SECONDS)
                    self.session.native.reset_mock()

    def test_interactive_cancel_and_unknown_status_stop_before_opening_session(self):
        self.session.native = Mock(side_effect=[1, 42])
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(self.session, "login", return_value=130) as login):
            self.assertEqual(self.session.dispatch(["--conversation", "sample"]), 130)
            self.assertEqual(self.session.dispatch(["--continue"]), 2)
            login.assert_called_once_with()
        self.assertEqual([args.args[0] for args in self.session.native.call_args_list],
                         [["login", "--status"], ["login", "--status"]])

    def test_account_switch_requires_usable_private_console_before_logout(self):
        for tty, echo_error in [(False, AssertionError), (True, menu.PortableError("echo unavailable"))]:
            with (self.subTest(tty=tty), patch("builtins.input", side_effect=["6", "y", "q"]),
                  patch.object(menu, "interactive_console", return_value=tty),
                  patch.object(menu, "hidden_input", side_effect=echo_error),
                  patch.object(self.session, "prepare"), patch.object(self.session, "native", side_effect=[0, 1]) as native):
                self.assertEqual(self.session.menu(), 0)
                native.assert_not_called()

    def test_explicit_logout_remains_independent_of_manual_login_console(self):
        with (patch("builtins.input", side_effect=["7", "y", "q"]),
              patch.object(menu, "interactive_console", return_value=False),
              patch.object(self.session, "native", side_effect=[0, 1]) as native):
            self.assertEqual(self.session.menu(), 0)
            self.assertEqual([c.args[0] for c in native.call_args_list], [["logout"], ["login", "--status"]])

    def test_failed_logout_never_starts_other_login(self):
        self.session.native = Mock(side_effect=[0, 0])
        with (patch("builtins.input", side_effect=["6", "y", "q"]),
              patch.object(self.session, "prepare"), patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(menu, "interactive_console", return_value=True)):
            self.assertEqual(self.session.menu(), 0)
            self.assertEqual([c.args[0] for c in self.session.native.call_args_list], [["logout"], ["login", "--status"]])

    def test_switch_retry_does_not_log_out_again(self):
        self.session.native = Mock(side_effect=[0, 1, 1, 0, 0])
        with (patch("builtins.input", side_effect=["6", "y", "r", "q"]),
              patch.object(self.session, "prepare"), patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(menu, "interactive_console", return_value=True)):
            self.assertEqual(self.session.menu(), 0)
            self.assertEqual([c.args[0] for c in self.session.native.call_args_list],
                             [["logout"], ["login", "--status"], ["login", "--no-browser"],
                              ["login", "--no-browser"], ["login", "--status"]])

    def test_account_switch_checks_logout_and_login_in_order(self):
        self.session.native = Mock(side_effect=[0, 1, 0, 0])
        with (patch("builtins.input", side_effect=["6", "y", "q"]),
              patch.object(self.session, "prepare"),
              patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(menu, "interactive_console", return_value=True)):
            self.assertEqual(self.session.menu(), 0)
        self.assertEqual([args.args[0] for args in self.session.native.call_args_list],
                         [["logout"], ["login", "--status"], ["login", "--no-browser"], ["login", "--status"]])

    def test_manual_auth_retry_accepts_the_ime_key_not_other_text(self):
        for key, result, count in (("Ｒ", 130, 2), ("ｒ", 130, 2), ("R", 130, 2),
                                   ("ＲＲ", 1, 1), ("", 1, 1)):
            with (self.subTest(key=key), patch.object(self.session, "prepare"),
                  patch.object(menu, "hidden_input", contextlib.nullcontext),
                  patch.object(menu, "interactive_console", return_value=True),
                  patch.object(self.session, "native", side_effect=[7, 130]) as native,
                  patch("builtins.input", return_value=key) as decision):
                self.assertEqual(self.session.login(), result)
                decision.assert_called_once()
                self.assertEqual(native.call_args_list,
                                 [call(["login", "--no-browser"], timeout=menu.LOGIN_SECONDS)] * count)

    def test_timeout_redoes_native_flow_without_buffering_url_or_code(self):
        self.session.native = Mock(side_effect=[subprocess.TimeoutExpired("agy", 1), 0, 0])
        with (patch.object(self.session, "prepare"), patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(menu, "interactive_console", return_value=True), patch("builtins.input", return_value="r")):
            self.assertEqual(self.session.login(), 0)
        self.assertEqual(self.session.native.call_args_list,
                         [call(["login", "--no-browser"], timeout=menu.LOGIN_SECONDS)] * 2 +
                         [call(["login", "--status"], quiet=True, timeout=menu.STATUS_SECONDS)])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_project_save_and_restore(self):
        with patch("builtins.input", side_effect=["w", "子目录 A/一期", "q"]):
            self.assertEqual(self.session.menu(), 0)
        expected = self.work / "子目录 A/一期"
        self.assertTrue(expected.is_dir())
        restored = menu.Session(self.root, self.home, self.work)
        self.assertEqual(restored.work, expected)
        self.assertEqual(restored.environment()["ANTIGRAVITY_PORTABLE_WORK"], str(expected))
        expected.rmdir()
        stale = menu.Session(self.root, self.home, self.work)
        with self.assertRaises(menu.PortableError):
            stale.native(["--continue"])
        with patch("builtins.input", side_effect=["w", "", "q"]):
            self.assertEqual(stale.menu(), 0)
        self.assertEqual(stale.work, self.work)

    def test_g_moved_project_keeps_w_shortcut_and_never_redirects_start(self):
        prefs = menu.Preferences(proxy="http://localhost:7890", workspace="old")
        prefs.save(self.session.config)
        stale = menu.Session(self.root, self.home, self.work)
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(stale, "native", side_effect=AssertionError("no start in a fallback project")),
              patch("builtins.input", side_effect=["", "w", "new", "0"])):
            self.assertEqual(stale.guided(settings=True), menu.BACK)
        self.assertIn("[W]", self.output.getvalue())
        self.assertEqual(stale.work, self.work / "new")
        self.assertEqual(menu.Preferences.read(stale.config), menu.Preferences(proxy=prefs.proxy, workspace="new"))

    def test_g_reselects_workspace_moved_while_menu_is_open(self):
        old = self.work / "before"
        new = self.work / "after"
        old.mkdir()
        (old / "keep.txt").write_bytes(b"unchanged")
        prefs = menu.Preferences(proxy="http://127.0.0.1:1080", mode="plan", workspace=old.name, screen="default")
        prefs.save(self.session.config)
        live = menu.Session(self.root, self.home, self.work)
        keys = iter(["", "w", new.name, "0"])

        def answer(prompt):
            key = next(keys)
            if key == "":
                self.assertFalse(live.unavailable)
                old.rename(new)  # A normal Explorer rename while the settings menu is waiting.
            if key == new.name:
                self.assertIn("项目目录", prompt)
            return key

        with (patch("builtins.input", side_effect=answer),
              patch.object(live, "status", side_effect=AssertionError("account check in a vanished project"))):
            self.assertEqual(live.guided(settings=True), menu.BACK)
        self.assertIn("[W] 原工作目录已移动", self.output.getvalue())
        self.assertEqual(menu.Preferences.read(live.config), menu.replace(prefs, workspace=new.name))
        self.assertFalse(live.unavailable)
        self.assertEqual(live.work, new)
        self.assertFalse(old.exists())
        self.assertEqual((new / "keep.txt").read_bytes(), b"unchanged")

    def test_g_more_never_turns_into_login_when_saved_project_has_moved(self):
        menu.Preferences(workspace="moved").save(self.session.config)
        before = self.session.config.read_bytes()
        stale = menu.Session(self.root, self.home, self.work)
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(stale, "login", return_value=130) as login,
              patch.object(stale, "native", side_effect=AssertionError("no account action")),
              patch("builtins.input", side_effect=["4", "0"])):
            self.assertEqual(stale.guided(settings=True), menu.BACK)
        login.assert_not_called()
        self.assertIn("Google 设置", self.output.getvalue())
        self.assertIn("[W]", self.output.getvalue())
        self.assertEqual(self.session.config.read_bytes(), before)

    def test_g_model_catalog_is_account_scoped_without_allowing_a_session_after_move(self):
        menu.Preferences("demo-low", "", "plan", "http://127.0.0.1:1080",
                         "removed", "never").save(self.session.config)
        stale = menu.Session(self.root, self.home, self.work)
        listed = b"demo-low    Demo (Low)\ndemo-high   Demo (High)\n"
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(stale, "status", return_value=0) as status,
              patch.object(stale, "prepare"),
              patch.object(stale, "native") as native,
              patch.object(menu.subprocess, "run", return_value=Mock(returncode=0, stdout=listed)) as run,
              patch("builtins.input", side_effect=["2", "2", "2", "", "0"])):
            self.assertEqual(stale.guided(settings=True), menu.BACK)
        status.assert_called_once()
        native.assert_not_called()
        self.skill_sync.assert_not_called()
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], [str(stale.exe), *self.log_args, "models"])
        self.assertEqual(run.call_args.kwargs["cwd"], self.work)
        self.assertEqual(run.call_args.kwargs["env"]["ANTIGRAVITY_PORTABLE_WORK"], str(self.work))
        self.assertEqual(menu.Preferences.read(stale.config),
                         menu.Preferences("demo-high", "", "plan", "http://127.0.0.1:1080",
                                          "removed", "never"))
        self.assertIn("请在菜单按 W", sys.stderr.getvalue())
        self.assertFalse((self.work / "removed").exists())

    def test_g_proxy_and_defaults_before_reselecting_a_moved_project(self):
        menu.Preferences("demo-high", "", "plan", "", "moved").save(self.session.config)
        stale = menu.Session(self.root, self.home, self.work)
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(stale, "login", return_value=130) as login,
              patch.object(stale, "native", side_effect=AssertionError("no account action")),
              patch("builtins.input", side_effect=["1", "2", "", "d", "4", "w", "新目录", "0"])):
            self.assertEqual(stale.guided(settings=True), menu.BACK)
        restored = menu.Session(self.root, self.home, self.work)
        self.assertEqual(restored.prefs, menu.Preferences(proxy="http://127.0.0.1:1080", workspace="新目录"))
        self.assertEqual(restored.work, self.work / "新目录")
        self.assertFalse((self.work / "moved").exists())
        login.assert_not_called()

    def test_interactive_cli_resume_checks_saved_model_after_sign_in(self):
        self.session.save(menu.Preferences("demo-high", "high", "plan"))
        before = self.session.config.read_bytes()
        for argv, listing, expected in (
            (["--continue"], {}, []),
            (["--resume", "id-A"], menu.model_groups("other  Other"), []),
            (["--continue"], menu.model_groups("demo-high  Demo (High)"), ["--model", "demo-high"]),
        ):
            with (self.subTest(argv=argv, listing=listing),
                  patch.object(menu, "interactive_console", return_value=True),
                  patch.object(self.session, "native", side_effect=[0, 17]) as run,
                  patch.object(self.session, "available_models", return_value=listing) as catalog):
                self.assertEqual(self.session.dispatch(argv), 17)
                run.assert_called_with(["--sandbox", "--settings", '{"altScreenMode":"always"}',
                                        *expected, "--mode", "plan", *argv])
                catalog.assert_called_once_with()
        self.assertEqual(self.session.config.read_bytes(), before)

    def test_direct_resume_applies_saved_display_only_to_interactive_sessions(self):
        for screen, argv, tty, effective in (
            ("default", ["--continue"], True, ["--settings", '{"altScreenMode":"default"}']),
            ("always", ["--conversation", "opaque"], True, ["--settings", '{"altScreenMode":"always"}']),
            ("default", ["--continue"], False, []),
            ("always", ["--print", "sample"], True, []),
            ("default", ["--continue", "--settings", '{"altScreenMode":"always"}'], True, []),
        ):
            with self.subTest(screen=screen, argv=argv, tty=tty):
                self.session.save(menu.Preferences(screen=screen))
                before = self.session.config.read_bytes()
                with (patch.object(menu, "interactive_console", return_value=tty),
                      patch.object(self.session, "native", side_effect=[0, 11]) as run):
                    self.assertEqual(self.session.dispatch(argv), 11)
                    self.assertEqual(run.call_args.args[0], ["--sandbox", *effective, *argv])
                self.assertEqual(self.session.config.read_bytes(), before)

        self.session.config.unlink()
        fresh = menu.Session(self.root, self.home, self.work)
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(fresh, "native", side_effect=[0, 17]) as run):
            self.assertEqual(fresh.dispatch(["--continue"]), 17)
            run.assert_called_with(["--sandbox", "--continue"])

    def test_google_print_confirms_inherited_model_without_overriding_explicit_flags(self):
        self.session.save(menu.Preferences("demo", "high"))
        before = self.session.config.read_bytes()
        catalog = menu.model_groups("demo-high  Demo (High)")
        for explicit, available, expected, queries in (
                ([], catalog, ["--model", "demo-high"], 1),
                (["--model", "manual"], catalog, [], 0),
                (["--effort", "low"], catalog, [], 0),
                ([], {}, [], 1)):
            argv = [*explicit, "--print", "test-only"]
            with (self.subTest(explicit=explicit, available=bool(available)),
                  patch.object(menu, "interactive_console", return_value=False),
                  patch.object(self.session, "available_models", return_value=available) as listing,
                  patch.object(self.session, "native", side_effect=[0, 17]) as run):
                self.assertEqual(self.session.dispatch(argv), 17)
                run.assert_called_with(["--sandbox", *expected, *argv])
                self.assertEqual(listing.call_count, queries)
            self.assertEqual(self.session.config.read_bytes(), before)

    def test_color_only_settings_preserve_saved_screen_only_for_interactive_sessions(self):
        self.session.save(menu.Preferences(screen="always"))
        pref = self.session.config.read_bytes()
        theme = self.work / "theme.json"
        raw = b'\xef\xbb\xbf { "colorScheme": "terminal" }\n'
        theme.write_bytes(raw)
        color = '{"colorScheme":"terminal"}'
        both = '{"colorScheme":"terminal","altScreenMode":"always"}'
        explicit = '{"colorScheme":"terminal","altScreenMode":"never"}'
        for tty, argv, expected in (
                (True, ["--settings", theme.name], ["--sandbox", "--settings", both]),
                (True, ["--settings=" + color], ["--sandbox", "--settings=" + both]),
                (True, ["--settings", explicit], ["--sandbox", "--settings", explicit]),
                (True, ["--print", "fixture", "--settings", color], ["--sandbox", "--print", "fixture", "--settings", color]),
                (False, ["--settings", color], ["--sandbox", "--settings", color])):
            with (self.subTest(tty=tty, argv=argv),
                  patch.object(menu, "interactive_console", return_value=tty),
                  patch.object(self.session, "native", side_effect=[0, 17]) as native):
                self.assertEqual(self.session.dispatch(argv), 17)
                native.assert_called_with(expected)
        self.assertEqual(self.session.config.read_bytes(), pref)
        self.assertEqual(theme.read_bytes(), raw)

    def test_direct_resume_override_and_cancel_do_not_query_catalog(self):
        self.session.save(menu.Preferences("demo-high", "", "plan"))
        argv = ["--continue", "--model", "manual"]
        with (patch.object(menu, "interactive_console", return_value=True),
              patch.object(self.session, "available_models", side_effect=AssertionError("unnecessary catalog")),
              patch.object(self.session, "native", side_effect=[0, 8, 1]) as run,
              patch.object(self.session, "login", return_value=130) as login):
            self.assertEqual(self.session.dispatch(argv), 8)
            run.assert_called_with(["--sandbox", "--settings", '{"altScreenMode":"always"}',
                                    "--mode", "plan", *argv])
            self.assertEqual(self.session.dispatch(["--continue"]), 130)
            self.assertEqual(run.call_count, 3)
            login.assert_called_once_with()

    def test_empty_history_requires_exact_success_and_refuses_resume_before_auth(self):
        emitted = b"No saved conversations found.\r\n"
        for code, stdout, stderr, expected in (
                (0, emitted, b"", True),
                (1, emitted, b"", False),
                (0, emitted, b"read failed", False),
                (0, b"Title: No saved conversations found.", b"", False),
                (0, b"Other output", b"", False)):
            with (self.subTest(code=code, stdout=stdout, stderr=stderr),
                  patch.object(self.session, "prepare"),
                  patch.object(menu.subprocess, "run", return_value=Mock(returncode=code, stdout=stdout, stderr=stderr))):
                self.assertEqual(self.native_history_probe(), expected)
        self.session.save(menu.Preferences())
        self.history_empty.return_value = True
        with patch.object(self.session, "authorized", side_effect=AssertionError("empty history should never authenticate")):
            self.assertEqual(self.session.dispatch(["--continue"]), 2)
            self.assertEqual(self.session.dispatch(["-c"]), 2)
            self.assertIsNone(self.session.start(["--continue"]))
        self.skill_sync.assert_not_called()

    def test_quick_resume_detects_real_flags_even_with_other_launch_options(self):
        self.history_empty.return_value = True
        for args in (["--continue", "--mode", "plan"], ["--model", "fixture", "-c"],
                     ["--continue=true", "--settings", '{"colorScheme":"terminal"}'],
                     ["--mode", "plan", "-c=false", "-c"], ["--continue", "--print", "finish the draft"]):
            with (self.subTest(args=args),
                  patch.object(self.session, "authorized", side_effect=AssertionError("do not sign in"))):
                self.assertEqual(self.session.dispatch(args), 2)
        self.assertEqual(self.history_empty.call_count, 5)

    def test_quick_resume_does_not_read_history_for_prompt_values_or_other_targets(self):
        for args in (["--print", "--continue"], ["--prompt-interactive", "-c"], ["--", "--continue"],
                     ["--continue=false"], ["--continue", "-c=false"],
                     ["--continue=invalid"], ["--continue", "--conversation", "chosen-id"],
                     ["--continue", "--resume", "chosen-id"], ["--continue", "--version"],
                     ["conversations", "list", "--continue"]):
            with self.subTest(args=args):
                self.assertFalse(self.session.stop_empty_resume(args))
        self.history_empty.assert_not_called()

    def test_missing_workspace_does_not_lock_out_account_or_redirect_tasks(self):
        menu.Preferences(workspace="removed").save(self.session.config)
        stale = menu.Session(self.root, self.home, self.work)
        with patch.object(stale, "prepare"), patch.object(menu.subprocess, "run", return_value=Mock(returncode=0)) as run:
            for argv in (["login", "--status"], ["logout"], ["--version"]):
                self.assertEqual(stale.native(argv), 0)
                self.assertEqual(run.call_args.kwargs["cwd"], self.work)
                self.assertEqual(run.call_args.kwargs["env"]["ANTIGRAVITY_PORTABLE_WORK"], str(self.work))
            with self.assertRaises(menu.PortableError):
                stale.native(["--continue"])
            self.assertEqual(run.call_count, 3)

    def test_missing_workspace_allows_only_read_only_profile_history(self):
        menu.Preferences(workspace="removed").save(self.session.config)
        stale = menu.Session(self.root, self.home, self.work)
        with (patch.object(stale, "prepare"),
              patch.object(menu.subprocess, "run", return_value=Mock(returncode=0)) as run):
            allowed = (["conversations", "list"], ["conversations", "--help"],
                       ["conversations", "list", "--help"],
                       ["conversations", "list", "--sort", "age", "--limit=0"],
                       ["conversations", "list", "--sort=size", "--limit", "7"])
            for argv in allowed:
                with self.subTest(argv=argv):
                    self.assertEqual(stale.dispatch(argv), 0)
                    prefix = [] if argv[-1] == "--help" else self.log_args
                    self.assertEqual(run.call_args.args[0], [str(stale.exe), *prefix, *argv])
                    self.assertEqual(run.call_args.kwargs["cwd"], self.work)
                    self.assertEqual(run.call_args.kwargs["env"]["ANTIGRAVITY_PORTABLE_WORK"], str(self.work))
            for argv in (["conversations", "clean", "--help"],
                         ["conversations", "list", "--sort"],
                         ["conversations", "list", "--limit=no"],
                         ["--conversation", "test-id"]):
                with self.subTest(argv=argv), self.assertRaisesRegex(menu.PortableError, "按 W"):
                    stale.dispatch(argv)
            self.assertEqual(run.call_count, len(allowed))

    def test_history_menu_with_moved_workspace_lists_ids_without_asking_to_resume(self):
        menu.Preferences(workspace="removed").save(self.session.config)
        stale = menu.Session(self.root, self.home, self.work)
        with (patch.object(stale, "native", return_value=0) as run,
              patch("builtins.input", side_effect=["3", "0"]) as prompts):
            self.assertEqual(stale.menu(), menu.BACK)
            self.assertTrue(all("会话 ID" not in args[0] for args, _ in prompts.call_args_list))
        run.assert_called_once_with(["conversations", "list"])
        self.skill_sync.assert_not_called()
        self.assertEqual(menu.Preferences.read(stale.config).workspace, "removed")

    def test_moved_project_is_rejected_before_a_relative_setting_is_opened(self):
        menu.Preferences(workspace="moved").save(self.session.config)
        unrelated = self.work / "display.json"
        unrelated.write_bytes(b'{"colorScheme":"dark"}')
        stale = menu.Session(self.root, self.home, self.work)
        with (patch.object(menu, "display_settings_file", side_effect=AssertionError("read the fallback project")) as read,
              patch.object(stale, "native", side_effect=AssertionError("started the upstream process"))):
            for args in (["--continue", "--settings", unrelated.name],
                         ["--conversation", "disposable", "--settings=" + unrelated.name]):
                with self.subTest(args=args), self.assertRaisesRegex(menu.PortableError, "按 W"):
                    stale.dispatch(args)
            read.assert_not_called()
        self.assertEqual(unrelated.read_bytes(), b'{"colorScheme":"dark"}')

    def test_inaccessible_workspace_allows_reselection_without_redirecting_tasks(self):
        (self.work / "projects").write_text("no longer a directory", encoding="utf-8")
        for err in (None, PermissionError("unavailable")):
            with self.subTest(err=err):
                menu.Preferences(workspace="projects/old").save(self.session.config)
                with patch.object(menu, "project", wraps=menu.project, side_effect=err):
                    stale = menu.Session(self.root, self.home, self.work)
                self.assertTrue(stale.unavailable)
                with patch.object(stale, "prepare", side_effect=AssertionError):
                    with self.assertRaisesRegex(menu.PortableError, "按 W"):
                        stale.dispatch(["--continue"])
                    with patch("builtins.input", side_effect=["w", "new", "q"]):
                        self.assertEqual(stale.menu(), 0)
                self.assertEqual(stale.work, self.work / "new")
                self.assertFalse(stale.unavailable)
                self.assertEqual(menu.Preferences.read(stale.config).workspace, "new")

    def test_offline_diagnostics_still_report_components_with_missing_workspace(self):
        self.session.native = Mock(return_value=1)
        self.session.work = self.work / "missing"
        with (patch.dict(os.environ, {}, clear=True),
              patch.object(self.session, "login", side_effect=AssertionError),
              patch.object(menu, "interactive_console", return_value=True)):
            with self.assertRaisesRegex(menu.PortableError, "按 W"):
                self.session.dispatch(["--continue"])
            with self.assertRaisesRegex(menu.PortableError, "cores/antigravity/agy.exe"):
                self.session.dispatch(["--antigravity-check"])
        self.session.native.assert_not_called()
        self.assertIn("本次仅检查便携组件", sys.stderr.getvalue())
        self.assertNotIn("ANTIGRAVITY_OFFLINE_CHECK=OK", self.output.getvalue())
        self.assertFalse((self.work / "missing").exists())

    def test_failed_check_drops_previous_core_result_until_repaired(self):
        self.session.exe.parent.mkdir(parents=True)
        self.session.exe.write_bytes(b"synthetic fixture, never executed")
        with (patch.dict(os.environ, SystemRoot=str(self.root), clear=True),
              patch.object(menu.subprocess, "run", side_effect=[Mock(returncode=i) for i in [0, 1, 0, 0]]) as run):
            self.session.prepare()
            self.session.exe.unlink()
            with self.assertRaisesRegex(menu.PortableError, "cores/antigravity/agy.exe"):
                self.session.check()
            self.session.exe.write_bytes(b"synthetic fixture under repair")
            with self.assertRaisesRegex(menu.PortableError, "AGY-VERIFY"):
                self.session.native(["--version"])
            self.assertEqual(self.session.native(["--version"]), 0)
            self.assertEqual([c.args[0][-1] for c in run.call_args_list], ["-Offline"] * 3 + ["--version"])

    def test_reentering_menu_rechecks_core_before_next_action(self):
        self.session.exe.parent.mkdir(parents=True)
        self.session.exe.write_bytes(b"synthetic fixture, never executed")
        for failure in (Mock(returncode=1), subprocess.TimeoutExpired("check", 120), OSError("unavailable")):
            with (self.subTest(failure=type(failure).__name__),
                  patch.dict(os.environ, {"SystemRoot": str(self.root), "TEMP": str(self.logtmp)}, clear=True),
                  patch("builtins.input", side_effect=["5", "5", "5", "q"]),
                  patch.object(menu.subprocess, "run", side_effect=[
                      Mock(returncode=0), Mock(returncode=1), failure, Mock(returncode=0), Mock(returncode=1)
                  ]) as run):
                self.session.verified = False
                self.assertEqual(self.session.menu(), 0)
                self.assertEqual([c.args[0][-1] for c in run.call_args_list],
                                 ["-Offline", "--status", "-Offline", "-Offline", "--status"])

    def test_offline_verifier_has_a_deadline_and_never_launches_on_timeout(self):
        with (patch.dict(os.environ, SystemRoot=str(self.root)),
              patch.object(menu.subprocess, "run", side_effect=subprocess.TimeoutExpired("verify", 120)) as run,
              self.assertRaisesRegex(menu.PortableError, "校验超时")):
            self.session.native(["--version"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.kwargs["timeout"], menu.VERIFY_SECONDS)
        self.assertIn("-Offline", run.call_args.args[0])
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(run.call_args.kwargs[stream], subprocess.DEVNULL)
        self.assertFalse(self.session.verified)

    def test_managed_file_arguments_cannot_escape_project(self):
        self.session.native = Mock(return_value=0)
        for args in (["--log-file", "../other", "--version"], ["--log-file=C:\\outside.log"],
                     ["--settings", "C:external"], ["--add-dir", ".,.."], ["--project=../bad"],
                     ["conversations", "list", "--log-file", "out:stream"], ["--log-file=not/a/log"]):
            with self.subTest(args=args), self.assertRaises(menu.PortableError):
                self.session.dispatch(args)
        self.session.native.assert_not_called()
        (self.work / "settings.json").write_text("{}")
        menu.check_file_options(["--project", ".", "--settings=settings.json", "--log-file", "trace.log"], self.work)
        menu.check_file_options(["-p", "--log-file", "--", "--project=.."], self.work)

    def test_normal_profile_with_settings_and_skill_guides_is_accepted(self):
        folder = self.home / ".gemini/config/skills/test"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("guide")
        self.session.prefs.save(self.session.config)
        menu.check_profile(self.home)

    def test_migrate_only_exact_legacy_google_log_pair(self):
        cli = self.home / ".gemini/antigravity-cli"
        logs = cli / "log"
        logs.mkdir(parents=True)
        for name in ("cli.log", "cli.log.tmp"):
            with self.subTest(name=name):
                original = logs / "cli-20261216_120512.log"
                original.write_bytes(b"private session log")
                alias = cli / name
                alias.hardlink_to(original)
                with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
                    menu.check_profile(self.home)
                menu.drop_legacy_log_alias(self.home)
                menu.check_profile(self.home)
                self.assertFalse(alias.exists())
                self.assertEqual(original.read_bytes(), b"private session log")
                self.assertEqual(original.stat().st_nlink, 1)
        ordinary = cli / "cli.log"
        ordinary.write_bytes(b"never delete a regular log")
        menu.drop_legacy_log_alias(self.home)
        self.assertEqual(ordinary.read_bytes(), b"never delete a regular log")

    def test_migrate_only_known_same_profile_log_symlinks(self):
        cli = self.home / ".gemini/antigravity-cli"
        logs = cli / "log"
        logs.mkdir(parents=True)
        real = logs / "cli-20261216_121212.log"
        real.write_bytes(b"log")
        alias = cli / "cli.log"
        try:
            alias.symlink_to(Path("log") / real.name)
        except (NotImplementedError, OSError) as e:
            self.skipTest("Symbolic links unavailable for this test account: " + str(type(e).__name__))
        with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
            menu.check_profile(self.home)
        menu.drop_legacy_log_alias(self.home)
        menu.check_profile(self.home)
        self.assertFalse(alias.is_symlink())
        self.assertEqual(real.read_bytes(), b"log")

        outside = self.root / real.name
        outside.write_bytes(b"outside")
        alias.symlink_to(outside)
        menu.drop_legacy_log_alias(self.home)
        self.assertTrue(alias.is_symlink())
        with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
            menu.check_profile(self.home)
        self.assertEqual(outside.read_bytes(), b"outside")

    def test_legacy_log_recovery_accepts_only_exact_dangling_alias(self):
        cli = self.home / ".gemini/antigravity-cli"
        logs = cli / "log"
        logs.mkdir(parents=True)
        old = logs / "cli-20260108_131415.log"
        other = logs / "cli-20260107_131415.log"
        other.write_bytes(b"retained diagnostic")
        alias = cli / "cli.log"
        for target in (Path("log") / old.name, old):
            with self.subTest(target=target):
                old.write_bytes(b"expired diagnostic")
                try:
                    alias.symlink_to(target)
                except (NotImplementedError, OSError) as exc:
                    self.skipTest("File symlinks not available: " + type(exc).__name__)
                try:
                    old.unlink()
                    self.assertTrue(alias.is_symlink())
                    self.assertFalse(alias.exists())
                    with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
                        menu.check_profile(self.home)
                    menu.drop_legacy_log_alias(self.home)
                    menu.check_profile(self.home)
                    self.assertFalse(alias.is_symlink())
                    self.assertEqual(other.read_bytes(), b"retained diagnostic")
                finally:
                    alias.unlink(missing_ok=True)

        for target in (self.root / old.name, Path("log") / "custom.log"):
            with self.subTest(unrecognized=target):
                alias.symlink_to(target)
                menu.drop_legacy_log_alias(self.home)
                self.assertTrue(alias.is_symlink())
                with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
                    menu.check_profile(self.home)
                alias.unlink()

    def test_unknown_or_external_hardlinks_never_migrate(self):
        cli = self.home / ".gemini/antigravity-cli"
        logs = cli / "log"
        logs.mkdir(parents=True)
        alias = cli / "cli.log"
        source = self.root / "cli-20261216_120512.log"
        source.write_bytes(b"external")
        alias.hardlink_to(source)
        menu.drop_legacy_log_alias(self.home)
        self.assertTrue(alias.is_file())
        with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
            menu.check_profile(self.home)
        (logs / source.name).hardlink_to(source)
        menu.drop_legacy_log_alias(self.home)
        self.assertEqual(source.stat().st_nlink, 3)
        self.assertEqual(source.read_bytes(), b"external")
        with self.assertRaisesRegex(menu.PortableError, "AGY-PROFILE-LINK"):
            menu.check_profile(self.home)

    def test_log_redirect_is_private_and_does_not_override_cli_flags(self):
        private = self.root / "antigravity"
        tmp = private / "tmp" / ("a" * 32)
        tmp.mkdir(parents=True)
        env = {"TEMP": str(tmp)}
        self.assertEqual(menu.isolated_log_args(["--sandbox"], private, env),
                         ["--log-file", str(tmp / "agy.log"), "--sandbox"])
        for args in (["login", "--status"], ["login", "--no-browser"], ["logout"],
                     ["models"], ["conversations", "list"]):
            self.assertEqual(menu.isolated_log_args(args, private, env),
                             ["--log-file", str(tmp / "agy.log"), *args])
        for args in (["login", "--help"], ["conversations", "list", "-h"],
                     ["--version"], ["--log-file=custom.log"]):
            self.assertEqual(menu.isolated_log_args(args, private, env), args)
        with self.assertRaisesRegex(menu.PortableError, "AGY-LOG-PATH"):
            menu.isolated_log_args([], private, {"TEMP": str(self.work)})

    def test_rejects_nested_linked_profile_and_log_without_touching_target(self):
        folder = self.home / ".gemini/antigravity-cli"
        folder.mkdir(parents=True)
        target = self.root / "outside"
        target.write_bytes(b"unchanged")
        (folder / "fixture").hardlink_to(target)
        with self.assertRaisesRegex(menu.PortableError, r"\[AGY-PROFILE-LINK\].*\.gemini/antigravity-cli/fixture.*2") as diagnostic:
            menu.check_profile(self.home)
        self.assertNotIn(str(target), str(diagnostic.exception))
        self.assertEqual((folder / "fixture").read_bytes(), b"unchanged")
        (self.work / "trace.log").hardlink_to(target)
        with self.assertRaises(menu.PortableError):
            menu.check_file_options(["--log-file=trace.log"], self.work)
        self.assertEqual(target.read_bytes(), b"unchanged")

    def test_direct_mode_drops_ambient_proxy(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://ambient:1080", "http_proxy": "http://ambient:8080",
                                     "NO_PROXY": "*", "ALL_PROXY": "http://ambient:1080",
                                     "ANTIGRAVITY_PORTABLE_PROXY_ENABLED": "1"}, clear=True):
            self.assertFalse(any("proxy" in k.lower() for k in self.session.environment()))

    def test_project_boundaries(self):
        for unsafe in ("../outside", r"C:\external", r"\\host\share", "p:alt", "a/NUL", "a/b."):
            with self.subTest(path=unsafe), self.assertRaises(menu.PortableError):
                menu.project(self.work, unsafe, create=True)

    def test_account_action_requires_an_explicit_single_letter_yes(self):
        for value in ("y", "Y", "ｙ", "Ｙ", " Ｙ "):
            with self.subTest(value=value), patch("builtins.input", return_value=value):
                self.assertTrue(menu.confirm_account("confirm"))
        for value in ("", "n", "Ｎ", "ＹＥＳ", "yes", "ＹＮ", "ＹＹ", "是"):
            with self.subTest(value=value), patch("builtins.input", return_value=value):
                self.assertFalse(menu.confirm_account("confirm"))

    def test_fullwidth_menu_choices_do_not_fold_project_text_or_use_an_account(self):
        with (patch("builtins.input", side_effect=["Ｄ", "４", "Ｗ", "版本２", "Ｔ", "２", "０"]),
              patch.object(menu, "interactive_console", return_value=True),
              patch.object(self.session, "native", side_effect=AssertionError("settings should not use account or core"))):
            self.assertEqual(self.session.guided(settings=True), menu.BACK)
        prefs = menu.Preferences.read(self.session.config)
        self.assertEqual(prefs.screen, "default")
        self.assertEqual(prefs.workspace, "版本２")
        self.assertTrue((self.work / "版本２").is_dir())
        self.assertFalse((self.work / "版本2").exists())

    def test_cancel_returns_without_running_a_session(self):
        self.session.native = Mock(side_effect=KeyboardInterrupt)
        with (patch.object(self.session, "prepare"), patch.object(menu, "hidden_input", contextlib.nullcontext),
              patch.object(menu, "interactive_console", return_value=True)):
            self.assertEqual(self.session.login(), 130)
        self.assertEqual(self.session.native.call_count, 1)

    def test_menu_preferences_cannot_be_a_directory_or_be_replaced(self):
        config = self.session.config
        config.mkdir()
        sentinel = config / "retain.txt"
        sentinel.write_bytes(b"retain")
        for operation in (lambda: menu.Session(self.root, self.home, self.work),
                          lambda: self.session.save(menu.Preferences(model="new"))):
            with self.subTest(operation=operation), self.assertRaisesRegex(menu.PortableError, r"menu\.json"):
                operation()
            self.assertEqual(sentinel.read_bytes(), b"retain")
            self.assertEqual(list(self.home.iterdir()), [config])
            self.assertEqual(self.session.prefs, menu.Preferences())

    def test_child_environment_resets_provider_and_proxy_overrides(self):
        private = ("GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT",
                   "GOOGLE_CLOUD_LOCATION", "CLOUDSDK_AUTH_ACCESS_TOKEN", "GOOGLE_API_KEY",
                   "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_GEMINI_BASE_URL", "GEMINI_API_KEY")
        proxy_keys = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "ANTIGRAVITY_PORTABLE_PROXY_ENABLED")
        inherited = dict.fromkeys(private + proxy_keys, "ambient-marker")
        inherited.update(AGY_CLI_FORCE_FILE_TOKEN_STORAGE="0", AGY_CLI_DISABLE_AUTO_UPDATE="false",
                         HOME="ambient-marker", USERPROFILE="ambient-marker", GEMINI_HOME="ambient-marker")
        with patch.dict(os.environ, inherited, clear=True):
            for proxy in ("http://127.0.0.1:19998", "socks5://127.0.0.1:19999", ""):
                self.session.prefs = menu.Preferences(proxy=proxy)
                child = self.session.environment()
                self.assertTrue(set(private).isdisjoint(child))
                self.assertNotIn("ambient-marker", child.values())
                self.assertEqual(child["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"], "1")
                self.assertEqual(child["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")
                self.assertEqual(child["HOME"], str(self.home))
                self.assertEqual(child["USERPROFILE"], str(self.home))
                self.assertEqual(child["GEMINI_HOME"], str(self.home / ".gemini"))
                if proxy:
                    for key in proxy_keys[:3]:
                        self.assertEqual(child[key], proxy)
                    self.assertEqual(child["NO_PROXY"], "localhost,127.0.0.1,::1")
                    self.assertEqual(child["ANTIGRAVITY_PORTABLE_PROXY_ENABLED"], "1")
                else:
                    self.assertTrue(set(proxy_keys).isdisjoint(child))

    def test_preferences_roundtrip_without_changing_upstream_state(self):
        self.session.save(menu.Preferences("example model", "high", "plan", "socks5://[::1]:1080"))
        self.assertEqual(menu.Preferences.read(self.session.config), self.session.prefs)
        for invalid in ("https://a:b@example.com:443", "https://example.com:443/", "http://x:99999", "ftp://x:443"):
            with self.subTest(invalid=invalid), self.assertRaises(menu.PortableError):
                menu.Preferences(proxy=invalid).save(self.session.config)
        self.assertEqual(menu.Preferences.read(self.session.config).proxy, "socks5://[::1]:1080")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test", "GOOGLE_GEMINI_BASE_URL": "test",
                                     "NO_PROXY": "*", "ALL_PROXY": "http://ambient:1080"}, clear=True):
            child = self.session.environment()
            self.assertEqual(child["ANTIGRAVITY_PORTABLE_PROXY_ENABLED"], "1")
            self.assertEqual(child["HTTPS_PROXY"], self.session.prefs.proxy)
            self.assertEqual(child["ALL_PROXY"], self.session.prefs.proxy)
            self.assertEqual(child["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"], "1")
            self.assertEqual(child["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")
            self.assertNotIn("GEMINI_API_KEY", child)
            self.assertNotIn("GOOGLE_GEMINI_BASE_URL", child)
            self.assertNotEqual(child["NO_PROXY"], "*")

    def test_offline_shared_resources_check_payloads_not_only_folders(self):
        def put(name, data):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return path

        def manifest(name, **fields):
            return put("tool/automation/" + name, json.dumps(fields).encode())

        modules = "tool/automation/playwright/node_modules/"
        env = {"ANTIGRAVITY_PORTABLE_" + key: str(self.root / name) for key, name in {
            "SKILLS": "home/skills", "CHROME": "b01/chrome.exe",
            "PLAYWRIGHT": modules + "playwright", "ANDROID_TOOLS": "tool/android/platform-tools",
        }.items()}
        # No optional PDF tools, personal skills or browser profile are required.
        skills = self.root / "home/skills"
        skills.mkdir(parents=True)
        for name in menu.SHARED_COMMAND_FILES:
            put(name, b"synthetic entry")
        cli = []
        for tool in ("fd", "rg", "jq"):
            name = f"tool/bin/{tool}.exe"
            data = ("MZ " + name).encode()
            put(name, data)
            cli.append({"name": tool, "windows_path": name, "windows_sha256": hashlib.sha256(data).hexdigest()})
        pins = json.loads((MODULE.parents[1] / "cli-versions.json").read_bytes())
        runtime = {}
        for name in pins["runtime_sha256"]:
            data = ("MZ embedded " + name).encode()
            put(name, data)
            runtime[name] = hashlib.sha256(data).hexdigest()
        inventory = put("tool/cli-versions.json", json.dumps(dict(pins, tools=cli, runtime_sha256=runtime)).encode())
        browser = {"version": "1.2.3.4", "revision": "5"}
        manifest("versions.json", browser=browser, playwright="1.0.0", playwrightMcp="1.0.0", mcpImplementation="playwright-core")
        heads = {}
        for name in ("b01/chrome.exe", "b01/chrome_elf.dll", "b01/chrome.dll",
                     "b01/icudtl.dat", "b01/resources.pak", "b01/v8_context_snapshot.bin"):
            data = ("MZ " + name).encode()
            put(name, data)
            heads[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        payload = dict(schemaVersion=2, payloadDirectory="b01", browserVersion=browser["version"],
                       revision=browser["revision"], files=heads)
        manifest("browser-manifest.json", **payload)
        files = {}
        for entry in ("playwright/index.js", "playwright/package.json", "playwright-core/index.js",
                      "playwright-core/package.json", "playwright-core/browsers.json", "playwright-core/lib/bootstrap.js",
                      "playwright-core/lib/coreBundle.js", "playwright-core/lib/utilsBundle.js"):
            data = b'{"version":"1.0.0"}' if entry.endswith("/package.json") else entry.encode()
            put(modules + entry, data)
            files[modules + entry] = hashlib.sha256(data).hexdigest()
        manifest("dependency-manifest.json", files=files,
                 officialPackages={p: {"version": "1.0.0"} for p in ("playwright", "playwright-core")})

        def check():
            with patch.object(menu.subprocess, "run", side_effect=AssertionError):
                menu.check_shared_resources(self.root, env)

        check()
        for invalid in ({"schemaVersion": 1}, {"payloadDirectory": "other"}, {"revision": "0"},
                        {"files": dict(heads, **{"b01/chrome_elf.dll": dict(heads["b01/chrome_elf.dll"], size=0)})}):
            manifest("browser-manifest.json", **{**payload, **invalid})
            with self.subTest(invalid=invalid), self.assertRaises(menu.PortableError):
                check()
        manifest("browser-manifest.json", **payload)
        for key, pin in (("version", "browserVersion"), ("revision", "revision")):
            for invalid in (None, "", 5):
                manifest("versions.json", browser={**browser, key: invalid}, playwright="1.0.0", playwrightMcp="1.0.0", mcpImplementation="playwright-core")
                manifest("browser-manifest.json", **{**payload, pin: invalid})
                with self.subTest(bad_pin=pin, value=invalid), self.assertRaises(menu.PortableError):
                    check()
        manifest("versions.json", browser=browser, playwright="1.0.0", playwrightMcp="1.0.0", mcpImplementation="playwright-core")
        manifest("browser-manifest.json", **payload)
        for name in menu.SHARED_COMMAND_FILES:
            path = self.root / name
            path.unlink()
            with self.subTest(missing=name), self.assertRaises(menu.PortableError):
                check()
            path.mkdir()
            with self.subTest(directory=name), self.assertRaises(menu.PortableError):
                check()
            path.rmdir()
            path.touch()
            with self.subTest(empty=name), self.assertRaises(menu.PortableError):
                check()
            path.write_bytes(b"synthetic entry")
        for name in (*runtime, *heads, *files, "tool/automation/dependency-manifest.json",
                     "tool/cli-versions.json", *(entry["windows_path"] for entry in cli)):
            path = self.root / name
            original = path.read_bytes()
            for bad in (None, b"", b"X" + original[1:]):
                with self.subTest(name=name, bad=bad), self.assertRaises(menu.PortableError):
                    if bad is None:
                        path.unlink()
                    else:
                        path.write_bytes(bad)
                    check()
            path.write_bytes(original)
        saved = inventory.read_bytes()
        for bad in (cli[1:], cli + [cli[0]], [dict(cli[0], windows_path=cli[1]["windows_path"]), *cli[1:]]):
            with self.subTest(inventory=bad), self.assertRaises(menu.PortableError):
                inventory.write_bytes(json.dumps(dict(pins, tools=bad, runtime_sha256=runtime)).encode())
                check()
        for bad in ({}, None, dict(runtime, extra="0" * 64), {**runtime, "tool/python/_ssl.pyd": "1" * 64}):
            with self.subTest(invalid_runtime=bad is None), self.assertRaises(menu.PortableError):
                inventory.write_bytes(json.dumps(dict(pins, tools=cli, runtime_sha256=bad)).encode())
                check()
        inventory.write_bytes(saved)
        for engine, mcp, impl in (("1.0.1", "1.0.1", "playwright-core"), ("1.0.0", "1.0.1", "playwright-core"),
                                  ("1.0.0", "1.0.0", "wrong")):
            manifest("versions.json", browser=browser, playwright=engine, playwrightMcp=mcp, mcpImplementation=impl)
            with self.assertRaises(menu.PortableError):
                check()
        manifest("versions.json", browser=browser, playwright="1.0.0", playwrightMcp="1.0.0", mcpImplementation="playwright-core")
        check()
        for key in ("playwright", "playwright-core"):
            package_file = modules + key + "/package.json"
            old = (self.root / package_file).read_bytes()
            wrong = b'{"version":"0.9.0"}'
            put(package_file, wrong)
            manifest("dependency-manifest.json", files={**files, package_file: hashlib.sha256(wrong).hexdigest()},
                     officialPackages={p: {"version": "1.0.0"} for p in ("playwright", "playwright-core")})
            with self.subTest(installed=key), self.assertRaisesRegex(menu.PortableError, "安装版本"):
                check()
            put(package_file, old)
        manifest("dependency-manifest.json", files=files,
                 officialPackages={p: {"version": "1.0.0"} for p in ("playwright", "playwright-core")})
        check()
        skills.rmdir()
        skills.write_bytes(b"not a directory")
        with self.assertRaises(menu.PortableError):
            check()

    def test_offline_check_rejects_crossed_private_paths_and_session_aliases(self):
        private = self.root / "antigravity"
        session = private / "tmp" / ("a" * 32)
        directories, files = menu.private_paths(private, session)
        self.assertEqual((len(directories), len(files)), (35, 6))
        for path in directories.values():
            path.mkdir(exist_ok=True, parents=True)
        values = {key: str(path) for key, path in (directories | files).items()}
        shared, prefix = str(self.root / "tool/bin"), values["NPM_CONFIG_PREFIX"]
        values["PATH"] = os.pathsep.join((shared, prefix))
        self.session.exe.parent.mkdir(parents=True)
        self.session.exe.touch()

        def reject(changed, key):
            with patch.object(self.session, "environment", return_value=changed), self.assertRaisesRegex(menu.PortableError, key):
                self.session.dispatch(["--antigravity-check"])

        with patch.object(menu.subprocess, "run", side_effect=AssertionError):
            menu.check_private_paths(private, values)
            for search in ((shared,), (prefix, shared), (prefix, shared, prefix),
                           (shared, str(self.root / "cache/npm-prefix"), prefix)):
                with self.subTest(search=search):
                    reject(dict(values, PATH=os.pathsep.join(search)), "PATH")
            # Still inside antigravity/, but the wrong owner or retention class.
            for key in directories:
                other = self.home if directories[key] != self.home else session
                with self.subTest(key=key):
                    reject({**values, key: str(other)}, key)
            for key in files:
                with self.subTest(key=key):
                    reject({**values, key: str(session / "wrong.dat")}, key)
            for name in ("stale", "1" * 31, "g" * 32):
                other = private / "tmp" / name
                other.mkdir()
                altered = dict(values, TEMP=str(other), TMP=str(other), TMPDIR=str(other),
                               ANDROID_ADB_LOG_PATH=str(other / "adb.log"))
                with self.subTest(name=name):
                    reject(altered, "TEMP")
            # Read metadata only. No credentials, caches or user files are opened.
            path = self.home / ".npmrc"
            path.mkdir()
            reject(values, "NPM_CONFIG_USERCONFIG")
            self.assertNotIn("ANTIGRAVITY_OFFLINE_CHECK=OK", self.output.getvalue())

    def test_offline_check_never_fetches_missing_cli(self):
        env = {"PATH": str(self.root), **dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"),
                                                       str(self.home))}
        env["GEMINI_HOME"] = str(self.home / ".gemini")
        with (patch.object(self.session, "environment", return_value=env),
              patch.object(self.session, "prepare") as prepare,
              patch.object(menu.shutil, "which", side_effect=[str(self.root / "tool/python/python.exe"),
                                                             str(self.root / "tool/node/node.exe")]),
              patch.object(menu.subprocess, "run", return_value=Mock(returncode=0))):
            with self.assertRaisesRegex(menu.PortableError, "cores/antigravity/agy.exe"):
                self.session.dispatch(["--antigravity-check"])
            prepare.assert_not_called()
        with patch.object(self.session, "environment", return_value={**env, "CODEX_HOME": str(self.home)}):
            with self.assertRaises(menu.PortableError):
                self.session.check()


if __name__ == "__main__":
    unittest.main()
