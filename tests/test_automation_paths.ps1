# Offline production-helper tests; complete cleanup only in a disposable, verified CI ZIP.
param([string]$VerifiedDisposablePackage = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'tool/automation/portable-automation.ps1')
$scratch = New-AutomationDirectory -Root $root -Path (Join-Path $root 'tmp')
$fixture = New-AutomationDirectory -Root $root -Path (Join-Path $scratch ('automation-ps-' + [Guid]::NewGuid().ToString('N')))
function Assert-Test([bool]$Condition, [string]$Message) { if (-not $Condition) { throw $Message } }
try {
    $session = New-AutomationDirectory -Root $root -Path (Join-Path $fixture 'session')
    $executable = Join-Path $fixture 'synthetic.exe'
    [IO.File]::WriteAllText($executable, 'Fixture only; never executable.')
    $start = New-AutomationStartInfo -Root $root -FilePath $executable -WorkingDirectory $fixture -Arguments @('space and 中文', 'quote"slash\', '') -SessionDirectory $session
    foreach ($name in @('HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP','TMPDIR','PROGRAMDATA','ALLUSERSPROFILE','PUBLIC','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME','XDG_STATE_HOME')) {
        Assert-Test ($start.EnvironmentVariables[$name] -ceq $session) "Child $name must use owned package state."
    }
    Assert-Test (-not $start.UseShellExecute) 'Shell execution must be disabled.'
    Assert-Test (-not $start.EnvironmentVariables.ContainsKey('NODE_OPTIONS')) 'Host code injection must not be inherited.'
    Assert-Test ($start.Arguments.Contains('""')) 'Empty CRT argument must be retained.'
    Write-Output 'PASS isolated child environment and quoted arguments'
    foreach ($bad in @((Join-Path $fixture '../escape'), (Split-Path -Parent $root))) {
        $threw = $false
        try { $null = Assert-AutomationPath -Root $fixture -Path $bad -Directory -MayNotExist } catch { $threw = $true }
        Assert-Test $threw 'Traversal/outside paths must be refused.'
    }
    Write-Output 'PASS lexical package boundary'
    $hard = Join-Path $fixture 'hard.exe'
    $null = New-Item -ItemType HardLink -Path $hard -Target $executable
    $threw = $false
    try { $null = Assert-AutomationPath -Root $root -Path $hard } catch { $threw = $true }
    Assert-Test $threw 'Hardlinked code input must be refused.'
    Write-Output 'PASS hardlinked executable rejection'
    $tree = New-AutomationDirectory -Root $root -Path (Join-Path $fixture 'browser-tree')
    $subtree = New-AutomationDirectory -Root $root -Path (Join-Path $tree 'ordinary')
    [IO.File]::WriteAllText((Join-Path $subtree 'payload.txt'), 'synthetic')
    Assert-AutomationTree -Root $root -Path $tree
    $linked = Join-Path $tree 'linked'
    $linkType = 'SymbolicLink'
    if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) { $linkType = 'Junction' }
    $null = New-Item -ItemType $linkType -Path $linked -Target $session
    $script:enumeratedLinkedDirectory = $false
    function Get-ChildItem {
        param([string]$LiteralPath, [switch]$Force)
        if ($LiteralPath -eq $linked) { $script:enumeratedLinkedDirectory = $true }
        Microsoft.PowerShell.Management\Get-ChildItem -LiteralPath $LiteralPath -Force:$Force
    }
    try {
        $threw = $false
        try { Assert-AutomationTree -Root $root -Path $tree } catch { $threw = $true }
        Assert-Test $threw 'Existing browser links must be refused.'
        Assert-Test (-not $script:enumeratedLinkedDirectory) 'Do not enumerate a linked target before refusing it.'
    } finally {
        Remove-Item Function:Get-ChildItem
        Remove-Item -LiteralPath $linked -Force
    }
    Write-Output 'PASS browser tree checked before linked subtree enumeration'
    $owned = New-AutomationDirectory -Root $root -Path (Join-Path $fixture 'cleanup')
    [IO.File]::WriteAllText((Join-Path $owned 'owned.txt'), 'synthetic')
    Remove-AutomationSession -Root $root -Path $owned
    Assert-Test (-not [IO.Directory]::Exists($owned)) 'Owned session must be removed.'
    Assert-Test ([IO.File]::Exists($executable)) 'Cleanup must preserve other fixture data.'
    $threw = $false
    try { Remove-AutomationSession -Root $root -Path $scratch } catch { $threw = $true }
    Assert-Test $threw 'Shared temporary root must never be deleted.'
    Write-Output 'PASS owned session cleanup and shared-root protection'
    # Reuse state across tasks, but never share it with a simultaneous browser or cleaner.
    $browserLock = Open-AutomationBrowserLock -Root $fixture
    try {
        $state = Initialize-AutomationBrowserState -Root $fixture
        $stateFile = Join-Path $state.profile 'synthetic-state.txt'
        [IO.File]::WriteAllText($stateFile, 'retained between tasks')
        $second = Initialize-AutomationBrowserState -Root $fixture
        Assert-Test ($state.profile -ceq $second.profile) 'Sequential browser tasks must reuse one profile.'
        Assert-Test ([IO.File]::ReadAllText($stateFile) -ceq 'retained between tasks') 'Initializing the next task must retain data.'
        foreach ($name in @('profile','cache','crashes','downloads','runtime')) {
            Assert-Test ([IO.Directory]::Exists($state.$name)) "Persistent browser $name must be under cache/browser."
        }
        $threw = $false
        try { $unexpected = Open-AutomationBrowserLock -Root $fixture; $unexpected.Dispose() } catch { $threw = $true }
        Assert-Test $threw 'A second browser must not open an active profile.'
        # Use the production Python lock implementation and real filesystem locks
        # on the disposable fixture, without running a cleanup or browser process.
        $lockProbe = Join-Path $fixture 'audit-browser-lock.py'
        $probeSource = @'
from pathlib import Path
import runpy
import sys

module = runpy.run_path(sys.argv[1])
try:
    with module["package_locks"](Path(sys.argv[2])):
        print("CLEANUP_LOCKS_HELD", flush=True)
        sys.stdin.readline()
except (module["Stop"], OSError) as error:
    module["stopped"](error)
    raise SystemExit(17)
'@
        [IO.File]::WriteAllText($lockProbe, $probeSource, [Text.UTF8Encoding]::new($false))
        $python = Join-Path $root 'tool/python/python.exe'
        $scriptPath = Join-Path $root 'tool/portable-reset.py'
        $lockStart = New-AutomationStartInfo -Root $root -FilePath $python -WorkingDirectory $fixture -SessionDirectory $session -CaptureOutput -Arguments @('-I','-B','-X','utf8',$lockProbe,$scriptPath,$fixture)
        $attempt = [Diagnostics.Process]::Start($lockStart)
        try {
            $attempt.StandardInput.Close()
            $result = $attempt.StandardOutput.ReadToEndAsync()
            if (-not $attempt.WaitForExit(15000)) { $attempt.Kill(); throw 'Cleanup lock rejection timed out.' }
            Assert-Test ($attempt.ExitCode -eq 17 -and $result.Result -match 'CLEANUP_STOPPED stage=LOCK_BROWSER') 'Actual cleanup guard must refuse an active browser session.'
        } finally { $attempt.Dispose() }
        Assert-Test ([IO.File]::Exists($stateFile)) 'A rejected cleanup must retain the profile.'
    } finally { $browserLock.Dispose() }
    $cleanup = [Diagnostics.Process]::Start($lockStart)
    try {
        $ready=$cleanup.StandardOutput.ReadLineAsync()
        Assert-Test ($ready.Wait(15000) -and $ready.Result -ceq 'CLEANUP_LOCKS_HELD') 'Production cleanup never acquired its locks.'
        $threw = $false
        try { $unexpected = Open-AutomationBrowserLock -Root $fixture; $unexpected.Dispose() } catch { $threw = $true }
        Assert-Test $threw 'A browser must not start during cache cleanup.'
    } finally {
        $cleanup.StandardInput.Close()
        if (-not $cleanup.WaitForExit(10000)) { $cleanup.Kill() }
        $cleanup.Dispose()
    }
    $stateLockPath = Join-Path $fixture '.codex-browser.instance.lock'
    Remove-Item -LiteralPath $stateLockPath -Force
    $null = New-Item -ItemType HardLink -Path $stateLockPath -Target $stateFile
    $threw = $false
    try { $unexpected = Open-AutomationBrowserLock -Root $fixture; $unexpected.Dispose() } catch { $threw = $true }
    Assert-Test $threw 'Hardlinked browser lock files must be refused before opening.'
    Remove-Item -LiteralPath $stateLockPath -Force
    $unsafeRoot = New-AutomationDirectory -Root $fixture -Path (Join-Path $fixture 'unsafe-root')
    $unsafeCache = Join-Path $unsafeRoot 'cache'
    $null = New-Item -ItemType $linkType -Path $unsafeCache -Target $session
    try {
        $threw = $false
        try { $null = Initialize-AutomationBrowserState -Root $unsafeRoot } catch { $threw = $true }
        Assert-Test $threw 'Linked browser state ancestors must be refused before creating children.'
        Assert-Test (-not [IO.Directory]::Exists((Join-Path $session 'browser'))) 'State initialization must not follow a linked ancestor.'
    } finally { Remove-Item -LiteralPath $unsafeCache -Force }
    Write-Output 'PASS persistent browser data, browser/cleanup mutual exclusion and unsafe state rejection'
    if ($VerifiedDisposablePackage) {
        # This second phase deliberately uses a freshly extracted complete ZIP.
        # Never run a destructive reset in a real installed package or source tree.
        Assert-Test ($env:GITHUB_ACTIONS -ceq 'true' -and $env:OS -eq 'Windows_NT' -and
            -not [string]::IsNullOrWhiteSpace($env:RUNNER_TEMP)) 'Complete browser/reset integration is for disposable Windows CI only.'
        $qaRoot = Assert-AutomationPath -Root $env:RUNNER_TEMP -Path $VerifiedDisposablePackage -Directory
        Assert-Test ($qaRoot -ine [IO.Path]::GetFullPath($env:RUNNER_TEMP)) 'Cleanup fixture must be a child of Runner.Temp.'
        $qaWork = New-AutomationDirectory -Root $qaRoot -Path (Join-Path $qaRoot 'work')
        $qaHome = New-AutomationDirectory -Root $qaRoot -Path (Join-Path $qaRoot 'home')
        $qaAuth = Join-Path $qaHome 'auth.json'
        $qaNote = Join-Path $qaWork 'cleanup-browser-fixture.txt'
        $qaCleaner = Assert-AutomationPath -Root $qaRoot -Path (Join-Path $qaRoot '清理缓存.bat')
        $systemCmd = Join-Path ([Environment]::SystemDirectory) 'cmd.exe'
        function Invoke-QaCleaner([string[]]$Options) {
            # Use the same shipped entry, working directory and guard checks
            # as the real user and the existing factory-reset Windows suite.
            Push-Location -LiteralPath $qaRoot
            try {
                $ErrorActionPreference = 'Continue'
                $lines = @(& $systemCmd /d /v:off /c (Split-Path -Leaf $qaCleaner) @Options 2>&1 |
                    ForEach-Object { [string]$_ })
                $code = $LASTEXITCODE
                return [pscustomobject]@{ Code=$code; Text=($lines -join "`n") }
            } finally { Pop-Location }
        }
        function Report-QACleanStatus($Result, [string]$Purpose) {
            $marks = [regex]::Matches($Result.Text, 'CLEANUP_[A-Z_]+(?: stage=[A-Z_]+)?') |
                ForEach-Object {$_.Value}
            Write-Output ("QA_CLEANUP_RECEIPT " + $Purpose + " rc=" + $Result.Code + " " + ($marks -join ','))
        }
        Assert-Test (-not (Test-Path -LiteralPath $qaAuth) -and -not (Test-Path -LiteralPath $qaNote) -and
            -not (Test-Path -LiteralPath (Join-Path $qaRoot 'cache/browser'))) 'Complete QA requires a pristine portable package.'
        [IO.File]::WriteAllText($qaNote, 'synthetic work')
        [IO.File]::WriteAllText($qaAuth, '{"synthetic":true}')
        $qaLock = Open-AutomationBrowserLock -Root $qaRoot
        try {
            $qaState = Initialize-AutomationBrowserState -Root $qaRoot
            $qaStateFile = Join-Path $qaState.profile 'synthetic-state.txt'
            [IO.File]::WriteAllText($qaStateFile, 'retained between tasks')
            $rejected = Invoke-QaCleaner @('-WhatIf')
            Report-QACleanStatus $rejected 'active-browser'
            Assert-Test ($rejected.Code -eq 2 -and $rejected.Text -match 'CLEANUP_STOPPED stage=LOCK_BROWSER') 'Complete cleanup must reject the active browser lock.'
            Assert-Test ([IO.File]::Exists($qaStateFile)) 'Rejected full cleanup must retain browser state.'
        } finally { $qaLock.Dispose() }
        $preview = Invoke-QaCleaner @('-WhatIf')
        Report-QACleanStatus $preview 'browser-closed'
        Assert-Test ($preview.Code -eq 0 -and $preview.Text -match 'CLEANUP_PREVIEW' -and
            $preview.Text -match 'cache/browser/profile/synthetic-state\.txt' -and
            $preview.Text -notmatch 'cleanup-browser-fixture\.txt|home/auth\.json') 'Confirmed intent: preview must plan stale browser cleanup but preserve work and AI authentication.'
        $declined = Invoke-QaCleaner @('-CleanAll','-PreserveWork','-Yes')
        Report-QACleanStatus $declined 'legacy-yes'
        Assert-Test ($declined.Code -eq 0 -and $declined.Text -match 'CLEANUP_CANCELLED') 'A historical -Yes must not authorize a destructive reset.'
        Assert-Test ([IO.File]::ReadAllText($qaStateFile) -ceq 'retained between tasks') 'Preview or cancellation changed browser state.'
        Assert-Test ([IO.File]::ReadAllText($qaNote) -ceq 'synthetic work') 'Preview or cancellation changed work.'
        Assert-Test ([IO.File]::ReadAllText($qaAuth) -ceq '{"synthetic":true}') 'Preview or cancellation changed Codex authentication.'
        Write-Output 'PASS complete Windows cache preview, lock guard, and explicit-reset cancellation'
    } else { Write-Output 'SKIP complete cache-cleaner execution: pass a disposable Windows CI ZIP explicitly' }
    foreach ($name in @('desktop.ps1','desktop-worker.ps1','start-browser.ps1')) {
        $callArguments = @{}
        if ($name -ne 'start-browser.ps1') { $callArguments['TargetProcessId'] = 123456 }
        $threw = $false
        try { & (Join-Path $root ('tool/automation/' + $name)) @callArguments }
        catch { $threw = $_.Exception.Message -match 'task|TaskAuthorized' }
        Assert-Test $threw "Unselected entry must reject before UI/process work: $name"
    }
    Write-Output 'PASS task selection gates before process work'
    foreach ($name in @('desktop.ps1','desktop-worker.ps1','start-browser.ps1','install-browser.ps1','portable-automation.ps1')) {
        $tokens=$null; $errors=$null
        $null = [Management.Automation.Language.Parser]::ParseFile((Join-Path $root ('tool/automation/' + $name)),[ref]$tokens,[ref]$errors)
        Assert-Test ($errors.Count -eq 0) "Production script must parse: $name"
    }
    Write-Output 'PASS all automation PowerShell scripts parse'
} finally {
    Remove-Item -LiteralPath $fixture -Recurse -Force
}
