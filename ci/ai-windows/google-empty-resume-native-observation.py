"""Verify empty local Google resume does not start auth, while new sessions still can."""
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
OWNER = "567310baa8cd37b805d64fc6f974268a807ffc1ad4da3a582b0a1c022bd5f1c5"
OLD = "6fe417d04a6724d75d3bda0149c2095b42b391b4"
NEW = "83c2cacfb7444fa20fcf373775dec5a566df7b42"
NEW_SHA = "2258c9bedd7db4bfe80f27bbecbf8a17f7eb5fad408b55a876807591f3ec3142"
EDITS = json.loads(r'''[["    def dispatch(self, args):","    def known_empty_history(self):\n        # The pinned read-only list is local to this portable profile. Read\n        # at most one row; never relay titles or infer emptiness from an error.\n        self.prepare()\n        env = dict(self.environment(), TERM=\"dumb\", NO_COLOR=\"1\", ANTIGRAVITY_PORTABLE_WORK=str(self.base))\n        try:\n            result = subprocess.run([str(self.exe), \"conversations\", \"list\", \"--limit\", \"1\"],\n                                    cwd=self.base, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,\n                                    stderr=subprocess.PIPE, timeout=5)\n        except (OSError, subprocess.TimeoutExpired):\n            return False\n        return (result.returncode == 0 and not result.stderr.strip()\n                and result.stdout.strip() == b\"No saved conversations found.\")\n\n    def stop_empty_resume(self, args):\n        if args not in ([\"--continue\"], [\"-c\"]):\n            return False\n        self.require_workspace()\n        if not self.known_empty_history():\n            return False\n        say(\"本机没有可继续的 Google 会话，请选择新会话。[AGY-RESUME-EMPTY]\")\n        return True\n\n    def dispatch(self, args):"],["        if not local and not flags & HELP_FLAGS and not command_help:\n            rc = self.authorized(interactive)","        if not local and not flags & HELP_FLAGS and not command_help:\n            if self.stop_empty_resume(args):\n                return 2\n            rc = self.authorized(interactive)"],["        self.require_workspace()\n        self.prepare_menu_skills()\n        status = self.authorized(True)","        self.require_workspace()\n        if self.stop_empty_resume(args):\n            return None\n        self.prepare_menu_skills()\n        status = self.authorized(True)"],["                        if self.confirm_start_settings():\n                            self.require_workspace()\n                            self.prepare_menu_skills()","                        if self.confirm_start_settings():\n                            self.require_workspace()\n                            if self.stop_empty_resume(argv):\n                                continue\n                            self.prepare_menu_skills()"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected original resume implementation")
    s = raw.decode("utf-8")
    for a, b in EDITS:
        check(s.count(a) == 1, "empty resume anchor changed")
        s = s.replace(a, b, 1)
    result = s.encode("utf-8")
    check(blob(result) == NEW and item(result)["sha256"] == NEW_SHA, "exact candidate resume differs")
    return result


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    native_auth = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="native-google-empty-resume-guard-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "original portable package not expected")
        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        raw = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
        pref.write_bytes(raw)
        env = helpers["fixture_environment"](host)
        exe = [str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"]
        for argument in ("--continue", "-c"):
            direct = subprocess.run([*exe, argument], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            combined = direct.stdout + direct.stderr
            check(direct.returncode == 2 and b"[AGY-RESUME-EMPTY]" in combined and
                  b"https://accounts.google.com/" not in combined,
                  f"direct empty resume did not refuse safely: {argument} rc={direct.returncode}")
            print(f"GOOGLE_EMPTY_RESUME direct={argument} rc=2 reason=no_local_conversation", flush=True)
        with helpers["Console"](root, env, columns=512, codepage=936) as terminal:
            terminal.need("AI Portable")
            terminal.send("G")
            terminal.need("更多：历史、账号")
            terminal.send("4")
            terminal.need("选择 [1]")
            terminal.send("2")
            terminal.need("[AGY-RESUME-EMPTY]")
            terminal.need("选择 [1]")
            check(b"https://accounts.google.com/" not in terminal.text and
                  "粘贴时此窗口不回显字符".encode() not in terminal.text,
                  "empty interactive resume opened OAuth")
            print("GOOGLE_EMPTY_RESUME menu=blocked login=not_started profile=unchanged", flush=True)
            terminal.send("1")
            terminal.need("粘贴时此窗口不回显字符")
            terminal.need_google_link(native_auth["has_google_signin_url"])
            print("GOOGLE_EMPTY_RESUME new_session=original_manual_google_prompt", flush=True)
            # Close the isolated console without copying, opening or submitting the link.
        check(pref.read_bytes() == raw and not list(pref.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()), "test changed credentials, saved settings or unrelated host")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; original Windows CLI, no login or artifact published", flush=True)


if __name__ == "__main__":
    main()
