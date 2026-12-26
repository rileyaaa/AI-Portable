"""Focused disposable reset tests. Does not need a real profile or a login."""
import contextlib
import hashlib
import importlib.util
import io
import itertools
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tool" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


clean = load("portable-reset")
render = load("package-release").render_cleaner
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
AGY = "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token"
SKILL = "home/skills/builtin/SKILL.md"
CUSTOM = ("work/a.txt", "home/plugins/custom/one", "home/skills/custom/one")
ALL = {"--work", "--plugins", "--skills"}
POWER = ("env.ps1", "env.local.ps1", "not-a-script.Ps1", "tmp/nested/lic.ps1",
         "work/saved.ps1", "home/.agents/plugins/kept.ps1", "home/skills/custom/saved.PS1")
GENERATED = ("tmp/a", "logs/a", "home/log/b", "log/a", "antigravity/tmp/test",
             "antigravity/log/artifact", "cache/chrome/Cookies", "home/config.toml",
             "home/sessions/one.jsonl", "home/state.sqlite", "custom/folder/user.txt",
             "antigravity/home/.gemini/antigravity-cli/settings.json", "home/installation_id")


class TestReset(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.outside = Path(temp.name)
        self.root = self.outside / "AI 安全测试"
        self.root.mkdir()
        self.factory = {n: b"original" for n in ("env.ps1", "run-codex.ps1", "run-ai.ps1",
                        "run-antigravity.ps1", "清理缓存.bat", CHERRY, SKILL, "tool/python/python.exe",
                        "core.bin", "README.md", "SKILLS.md", "tool/portable-reset.py")}
        for name in ("codex", "antigravity", "network"):
            path = "config/" + name + ".toml"
            self.factory[path] = (ROOT / path).read_bytes()
        for dest, src in load("package-release").FACTORY.items():
            self.factory[dest] = (ROOT / src).read_bytes()
        self.factory["tool/portable-reset.py"] = Path(clean.__file__).read_bytes()
        self.factory["system/preferences.py"] = (ROOT / "system/preferences.py").read_bytes()
        self.files = {n: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                      for n, data in self.factory.items()}
        self.factory[clean.SCRIPT] = (ROOT / clean.SCRIPT).read_bytes()
        script = render(self.files, self.factory.__getitem__)
        self.assertEqual(script, render(dict(reversed(list(self.files.items()))), self.factory.__getitem__))
        self.factory[clean.SCRIPT] = script
        self.sha = re.search(rb"FactoryDigest = '([a-f0-9]{64})'", script)[1].decode()
        self.reset_tree()

    def reset_tree(self):
        for n, data in self.factory.items():
            self.put(n, data)
        for n in POWER + GENERATED + CUSTOM + (SKILL, CHERRY, "home/.agents/plugins/one",):
            self.put(n)
        (self.root / "empty/path").mkdir(parents=True, exist_ok=True)
        (self.root / "README.md").unlink()

    def put(self, name, data=b"fixture"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def invoke(self, answers=(), options=ALL, tty=True):
        result = io.StringIO()
        result.isatty = lambda: tty
        with contextlib.redirect_stdout(result), mock.patch("sys.stdin.isatty", return_value=tty), \
                mock.patch("builtins.input", side_effect=answers):
            self.assertEqual(clean.run(self.root, self.sha, options), 0)
        return result.getvalue()

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() if p.is_file() else None
                for p in self.root.rglob("*")}

    def test_api_and_import_folders(self):
        path = "config/api.env"
        fixture = b"api_key = private-fixture"
        self.put(path, fixture)
        for _ in range(2):
            self.assertNotIn("private-fixture", self.invoke(["RESET"]))
            self.assertEqual((self.root/path).read_bytes(),fixture)
        for name in load("package-release").FACTORY:
            (self.root/name).unlink()
        self.invoke(["RESET"])
        for name in load("package-release").FACTORY:
            self.assertEqual((self.root/name).read_bytes(),self.factory[name])

    def test_missing_stock_profile_is_restored_but_user_values_are_kept(self):
        missing = "config/network.toml"
        saved = "config/codex.toml"
        edited = self.factory[saved] + b"\n# user's existing settings\n"
        self.put(saved, edited)
        (self.root / missing).unlink()
        before = self.snapshot()
        self.invoke([], {"--preview", "--keep-plugins", "--keep-skills", "--keep-work"}, tty=False)
        self.assertEqual(before,self.snapshot())
        out = self.invoke(["RESET"], {"--menu", "--keep-work", "--keep-plugins", "--keep-skills"})
        self.assertIn("CLEANUP_RESET_OK",out)
        self.assertEqual((self.root / saved).read_bytes(),edited)
        self.assertEqual((self.root / missing).read_bytes(),self.factory[missing])

    def test_reset_retains_exact_configured_empty_workspace_and_data(self):
        import runpy
        ps = runpy.run_path(str(ROOT / "system/preferences.py"))
        for group, target in (("codex", "demo_codex/子目录"), ("antigravity", "demo_google")):
            rel = "config/" + group + ".toml"
            content = self.factory[rel]
            import re
            content = re.sub(rb'(?m)^workspace\s*=\s*"[^"]*"', lambda _: ('workspace = "' + target + '"').encode(), content)
            self.put(rel, content)
            self.put("work/" + target + "/old.txt")
        self.put("work/unselected/unused.txt")
        retained = ("data/codex/auth/auth-browser.json", "data/codex/auth/auth-account-json.json",
                    "data/antigravity/auth/auth-google-antigravity.dat", "home/auth.json",
                    "extensions/skills/local/SKILL.md", "extensions/plugins/local/one", "extensions/mcp/local.toml")
        for rel in retained:
            self.put(rel, ("synthetic-" + rel).encode())
        before = self.snapshot()
        flags = {"--menu", "--work", "--keep-plugins", "--keep-skills"}
        self.assertIn("CLEANUP_CANCELLED", self.invoke([""], flags))
        self.assertEqual(before, self.snapshot())
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"], flags))
        for group, target in (("codex", "demo_codex/子目录"), ("antigravity", "demo_google")):
            path = self.root / "work" / target
            self.assertTrue(path.is_dir())
            self.assertEqual(list(path.iterdir()), [])
            self.assertEqual(ps["load"](group,self.root, verify_pristine=True)["start"]["workspace"], target)
            self.assertEqual((self.root / f"config/{group}.toml").read_bytes(), before[str(Path(f"config/{group}.toml"))])
        self.assertFalse((self.root / "work/unselected").exists())
        for rel in retained:
            self.assertEqual(hashlib.sha256((self.root / rel).read_bytes()).digest(),
                             hashlib.sha256(before[str(Path(rel))]).digest())
        # A second reset completes without losing the configured directories.
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"], flags))
        self.assertTrue((self.root / "work/demo_codex/子目录").is_dir())

    def test_google_saved_menu_workspace_survives_keep_and_reset(self):
        import json
        import runpy
        from dataclasses import replace
        google = runpy.run_path(str(ROOT / "tool/antigravity/menu.py"))
        self.assertEqual(runpy.run_path(str(ROOT / "system/preferences.py"))["load"](
            "antigravity", self.root)["start"]["workspace"], "")
        menu = self.root / "antigravity/home/menu.json"
        menu.parent.mkdir(parents=True, exist_ok=True)
        session = google["Session"](self.root, menu.parent, self.root / "work")
        with mock.patch("builtins.input", return_value="client_a/项目"):
            session.choose_workspace()
        session.save(replace(session.prefs, model="fixture-model", effort="high",
                             screen="never", display="quiet"))
        self.put("work/client_a/项目/keep.txt", b"owned project")
        self.put("work/unselected/unused.txt")
        raw = menu.read_bytes()

        def restarted():
            obj = google["Session"](self.root, menu.parent, self.root / "work")
            self.assertTrue(obj.saved)
            self.assertEqual(obj.work, self.root / "work/client_a/项目")
            self.assertFalse(obj.unavailable)
            self.assertEqual(menu.read_bytes(), raw)
            def launch(requested):
                argv = obj.launch_arguments(requested, obj.prefs)
                settings = json.loads(argv[1])
                self.assertEqual(obj.work, self.root / "work/client_a/项目")
                self.assertIn("fixture-model", argv)
                self.assertIn("high", argv)
                self.assertEqual(settings["altScreenMode"], "never")
                self.assertEqual(settings["usageIndicators"], ["context", "quota", "reset"])
                self.assertEqual(settings["verbosity"], "low")
                return 0
            with mock.patch.object(obj, "start", side_effect=launch), mock.patch("builtins.input", side_effect=["", ""]):
                self.assertEqual(obj.quick_start([]), 0)

        flags = {"--menu", "--keep-work", "--keep-plugins", "--keep-skills"}
        before = self.snapshot()
        self.assertIn("CLEANUP_CANCELLED", self.invoke([""], flags))
        self.assertEqual(before, self.snapshot())
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"], flags))
        self.assertEqual((self.root/"work/client_a/项目/keep.txt").read_bytes(), b"owned project")
        restarted()
        self.put("tmp/transient.log")
        flags = {"--menu", "--work", "--keep-plugins", "--keep-skills"}
        before = self.snapshot()
        self.assertIn("CLEANUP_CANCELLED", self.invoke([""], flags))
        self.assertEqual(before, self.snapshot())
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"], flags))
        self.assertEqual(list((self.root/"work/client_a/项目").iterdir()), [])
        self.assertFalse((self.root/"work/unselected").exists())
        restarted()
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"], flags))
        restarted()

    def test_google_explicit_and_saved_workspaces_are_independent(self):
        import json
        import runpy
        google = runpy.run_path(str(ROOT / "tool/antigravity/menu.py"))
        self.put("config/antigravity.toml", self.factory["config/antigravity.toml"].replace(
            b'workspace = ""', b'workspace = "explicit/child"'))
        for n in ("work/explicit/child/old.txt", "work/saved/child/old.txt", "work/unselected/a.txt"):
            self.put(n)
        menu = self.root / "antigravity/home/menu.json"
        menu.parent.mkdir(parents=True, exist_ok=True)
        google["Preferences"](workspace="saved/child", model="fixture-model").save(menu)
        raw = menu.read_bytes()
        self.invoke(["RESET"], {"--menu", "--work", "--keep-plugins", "--keep-skills"})
        for path in ("work/explicit/child", "work/saved/child"):
            self.assertEqual(list((self.root/path).iterdir()), [])
        self.assertFalse((self.root/"work/unselected").exists())
        obj = google["Session"](self.root, menu.parent, self.root/"work")
        self.assertEqual(obj.work, self.root/"work/saved/child")
        def launch(args):
            self.assertEqual(obj.work, self.root/"work/explicit/child")
            self.assertIn("fixture-model", obj.launch_arguments(args,obj.prefs))
            return 0
        with mock.patch.object(obj, "start", side_effect=launch), mock.patch("builtins.input", side_effect=["", ""]):
            self.assertEqual(obj.quick_start([]),0)
        self.assertEqual(menu.read_bytes(),raw)

    def test_google_invalid_saved_target_clear_stops_and_keep_preserves_opaque_menu(self):
        import json
        menu = "antigravity/home/menu.json"
        for raw in (b"not json", b"[]", b'{"workspace":"a","workspace":"b"}',
                    b'{"workspace":12}', b'{"workspace":""}', b'{"workspace":"missing"}',
                    b'{"workspace":"../outside"}', b'{"workspace":"CON"}',
                    b'{"workspace":"C:/outside"}'):
            with self.subTest(raw=raw):
                self.put(menu, raw)
                before = self.snapshot()
                with self.assertRaises(clean.Stop):
                    self.invoke(["RESET"], {"--menu","--work","--keep-plugins","--keep-skills"})
                self.assertEqual(self.snapshot(), before)
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"], {"--menu","--keep-work","--keep-plugins","--keep-skills"}))
        self.assertEqual((self.root/menu).read_bytes(), raw)

    def test_mcp_settings_survive_cancel_keep_and_repeated_reset(self):
        saved = {
            "home/portable-extensions.toml": b"# mixed plugin and MCP settings",
            "home/portable-extensions.legacy.toml": b"# interrupted recovery",
            "antigravity/home/.gemini/config/mcp_config.json": b'{"mcpServers":{}}',
            "extensions/mcp/codex.toml": b"# current user config",
        }
        for name, value in saved.items():
            self.put(name, value)
        self.put("antigravity/home/.gemini/config/disposable.tmp")
        before = self.snapshot()
        self.invoke(["n", "n", "n", ""], {"--menu"})
        self.assertEqual(before, self.snapshot())
        for answer in ("n", "y", "y"):
            self.invoke([answer, answer, answer, "RESET"], {"--menu"})
            for name, value in saved.items():
                self.assertEqual((self.root / name).read_bytes(), value)
            self.assertFalse((self.root / "antigravity/home/.gemini/config/disposable.tmp").exists())

    def test_google_preference_links_or_directory_never_bypassed(self):
        menu = self.root / "antigravity/home/menu.json"
        menu.parent.mkdir(parents=True,exist_ok=True)
        outside = self.outside / "menu-other.json"
        outside.write_bytes(b'{"workspace":"."}')
        for shape in ("hardlink", "directory"):
            with self.subTest(shape=shape):
                if shape == "hardlink":
                    os.link(outside,menu)
                else:
                    menu.mkdir()
                before = self.snapshot()
                with self.assertRaises(clean.Stop):
                    self.invoke(["RESET"], {"--menu","--keep-work","--keep-plugins","--keep-skills"})
                self.assertEqual(before,self.snapshot())
                self.assertEqual(outside.read_bytes(), b'{"workspace":"."}')
                if shape == "hardlink":
                    menu.unlink()
                else:
                    menu.rmdir()

    def test_missing_or_unsafe_configured_workspace_stops_before_touching_files(self):
        for unsafe in ("missing", "../outside", "CON"):
            with self.subTest(target=unsafe):
                rel = "config/codex.toml"
                self.put(rel, self.factory[rel].replace(b'workspace = "."', ('workspace = "' + unsafe + '"').encode()))
                before = self.snapshot()
                with self.assertRaises(clean.Stop):
                    self.invoke(["RESET"], {"--menu", "--work", "--keep-plugins", "--keep-skills"})
                self.assertEqual(before, self.snapshot())
        self.put("config/codex.toml", self.factory["config/codex.toml"])

    def test_preview_counts_only_planned_changes_in_protected_groups(self):
        before = self.snapshot()
        kept = self.invoke([], {"--preview"}, tty=False)
        self.assertIn("不会清理包外文件", kept)
        self.assertNotIn("工作区中将删除或还原", kept)
        self.assertNotIn("插件中将删除或还原", kept)
        clear = self.invoke([], {"--preview", "--work"}, tty=False)
        self.assertIn("工作区中将删除或还原 1 个文件", clear)
        self.assertNotIn("插件中将删除或还原", clear)
        self.assertEqual(self.snapshot(), before)

    def test_real_menu_all_eight(self):
        for bits in itertools.product((False, True), repeat=3):
            with self.subTest(bits=bits):
                self.reset_tree()
                out = self.invoke([*("y" if bit else "" for bit in bits), "RESET"], {"--menu"})
                self.assertIn("CLEANUP_RESET_OK", out)
                for n in GENERATED + ("empty", "logs", "antigravity/log", "cache", "custom"):
                    self.assertFalse((self.root / n).exists(), n)
                for n in POWER:
                    self.assertEqual((self.root / n).read_bytes(), b"fixture", n)
                for n, bit in zip(CUSTOM, bits):
                    self.assertEqual((self.root / n).exists(), not bit, n)
                self.assertEqual((self.root / "home/.agents/plugins/one").exists(), not bits[1])
                self.assertEqual((self.root / SKILL).read_bytes(), b"original" if bits[2] else b"fixture")
                self.assertEqual((self.root / CHERRY).read_bytes(), b"original")
                self.assertEqual((self.root / "README.md").read_bytes(), b"original")
                self.assertFalse(any((self.root / n).exists() for n in clean.LOCKS))

    def test_mixed_keep_and_clean_flags_only_prompt_for_the_undecided_group(self):
        asked = []
        def answer(prompt):
            asked.append(prompt)
            return "RESET" if "RESET" in prompt else "no"
        out = self.invoke(answer, {"--menu", "--keep-work", "--skills"})
        self.assertIn("CLEANUP_RESET_OK", out)
        self.assertEqual(len(asked), 2)
        self.assertIn("plugins", asked[0])
        self.assertIn("RESET", asked[1])
        self.assertIn("work 保留", out)
        self.assertIn("skills 还原", out)
        self.assertEqual((self.root / CUSTOM[0]).read_bytes(), b"fixture")
        self.assertEqual((self.root / CUSTOM[1]).read_bytes(), b"fixture")
        self.assertFalse((self.root / CUSTOM[2]).exists())
        self.assertEqual((self.root / SKILL).read_bytes(), b"original")
        self.assertEqual((self.root / "env.ps1").read_bytes(), b"fixture")
        self.assertFalse((self.root / "tmp/a").exists())

    def test_explicit_interactive_groups_still_require_the_final_confirmation(self):
        flags = {"--menu", "--work", "--keep-plugins", "--keep-skills"}
        before = self.snapshot()
        asked = []
        def answer(prompt):
            asked.append(prompt)
            return ""
        out = self.invoke(answer, flags)
        self.assertIn("CLEANUP_CANCELLED", out)
        self.assertEqual(len(asked), 1)
        self.assertIn("RESET", asked[0])
        self.assertEqual(before, self.snapshot())
        preview = self.invoke([], flags | {"--preview"}, tty=False)
        self.assertIn("work 还原", preview)
        self.assertIn("plugins 保留", preview)
        self.assertEqual(before, self.snapshot())

    def test_conflicting_explicit_group_choices_do_not_start_or_change_files(self):
        before = self.snapshot()
        with self.assertRaisesRegex(clean.Stop, "冲突"):
            self.invoke([], {"--menu", "--work", "--keep-work"})
        self.assertEqual(before, self.snapshot())

    def test_only_preexisting_auth_and_no_reads(self):
        for login in ([], ["home/mode", "home/auth.json", "home/auth-browser.json"],
                      ["home/mode", "home/auth.json", "home/auth-account-json.json"],
                      ["home/mode", "home/logout-browser.block", "home/logout-account_json.block"],
                      [AGY], [AGY + "-unified", AGY + "-unified-session"],
                      ["home/auth-google-antigravity.dat"],
                      ["data/antigravity/auth/auth-google-antigravity.dat"],
                      ["data/codex/auth/auth-browser.json", "data/codex/auth/auth-account-json.json"],
                      ["antigravity/home/.gemini/jetski-standalone-oauth-token"]):
            with self.subTest(login=login):
                for n in clean.AUTH:
                    (self.root / n).unlink(missing_ok=True)
                for n in login:
                    self.put(n, b"synthetic-login")
                original_open = Path.open
                def no_reads(path, *a, **kw):
                    if path.relative_to(self.root).as_posix() in login:
                        self.fail("must not open credentials")
                    return original_open(path, *a, **kw)
                with mock.patch.object(Path, "open", no_reads):
                    out = self.invoke(["RESET"])
                self.assertNotIn("synthetic-login", out)
                self.assertEqual({n for n in clean.AUTH if (self.root / n).exists()}, set(login))
                for n in login:
                    self.assertEqual((self.root / n).read_bytes(), b"synthetic-login")

    def test_individual_original_imports_not_reports(self):
        keep = {"one.json": b'{"access_token":"dummy"}',
                "two.json": b'[{"credentials":{"idToken":"dummy"}}]',
                "three.json": b'{"accounts":{"first":{"credentials":[{"refresh_token":"dummy"}]}}}',
                "four.json": b'{"accounts":[{"sessionToken":"dummy"}]}'}
        for n, content in keep.items():
            self.put("login_json/" + n, content)
        for n in ("login_json_report.json", "login_json_report.cache.json", "notes.json",
                  "login_json_report.csv", "unused.log"):
            self.put("login_json/" + n, b'{"date":"fixture"}')
        out = self.invoke(["RESET"])
        self.assertNotIn("dummy", out)
        self.assertNotIn("login_json/one.json", out)
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / "login_json").iterdir()}, {**keep, "README.txt": self.factory["login_json/README.txt"]})
        for damaged in (b'{"access_token":', b'{"credentials":{"unrecognized":"dummy"}}'):
            self.put("login_json/unknown.json", damaged)
            before = self.snapshot()
            with self.assertRaises(clean.Stop):
                self.invoke(["RESET"])
            self.assertEqual(before, self.snapshot())

    def test_cancel_preview_and_noninteractive(self):
        self.put(clean.LOCKS[1], b"")
        before = self.snapshot()
        for answers, flags, tty, status in (([""], ALL, True, "CLEANUP_CANCELLED"),
                        (["yes"], ALL, True, "CLEANUP_CANCELLED"),
                        (["RESET"], ALL, False, "CLEANUP_CANCELLED"),
                        (["RESET"], {"--decline"}, True, "CLEANUP_CANCELLED"),
                        ([], {"--preview"}, False, "CLEANUP_PREVIEW")):
            self.assertIn(status, self.invoke(answers, flags, tty))
            self.assertEqual(before, self.snapshot())
        self.invoke(["RESET"])
        self.assertFalse((self.root / clean.LOCKS[1]).exists())

    def test_unavailable_original_fails_before_delete(self):
        self.put("core.bin", b"modified")
        before = self.snapshot()
        with self.assertRaises(clean.Stop):
            self.invoke(["RESET"])
        self.assertEqual(before, self.snapshot())

    def test_missing_skill_and_cherry(self):
        shutil.rmtree(self.root / "home/skills/builtin")
        (self.root / CHERRY).unlink()
        self.invoke(["RESET"])
        for n in (SKILL, CHERRY):
            self.assertEqual((self.root / n).read_bytes(), b"original")

    def test_post_preview_race(self):
        def race(_):
            self.put("log/unreviewed")
            return "RESET"
        with self.assertRaises(clean.Stop):
            self.invoke(race)
        self.assertTrue((self.root / "tmp/a").exists())
        self.assertTrue((self.root / "log/unreviewed").exists())

    def test_ambiguity_fails_closed(self):
        for n in ("home/auth-transition.block", AGY + ".future", "home/auth-unknown.json"):
            self.put(n)
            before = self.snapshot()
            with self.assertRaises(clean.Stop):
                self.invoke(["RESET"])
            self.assertEqual(before, self.snapshot())
            (self.root / n).unlink()

    def test_manifest_traversal_and_corruption(self):
        for bad in ("../x", "dir//x", "dir/../x", "dir/x:", "C:/root", "/root", "dir/x.", "dir/con"):
            with self.assertRaises(ValueError):
                render({bad: self.files[SKILL]}, self.factory.__getitem__)
        self.sha = "0" * 64
        before = self.snapshot()
        with self.assertRaises(clean.Stop):
            self.invoke(["RESET"])
        self.assertEqual(before, self.snapshot())

    def old_agy_log(self):
        profile = (self.root / AGY).parent
        logs = profile / "log"
        logs.mkdir(parents=True, exist_ok=True)
        target = logs / "cli-20261008_121314.log"
        return profile, target

    def test_old_agy_log_in_preview_and_reset_never_needs_provider_start(self):
        profile, log = self.old_agy_log()
        log.write_bytes(b"an old Google CLI log")
        live, expired = profile / "cli.log", profile / "cli.log.tmp"
        # Windows agy versions have emitted both fully qualified and relative links.
        live.symlink_to(log)
        expired.symlink_to(Path("log/cli-20261007_010203.log"))
        self.put(AGY, b"inert Google state; not a credential")
        self.put("home/auth-browser.json", b"inert Codex state; not a credential")
        self.put("env.ps1", b"# user settings")
        for answer, opts in (((), {"--preview"}), (("",), ALL)):
            preview = self.invoke(answer, opts)
            self.assertIn("cli.log'", preview)
            self.assertIn("cli.log.tmp'", preview)
            self.assertTrue(live.is_symlink() and expired.is_symlink())
            self.assertEqual(log.read_bytes(), b"an old Google CLI log")
            self.assertTrue((self.root / "tmp/a").exists())
        self.assertIn("CLEANUP_RESET_OK", self.invoke(["RESET"]))
        self.assertFalse(live.is_symlink() or expired.is_symlink() or log.exists())
        self.assertFalse((self.root / "tmp/a").exists())
        self.assertEqual((self.root / AGY).read_bytes(), b"inert Google state; not a credential")
        self.assertEqual((self.root / "home/auth-browser.json").read_bytes(), b"inert Codex state; not a credential")
        self.assertEqual((self.root / "env.ps1").read_bytes(), b"# user settings")

    def test_other_log_links_still_stop_before_cleanup(self):
        profile, log = self.old_agy_log()
        log.write_bytes(b"ordinary local log")
        outside = self.outside / "guest.log"
        outside.write_bytes(b"outside contents")
        for leaf, destination in (("cli.log", Path("log/undated.log")),
                                  ("cli.log", outside),
                                  ("latest.log", Path("log") / log.name)):
            with self.subTest(leaf=leaf, destination=destination):
                link = profile / leaf
                link.symlink_to(destination)
                try:
                    with self.assertRaises(clean.Stop):
                        self.invoke(["RESET"])
                    self.assertTrue(link.is_symlink())
                    self.assertTrue((self.root / "tmp/a").exists())
                    self.assertEqual(outside.read_bytes(), b"outside contents")
                finally:
                    link.unlink()

    def test_changed_old_log_alias_is_not_deleted_after_preview(self):
        profile, log = self.old_agy_log()
        link = profile / "cli.log"
        link.symlink_to(Path("log") / log.name)
        def change_during_confirmation():
            link.unlink()
            link.symlink_to(Path("log/cli-20261007_010203.log"))
            yield "RESET"
        with self.assertRaisesRegex(clean.Stop, "预览后文件已变化"):
            self.invoke(change_during_confirmation())
        self.assertTrue(link.is_symlink())
        self.assertTrue((self.root / "tmp/a").exists())

    def test_native_google_log_pair_waits_for_reset_and_preserves_auth(self):
        profile, dated = self.old_agy_log()
        dated.write_bytes(b"synthetic native log")
        alias = profile / "cli.log"
        os.link(dated, alias)
        self.put(AGY, b"inert-native-account")
        before = self.snapshot()
        flags = {"--menu"}
        self.assertIn("CLEANUP_CANCELLED", self.invoke(["y", "n", "n", ""], flags))
        self.assertEqual(self.snapshot(), before)
        out = self.invoke(["y", "n", "n", "RESET"], flags)
        self.assertIn("CLEANUP_RESET_OK", out)
        self.assertFalse(alias.exists())
        self.assertFalse(dated.exists())
        self.assertFalse((self.root / "work/a.txt").exists())
        self.assertFalse((self.root / "tmp/a").exists())
        self.assertEqual((self.root / "home/plugins/custom/one").read_bytes(), b"fixture")
        self.assertEqual((self.root / "home/skills/custom/one").read_bytes(), b"fixture")
        self.assertEqual((self.root / "env.ps1").read_bytes(), b"fixture")
        self.assertEqual((self.root / AGY).read_bytes(), b"inert-native-account")

    def test_unrecognized_google_log_link_remains_blocked(self):
        profile, dated = self.old_agy_log()
        dated.write_bytes(b"synthetic native log")
        untimed = profile / "log/unrecognized-cleanup-test.log"
        dated.rename(untimed)
        alias = profile / "cli.log"
        os.link(untimed, alias)
        before = self.snapshot()
        with self.assertRaises(clean.Stop) as rejected:
            self.invoke(["y", "n", "n", "RESET"], {"--menu"})
        self.assertEqual(rejected.exception.kind, "HARD_LINK")
        self.assertEqual(self.snapshot(), before)

    def test_google_log_pair_promotion_rechecks_after_confirmation(self):
        profile, dated = self.old_agy_log()
        dated.write_bytes(b"synthetic native log")
        alias = profile / "cli.log"
        os.link(dated, alias)

        def answers():
            yield "y"
            yield "n"
            yield "n"
            alias.unlink()
            yield "RESET"

        with self.assertRaisesRegex(clean.Stop, "预览后文件已变化"):
            self.invoke(answers(), {"--menu"})
        self.assertTrue(dated.is_file())
        self.assertTrue((self.root / "tmp/a").is_file())
        self.assertTrue((self.root / "work/a.txt").is_file())

    def test_pending_google_restore_keeps_everything_until_resolved(self):
        self.put("home/.agy-google-restore.pending", b"transaction fixture")
        self.put("home/auth-google-antigravity.dat", b"encrypted fixture only")
        before = self.snapshot()
        with self.assertRaisesRegex(clean.Stop, "尚未完成"):
            self.invoke(["y", "n", "n", "RESET"], {"--menu"})
        self.assertEqual(self.snapshot(), before)

    def test_hardlink_rejected(self):
        source = self.outside / "external"
        source.write_bytes(b"outside")
        os.link(source, self.root / "tmp/alias")
        with self.assertRaises(clean.Stop):
            self.invoke(["RESET"])
        self.assertEqual(source.read_bytes(), b"outside")
        self.assertTrue((self.root / "logs/a").is_file())

    def test_linked_directory_rejected(self):
        target = self.outside / "external-dir"
        target.mkdir()
        (target / "external").write_bytes(b"outside")
        link = self.root / "tmp/link"
        if os.name == "nt":
            import subprocess
            subprocess.run([os.environ["ComSpec"], "/d", "/c", "mklink", "/j", str(link), str(target)],
                           check=True, stdout=subprocess.DEVNULL)
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(clean.Stop) as caught:
            self.invoke(["RESET"])
        self.assertEqual(caught.exception.relative, "tmp/link")
        self.assertEqual(caught.exception.kind, "JUNCTION_OR_MOUNT" if os.name == "nt" else "SYMLINK")
        self.assertEqual((target / "external").read_bytes(), b"outside")

    def test_preserved_project_is_opaque_during_cache_reset(self):
        # An ordinary vendored dependency junction inside a kept project.
        target = self.root / "work/vendor/ordinary"
        target.mkdir(parents=True)
        payload = target / "workspace.txt"
        payload.write_bytes(b"workspace data")
        link = self.root / "work/dependency"
        if os.name == "nt":
            import subprocess
            subprocess.run([os.environ["ComSpec"], "/d", "/c", "mklink", "/j", str(link), str(target)],
                           check=True, stdout=subprocess.DEVNULL)
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(target, target_is_directory=True)

        scan = os.scandir
        def avoid_kept_project(path):
            if Path(path).is_relative_to(self.root / "work"):
                self.fail("must not enumerate user-retained project contents")
            return scan(path)

        with mock.patch.object(clean.os, "scandir", avoid_kept_project):
            out = self.invoke(["RESET"], ALL - {"--work"})
        self.assertIn("CLEANUP_RESET_OK", out)
        self.assertNotIn("dependency", out)
        self.assertTrue(link.exists())
        self.assertEqual(payload.read_bytes(), b"workspace data")
        for n in ("tmp/a", "logs/a", "home/plugins/custom/one", "home/skills/custom/one"):
            self.assertFalse((self.root / n).exists(), n)
        self.assertEqual((self.root / "work/a.txt").read_bytes(), b"fixture")

    def test_selected_project_still_rejects_nonordinary_entries_before_any_cleanup(self):
        local = self.root / "work/a.txt"
        link = self.root / "work/linked-file"
        os.link(local, link)
        with self.assertRaises(clean.Stop):
            self.invoke(["RESET"], ALL)
        self.assertEqual(local.read_bytes(), b"fixture")
        self.assertTrue((self.root / "tmp/a").is_file())

    def test_work_y_plugins_n_skills_n_cleans_only_ordinary_selected_data(self):
        outside = self.outside / "private-target.txt"
        outside.write_bytes(b"untouched sibling")
        link = self.root / "home/plugins/custom/opaque-hardlink"
        os.link(outside, link)
        self.put("home/auth-browser.json", b"synthetic-only")
        out = self.invoke(["Y", "N", "N", "RESET"], {"--menu"})
        for label in ("work 还原", "plugins 保留", "skills 保留", "CLEANUP_RESET_OK"):
            self.assertIn(label, out)
        for n in ("work/a.txt", "tmp/a", "logs/a"):
            self.assertFalse((self.root / n).exists(), n)
        for n in ("work/saved.ps1", "env.ps1", "home/plugins/custom/one", "home/skills/custom/one"):
            self.assertEqual((self.root / n).read_bytes(), b"fixture", n)
        self.assertEqual((self.root / "home/auth-browser.json").read_bytes(), b"synthetic-only")
        self.assertEqual(link.read_bytes(), outside.read_bytes())

    def test_work_y_plugins_n_skills_n_reports_relative_name_before_any_mutation(self):
        outside = self.outside / "private-target.txt"
        outside.write_bytes(b"untouched sibling")
        self.put("home/auth-browser.json", b"synthetic-only")
        for name, scope in (("work/测试 alias", "work"), ("tmp/unknown entry", "package"),
                            ("home/plugins", "plugins"), ("home/skills", "skills")):
            with self.subTest(name=name):
                link = self.root / name
                backup = link.with_name(link.name + "-backup")
                if link.is_dir():
                    link.rename(backup)
                os.link(outside, link)
                try:
                    before = self.snapshot()
                    asked = []
                    def answer(prompt):
                        asked.append(prompt)
                        return ("Y", "N", "N")[len(asked) - 1]
                    with self.assertRaises(clean.Stop) as caught:
                        self.invoke(answer, {"--menu"})
                    self.assertEqual(len(asked), 3)
                    result = io.StringIO()
                    with contextlib.redirect_stdout(result):
                        clean.stopped(caught.exception)
                    self.assertEqual(result.getvalue(),
                                     "CLEANUP_STOPPED stage=INVENTORY code=Stop\n"
                                     f"CLEANUP_BLOCKED_ENTRY kind=HARD_LINK scope={scope} path={name!r}\n")
                    self.assertNotIn(str(self.root), result.getvalue())
                    self.assertNotIn(outside.name, result.getvalue())
                    self.assertEqual(self.snapshot(), before)
                    self.assertEqual(outside.read_bytes(), b"untouched sibling")
                finally:
                    link.unlink()
                    if backup.exists():
                        backup.rename(link)

    def test_short_and_long_root_names(self):
        long = PureWindowsPath(r"C:\Users\runneradmin\AppData\Local\Temp\rc1-123456\AI-Portable")
        short = PureWindowsPath(r"C:\Users\RUNNER~1\AppData\Local\Temp\RC1-12~1\AI-POR~1")
        mixed = PureWindowsPath(r"C:\Users\RUNNER~1\AppData\Local\Temp\rc1-123456\AI-Portable")
        self.assertNotEqual(mixed, long)
        self.assertTrue(clean.alias_of(mixed, long, short))
        for other in (str(mixed).replace("RUNNER~1", "RUNNER~2"), "D" + str(mixed)[1:],
                      str(mixed) + r"\..", str(mixed) + ".copy", r"\\host\test\AI-Portable"):
            self.assertFalse(clean.alias_of(PureWindowsPath(other), long, short))

    def test_redirected_cli_preview_only(self):
        leaf = ".codex-cleanup-startup-10-11-12"
        (self.root / leaf).mkdir()
        before = self.snapshot()
        script = str(self.root / "tool/portable-reset.py")
        for flags, marker in ((["--preview"], "CLEANUP_PREVIEW"), (["--menu"], "CLEANUP_CANCELLED")):
            result = io.StringIO()
            with mock.patch.object(clean, "__file__", script), mock.patch.object(sys, "argv", [script, self.sha, *flags]), \
                    mock.patch.dict(os.environ, {"_CODEX_CLEANUP_STARTUP": str(self.root / leaf)}), \
                    mock.patch("sys.stdin.isatty", return_value=False), contextlib.redirect_stdout(result):
                self.assertEqual(clean.main(), 0)
            self.assertIn(marker, result.getvalue())
            self.assertEqual(before, self.snapshot())
        with self.assertRaises(clean.Stop):
            clean.startup_leaf(self.root, str(self.outside / leaf))
        result = io.StringIO()
        with contextlib.redirect_stdout(result):
            clean.phase("STARTUP")
            clean.stopped(PermissionError(13, "private test path"))
        self.assertEqual(result.getvalue(), "CLEANUP_STOPPED stage=STARTUP code=13\n")

    def test_all_three_exclusive_locks(self):
        for lock in clean.LOCKS:
            path = self.root / lock
            path.touch()
            if os.name == "nt":
                held = clean.win_handle(path, "lock", clean.status(path))
            else:
                import fcntl
                held = path.open("r+b")
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with held, self.assertRaises((OSError, clean.Stop)):
                self.invoke(["RESET"])
            self.assertTrue((self.root / "tmp/a").is_file())
            path.unlink()


if __name__ == "__main__":
    unittest.main(verbosity=2)
