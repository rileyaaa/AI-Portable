#Requires -Version 5.1
param([Parameter(Mandatory=$true)][string]$Package)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -cne 'true' -or $env:OS -ne 'Windows_NT' -or
    -not ([IO.Path]::GetFullPath($Package).StartsWith(([IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase))) {
    throw 'Run only in disposable Windows CI after verified packaging.'
}
function Assert-Audit([bool]$Condition,[string]$Description) { if (-not $Condition) { throw $Description } }
$token=$null;$err=$null
$ast=[Management.Automation.Language.Parser]::ParseFile((Join-Path $Package 'login-json.ps1'),[ref]$token,[ref]$err)
Assert-Audit ($err.Count -eq 0) 'Package login helper parse error'
foreach ($name in 'Clear-StandaloneInheritedEnvironment','Resolve-ThrottleLimit') {
    $func=@($ast.FindAll({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst]},$true) | Where-Object {$_.Name -ceq $name})
    Assert-Audit ($func.Count -eq 1) "Missing package helper: $name"
    . ([ScriptBlock]::Create($func[0].Extent.Text))
    if ($name -eq 'Clear-StandaloneInheritedEnvironment') { $clearDefinition=$func[0].Extent.Text }
}
$first=$clearDefinition.IndexOf('foreach ($name in @(')
$last=$clearDefinition.IndexOf(')) {',$first)
Assert-Audit ($first -ge 0 -and $last -gt $first) 'Cannot find the exact drop set'
$names=@([regex]::Matches($clearDefinition.Substring($first,$last-$first),'"([A-Za-z_][A-Za-z0-9_]+)"') |
    ForEach-Object {$_.Groups[1].Value.ToUpperInvariant()} | Sort-Object -Unique)
Assert-Audit ($names.Count -gt 90) 'Must test the complete listed inherited-removal set, not a sample'
# No child is started while these inert synthetic sentinel strings are set.
$names += 'GIT_CONFIG_KEY_0','GIT_CONFIG_VALUE_0'
try {
    foreach ($v in $names) { [Environment]::SetEnvironmentVariable($v,'temporary-audit-only','Process') }
    Clear-StandaloneInheritedEnvironment
    foreach ($v in $names) {
        Assert-Audit ($null -eq [Environment]::GetEnvironmentVariable($v,'Process')) ('Standalone cleanup missed ' + $v)
        "ENV_DROP_PASS standalone-login-json $v"
    }
    Assert-Audit ($env:GIT_CONFIG_NOSYSTEM -ceq '1') 'Package-limited git policy not set by cleanup'
    Write-Output 'ENV_EFFECT_PASS standalone GIT_CONFIG_NOSYSTEM normalized'
    $ThrottleLimit=-1
    $env:CODEX_LOGIN_JSON_THROTTLE='12'
    Assert-Audit ((Resolve-ThrottleLimit) -eq 12) 'Valid throttle did not take effect'
    $env:CODEX_LOGIN_JSON_THROTTLE='500'
    Assert-Audit ((Resolve-ThrottleLimit) -eq 20) 'Requested throttle not clamped'
    $ThrottleLimit=4
    Assert-Audit ((Resolve-ThrottleLimit) -eq 4) 'Explicit throttle must override environment'
    $ThrottleLimit=-1
    Remove-Item Env:CODEX_LOGIN_JSON_THROTTLE
    Assert-Audit ((Resolve-ThrottleLimit) -eq 6) 'Absent throttle must use default'
    Write-Output 'ENV_EFFECT_PASS CODEX_LOGIN_JSON_THROTTLE explicit precedence, limits and empty fallback'
} finally {
    foreach ($v in $names) { [Environment]::SetEnvironmentVariable($v,$null,'Process') }
}
