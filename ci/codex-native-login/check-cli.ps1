# Windows PowerShell 5.1, on the disposable x64 runner only.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or ![Environment]::Is64BitProcess) {
    throw 'Expected a disposable x64 Actions runner'
}
. "$PSScriptRoot\..\ai-windows\login-trace.ps1"
$probeId = 'candidate-' + [guid]::NewGuid().ToString('N')
$observer = Register-WmiEvent -Query 'SELECT * FROM Win32_ProcessStartTrace' -SourceIdentifier $probeId
try {
    $baseline = Get-LoginTraceBaseline
    $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
    python -I -B -X utf8 "$PSScriptRoot\check-cli.py"
    $result = $LASTEXITCODE
    Start-Sleep -Seconds 3
    $trace = @(Get-Event -SourceIdentifier $probeId | ForEach-Object { $_.SourceEventArgs.NewEvent })
    $root = Join-Path $env:PROBE_WORK 'test package'
    Get-LoginProcessTrace -Starts $trace -ObserverId $PID -Baseline $baseline -ObserverSession $session -PackageRoot $root |
        ForEach-Object { Write-Host $_ }
    $starts = @($trace | ForEach-Object { $_.ProcessName })
    if ($starts -match '^(chrome|chromium|msedge|firefox|brave|opera|iexplore)[.]exe$') {
        throw 'Browser process started during CLI verification'
    }
    if ($result) { throw "CLI fixture failed ($result)" }
    # 2 BAT version probes, direct version and help, 3 signed-out states,
    # 2 direct login/cancel cycles and the interactive BAT's app-server.
    $count = @($starts | Where-Object { $_ -eq 'codex.exe' }).Count
    # Lifecycle: two native device approvals + two status checks, the
    # manual BAT app-server and a post-cancellation lock release check.
    $expected = if ($env:PROBE_TARGET -eq 'lifecycle') { 6 } else { 10 }
    if ($count -lt $expected) { throw "Incomplete process trace ($count)" }
    Write-Host "PASS $count native Codex starts; no common browser starts observed"
} finally {
    Unregister-Event -SourceIdentifier $probeId
    Remove-Event -SourceIdentifier $probeId -ErrorAction SilentlyContinue
}
