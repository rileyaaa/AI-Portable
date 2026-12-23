#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$Root = $env:AI_ROOT
if (!$Root) { throw 'Extracted R3 package required' }
$workspace = Join-Path $Root 'work'
[void][IO.Directory]::CreateDirectory($workspace)
$errors = $null
$tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $Root 'run-codex.ps1'),[ref]$null,[ref]$errors)
if ($errors) { throw ($errors | Out-String) }
foreach ($name in @('Convert-ToTomlString','ConvertTo-CodexNumericMenuInput','Test-IsUnderDirectory','Assert-PortablePath','Assert-PortableRegularInputFile')) {
    $fn = $tree.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name},$true)
    Set-Item "Function:$name" -Value $fn.Body.GetScriptBlock()
}
. (Join-Path $Root 'system/codex.ps1')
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
$override = Get-R3ReaderOverride $workspace ''
$env:CODEX_HOME = Join-Path $env:RUNNER_TEMP 'r3-test-home'
[void][IO.Directory]::CreateDirectory($env:CODEX_HOME)
$cli = Join-Path $Root 'cores/codex/codex.exe'
$list = & $cli -c ($override.Replace('"','\"')) mcp list --json
if ($LASTEXITCODE -or ($list -join '') -notmatch 'portable_public') { throw 'Native MCP config' }
Write-Host 'PASS Windows profile settings, actual CLI MCP config'
