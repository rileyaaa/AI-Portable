#Requires -Version 5.1
param([string]$Package = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -cne 'true' -or $env:OS -ne 'Windows_NT') {
    throw 'The environment contract test requires a disposable Windows runner.'
}
$tmp = [IO.Path]::GetFullPath($env:RUNNER_TEMP)
$Package = [IO.Path]::GetFullPath($Package)
if (-not ($Package.StartsWith("$tmp\", [StringComparison]::OrdinalIgnoreCase))) {
    throw 'The audit uses only an extracted fixture under RUNNER_TEMP.'
}
function Get-Fn($file, $name) {
    $token=$null; $errors=$null
    $ast=[Management.Automation.Language.Parser]::ParseFile($file,[ref]$token,[ref]$errors)
    if ($errors.Count) { throw "$file parse error" }
    $defs=@($ast.FindAll({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst]},$true) |
           Where-Object { $_.Name -ceq $name })
    if ($defs.Count -ne 1) { throw "Missing unique production function: $name" }
    return [scriptblock]::Create($defs[0].Extent.Text)
}
function Require($condition, [string]$message) { if (-not $condition) { throw $message } }
$source=Join-Path $Package 'login-json.ps1'
$local=Join-Path $Package 'env.ps1'
foreach ($name in 'Clear-StandaloneInheritedEnvironment','Get-LoginJsonProxyMode','Test-Truthy','Get-LoginJsonConnectTimeout','Resolve-MaxFiles','Resolve-MaxCredentials','Resolve-JobTimeoutSec','Resolve-ThrottleLimit') {
    . (Get-Fn $source $name)
}
. (Get-Fn $local 'Import-CodexPortableLocalEnv')
$fixture=Join-Path $tmp ('audit-package-env-' + [guid]::NewGuid().ToString('N') + '.ps1')
function Write-Fixture([string[]]$rows) {
    [IO.File]::WriteAllLines($fixture,$rows,[Text.UTF8Encoding]::new($false))
}
function Read-Env([string]$name) { [Environment]::GetEnvironmentVariable($name,'Process') }
function Put-Env([string]$name,[string]$value) { [Environment]::SetEnvironmentVariable($name,$value,'Process') }
$direct='CODEX_LOGIN_JSON_ALLOW_DIRECT'
[Environment]::SetEnvironmentVariable('CODEX_LOGIN_JSON_PROXY_MODE',$null,'Process')
Put-Env $direct 'true'
Clear-StandaloneInheritedEnvironment
Require (($null -eq (Read-Env $direct)) -and (Get-LoginJsonProxyMode) -eq 'auto') 'Host setting should not affect standalone mode'
'ENV_EFFECT_PASS CODEX_LOGIN_JSON_ALLOW_DIRECT inherited value ignored'
try {
    Write-Fixture @('$env:CODEX_LOGIN_JSON_ALLOW_DIRECT = "true"')
    Import-CodexPortableLocalEnv $fixture
    Require ((Get-LoginJsonProxyMode) -eq 'direct') 'Portable explicit opt-in no longer works'
    'ENV_EFFECT_PASS CODEX_LOGIN_JSON_ALLOW_DIRECT portable opt-in retained'
    Write-Fixture @('$env:CODEX_LOGIN_JSON_PROXY_MODE = " PrOxY "')
    Import-CodexPortableLocalEnv $fixture
    Require ((Get-LoginJsonProxyMode) -eq 'proxy') 'Explicit proxy selection failed precedence'
    'ENV_EFFECT_PASS CODEX_LOGIN_JSON_PROXY_MODE precedence'
    Write-Fixture @(
        '$env:CODEX_LOGIN_JSON_CONNECT_TIMEOUT_SEC = "999"',
        '$env:CODEX_LOGIN_JSON_JOB_TIMEOUT_SEC = "17"',
        '$env:CODEX_LOGIN_JSON_MAX_FILES = "5"',
        '$env:CODEX_LOGIN_JSON_MAX_CREDENTIALS = "9"'
    )
    Import-CodexPortableLocalEnv $fixture
    $MaxFiles=-1; $MaxCredentials=-1
    Require ((Get-LoginJsonConnectTimeout) -eq 30) 'Connect timeout clamp'
    Require ((Resolve-JobTimeoutSec) -eq 420) 'Short timeout should fall back'
    Require ((Resolve-MaxFiles) -eq 5 -and (Resolve-MaxCredentials) -eq 9) 'Separate file and credential caps'
    $MaxFiles=0; $MaxCredentials=2
    Require ((Resolve-MaxFiles) -eq 0 -and (Resolve-MaxCredentials) -eq 2) 'Explicit arguments override environment'
    'ENV_EFFECT_PASS login-json connect/job timeout bounds and explicit file/credential cap precedence'
    $content=[IO.File]::ReadAllText($local)
    $part=$content.Split(@('$supportedCodex ='),[StringSplitOptions]::None)[1].Split(@('[void]$supportedCodex.Add'),[StringSplitOptions]::None)[0]
    $controls=@([regex]::Matches($part,"'(CODEX_[A-Z0-9_]+)'") | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique)
    Require ($controls.Count -gt 30) 'Missing full whitelist, do not sample'
    Write-Fixture @($controls | ForEach-Object { '$env:' + $_ + ' = "fixture-' + $_ + '"' })
    Import-CodexPortableLocalEnv $fixture
    foreach ($name in $controls) {
        Require ((Read-Env $name) -ceq ('fixture-' + $name)) ('Portable loader lost ' + $name)
        "ENV_LOADER_PASS $name (consumer not implied)"
    }
    Write-Fixture @('$env:CODEX_MODEL = "first-fixture"', '$env:CODEX_MODEL = "second-fixture"')
    Import-CodexPortableLocalEnv $fixture
    Require ((Read-Env 'CODEX_MODEL') -ceq 'second-fixture') 'Last assignment must win'
    Write-Fixture @('$env:CODEX_MODEL = ""')
    Import-CodexPortableLocalEnv $fixture
    Require ([string]::IsNullOrWhiteSpace((Read-Env 'CODEX_MODEL'))) 'Empty override left stale model'
    'ENV_LOADER_PASS CODEX_MODEL source order and empty override'
} finally {
    Remove-Item -LiteralPath $fixture -Force -ErrorAction SilentlyContinue
}
