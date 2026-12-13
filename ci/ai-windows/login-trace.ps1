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

function Get-LoginProcessTrace {
    param([object[]]$Starts, [int]$ObserverId, [string]$PackageRoot)
    $seen = @{}
    foreach ($start in @($Starts | Sort-Object { [long]$_.TIME_CREATED })) {
        $name = [string]$start.ProcessName
        $parent = [int]$start.ParentProcessID
        $child = [int]$start.ProcessID
        $ancestor = if ($parent -eq $ObserverId) { "observer:$ObserverId" }
                    elseif ($seen.ContainsKey($parent)) { $seen[$parent] }
                    else { "unattributed:$parent" }
        $browser = $name -match '^(chrome|chromium|msedge|firefox|brave|opera|iexplore)[.]exe$'
        $provider = $name -in @('agy.exe','codex.exe','whoami.exe')
        if (!$browser -and !$provider -and $name -notin @('cmd.exe','powershell.exe','python.exe','explorer.exe','conhost.exe','msedgeupdate.exe','MicrosoftEdgeUpdate.exe','svchost.exe')) {
            $name = 'other'
        }
        $chain = $ancestor+'>'+ $name + ':' + $child
        $seen[$child] = $chain
        if ($browser -or $provider) {
            $stamp = [datetime]::FromFileTimeUtc([long]$start.TIME_CREATED).ToString('o')
            $image = Get-LoginTraceImage $start $PackageRoot
            "LOGIN_TRACE utc=$stamp image_root=$image chain=$chain"
        }
    }
}
