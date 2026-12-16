"""Exercise cancel after the JSON account list in Windows; API rows are stubbed and imports forbidden."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
PRODUCTS = json.loads(r'''{"login-json.ps1":{"old":"beac14bfdfb960eac623e9077d29a597816e4cf4","new":"3ea5ce6fa6af1041ad0bf4afa070d6749f433608","edits":[["    while ($true) {\r\n        $accountChoice = Read-Host \"Select account (1-$($valid.Count), Enter=1)\"","    Write-Host '  0) 取消账号选择（不导入）' -ForegroundColor Cyan\r\n    while ($true) {\r\n        $accountChoice = Read-Host \"Select account (0-$($valid.Count), Enter=1)\""],["        if ([string]::IsNullOrWhiteSpace($accountChoice)) { $accountChoice = \"1\" }\r\n        if ([int]::TryParse($accountChoice, [ref]$accountIndex) -and $accountIndex -ge 1 -and $accountIndex -le $valid.Count) {","        if ([string]::IsNullOrWhiteSpace($accountChoice)) { $accountChoice = \"1\" }\r\n        if ($accountChoice.Trim() -ceq '0') {\r\n            Write-Host '已取消账号选择，未导入账号。' -ForegroundColor Yellow\r\n            return $null\r\n        }\r\n        if ([int]::TryParse($accountChoice, [ref]$accountIndex) -and $accountIndex -ge 1 -and $accountIndex -le $valid.Count) {"],["        Write-Host \"Invalid account selection. Enter 1-$($valid.Count), or press Enter for 1.\" -ForegroundColor Yellow","        Write-Host \"Invalid account selection. Enter 0-$($valid.Count), or press Enter for 1.\" -ForegroundColor Yellow"],["    [void](Select-LoginJson)\r\n} catch {","    $selectionPath = Select-LoginJson\r\n    if ($null -eq $selectionPath) { exit 80 }\r\n} catch {"]]},"run-codex.ps1":{"old":"692d219083d696a777d8bd291b6cf5a0a7d176cf","new":"fd03634af3d52da4ecc6b4d0fd74844843c0889f","edits":[["        try {\r\n            & $LoginJsonScript -Mode Select -ResultPath $LoginResultPath -SkipEnvFile -NoProxyPrompt -SkipPackageMutex -PackageMutexBypassToken $loginMutexBypassToken\r\n        } finally {","        $loginJsonExitCode = $null\r\n        try {\r\n            $global:LASTEXITCODE = 0\r\n            & $LoginJsonScript -Mode Select -ResultPath $LoginResultPath -SkipEnvFile -NoProxyPrompt -SkipPackageMutex -PackageMutexBypassToken $loginMutexBypassToken\r\n            $loginJsonExitCode = $LASTEXITCODE\r\n        } finally {"],["        if (-not (Test-Path -LiteralPath $LoginResultPath)) {\r\n            Write-Host \"账号 JSON 登录未返回选择结果：$LoginResultPath\" -ForegroundColor Red","        if (-not (Test-Path -LiteralPath $LoginResultPath)) {\r\n            if ($loginJsonExitCode -eq 80) { exit 80 }\r\n            Write-Host \"账号 JSON 登录未返回选择结果：$LoginResultPath\" -ForegroundColor Red"]]}}''')
FIXTURE_ROWS = b"""function Read-ScanCache {
    param([string]$ClientVersion)
    [pscustomobject]@{File='fixture-no-account-data'; Status='VALID'; Quota='HAS_QUOTA'; Network='direct'
        Email='fixture-cancel-only'; Plan='fixture'; Models=@([pscustomobject]@{slug='test-configured-model'})}
}

"""
FIXTURE_WRITE = b"""function Write-AuthJson {
    throw 'Test-only: account write intentionally unavailable.'
}

"""
LOCAL = {
    "OPENAI_API_KEY": "synthetic-marker-only",
    "CODEX_PROVIDER_MODE": "custom_provider",
    "CODEX_BASE_URL": "http://127.0.0.1:1/v1",
    "CODEX_AUTH_MODE": "menu",
    "CODEX_MODEL": "test-configured-model",
    "CODEX_LOGIN_JSON_PROXY_MODE": "direct",
    "CODEX_PROXY_ENABLED": "false",
    "CODEX_DISABLE_APPS": "true",
    "CODEX_ENABLE_PLUGINS": "false",
    "CODEX_STARTUP_INTERACTIVE": "true",
}


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def span(data, start, stop, replacement):
    first = data.index(start)
    end = data.index(stop, first + len(start))
    check(data.count(start) == 1 and data.count(stop) == 1, "fixture function anchor differs")
    return data[:first] + replacement.replace(b"\n", b"\r\n") + data[end:]


def only_picker_data(data):
    # Work on the disposable runner copy only. No real account read/check or
    # write is possible: rows contain no credential data, and any import or
    # scan reaching network is an immediate test error.
    data = span(data, b"function Read-ScanCache {", b"function Resolve-ThrottleLimit {", FIXTURE_ROWS)
    data = span(data, b"function Write-AuthJson {", b"function Select-LoginJson {", FIXTURE_WRITE)
    return span(data, b"function Invoke-JsonHttp {", b"function Get-CodexClientVersion {",
                b"function Invoke-JsonHttp { throw 'Test-only: account network unavailable.' }\n\n")


def fixture(root):
    home = root / "home"
    bits = b'{"auth_mode":"chatgpt","tokens":{"access_token":"not-a-token","refresh_token":"test-only"}}'
    state = {"auth.json": bits, "auth-browser.json": bits, "mode": b"browser"}
    for name, value in state.items():
        leaf = home / name
        check(not leaf.exists(), "fixture expected no preexisting user state")
        leaf.write_bytes(value)
    (root / "env.local.ps1").write_bytes(
        "".join(f'$env:{key}="{value}"\n' for key, value in LOCAL.items()).encode("ascii"))
    check(not list((root / "login_json").glob("*.json")), "test owns a clean login_json input directory")
    return state


def case(root, env, harness, old, cp, typed, fixed):
    home = root / "home"
    login = root / "login-json.ps1"
    production = login.read_bytes()
    lock = root / ".codex-portable.instance.lock"
    pending = home / "auth-transition.block"
    check(not pending.exists(), "an auth transition unexpectedly exists before account selection")
    # No external destinations are contacted by these fixture paths.
    login.write_bytes(only_picker_data(production))
    try:
        with harness["Console"](root, env, columns=352, codepage=cp) as t:
            t.need("AI Portable")
            t.send("1")
            t.need("请选择登录方式", timeout=45)
            t.send("2")
            t.need("请选择是否走本地代理")
            t.send("1")
            t.need("Available accounts:", timeout=45)
            t.need("fixture-cancel-only")
            t.need("Select account")
            check(harness["held"](lock) and not pending.exists(), "JSON list staged an auth transaction")
            t.send(typed)
            if fixed:
                result,_ = t.need_one(("已取消账号选择，未导入账号。", "Invalid account selection"), timeout=35)
                check(result.startswith("已取消"), "zero was still rejected")
                t.need("AI Portable")
                t.send("0")
                t.finish()
                check("账号 JSON 登录未返回选择结果".encode() not in t.text
                      and b"account write intentionally unavailable" not in t.text,
                      "cancel fell through to an import or product error")
            else:
                t.need("Invalid account selection")
                t.need("Select account")
                t.send("1")
                t.need("account write intentionally unavailable")
                # The baseline '1' is intercepted by the test-only write guard.
            check(all((home / n).read_bytes() == b for n, b in old.items()) and not pending.exists(),
                  "cancelling the list touched active auth")
        check(not harness["held"](lock) and not (root / "tmp/login-json-selection.json").exists(),
              "account list retained a lock or emitted a selection result")
        print(f"CODEX_JSON_LIST_CANCEL candidate={fixed} cp={cp} option={'fullwidth' if typed == '０' else 'ascii'} "
              f"effect={'back-to-picker' if fixed else 'rejected'} prior_auth_unchanged=True", flush=True)
    finally:
        login.write_bytes(production)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    harness = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-json-account-cancel-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "便携", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = harness["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        old = fixture(root)
        case(root, env, harness, old, 950, "０", fixed=False)
        for name, spec in PRODUCTS.items():
            leaf = root / name
            data = leaf.read_bytes()
            check(git_blob(data) == spec["old"], "baseline shipped source differs")
            for before, after in spec["edits"]:
                anchor = before.encode()
                check(data.count(anchor) == 1, "candidate source anchor differs")
                data = data.replace(anchor, after.encode(), 1)
            check(git_blob(data) == spec["new"], "candidate shipped source differs")
            leaf.write_bytes(data)
            files[name] = item(data)
        case(root, env, harness, old, 936, "0", fixed=True)
        case(root, env, harness, old, 950, "０", fixed=True)
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        for name, spec in PRODUCTS.items():
            print(f"CANDIDATE member={name} git={spec['new']} sha256={files[name]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=CODEX_JSON_ACCOUNT_RETURN; native Windows launcher/PS; stub list, no import or network", flush=True)


if __name__ == "__main__":
    main()
