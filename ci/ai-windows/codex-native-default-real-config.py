"""Real BAT + native model catalogue: official default must ignore third-party model settings."""
import os
from pathlib import Path
import re
import runpy
import tempfile
import tomllib

HERE = Path(__file__).resolve()
CONFIGURED_MODEL = "configured-third-party-marker"
OTHER_CATALOG = "local-fixture-catalog.json"
MARKERS = (
    b"stock catalog fixture, no account",
    b"version stamp fixture, no account",
)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="portable-codex-native-default-", dir=os.environ["RUNNER_TEMP"]) as t:
        base = Path(t).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        home = root / "home"
        own = ("model-catalog.custom.json", "model-catalog.custom.json.version")
        for name, data in zip(own, MARKERS):
            path = home / name
            check(not path.exists(), "default-profile test input already has derived catalog data")
            path.write_bytes(data)
        separate = home / OTHER_CATALOG
        unrelated_data = b'{"unrelated_test_catalog":true}'
        separate.write_bytes(unrelated_data)
        local = root / "env.local.ps1"
        settings = {
            "OPENAI_API_KEY": "test-only-inert-marker-native-default",
            "CODEX_PROVIDER_MODE": "custom_provider",
            "CODEX_BASE_URL": "http://127.0.0.1:1/v1",
            "CODEX_AUTH_MODE": "menu",
            "CODEX_BROWSER_LOGIN_FLOW": "manual_url",
            "CODEX_MODEL": CONFIGURED_MODEL,
            "CODEX_REASONING_EFFORT": "ultra",
            "CODEX_MODEL_CONTEXT_WINDOW": "8192",
            "CODEX_MODEL_MODALITIES": "text",
            "CODEX_MODEL_CATALOG_JSON": r'home\local-fixture-catalog.json',
            "CODEX_PROXY_ENABLED": "false",
            "CODEX_DISABLE_APPS": "true",
            "CODEX_ENABLE_PLUGINS": "false",
            "CODEX_STARTUP_INTERACTIVE": "true",
        }
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        raw = "".join(f'$env:{key}="{value}"\n' for key, value in settings.items()).encode()
        local.write_bytes(raw)
        lock = root / ".codex-portable.instance.lock"
        with helpers["Console"](root, env, columns=420, codepage=950) as terminal:
            terminal.need("AI Portable")
            terminal.send("1")
            terminal.need("请选择登录方式", timeout=55)
            terminal.send("3")
            terminal.need("是否使用設定檔模型", timeout=25)
            terminal.send("2")
            _, listed = terminal.need_one(["請選擇模型 ("], timeout=45)
            check(re.search(rb"  1\) [A-Za-z0-9._/-]+", listed) is not None,
                  "real native model catalogue was not shown")
            terminal.send("０")
            stage_seen, _ = terminal.need_one(("请选择联网", "请选择思考强度"), timeout=25)
            check(stage_seen == "请选择联网", "native model default still solicited configured reasoning")
            terminal.send("1")
            terminal.need("请选择是否走本地代理")
            terminal.send("1")
            _, oauth = terminal.need_one(["等待官方本机回调"], timeout=65)
            native_login = runpy.run_path(str(root / "tool/codex-manual-login.py"))
            check(probe["has_codex_signin_url"](oauth, native_login),
                  "actual pinned CLI did not reach a complete native manual authorization request")
            check(helpers["held"](lock), "Codex did not hold its package lock during manual wait")
            text = (home / "config.toml").read_text(encoding="utf-8-sig")
            values = tomllib.loads(text)
            check(all(k not in values for k in ("model", "model_reasoning_effort", "model_catalog_json",
                                                "model_context_window", "openai_base_url"))
                  and values.get("chatgpt_base_url") == "https://chatgpt.com/backend-api"
                  and values.get("features", {}).get("image_generation") is not False
                  and not any(token in text for token in (CONFIGURED_MODEL, OTHER_CATALOG, "test-only-inert-marker-native-default",
                                                          "127.0.0.1:1/v1")),
                  "native-default launch retained third-party model metadata")
            check(all(not (home / n).exists() for n in own) and separate.read_bytes() == unrelated_data,
                  "native model default did not discard precisely its old generated catalog")
            print("CODEX_NATIVE_DEFAULT effective_config=official_without_configured_model_effort_context_modalities_catalog",
                  flush=True)
            print("CODEX_NATIVE_DEFAULT native_catalog=original; codepage=950; fullwidth_zero accepted; manual_wait=never_submitted",
                  flush=True)
            with terminal.cv:
                terminal.mark = len(terminal.text)
            os.write(terminal.keys, b"q")
            terminal.need("已取消官方账号登录")
            terminal.need("AI Portable")
            terminal.send("0")
            terminal.finish()
        check(not helpers["held"](lock) and local.read_bytes() == raw
              and not any((home / n).exists() for n in ("auth.json", "auth-browser.json", "auth-account-json.json"))
              and not list(host.iterdir()), "cancel left a package lock, changed wrapper inputs, or touched unrelated paths")
        stage["assert_unchanged"](root, files)
    print("RESULT=WINDOWS_LAUNCH_CONFIG_PASS; no sign-in completion, no model turn, no credential upload", flush=True)


if __name__ == "__main__":
    main()
