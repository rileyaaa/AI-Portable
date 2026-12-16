"""Reset only the model choice without a Google account or a catalog request."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "88e206dd67766a68f758b41f2f31aa6c97363ae5f5e0664749c536dc4197607d"
OLD = "78a2a6704d94ffbea740f863e30353513059c09b"
NEW = "12a0d33ea5476da02fd8c75556223990943aba84"
NEW_SHA = "d035bd79f6ef0b5287726ed34f7e603744156c4a57a716ad204e7238e4a194ae"
EDITS = json.loads(r'''[["        \"０１２３４５６７８９ＤｄＩｉＱｑＲｒＴｔＷｗ\",\n        \"0123456789DdIiQqRrTtWw\",","        \"０１２３４５６７８９ＤｄＩｉＭｍＱｑＲｒＴｔＷｗ\",\n        \"0123456789DdIiMmQqRrTtWw\","],["                print(\"  [2] 模型与思考强度：\" + (self.prefs.model or \"沿用官方设置\"))\n                print(\"  [3] 执行模式：\"","                print(\"  [2] 模型与思考强度：\" + (self.prefs.model or \"沿用官方设置\"))\n                if self.prefs.model or self.prefs.effort:\n                    print(\"  [M] 只恢复官方默认模型与思考强度（无需登录）\")\n                print(\"  [3] 执行模式：\""],["                elif action == \"d\":\n                    self.save(Preferences(proxy=self.prefs.proxy, workspace=self.prefs.workspace,\n                                          screen=self.prefs.screen))\n                elif action == \"1\":","                elif action == \"d\":\n                    self.save(Preferences(proxy=self.prefs.proxy, workspace=self.prefs.workspace,\n                                          screen=self.prefs.screen))\n                elif action == \"m\" and (self.prefs.model or self.prefs.effort):\n                    self.save(replace(self.prefs, model=\"\", effort=\"\"))\n                elif action == \"1\":"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original Google model settings differ")
    s = raw.decode("utf-8")
    for a, b in EDITS:
        check(s.count(a) == 1, "model reset anchor differs")
        s = s.replace(a, b, 1)
    data = s.encode()
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "exact candidate reset differs")
    return data


def open_settings(terminal):
    terminal.need("AI Portable")
    terminal.send("G")
    terminal.need("Google 设置")
    terminal.need("执行模式：plan")
    terminal.need("回车=开始会话")


def back_and_close(terminal):
    terminal.send("0")
    terminal.need("AI Portable")
    terminal.send("0")
    terminal.finish()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-model-reset-", dir=os.environ["RUNNER_TEMP"]) as tmp:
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
        check(owner() == OWNER and blob(old) == OLD, "original portable package differs")
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        work = root / "work/opt-in-project"
        work.mkdir(parents=True, exist_ok=True)
        original = dict(model="previously-selected-fixture", effort="high", mode="plan",
                        proxy="http://127.0.0.1:1", workspace="opt-in-project", screen="default")
        initial = json.dumps(original).encode()
        pref.write_bytes(initial)
        with helpers["Console"](root, env, columns=512, codepage=936) as terminal:
            open_settings(terminal)
            terminal.need("模型与思考强度：previously-selected-fixture")
            terminal.send("2")
            terminal.need("粘贴时此窗口不回显字符")
            terminal.need_google_link(probe["has_google_signin_url"])
            print("GOOGLE_MODEL_RESET original model_menu=requires_native_manual_authorization", flush=True)
            # Never copy, use, open or submit the URL; close the isolated console.
        check(pref.read_bytes() == initial, "baseline authorization changed local model preferences")

        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        expect = {**original, "model": "", "effort": ""}
        with helpers["Console"](root, env, columns=512, codepage=950) as terminal:
            open_settings(terminal)
            terminal.need("只恢复官方默认模型与思考强度")
            terminal.send("Ｍ")
            terminal.need("模型与思考强度：沿用官方设置")
            terminal.need("执行模式：plan")
            terminal.need("回车=开始会话")
            back_and_close(terminal)
            check(b"https://accounts.google.com/" not in terminal.text and b"[AGY-AUTH-" not in terminal.text,
                  "candidate model reset displayed any account challenge")
        saved = pref.read_bytes()
        check(json.loads(saved) == expect, "reset changed execution, proxy, work, or terminal settings")
        with helpers["Console"](root, env, columns=512, codepage=950) as terminal:
            open_settings(terminal)
            terminal.need("模型与思考强度：沿用官方设置")
            check("只恢复官方默认模型与思考强度".encode() not in terminal.text, "reset is still shown without a saved model")
            back_and_close(terminal)
        check(pref.read_bytes() == saved and work.is_dir() and not list(pref.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()), "reset changed account data, work or unrelated host")
        print("GOOGLE_MODEL_RESET candidate G_then_fullwidth_M=restored_native_defaults without_login; "
              "mode_proxy_work_renderer=retained; reopened_same_preferences", flush=True)

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; genuine signed-out Google prompt only, offline settings recovery", flush=True)


if __name__ == "__main__":
    main()
