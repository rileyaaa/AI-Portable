"""Qualify read-only local Google history after an ordinary workspace move."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "eb28cbaaac225e82ec91346cd9402415e858dec5ffa6f5efaadbe973b396e26e"
PRODUCT = "tool/antigravity/menu.py"
TEST = "tests/test_antigravity_menu.py"
PATCHES = {
    "tool/antigravity/menu.py": (
        ("def session_args(args, prefs, *, interactive_display=False):\n", "def read_only_history(args):\n    \"\"\"Keep the app-profile listing separate from workspace-scoped resumption.\"\"\"\n    if args[:1] != [\"conversations\"]:\n        return False\n    if args[1:] in ([\"--help\"], [\"-h\"]):\n        return True\n    if args[1:2] != [\"list\"]:\n        return False\n    rest = args[2:]\n    if rest in ([\"--help\"], [\"-h\"]):\n        return True\n    # Same supported list forms as Test-AntigravityNeedsSkillSync in the\n    # PowerShell adapter. No maintenance action may borrow the fallback cwd.\n    i = 0\n    while i < len(rest):\n        item = rest[i]\n        if re.fullmatch(r\"--(?:sort=(?:size|age)|limit=[0-9]+)\", item):\n            i += 1\n            continue\n        if i + 1 < len(rest) and (\n                item == \"--sort\" and rest[i + 1] in (\"size\", \"age\")\n                or item == \"--limit\" and re.fullmatch(r\"[0-9]+\", rest[i + 1])):\n            i += 2\n            continue\n        return False\n    return True\n\n\ndef session_args(args, prefs, *, interactive_display=False):\n"),
        ("        # Account management and version checks do not require a live project.\n        # Never silently redirect a task or a resume to a different workspace.\n        independent = args[:1] in ([\"login\"], [\"logout\"]) or (len(args) == 1 and args[0] in HELP_FLAGS)", "        # Account management, version checks, and the official profile-wide\n        # read-only list do not require a live project. A resume still does.\n        independent = (args[:1] in ([\"login\"], [\"logout\"]) or\n                       (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_history(args))"),
        ("                    if self.native([\"conversations\", \"list\"]) == 0:\n                        session_id = input", "                    if self.native([\"conversations\", \"list\"]) == 0:\n                        # Showing local IDs still helps after a move. Don't\n                        # invite a resume until the user has reselected work.\n                        self.require_workspace()\n                        session_id = input"),
    ),
    "tests/test_antigravity_menu.py": (
        ("    def test_moved_project_is_rejected_before_a_relative_setting_is_opened(self):", "    def test_missing_workspace_allows_only_read_only_profile_history(self):\n        menu.Preferences(workspace=\"removed\").save(self.session.config)\n        stale = menu.Session(self.root, self.home, self.work)\n        with (patch.object(stale, \"prepare\"),\n              patch.object(menu.subprocess, \"run\", return_value=Mock(returncode=0)) as run):\n            allowed = ([\"conversations\", \"list\"], [\"conversations\", \"--help\"],\n                       [\"conversations\", \"list\", \"--help\"],\n                       [\"conversations\", \"list\", \"--sort\", \"age\", \"--limit=0\"],\n                       [\"conversations\", \"list\", \"--sort=size\", \"--limit\", \"7\"])\n            for argv in allowed:\n                with self.subTest(argv=argv):\n                    self.assertEqual(stale.dispatch(argv), 0)\n                    self.assertEqual(run.call_args.args[0], [str(stale.exe), *argv])\n                    self.assertEqual(run.call_args.kwargs[\"cwd\"], self.work)\n                    self.assertEqual(run.call_args.kwargs[\"env\"][\"ANTIGRAVITY_PORTABLE_WORK\"], str(self.work))\n            for argv in ([\"conversations\", \"clean\", \"--help\"],\n                         [\"conversations\", \"list\", \"--sort\"],\n                         [\"conversations\", \"list\", \"--limit=no\"],\n                         [\"--conversation\", \"test-id\"]):\n                with self.subTest(argv=argv), self.assertRaisesRegex(menu.PortableError, \"按 W\"):\n                    stale.dispatch(argv)\n            self.assertEqual(run.call_count, len(allowed))\n\n    def test_history_menu_with_moved_workspace_lists_ids_without_asking_to_resume(self):\n        menu.Preferences(workspace=\"removed\").save(self.session.config)\n        stale = menu.Session(self.root, self.home, self.work)\n        with (patch.object(stale, \"native\", return_value=0) as run,\n              patch(\"builtins.input\", side_effect=[\"3\", \"0\"]) as prompts):\n            self.assertEqual(stale.menu(), menu.BACK)\n            self.assertTrue(all(\"会话 ID\" not in args[0] for args, _ in prompts.call_args_list))\n        run.assert_called_once_with([\"conversations\", \"list\"])\n        self.skill_sync.assert_not_called()\n        self.assertEqual(menu.Preferences.read(stale.config).workspace, \"removed\")\n\n    def test_moved_project_is_rejected_before_a_relative_setting_is_opened(self):"),
    ),
}
IDENTITIES = {
    "tool/antigravity/menu.py": ("ccd883fabf2e260ace55c2dc673a9963c42ed49b", "6cb50c0c290b1c486017efde0a61f92e5894739b", "a32bcbf43e5c3d679fdb3acd85640616b4b1befb90d5a97c8b13321cf6eb0109"),
    "tests/test_antigravity_menu.py": ("ecf34f2487f327fab4de339df3d4f1efd402c734", "91168b3266dbbdb1445a4e141cdcc8cfeda36d41", "dcad0b3105172b0993ceb51895259012d2d396e84d87b20d30c0e13d2e36065d"),
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def info(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(path, data):
    old, new, digest = IDENTITIES[path]
    check(git_blob(data) == old, "unexpected baseline file")
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    for before, after in PATCHES[path]:
        previous = before.encode("utf-8").replace(b"\n", newline)
        check(data.count(previous) == 1, "qualification edit became ambiguous")
        data = data.replace(previous, after.encode("utf-8").replace(b"\n", newline), 1)
    check(git_blob(data) == new and info(data)["sha256"] == digest, "candidate exact hash mismatch")
    print(f"CANDIDATE member={path} git={new} sha256={digest}", flush=True)
    return data


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows required")
    repo = HERE.parents[2]
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-moved-history-", dir=os.environ["RUNNER_TEMP"]) as scratch:
        base = Path(scratch).resolve()
        root, archive, host = base / "便携 本機歷史", base / "public.zip", base / "ambient-host"
        host.mkdir()
        env = native["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        env["NO_COLOR"] = "1"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: info(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "baseline is not the reviewed current package")
        profile = root / "antigravity/home"
        profile.mkdir(parents=True, exist_ok=True)
        config = profile / "menu.json"
        prefs = {"model": "", "effort": "", "mode": "", "proxy": "http://127.0.0.1:1",
                 "workspace": "初始 專案", "screen": "always"}
        config.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
        config_raw = config.read_bytes()
        work = root / "work"
        work.mkdir(exist_ok=True)
        current, moved = work / prefs["workspace"], work / "搬移後 專案"
        current.mkdir()
        guard = bytes(range(12))
        (current / "test-owned-project.bin").write_bytes(guard)

        def invoke(*args):
            result = subprocess.run([str(native["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                                    cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            return result.returncode, result.stdout, result.stderr

        def history_line(raw):
            # No real history input. Report only the fixed default native
            # list text internally, not arbitrary runner transcripts.
            return next((line.strip() for line in raw.splitlines()
                         if len(line) < 85 and re.fullmatch(rb"[ -~]*\b(conversations?|sessions?)\b[ -~]*", line, re.I)),
                        b"")

        rc, stdout, stderr = invoke("conversations", "list")
        expected = history_line(stdout + b"\n" + stderr)
        check(rc == 0 and expected and b"https://accounts.google.com/" not in stdout + stderr,
              "expected native history control in existing ordinary workspace")
        current.rename(moved)
        rc, stdout, stderr = invoke("conversations", "list")
        reminder = "请在菜单按 W 重新选择"
        check(rc == 2 and reminder.encode() in stdout + stderr and expected not in stdout + stderr
              and config.read_bytes() == config_raw, "old product did not demonstrate history loss after a workspace move")
        print("PASS before: original Windows Google list works, then stops before displaying local IDs "
              "when only its saved workspace directory is moved", flush=True)

        product = root / PRODUCT
        data = candidate(PRODUCT, product.read_bytes())
        product.write_bytes(data)
        files[PRODUCT] = info(data)
        for args in (("conversations", "list"), ("conversations", "list", "--sort", "age", "--limit=0")):
            rc, stdout, stderr = invoke(*args)
            check(rc == 0 and expected in stdout + stderr and b"https://accounts.google.com/" not in stdout + stderr,
                  "candidate did not read the same original profile-wide history receipt")
        rc, stdout, stderr = invoke("--conversation", "unneeded-test-id")
        check(rc == 2 and reminder.encode() in stdout + stderr and b"https://accounts.google.com/" not in stdout + stderr,
              "resume did not keep its required saved workspace validation")
        check(config.read_bytes() == config_raw and not current.exists()
              and (moved / "test-owned-project.bin").read_bytes() == guard
              and not list(profile.rglob("*oauth-token*")),
              "reading profile history or refusing resume changed user data")
        print("PASS after: actual 1.5.29 read-only list and sort work from the package after a move; "
              "explicit resume does not fall back, reauthorize, or change workspace preferences", flush=True)

        with native["Console"](root, env, columns=115, codepage=936) as term:
            term.need("AI Portable")
            term.send("G")
            term.need("[W] 原工作目录已移动")
            term.send("4")
            term.need("历史会话")
            term.send("3")
            term.need(expected.decode("ascii"))
            term.need(reminder)
            term.need("选择 [1]")
            check("要继续的会话 ID".encode() not in term.text and b"https://accounts.google.com/" not in term.text,
                  "unavailable workspace asked for a resume or authorization")
            term.send("W")
            term.need("work 下的项目目录")
            term.send(moved.name)
            term.need("已保存设置")
            term.send("0")
            term.need("AI Portable")
            term.send("0")
            term.finish()
        check(json.loads(config.read_bytes()) == {**prefs, "workspace": moved.name}
              and (moved / "test-owned-project.bin").read_bytes() == guard
              and not current.exists() and not list(host.iterdir())
              and not list(profile.rglob("*oauth-token*")) and not any((root / "antigravity/tmp").iterdir()),
              "only explicit W should change the saved project, not profile data or temporary artifacts")
        print("PASS actual CP936 G history offers W before resume, and only explicit W updates the saved path", flush=True)

        unit = root / TEST
        unit.parent.mkdir(exist_ok=True)
        src = subprocess.check_output(["git", "cat-file", "blob", "HEAD:" + TEST], cwd=repo, timeout=20)
        unit.write_bytes(candidate(TEST, src))
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(unit)], cwd=root,
                       stdin=subprocess.DEVNULL, timeout=90, check=True)
        unit.unlink()
        unit.parent.rmdir()
        updated = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                          lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(updated)
        files[CLEANER] = info(updated)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={info(updated)['sha256']}", flush=True)
    check(not base.exists(), "runner-owned scratch not reclaimed")
    print("PASS disposable Windows verification; no account, real history, uploaded artifact or new archive", flush=True)


if __name__ == "__main__":
    main()
