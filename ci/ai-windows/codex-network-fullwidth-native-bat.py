"""Quantify full-width Codex network choices in the actual Windows launcher."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
OLD = "cd1bcf19d207b6d2d90c5566e653b5bbf8475552"
NEW = "6a2ed9ce5b2d1f5dd9cebbf10b1efffb01b5fbb9"
NEW_SHA = "a3428f4d3cb646b32af114687205d22abe3e3ef80a82b547ac11917b6ae370a6"
EDITS = json.loads(r'''[["        $JsonProxyChoice = Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"","        $JsonProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"))"],["    $NetChoice = Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"","    $NetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"))"],["        $ProxyChoice = Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"","        $ProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"))"],["        $ProxyNetChoice = Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"","        $ProxyNetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"))"]]''')
MODEL = "portable-configured-interactive-model"

def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def legacy(raw):
    check(blob(raw) == NEW and item(raw)["sha256"] == NEW_SHA, "staged product does not match main")
    s = raw.decode("utf-8")
    for before, after in EDITS:
        check(s.count(after) == 1, "exact full-width change cannot be reversed for control")
        s = s.replace(after, before, 1)
    data = s.encode()
    check(blob(data) == OLD, "legacy bytes differ")
    return data


def pick(t, *, changed):
    t.need("AI Portable")
    t.send("1")
    t.need("请选择登录方式", timeout=90)
    t.send("1")
    mark, text = t.need_one(("请选择思考强度", "是否使用設定檔模型", "請選擇模型 ("), timeout=60)
    check(mark == "请选择思考强度" and MODEL.encode() in text, "configured API model lost")
    t.send("")
    t.need("请选择联网")
    t.send("２")
    t.need("请选择是否走本地代理")
    t.send("２")
    launch = "Codex Portable 严格便携模式已启动"
    extra = "请选择联网命令是否走代理"
    at, _ = t.need_one((launch, extra), timeout=70)
    check(at == (extra if changed else launch), "actual WinPS full-width network branch differs")
    if changed:
        t.send("２")
        t.need(launch)


def api_trial(root, env, helpers, requests, proxy, *, changed):
    lock = root / ".codex-portable.instance.lock"
    with helpers["Console"](root, env, columns=260, codepage=950 if changed else 936) as terminal:
        pick(terminal, changed=changed)
        cfg = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
        expected = str(changed).lower()
        values = cfg["shell_environment_policy"]["set"]
        check(cfg["model"] == MODEL and cfg["sandbox_mode"] == "workspace-write" and
              cfg["sandbox_workspace_write"]["network_access"] is changed and
              all(values[name] == expected for name in ("CODEX_PROXY_ENABLED", "CODEX_PROXY_FOR_SUBPROCESS",
                                                         "CODEX_SANDBOX_NETWORK_ACCESS")),
              "network/proxy switches do not match intended choices")
        for label in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            check(values.get(label) == (proxy if changed else None), "unexpected networking env for child")
        terminal.need("0.177.3", timeout=50)
        check(helpers["held"](lock) and not requests.is_set(), "native CLI lock or no-turn boundary did not hold")
        print(f"CODEX_NETWORK_NATIVE candidate={changed} fullwidth_2 sent; "
              f"shell_network={expected} model_proxy={expected} subprocess_proxy={expected}; no request", flush=True)
    deadline = time.monotonic() + 18
    while helpers["held"](lock) and time.monotonic() < deadline:
        time.sleep(.25)
    check(not helpers["held"](lock) and not requests.is_set(), "controlled close left a lock or sent a model turn")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    endpoint = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    with tempfile.TemporaryDirectory(prefix="portable-codex-network-keys-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        product = root / PRODUCT
        data = product.read_bytes()
        old = legacy(data)
        # Accept the audited env.ps1 network/sandbox preset rather than
        # attempting to override protected policy via env.local.ps1.
        defaults = (root / "env.ps1").read_bytes()
        check(b'$env:CODEX_SANDBOX_MODE = "workspace-write"' in defaults and
              b'$env:CODEX_SANDBOX_NETWORK_ACCESS = "false"' in defaults,
              "packaged preset differs from expected control")
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        with endpoint["closed_model_service"]() as (url, requests):
            port = urlsplit(url).port
            settings = root / "env.local.ps1"
            local = {
                "OPENAI_API_KEY": "test-only-inert-portable-tui-marker", "CODEX_AUTH_MODE": "menu",
                "CODEX_MODEL": MODEL, "CODEX_REASONING_EFFORT": "medium", "CODEX_BASE_URL": url,
                "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_STARTUP_INTERACTIVE": "true",
                "CODEX_PROXY_ENABLED": "false", "CODEX_PROXY_FOR_SUBPROCESS": "false",
                "CODEX_PROXY_PROTOCOL": "http", "CODEX_PROXY_HOST": "127.0.0.1", "CODEX_PROXY_PORT": str(port),
                "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true",
            }
            content = "".join(f'$env:{n}="{v}"\n' for n,v in local.items()).encode()
            settings.write_bytes(content)
            proxy = f"http://127.0.0.1:{port}"
            product.write_bytes(old)
            api_trial(root, env, helpers, requests, proxy, changed=False)
            product.write_bytes(data)
            api_trial(root, env, helpers, requests, proxy, changed=True)
            check(settings.read_bytes() == content and not requests.is_set() and not list(host.iterdir())
                  and not (root / "home/auth-browser.json").exists()
                  and not (root / "home/auth-account-json.json").exists(),
                  "test changed configuration, account snapshots, unrelated host, or made a model turn")
        stage["assert_unchanged"](root, files)
        print("DONE=ACTUAL_WINDOWS_BAT_AND_NATIVE_CODEX; no login or model turn", flush=True)


if __name__ == "__main__":
    main()
