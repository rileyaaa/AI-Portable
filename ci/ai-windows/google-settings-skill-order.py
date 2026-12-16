"""Qualify model-independent Google G and shared skill startup on actual Windows."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "adb9f9892c9f32782dfb36172a245d3f268516a0ee522a44aa5ad9091c38b81d"
PATCHES = {
    "run-antigravity.ps1": (
        ("    param([string[]]$Arguments)", "    param([string[]]$Arguments)\n    # G, the unconfigured chooser, and account/status menu entries do not\n    # use shared skills. The adapter still requires a successful sync before\n    # launching an actual session from either menu.\n    if ($Arguments.Count -eq 0 -or\n        ($Arguments.Count -eq 1 -and $Arguments[0] -ceq '--antigravity-menu')) { return $false }"),
    ),
    "tool/antigravity/menu.py": (
        ("    def start(self, args):\n", "    def prepare_menu_skills(self):\n        \"\"\"Use the same packaged helper, only when a menu is about to start work.\"\"\"\n        helper = self.root / \"tool/antigravity-skills.py\"\n        python = self.root / \"tool/python/python.exe\"\n        ordinary(helper)\n        ordinary(python)\n        if not helper.is_file() or not python.is_file():\n            raise PortableError(\"缺少便携技能组件，请重新解压完整便携包。[AGY-SKILLS-START]\")\n        # The helper receives the original, already isolated adapter environment,\n        # not model/proxy overrides. Do not let it read menu or login input.\n        try:\n            result = subprocess.run([str(python), \"-I\", \"-B\", \"-X\", \"utf8\", str(helper), str(self.home)],\n                                    cwd=self.root, stdin=subprocess.DEVNULL, timeout=VERIFY_SECONDS,\n                                    creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0))\n        except subprocess.TimeoutExpired:\n            raise PortableError(\"同步共享技能超时，Google 会话未启动；处理后可在此菜单重试。[AGY-SKILLS-START]\") from None\n        if result.returncode:\n            raise PortableError(\"无法同步共享技能，Google 会话未启动；处理后可在此菜单重试。[AGY-SKILLS-START]\")\n\n    def start(self, args):\n"),
        ("        if not self.confirm_start_settings():\n            return None\n        status = self.authorized(True)", "        if not self.confirm_start_settings():\n            return None\n        self.require_workspace()\n        self.prepare_menu_skills()\n        status = self.authorized(True)"),
        ("                        if self.confirm_start_settings() and self.authorized(False) == 0:\n                            return self.native(session_args(argv, prefs))", "                        if self.confirm_start_settings():\n                            self.require_workspace()\n                            self.prepare_menu_skills()\n                            if self.authorized(False) == 0:\n                                return self.native(session_args(argv, prefs))"),
    ),
}
IDENTITIES = {
    "run-antigravity.ps1": ("3b0484a5122d4097403681c47d333dc5343ce083", "4da47e592dcd82d3998a4a1f54e04636ce2617a0", "ae3269d91f8555565d851b546a9c3b38da7a33af973dd4bc2baece3004a10391"),
    "tool/antigravity/menu.py": ("f7304ef1bb027216dcfe58a0bcf91ea52d71843c", "ccd883fabf2e260ace55c2dc673a9963c42ed49b", "82cbf927c694a15841d08f5945fc155765d8bf1eeca6266ea06b47f4fdd79b82"),
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def info(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def normalize(data, text):
    raw = text.encode("utf-8")
    return raw.replace(b"\n", b"\r\n") if b"\r\n" in data else raw


def change(root, files):
    for name, edits in PATCHES.items():
        path = root / name
        data = path.read_bytes()
        old, new, expected = IDENTITIES[name]
        check(blob(data) == old, "exact separate old product required")
        for original, replacement in edits:
            needle = normalize(data, original)
            check(data.count(needle) == 1, "candidate insertion must be exact")
            data = data.replace(needle, normalize(data, replacement), 1)
        check(blob(data) == new and info(data)["sha256"] == expected, "unexpected materialized product candidate")
        path.write_bytes(data)
        files[name] = info(data)
        print(f"CANDIDATE member={name} git={new} sha256={expected}", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows required")
    repo = HERE.parents[2]
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    baseline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = baseline["public_source"](CLEANER, baseline["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-g-skill-prerequisite-", dir=os.environ["RUNNER_TEMP"]) as directory:
        base = Path(directory).resolve()
        host, archive, root = base / "host-sentinel", base / "public.zip", base / "便携 G 恢复"
        host.mkdir()
        env = native["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        baseline["download_baseline"](archive)
        files = baseline["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: info(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "runner must start with exact old owner inventory")
        if sys.argv[1:] == ["--pins-only"]:
            change(root, files)
            print("Previously observed real Windows A/B not repeated; running exact fixtures and inventory only", flush=True)
        else:
            shared, saved = root / "home/skills", base / "untouched-original-skills"
            profile = root / "antigravity/home"
            prefs = profile / "menu.json"
            skill_state = profile / ".portable-skills.json"
            source = b"---\nname: windows-menu-order\ndescription: Normal test-owned skill\n---\n"
            collision = b"ordinary file temporarily at the shared folder name; not executable"
            shared.rename(saved)
            shared.write_bytes(collision)

            def invoke(args, data=b""):
                return subprocess.run([str(native["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                                      cwd=root, env=env, input=data, capture_output=True, timeout=75)

            def merged(result):
                return result.stdout + result.stderr

            old = invoke(("--antigravity-menu",), b"0\r\n")
            check(old.returncode != 0 and b"Antigravity skill discovery failed" in merged(old)
                  and "Google 设置".encode() not in merged(old) and shared.read_bytes() == collision
                  and not prefs.exists() and not skill_state.exists(), "old exact G recovery failure did not reproduce")
            print("PASS before: an occupied skill-folder name prevented G from opening; preference cannot be saved", flush=True)

            change(root, files)

            # Actual BAT chooser and ConPTY, in the same profile after the
            # ordinary collision. No model command or auth code is ever submitted.
            with native["Console"](root, env, columns=110, codepage=950) as term:
                term.need("AI Portable")
                term.send("2")
                term.need("请先按 G 配置并保存")
                term.need("AI Portable")
                term.send("G")
                term.need("保存默认模型")
                term.send("1")
                term.need("本地代理（仅 Google CLI")
                term.send("2")
                term.need("1080")
                term.send("11980")
                term.need("已保存设置")
                term.need("回车=开始会话")
                term.send("")
                term.need("[AGY-SKILLS-START]")
                term.need("Google 设置")
                term.send("4")
                term.need("查看登录状态")
                term.send("5")
                term.need("尚未登录 Google 官方账号")
                term.send("0")
                term.need("AI Portable")
                term.send("0")
                term.finish()
                check(b"https://accounts.google.com/" not in term.text and b"[AGY-AUTH-EXIT]" not in term.text,
                      "blocked startup did not stay before authorization")
            original = prefs.read_bytes()
            check(json.loads(original)["proxy"] == "http://127.0.0.1:11980" and shared.read_bytes() == collision
                  and not skill_state.exists() and not list(profile.rglob("*oauth-token*")),
                  "G did not persist the requested port without changing skill or account data")
            print("PASS after: actual CP950 G saves proxy and reads native login status; "
                  "the failing skill sync blocks work before Google auth, not the menu or settings", flush=True)

            # Release only the fixture's conflicting file. Use an ordinary guide
            # first to prove the adapter still invokes real, bundled skill sync.
            shared.unlink()
            saved.rename(shared)
            guide = shared / "menu-order-test/SKILL.md"
            guide.parent.mkdir()
            guide.write_bytes(source)
            first = invoke(("--antigravity-menu",), b"0\r\n")
            check(first.returncode == 0 and not skill_state.exists(), "merely opening G still copies guides")
            normal = invoke((), b"1\r\n0\r\n")
            options = list((profile / ".gemini/config/skills").glob("*/SKILL.md"))
            check(normal.returncode == 0 and "尚未登录".encode() in merged(normal)
                  and b"https://accounts.google.com/" not in merged(normal)
                  and skill_state.is_file() and any(b"Normal test-owned skill" in p.read_bytes() for p in options)
                  and prefs.read_bytes() == original and guide.read_bytes() == source
                  and not list(host.iterdir()) and not list(profile.rglob("*oauth-token*"))
                  and not any((root / "antigravity/tmp").iterdir()),
                  "repaired start did not publish guides, preserve setup, or stay unsigned-in")
            guide.unlink()
            guide.parent.rmdir()
            print("PASS normal start after ordinary directory recovery: actual package skill appears before native "
                  "signed-out handling; saved preferences, isolated profile, and temporary cleanup preserved", flush=True)
        units = root / "tests/test_antigravity_menu.py"
        units.parent.mkdir(exist_ok=True)
        # The checkout can use Windows CRLF; authoritative tests use exact Git bytes.
        original_tests = subprocess.check_output(["git", "cat-file", "blob", "HEAD:tests/test_antigravity_menu.py"],
                                                 cwd=repo, timeout=20)
        for old, new in (("        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))", "        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))\n        self.skill_sync = self.enterContext(patch.object(menu.Session, \"prepare_menu_skills\", autospec=True))"), ("    def test_interactive_start_twice_only_prompts_for_first_google_login", "    def test_google_settings_can_be_saved_while_session_skill_sync_is_unavailable(self):\n        self.skill_sync.side_effect = menu.PortableError(\"skills unavailable [AGY-SKILLS-START]\")\n        with (patch.object(self.session, \"authorized\", side_effect=AssertionError(\"no auth on blocked start\")),\n              patch.object(self.session, \"native\", side_effect=AssertionError(\"no session or catalog\")),\n              patch(\"builtins.input\", side_effect=[\"1\", \"2\", \"11080\", \"\", \"0\"])):\n            self.assertEqual(self.session.guided(settings=True), menu.BACK)\n        self.assertEqual(menu.Preferences.read(self.session.config).proxy, \"http://127.0.0.1:11080\")\n        self.skill_sync.assert_called_once_with(self.session)\n        self.assertIn(\"[AGY-SKILLS-START]\", sys.stderr.getvalue())\n        reopened = menu.Session(self.root, self.home, self.work)\n        self.skill_sync.side_effect = None\n        with (patch.object(reopened, \"native\", side_effect=[0, 0]) as native,\n              patch.object(menu, \"interactive_console\", return_value=True)):\n            self.assertEqual(reopened.guided(), 0)\n            self.assertEqual(native.call_args_list[0].args[0], [\"login\", \"--status\"])\n        self.assertEqual(self.skill_sync.call_count, 2)\n\n    def test_interactive_start_twice_only_prompts_for_first_google_login")):
            start = normalize(original_tests, old)
            check(original_tests.count(start) == 1, "unexpected Google menu test fixture")
            original_tests = original_tests.replace(start, normalize(original_tests, new), 1)
        check(blob(original_tests) == "ecf34f2487f327fab4de339df3d4f1efd402c734", "unexpected candidate tests")
        units.write_bytes(original_tests)
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(units)], cwd=root,
                       stdin=subprocess.DEVNULL, timeout=90, check=True)
        units.unlink()
        units.parent.rmdir()
        updated = packer["render_cleaner"]({n:v for n,v in files.items() if n != CLEANER},
                                          lambda n: template if n == CLEANER else (root/n).read_bytes())
        (root / CLEANER).write_bytes(updated)
        files[CLEANER] = info(updated)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        baseline["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={info(updated)['sha256']}", flush=True)
    check(not base.exists(), "Windows test owned scratch reclaimed")
    print("PASS disposable official Windows test: no real login, no generated package archive or artifact", flush=True)


if __name__ == "__main__":
    main()
