# Disposable Windows runner only. No event payloads or native output enter the log.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'test-login-trace.ps1')
. (Join-Path $PSScriptRoot 'login-trace.ps1')
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Collections.Concurrent;
public sealed class Probe : IDisposable {
    readonly FileSystemWatcher watcher;
    public readonly ConcurrentQueue<string> events = new ConcurrentQueue<string>();
    public volatile bool failed;
    string firstFailure;
    int failures;
    public Probe(string dir) {
        watcher = new FileSystemWatcher(dir);
        watcher.InternalBufferSize = 65536;
        watcher.IncludeSubdirectories = true;
        watcher.Created += Record;
        watcher.Changed += Record;
        watcher.Deleted += Record;
        watcher.Renamed += (s,e) => { events.Enqueue(e.OldFullPath); Record(s,e); };
        watcher.Error += (s,e) => RecordFailure(e);
        watcher.EnableRaisingEvents = true;
    }
    // Emit only a fixed category. Exception text and paths can contain user data.
    public void RecordFailure(ErrorEventArgs e) {
        Exception error = e == null ? null : e.GetException();
        string category = error is InternalBufferOverflowException ? "buffer_overflow"
                        : error is System.ComponentModel.Win32Exception ? "win32"
                        : error is IOException ? "io" : "unknown";
        System.Threading.Interlocked.CompareExchange(ref firstFailure, category, null);
        System.Threading.Interlocked.Increment(ref failures);
        failed = true;
    }
    public string FirstError { get { return firstFailure; } }
    public int Errors { get { return failures; } }
    public bool Listening { get { return watcher.EnableRaisingEvents; } }
    void Record(object sender, FileSystemEventArgs e) { events.Enqueue(e.FullPath); }
    public void Dispose() { watcher.Dispose(); }
}
'@
function Assert-HostObservation($Watchers) {
    $streams = @('control','profile','programdata')
    if ($Watchers.Count -ne $streams.Count) { throw 'Host observation incomplete: missing observer' }
    for ($i=0; $i -lt $streams.Count; $i++) {
        $probe = $Watchers[$i]
        if ($null -eq $probe) { throw "Host observation incomplete: missing $($streams[$i]) observer" }
        if ($probe.failed -or !$probe.Listening) {
            $cause = if ($probe.failed) { $probe.FirstError } else { 'not_listening' }
            throw "Host observation incomplete: stream=$($streams[$i]) cause=$cause errors=$($probe.Errors) events=$($probe.events.Count)"
        }
    }
}
$root = $env:AI_ROOT
$fake = Join-Path $env:RUNNER_TEMP ('host-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($fake)
$canary = Join-Path $fake 'control'
$watch = @()
try {
    foreach ($dir in @($fake,$env:USERPROFILE,$env:ProgramData)) {
        $watch += [Probe]::new($dir)
    }
    [IO.File]::WriteAllText($canary,'test')
    [IO.File]::Delete($canary)
    $bat = [string][char]0x542f + [char]0x52a8 + 'AI.bat'
    function Invoke-Managed([string]$command, [int]$expected, [string]$pattern='') {
        $si = New-Object Diagnostics.ProcessStartInfo
        $si.FileName = "$env:windir\System32\cmd.exe"
        $si.Arguments = "/d /c $bat $command"
        $si.WorkingDirectory = $root
        $si.UseShellExecute = $false
        $si.RedirectStandardInput = $si.RedirectStandardOutput = $si.RedirectStandardError = $true
        foreach ($key in 'HOME','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMDATA','TEMP','TMP','TMPDIR','CODEX_HOME','CODEX_SQLITE_HOME','GEMINI_HOME','XDG_CACHE_HOME','XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_STATE_HOME','ANTIGRAVITY_PORTABLE_HOME') {
            $si.EnvironmentVariables[$key] = $fake
        }
        $p = [Diagnostics.Process]::Start($si)
        try {
            $p.StandardInput.Close()
            $out = $p.StandardOutput.ReadToEndAsync()
            $err = $p.StandardError.ReadToEndAsync()
            if (!$p.WaitForExit(180000)) {
                taskkill /f /t /pid $p.Id | Out-Null
                throw "Timed out $command"
            }
            if (($expected -eq -1 -and !$p.ExitCode) -or ($expected -ge 0 -and $p.ExitCode -ne $expected) -or
                (($out.Result + $err.Result) -notmatch $pattern)) { throw "Unexpected result $command ($($p.ExitCode))" }
            Write-Host "PASS $command ($($p.ExitCode))"
        } finally { $p.Dispose() }
    }
    $runtime = Get-Content "$root\cores\codex\runtime-manifest.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    $lock = Get-Content "$root\cores\antigravity\antigravity-core.json" -Raw | ConvertFrom-Json
    Invoke-Managed '--codex --version' 0 ([regex]::Escape($runtime.version)+'(?![.0-9-])')
    Invoke-Managed '--antigravity --version' 0 ([regex]::Escape($lock.version)+'(?![.0-9-])')
    Invoke-Managed '--antigravity login --status' 1
    Invoke-Managed '--codex update' -1
    Invoke-Managed '--antigravity update' -1
    Invoke-Managed '--antigravity install' -1
    $probeId = 'google-proxy-' + [guid]::NewGuid().ToString('N')
    $observer = Register-WmiEvent -Query 'SELECT * FROM Win32_ProcessStartTrace' -SourceIdentifier $probeId
    $env:PROBE_EMPTY_HOME = $fake
    try {
        $baseline = Get-LoginTraceBaseline
        $observerSession = [Diagnostics.Process]::GetCurrentProcess().SessionId
        python -B -X utf8 ci/ai-windows/google-proxy.py
        $loginResult = $LASTEXITCODE
        Start-Sleep -Seconds 3
        $trace = @(Get-Event -SourceIdentifier $probeId | ForEach-Object { $_.SourceEventArgs.NewEvent })
        Get-LoginProcessTrace -Starts $trace -ObserverId $PID -Baseline $baseline -ObserverSession $observerSession -PackageRoot $root | ForEach-Object { Write-Host $_ }
        $starts = @($trace | ForEach-Object { $_.ProcessName })
        if (@($starts | Where-Object { $_ -eq 'agy.exe' }).Count -lt 3) { throw 'Incomplete Google process trace' }
        if ($starts -match '^(chrome|chromium|msedge|firefox|brave|opera|iexplore)[.]exe$') { throw 'Browser started during Google proxy test' }
        if (@($starts | Where-Object { $_ -eq 'codex.exe' }).Count -lt 2) { throw 'Incomplete Codex BAT process trace' }
        if ($loginResult) { throw 'Dual BAT login or Google proxy verification failed' }
        Write-Host 'PASS dual BAT and Google login proxy tests observed native starts without common browser starts'
    } finally {
        Remove-Item Env:PROBE_EMPTY_HOME
        Unregister-Event -SourceIdentifier $probeId
        Remove-Event -SourceIdentifier $probeId -ErrorAction SilentlyContinue
    }
    Invoke-Managed '--antigravity login --status' 1

    # Verify an inert display-only override survives CMD and both PowerShell stages.
    Invoke-Managed '--antigravity --settings "{\"showTips\":true}" --version' 0 ([regex]::Escape($lock.version)+'(?![.0-9-])')
    Invoke-Managed '--antigravity --settings "{\"historySize\":0}" --version' 2 '--settings'
    Invoke-Managed '--antigravity --project ci-project --continue' 2 'AGY-RESUME-EMPTY'
    Invoke-Managed '--antigravity --project ci-project --conversation fixture-session' 1
    Invoke-Managed '--antigravity --json-schema ../outside.json --version' 2
    Invoke-Managed '--antigravity --log-file ../outside.log --version' -1
    if (Test-Path (Join-Path $root 'outside.log')) { throw 'Escaped log path' }
    Start-Sleep -Milliseconds 800
    Assert-HostObservation $watch
    if ($watch[0].events.Count -lt 2 -or @($watch[0].events | Where-Object { $_ -ne $canary }).Count -or
        @(Get-ChildItem -Force -LiteralPath $fake).Count) { throw 'Inherited path write or missed control' }
    foreach ($obs in $watch[1..2]) {
        $outside = @($obs.events | Where-Object { !$_.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase) })
        $product = @($outside | Where-Object { $_ -match '(?i)\\[.]?(codex|agy|antigravity|gemini|openai|ai-portable|playwright|ms-playwright|npm-cache|\.npm)([-. \\]|$)' })
        Write-Host "Host notifications (all processes) $($outside.Count), matching product paths $($product.Count)"
        if ($product.Count) { throw 'Product path changed outside package' }
    }
    foreach ($file in $runtime.files.psobject.Properties) {
        if ((Get-FileHash -LiteralPath (Join-Path $root $file.Name)).Hash -ne $file.Value.sha256) { throw 'Runtime drift' }
    }
    if ((Get-FileHash "$root\cores\antigravity\agy.exe" -Algorithm SHA512).Hash -ne $lock.sha512) { throw 'Google runtime drift' }
    Assert-HostObservation $watch
    Write-Host 'PASS inherited paths, selected host directories and runtime integrity'
} finally {
    foreach ($probe in $watch) { $probe.Dispose() }
}
