"""Verify the distinct full-width R retry behavior using real Windows agy."""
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
OLD_OWNER = "9c7dc7b38a4f7b0eaa2943961323525327425c35bfe800d978dade66c2ebaada"
EDITS = {
    "tool/antigravity/menu.py": (
        ("０１２３４５６７８９ＤｄＩｉＱｑＴｔＷｗ", "０１２３４５６７８９ＤｄＩｉＱｑＲｒＴｔＷｗ"),
        ("0123456789DdIiQqTtWw", "0123456789DdIiQqRrTtWw"),
        ("retry = input(\"[R] 重新获取授权网址 / Enter 返回 > \").strip().lower()", "retry = menu_key(input(\"[R] 重新获取授权网址 / Enter 返回 > \"))"),
    ),
    "tests/test_antigravity_menu.py": (
        ("    def test_timeout_redoes_native_flow_without_buffering_url_or_code(self):", "    def test_manual_auth_retry_accepts_the_ime_key_not_other_text(self):\n        for key, result, count in ((\"Ｒ\", 130, 2), (\"ｒ\", 130, 2), (\"R\", 130, 2),\n                                   (\"ＲＲ\", 1, 1), (\"\", 1, 1)):\n            with (self.subTest(key=key), patch.object(self.session, \"prepare\"),\n                  patch.object(menu, \"hidden_input\", contextlib.nullcontext),\n                  patch.object(menu, \"interactive_console\", return_value=True),\n                  patch.object(self.session, \"native\", side_effect=[7, 130]) as native,\n                  patch(\"builtins.input\", return_value=key) as decision):\n                self.assertEqual(self.session.login(), result)\n                decision.assert_called_once()\n                self.assertEqual(native.call_args_list,\n                                 [call([\"login\", \"--no-browser\"], timeout=menu.LOGIN_SECONDS)] * count)\n\n    def test_timeout_redoes_native_flow_without_buffering_url_or_code(self):"),
    ),
}
IDENTITIES = {
    "tool/antigravity/menu.py": ("6cb50c0c290b1c486017efde0a61f92e5894739b", "d2c8b20ef5a8bd5608a399460665ae1a6247864a", "8ca219df0bdc667600f477e4c55f96c6a8002cd579dd6aa9a719f841f799393d"),
    "tests/test_antigravity_menu.py": ("91168b3266dbbdb1445a4e141cdcc8cfeda36d41", "c73c78cae32e113eabc2e5cfa420995bab913071", "59d6f4c1b052335ca847b476f92648a3aaf9433bd38b3fb018b182067a752182"),
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identify(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def candidate(path, data):
    old, new, digest = IDENTITIES[path]
    check(blob(data) == old, "original exact checkout mismatch")
    eol = b"\r\n" if b"\r\n" in data else b"\n"
    for before, after in EDITS[path]:
        replace = before.encode("utf-8").replace(b"\n", eol)
        check(data.count(replace) == 1, "qualification patch endpoint changed")
        data = data.replace(replace, after.encode("utf-8").replace(b"\n", eol), 1)
    check(blob(data) == new and identify(data)["sha256"] == digest, "qualification patch candidate mismatch")
    print(f"CANDIDATE member={path} git={new} sha256={digest}", flush=True)
    return data


def verify(root, host, harness, transport, probe, *, before):
    env = harness["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    settings = profile / "menu.json"
    lock = root / ".antigravity.instance.lock"
    ctrl = harness["k"]
    with transport["rejecting_proxy"]() as (endpoint, pressed, hit):
        expected = json.dumps({"model": "", "effort": "", "mode": "", "workspace": ".",
                               "screen": "default", "proxy": endpoint}).encode("ascii")
        settings.write_bytes(expected)
        with harness["Console"](root, env, columns=512, codepage=950) as term:
            term.need("AI Portable")
            term.send("2")
            term.need("不回显字符")
            meta = transport["wait_current_attempt"](term, harness, probe)
            check(harness["held"](lock), "initial authorization lock")
            # This constant is neither an authorization code nor a callback.
            # The disposable loopback proxy denies, and never opens any
            # external connection or receives a TLS body.
            pressed.set()
            term.send(transport["MARKER"])
            check(hit.wait(35), "the actual core didn't contact the selected local refusing proxy")
            term.need("[AGY-AUTH-EXIT]", timeout=60)
            term.need("重新获取授权网址")
            with term.cv:
                visible = bytes(term.text[term.mark:])
            check(transport["MARKER"].encode() not in visible and
                  "复制下方完整网址".encode("utf-8") not in visible and harness["held"](lock),
                  "unexpected implicit retry or echoed authorization input")
            term.send("Ｒ")
            if before:
                term.need("Google 设置", timeout=20)
                with term.cv:
                    visible = bytes(term.text[term.mark:])
                check("复制下方完整网址".encode() not in visible
                      and not probe["has_google_signin_url"](visible, streaming=True),
                      "exact baseline already retries with full-width R")
                print("PASS before: a genuine refused authorization reaches the retry prompt; "
                      "full-width R goes back to settings without a new native challenge", flush=True)
                term.send("0")
                term.need("AI Portable")
                term.send("0")
                term.finish()
            else:
                term.need("不回显字符", timeout=20)
                fresh = transport["wait_current_attempt"](term, harness, probe)
                fields = meta.keys() & fresh.keys()
                check(harness["held"](lock)
                      and (not fields or any(meta[field] != fresh[field] for field in fields)),
                      "retry didn't produce a separately generated native challenge")
                del meta, fresh
                print("PASS after: the same full-width R starts a distinct actual native authorization prompt "
                      "without returning to G or entering an account", flush=True)
                stopped = term.interrupt_manual_login()
                check(stopped == "adapter cancel receipt", "could not close the disposable native retry")
                term.need("Google 设置")
                term.send("0")
                endings = ("AI Portable", "Terminate batch job", "终止批处理", "終止批次")
                result, _ = term.need_one(endings, timeout=20)
                if result == endings[0]:
                    term.send("0")
                    term.finish()
                else:
                    term.send("Y")
                    check(ctrl.WaitForSingleObject(term.proc.process, 15000) == 0,
                          "disposable console did not close after the native cancel")
    status = subprocess.run([str(harness["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity",
                             "login", "--status"], cwd=root, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=60)
    check(status.returncode == 1 and "尚未登录".encode() in status.stderr and not harness["held"](lock)
          and settings.read_bytes() == expected and not list(profile.rglob("*oauth-token*"))
          and not list(host.iterdir()) and not any((root / "antigravity/tmp").iterdir()),
          "local retry or return changed the test profile/authentication, lock or inherited host")
    print("PASS selected preferences and signed-out state preserved; no browser, callback, "
          "test credential or upstream forwarding", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    transport = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-fullwidth-retry-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, zipfile = parent / "便携 Google 重試", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](zipfile)
        files = stage["stage_tree"](zipfile, root)
        zipfile.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identify(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "not the reviewed package starting point")
        verify(root, host, native, transport, probe, before=True)
        data = candidate(PRODUCT, (root / PRODUCT).read_bytes())
        (root / PRODUCT).write_bytes(data)
        files[PRODUCT] = identify(data)
        verify(root, host, native, transport, probe, before=False)
        tests = root / TEST
        tests.parent.mkdir()
        exact = subprocess.check_output(["git", "cat-file", "blob", "HEAD:" + TEST], cwd=repo, timeout=20)
        tests.write_bytes(candidate(TEST, exact))
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(tests)],
                       cwd=root, stdin=subprocess.DEVNULL, timeout=90, check=True)
        tests.unlink()
        tests.parent.rmdir()
        cleaner = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                          lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(cleaner)
        files[CLEANER] = identify(cleaner)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={identify(cleaner)['sha256']}", flush=True)
    check(not parent.exists(), "disposable Windows data not cleared")
    print("PASS disposable official-core Windows A/B; no verified login, upload, artifact or generated archive", flush=True)


if __name__ == "__main__":
    main()
