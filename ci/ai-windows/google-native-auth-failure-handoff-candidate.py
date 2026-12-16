"""Test the exact portable candidate after a locally refused native Google sign-in."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
ORIGINAL = "30fd10356dde33a66488520119b6bb5167cefbf8"
EDITS = [["                    say(\"Google 登录程序已完成，但未能确认此便携目录中的登录状态。\"\n                        \"请先回到菜单查看登录状态；不会自动重试授权或退出账号。[AGY-AUTH-STATE]\")\n                    return 2","                    self.explicit_start = True\n                    say(\"Google 登录程序已完成，但未能确认此便携目录中的登录状态。\"\n                        \"请先回到菜单查看登录状态；不会自动重试授权或退出账号。[AGY-AUTH-STATE]\")\n                    return 2"],["            if retry != \"r\":\n                return 1\n\n    def logout(self):","            if retry != \"r\":\n                # Input submitted to the native prompt can leave another\n                # Enter behind. Returning after failure must not start over.\n                self.explicit_start = True\n                return 1\n\n    def logout(self):"]]
UNIT = [["    def test_login_completion_without_verified_state_never_reopens_oauth(self):\n","    def test_google_failed_manual_login_needs_fresh_choice_but_allows_r_retry(self):\n        self.session.save(menu.Preferences())\n        before = self.session.config.read_bytes()\n        prompts, events = [], []\n        answers = iter((\"\", \"\", \"Ｓ\", \"r\", \"\", \"0\"))\n\n        def native(args, **_):\n            events.append(args)\n            if args == [\"login\", \"--status\"]:\n                return 1\n            if args == [\"login\", \"--no-browser\"]:\n                return 7\n            raise AssertionError(\"failed sign-in must never start the interactive CLI\")\n\n        def answer(prompt):\n            prompts.append((prompt, events.count([\"login\", \"--no-browser\"])))\n            return next(answers)\n\n        with (patch(\"builtins.input\", side_effect=answer),\n              patch.object(menu, \"interactive_console\", return_value=True),\n              patch.object(menu, \"hidden_input\", contextlib.nullcontext),\n              patch.object(self.session, \"prepare\"), patch.object(self.session, \"native\", side_effect=native)):\n            self.assertEqual(self.session.guided(), menu.BACK)\n        self.assertEqual([count for _, count in prompts], [1, 1, 1, 2, 3, 3])\n        self.assertIn(\"重新获取授权网址\", prompts[0][0])\n        self.assertIn(\"S=重新开始会话\", prompts[1][0])\n        self.assertIn(\"重新获取授权网址\", prompts[3][0])\n        self.assertEqual(self.session.config.read_bytes(), before)\n\n    def test_login_completion_without_verified_state_never_reopens_oauth(self):\n"],["                  contextlib.redirect_stderr(io.StringIO()) as errors):\n                self.assertEqual(self.session.login(), 2)\n                self.assertIn(\"[AGY-AUTH-STATE]\", errors.getvalue())","                  contextlib.redirect_stderr(io.StringIO()) as errors):\n                self.session.explicit_start = False\n                self.assertEqual(self.session.login(), 2)\n                self.assertTrue(self.session.explicit_start)\n                self.assertIn(\"[AGY-AUTH-STATE]\", errors.getvalue())"]]


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def updated(data, edits):
    for before, after in edits:
        before, after = before.encode("utf-8"), after.encode("utf-8")
        check(data.count(before) == 1, "candidate anchor shifted")
        data = data.replace(before, after, 1)
    return data


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    source = runpy.run_path(str(HERE.with_name("login-probe.py")))
    baseline = runpy.run_path(str(HERE.with_name("google-native-auth-failure-handoff.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-denied-google-handoff-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        root, archive = base / "候選", base / "existing-public.zip"
        stage["download_baseline"](archive)
        members = stage["stage_tree"](archive, root)
        archive.unlink()
        candidate_file = root / PRODUCT
        prior = candidate_file.read_bytes()
        check(blob(prior) == ORIGINAL, "unexpected exact product baseline")
        data = updated(prior, EDITS)
        compile(data, PRODUCT, "exec")
        candidate_file.write_bytes(data)
        members[PRODUCT] = item(data)

        unit_dir = root / "tests"
        unit_dir.mkdir()
        target = unit_dir / "test_antigravity_menu.py"
        original_test = (HERE.parents[2] / "tests" / target.name).read_bytes().replace(b"\r\n", b"\n")
        target.write_bytes(updated(original_test, UNIT))
        subprocess.run([str(root / "tool/python/python.exe"), "-I", "-B", "-X", "utf8", str(target),
                        "GoogleMenuTest.test_google_failed_manual_login_needs_fresh_choice_but_allows_r_retry",
                        "GoogleMenuTest.test_login_completion_without_verified_state_never_reopens_oauth",
                        "GoogleMenuTest.test_google_cancelled_login_requires_an_explicit_choice_after_repeat_enter"],
                       cwd=root, check=True, timeout=25)
        target.unlink()
        unit_dir.rmdir()

        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**members, CLEANER: item(template),
                                         CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in members.items() if k != CLEANER},
                                            lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        members[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(members, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, members)
        for cp in (950, 936):
            host = base / str(cp)
            host.mkdir()
            baseline["qualify"](root, host, win, auth, source, cp=cp, fixed=True)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={members[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=NATIVE_GOOGLE_AUTH_FAILURE_REQUIRES_FRESH_CHOICE; no successful exchange or account", flush=True)


if __name__ == "__main__":
    main()
