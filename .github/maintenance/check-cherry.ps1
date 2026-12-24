$ErrorActionPreference = 'Stop'
$target = 'Version_History/AI_API_Get_Models_Cherry_Rules.bat'
$text = [IO.File]::ReadAllText((Resolve-Path $target))
$matches = [regex]::Matches($text, '(?m)^>+ "%AI_MODELS_B64%" echo ([A-Za-z0-9+/=]+)\r?$')
if ($matches.Count -eq 0) { throw 'Missing embedded PowerShell' }
$base64 = ($matches | ForEach-Object { $_.Groups[1].Value }) -join ''
$source = [Text.Encoding]::Unicode.GetString([Convert]::FromBase64String($base64))
$tokens = $null
$errors = $null
[void][System.Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$errors)
if ($errors.Count) { $errors | ForEach-Object { Write-Host $_.Message }; throw 'PowerShell syntax validation failed' }
Write-Host 'Windows PowerShell syntax validated.'
