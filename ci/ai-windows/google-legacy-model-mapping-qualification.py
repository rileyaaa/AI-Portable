"""Exercise legacy Google model preferences with the real Windows launcher and a synthetic catalog."""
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
OLD_OWNER = "018818eabce0cb24acee7f054111196e8ed43b54dae7cf612ec723f1db6ae8b2"
OLD = "d9b9b62b23314ab1c9ff959a5e8444ee4f9004a8"
NEW = "ff4eb2d8f643ac53d2acb4b9e69f7271b68d2300"
NEW_SHA = "076d8e67427f256e6821aecfec4caafb7e6bb73e62030a66e3055bcc8c7f1071"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "wrong original launcher adapter")
    changes = (
        ("""    return groups


@contextlib.contextmanager
def console_modes""", """    return groups


def confirmed_model_slug(prefs, groups):
    if any(prefs.model == slug and (not prefs.effort or prefs.effort == level)
           for variants in groups.values() for level, slug in variants.items()):
        return prefs.model
    # Old settings could save the base model and thinking level separately.
    # Use only a matching slug actually advertised at that level, not a
    # constructed ID or a different level on an already qualified model.
    if prefs.model and prefs.effort:
        matches = {variants[prefs.effort] for (base, _), variants in groups.items()
                   if base == prefs.model and prefs.effort in variants}
        if len(matches) == 1:
            return matches.pop()
    return ""


@contextlib.contextmanager
def console_modes"""),
        ("""        default = next((i for i, level in enumerate(levels, 1) if variants[level] == self.prefs.model
                        and (not self.prefs.effort or self.prefs.effort == level)), 1)""",
         """        saved_model = confirmed_model_slug(self.prefs, groups)
        default = next((i for i, level in enumerate(levels, 1) if variants[level] == saved_model), 1)"""),
        ("""            confirmed = any(prefs.model == slug and (not prefs.effort or prefs.effort == level)
                            for variants in available.values() for level, slug in variants.items())
            if not confirmed:
                say("未能确认原模型及思考强度，本次沿用 Google 设置。可用 /model 选择。")
            prefs = replace(prefs, model=prefs.model if confirmed else "", effort="")""",
         """            model = confirmed_model_slug(prefs, available)
            if not model:
                say("未能确认原模型及思考强度，本次沿用 Google 设置。可用 /model 选择。")
            prefs = replace(prefs, model=model, effort="")"""),
    )
    text = raw.decode("utf-8")
    for before, after in changes:
        check(text.count(before) == 1, "ambiguous catalog reconciliation change")
        text = text.replace(before, after, 1)
    data = text.encode("utf-8")
    check(blob(data) == NEW and identity(data)["sha256"] == NEW_SHA, "wrong exact patched adapter")
    return data


def synthetic_session(root, env, helpers, model):
    prefs = root / "antigravity/home/menu.json"
    before = prefs.read_bytes()
    with helpers["Console"](root, env, columns=120, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("2")
        terminal.need("FIXTURE_SESSION model=" + model + " proxy=http://127.0.0.1:1080")
        terminal.need("FIXTURE_MODE plan")
        terminal.need("FIXTURE_RENDERER default")
        terminal.send("finish")
        terminal.finish()
        check(b"FIXTURE_MANUAL_AUTH_READY" not in terminal.text, "catalog test entered login")
    check(before == prefs.read_bytes(), "launch rewrote legacy preferences without a save")


def wizard(root, env, helpers, expected):
    prefs = root / "antigravity/home/menu.json"
    with helpers["Console"](root, env, columns=132, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("模型与思考强度：")
        terminal.send("2")
        terminal.need("Fixture Model")
        terminal.send("2")
        terminal.need(f"回车={expected}，0=返回")
        if expected == 2:
            terminal.send("")
            terminal.need("已保存设置")
        else:
            terminal.send("0")  # Old UI offered Low. Don't save the wrong tier.
            terminal.need("模型与思考强度：")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
    if expected == 2:
        check(json.loads(prefs.read_bytes()) == {"model": "fixture-high", "effort": "", "mode": "plan",
              "proxy": "http://127.0.0.1:1080", "workspace": ".", "screen": "default"},
              "wizard saved another tier or changed an unrelated option")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-legacy-catalog-retention-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        stock, auth_mock, host = base / "官方产品树", base / "合成登录包", base / "unrelated"
        auth_mock.mkdir()
        host.mkdir()
        archive = base / "pinned-public-original.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, stock)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identity(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = stock / PRODUCT
        raw = product.read_bytes()
        check(owner() == OLD_OWNER and blob(raw) == OLD, "stock handoff source is not the expected baseline")
        helpers["fixture"](auth_mock, host, official=False)
        target = auth_mock / PRODUCT
        target.write_bytes(raw)
        home = auth_mock / "antigravity/home"
        home.mkdir(parents=True, exist_ok=True)
        marker = home / "synthetic-login.fixture"
        marker.write_bytes(b"fixture-state-only")
        conf = home / "menu.json"
        opts = dict(model="fixture", effort="high", mode="plan", proxy="http://127.0.0.1:1080",
                    workspace=".", screen="default")
        conf.write_bytes(json.dumps(opts).encode("utf-8"))
        env = helpers["fixture_environment"](host)

        synthetic_session(auth_mock, env, helpers, "default")
        wizard(auth_mock, env, helpers, 1)
        check(json.loads(conf.read_bytes()) == opts, "old canceled wizard changed stored legacy input")
        print("PASS old Windows adapter drops a represented legacy High pair and offers Low on Enter", flush=True)
        data = candidate(raw)
        product.write_bytes(data)
        target.write_bytes(data)
        files[PRODUCT] = identity(data)
        synthetic_session(auth_mock, env, helpers, "fixture-high")
        wizard(auth_mock, env, helpers, 2)
        conf.write_bytes(json.dumps(dict(opts, model="fixture-high", effort="low")).encode("utf-8"))
        synthetic_session(auth_mock, env, helpers, "default")
        check(marker.read_bytes() == b"fixture-state-only" and not list(host.iterdir()),
              "catalog replay touched synthetic credentials or host")
        print("PASS exact High variant before spawn and on wizard Enter; conflicting qualified model uses official default",
              flush=True)

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (stock / n).read_bytes())
        (stock / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](stock, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={identity(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={identity(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; actual Windows BAT/Python and synthetic account/catalog; no auth or artifact", flush=True)


if __name__ == "__main__":
    main()
