"""Focused Google model-settings qualification: a moved workspace is not an auth dependency."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
TEST_FILE = "tests/test_antigravity_menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "84d7f4fd31a8581e4e4a5eaee91846d10d769aaca919d988780ef0827ea9f465"
OLD = "4637a380c4b9ad18510681cada05c781301f31f5"
NEW = "f3a957cc803d10084f6a5778be0841e4cdc126ec"
OLD_TEST = "ab0d5b6f460f9e9625a413edb8f159b7587c7a89"
NEW_TEST = "f968a81a8afb35e5443134e267daf2b97df7b5d2"
EDITS = json.loads(r'''[["    def authorized(self, interactive):\n        # A removed saved directory cannot be repaired by logging in. Explicit\n        # account management is still available via the base work directory.\n        self.require_workspace()\n        status = self.status()","    def authorized(self, interactive):\n        # A removed saved directory cannot be repaired by logging in. Explicit\n        # account management is still available via the base work directory.\n        self.require_workspace()\n        return self.authorized_account(interactive)\n\n    def authorized_account(self, interactive):\n        status = self.status()"],["    def available_models(self):\n        self.require_workspace()\n        self.prepare()\n        env = dict(self.environment(), NO_COLOR=\"1\", TERM=\"dumb\")\n        # Use the bundled CLI's public listing, not a prompt, private API or key.\n","    def available_models(self):\n        # The available slugs belong to the Google account, not to a project.\n        # Use the same package work root as the short account commands, even\n        # when the saved project has moved. Actual sessions still require it.\n        ordinary(self.base)\n        self.prepare()\n        env = dict(self.environment(), NO_COLOR=\"1\", TERM=\"dumb\", ANTIGRAVITY_PORTABLE_WORK=str(self.base))\n        # Use the bundled CLI's public listing, not a prompt, private API or key.\n"],["*self.account_args([\"models\"])], cwd=self.work, env=env,","*self.account_args([\"models\"])], cwd=self.base, env=env,"],["                elif action == \"2\":\n                    if self.authorized(True) == 0:\n                        self.save(replace(self.prefs, model=self.model_choice(), effort=\"\"))","                elif action == \"2\":\n                    if self.authorized_account(True) == 0:\n                        self.save(replace(self.prefs, model=self.model_choice(), effort=\"\"))"],["                elif action == \"8\":\n                    if self.authorized(True) == 0:\n                        self.save(replace(prefs, model=self.model_choice(), effort=\"\"))","                elif action == \"8\":\n                    if self.authorized_account(True) == 0:\n                        self.save(replace(prefs, model=self.model_choice(), effort=\"\"))"]]''')
TEST_EDITS = json.loads(r'''[["    def test_g_proxy_and_defaults_before_reselecting_a_moved_project(self):","    def test_g_model_catalog_is_account_scoped_without_allowing_a_session_after_move(self):\n        menu.Preferences(\"demo-low\", \"\", \"plan\", \"http://127.0.0.1:1080\",\n                         \"removed\", \"never\").save(self.session.config)\n        stale = menu.Session(self.root, self.home, self.work)\n        listed = b\"demo-low    Demo (Low)\\ndemo-high   Demo (High)\\n\"\n        with (patch.object(menu, \"interactive_console\", return_value=True),\n              patch.object(stale, \"status\", return_value=0) as status,\n              patch.object(stale, \"prepare\"),\n              patch.object(stale, \"native\") as native,\n              patch.object(menu.subprocess, \"run\", return_value=Mock(returncode=0, stdout=listed)) as run,\n              patch(\"builtins.input\", side_effect=[\"2\", \"2\", \"2\", \"\", \"0\"])):\n            self.assertEqual(stale.guided(settings=True), menu.BACK)\n        status.assert_called_once()\n        native.assert_not_called()\n        self.skill_sync.assert_not_called()\n        run.assert_called_once()\n        self.assertEqual(run.call_args.args[0], [str(stale.exe), \"models\"])\n        self.assertEqual(run.call_args.kwargs[\"cwd\"], self.work)\n        self.assertEqual(run.call_args.kwargs[\"env\"][\"ANTIGRAVITY_PORTABLE_WORK\"], str(self.work))\n        self.assertEqual(menu.Preferences.read(stale.config),\n                         menu.Preferences(\"demo-high\", \"\", \"plan\", \"http://127.0.0.1:1080\",\n                                          \"removed\", \"never\"))\n        self.assertIn(\"请在菜单按 W\", sys.stderr.getvalue())\n        self.assertFalse((self.work / \"removed\").exists())\n\n    def test_g_proxy_and_defaults_before_reselecting_a_moved_project(self):"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw, old, new, edits):
    check(blob(raw) == old, "previous source identity changed")
    src = raw.decode("utf-8")
    for before, after in edits:
        check(src.count(before) == 1, "reviewed patch anchor changed")
        src = src.replace(before, after, 1)
    result = src.encode("utf-8")
    check(blob(result) == new, "reviewed patch identity changed")
    return result


def preferences(root, *, model, proxy):
    old, moved = root / "work/原项目", root / "work/已搬移"
    old.mkdir(parents=True, exist_ok=True)
    (old / "fixture.txt").write_bytes(b"unchanged")
    old.rename(moved)
    path = root / "antigravity/home/menu.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = dict(model=model, effort="", mode="plan", proxy=proxy, workspace=old.name, screen="never")
    original = json.dumps(saved, ensure_ascii=False).encode("utf-8")
    path.write_bytes(original)
    return old, moved, path, saved, original


def legacy(helpers, root, env):
    with helpers["Console"](root, env, columns=125, codepage=950) as ui:
        ui.need("AI Portable")
        ui.send("G")
        ui.need("[W] 原工作目录已移动")
        ui.send("2")
        ui.need("请在菜单按 W 重新选择")
        check(b"https://accounts.google.com/" not in ui.text, "old menu unexpectedly reached account login")
        ui.send("0")
        ui.need("AI Portable")
        ui.send("0")
        ui.finish()
    print("GOOGLE_MOVED_MODEL baseline=account_selection_wrongly_blocked_by_project", flush=True)


def real(helpers, auth, root, env):
    with helpers["Console"](root, env, columns=512, codepage=936) as ui:
        ui.need("AI Portable")
        ui.send("G")
        ui.need("[W] 原工作目录已移动")
        ui.send("2")
        ui.need("粘贴时此窗口不回显字符")
        ui.need_google_link(auth["has_google_signin_url"])
        ui.send("\x1a")
        ui.need("[AGY-AUTH-CANCEL]")
        ui.need("S=重新开始会话")
        ui.send("4")
        ui.need("新会话")
        ui.send("1")
        ui.need("请在菜单按 W 重新选择")
        ui.need("选择 [1]")
        ui.send("0")
        ui.need("AI Portable")
        ui.send("2")
        ui.need("[AGY-WORK-RESELECT]")
        ui.need("AI Portable")
        ui.send("0")
        ui.finish()
    print("GOOGLE_MOVED_MODEL native_windows official_manual_challenge=visible cancellation=normal "
          "session_entry=still_requires_original_work", flush=True)


def synthetic(helpers, root, host, data):
    helpers["fixture"](root, host, official=False)
    (root / PRODUCT).write_bytes(data)
    old, moved, path, saved, original = preferences(root, model="fixture-low", proxy="http://127.0.0.1:1080")
    profile = path.parent
    sentinel = profile / "synthetic-login.fixture"
    sentinel.write_bytes(b"fixture only; not an account")
    (profile / "synthetic-print-selector.fixture").touch()
    env = helpers["fixture_environment"](host)
    with helpers["Console"](root, env, columns=120, codepage=950) as ui:
        ui.need("AI Portable")
        ui.send("G")
        ui.need("[W] 原工作目录已移动")
        ui.send("2")
        ui.need("Fixture Model")
        ui.send("２")
        ui.need("较快 (low)")
        ui.send("２")
        ui.need("已保存设置")
        ui.send("")
        ui.need("请在菜单按 W 重新选择")
        ui.send("0")
        ui.need("AI Portable")
        ui.send("0")
        ui.finish()
        check(b"FIXTURE_SESSION" not in ui.text and b"FIXTURE_MANUAL_AUTH_READY" not in ui.text,
              "catalog opened a session or tried to authenticate an already available account")
    saved["model"] = "fixture-high"
    check(json.loads(path.read_bytes()) == saved and sentinel.read_bytes() == b"fixture only; not an account" and
          (profile / "synthetic-print-catalog.fixture").read_bytes() == b"1" and not old.exists() and
          (moved / "fixture.txt").read_bytes() == b"unchanged" and not list(host.iterdir()),
          "exact model selection, one query, project and account preservation")
    print("GOOGLE_MOVED_MODEL synthetic_windows effort=advertised_high available_catalog=1 "
          "inherits_proxy workspace_preference=preserved no_session", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    new_tests = candidate(stage["public_source"](TEST_FILE, OLD_TEST), OLD_TEST, NEW_TEST, TEST_EDITS)
    with tempfile.TemporaryDirectory(prefix="agy-model-catalog-after-work-move-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "原生 便携包", base / "native-host", base / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "original package inventory differs")
        source = root / PRODUCT
        data = candidate(source.read_bytes(), OLD, NEW, EDITS)
        env = helpers["fixture_environment"](host)
        old, moved, path, _, raw = preferences(root, model="", proxy="http://127.0.0.1:1")
        legacy(helpers, root, env)
        source.write_bytes(data)
        files[PRODUCT] = item(data)
        real(helpers, auth, root, env)
        check(path.read_bytes() == raw and not old.exists() and (moved / "fixture.txt").read_bytes() == b"unchanged" and
              not list(path.parent.rglob("*oauth-token*")) and not list(host.iterdir()),
              "native preauthorization work changed preferences, token slots, project or other host")
        # Only clear the two fixture entries before immutable package validation.
        path.unlink()
        (moved / "fixture.txt").unlink()
        moved.rmdir()
        probe, probe_host = base / "合成目录", base / "fixture-host"
        probe.mkdir()
        probe_host.mkdir()
        synthetic(helpers, probe, probe_host, data)

        unit = base / "unit"
        (unit / PRODUCT).parent.mkdir(parents=True)
        (unit / PRODUCT).write_bytes(data)
        (unit / TEST_FILE).parent.mkdir()
        (unit / TEST_FILE).write_bytes(new_tests)
        cases = ["test_g_model_catalog_is_account_scoped_without_allowing_a_session_after_move",
                 "test_interactive_start_twice_only_prompts_for_first_google_login",
                 "test_select_proxy_model_and_tier_restart_without_manual_input",
                 "test_g_proxy_and_defaults_before_reselecting_a_moved_project",
                 "test_google_list_is_live_private_and_follows_selected_proxy",
                 "test_missing_workspace_does_not_lock_out_account_or_redirect_tasks"]
        executed = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(unit / TEST_FILE),
                                   *("GoogleMenuTest." + case for case in cases)],
                                  cwd=unit, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=25)
        check(executed.returncode == 0 and b"Ran 6 tests" in executed.stdout, "targeted Windows unit cases failed")
        print("GOOGLE_MOVED_MODEL unit=6_passed", flush=True)
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']} test_git={blob(new_tests)}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=MOVED_GOOGLE_ACCOUNT_CATALOG; original Windows manual challenge; synthetic model selection only")


if __name__ == "__main__":
    main()
