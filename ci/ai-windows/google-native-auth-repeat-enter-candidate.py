"""Qualify the native Google manual sign-in handoff without performing an exchange."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
MAIN = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "4f2d3236dc7a2fde9af1e8789934edefefcef82b"
BASE = "    def test_unknown_status_does_not_trigger_browser_logout_or_native_ui(self):\n"
PROMPT = "S=重新开始会话"
HINT = "Ctrl+Z，再按 Enter 取消并返回"
CANCEL = "[AGY-AUTH-CANCEL]"
NEW = "复制下方完整网址"
EDITS = [["０１２３４５６７８９ＤｄＩｉＭｍＱｑＲｒＴｔＷｗ","０１２３４５６７８９ＤｄＩｉＭｍＱｑＲｒＳｓＴｔＷｗ"],["0123456789DdIiMmQqRrTtWw","0123456789DdIiMmQqRrSsTtWw"],["        self.verified = False\n\n    def environment(self):","        self.verified = False\n        self.explicit_start = False\n\n    def environment(self):"],["            except KeyboardInterrupt:\n                say(\"\\n已取消 Google 登录。[AGY-AUTH-CANCEL]\")","            except KeyboardInterrupt:\n                self.explicit_start = True\n                say(\"\\n已取消 Google 登录。[AGY-AUTH-CANCEL]\")"],["                if rc in (130, 0xC000013A, -1073741510):\n                    say(\"已取消 Google 登录。[AGY-AUTH-CANCEL]\")","                if rc in (130, 0xC000013A, -1073741510):\n                    self.explicit_start = True\n                    say(\"已取消 Google 登录。[AGY-AUTH-CANCEL]\")"],["                prompt = \"请选择（回车=开始会话）> \" if self.saved else \"请先保存设置（D=保存默认）> \"\n                action = menu_key(input(prompt))\n            settings = True\n            try:\n                if not action:\n                    result = self.start([])\n","                prompt = \"请选择（回车=开始会话）> \" if self.saved else \"请先保存设置（D=保存默认）> \"\n                if self.saved and self.explicit_start:\n                    # A held Enter used to submit the native sign-in input\n                    # must not trigger a second challenge in this menu.\n                    prompt = \"请选择（S=重新开始会话）> \"\n                action = menu_key(input(prompt))\n                while self.saved and self.explicit_start and not action:\n                    action = menu_key(input(prompt))\n            settings = True\n            try:\n                if not action or (action == \"s\" and self.saved and self.explicit_start):\n                    self.explicit_start = False\n                    result = self.start([])\n"],["            action = menu_key(input(\"选择 [1] > \"))\n            # Reuse one core check","            prompt = \"选择（1=新会话，2=继续上次）> \" if self.explicit_start else \"选择 [1] > \"\n            action = menu_key(input(prompt))\n            while self.explicit_start and not action:\n                action = menu_key(input(prompt))\n            # Reuse one core check"],["                if action in (\"\", \"1\", \"2\"):\n                    argv = [\"--continue\"] if action == \"2\" else []","                if action in (\"\", \"1\", \"2\"):\n                    self.explicit_start = False\n                    argv = [\"--continue\"] if action == \"2\" else []"]]
UNIT = "    def test_google_cancelled_login_requires_an_explicit_choice_after_repeat_enter(self):\n        for settings_only in (False, True):\n            with self.subTest(advanced=settings_only):\n                if not self.session.saved:\n                    self.session.save(menu.Preferences())\n                self.session.explicit_start = False\n                before = self.session.config.read_bytes()\n                events = []\n                answers = iter((\"4\", \"\", \"１\", \"0\") if settings_only else (\"\", \"Ｓ\", \"0\"))\n                prompts = []\n\n                def native(args, **_):\n                    events.append(args)\n                    if args == [\"login\", \"--status\"]:\n                        return 1\n                    if args == [\"login\", \"--no-browser\"]:\n                        return 130\n                    raise AssertionError(\"cancelled login must not start the interactive CLI\")\n\n                def answer(prompt):\n                    prompts.append((prompt, events.count([\"login\", \"--no-browser\"])))\n                    return next(answers)\n\n                with (patch(\"builtins.input\", side_effect=answer),\n                      patch.object(menu, \"interactive_console\", return_value=True),\n                      patch.object(menu, \"hidden_input\", contextlib.nullcontext),\n                      patch.object(self.session, \"prepare\"), patch.object(self.session, \"native\", side_effect=native)):\n                    result = self.session.menu() if settings_only else self.session.guided()\n                    self.assertEqual(result, menu.BACK)\n                self.assertEqual([count for _, count in prompts], [0, 1, 1, 2] if settings_only else [1, 1, 2])\n                self.assertIn(\"1=新会话\" if settings_only else \"S=重新开始会话\", prompts[-2][0])\n                self.assertEqual(events.count([\"login\", \"--no-browser\"]), 2)\n                self.assertEqual(self.session.config.read_bytes(), before)\n\n"


def check(ok, msg):
    if not ok:
        raise AssertionError(msg)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def qualify(root, host, win, auth, source, cp):
    env = win["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    settings = root / "antigravity/home/menu.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    lock = root / ".antigravity.instance.lock"
    with auth["rejecting_proxy"]() as (proxy, _sent, _hit):
        original = json.dumps(dict(model="", effort="", mode="", proxy=proxy, workspace=".", screen="always"),
                              separators=(",", ":")).encode()
        settings.write_bytes(original)
        with win["Console"](root, env, columns=512, codepage=cp) as ui:
            ui.need("AI Portable")
            ui.send("2")
            ui.need(HINT)
            first = auth["wait_current_attempt"](ui, win, source)
            check(first.get("state") and first.get("code_challenge"), "missing genuine first challenge metadata")
            with ui.cv:
                ui.mark = len(ui.text)
            os.write(ui.keys, b"\x1a\r\r")  # EOF followed by a real extra Enter
            ui.need(CANCEL, timeout=45)
            ui.need(PROMPT, timeout=30)
            cutoff = time.monotonic() + 15
            with ui.cv:
                while not ui.closed and time.monotonic() < cutoff:
                    body = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", ui.text[ui.mark:])
                    count = body.count(PROMPT.encode())
                    if count >= 2:
                        break  # the queued Enter was consumed by this menu without starting agy
                    ui.cv.wait(.2)
            check(count >= 2 and NEW.encode() not in body and b"[AGY-AUTH-EXIT]" not in body,
                  "repeated Enter did not stay within the menu")
            ui.send("Ｓ" if cp == 936 else "s")
            ui.need(NEW, timeout=65)
            deliberate = auth["wait_current_attempt"](ui, win, source)
            check(deliberate.get("state") and deliberate.get("code_challenge") and first != deliberate,
                  "explicit S did not start a genuinely new authorization")
            ui.send("\x1a")
            ui.need(CANCEL, timeout=30)
            ui.need(PROMPT, timeout=30)
            ui.send("0")
            ui.need("AI Portable")
            check(not win["held"](lock), "returning to the picker left the Google lock")
            ui.send("0")
            ui.finish()
        check(settings.read_bytes() == original and not list(settings.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()), "unexpected account, preference or host write")
    print(f"AFTER_AUTH_REPEAT_ENTER cp={cp} pending_enter_consumed_without_start=yes "
          "explicit_S_starts_distinct_native_challenge=yes ordinary_cancel_to_picker=yes", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    source = runpy.run_path(str(HERE.with_name("login-probe.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-google-auth-handoff-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        root, archive = base / "候選", base / "existing-public.zip"
        stage["download_baseline"](archive)
        members = stage["stage_tree"](archive, root)
        archive.unlink()
        product = root / MAIN
        data = product.read_bytes()
        check(blob(data) == OLD, "unexpected product baseline")
        for before, after in EDITS:
            before, after = before.encode("utf-8"), after.encode("utf-8")
            check(data.count(before) == 1, "candidate anchor shifted")
            data = data.replace(before, after, 1)
        compile(data, MAIN, "exec")
        product.write_bytes(data)
        members[MAIN] = item(data)
        unit_dir = root / "tests"
        unit_dir.mkdir(exist_ok=True)
        unit_file = unit_dir / "test_antigravity_menu.py"
        data_test = (HERE.parents[2] / "tests" / unit_file.name).read_bytes().replace(b"\r\n", b"\n")
        check(data_test.count(BASE.encode("utf-8")) == 1, "unit test anchor shifted")
        unit_file.write_bytes(data_test.replace(BASE.encode("utf-8"), (UNIT + BASE).encode("utf-8"), 1))
        subprocess.run([str(root / "tool/python/python.exe"), "-I", "-B", "-X", "utf8", str(unit_file),
                        "GoogleMenuTest.test_google_cancelled_login_requires_an_explicit_choice_after_repeat_enter"],
                       cwd=root, check=True, timeout=25)
        unit_file.unlink()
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
            qualify(root, host, win, auth, source, cp)
        print(f"CANDIDATE member={MAIN} git={blob(data)} sha256={members[MAIN]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=NATIVE_AGY_CANCEL_REQUIRES_FRESH_CHOICE; no exchange/account/ZIP published", flush=True)


if __name__ == "__main__":
    main()
