#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$Root = $env:AI_ROOT
if (!$Root) { throw 'Extracted R3 package required' }
$workspace = Join-Path $Root 'work'
[void][IO.Directory]::CreateDirectory($workspace)
$errors = $null
$tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $Root 'run-codex.ps1'),[ref]$null,[ref]$errors)
if ($errors) { throw ($errors | Out-String) }
foreach ($name in @('ConvertTo-WindowsCommandLineArgument','Convert-ToTomlString','ConvertTo-CodexNumericMenuInput','Test-IsUnderDirectory','Assert-PortablePath','Assert-PortableRegularInputFile','Move-PortableSnapshots','Get-CodexConfiguredProviderMode','Import-PortableApiSettings','Resolve-HttpBaseUrl')) {
    $fn = $tree.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name},$true)
    Set-Item "Function:$name" -Value $fn.Body.GetScriptBlock()
}
. (Join-Path $Root 'system/codex.ps1')
# Disposable extraction only. Never contact an API or display values.
$apiFile = Join-Path $Root 'config\api.env'
$stock = [IO.File]::ReadAllBytes($apiFile)
$saved = @{}
foreach ($n in 'CODEX_BASE_URL','OPENAI_BASE_URL','OPENAI_API_KEY','CODEX_MODEL','CODEX_PROVIDER_MODE') {
    $saved[$n] = [Environment]::GetEnvironmentVariable($n,'Process')
}
try {
    $env:CODEX_PROVIDER_MODE = 'custom_provider'
    $env:OPENAI_API_KEY = 'legacy-fixture'
    Import-PortableApiSettings
    if ($env:OPENAI_API_KEY -cne 'legacy-fixture') { throw 'Empty template must preserve legacy settings' }
    $bundle = @('base_url = https://fixture.invalid:8443/v1','api_key = fixture-secret=$x#','model = fixture-model')
    foreach ($bad in @('api_key = fixture-secret', ($bundle + 'api_key = duplicate' -join [Environment]::NewLine),
                        ($bundle -join [Environment]::NewLine).Replace('https://','http://'),
                        ($bundle -join [Environment]::NewLine).Replace('https://','https://user@'))) {
        [IO.File]::WriteAllText($apiFile,$bad)
        $blocked = $false
        try { Import-PortableApiSettings } catch { $blocked = $_.Exception.Message -notmatch 'fixture-secret' }
        if (!$blocked -or $env:OPENAI_API_KEY -cne 'legacy-fixture') { throw 'Unsafe or partial API import' }
    }
    [IO.File]::WriteAllLines($apiFile,[string[]]$bundle)
    $env:CODEX_PROVIDER_MODE = 'local_ollama'
    Import-PortableApiSettings
    if ($env:OPENAI_API_KEY -cne 'legacy-fixture') { throw 'Unexpected Ollama import' }
    $env:CODEX_PROVIDER_MODE = 'custom_provider'
    $fixture = Get-R3Profile 'codex'
    $fixture.api.base_url = 'https://legacy.invalid/v1'
    Import-PortableApiSettings -Profile $fixture
    Select-R3Model $fixture 'api'
    if ($env:OPENAI_API_KEY -cne 'fixture-secret=$x#' -or $env:CODEX_MODEL -cne 'fixture-model' -or
        $env:CODEX_BASE_URL -cne 'https://fixture.invalid:8443/v1' -or $env:OPENAI_BASE_URL -cne $env:CODEX_BASE_URL -or
        (Get-R3ProxyTarget 'api').Host -cne 'fixture.invalid') { throw 'API bundle precedence or routing' }
} finally {
    [IO.File]::WriteAllBytes($apiFile,$stock)
    foreach ($n in $saved.Keys) { [Environment]::SetEnvironmentVariable($n,$saved[$n],'Process') }
}
$old = Join-Path $workspace '旧版'
$new = Join-Path $workspace '新版'
[void][IO.Directory]::CreateDirectory($old)
[void][IO.Directory]::CreateDirectory($new)
[IO.File]::WriteAllText((Join-Path $old 'auth-browser.json'),'first')
[IO.File]::WriteAllText((Join-Path $old 'auth-account-json.json'),'second')
[IO.File]::WriteAllText((Join-Path $new 'auth-account-json.json'),'conflict')
$refused = $false
try { Move-PortableSnapshots $old $new } catch { $refused = $_.Exception.Message.Contains('新旧目录') }
if (!$refused -or (Test-Path (Join-Path $new 'auth-browser.json'))) { throw 'Partial migration on conflict' }
[IO.File]::Delete((Join-Path $new 'auth-account-json.json'))
Move-PortableSnapshots $old $new
Move-PortableSnapshots $old $new
if ([IO.File]::ReadAllText((Join-Path $new 'auth-browser.json')) -ne 'first' -or
    [IO.File]::ReadAllText((Join-Path $new 'auth-account-json.json')) -ne 'second') { throw 'Snapshot mismatch' }
Remove-Item -LiteralPath $old,$new -Recurse
$cfg = Get-R3Profile 'codex'
foreach ($choice in 1,2,3) {
    Set-R3Policy $cfg $choice
    if ($env:CODEX_SANDBOX_MODE -ne @('read-only','workspace-write','danger-full-access')[$choice-1]) { throw 'sandbox' }
    if ($env:CODEX_APPROVAL_POLICY -cne @('on-request','on-request','never')[$choice-1]) { throw 'approvals' }
    if ($env:CODEX_APPROVALS_REVIEWER -cne 'user') { throw 'unexpected reviewer' }
    if ($env:CODEX_SANDBOX_NETWORK_ACCESS -cne @('false','false','true')[$choice-1]) { throw 'sandbox network' }
    if ($choice -eq 1 -and $env:CODEX_WEB_SEARCH -cne 'disabled') { throw 'safe search' }
}
$cfg.api.model = 'example-A'
$cfg.api.effort = 'low'
$cfg.browser.model = 'example-B'
$cfg.browser.effort = 'high'
foreach ($kind in 'browser','api','account_json') {
    Select-R3Model $cfg $kind
    if ([string]$env:CODEX_MODEL -cne $cfg.$kind.model -or [string]$env:CODEX_REASONING_EFFORT -cne $cfg.$kind.effort) { throw $kind }
}
$oldMode=$env:CODEX_PROVIDER_MODE
$oldBase=$env:CODEX_BASE_URL
try {
    $env:CODEX_PROVIDER_MODE='custom_provider'
    $env:CODEX_BASE_URL='https://model.fixture.invalid:8443/v1'
    $actual=Get-R3ProxyTarget 'api'
    if ($actual.Host -cne 'model.fixture.invalid' -or $actual.Port -ne 8443) { throw 'effective third-party API proxy target' }
    foreach ($kind in 'browser','account_json') {
        $actual=Get-R3ProxyTarget $kind
        if ($actual.Host -cne 'chatgpt.com' -or $actual.Port -ne 443) { throw 'official auth must not borrow API target' }
    }
    $env:CODEX_BASE_URL='https://fixture.invalid:99999/v1'
    $denied=$false
    try { Get-R3ProxyTarget 'api' | Out-Null } catch { $denied=$true }
    if (!$denied) { throw 'malformed API port accepted' }
    $env:CODEX_PROVIDER_MODE='local_ollama'
    $env:CODEX_BASE_URL=''
    $actual=Get-R3ProxyTarget 'api'
    if ($actual.Host -cne '127.0.0.1' -or $actual.Port -ne 11434) { throw 'local provider default endpoint' }
    $env:CODEX_PROVIDER_MODE='custom_provider'
    $env:CODEX_BASE_URL='https://model.fixture.invalid:8443/v1'
    & {
        function Read-R3Choice { return 2 }
        function Get-R3Profile {
            param($Name,$Port,$TargetHost,$TargetPort)
            if ($Name -eq 'network') { return [pscustomobject]@{proxy=[pscustomobject]@{host='127.0.0.1';port=10808}} }
            if ($Name -cne 'codex' -or $Port -ne 10808 -or $TargetHost -cne 'model.fixture.invalid' -or $TargetPort -ne 8443) {
                throw 'selected API endpoint not handed to the protocol probe'
            }
            return [pscustomobject]@{protocol='http';host='127.0.0.1';port=10808;url='http://127.0.0.1:10808';model_route='proxy-tunnel'}
        }
        Set-R3Network 'api'
        if ($env:CODEX_PROXY_PROTOCOL -cne 'http' -or $env:CODEX_PROXY_ENABLED -cne 'true') { throw 'proxy outcome not applied' }
    }
} finally {
    $env:CODEX_PROVIDER_MODE=$oldMode
    $env:CODEX_BASE_URL=$oldBase
}
Write-Output 'R3_CODEX_PROXY_TARGET_HANDOFF=PASS official/API/local routes and actual configured port (protocol consumer uses separate real loopback test)'
$token = 'a' * 64
$bridge = Get-R3ReaderOverride $workspace "http://codex:${token}@127.0.0.1:10808"
if ($bridge.Contains($token) -or !$bridge.Contains('--session-bridge') -or !$bridge.Contains('env_vars=["HTTPS_PROXY"]')) {
    throw 'Invalid private bridge handoff'
}
$override = Get-R3ReaderOverride $workspace ''
$env:CODEX_HOME = Join-Path $env:RUNNER_TEMP 'r3-test-home'
[void][IO.Directory]::CreateDirectory($env:CODEX_HOME)
$cli = Join-Path $Root 'cores/codex/codex.exe'
# Exercise the same CommandLineToArgvW escaping as the launcher, including spaces.
$info = New-Object System.Diagnostics.ProcessStartInfo
$info.FileName = $cli
$info.WorkingDirectory = $workspace
$info.UseShellExecute = $false
$info.RedirectStandardOutput = $true
$info.StandardOutputEncoding = [Text.Encoding]::UTF8
$info.Arguments = (@('-c',$override,'mcp','list','--json') | ForEach-Object { ConvertTo-WindowsCommandLineArgument $_ }) -join ' '
$process = [Diagnostics.Process]::Start($info)
try {
    $output = $process.StandardOutput.ReadToEndAsync()
    if (!$process.WaitForExit(45000)) { $process.Kill(); throw 'MCP readback timeout' }
    if ($process.ExitCode -or $output.Result -notmatch 'portable_public') { throw 'Native MCP config' }
} finally { $process.Dispose() }
Write-Host 'PASS Windows profile settings, actual CLI MCP config'
$probe = Join-Path $env:RUNNER_TEMP ('r3-' + [guid]::NewGuid().ToString('N') + '.txt')
try {
    [IO.File]::WriteAllText($probe,$override)
    & (Join-Path $Root 'tool/python/python.exe') -I -B -X utf8 (Join-Path $PSScriptRoot 'test_r3_native.py') $probe
    if ($LASTEXITCODE) { throw 'Native browser integration' }
} finally { [IO.File]::Delete($probe) }

python -I -B -X utf8 (Join-Path $PSScriptRoot 'test_r3_download.py')
if ($LASTEXITCODE) { throw 'Authenticated HTTPS download' }
if ($env:AI_ROOT -eq $env:GITHUB_WORKSPACE) {
    foreach ($test in 'test_r3_menu','test_mode_copies','test_antigravity_adb_guard','test_runtime_package') {
        python -I -B -X utf8 (Join-Path $PSScriptRoot "$test.py")
        if ($LASTEXITCODE) { throw $test }
    }
}
