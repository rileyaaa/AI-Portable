#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$Root = $env:AI_ROOT
if (!$Root) { throw 'Extracted R3 package required' }
$workspace = Join-Path $Root 'work'
[void][IO.Directory]::CreateDirectory($workspace)
$errors = $null
$tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $Root 'run-codex.ps1'),[ref]$null,[ref]$errors)
if ($errors) { throw ($errors | Out-String) }
foreach ($name in @('ConvertTo-WindowsCommandLineArgument','Convert-ToTomlString','ConvertTo-CodexNumericMenuInput','Test-IsUnderDirectory','Assert-PortablePath','Assert-PortableRegularInputFile','Move-PortableSnapshots')) {
    $fn = $tree.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name},$true)
    Set-Item "Function:$name" -Value $fn.Body.GetScriptBlock()
}
. (Join-Path $Root 'system/codex.ps1')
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
    if (($env:CODEX_APPROVAL_POLICY -eq 'never') -ne ($choice -eq 3)) { throw 'approvals' }
}
$cfg.api.model = 'example-A'
$cfg.api.effort = 'low'
$cfg.browser.model = 'example-B'
$cfg.browser.effort = 'high'
foreach ($kind in 'browser','api','account_json') {
    Select-R3Model $cfg $kind
    if ([string]$env:CODEX_MODEL -cne $cfg.$kind.model -or [string]$env:CODEX_REASONING_EFFORT -cne $cfg.$kind.effort) { throw $kind }
}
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
