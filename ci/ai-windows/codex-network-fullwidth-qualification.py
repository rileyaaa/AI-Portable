"""Quantify full-width Codex network choices in the actual Windows launcher."""
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "40ef511039126729b1cb17fecb8244c66577e858996001338447d627e9858087"
OLD = "cd1bcf19d207b6d2d90c5566e653b5bbf8475552"
NEW = "6a2ed9ce5b2d1f5dd9cebbf10b1efffb01b5fbb9"
NEW_SHA = "a3428f4d3cb646b32af114687205d22abe3e3ef80a82b547ac11917b6ae370a6"
EDITS = json.loads(r'''[["        $JsonProxyChoice = Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"","        $JsonProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"))"],["    $NetChoice = Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"","    $NetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"))"],["        $ProxyChoice = Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"","        $ProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"))"],["        $ProxyNetChoice = Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"","        $ProxyNetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"))"]]''')
MODEL = "portable-configured-interactive-model"
PS = r'''
$ErrorActionPreference = 'Stop'
$ts = $null; $es = $null
$a = [System.Management.Automation.Language.Parser]::ParseFile($env:AI_FIXTURE_ADAPTER, [ref]$ts, [ref]$es)
if ($es.Count) { throw 'source parse failed' }
$converter = $a.Find({param($x) $x -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $x.Name -eq 'ConvertTo-CodexNumericMenuInput'}, $true)
. ([scriptblock]::Create($converter.Extent.Text))
function Read-Host { param([string]$Prompt) return $script:keys }
foreach ($name in 'JsonProxyChoice','NetChoice','ProxyChoice','ProxyNetChoice') {
    $x = $a.FindAll({param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
        $n.Left -is [System.Management.Automation.Language.VariableExpressionAst] -and
        $n.Left.VariablePath.UserPath -ceq $name}, $true)
    if ($x.Count -ne 1) { throw 'assignment missing' }
    $s = [scriptblock]::Create($x[0].Extent.Text)
    foreach ($key in '', '1', '2', ([string][char]0xff11), ([string][char]0xff12), 'unrecognized') {
        $script:keys = $key
        . $s
        $actual = ([string](Get-Variable $name -ValueOnly)).Trim()
        $expected = $key
        if ($env:AI_FIXTURE_CHANGED -eq '1') {
            if ($key -ceq [string][char]0xff11) { $expected = '1' }
            if ($key -ceq [string][char]0xff12) { $expected = '2' }
        }
        if ($actual -cne $expected) { throw "numbered choice receiver $name produced unexpected value" }
    }
}
Write-Output 'NETWORK_PICKER_RECEIVERS=4x6'
'''


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original Codex network picker differs")
    s = raw.decode("utf-8")
    for a, b in EDITS:
        check(s.count(a) == 1, "Codex network picker anchor differs")
        s = s.replace(a, b, 1)
    data = s.encode()
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate network picker differs")
    return data


def verify_receivers(root, *, changed):
    engine = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    encoded = base64.b64encode(PS.encode("utf-16-le")).decode("ascii")
    env = dict(os.environ, AI_FIXTURE_ADAPTER=str(root / PRODUCT), AI_FIXTURE_CHANGED=str(int(changed)))
    run = subprocess.run([str(engine), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                         cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
    check(run.returncode == 0 and b"NETWORK_PICKER_RECEIVERS=4x6" in run.stdout,
          "Windows PowerShell did not execute the exact four targeted input receivers")
    print(f"CODEX_NETWORK_RECEIVERS candidate={changed} cases=24; JSON proxy receiver covered before import", flush=True)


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
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-codex-network-keys-", dir=os.environ["RUNNER_TEMP"]) as tmp:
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
        # Use a second, minimal native-Codex fixture for the interactive
        # experiment: the released-tree run ended before it reached Read-Host.
        # Keep the first
        # verified official RC tree unchanged except for the exact candidate.
        fixture = base / "Codex 互動測試"
        fixture.mkdir()
        helpers["fixture"](fixture, host, official=False)
        helpers["stage_real_codex"](fixture)
        (fixture / PRODUCT).write_bytes(old)
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        with endpoint["closed_model_service"]() as (url, requests):
            port = urlsplit(url).port
            settings = fixture / "env.local.ps1"
            local = {
                "OPENAI_API_KEY": "test-only-inert-portable-tui-marker", "CODEX_AUTH_MODE": "menu",
                "CODEX_MODEL": MODEL, "CODEX_REASONING_EFFORT": "medium", "CODEX_BASE_URL": url,
                "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_STARTUP_INTERACTIVE": "true",
                "CODEX_PROXY_ENABLED": "false", "CODEX_PROXY_FOR_SUBPROCESS": "false",
                "CODEX_SANDBOX_MODE": "workspace-write", "CODEX_SANDBOX_NETWORK_ACCESS": "false",
                "CODEX_PROXY_PROTOCOL": "http", "CODEX_PROXY_HOST": "127.0.0.1", "CODEX_PROXY_PORT": str(port),
                "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true",
            }
            content = "".join(f'$env:{n}="{v}"\n' for n,v in local.items()).encode()
            settings.write_bytes(content)
            proxy = f"http://127.0.0.1:{port}"
            verify_receivers(root, changed=False)
            api_trial(fixture, env, helpers, requests, proxy, changed=False)
            data = candidate(old)
            product.write_bytes(data)
            files[PRODUCT] = item(data)
            (fixture / PRODUCT).write_bytes(data)
            verify_receivers(root, changed=True)
            api_trial(fixture, env, helpers, requests, proxy, changed=True)
            check(settings.read_bytes() == content and not requests.is_set() and not list(host.iterdir())
                  and not (fixture / "home/auth-browser.json").exists()
                  and not (fixture / "home/auth-account-json.json").exists(),
                  "test changed configuration, account snapshots, unrelated host, or made a model turn")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; native Codex in Windows; JSON input receiver only, no account import", flush=True)


if __name__ == "__main__":
    main()
