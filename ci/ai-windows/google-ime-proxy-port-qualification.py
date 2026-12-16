"""Qualify Google G proxy selection through actual Windows native use."""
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
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "9be5d312b6370c2041cca4378e08497e57882b837d4a3aab1a9920e89641a753"
EDITS = {
    "tool/antigravity/menu.py": (
        ("            value = input(\"端口或完整代理地址（回车=http://127.0.0.1:1080，0=返回）> \").strip() or \"1080\"", "            value = input(\"端口或完整代理地址（回车=http://127.0.0.1:1080，0=返回）> \").strip() or \"1080\"\n            # Fold only a bare IME-entered port (or the cancel key), not URLs.\n            if re.fullmatch(r\"[0-9０-９]{1,5}\", value):\n                value = menu_key(value)"),
    ),
    "tests/test_antigravity_menu.py": (
        ("    def test_failed_tui_returns_to_settings_without_restarting_or_forgetting_login(self):", "    def test_proxy_ime_port_preserves_url_validation_and_cancel_semantics(self):\n        prefs = menu.Preferences(proxy=\"http://127.0.0.1:11880\")\n        self.session.save(prefs)\n        before = self.session.config.read_bytes()\n        with patch(\"builtins.input\", side_effect=[\"1\", \"2\", \"０\", \"0\"]):\n            self.assertEqual(self.session.guided(settings=True), menu.BACK)\n        self.assertEqual(self.session.config.read_bytes(), before)\n        with patch(\"builtins.input\", side_effect=[\"1\", \"2\", \"６５５３６\",\n                                                  \"http://localhost:１０８０\", \"１２3４５\", \"0\"]):\n            self.assertEqual(self.session.guided(settings=True), menu.BACK)\n        updated = menu.Preferences.read(self.session.config)\n        self.assertEqual(updated, menu.replace(prefs, proxy=\"http://127.0.0.1:12345\"))\n\n    def test_failed_tui_returns_to_settings_without_restarting_or_forgetting_login(self):"),
    ),
}
IDENTITIES = {
    "tool/antigravity/menu.py": ("d2c8b20ef5a8bd5608a399460665ae1a6247864a", "23d595338589bdc00ba567f6918820c2049dd35b", "f082317d1da69aab59873d35712f87c944b07f9b2f477100bcdd53ec54c529f0"),
    "tests/test_antigravity_menu.py": ("c73c78cae32e113eabc2e5cfa420995bab913071", "cb1114756b4abc9354759c786c9a0aa770875744", "7cab01025d23b1fd4a507efeeb5f8ed60c72561a2d69d322e50348814cc30275"),
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def githash(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(name, raw):
    previous, final, sha = IDENTITIES[name]
    check(githash(raw) == previous, "qualification did not start from exact public bytes")
    nl = b"\r\n" if b"\r\n" in raw else b"\n"
    for before, after in EDITS[name]:
        old = before.encode("utf-8").replace(b"\n", nl)
        check(raw.count(old) == 1, "qualification edit ambiguous")
        raw = raw.replace(old, after.encode("utf-8").replace(b"\n", nl), 1)
    check(githash(raw) == final and identity(raw)["sha256"] == sha, "candidate exact bytes differ")
    print(f"CANDIDATE member={name} git={final} sha256={sha}", flush=True)
    return raw


def configure(terminal):
    terminal.send("1")
    terminal.need("本地代理（仅 Google CLI")
    terminal.send("2")
    terminal.need("端口或完整代理地址")


def exit_picker(terminal):
    terminal.send("0")
    terminal.need("AI Portable")
    terminal.send("0")
    terminal.finish()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    old = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    loopback = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = old["public_source"](CLEANER, old["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-proxy-port-ime-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        b = Path(tmp).resolve()
        root, archive, host = b / "便携 自訂代理", b / "public.zip", b / "host-sentinel"
        host.mkdir()
        old["download_baseline"](archive)
        files = old["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identity(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "not the exact reviewed baseline package")
        environment = helpers["fixture_environment"](host)
        environment.pop("OPENAI_API_KEY", None)
        prefs = root / "antigravity/home/menu.json"
        profile = prefs.parent
        with loopback["rejecting_proxy"]() as (proxy, armed, hit):
            port = proxy.rsplit(":", 1)[-1]
            wide = port.translate(str.maketrans("0123456789", "０１２３４５６７８９"))
            # Same code page, package, listener and input before and after.
            with helpers["Console"](root, environment, columns=115, codepage=936) as t:
                t.need("AI Portable")
                t.send("G")
                t.need("保存默认模型")
                configure(t)
                t.send(wide)
                t.need("请输入 1 到 65535 的端口")
                t.need("端口或完整代理地址")
                t.send("０")
                t.need("请输入 1 到 65535 的端口")
                t.need("端口或完整代理地址")
                t.send("0")
                t.need("Google 设置")
                exit_picker(t)
            check(not prefs.exists() and not hit.is_set(), "baseline unexpectedly changed state")
            print("PASS before (CP936): G rejects a valid full-width local port "
                  "and fails to interpret full-width zero as return", flush=True)
            product = root / PRODUCT
            data = candidate(PRODUCT, product.read_bytes())
            product.write_bytes(data)
            files[PRODUCT] = identity(data)
            with helpers["Console"](root, environment, columns=115, codepage=936) as t:
                t.need("AI Portable")
                t.send("G")
                t.need("保存默认模型")
                configure(t)
                t.send("６５５３６")
                t.need("请输入 1 到 65535 的端口")
                t.need("端口或完整代理地址")
                t.send(wide)
                t.need("已保存设置")
                t.need("本地代理：" + proxy)
                saved = prefs.read_bytes()
                check(json.loads(saved)["proxy"] == proxy, "G did not save the expected local HTTP proxy")
                configure(t)
                t.send("０")
                t.need("本地代理：" + proxy)
                check(prefs.read_bytes() == saved, "full-width cancel rewrote the previous settings")
                exit_picker(t)
            check(not hit.is_set(), "saving or cancelling proxy configuration contacted the listener")
            print("PASS after (CP936): G validates the range, saves the typed local port and treats full-width zero "
                  "as a no-write return", flush=True)

            # New launcher process, reading the profile produced by the real
            # G menu above. No directly seeded preferences or true creds.
            with helpers["Console"](root, environment, columns=512, codepage=950) as t:
                t.need("AI Portable")
                t.send("2")
                t.need("不回显字符")
                loopback["wait_current_attempt"](t, helpers, probe)
                armed.set()
                t.send(loopback["MARKER"])
                check(hit.wait(35), "the real native binary did not use G's persisted local listener")
                t.need("[AGY-AUTH-EXIT]", timeout=65)
                t.need("重新获取授权网址")
                t.send("")
                t.need("Google 设置")
                check(prefs.read_bytes() == saved, "failed native sign-in changed the G setting")
                t.send("1")
                t.need("本地代理（仅 Google CLI")
                t.send("1")
                t.need("已保存设置")
                t.need("本地代理：关闭")
                check(json.loads(prefs.read_bytes()) == {**json.loads(saved), "proxy": ""},
                      "explicit disable changed anything beyond the proxy")
                exit_picker(t)
            print("PASS reopened real agy sent CONNECT to exactly the listener saved in G; the loopback fixture "
                  "refused it without forwarding. The ordinary menu can then disable the proxy", flush=True)

        signout = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat",
                                  "--antigravity", "login", "--status"], cwd=root, env=environment,
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        check(signout.returncode == 1 and "尚未登录".encode() in signout.stderr
              and not list(profile.rglob("*oauth-token*")) and not list(host.iterdir())
              and not any((root / "antigravity/tmp").iterdir())
              and not helpers["held"](root / ".antigravity.instance.lock"),
              "test changed credentials or leaked an instance, runtime state or host files")

        unit = root / TEST
        unit.parent.mkdir()
        previous = subprocess.check_output(["git", "cat-file", "blob", "HEAD:" + TEST], cwd=repo, timeout=20)
        unit.write_bytes(candidate(TEST, previous))
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(unit)],
                       cwd=root, stdin=subprocess.DEVNULL, check=True, timeout=90)
        unit.unlink()
        unit.parent.rmdir()
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        old["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={identity(rendered)['sha256']}", flush=True)
    check(not b.exists(), "Windows test private scratch not reclaimed")
    print("PASS disposable original Windows runtime; no opened auth page, true credential, artifact or new archive",
          flush=True)


if __name__ == "__main__":
    main()
