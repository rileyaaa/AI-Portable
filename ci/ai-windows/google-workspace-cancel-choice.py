"""Run the Google working-directory picker in the shipped Windows BAT."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
OLD = "31000312c80e996bf1d7f3240d02c3f1cf3cc2fb"
NEW = "2b85a03105c020b0c6fa1bbe0252251e78bd62e3"
BEFORE = "        name = input(\"work 下的项目目录（回车返回 work，缺少时创建）> \").strip() or \".\"\n"
AFTER = "        entry = input(\"work 下的项目目录（回车选 work，Q 取消，缺少时创建）> \").strip()\n        if menu_key(entry) == \"q\":\n            return\n        name = entry or \".\"\n"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def open_picker(term, *, unavailable=False):
    term.need("AI Portable")
    term.send("G")
    term.need("Google 设置")
    if unavailable:
        term.need("[W] 原工作目录已移动")
    else:
        term.send("4")
        term.need("选择 [1]")
    term.send("W")
    term.need("work 下的项目目录")


def finish(term):
    term.send("0")
    term.need("AI Portable")
    term.send("0")
    term.finish()
    check(b"https://accounts.google.com/" not in term.text, "picker started Google auth")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-work-choice-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "public.zip", base / "host"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        work = root / "work"
        prefs_path = root / "antigravity/home/menu.json"
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        prefs = {"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1",
                 "workspace": "目前 專案", "screen": "default"}
        raw = json.dumps(prefs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        prefs_path.write_bytes(raw)
        existing = work / prefs["workspace"]
        existing.mkdir(parents=True)
        fixture = existing / "test-project.txt"
        fixture.write_bytes(b"retain normal project data\n")

        with win["Console"](root, env, columns=120, codepage=936) as term:
            open_picker(term)
            term.send("q")
            term.need("已保存设置")
            finish(term)
        check(json.loads(prefs_path.read_bytes()) == {**prefs, "workspace": "q"} and (work / "q").is_dir(),
              "baseline did not let a mistaken cancel create and choose an unwanted directory")
        (work / "q").rmdir()
        prefs_path.write_bytes(raw)
        print("AGY_WORK_PICK baseline=CP936 q_created_directory_and_changed_preference", flush=True)

        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD and data.count(BEFORE.encode()) == 1, "wrong baseline")
        data = data.replace(BEFORE.encode(), AFTER.encode(), 1)
        check(blob(data) == NEW, "wrong candidate")
        compile(data, PRODUCT, "exec")
        product.write_bytes(data)
        files[PRODUCT] = item(data)

        with win["Console"](root, env, columns=120, codepage=950) as term:
            open_picker(term)
            term.need("Q 取消")
            term.send("Ｑ")
            term.need("选择 [1]")
            check(prefs_path.read_bytes() == raw and not (work / "q").exists() and not (work / "Ｑ").exists(),
                  "CP950 cancel created a directory or rewrote settings")
            term.send("W")
            term.need("work 下的项目目录")
            term.send(r".\q")
            term.need("已保存设置")
            check(json.loads(prefs_path.read_bytes()) == {**prefs, "workspace": r".\q"} and (work / "q").is_dir(),
                  "deliberately selecting a real project named q stopped working")
            term.need("选择 [1]")
            term.send("W")
            term.need("work 下的项目目录")
            term.send("")
            term.need("已保存设置")
            term.need("选择 [1]")
            finish(term)
        check(json.loads(prefs_path.read_bytes()) == {**prefs, "workspace": "."},
              "previous intentional Enter shortcut to work root changed")
        print("AGY_WORK_PICK candidate=CP950 fullwidth_Q_unchanged explicit_q_path_and_enter_preserved", flush=True)

        # Reopen an ordinary missing/moved path through G's separate direct W entry.
        old_missing = {**prefs, "workspace": "已移走"}
        missing_raw = json.dumps(old_missing, ensure_ascii=False).encode("utf-8")
        prefs_path.write_bytes(missing_raw)
        with win["Console"](root, env, columns=120, codepage=936) as term:
            open_picker(term, unavailable=True)
            term.send("Q")
            term.need("[W] 原工作目录已移动")
            check(prefs_path.read_bytes() == missing_raw and not (work / "已移走").exists(),
                  "cancel rewrote a missing project or cleared its unavailable warning")
            term.send("W")
            term.need("work 下的项目目录")
            term.send(existing.name)
            term.need("已保存设置")
            term.need("Google 设置")
            finish(term)
        check(json.loads(prefs_path.read_bytes()) == prefs and fixture.read_bytes() == b"retain normal project data\n"
              and not list(host.iterdir()) and not list(prefs_path.parent.rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"),
              "unexpected writes, lock, or changed project preferences after intentional recovery")
        print("AGY_WORK_PICK candidate=CP936 moved_cancel_stays_available intentional_recovery_saved", flush=True)

        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=GOOGLE_WORK_PICK_CANCEL; actual Windows BAT and bundled Python, no native Google session", flush=True)


if __name__ == "__main__":
    main()
