# Log process names only. A short-lived control proves the WMI delivery path.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'login-trace.ps1')
$id = 'ai-login-' + [guid]::NewGuid().ToString('N')
$watch = Register-WmiEvent -Query 'SELECT * FROM Win32_ProcessStartTrace' -SourceIdentifier $id
try {
    $baseline = Get-LoginTraceBaseline
    $observerSession = [Diagnostics.Process]::GetCurrentProcess().SessionId
    & "$env:SystemRoot\System32\whoami.exe" | Out-Null
    python -X utf8 ci/ai-windows/login-probe.py
    $rc = $LASTEXITCODE
    Start-Sleep -Seconds 4
    $trace = @(Get-Event -SourceIdentifier $id | ForEach-Object { $_.SourceEventArgs.NewEvent })
    Get-LoginProcessTrace -Starts $trace -ObserverId $PID -Baseline $baseline -ObserverSession $observerSession -PackageRoot $env:AI_ROOT | ForEach-Object { Write-Host $_ }
    $names = @($trace | ForEach-Object { $_.ProcessName })
    foreach ($name in @('whoami.exe','codex.exe','agy.exe')) {
        if ($name -notin $names) { throw "Incomplete process trace: $name" }
    }
    $browser = @($names | Where-Object { $_ -in @('chrome.exe','msedge.exe','firefox.exe','brave.exe','opera.exe','iexplore.exe','chromium.exe') })
    if ($browser.Count) { throw 'Browser process started during authorization observation.' }
    if ($rc) { throw 'Authorization probe incomplete.' }
    Write-Host 'PASS both executable starts observed, zero common browser starts in observation window'
} finally {
    Unregister-Event -SourceIdentifier $id
    Remove-Event -SourceIdentifier $id -ErrorAction SilentlyContinue
}
