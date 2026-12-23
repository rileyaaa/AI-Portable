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
# Run the actual package defaults in this disposable child process. Print names only.
Require (-not (Test-Path -LiteralPath (Join-Path $Package 'env.local.ps1'))) 'Unexpected local override in a clean ZIP'
$sourceText = [IO.File]::ReadAllText($local)
$assigned = @([regex]::Matches($sourceText,'(?m)^\$env:([A-Z0-9_]+)\s*=') | ForEach-Object { $_.Groups[1].Value })
$defaults = [regex]::Matches($sourceText,'(?m)^\$env:([A-Z0-9_]+)\s*=\s*"([^"\r\n]*)"')
$paths = @{
    CODEX_INSTALL_DIR='.'; CODEX_PYTHON='tool\python\python.exe'
    ANDROID_HOME='tool\android\sdk'; ANDROID_SDK_ROOT='tool\android\sdk'
    ANDROID_USER_HOME='home-runtime\.android'; ANDROID_SDK_HOME='home-runtime'
    JAVA_HOME='tool\android\jdk'; ADB_VENDOR_KEYS='home-runtime\.android\adbkey'
    APKTOOL_FRAMEWORK_DIR='cache\android\apktool-framework'; FRIDA_CACHE_DIR='cache\android\frida'
    MITMPROXY_HOME='cache\android\mitmproxy'; APPIUM_HOME='cache\android\appium'
    APK_LAB_CACHE_DIR='cache\android\apk-lab'; APK_LAB_TMP_DIR='tmp\android'; APK_LAB_JOBS_DIR='work\apk-jobs'
}
$expectedNames = @($paths.Keys) + @($defaults | ForEach-Object { $_.Groups[1].Value })
Require ($assigned.Count -eq 69 -and -not (Compare-Object $assigned $expectedNames)) 'Review changed default surface'
foreach ($key in $assigned) { Put-Env $key 'inherited-host-marker' }
. $local
foreach ($item in $defaults) {
    $key = $item.Groups[1].Value
    $expected = $item.Groups[2].Value
    if ($key -eq 'CODEX_MODEL_INSTRUCTIONS_FILE') {
        $expected = Find-CodexPortableModelInstructions $env:CODEX_MODEL
    }
    Require (([string](Read-Env $key)) -ceq ([string]$expected)) ("Default did not take effect: " + $key)
}
$sdk = Join-Path $Package 'tool\android\sdk'
$haveSdk = (Test-Path -LiteralPath (Join-Path $sdk 'cmdline-tools\latest\bin\sdkmanager.bat') -PathType Leaf) -or
    (@(Get-ChildItem -Path (Join-Path $sdk 'build-tools\*\aapt2.exe') -File -ErrorAction SilentlyContinue).Count -gt 0)
$haveJdk = (Test-Path -LiteralPath (Join-Path $Package 'tool\android\jdk\bin\java.exe') -PathType Leaf) -and
    (Test-Path -LiteralPath (Join-Path $Package 'tool\android\jdk\bin\javac.exe') -PathType Leaf)
foreach ($key in $paths.Keys) {
    $expected = [IO.Path]::GetFullPath((Join-Path $Package $paths[$key])).TrimEnd('\')
    if (($key -in 'ANDROID_HOME','ANDROID_SDK_ROOT' -and -not $haveSdk) -or
        ($key -eq 'JAVA_HOME' -and -not $haveJdk)) { $expected = '' }
    Require (([string](Read-Env $key)) -ieq $expected) ("Incorrect portable path: " + $key)
}
"ENV_DEFAULT_PASS count=$($assigned.Count) SDK=$haveSdk JDK=$haveJdk"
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
    $ThrottleLimit=0
    Require ((Resolve-ThrottleLimit) -eq 12) 'Package throttle default'
    Write-Fixture @('$env:CODEX_LOGIN_JSON_THROTTLE = "99"')
    Import-CodexPortableLocalEnv $fixture
    Require ((Resolve-ThrottleLimit) -eq 20) 'Throttle cap'
    $ThrottleLimit=4
    Require ((Resolve-ThrottleLimit) -eq 4) 'Explicit throttle precedence'
    'ENV_EFFECT_PASS CODEX_LOGIN_JSON_THROTTLE'
    Require ((Get-LoginJsonConnectTimeout) -eq 30) 'Connect timeout clamp'
    Require ((Resolve-JobTimeoutSec) -eq 420) 'Short timeout should fall back'
    Require ((Resolve-MaxFiles) -eq 5 -and (Resolve-MaxCredentials) -eq 9) 'Separate file and credential caps'
    $MaxFiles=0; $MaxCredentials=2
    Require ((Resolve-MaxFiles) -eq 0 -and (Resolve-MaxCredentials) -eq 2) 'Explicit arguments override environment'
    'ENV_EFFECT_PASS login-json connect/job timeout bounds and explicit file/credential cap precedence'
    $content=[IO.File]::ReadAllText($local)
    $part=$content.Split([string[]]@('$supportedCodex ='),[StringSplitOptions]::None)[1].Split([string[]]@('[void]$supportedCodex.Add'),[StringSplitOptions]::None)[0]
    $controls=@([regex]::Matches($part,"'(CODEX_[A-Z0-9_]+)'") | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique)
    Require ($controls.Count -eq 52) 'Missing full whitelist, do not sample'
    $protectedNames = @($assigned | Where-Object { $_ -ne 'OPENAI_API_KEY' -and $_ -notin $controls })
    foreach ($key in $protectedNames) {
        Write-Fixture @(('$env:' + $key + ' = "blocked-override"'))
        $denied=$false
        try { Import-CodexPortableLocalEnv $fixture } catch { $denied=$true }
        Require ($denied -and (Read-Env $key) -ne 'blocked-override') ("Unprotected setting: " + $key)
    }
    Require ($protectedNames.Count -eq 21) 'Protected control surface changed'
    $controls += 'OPENAI_API_KEY'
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
    # Only names are retained. No settings, paths, identifiers or inherited values.
    $report = @{ defaults=@($assigned | Sort-Object); overrides=@($controls | Sort-Object); protected=@($protectedNames | Sort-Object) }
    $receiptDir = Join-Path $tmp 'ai-core-upgrade'
    if (Test-Path -LiteralPath $receiptDir -PathType Container) {
        $file = Join-Path $receiptDir 'settings-evidence.json'
        [IO.File]::WriteAllText($file, ($report | ConvertTo-Json -Depth 3), [Text.UTF8Encoding]::new($false))
    }
} finally {
    Remove-Item -LiteralPath $fixture -Force -ErrorAction SilentlyContinue
}

# Validate the production scalar encoder in Windows PowerShell 5.1.
. (Get-Fn (Join-Path $Package 'run-codex.ps1') 'Add-PortableSetting')
$Builder = New-Object System.Text.StringBuilder
Add-PortableSetting 'web_search' ' LIVE ' @('disabled','live')
Add-PortableSetting 'animations' 'False' @('true','false') -Literal
Add-PortableSetting 'max_concurrent_threads_per_session' '3' -Limit 8
Add-PortableSetting 'storage' '' @('workspace','codex_home')
Require ($Builder.ToString().Trim() -ceq "web_search = `"live`"`r`nanimations = false`r`nmax_concurrent_threads_per_session = 3") 'TOML scalar formatting'
foreach ($value in '0','-1','1.2','9','999999999999','1E2') {
    $failed=$false
    try { Add-PortableSetting 'count' $value -Limit 8 } catch { $failed=$true }
    Require $failed 'Invalid numeric override was accepted'
}
foreach ($value in 'unknown', "live`"`nother = `"x") {
    $failed=$false
    try { Add-PortableSetting 'web_search' $value @('disabled','live') } catch { $failed=$true }
    Require $failed 'Invalid search override was accepted'
}
