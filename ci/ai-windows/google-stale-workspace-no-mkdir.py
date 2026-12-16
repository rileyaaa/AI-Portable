"""Reject an already-stale W selection before any workspace directory is created."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
OLD = "37d49bbf89dfdce58255ae89272cd3ff1a63de42"
NEW = "ffce83088c99a4856637ce92954c8281b166027b"
EDITS = [["        name = entry or \".\"\n        destination = project(self.base, name, create=True)\n","        name = entry or \".\"\n        # Do not create a directory for a choice made against stale settings.\n        self.require_current_preferences()\n        destination = project(self.base, name, create=True)\n"],["    def save(self, prefs):\n        # The wrapper lock excludes another launcher, not an editor changing\n","    def require_current_preferences(self):\n        # The wrapper lock excludes another launcher, not an editor changing\n"],["                                \"请返回 AI 选择菜单，再重新按 G 修改。[AGY-PREFS-CHANGED]\")\n        prefs.save(self.config)\n","                                \"请返回 AI 选择菜单，再重新按 G 修改。[AGY-PREFS-CHANGED]\")\n\n    def save(self, prefs):\n        self.require_current_preferences()\n        prefs.save(self.config)\n"]]
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CHOICE = "測試 新專案/子資料夾"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def open_w(terminal):
    terminal.need("AI Portable")
    terminal.send("G")
    terminal.need("Google 设置")
    terminal.send("4")
    terminal.need("选择 [1]")
    terminal.send("W")
    terminal.need("work 下的项目目录")


def exit_menu(terminal):
    terminal.send("0")
    terminal.need("AI Portable")
    terminal.send("0")
    terminal.finish()
    check(b"https://accounts.google.com/" not in terminal.text, "settings step opened Google authorization")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-stale-workspace-choice-", dir=os.environ["RUNNER_TEMP"]) as d:
        folder = Path(d).resolve()
        root, archive, host = folder / "候選", folder / "existing-public.zip", folder / "unrelated"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        path = root / "antigravity/home/menu.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        prefs = {"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1",
                 "workspace": ".", "screen": "default"}
        newer = {**prefs, "mode": "accept-edits"}
        original = json.dumps(prefs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        edit = json.dumps(newer, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        dest = root / "work" / CHOICE
        path.write_bytes(original)
        with win["Console"](root, env, columns=130, codepage=936) as ui:
            open_w(ui)
            path.write_bytes(edit)  # a normal separate editor save while waiting for input
            ui.send(CHOICE)
            ui.need("[AGY-PREFS-CHANGED]")
            ui.need("选择 [1]")
            exit_menu(ui)
        check(dest.is_dir() and path.read_bytes() == edit, "legacy warning did not reproduce stale side effect")
        # Clean just the newly created empty directories inside the owned temp fixture.
        dest.rmdir()
        dest.parent.rmdir()
        print("AGY_WORK_SNAPSHOT before=CP936 stale_selection_warned_but_created_unused_directory", flush=True)

        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD, "wrong overlay baseline")
        for before, after in EDITS:
            before, after = before.encode(), after.encode()
            check(data.count(before) == 1, "candidate source anchor differs")
            data = data.replace(before, after, 1)
        check(blob(data) == NEW, "wrong candidate source")
        compile(data, PRODUCT, "exec")
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        path.write_bytes(original)
        with win["Console"](root, env, columns=130, codepage=950) as ui:
            open_w(ui)
            path.write_bytes(edit)
            ui.send(CHOICE)
            ui.need("[AGY-PREFS-CHANGED]")
            ui.need("选择 [1]")
            check(not dest.parent.exists() and path.read_bytes() == edit,
                  "stale action touched the workspace or overwrote the separate editor")
            ui.send("0")
            open_w(ui)
            ui.send(CHOICE)
            ui.need("已保存设置")
            ui.need("选择 [1]")
            exit_menu(ui)
        check(dest.is_dir() and json.loads(path.read_bytes()) == {**newer, "workspace": CHOICE}
              and not list(host.iterdir()) and not list(path.parent.rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"),
              "reopening the current settings did not safely recover the intended nested folder")
        print("AGY_WORK_SNAPSHOT after=CP950 stale_editor_preserved_no_new_directory_then_reopen_saves_requested_nested_path",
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
    print("RESULT=GOOGLE_STALE_W_NO_DIRECTORY; actual Windows BAT and bundled Python; no login or chat", flush=True)


if __name__ == "__main__":
    main()
