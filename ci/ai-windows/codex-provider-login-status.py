"""Windows regression for API login status reflecting the configured provider."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import tomllib

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "34609cf78e69fc53ddd560c527f62e3390c07225"
EDITS = [["function Test-IsBlankOrPlaceholder {\r\n    param([string]$Value, [string[]]$Placeholders)\r\n    if ([string]::IsNullOrWhiteSpace($Value)) { return $true }\r\n    foreach ($p in $Placeholders) {\r\n        if ($Value -eq $p) { return $true }\r\n    }\r\n    return $false\r\n}\r\n\r\n",""],["function ConvertTo-CodexNumericMenuInput {","# Login status runs before the generated configuration. Use the same input\r\n# normalization and placeholder policy in both paths.\r\n$CodexApiKeyPlaceholders = @(\"在这里填写你的中转Key\")\r\n\r\nfunction Get-CodexConfiguredProviderMode {\r\n    $mode = [string]$env:CODEX_PROVIDER_MODE\r\n    if ([string]::IsNullOrWhiteSpace($mode)) { return \"custom_provider\" }\r\n    return $mode.Trim().ToLowerInvariant()\r\n}\r\n\r\nfunction Test-IsBlankOrPlaceholder {\r\n    param([string]$Value, [string[]]$Placeholders)\r\n    if ([string]::IsNullOrWhiteSpace($Value)) { return $true }\r\n    foreach ($p in $Placeholders) {\r\n        if ($Value -eq $p) { return $true }\r\n    }\r\n    return $false\r\n}\r\n\r\nfunction ConvertTo-CodexNumericMenuInput {"],["        if ($statusMode -in @('menu','last')) { $statusMode = $PreviousAuthMode }\r\n        $valid = switch ($statusMode) {","        if ($statusMode -in @('menu','last')) { $statusMode = $PreviousAuthMode }\r\n        if ($statusMode -eq 'api') {\r\n            $statusProvider = Get-CodexConfiguredProviderMode\r\n            if ($statusProvider -eq 'local_ollama') {\r\n                Write-Host '本地 Ollama 模式不需要 API Key；本次未连接服务或验证模型。'\r\n                exit 0\r\n            }\r\n            if ($statusProvider -ne 'custom_provider') {\r\n                Write-Host '当前提供方不能使用 API 模式；官方账号请使用官方登录方式。'\r\n                exit 1\r\n            }\r\n        }\r\n        $valid = switch ($statusMode) {"],["            'api' { -not [string]::IsNullOrWhiteSpace($env:OPENAI_API_KEY) }","            'api' { -not (Test-IsBlankOrPlaceholder $env:OPENAI_API_KEY $CodexApiKeyPlaceholders) }"],["$ProviderMode = [string]$env:CODEX_PROVIDER_MODE\r\nif ([string]::IsNullOrWhiteSpace($ProviderMode)) { $ProviderMode = \"custom_provider\" }\r\n$ProviderMode = $ProviderMode.Trim().ToLowerInvariant()","$ProviderMode = Get-CodexConfiguredProviderMode"],["        Assert-EnvValue \"OPENAI_API_KEY\" $env:OPENAI_API_KEY @(\"在这里填写你的中转Key\")","        Assert-EnvValue \"OPENAI_API_KEY\" $env:OPENAI_API_KEY $CodexApiKeyPlaceholders"]]


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def configure(root, url, provider, key):
    values = {"CODEX_AUTH_MODE":"menu", "CODEX_MODEL":"owned-local-provider",
              "CODEX_PROVIDER_MODE":provider, "OPENAI_API_KEY":key, "CODEX_BASE_URL":url,
              "CODEX_PROXY_ENABLED":"false", "CODEX_DISABLE_WEBSOCKET":"true",
              "CODEX_ENABLE_PLUGINS":"false", "CODEX_DISABLE_APPS":"true",
              "CODEX_STARTUP_INTERACTIVE":"true", "CODEX_REASONING_EFFORT":"medium"}
    (root / "env.local.ps1").write_bytes(
        "".join(f'$env:{k}="{v}"\n' for k, v in values.items()).encode("utf-8-sig"))


def status(root, env, win, mode, want, required=b""):
    cmd = win["CMD"]
    target = root / "启动AI.bat"
    command = f'"{cmd}" /d /v:off /s /c ""{target}" --codex --portable-auth {mode} login status"'
    result = subprocess.run(command, executable=str(cmd), cwd=root, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=75)
    check(result.returncode == want and required in result.stdout,
          f"login status result differed for {mode}, wanted rc={want}, got={result.returncode}")
    check(b"fixture-api-key-private-marker" not in result.stdout and b"auth.openai.com" not in result.stdout,
          "offline status showed credential marker or started sign in")


def cases(root, env, win, url, *, phase):
    new = phase == "candidate"
    for label, provider, key, expect, token in [
        ("local-no-key", " Local_Ollama ", "", 0 if new else 1, b"Ollama" if new else b""),
        ("custom-placeholder", "custom_provider", "在这里填写你的中转Key", 1 if new else 0, b"" if new else b"(api)"),
        ("custom-configured", "", "fixture-api-key-private-marker", 0, b"(api)"),
        ("official-api-mismatch", "official_chatgpt", "fixture-api-key-private-marker", 1 if new else 0, b"" if new else b"(api)"),
    ]:
        configure(root, url, provider, key)
        status(root, env, win, "api", expect, token)
        print(f"CODEX_PROVIDER_LOGIN_STATUS phase={phase} case={label} rc={expect} offline=True", flush=True)

    if new:
        home = root / "home"
        auth = home / "auth-browser.json"
        old = json.dumps({"auth_mode":"chatgpt","tokens":{"access_token":"synthetic-status-control",
                                                         "refresh_token":"not-a-real-token"}}).encode()
        check(not auth.exists(), "browser control needs no other account")
        auth.write_bytes(old)
        try:
            configure(root, url, "official_chatgpt", "")
            status(root, env, win, "browser", 0, b"(browser)")
            check(auth.read_bytes() == old, "official control changed the synthetic snapshot")
        finally:
            auth.unlink()
        print("CODEX_PROVIDER_LOGIN_STATUS phase=candidate case=official-browser-unchanged rc=0 offline=True", flush=True)


def verify_native_local(root, env, win, url, posts):
    configure(root, url, " Local_Ollama ", "")
    lock = root / ".codex-portable.instance.lock"
    with win["Console"](root, env, columns=295, codepage=950) as ui:
        ui.need("AI Portable")
        ui.send("1")
        ui.need("请选择登录方式", timeout=75)
        ui.send("1")
        ui.need("请选择思考强度")
        ui.send("")
        ui.need("请选择联网")
        ui.send("1")
        ui.need("请选择是否走本地代理")
        ui.send("1")
        ui.need("Codex Portable 严格便携模式已启动", timeout=70)
        ui.need("0.177.3", timeout=45)
        document = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
        config = document["model_providers"]["local_ollama"]
        check(document["model_provider"] == "local_ollama" and config["base_url"] == url
              and "env_key" not in config and win["held"](lock) and not posts.is_set(),
              "real local launch did not honor its keyless loopback provider")
        print("CODEX_LOCAL_OLLAMA_REAL_START cp=950 native=0.177.3 keyless=True loopback=True sent_model=False", flush=True)
    limit = time.monotonic() + 18
    while win["held"](lock) and time.monotonic() < limit:
        time.sleep(.2)
    check(not win["held"](lock) and not posts.is_set(), "local launch submitted work or retained its lock")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    net = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-codex-provider-status-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "候選", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        product = root / PRODUCT
        original = product.read_bytes()
        check(blob(original) == OLD, "not the exact baseline launcher")
        revised = original
        for a, b in EDITS:
            a, b = a.encode(), b.encode()
            check(revised.count(a) == 1, "candidate anchor is no longer unique")
            revised = revised.replace(a, b, 1)
        with net["closed_model_service"]() as (url, posts):
            cases(root, env, win, url, phase="baseline")
            product.write_bytes(revised)
            cases(root, env, win, url, phase="candidate")
            verify_native_local(root, env, win, url, posts)
        check(not list(host.iterdir()) and not (root / "home/auth-browser.json").exists()
              and not (root / "home/auth-account-json.json").exists(), "fixture reused host or kept account data")
        files[PRODUCT] = item(revised)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PROVIDER_STATUS_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)


if __name__ == "__main__":
    main()
