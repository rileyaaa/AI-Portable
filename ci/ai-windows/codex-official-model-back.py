"""Local Codex model menu cancellation before touching a different auth snapshot."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
TEST = "tests/test_startup_model_picker.ps1"
OLD = "fd03634af3d52da4ecc6b4d0fd74844843c0889f"
NEW = "3f330b259865f675f0c04e0eab6288c756e59292"
EDITS = json.loads(r'''[["function Select-CodexStartupModel {\r\n","function Test-CodexOfficialMenuCancel {\r\n    param([AllowNull()][object]$InputValue)\r\n    return ($null -eq $InputValue -or ([string]$InputValue).Trim() -cin @('Q','q','Ｑ','ｑ'))\r\n}\r\n\r\n\r\nfunction Select-CodexStartupModel {\r\n"],["        Write-Host '  1) 使用設定檔模型    2) 從 Codex 內建目錄選擇' -ForegroundColor Cyan\r\n        while ($true) {\r\n            $answer = ConvertTo-CodexNumericMenuInput ([string](Read-Host '是否使用設定檔模型？(1/2，Enter=1)'))","        Write-Host '  1) 使用設定檔模型    2) 從 Codex 內建目錄選擇    Q) 返回 AI 選擇選單' -ForegroundColor Cyan\r\n        while ($true) {\r\n            $modelInput = Read-Host '是否使用設定檔模型？(1/2，Enter=1，Q=返回)'\r\n            if (Test-CodexOfficialMenuCancel $modelInput) { exit 80 }\r\n            $answer = ConvertTo-CodexNumericMenuInput ([string]$modelInput)"],["    while ($true) {\r\n        $answer = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"請選擇模型 (1-$($models.Count)，Enter=1，0=預設)\"))","    while ($true) {\r\n        $modelInput = Read-Host \"請選擇模型 (1-$($models.Count)，Enter=1，0=預設，Q=返回)\"\r\n        if (Test-CodexOfficialMenuCancel $modelInput) { exit 80 }\r\n        $answer = ConvertTo-CodexNumericMenuInput ([string]$modelInput)"],["    while ($true) {\r\n        $value = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择思考强度 (1-$($levels.Count)，回车=$display)\"))","    while ($true) {\r\n        $effortInput = Read-Host \"请选择思考强度 (1-$($levels.Count)，回车=$display，Q=返回)\"\r\n        if (Test-CodexOfficialMenuCancel $effortInput) { exit 80 }\r\n        $value = ConvertTo-CodexNumericMenuInput ([string]$effortInput)"],["        Backup-LegacyAccountJsonAuthForBrowser\r\n        $HasBrowserAuth = -not (Test-CodexLogoutBlocked 'browser') -and (Test-CodexAuthFile $BrowserAuthPath -RequireChatGpt)\r\n\r\n        if ($HasBrowserAuth) {\r\n            Start-CodexAuthTransition\r\n            Copy-CodexAuthAtomic -Source $BrowserAuthPath -Destination $ActiveAuthPath\r\n            Write-Host \"已载入官方账号凭证，无需重新登录：$BrowserAuthPath\" -ForegroundColor Green\r\n        } else {","        $HasBrowserAuth = -not (Test-CodexLogoutBlocked 'browser') -and (Test-CodexAuthFile $BrowserAuthPath -RequireChatGpt)\r\n\r\n        if ($HasBrowserAuth) {\r\n            Write-Host '已检测到官方账号凭证，完成设置后直接使用，无需重新登录。' -ForegroundColor Green\r\n        } else {"],["    # Fresh official login may still be cancelled. Save its mode only\r\n    # after the validated browser snapshot was durably committed.\r\n    if (-not $BrowserLoginRequired) {\r\n        Write-CodexAuthMode $SelectedAuthMode\r\n        Complete-CodexAuthTransition\r\n    }","    # The official account branch stays provisional until settings decisions\r\n    # finish. A fresh sign-in keeps its existing later transaction/rollback.\r\n    if (-not $UseBrowserLogin) {\r\n        Write-CodexAuthMode $SelectedAuthMode\r\n        Complete-CodexAuthTransition\r\n    }"],["    }\r\n    Write-Host \"\"\r\n}\r\n\r\nif (-not $ShowStartupMenu) {\r\n    $EffectiveAuthMode = $ConfiguredAuthMode","    }\r\n    if ($UseBrowserLogin) {\r\n        if (-not $BrowserLoginRequired -and\r\n            ((Test-CodexLogoutBlocked 'browser') -or -not (Test-CodexAuthFile $BrowserAuthPath -RequireChatGpt))) {\r\n            Write-Host '官方账号凭证在选择期间已变更，本次未切换，请重新选择登录方式。' -ForegroundColor Yellow\r\n            exit 80\r\n        }\r\n        Backup-LegacyAccountJsonAuthForBrowser\r\n        if (-not $BrowserLoginRequired) {\r\n            Start-CodexAuthTransition\r\n            Copy-CodexAuthAtomic -Source $BrowserAuthPath -Destination $ActiveAuthPath\r\n            Write-CodexAuthMode $SelectedAuthMode\r\n            Complete-CodexAuthTransition\r\n            Write-Host \"已载入官方账号凭证，无需重新登录：$BrowserAuthPath\" -ForegroundColor Green\r\n        }\r\n    }\r\n    Write-Host \"\"\r\n}\r\n\r\nif (-not $ShowStartupMenu) {\r\n    $EffectiveAuthMode = $ConfiguredAuthMode"]]''')
REGRESSION = json.loads(r'''"﻿#Requires -Version 5.1\n# Extract production functions without starting either provider or reading account state.\n$ErrorActionPreference = 'Stop'\n$root = Split-Path -Parent $PSScriptRoot\nfunction Import-TestFunction([string]$File,[string[]]$Names) {\n    $errors = $null\n    $tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $root $File), [ref]$null,[ref]$errors)\n    if ($errors.Count) { throw \"Parser error: $File\" }\n    foreach ($name in $Names) {\n        $node = $tree.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq $name},$true)\n        if ($null -eq $node) { throw \"Missing function $name\" }\n        Set-Item -Path \"Function:script:$name\" -Value $node.Body.GetScriptBlock()\n    }\n}\nImport-TestFunction 'run-codex.ps1' @('Select-CodexStartupModel','Read-CodexOfficialPickerEffort','Test-CodexOfficialMenuCancel','ConvertTo-CodexNumericMenuInput')\nImport-TestFunction 'login-json.ps1' @('Select-LoginJson','Test-ResultHasModel','Get-ModelSlug','Get-StringProperty','Get-ObjectProperty')\n$script:Listings = 0\n$script:Prompts = [Collections.Generic.List[string]]::new()\n$script:Replies = [Collections.Generic.Queue[string]]::new()\n$script:Catalog = [pscustomobject]@{models=@(\n    [pscustomobject]@{slug='hidden'; visibility='hide'},\n    [pscustomobject]@{slug='a-stock'; visibility='list'; default_reasoning_level='high';\n                      supported_reasoning_levels=@([pscustomobject]@{effort='low'},[pscustomobject]@{effort='high'})},\n    [pscustomobject]@{slug='--forged'; visibility='list'},\n    [pscustomobject]@{slug='a-stock'; visibility='list'},\n    [pscustomobject]@{slug='b-stock'; visibility='list'}\n)}\nfunction Get-BundledModelsResponse { param($CodexExe) $script:Listings++; return $script:Catalog }\nfunction Read-Host { param([string]$Prompt) $script:Prompts.Add($Prompt); return $script:Replies.Dequeue() }\nfunction Write-Host { param($Object,[string]$ForegroundColor) }\nfunction Assert-Picker($mode, $configured, [string[]]$keys, $expected, $expectedListings) {\n    $script:Listings = 0\n    $script:Prompts.Clear()\n    $script:Replies.Clear()\n    foreach ($value in $keys) { $script:Replies.Enqueue($value) }\n    $actual = Select-CodexStartupModel -AuthMode $mode -ConfiguredModel $configured -CodexExe 'unused.exe'\n    if ($actual.Slug -cne $expected -or $actual.FromOfficial -ne ($expectedListings -eq 1) -or $script:Listings -ne $expectedListings -or\n        $script:Replies.Count -or $script:Prompts.Count -ne $keys.Count) {\n        throw \"Startup picker mismatch for $mode ($actual)\"\n    }\n}\nAssert-Picker 'api' 'gateway/example' @() 'gateway/example' 0\nAssert-Picker 'account_json' 'configured-json' @() 'configured-json' 0\nAssert-Picker 'browser' 'configured-explicit' @('1') 'configured-explicit' 0\nAssert-Picker 'browser' 'configured-explicit' @('') 'configured-explicit' 0\nAssert-Picker 'browser' 'configured-explicit' @('wrong','2','out of range','2') 'b-stock' 1\nAssert-Picker 'browser' '' @('') 'a-stock' 1\nAssert-Picker 'browser' '' @('2') 'b-stock' 1\nAssert-Picker 'browser' '你的模型名称' @('0') '' 1\n\n# Deliberately incompatible configured value must not appear in the official list.\n$env:CODEX_REASONING_EFFORT = 'ultra'\n$script:Replies.Enqueue('2')\n$script:Replies.Enqueue('1')\n$pick = Select-CodexStartupModel 'browser' 'configured' 'unused.exe'\nif (-not $pick.FromOfficial -or $pick.Entry.slug -ne 'a-stock') { throw 'Selected official row lost' }\n$script:Shown = [Collections.Generic.List[string]]::new()\nfunction Write-Host { param($Object,[string]$ForegroundColor) $script:Shown.Add([string]$Object) }\n\nfunction Assert-Effort($row,[string[]]$answers,$expected) {\n    $script:Prompts.Clear()\n    $script:Shown.Clear()\n    $script:Replies.Clear()\n    foreach ($choice in $answers) { $script:Replies.Enqueue($choice) }\n    $effort = Read-CodexOfficialPickerEffort -Entry $row\n    if ($effort.Effort -cne $expected -or $script:Replies.Count -or\n        $script:Prompts.Count -ne $answers.Count -or\n        ($script:Shown -join \";\") -match 'ultra|自定义|自訂') {\n        throw 'Wrong official effort or settings leaked'\n    }\n}\nAssert-Effort $pick.Entry @('') 'high'\nAssert-Effort $pick.Entry @('ultra','3','1') 'low'\nAssert-Effort $null @() ''\nAssert-Effort ([pscustomobject]@{slug='no-tier'}) @() ''\nAssert-Effort ([pscustomobject]@{slug='one-tier'; default_reasoning_level='not-offered'; supported_reasoning_levels=@(\n    [pscustomobject]@{effort='future-tier'}, [pscustomobject]@{effort='future-tier'},\n    [pscustomobject]@{effort='--bad'}, [pscustomobject]@{effort=42}\n)}) @('2','1') 'future-tier'\nAssert-Effort ([pscustomobject]@{slug='without-default'; supported_reasoning_levels=@([pscustomobject]@{effort='low'})}) @('') ''\nRemove-Item Env:CODEX_REASONING_EFFORT\n$script:Catalog = $null\nAssert-Picker 'browser' 'configured-explicit' @('2') '' 1\nAssert-Picker 'browser' $null @() '' 1\n\n# A valid selection cache exists in memory. No scan or login writes are needed.\n$script:Imports=0\n$HomeDir=Join-Path $root \"home\"\n$env:CODEX_MODEL = 'synthetic-model'\nfunction Get-CodexClientVersion { return 'synthetic' }\nfunction Read-ScanCache { param($ClientVersion)\n    [pscustomobject]@{Status='VALID'; Quota='HAS_QUOTA'; Email='synthetic'; Plan='synthetic'; File='fixture'; Models=@([pscustomobject]@{slug='synthetic-model'})}\n}\nfunction Get-LoginJsonProxyMode { return 'direct' }\nfunction Write-AuthJson {\n    param($Selection,[string]$Model)\n    if ($Model -cne $env:CODEX_MODEL) { throw 'JSON picker replaced configured model.' }\n    $script:Imports++\n    return 'inert-auth-output'\n}\n$script:Prompts.Clear()\n$script:Replies.Enqueue('')\nif ((Select-LoginJson) -cne 'inert-auth-output' -or $script:Imports -ne 1 -or\n    $script:Prompts.Count -ne 1 -or $script:Prompts[0] -notmatch '^Select account') {\n    throw 'JSON route prompted for a model or selected the wrong value'\n}\n$env:CODEX_MODEL = 'missing-configured-model'\n$unsupported = $false\ntry { [void](Select-LoginJson) } catch { $unsupported = $_.Exception.Message -match 'LOGIN-JSON-MODEL' }\nif (-not $unsupported -or $script:Imports -ne 1) { throw 'Unsupported configured model altered JSON account state.' }\nRemove-Item Env:CODEX_MODEL\n$refused = $false\ntry { [void](Select-LoginJson) } catch { $refused = $_.Exception.Message -match 'CODEX_MODEL' }\nif (-not $refused -or $script:Imports -ne 1) { throw 'Missing configured model did not fail before importing.' }\n\nforeach ($quitKey in @('Q','q','Ｑ','ｑ',$null)) {\n    if (-not (Test-CodexOfficialMenuCancel $quitKey)) { throw 'Expected explicit official picker cancellation.' }\n}\nforeach ($notQuit in @('','0','1','２')) {\n    if (Test-CodexOfficialMenuCancel $notQuit) { throw 'Numeric or Enter option was treated as cancellation.' }\n}\n\n# Both official choices select browser-auth routing before model selection; the\n# only device-code delta is the official flow argument.\n$launch = [IO.File]::ReadAllText((Join-Path $root 'run-codex.ps1'))\n$device = '$BrowserLoginFlow = ''device_auth'''\nif ($launch -notmatch '(?s)\\$LoginChoice -in @\\(''3'',''4''\\).*?\\$UseBrowserLogin = \\$true.*?Select-CodexStartupModel -AuthMode \\$SelectedAuthMode' -or\n    -not $launch.Contains($device) -or $launch -notmatch '\\$SelectedAuthMode = .+elseif \\(\\$UseBrowserLogin\\) \\{ \"browser\" \\}') {\n    throw 'Browser/device-code startup routing changed'\n}\nWrite-Output 'PASS configured API/JSON, official browser/device-code picker matrix, native default, no manual JSON model selection, selected-model effort only'\n\n"''')
REGRESSION_BLOB = "d724c922c8c1fa1ee64669b968ce4cff712b0c4a"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def old_states(root):
    home = root / "home"

    def dummy(name):
        # Only shape and byte distinctions are tested. These cannot sign in.
        return json.dumps({"auth_mode": "chatgpt",
                           "tokens": {"access_token": "inert-" + name, "refresh_token": "fixture-" + name}}).encode()

    state = {"auth.json": dummy("prior"), "auth-account-json.json": dummy("prior"),
             "auth-browser.json": dummy("different"), "mode": b"account_json"}
    for file, data in state.items():
        leaf = home / file
        check(not leaf.exists(), "runner fixture requires an unused product profile")
        leaf.write_bytes(data)
    settings = {
        "OPENAI_API_KEY": "synthetic-placeholder-only",
        "CODEX_PROVIDER_MODE": "custom_provider",
        "CODEX_BASE_URL": "http://127.0.0.1:1/v1",
        "CODEX_AUTH_MODE": "menu",
        "CODEX_BROWSER_LOGIN_FLOW": "manual_url",
        "CODEX_MODEL": "fixture-configured-model",
        "CODEX_PROXY_ENABLED": "false",
        "CODEX_DISABLE_APPS": "true",
        "CODEX_ENABLE_PLUGINS": "false",
        "CODEX_STARTUP_INTERACTIVE": "true",
    }
    (root / "env.local.ps1").write_bytes("".join(f'$env:{k}="{v}"\n' for k, v in settings.items()).encode())
    return state


def unchanged(home, state):
    return all((home / n).read_bytes() == b for n,b in state.items())


def case(root, env, tools, state, *, candidate, cp, q, catalog):
    home = root / "home"
    lock = root / ".codex-portable.instance.lock"
    with tools["Console"](root, env, columns=420, codepage=cp) as t:
        t.need("AI Portable")
        t.send("1")
        t.need("请选择登录方式", timeout=45)
        t.send("3")
        t.need("是否使用設定檔模型", timeout=45)
        check(tools["held"](lock), "Codex picker not running under the package lock")
        if not candidate:
            check((home / "auth.json").read_bytes() == state["auth-browser.json"]
                  and (home / "mode").read_text(encoding="utf-8-sig") == "browser",
                  "old version did not reproduce premature mode switch")
            print("CODEX_OFFICIAL_MODEL_BACK old=True before_model_choice=browser_swapped", flush=True)
            return
        check(unchanged(home, state) and not (home / "auth-transition.block").exists(),
              "old auth changed before choosing any official model")
        if catalog:
            t.send("2")
            _, listed = t.need_one(("請選擇模型 (",), timeout=45)
            check(re.search(rb"  1\) [A-Za-z0-9._/-]+", listed), "real bundled catalog missing")
            check(unchanged(home, state) and not (home / "auth-transition.block").exists(),
                  "offline catalog query changed the active login")
        t.send(q)
        result,_ = t.need_one(("AI Portable", "請按 1 或 2", "請按編號選擇", "请选择联网"), timeout=30)
        check(result == "AI Portable", "explicit official model cancellation did not return")
        t.send("0")
        t.finish()
        check(b"https://auth.openai.com/" not in t.text, "cancelled picker unexpectedly reached official authorization")
    check(unchanged(home, state) and not (home / "auth-transition.block").exists()
          and not tools["held"](lock), "leaving official settings changed auth or held the lock")
    print(f"CODEX_OFFICIAL_MODEL_BACK candidate=True cp={cp} catalog={catalog} "
          "returned=True original_mode_and_auth=True no_sign_in=True", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="official-model-cancel-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        archive, old, root, host = base / "existing-public.zip", base / "原始", base / "修复", base / "outside"
        host.mkdir()
        env = helper["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files_old = stage["stage_tree"](archive, old)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        case(old, env, helper, old_states(old), candidate=False, cp=950, q="", catalog=False)
        stage["assert_unchanged"](old, files_old)
        product = root / PRODUCT
        data = product.read_bytes()
        check(git_blob(data) == OLD, "baseline launcher differs")
        for before, after in EDITS:
            a = before.encode()
            check(data.count(a) == 1, "candidate anchor differs")
            data = data.replace(a, after.encode(), 1)
        check(git_blob(data) == NEW, "candidate launcher differs")
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        state = old_states(root)
        case(root, env, helper, state, candidate=True, cp=936, q="Q", catalog=False)
        case(root, env, helper, state, candidate=True, cp=950, q="Ｑ", catalog=True)
        test = root / TEST
        test.parent.mkdir(parents=True, exist_ok=True)
        check(git_blob(REGRESSION.encode()) == REGRESSION_BLOB, "regression script differs")
        test.write_bytes(REGRESSION.encode())
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        native = subprocess.run([str(ps), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                 "-File", str(test)], env=env, cwd=root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
        for line in native.stdout.decode("utf-8", "replace").splitlines():
            if line.startswith("PASS configured API/JSON,"):
                print(line, flush=True)
        error = native.stderr.decode("utf-8", "replace")
        fixed_errors = tuple(x for x in ("Parser error", "Startup picker mismatch", "Missing function",
                             "Wrong official effort", "Unsupported configured model", "CommandNotFoundException")
                             if x in error)
        check(native.returncode == 0, f"model matrix did not pass: {fixed_errors}")
        owner = packer["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = packer["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                           lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=CODEX_OFFICIAL_MODEL_CANCEL; real Windows BAT and native bundled catalog, inert snapshots", flush=True)


if __name__ == "__main__":
    main()
