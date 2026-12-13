# Windows WMI-shaped synthetic records only; never launch a real browser.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'login-trace.ps1')
function Get-Process([int]$Id, [string]$ErrorAction) {
    if ($Id -eq 30) { throw 'Synthetic exited child' }
    [pscustomobject]@{ProcessName='chrome'; StartTime=[datetime]::FromFileTimeUtc(133000000000000004);
                     Path='X:\private-example\b01\chrome.exe'}
}
function Start-Record([int]$Num,[int]$Child,[int]$Parent,[string]$Name) {
    [pscustomobject]@{TIME_CREATED=133000000000000000 + $Num; ProcessID=$Child; ParentProcessID=$Parent;
                     ProcessName=$Name; CommandLine='private-example'; ExecutablePath='never-print-this'}
}
$sample = @(
    (Start-Record 2 20 10 'cmd.exe')
    (Start-Record 1 10 5 'python.exe')
    (Start-Record 3 30 20 'agy.exe')
    (Start-Record 4 40 30 'chrome.exe')
    (Start-Record 5 45 30 'private-name.exe')
    (Start-Record 6 50 45 'FIREFOX.EXE')
    (Start-Record 7 10 99 'MicrosoftEdgeUpdate.exe')
    (Start-Record 8 60 10 'msedge.exe')
    (Start-Record 9 70 999 'brave.exe')
)
$observed = @(Get-LoginProcessTrace -Starts $sample -ObserverId 5 -PackageRoot 'X:\private-example')
if ($observed.Count -ne 5 -or
    $observed[0] -notlike '*image_root=unavailable *' -or
    $observed[1] -notlike '*image_root=package/b01/chrome.exe *observer:5>python.exe:10>cmd.exe:20>agy.exe:30>chrome.exe:40' -or
    $observed[2] -notlike '*>other:45>FIREFOX.EXE:50' -or
    $observed[3] -notlike '*unattributed:99>MicrosoftEdgeUpdate.exe:10>msedge.exe:60' -or
    $observed[4] -notlike '*unattributed:999>brave.exe:70' -or
    $observed -match 'private|never-print|X:') { throw 'Unexpected login trace attribution or redaction' }
Write-Host 'PASS synthetic login trace: child, unknown, background, PID reuse and redaction'
