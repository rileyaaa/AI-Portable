"""Exercise Chinese IME Codex picker input using the actual Windows BAT and core."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
import tomllib


HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "04a6fd090e831dafd0063565dae22b5b003cb475b8a4c2a72e81fe0044c0d6a7"
OLD_BLOB = "0fd61622fbb1c165d210af74f7dc0aef72dcb971"
NEW_BLOB = "3207c2a8d14c93b2d1e906ead9557d1df4adaa0b"
NEW_SHA = "d8edb88332616ae99c769c3ef72f6b2c8be8e2d7631839490a81394437f61020"
EDITS = (
    ("function Read-CodexLoginChoice {", "function ConvertTo-CodexNumericMenuInput {\n    param([string]$Text)\n    # Fold the Chinese IME's full-width digits only at numbered prompts.\n    # Prompts, model IDs, credentials and free-form effort are kept verbatim.\n    $number = $Text.Trim()\n    for ($i = 0; $i -lt 10; $i++) {\n        $number = $number.Replace([char](0xFF10 + $i), [char](0x30 + $i))\n    }\n    return $number\n}\n\nfunction Read-CodexLoginChoice {"),
    ("    $choice = $choice.Trim()", "    $choice = ConvertTo-CodexNumericMenuInput $choice"),
    ("            $answer = [string](Read-Host '是否使用設定檔模型？(1/2，Enter=1)')", "            $answer = ConvertTo-CodexNumericMenuInput ([string](Read-Host '是否使用設定檔模型？(1/2，Enter=1)'))"),
    ("        $answer = [string](Read-Host \"請選擇模型 (1-$($models.Count)，Enter=1，0=預設)\")", "        $answer = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"請選擇模型 (1-$($models.Count)，Enter=1，0=預設)\"))"),
    ("        $value = ([string](Read-Host \"请选择思考强度 (1-$($levels.Count)，回车=$display)\")).Trim()", "        $value = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择思考强度 (1-$($levels.Count)，回车=$display)\"))"),
    ("        $EffortChoice = (Read-Host \"请选择思考强度 (1-$CustomEffortIndex, 回车=默认: $DefEffortDisplay)\").Trim()", "        $EffortChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择思考强度 (1-$CustomEffortIndex, 回车=默认: $DefEffortDisplay)\"))"),
)


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def info(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def adjusted(data):
    check(blob(data) == OLD_BLOB, "picker baseline not the reviewed deployed script")
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    for before, after in EDITS:
        old = before.encode("utf-8").replace(b"\n", newline)
        new = after.encode("utf-8").replace(b"\n", newline)
        check(data.count(old) == 1, "picker edit was not exact")
        data = data.replace(old, new, 1)
    check(blob(data) == NEW_BLOB and info(data)["sha256"] == NEW_SHA, "candidate bytes not exact")
    print(f"CANDIDATE member={PRODUCT} git={NEW_BLOB} sha256={NEW_SHA}", flush=True)
    return data


def choose(native, root, host, codepage, *, before):
    env = native["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    home = root / "home"
    lock = root / ".codex-portable.instance.lock"
    with native["Console"](root, env, columns=440, codepage=codepage) as term:
        term.need("AI Portable")
        term.send("1")
        term.need("请选择登录方式", timeout=90)
        if before:
            term.send("３")
            term.need("登录方式无效", timeout=12)
            term.need("AI Portable")
            term.send("1")
            term.need("请选择登录方式", timeout=90)
            term.send("3")
        else:
            # On the new path retain the same typo-rejecting behavior, then
            # exercise only real full-width digits from the IME.
            term.send("５")
            term.need("登录方式无效", timeout=12)
            term.need("AI Portable")
            term.send("1")
            term.need("请选择登录方式", timeout=90)
            term.send("３")
        term.need("是否使用設定檔模型", timeout=25)
        term.send("2" if before else "２")
        _, listing = term.need_one(["請選擇模型 ("], timeout=50)
        one = re.search(rb"  1\) ([A-Za-z0-9._/-]+)", listing)
        check(one is not None, "actual bundled native model row was not visible")
        model = one.group(1).decode("ascii")
        term.send("１")
        if before:
            term.need("請按編號選擇。", timeout=12)
            term.need("請選擇模型 (")
            term.send("1")
        _, listing = term.need_one(["请选择思考强度"], timeout=25)
        check(("模型: " + model).encode("utf-8") in listing, "effort not rendered for selected real model")
        one = re.search(rb"  1\) [^\r\n]+\(([a-z][a-z0-9_-]*)\)", listing)
        check(one is not None, "actual model-specific first reasoning row was not visible")
        effort = one.group(1).decode("ascii")
        term.send("１")
        if before:
            term.need("请选择该模型列出的档位编号", timeout=12)
            term.need("请选择思考强度")
            term.send("1")
        term.need("请选择联网")
        term.send("1")
        term.need("请选择是否走本地代理")
        term.send("1")
        # Only reach the wrapper's local authorization wait, never open an
        # OAuth link, paste a code, use an account or send a model request.
        term.need("等待官方本机回调", timeout=65)
        check(native["held"](lock), "test-owned Codex launcher lock not held during local login wait")
        cfg = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
        check(cfg.get("model") == model and cfg.get("model_reasoning_effort") == effort,
              "selected model and its exact tier did not reach actual launch configuration")
        with term.cv:
            term.mark = len(term.text)
        os.write(term.keys, b"q")
        term.need("已取消官方账号登录")
        term.need("AI Portable")
        term.send("0")
        term.finish()
    check(not native["held"](lock) and not any((home / name).exists() for name in
              ("auth.json", "auth-browser.json", "auth-account-json.json"))
          and not list((home / "sessions").rglob("*.jsonl")) and not list(host.iterdir()),
          "cancelled picker left an account, task, held lock, or files in the fake ambient profile")
    return (model, effort)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows required")
    repo = HERE.parents[2]
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    prior = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = prior["public_source"](CLEANER, prior["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-codex-ime-pickers-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, archive, host = parent / "便携 Codex 選單", parent / "public.zip", parent / "ambient-host"
        host.mkdir()
        prior["download_baseline"](archive)
        files = prior["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: info(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "candidate input does not match reviewed package")
        baseline = choose(native, root, host, 950, before=True)
        print("PASS before (CP950): full-width login number was rejected and both native-catalog numbered "
              "pickers reprompted; ASCII reached the exact original setting", flush=True)
        path = root / PRODUCT
        data = adjusted(path.read_bytes())
        path.write_bytes(data)
        files[PRODUCT] = info(data)
        for page in (950, 936):
            selected = choose(native, root, host, page, before=False)
            check(selected == baseline, "full-width picks did not match the ASCII control")
            print(f"PASS after (CP{page}): original Codex official auth selector, catalog and tier accept full-width "
                  "choices, launch configuration matches ASCII, invalid index still stops, no account used", flush=True)
        generated = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                            lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(generated)
        files[CLEANER] = info(generated)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        prior["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={info(generated)['sha256']}", flush=True)
    check(not parent.exists(), "test scratch not reclaimed")
    print("PASS only disposable Windows source-pinned runtime; no account, model request, artifact or archive", flush=True)


if __name__ == "__main__":
    main()
