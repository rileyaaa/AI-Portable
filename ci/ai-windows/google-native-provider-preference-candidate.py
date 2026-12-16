"""Qualify the exact official-account override with the pinned native Windows CLI."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "c473acd38c234d8bc157d88d94512f1d8a4f1184"
UNIT_ANCHOR = "    def test_unknown_status_does_not_trigger_browser_logout_or_native_ui(self):\n"
NATIVE = b'{"modelProvider":"gemini","colorScheme":"terminal","altScreenMode":"default"}'
EDITS = [["def interactive_console():\n","def with_official_provider(args):\n    \"\"\"Force the official account only in this invocation's display settings.\"\"\"\n    output = list(args)\n    found = False\n    i = 0\n    while i < len(output) and output[i].startswith(\"-\") and output[i] != \"--\":\n        name, separator, value = output[i].partition(\"=\")\n        if name == \"--settings\":\n            if not separator:\n                value = output[i + 1]\n            # All caller-supplied snapshots already passed the display-only\n            # validator. The launcher owns the account provider override.\n            values = json.loads(value)\n            values[\"modelProvider\"] = \"\"\n            combined = json.dumps(values, ensure_ascii=True, separators=(\",\", \":\"))\n            if separator:\n                output[i] = name + \"=\" + combined\n            else:\n                output[i + 1] = combined\n            found = True\n        i += 2 if name in VALUE_FLAGS and not separator else 1\n    return output if found else [\"--settings\", '{\"modelProvider\":\"\"}', *output]\n\n\ndef interactive_console():\n"],["    def native(self, args, *, quiet=False, timeout=None):\n","    def account_args(self, args):\n        flags, position = flags_and_command(args)\n        if flags & HELP_FLAGS or read_only_cli_info(args):\n            return args\n        if position is not None and args[position] not in (\"login\", \"logout\", \"models\"):\n            return args\n        # A migrated vendor settings file can still select Gemini API mode.\n        # Do not load credentials, remove the setting, or modify the profile:\n        # the official CLI accepts a per-process override before subcommands.\n        path = self.home / \".gemini/antigravity-cli/settings.json\"\n        try:\n            ordinary(path)\n            with path.open(\"rb\") as stream:\n                raw = stream.read(128 * 1024 + 1)\n            if len(raw) > 128 * 1024:\n                return args\n            saved = json.loads(raw.decode(\"utf-8-sig\"))\n        except (OSError, ValueError, RecursionError):\n            return args\n        return with_official_provider(args) if isinstance(saved, dict) and saved.get(\"modelProvider\") == \"gemini\" else args\n\n    def native(self, args, *, quiet=False, timeout=None):\n"],["        args = isolated_log_args(args, self.root / \"antigravity\", env)\n        if args == [\"login\", \"--no-browser\"] and not quiet and interactive_console():\n            return relay_manual_console([str(self.exe), *args], cwd=cwd, env=env, timeout=timeout)","        args = isolated_log_args(args, self.root / \"antigravity\", env)\n        command = [str(self.exe), *self.account_args(args)]\n        if args == [\"login\", \"--no-browser\"] and not quiet and interactive_console():\n            return relay_manual_console(command, cwd=cwd, env=env, timeout=timeout)"],["            return subprocess.run([str(self.exe), *args], cwd=cwd, env=env, timeout=timeout,\n                                  shell=False, **kwargs).returncode","            return subprocess.run(command, cwd=cwd, env=env, timeout=timeout,\n                                  shell=False, **kwargs).returncode"],["            result = subprocess.run([str(self.exe), \"models\"], cwd=self.work, env=env,","            result = subprocess.run([str(self.exe), *self.account_args([\"models\"])], cwd=self.work, env=env,"]]
UNIT = "    def test_migrated_native_gemini_provider_is_overridden_only_for_official_account_invocations(self):\n        config = self.home / \".gemini/antigravity-cli/settings.json\"\n        config.parent.mkdir(parents=True)\n        data = b'{\"modelProvider\":\"gemini\",\"colorScheme\":\"terminal\"}\\n'\n        config.write_bytes(data)\n        for args in ([\"login\", \"--status\"], [\"login\", \"--no-browser\"], [\"models\"], [\"logout\"]):\n            result = self.session.account_args(args)\n            self.assertEqual(result, [\"--settings\", '{\"modelProvider\":\"\"}', *args])\n        for args in ([\"--version\"], [\"login\", \"--help\"], [\"models\", \"-h\"], [\"conversations\", \"list\"]):\n            self.assertEqual(self.session.account_args(args), args)\n        for flag in (\"--settings\", \"--settings=\"):\n            theme = '{\"altScreenMode\":\"default\",\"colorScheme\":\"terminal\"}'\n            args = [\"--prompt-interactive\", \"--settings\", \"--sandbox\"]\n            args.extend([flag, theme] if flag == \"--settings\" else [flag + theme])\n            output = self.session.account_args(args)\n            self.assertEqual(output[:3], args[:3], \"a prompt which looks like an option is still text\")\n            value = output[-1] if flag == \"--settings\" else output[-1].partition(\"=\")[2]\n            self.assertEqual(json.loads(value), {\"altScreenMode\": \"default\", \"colorScheme\": \"terminal\",\n                                                 \"modelProvider\": \"\"})\n        with (patch.object(self.session, \"prepare\"), patch.object(menu, \"interactive_console\", return_value=True),\n              patch.object(menu, \"relay_manual_console\", return_value=130) as relay):\n            self.assertEqual(self.session.native([\"login\", \"--no-browser\"]), 130)\n            self.assertEqual(relay.call_args.args[0], [str(self.session.exe), \"--settings\",\n                                                     '{\"modelProvider\":\"\"}', \"login\", \"--no-browser\"])\n        with (patch.object(self.session, \"prepare\"),\n              patch.object(menu.subprocess, \"run\", return_value=SimpleNamespace(returncode=1)) as native):\n            self.assertEqual(self.session.available_models(), {})\n            self.assertEqual(native.call_args.args[0], [str(self.session.exe), \"--settings\",\n                                                        '{\"modelProvider\":\"\"}', \"models\"])\n        self.assertEqual(config.read_bytes(), data)\n        for unknown in (b'{broken', b'{\"modelProvider\":\"\"}', b'{\"modelProvider\":\"unknown\"}'):\n            config.write_bytes(unknown)\n            self.assertEqual(self.session.account_args([\"login\", \"--status\"]), [\"login\", \"--status\"])\n            self.assertEqual(config.read_bytes(), unknown)\n\n"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def entry(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def native_portable_rounds(root, host, win, auth, trace):
    env = win["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    native_path = root / "antigravity/home/.gemini/antigravity-cli/settings.json"
    native_path.parent.mkdir(parents=True, exist_ok=True)
    check(not native_path.exists(), "owned candidate must not contain a user's native settings")
    native_path.write_bytes(NATIVE)
    menu_path = root / "antigravity/home/menu.json"
    menu_data = json.dumps(dict(model="", effort="", mode="", proxy="http://127.0.0.1:1",
                                workspace=".", screen="always"), separators=(",", ":")).encode()
    menu_path.write_bytes(menu_data)
    cmd = [str(win["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "login", "--status"]
    status = subprocess.run(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    check(status.returncode == 1 and "尚未登录 Google 官方账号".encode() in status.stdout + status.stderr,
          "native account status did not report the signed-out account")
    previous = None
    lock = root / ".antigravity.instance.lock"
    for cp in (950, 936):
        with win["Console"](root, env, columns=512, codepage=cp) as ui:
            ui.need("AI Portable")
            ui.send("2")
            ui.need("复制下方完整网址")
            challenge = auth["wait_current_attempt"](ui, win, trace)
            check(challenge.get("state") and challenge.get("code_challenge") and challenge != previous,
                  "no genuine fresh official challenge for the migrated settings")
            previous = challenge
            check(win["held"](lock), "official manual attempt did not own its package lock")
            ui.send("\x1a")
            ui.need("[AGY-AUTH-CANCEL]", timeout=35)
            ui.need("S=重新开始会话")
            ui.send("0")
            ui.need("AI Portable")
            check(not win["held"](lock), "package lock remained after the clean return")
            ui.send("0")
            ui.finish()
        check(native_path.read_bytes() == NATIVE and menu_path.read_bytes() == menu_data
              and not list(native_path.parent.rglob("*oauth-token*")) and not list(host.iterdir()),
              "manual login unexpectedly changed any prefs, account or unrelated host")
        print(f"AGY_PORTABLE_PROVIDER_CANDIDATE cp={cp} migrated_native_api_preference_unchanged=yes "
              "official_no_browser_challenge=yes cancelled=yes no_credential_entered=yes", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    trace = runpy.run_path(str(HERE.with_name("login-probe.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="agy-owned-official-provider-invocation-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        root, baseline, host = base / "候選", base / "original-public.zip", base / "unrelated"
        host.mkdir()
        stage["download_baseline"](baseline)
        files = stage["stage_tree"](baseline, root)
        baseline.unlink()
        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD, "incorrect exact adapter baseline")
        for before, after in EDITS:
            before, after = before.encode("utf-8"), after.encode("utf-8")
            check(data.count(before) == 1, "product candidate anchor changed")
            data = data.replace(before, after, 1)
        compile(data, PRODUCT, "exec")
        product.write_bytes(data)
        files[PRODUCT] = entry(data)

        unitdir = root / "tests"
        unitdir.mkdir()
        test = unitdir / "test_antigravity_menu.py"
        unitdata = (REPO / "tests" / test.name).read_bytes().replace(b"\r\n", b"\n")
        anchor = UNIT_ANCHOR.encode("utf-8")
        check(unitdata.count(anchor) == 1, "unit fixture anchor changed")
        test.write_bytes(unitdata.replace(anchor, UNIT.encode("utf-8") + anchor, 1))
        subprocess.run([str(root / "tool/python/python.exe"), "-I", "-B", "-X", "utf8", str(test),
                        "GoogleMenuTest.test_migrated_native_gemini_provider_is_overridden_only_for_official_account_invocations",
                        "GoogleMenuTest.test_google_failed_manual_login_needs_fresh_choice_but_allows_r_retry",
                        "GoogleMenuTest.test_interactive_start_twice_only_prompts_for_first_google_login"],
                       cwd=root, check=True, timeout=25)
        test.unlink()
        unitdir.rmdir()

        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: entry(template),
                                         CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                         lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = entry(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        native_portable_rounds(root, host, win, auth, trace)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={entry(rendered)['sha256']}", flush=True)
    print("RESULT=PORTABLE_NORMAL_OFFICIAL_ACCOUNT_ROUTE_WITH_MIGRATED_PREFS; no account authenticated", flush=True)


if __name__ == "__main__":
    main()
