"""Verify the real handoff from confirmed factory reset to fresh Google setup."""
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    launcher = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    cleaner = runpy.run_path(str(HERE.with_name("factory-reset-closed-directory-recovery.py")))
    with tempfile.TemporaryDirectory(prefix="portable-google-setup-after-reset-", dir=os.environ["RUNNER_TEMP"]) as directory:
        base = Path(directory).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        reset = cleaner["driver"](stage, base)
        env = launcher["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)

        def put(name, data):
            leaf = root / name
            check(not leaf.exists(), "stock member unexpectedly collides with fixture")
            leaf.parent.mkdir(parents=True, exist_ok=True)
            leaf.write_bytes(data)
            return leaf

        old_settings = {"model": "old-inert-model", "effort": "high", "mode": "plan",
                        "proxy": "http://127.0.0.1:1", "workspace": "retained-project", "screen": "default"}
        pref = put("antigravity/home/menu.json", json.dumps(old_settings).encode())
        preserved = {
            "work/retained-project/notes.txt": b"synthetic kept workspace",
            "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token": b"inert Google fixture, not a token",
            "home/auth-browser.json": b"inert Codex fixture, not a token",
        }
        kept = {put(name, value): value for name, value in preserved.items()}
        reset_value = dict(env, AI_PUBLIC_MIXED_RESET="1")
        with reset["Console"](root, reset_value, columns=240, codepage=936) as c:
            c.need("CLEANUP_PREVIEW", timeout=70)
            c.need("输入 RESET")
            check(json.loads(pref.read_bytes()) == old_settings, "preview changed the Google preferences")
            c.send("RESET")
            c.need("CLEANUP_RESET_OK", timeout=70)
            c.finish()
        check(not pref.exists() and all(leaf.read_bytes() == data for leaf, data in kept.items()),
              "confirmed reset failed to remove old settings or altered preserved files")
        print("GOOGLE_RESET_TO_SETUP old_preferences_removed=True test_auth_slots_preserved=True", flush=True)

        with launcher["Console"](root, env, columns=280, codepage=950) as c:
            c.need("AI Portable")
            c.send("2")
            c.need("请先按 G 配置并保存 Google 设置")
            c.need("AI Portable")
            check(not pref.exists(), "fresh shortcut silently created preferences")
            c.send("G")
            c.need("请先保存设置（D=保存默认）")
            c.send("D")
            c.need("已保存设置")
            c.need("回车=开始会话")
            c.send("0")
            c.need("AI Portable")
            c.send("0")
            c.finish()
            check(b"https://accounts.google.com/" not in c.text and b"[AGY-AUTH-" not in c.text,
                  "fresh settings selection entered an account flow")
        defaults = {"model": "", "effort": "", "mode": "", "proxy": "",
                    "workspace": ".", "screen": "always"}
        check(json.loads(pref.read_bytes()) == defaults, "new default settings leaked the pre-reset proxy/renderer/workspace")

        with launcher["Console"](root, env, columns=280, codepage=936) as c:
            c.need("AI Portable")
            c.send("G")
            c.need("本地代理：关闭")
            c.need("回车=开始会话")
            c.send("0")
            c.need("AI Portable")
            c.send("0")
            c.finish()
        check(all(leaf.read_bytes() == data for leaf, data in kept.items()), "reopening touched the retained files")
        for lock in (".codex-portable.instance.lock", ".antigravity.instance.lock", ".codex-browser.instance.lock"):
            check(not launcher["held"](root / lock), "reset or Google settings left a package lock held")
        stage["assert_unchanged"](root, files)
        print("RESULT=GOOGLE_SETUP_AFTER_FACTORY_RESET; fresh G gate and defaults persisted; "
              "retained package data unchanged; no Google authorization", flush=True)


if __name__ == "__main__":
    main()
