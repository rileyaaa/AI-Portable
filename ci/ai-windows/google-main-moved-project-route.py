"""A missing Google project should return [2] users to the AI chooser."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
OLD = "ab533955d59543502690d9e7a03707353aaf96e9"
NEW = "1b33c38e66323b268ff18bc9bfa8a7e3b4387c63"
BEFORE = "        if self.unavailable and not settings:\n            return self.menu()\n"
AFTER = "        if self.unavailable and not settings:\n            say(\"原工作目录已移动或不可用。请在 AI 选择菜单按 G，再按 W 重新选择；账号凭证不变。[AGY-WORK-RESELECT]\")\n            return BACK\n"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-direct-moved-project-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        config = root / "antigravity/home/menu.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        prefs = {"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1",
                 "workspace": "原專案", "screen": "default"}
        raw = json.dumps(prefs, ensure_ascii=False).encode("utf-8")
        config.write_bytes(raw)
        old, moved = root / "work" / prefs["workspace"], root / "work/專案 搬移後"
        old.mkdir(parents=True)
        (old / "owned-fixture.txt").write_text("keep project data", encoding="ascii")
        old.rename(moved)

        with win["Console"](root, env, columns=128, codepage=936) as ui:
            ui.need("AI Portable")
            ui.send("2")
            ui.need("[4] 手动登录 Google")
            ui.need("选择 [1]")
            check(config.read_bytes() == raw, "baseline unexpectedly rewrote the moved preference")
            ui.send("0")
            ui.need("AI Portable")
            ui.send("0")
            ui.finish()
            check(b"https://accounts.google.com/" not in ui.text, "baseline opened live authorization")
        print("AGY_MOVED_DIRECT before=CP936 shortcut_opened_unrequested_advanced_account_picker", flush=True)

        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD and data.count(BEFORE.encode()) == 1, "wrong product baseline")
        data = data.replace(BEFORE.encode(), AFTER.encode(), 1)
        check(blob(data) == NEW, "wrong candidate")
        compile(data, PRODUCT, "exec")
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        with win["Console"](root, env, columns=128, codepage=950) as ui:
            ui.need("AI Portable")
            ui.send("２")
            ui.need("[AGY-WORK-RESELECT]")
            ui.need("AI Portable")
            check("[4] 手动登录 Google".encode() not in ui.text and config.read_bytes() == raw,
                  "[2] opened an unrequested menu or silently rewrote the workspace")
            check(not old.exists() and "[AGY-WORK-RESELECT]".encode() in ui.text,
                  "[2] recreated an unavailable project or lost the warning")
            ui.send("Ｇ")
            ui.need("[W] 原工作目录已移动")
            ui.send("4")
            ui.need("[4] 手动登录 Google")
            ui.need("选择 [1]")
            ui.send("W")
            ui.need("work 下的项目目录")
            ui.send(moved.name)
            ui.need("已保存设置")
            ui.need("选择 [1]")
            ui.send("0")
            ui.need("AI Portable")
            ui.send("0")
            ui.finish()
            check(b"https://accounts.google.com/" not in ui.text, "settings-only flow started authorization")
        check(json.loads(config.read_bytes()) == {**prefs, "workspace": moved.name} and not old.exists()
              and (moved / "owned-fixture.txt").read_text(encoding="ascii") == "keep project data"
              and not list(host.iterdir()) and not list(config.parent.rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"),
              "project selection touched unrelated data, credentials or locks")
        print("AGY_MOVED_DIRECT after=CP950 fullwidth_2_returns_to_chooser explicit_G_details_and_W_recovery_preserved",
              flush=True)

        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=GOOGLE_MOVED_PROJECT_DIRECT; actual Windows BAT and bundled Python, no auth or native chat", flush=True)


if __name__ == "__main__":
    main()
