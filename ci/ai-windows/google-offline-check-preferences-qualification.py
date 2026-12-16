"""Use the original Windows package to diagnose components without readable Google preferences."""
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "2e53bf734c25f965f9dd4d9284917aa1ca4f75ab8a6f836f0f11d2a40156e993"
OLD = "de5a7f9df197d8035f9026eb99a49134e95a1d88"
NEW = "bd3a3aaebcb2fa7db8107f8b48f0b8b5d6d3e55c"
NEW_SHA = "9b1892adf2c95425317ca76e506db2dbaae8e99378173357b61ab615787974bd"
CHANGES = json.loads(r'''[["    def check(self):\n        \"\"\"Offline diagnostics never starts agy or accesses an account.\"\"\"\n        self.verified = False\n        workspace_ok = True\n        try:\n            self.require_workspace()\n        except (PortableError, OSError):\n            workspace_ok = False\n            say(\"保存的项目不可用，请在菜单按 W 重新选择。本次仅检查便携组件。\")","    def check(self, *, settings_available=True):\n        \"\"\"Offline diagnostics never starts agy or accesses an account.\"\"\"\n        self.verified = False\n        workspace_ok = False\n        if settings_available:\n            try:\n                self.require_workspace()\n                workspace_ok = True\n            except (PortableError, OSError):\n                say(\"保存的项目不可用，请在菜单按 W 重新选择。本次仅检查便携组件。\")"],["        if not workspace_ok:\n            print(\"ANTIGRAVITY_OFFLINE_CHECK=WORKSPACE_UNAVAILABLE\", flush=True)","        if not settings_available:\n            print(\"ANTIGRAVITY_OFFLINE_CHECK=PREFERENCES_UNAVAILABLE\", flush=True)\n            return 2\n        if not workspace_ok:\n            print(\"ANTIGRAVITY_OFFLINE_CHECK=WORKSPACE_UNAVAILABLE\", flush=True)"],["    except UnreadablePreferences as exc:\n        if len(args) == 1 and args[0] in HELP_FLAGS:","    except UnreadablePreferences as exc:\n        if args == [\"--antigravity-check\"]:\n            say(str(exc) + \" 本次仅检查便携组件。\")\n            return Session(root, home, work, recover=True).check(settings_available=False)\n        if len(args) == 1 and args[0] in HELP_FLAGS:"],["    except InvalidPreferences:\n        if len(args) == 1 and args[0] in HELP_FLAGS:","    except InvalidPreferences:\n        if args == [\"--antigravity-check\"]:\n            say(\"Google 设置无法读取，请按 G 重新选择并保存。本次仅检查便携组件，不修改设置或账号。\")\n            return Session(root, home, work, recover=True).check(settings_available=False)\n        if len(args) == 1 and args[0] in HELP_FLAGS:"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "wrong baseline diagnostics")
    source = raw.decode("utf-8")
    for before, after in CHANGES:
        check(source.count(before) == 1, "ambiguous preference recovery change")
        source = source.replace(before, after, 1)
    data = source.encode("utf-8")
    check(blob(data) == NEW and identity(data)["sha256"] == NEW_SHA, "exact candidate digest mismatch")
    return data


def invoke(root, env, cmd, case, option):
    run = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", option],
                         cwd=root, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    msg = (run.stdout + b"\n" + run.stderr).decode("utf-8", "replace")
    tags = {"rc": run.returncode, "warning": "设置无法读取" in msg or "无法读取 antigravity/home/menu.json" in msg,
            "locked": "[AGY-PREFS-IO]" in msg, "core": "官方摘要已校验" in msg,
            "partial": "ANTIGRAVITY_OFFLINE_CHECK=PREFERENCES_UNAVAILABLE" in msg,
            "ok": "ANTIGRAVITY_OFFLINE_CHECK=OK" in msg,
            "workspace_partial": "ANTIGRAVITY_OFFLINE_CHECK=WORKSPACE_UNAVAILABLE" in msg}
    check("https://accounts.google.com/" not in msg, "offline verification or blocked task entered authorization")
    print("GOOGLE_OFFLINE_PREFS " + case + " " + json.dumps(tags, sort_keys=True), flush=True)
    return tags


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="google-offline-preferences-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携诊断", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identity(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        before = product.read_bytes()
        check(owner() == OLD_OWNER and blob(before) == OLD, "baseline package scope differs")
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        damaged = b'{"model":"broken", "reasoning":'
        intact = b'{"model":"","effort":"","mode":"plan","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
        pref.write_bytes(damaged)
        cmd, env = helpers["CMD"], helpers["fixture_environment"](host)
        flag = "--antigravity-check"

        old = invoke(root, env, cmd, "original_invalid", flag)
        check(old["rc"] == 2 and old["warning"] and not old["core"] and not old["partial"],
              "old diagnostic did not stop before checking bundled components")
        data = candidate(before)
        product.write_bytes(data)
        files[PRODUCT] = identity(data)
        repaired = invoke(root, env, cmd, "candidate_invalid", flag)
        check(repaired["rc"] == 2 and repaired["warning"] and repaired["core"] and repaired["partial"]
              and not repaired["ok"] and not repaired["workspace_partial"] and pref.read_bytes() == damaged,
              "invalid settings incorrectly gated components, changed bytes, or reported full success")
        blocked = invoke(root, env, cmd, "resume_invalid", "--continue")
        check(blocked["rc"] == 2 and blocked["warning"] and not blocked["partial"] and not blocked["core"],
              "task received fallback preferences instead of failing with invalid settings")

        pref.write_bytes(intact)
        with pref.open("r+b", buffering=0) as handle:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 16)
            try:
                busy = invoke(root, env, cmd, "candidate_read_locked", flag)
                check(busy["rc"] == 2 and busy["locked"] and busy["core"] and busy["partial"]
                      and not busy["ok"] and not busy["workspace_partial"],
                      "real NTFS read lock did not leave a partial verified package")
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 16)
        normal = invoke(root, env, cmd, "unlocked", flag)
        check(normal["rc"] == 0 and normal["ok"] and normal["core"] and not normal["partial"]
              and pref.read_bytes() == intact and not list(pref.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()) and not helpers["held"](root / ".antigravity.instance.lock"),
              "unlock did not restore full diagnostics, settings changed, or state escaped")

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={identity(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={identity(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; Windows package offline diagnostics with damaged or read-locked preferences", flush=True)


if __name__ == "__main__":
    main()
