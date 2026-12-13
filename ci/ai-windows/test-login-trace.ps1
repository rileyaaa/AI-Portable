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
$baseline = Get-LoginTraceBaseline -Snapshot @(
    [pscustomobject]@{ Id=1896; ProcessName='svchost' }
    [pscustomobject]@{ Id=999; ProcessName='private-name' }
)
$sample = @(
    (Start-Record 1 7324 1896 'default-browser-agent.exe')
    (Start-Record 2 3604 7324 'firefox.exe')
    (Start-Record 3 6476 3604 'firefox.exe')
    (Start-Record 4 1896 5 'cmd.exe')
    (Start-Record 5 100 1896 'firefox.exe')
    (Start-Record 6 101 999 'firefox.exe')
)
function Get-ScheduledTask([string]$TaskPath,[string]$TaskName,[string]$ErrorAction) {
    if ($TaskPath -ne '\Mozilla\' -or $TaskName -ne '*Default Browser Agent*') { throw 'wrong scope' }
    [pscustomobject]@{ TaskName='private-example' }
}
function Get-ScheduledTaskInfo($InputObject,[string]$ErrorAction) {
    if ($InputObject.TaskName -ne 'private-example') { throw 'wrong task' }
    [pscustomobject]@{ LastRunTime=[datetime]::FromFileTimeUtc(133000000000000001).ToLocalTime() }
}
$sample[1] | Add-Member -NotePropertyName SessionID -NotePropertyValue 0
$sample[4] | Add-Member -NotePropertyName SessionID -NotePropertyValue 1
$observed = @(Get-LoginProcessTrace -Starts $sample -ObserverId 5 -Baseline $baseline -ObserverSession 1)
if ($observed.Count -ne 5 -or $observed[0] -notlike 'LOGIN_AGENT *task_last_run=within-5s *' -or
    $observed -match 'private|never-print|X:' -or
    (Get-LoginAgentSchedule ([datetime]::FromFileTimeUtc(133000000060000001))) -ne 'no-time-match') {
    throw 'Unexpected agent correlation or redaction'
}
$observed = @($observed | Where-Object { $_ -like 'LOGIN_TRACE *' })
if ($baseline.Count -ne 1 -or $observed.Count -ne 4 -or
    $observed[0] -notlike '*session=other *baseline:svchost.exe:1896>default-browser-agent.exe:7324>firefox.exe:3604' -or
    $observed[1] -notlike '*session=unknown *>firefox.exe:3604>firefox.exe:6476' -or
    $observed[2] -notlike '*session=observer *observer:5>cmd.exe:1896>firefox.exe:100' -or
    $observed[3] -notlike '*unattributed:999>firefox.exe:101' -or
    $observed -match 'private|never-print|X:') { throw 'Unexpected baseline, session or PID reuse handling' }
Write-Host 'PASS synthetic login trace: child, unknown, background, PID reuse, redaction, baseline and session'
function Get-ScheduledTask([string]$TaskPath,[string]$TaskName,[string]$ErrorAction) { throw 'private-example' }
if ((Get-LoginAgentSchedule ([datetime]::UtcNow)) -ne 'unavailable') { throw 'Unexpected schedule fallback' }
Write-Host 'PASS scheduled agent correlation: matched, outside window, unavailable; browser events retained'
