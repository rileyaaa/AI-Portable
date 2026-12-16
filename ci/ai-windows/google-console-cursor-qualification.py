"""Prove caret recovery in Windows when a controlled child renderer exits abruptly.

Opaque login marker and intentionally synthetic agy fixture only. No real
account and no claim about rendering an actual logged-in Google reply.
"""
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
TEST = "tests/test_antigravity_menu.py"
FIXTURE = "ci/ai-windows/fixture-agy.cs"
FIXTURE_BLOB = "421a9c54080519c5b71cea4742ae9b379b0d407d"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "9b229c3d6b17cbc8ad7f50193cb8fa01efce95ec5eb3ef9ada87d06c9f322bb7"
EDITS = {
    "tool/antigravity/menu.py": (
        ("    with contextlib.ExitStack() as cleanup:\n        vt = True", "    with contextlib.ExitStack() as cleanup:\n        # A renderer can leave the shared input caret hidden or restyled if\n        # it exits abnormally. Restore what was there, not a global default.\n        class CursorInfo(ctypes.Structure):\n            _fields_ = [(\"size\", wintypes.DWORD), (\"visible\", wintypes.BOOL)]\n\n        cursor = CursorInfo()\n        if kernel.GetConsoleCursorInfo(handles[1], ctypes.byref(cursor)):\n            cleanup.callback(kernel.SetConsoleCursorInfo, handles[1], ctypes.byref(cursor))\n        vt = True"),
    ),
    "tests/test_antigravity_menu.py": (
        ("    def test_interactive_error_restores_console_before_reprompt(self):", "    def test_console_restores_captured_cursor_before_prompt_or_skips_an_unsupported_console(self):\n        for supported in (True, False):\n            kernel = Mock()\n            kernel.GetConsoleCP.return_value = 936\n            kernel.GetConsoleOutputCP.return_value = 950\n            observed = []\n            def current_cursor(handle, target):\n                self.assertEqual(handle, \"out\")\n                target._obj.size = 47\n                target._obj.visible = 0\n                return supported\n            def restore_cursor(handle, target):\n                observed.append((handle, target._obj.size, target._obj.visible))\n            kernel.GetConsoleCursorInfo.side_effect = current_cursor\n            kernel.SetConsoleCursorInfo.side_effect = restore_cursor\n            with menu.console_modes(kernel, (\"in\", \"out\", \"err\")):\n                self.assertFalse(observed)\n            self.assertEqual(observed, [(\"out\", 47, 0)] if supported else [])\n\n    def test_interactive_error_restores_console_before_reprompt(self):"),
    ),
}
IDENTITIES = {
    "tool/antigravity/menu.py": ("23d595338589bdc00ba567f6918820c2049dd35b", "965ca3fe881079b31d42eca1f71e7d9310cc1f52", "69d79c25b22cb2804440dfac4e6eb8ea274217f2ccd538ca397122d41449f8b7"),
    "tests/test_antigravity_menu.py": ("cb1114756b4abc9354759c786c9a0aa770875744", "ac8e29e14e2021e2a320c9bb01b0fc216d9909ba", "daea66e65508d7c192b8d691d54391a78c4e52cdb5c4c1901ae13a6175941b55"),
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def info(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def candidate(name, raw):
    old, final, digest = IDENTITIES[name]
    check(blob(raw) == old, "exact initial Git source missing")
    nl = b"\r\n" if b"\r\n" in raw else b"\n"
    for a, b in EDITS[name]:
        key = a.encode("utf-8").replace(b"\n", nl)
        check(raw.count(key) == 1, "ambiguous fixture patch")
        raw = raw.replace(key, b.encode("utf-8").replace(b"\n", nl), 1)
    check(blob(raw) == final and info(raw)["sha256"] == digest, "candidate Windows source digest mismatch")
    print(f"CANDIDATE member={name} git={final} sha256={digest}", flush=True)
    return raw


def verify(fixture, host, tool, *, before):
    env = tool["fixture_environment"](host)
    profile = fixture / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    cfg = profile / "menu.json"
    prefs = b'{"model":"","effort":"","mode":"","proxy":"","workspace":".","screen":"default"}'
    cfg.write_bytes(prefs)
    synthetic = profile / "synthetic-login.fixture"
    synthetic.write_bytes(b"inert fixture login marker; no account credentials")
    (profile / "synthetic-console-cursor-error.fixture").touch()
    original = profile / "synthetic-console-cursor-before.fixture"
    actual = profile / "synthetic-console-cursor-after.fixture"
    for f in (original, actual):
        f.unlink(missing_ok=True)

    with tool["Console"](fixture, env, columns=92, codepage=936) as term:
        term.need("AI Portable")
        term.send("G")
        term.need("回车=开始会话")
        term.send("")
        term.need("Google CLI 已退出（代码 39）")
        # The same G is back while the Windows child had flipped the caret.
        term.need("回车=开始会话")
        term.send("4")
        term.need("查看登录状态")
        term.send("5")
        term.need("Google 官方账号已登录。")
        expected = "still-mutated" if before else "restored"
        check(original.read_text(encoding="ascii").endswith(":visible")
              and actual.read_text(encoding="ascii").strip() == expected,
              "native cursor snapshot did not match the expected owned fixture state")
        check(b"https://accounts.google.com/" not in term.text, "a synthetic renderer opened auth")
        term.send("0")
        term.need("AI Portable")
        term.send("0")
        term.finish()
    check(cfg.read_bytes() == prefs and synthetic.read_bytes() == b"inert fixture login marker; no account credentials"
          and not tool["held"](fixture / ".antigravity.instance.lock") and not list(host.iterdir())
          and not any((fixture / "antigravity/tmp").iterdir()), "renderer exit altered settings or left test state outside")
    print("PASS before: real Windows console still has altered cursor after controlled child exit"
          if before else "PASS after: Windows cursor state is restored before the same G status prompt "
                        "without forcing screen mode, touching settings or starting an account", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    stage["public_source"](FIXTURE, FIXTURE_BLOB)
    with tempfile.TemporaryDirectory(prefix="portable-restore-console-cursor-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        fixture, fake = base / "受控的 Windows 畫面", base / "fake-host"
        fixture.mkdir()
        fake.mkdir()
        native["fixture"](fixture, fake, official=False)
        verify(fixture, fake, native, before=True)
        full, archive = base / "official public package source", base / "public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, full)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: info(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "actual source pin before modification")
        exact = (full / PRODUCT).read_bytes()
        check((fixture / PRODUCT).read_bytes().replace(b"\r\n", b"\n") == exact.replace(b"\r\n", b"\n"),
              "synthetic renderer uses a different adapter than the original packaged source")
        changed = candidate(PRODUCT, exact)
        (fixture / PRODUCT).write_bytes(changed)
        verify(fixture, fake, native, before=False)
        (full / PRODUCT).write_bytes(changed)
        files[PRODUCT] = info(changed)
        unit = full / TEST
        unit.parent.mkdir()
        original = subprocess.check_output(["git", "cat-file", "blob", "HEAD:" + TEST], cwd=repo, timeout=20)
        unit.write_bytes(candidate(TEST, original))
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(unit)],
                       cwd=full, stdin=subprocess.DEVNULL, check=True, timeout=90)
        unit.unlink()
        unit.parent.rmdir()
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (full / n).read_bytes())
        (full / CLEANER).write_bytes(rendered)
        files[CLEANER] = info(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](full, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={info(rendered)['sha256']}", flush=True)
    check(not base.exists(), "disposable test directory not reclaimed")
    print("PASS Windows caret teardown under controlled synthetic error; no official post-auth session, artifact or release",
          flush=True)


if __name__ == "__main__":
    main()
