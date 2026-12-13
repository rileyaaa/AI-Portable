# Lab only: disposable readback from check_ai_parallel.py, never the user's profile.
param([Parameter(Mandatory=$true)][string]$Package, [Parameter(Mandatory=$true)][string]$Lab,
      [Parameter(Mandatory=$true)][ValidateSet('create','reopen','clear','verify')][string]$Phase)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -cne 'true' -or -not $env:RUNNER_TEMP -or
    $Package -cne (Join-Path $env:RUNNER_TEMP '双开 验收\AI-Portable') -or
    $Lab -cne (Join-Path $Package 'tmp\http-probe') -or
    -not (Test-Path -LiteralPath (Join-Path $Lab 'synthetic-only') -PathType Leaf)) {
    throw 'Expected a new Windows runner smoke-test copy.'
}
. (Join-Path $Package 'tool\automation\portable-automation.ps1')
$locks = @()
try {
    foreach ($name in @('.codex-portable.instance.lock','.antigravity.instance.lock')) {
        $lock = Assert-AutomationPath -Root $Package -Path (Join-Path $Package $name)
        $locks += [IO.File]::Open($lock, 'Open', 'ReadWrite', 'None')
    }
    $locks += Open-AutomationBrowserLock -Root $Package
    $state = Initialize-AutomationBrowserState -Root $Package
    foreach ($relative in @('tmp\http-probe','b01','tool\automation\playwright\node_modules')) {
        Assert-AutomationTree -Root $Package -Path (Join-Path $Package $relative)
    }
    Initialize-AutomationSupervisor -Root $Package
    $node = Join-Path $Package 'tool\node\node.exe'
    $argsList = @((Join-Path $Lab 'probe.cjs'), $Package, $Phase)
    $start = New-AutomationStartInfo -Root $Package -FilePath $node -WorkingDirectory $Lab -Arguments $argsList -SessionDirectory $state.runtime -CaptureOutput
    $result = Invoke-PortableProcess -StartInfo $start -PackageRoot $Package -TimeoutMs 90000
    if ($result.ExitCode -ne 0) { throw ('Isolated cache probe failed: ' + $result.ExitCode) }
} finally {
    foreach ($lock in $locks) { $lock.Dispose() }
}
