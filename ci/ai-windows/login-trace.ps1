# Diagnostics only. Never exempt a browser based on ancestry. Use the start
# events, not a later process snapshot, for the parent chain of short-lived apps.
function Get-LoginTraceImage($Start,[string]$PackageRoot) {
    # Query only a matching live process. Never log the path itself: it can
    # contain personal directories. PID reuse must not imply image ownership.
    try {
        $p = Get-Process -Id ([int]$Start.ProcessID) -ErrorAction Stop
        $stamp = [datetime]::FromFileTimeUtc([long]$Start.TIME_CREATED)
        if ($p.ProcessName + '.exe' -ine $Start.ProcessName -or
            [math]::Abs(($p.StartTime.ToUniversalTime()-$stamp).TotalSeconds) -gt 2) { return 'unknown' }
        $path = $p.Path
        if (!$path) { return 'unknown' }
        if ($PackageRoot -and $path -ieq ($PackageRoot.TrimEnd('\')+'\b01\chrome.exe')) {
            return 'package/b01/chrome.exe'
        }
        foreach ($pair in @(
            @{Base=$PackageRoot;Label='package'},
            @{Base=$env:ProgramFiles;Label='program-files'},
            @{Base=${env:ProgramFiles(x86)};Label='program-files-x86'},
            @{Base=$env:SystemRoot;Label='windows'}
        )) {
            if ($pair.Base -and $path.StartsWith(($pair.Base.TrimEnd('\')+'\'),[StringComparison]::OrdinalIgnoreCase)) {
                return $pair.Label
            }
        }
        return 'other'
    } catch { return 'unavailable' }
}

# Capture only the names/PIDs of known OS and browser service parents,
# never command lines, URLs, account data, window titles or arbitrary names.
$script:LoginTraceParents = @('svchost','taskhostw','taskeng','services','explorer',
    'msedgeupdate','MicrosoftEdgeUpdate','default-browser-agent','maintenanceservice',
    'updater','GoogleUpdater','GoogleUpdate')
function Get-LoginTraceBaseline {
    param([object[]]$Snapshot)
    if (!$PSBoundParameters.ContainsKey('Snapshot')) {
        $Snapshot = @(Get-Process -Name $script:LoginTraceParents -ErrorAction SilentlyContinue)
    }
    $baseline = @{}
    foreach ($p in $Snapshot) {
        if ($p.ProcessName -in $script:LoginTraceParents) {
            $baseline[[int]$p.Id] = $p.ProcessName + '.exe'
        }
    }
    return $baseline
}

# Mozilla's scheduled proxy can also start Firefox. Correlate the known
# agent's event with Task Scheduler, without printing paths, task IDs or
# arguments. This never exempts a browser or changes a scheduled task.
function Get-LoginAgentSchedule([datetime]$Stamp) {
    try {
        $tasks = @(Get-ScheduledTask -TaskPath '\Mozilla\' -TaskName '*Default Browser Agent*' -ErrorAction Stop)
        foreach ($task in $tasks) {
            $last = (Get-ScheduledTaskInfo -InputObject $task -ErrorAction Stop).LastRunTime
            if ($last -and [math]::Abs(($last.ToUniversalTime()-$Stamp).TotalSeconds) -le 5) {
                return 'within-5s'
            }
        }
        return 'no-time-match'
    } catch { return 'unavailable' }
}

function Get-LoginProcessTrace {
    param([object[]]$Starts, [int]$ObserverId, [string]$PackageRoot,
          [hashtable]$Baseline = @{}, [int]$ObserverSession = -1)
    $known = @('cmd.exe','powershell.exe','python.exe','conhost.exe') +
             @($script:LoginTraceParents | ForEach-Object { $_ + '.exe' })
    $seen = @{}
    foreach ($start in @($Starts | Sort-Object { [long]$_.TIME_CREATED })) {
        $name = [string]$start.ProcessName
        $parent = [int]$start.ParentProcessID
        $child = [int]$start.ProcessID
        $ancestor = if ($parent -eq $ObserverId) { "observer:$ObserverId" }
                    elseif ($seen.ContainsKey($parent)) { $seen[$parent] }
                    elseif ($Baseline.ContainsKey($parent) -and $Baseline[$parent] -in $known) {
                        "baseline:$($Baseline[$parent]):$parent"
                    }
                    else { "unattributed:$parent" }
        $browser = $name -match '^(chrome|chromium|msedge|firefox|brave|opera|iexplore)[.]exe$'
        $provider = $name -in @('agy.exe','codex.exe','whoami.exe')
        if (!$browser -and !$provider -and $name -notin $known) {
            $name = 'other'
        }
        $chain = $ancestor+'>'+ $name + ':' + $child
        $seen[$child] = $chain
        if ($name -eq 'default-browser-agent.exe') {
            $time = [datetime]::FromFileTimeUtc([long]$start.TIME_CREATED)
            $timing = Get-LoginAgentSchedule $time
            "LOGIN_AGENT utc=$($time.ToString('o')) task_last_run=$timing chain=$chain"
        }
        if ($browser -or $provider) {
            $stamp = [datetime]::FromFileTimeUtc([long]$start.TIME_CREATED).ToString('o')
            $image = Get-LoginTraceImage $start $PackageRoot
            $session = if ($ObserverSession -lt 0 -or $null -eq $start.SessionID) { 'unknown' }
                       elseif ([int]$start.SessionID -eq $ObserverSession) { 'observer' }
                       else { 'other' }
            "LOGIN_TRACE utc=$stamp session=$session image_root=$image chain=$chain"
        }
    }
}
