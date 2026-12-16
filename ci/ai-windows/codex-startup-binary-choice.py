"""Verify that normal Codex menu typos are not explicit consent to use defaults."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
MODEL = "portable-configured-interactive-model"
NET = "请选择联网"
PROXY = "请选择是否走本地代理"
TOOL = "请选择联网命令是否走代理"
READY = "Codex Portable 严格便携模式已启动"
INVALID = "请输入 1 或 2；只有直接按回车才使用默认值。"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def configure(root, url):
    # Only this owned, freshly extracted fixture simulates a user who
    # explicitly configured their network defaults on. Do not edit env.ps1
    # in the repository or the user's package.
    settings = root / "env.ps1"
    current = settings.read_bytes()
    old = b'$env:CODEX_SANDBOX_NETWORK_ACCESS = "false"'
    check(current.count(old) == 1, "unexpected public preset")
    settings.write_bytes(current.replace(old, b'$env:CODEX_SANDBOX_NETWORK_ACCESS = "true"', 1))
    port = urlsplit(url).port
    wish = {
        "OPENAI_API_KEY": "test-only-local-codex-interactive-marker-not-a-credential",
        "CODEX_AUTH_MODE": "menu", "CODEX_BASE_URL": url, "CODEX_PROVIDER_MODE": "custom_provider",
        "CODEX_MODEL": MODEL, "CODEX_REASONING_EFFORT": "medium", "CODEX_STARTUP_INTERACTIVE": "true",
        "CODEX_PROXY_ENABLED": "true", "CODEX_PROXY_FOR_SUBPROCESS": "true", "CODEX_PROXY_PROTOCOL": "http",
        "CODEX_PROXY_HOST": "127.0.0.1", "CODEX_PROXY_PORT": str(port),
        "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true",
    }
    local = root / "env.local.ps1"
    data = "".join(f'$env:{key}="{value}"\n' for key, value in wish.items()).encode("utf-8")
    local.write_bytes(data)
    return local, data, current


def menu_start(ui):
    ui.need("AI Portable")
    ui.send("1")
    ui.need("请选择登录方式", timeout=90)
    ui.send("1")
    mark, block = ui.need_one(("请选择思考强度", "是否使用設定檔模型", "請選擇模型 ("), timeout=60)
    check(mark == "请选择思考强度" and MODEL.encode() in block, "configured API startup model not selected")
    ui.send("")
    ui.need(NET)


def correct_invalid(ui, prompt, invalid, allowed):
    ui.send(invalid)
    ui.need(INVALID, timeout=25)
    ui.need(prompt, timeout=25)
    check(READY.encode() not in ui.text[ui.mark:], "invalid answer started a native session")
    ui.send(allowed)


def trial(root, env, win, requests, proxy, *, mode, cp):
    lock = root / ".codex-portable.instance.lock"
    with win["Console"](root, env, columns=260, codepage=cp) as ui:
        menu_start(ui)
        if mode == "original":
            ui.send("3")
            ui.need(PROXY)
            ui.send("３")
            ui.need(TOOL)
            ui.send("x")
            ui.need(READY)
        elif mode == "corrected":
            correct_invalid(ui, NET, "３", "２")
            ui.need(PROXY)
            correct_invalid(ui, PROXY, "x", "２")
            ui.need(TOOL)
            correct_invalid(ui, TOOL, "3", "１")
            ui.need(READY)
        elif mode == "blank":
            ui.send("")
            ui.need(PROXY)
            ui.send("")
            ui.need(TOOL)
            ui.send("")
            ui.need(READY)
        else:
            correct_invalid(ui, NET, "x", "１")
            ui.need(PROXY)
            correct_invalid(ui, PROXY, "３", "１")
            reached, _ = ui.need_one((TOOL, READY), timeout=60)
            check(reached == READY, "explicitly disabling network and proxy still offered a subprocess proxy")
        cfg = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
        values = cfg["shell_environment_policy"]["set"]
        toggles = {name: values.get(name) for name in ("CODEX_PROXY_ENABLED", "CODEX_PROXY_FOR_SUBPROCESS",
                                                        "CODEX_SANDBOX_NETWORK_ACCESS")}
        expected = mode != "off"
        check(cfg["model"] == MODEL and cfg["sandbox_mode"] == "workspace-write" and
              cfg["sandbox_workspace_write"]["network_access"] is expected and
              toggles["CODEX_PROXY_ENABLED"] == str(expected).lower() and
              toggles["CODEX_SANDBOX_NETWORK_ACCESS"] == str(expected).lower(), "native launch differs from chosen policy")
        if mode in ("original", "blank"):
            check(toggles["CODEX_PROXY_FOR_SUBPROCESS"] == "true" and values.get("HTTP_PROXY") == proxy,
                  "current default subprocess proxy was not reproducible on an invalid answer")
        elif mode == "corrected":
            check(toggles["CODEX_PROXY_FOR_SUBPROCESS"] == "false" and values.get("HTTP_PROXY") is None,
                  "explicit subprocess proxy off was not respected")
        else:
            check(values.get("HTTP_PROXY") is None, "proxy off still reached child command settings")
        ui.need("0.177.3", timeout=50)
        check(win["held"](lock) and not requests.is_set(), "native original or no-model-turn boundary not confirmed")
        print(f"CODEX_STARTUP_BINARY_CHOICE mode={mode} cp={cp} " +
              json.dumps(toggles, sort_keys=True) + " model_turn=no", flush=True)
    until = time.monotonic() + 18
    while win["held"](lock) and time.monotonic() < until:
        time.sleep(.22)
    check(not requests.is_set() and not win["held"](lock), "controlled native exit left lock or made a model turn")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    endpoint = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    with tempfile.TemporaryDirectory(prefix="portable-codex-binary-choices-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        root, host, archive = base / "便携", base / "unrelated", base / "published.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        with endpoint["closed_model_service"]() as (url, sent):
            local, expected, factory = configure(root, url)
            trial(root, env, win, sent, f"http://127.0.0.1:{urlsplit(url).port}", mode="original", cp=950)
            check(local.read_bytes() == expected and not list(host.iterdir())
                  and not (root / "home/auth-browser.json").exists()
                  and not (root / "home/auth-account-json.json").exists(),
                  "test changed user-like config, host state or an account")
            (root / "env.ps1").write_bytes(factory)
        stage["assert_unchanged"](root, files)
    print("RESULT=ORIGINAL_CODEX_STARTUP_TYPO_SELECTS_DEFAULTS; local-only no-account/no-generation test", flush=True)


if __name__ == "__main__":
    main()
