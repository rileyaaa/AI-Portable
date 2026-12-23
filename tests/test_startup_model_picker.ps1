#Requires -Version 5.1
# Extract production functions without starting either provider or reading account state.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
function Import-TestFunction([string]$File,[string[]]$Names) {
    $errors = $null
    $tree = [Management.Automation.Language.Parser]::ParseFile((Join-Path $root $File), [ref]$null,[ref]$errors)
    if ($errors.Count) { throw "Parser error: $File" }
    foreach ($name in $Names) {
        $node = $tree.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq $name},$true)
        if ($null -eq $node) { throw "Missing function $name" }
        Set-Item -Path "Function:script:$name" -Value $node.Body.GetScriptBlock()
    }
}
Import-TestFunction 'run-codex.ps1' @('Select-CodexStartupModel','Read-CodexOfficialPickerEffort','Test-CodexOfficialMenuCancel','ConvertTo-CodexNumericMenuInput')
Import-TestFunction 'login-json.ps1' @('Select-LoginJson','Test-ResultHasModel','Get-ModelSlug','Get-StringProperty','Get-ObjectProperty')
$script:Listings = 0
$script:Prompts = [Collections.Generic.List[string]]::new()
$script:Replies = [Collections.Generic.Queue[string]]::new()
$script:Catalog = [pscustomobject]@{models=@(
    [pscustomobject]@{slug='hidden'; visibility='hide'},
    [pscustomobject]@{slug='a-stock'; visibility='list'; default_reasoning_level='high';
                      supported_reasoning_levels=@([pscustomobject]@{effort='low'},[pscustomobject]@{effort='high'})},
    [pscustomobject]@{slug='--forged'; visibility='list'},
    [pscustomobject]@{slug='a-stock'; visibility='list'},
    [pscustomobject]@{slug='b-stock'; visibility='list'}
)}
function Get-BundledModelsResponse { param($CodexExe) $script:Listings++; return $script:Catalog }
function Read-Host { param([string]$Prompt) $script:Prompts.Add($Prompt); return $script:Replies.Dequeue() }
function Write-Host { param($Object,[string]$ForegroundColor) }
function Assert-Picker($mode, $configured, [string[]]$keys, $expected, $expectedListings) {
    $script:Listings = 0
    $script:Prompts.Clear()
    $script:Replies.Clear()
    foreach ($value in $keys) { $script:Replies.Enqueue($value) }
    $actual = Select-CodexStartupModel -AuthMode $mode -ConfiguredModel $configured -CodexExe 'unused.exe'
    if ($actual.Slug -cne $expected -or $actual.FromOfficial -ne ($expectedListings -eq 1) -or $script:Listings -ne $expectedListings -or
        $script:Replies.Count -or $script:Prompts.Count -ne $keys.Count) {
        throw "Startup picker mismatch for $mode ($actual)"
    }
}
Assert-Picker 'api' 'gateway/example' @() 'gateway/example' 0
Assert-Picker 'account_json' 'configured-json' @() 'configured-json' 0
Assert-Picker 'browser' 'configured-explicit' @('1') 'configured-explicit' 0
Assert-Picker 'browser' 'configured-explicit' @('') 'configured-explicit' 0
Assert-Picker 'browser' 'configured-explicit' @('wrong','2','out of range','2') 'b-stock' 1
Assert-Picker 'browser' '' @('') 'a-stock' 1
Assert-Picker 'browser' '' @('2') 'b-stock' 1
Assert-Picker 'browser' '你的模型名称' @('0') '' 1

# Deliberately incompatible configured value must not appear in the official list.
$env:CODEX_REASONING_EFFORT = 'ultra'
$script:Replies.Enqueue('2')
$script:Replies.Enqueue('1')
$pick = Select-CodexStartupModel 'browser' 'configured' 'unused.exe'
if (-not $pick.FromOfficial -or $pick.Entry.slug -ne 'a-stock') { throw 'Selected official row lost' }
$script:Shown = [Collections.Generic.List[string]]::new()
function Write-Host { param($Object,[string]$ForegroundColor) $script:Shown.Add([string]$Object) }

function Assert-Effort($row,[string[]]$answers,$expected) {
    $script:Prompts.Clear()
    $script:Shown.Clear()
    $script:Replies.Clear()
    foreach ($choice in $answers) { $script:Replies.Enqueue($choice) }
    $effort = Read-CodexOfficialPickerEffort -Entry $row
    if ($effort.Effort -cne $expected -or $script:Replies.Count -or
        $script:Prompts.Count -ne $answers.Count -or
        ($script:Shown -join ";") -match 'ultra|自定义|自訂') {
        throw 'Wrong official effort or settings leaked'
    }
}
Assert-Effort $pick.Entry @('') 'high'
Assert-Effort $pick.Entry @('ultra','3','1') 'low'
Assert-Effort $null @() ''
Assert-Effort ([pscustomobject]@{slug='no-tier'}) @() ''
Assert-Effort ([pscustomobject]@{slug='one-tier'; default_reasoning_level='not-offered'; supported_reasoning_levels=@(
    [pscustomobject]@{effort='future-tier'}, [pscustomobject]@{effort='future-tier'},
    [pscustomobject]@{effort='--bad'}, [pscustomobject]@{effort=42}
)}) @('2','1') 'future-tier'
Assert-Effort ([pscustomobject]@{slug='without-default'; supported_reasoning_levels=@([pscustomobject]@{effort='low'})}) @('') ''
Remove-Item Env:CODEX_REASONING_EFFORT
$script:Catalog = $null
Assert-Picker 'browser' 'configured-explicit' @('2') '' 1
Assert-Picker 'browser' $null @() '' 1

# A valid selection cache exists in memory. No scan or login writes are needed.
$script:Imports=0
$HomeDir=Join-Path $root "home"
$env:CODEX_MODEL = 'synthetic-model'
function Get-CodexClientVersion { return 'synthetic' }
function Read-ScanCache { param($ClientVersion)
    [pscustomobject]@{Status='VALID'; Quota='HAS_QUOTA'; Email='synthetic'; Plan='synthetic'; File='fixture'; Models=@([pscustomobject]@{slug='synthetic-model'})}
}
function Get-LoginJsonProxyMode { return 'direct' }
function Write-AuthJson {
    param($Selection,[string]$Model)
    if ($Model -cne $env:CODEX_MODEL) { throw 'JSON picker replaced configured model.' }
    $script:Imports++
    return 'inert-auth-output'
}
$script:Prompts.Clear()
$script:Replies.Enqueue('')
if ((Select-LoginJson) -cne 'inert-auth-output' -or $script:Imports -ne 1 -or
    $script:Prompts.Count -ne 1 -or $script:Prompts[0] -notmatch '^Select account') {
    throw 'JSON route prompted for a model or selected the wrong value'
}
$env:CODEX_MODEL = 'missing-configured-model'
$unsupported = $false
try { [void](Select-LoginJson) } catch { $unsupported = $_.Exception.Message -match 'LOGIN-JSON-MODEL' }
if (-not $unsupported -or $script:Imports -ne 1) { throw 'Unsupported configured model altered JSON account state.' }
Remove-Item Env:CODEX_MODEL
$refused = $false
try { [void](Select-LoginJson) } catch { $refused = $_.Exception.Message -match 'CODEX_MODEL' }
if (-not $refused -or $script:Imports -ne 1) { throw 'Missing configured model did not fail before importing.' }

foreach ($quitKey in @('Q','q','Ｑ','ｑ',$null)) {
    if (-not (Test-CodexOfficialMenuCancel $quitKey)) { throw 'Expected explicit official picker cancellation.' }
}
foreach ($notQuit in @('','0','1','２')) {
    if (Test-CodexOfficialMenuCancel $notQuit) { throw 'Numeric or Enter option was treated as cancellation.' }
}

# Both official choices select browser-auth routing before model selection; the
# only device-code delta is the official flow argument.
$launch = [IO.File]::ReadAllText((Join-Path $root 'run-codex.ps1'))
$device = '$BrowserLoginFlow = ''device_auth'''
if ($launch -notmatch '(?s)\$LoginChoice -in @\(''3'',''4''\).*?\$UseBrowserLogin = \$true' -or
    -not $launch.Contains('Select-R3Model $r3Profile $r3Kind') -or
    -not $launch.Contains($device) -or $launch -notmatch '\$SelectedAuthMode = .+elseif \(\$UseBrowserLogin\) \{ "browser" \}') {
    throw 'Browser/device-code startup routing changed'
}
Write-Output 'PASS configured API/JSON, official browser/device-code picker matrix, native default, no manual JSON model selection, selected-model effort only'

