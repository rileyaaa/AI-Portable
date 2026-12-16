"""Qualify explicit Google account menu confirmations in a disposable Windows console."""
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
OLD_OWNER = "84a37c40887e912d7444ba465a5049ebad35d47dd2be5c02bb6ae7845161be8a"
OLD = "b87311793665cd0805e1d8a2776b419a51c3a7c6"
NEW = "d9b9b62b23314ab1c9ff959a5e8444ee4f9004a8"
NEW_SHA = "d5de8e5018e9979c63b9f224a5d15412276e4df3f8c292b59290414a0688353c"
MENU = "选择 [1]"
DONE = "已退出 Google 账号"
FAILED = "无法确认已退出 Google 账号"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(before):
    check(blob(before) == OLD, "old confirmation bytes changed")
    text = before.decode("utf-8")
    anchor = "def numbered(title, choices, *, default=1):"
    check(text.count(anchor) == 1, "confirmation helper anchor changed")
    text = text.replace(anchor, """def confirm_account(prompt):
    # Only an explicit single-letter yes confirms these account actions.
    # A Chinese IME may render that same key in full width.
    return input(prompt).strip().lower() in ("y", "ｙ")


""" + anchor, 1)
    for sentence in ("先退出原账号再手动登录，取消登录不会恢复原账号。确认切换？ [y/N] > ",
                     "退出当前 Google 账号？ [y/N] > "):
        old = f'input("{sentence}").strip().lower() == "y"'
        check(text.count(old) == 1, "confirmation entry anchor changed")
        text = text.replace(old, f'confirm_account("{sentence}")', 1)
    data = text.encode("utf-8")
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate differs from expected source")
    return data


def drive(root, host, helpers, rows):
    prefs = root / "antigravity/home/menu.json"
    saved = prefs.read_bytes()
    env = helpers["fixture_environment"](host)
    actual = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity",
                             "--antigravity-menu"], cwd=root, env=env,
                            input=("\n".join(rows) + "\n").encode("utf-8"),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=65)
    output = (actual.stdout + b"\n" + actual.stderr).decode("utf-8", "replace")
    # Match and count full messages, not "已退出" as a substring of a failure.
    failures = output.count(FAILED)
    completed = output.replace(FAILED, "").count(DONE)
    counters = (completed, failures, output.count("[AGY-TTY]"))
    summary = {"rc": actual.returncode, "menu": output.count(MENU),
               "native_exit": completed, "native_unconfirmed": failures, "switch_tty_gate": counters[2]}
    print("GOOGLE_CONFIRM " + json.dumps(summary, sort_keys=True), flush=True)
    check(actual.returncode == 0 and output.count(MENU) >= 2 and "尚未登录 Google 官方账号" in output and
          "https://accounts.google.com/" not in output and "[AGY-AUTH-EXIT]" not in output,
          "unexpected fixed outcome from original Windows BAT; no raw authorization output logged")
    check(not helpers["held"](root / ".antigravity.instance.lock") and prefs.read_bytes() == saved and
          not list(prefs.parent.rglob("*oauth-token*")) and not list(host.iterdir()),
          "test-only signed-out profile or unrelated host changed, or a lock remained")
    return counters


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-account-confirm-ime-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携 Google", base / "unrelated", base / "existing.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        path = root / PRODUCT
        check(owner() == OLD_OWNER and blob(path.read_bytes()) == OLD, "unexpected baseline package")
        prefs = root / "antigravity/home/menu.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text(json.dumps({"model": "", "effort": "", "mode": "", "workspace": ".",
                                     "proxy": "http://127.0.0.1:1", "screen": "default"}), encoding="utf-8")
        ignored = drive(root, host, helpers, ["4", "5", "7", "Ｙ", "6", "ｙ", "0"])
        check(ignored == (0, 0, 0), "old account menu recognized full-width yes; no repair needed")
        ascii_result = drive(root, host, helpers, ["4", "5", "7", "y", "0"])
        check(sum(ascii_result[:2]) == 1 and ascii_result[2] == 0,
              "ASCII control did not run the original native signed-out logout")
        data = candidate(path.read_bytes())
        path.write_bytes(data)
        files[PRODUCT] = item(data)
        changed = drive(root, host, helpers,
                        ["4", "5", "7", "", "7", "Ｎ", "7", "ＹＥＳ", "7", "Ｙ",
                         "6", "", "6", "ｎ", "6", "ＹＥＳ", "6", "ｙ", "0"])
        check(changed == (*ascii_result[:2], 1), "explicit full-width decision or noninteractive switch gate differed")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; real Windows BAT and pinned signed-out native logout, redirected UTF-8 input; no authorization or artifact",
              flush=True)


if __name__ == "__main__":
    main()
