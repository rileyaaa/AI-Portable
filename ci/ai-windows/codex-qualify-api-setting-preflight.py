"""Portable Windows start menu: configuration errors go back before session choices."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import tomllib


HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "b68ba06ca64198c8a4b58b72b7132ac8e73675b04e9af96b79c4ed0d5dc43223"
OLD = "8005db9c92649b1007a3fb4319e39da3728b0e57"
NEW = "56811fe5a2acec734c45ac726f4a95bbbf99648e"
EDITS = json.loads(r'''[["    $LoginChoice = Read-CodexLoginChoice\r\n    if ($LoginChoice -eq '0') { exit 80 }\r\n    if ($LoginChoice -eq \"2\") {","    $LoginChoice = Read-CodexLoginChoice\r\n    if ($LoginChoice -eq '0') { exit 80 }\r\n    if ($LoginChoice -notin @('2','3','4')) {\r\n        # API uses only the configured model. Don't pose setup questions for\r\n        # a session that can't start, or require an API key for local Ollama.\r\n        if (Test-IsBlankOrPlaceholder (([string]$env:CODEX_MODEL).Trim()) @(\"你的模型名称\")) {\r\n            Write-Host '请先在便携设置 env.ps1 或 env.local.ps1 填写 CODEX_MODEL，再选择 API。[CODEX-API-MODEL]' -ForegroundColor Yellow\r\n            exit 80\r\n        }\r\n        if ((Get-CodexConfiguredProviderMode) -eq 'custom_provider' -and\r\n            (Test-IsBlankOrPlaceholder $env:OPENAI_API_KEY $CodexApiKeyPlaceholders)) {\r\n            Write-Host '请先在便携设置 env.ps1 或 env.local.ps1 填写 OPENAI_API_KEY，再选择 API。[CODEX-API-KEY]' -ForegroundColor Yellow\r\n            exit 80\r\n        }\r\n    }\r\n    if ($LoginChoice -eq \"2\") {"]]''')
LOGIN = "请选择登录方式"
EFFORT = "请选择思考强度"
NET = "请选择联网"
PROXY = "请选择是否走本地代理"
MISSING_MODEL = "[CODEX-API-MODEL]"
MISSING_KEY = "[CODEX-API-KEY]"
INERT_KEY = "local-fixture-only-not-a-credential"
MODEL = "gpt-6.2-sol"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def item(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def configure(root, *, model=MODEL, key="", provider="custom_provider", base_url="http://127.0.0.1:1/v1"):
    path = root / "env.local.ps1"
    data = dict(CODEX_MODEL=model, OPENAI_API_KEY=key, CODEX_PROVIDER_MODE=provider, CODEX_BASE_URL=base_url,
                CODEX_AUTH_MODE="menu", CODEX_REASONING_EFFORT="medium", CODEX_STARTUP_INTERACTIVE="true",
                CODEX_PROXY_ENABLED="false", CODEX_ENABLE_PLUGINS="false", CODEX_DISABLE_APPS="true")
    path.write_bytes("".join(f'$env:{k}="{v}"\n' for k, v in data.items()).encode("utf-8-sig"))
    return path.read_bytes()


def choose(ui, reply):
    ui.need("AI Portable")
    ui.send("1")
    ui.need(LOGIN)
    ui.send(reply)


def unlocked(helpers, root):
    lock = root / ".codex-portable.instance.lock"
    limit = time.monotonic() + 15
    while helpers["held"](lock) and time.monotonic() < limit:
        time.sleep(.2)
    check(not helpers["held"](lock), "Codex still owns the test window lock")


def rejected(helpers, root, env, old, *, cp, reply, marker, google=False, **config):
    before = configure(root, **config)
    with helpers["Console"](root, env, columns=164, codepage=cp) as ui:
        choose(ui, reply)
        selected, window = ui.need_one((marker, EFFORT, NET, PROXY), timeout=60)
        check(selected == marker and all(x.encode() not in window for x in (EFFORT, NET, PROXY)),
              "missing API configuration still prompted for per-session options")
        if marker == MISSING_KEY:
            check("填写 OPENAI_API_KEY".encode() in window, "missing key prompt did not name the setting")
        else:
            check("填写 CODEX_MODEL".encode() in window, "missing model prompt did not name the setting")
        ui.need("AI Portable")
        if google:
            ui.send("G")
            ui.need("Google 设置")
            ui.send("D")
            ui.need("已保存设置")
            ui.send("0")
            ui.need("AI Portable")
        ui.send("0")
        ui.finish()
        check(INERT_KEY.encode() not in ui.text and b"https://accounts.google.com/" not in ui.text,
              "configuration warning echoed an API key or triggered a network login")
    check((root / "env.local.ps1").read_bytes() == before and
          all((root / "home" / n).read_bytes() == v for n, v in old.items()) and
          not (root / "home/auth-transition.block").exists(),
          "rejected start changed prior selected mode, active auth or settings")
    unlocked(helpers, root)
    print(f"CODEX_API_START_PREFLIGHT after={marker} cp={cp} no_extra_questions=True "
          f"prior_auth_preserved=True google_G_reachable={google}", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    api = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-startup-api-configuration-", dir=os.environ["RUNNER_TEMP"]) as temp:
        base = Path(temp).resolve()
        root, host, archive = base / "便携包", base / "unrelated", base / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        launcher = root / PRODUCT
        original = launcher.read_bytes()
        home = root / "home"
        dummy = b'{"auth_mode":"chatgpt","tokens":{"refresh_token":"inert-fixture-only"}}'
        state = {"auth.json": dummy, "auth-browser.json": dummy, "mode": b"browser"}
        check(owner() == OLD_OWNER and blob(original) == OLD and not any((home / n).exists() for n in state),
              "previous public package was not the exact reviewed tree without accounts")
        for name, data in state.items():
            (home / name).write_bytes(data)
        configure(root)
        with helpers["Console"](root, env, columns=160, codepage=950) as ui:
            choose(ui, "1")
            result, _ = ui.need_one((EFFORT, MISSING_KEY), timeout=70)
            check(result == EFFORT, "old missing-key prompt did not ask for thinking strength")
        unlocked(helpers, root)
        print("CODEX_API_START_PREFLIGHT before=unset_key_old_asks_reasoning", flush=True)

        src = original.decode("utf-8")
        for a, b in EDITS:
            check(src.count(a) == 1, "reviewed startup anchor changed")
            src = src.replace(a, b, 1)
        current = src.encode("utf-8")
        check(blob(current) == NEW, "prepared launcher differs from candidate hash")
        launcher.write_bytes(current)
        files[PRODUCT] = item(current)
        rejected(helpers, root, env, state, cp=950, reply="１", marker=MISSING_KEY, google=True)
        rejected(helpers, root, env, state, cp=936, reply="", marker=MISSING_MODEL, model="你的模型名称", key=INERT_KEY)
        rejected(helpers, root, env, state, cp=936, reply="1", marker=MISSING_KEY, key="在这里填写你的中转Key")

        # The negative cases used inert browser-shaped files; the positive
        # TUI starts from a plain API profile without any active account.
        (home / "auth.json").unlink()
        (home / "mode").write_bytes(b"api")
        with api["closed_model_service"]() as (endpoint, requests):
            for name, key, provider in (("configured_api", INERT_KEY, "custom_provider"),
                                        ("local_ollama_without_key", "", "local_ollama")):
                configure(root, key=key, provider=provider, base_url=endpoint)
                with helpers["Console"](root, env, columns=150, codepage=936) as ui:
                    choose(ui, "1")
                    result, window = ui.need_one((EFFORT, MISSING_KEY, MISSING_MODEL), timeout=70)
                    check(result == EFFORT and MODEL.encode() in window,
                          "valid configuration did not reach its original model effort setting")
                    # Do not start an actual model turn or depend on an Ollama
                    # server. The full custom API test also reaches real startup.
                    if key:
                        ui.send("")
                        ui.need(NET)
                        ui.send("1")
                        ui.need(PROXY)
                        ui.send("1")
                        ui.need("Codex Portable 严格便携模式已启动", timeout=90)
                        ui.need("0.177.3", timeout=90)
                        conf = tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))
                        check(conf.get("model") == MODEL and conf.get("model_reasoning_effort") == "medium",
                              "valid API settings not handed to native core")
                unlocked(helpers, root)
                print(f"CODEX_API_START_PREFLIGHT unchanged={name} selects_configured_model=True", flush=True)
            check(not requests.is_set() and not list(host.iterdir()) and
                  (home / "auth-browser.json").read_bytes() == dummy,
                  "ordinary menu tests changed prior credentials, host data or submitted model requests")

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(current)} sha256={item(current)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=CODEX_API_CONFIGURATION_PREFLIGHT; original Windows cold chooser; no live account or model turn")


if __name__ == "__main__":
    main()
