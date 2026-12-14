param([Parameter(Mandatory = $true)][string]$Probe)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ([Environment]::OSVersion.Platform -ne 'Win32NT' -or -not [Environment]::Is64BitProcess) {
    throw 'Require native Windows x64 PowerShell'
}
$Probe = (Resolve-Path -LiteralPath $Probe).ProviderPath
$exe = [IO.BinaryReader]::new([IO.File]::OpenRead($Probe))
try {
    if ($exe.ReadUInt16() -ne 0x5a4d) { throw 'Missing executable header' }
    $exe.BaseStream.Position = 0x3c
    $offset = $exe.ReadInt32()
    $exe.BaseStream.Position = $offset
    if ($exe.ReadUInt32() -ne 0x4550 -or $exe.ReadUInt16() -ne 0x8664) { throw 'Expected PE x64' }
} finally {
    $exe.Dispose()
}
Write-Host "Test-only PE x64: $((Get-FileHash -LiteralPath $Probe -Algorithm SHA256).Hash)"

# Load only the real child-environment builders. Do not run the launcher,
# bypass its product pin checks, start a browser or initialize user state.
$launcher = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../run-codex.ps1')).ProviderPath
$parseErrors = $null
$tokens = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($launcher, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Launcher parse failed' }
foreach ($name in 'Get-CodexTrustedWindowsRoot', 'Reset-CodexTrustedSystemEnvironment',
    'Set-ProcessEnvironmentValue', 'Get-PortableFixedChildEnvironmentNames',
    'Get-ConfiguredHeaderEnvironmentVariableNames', 'Set-CodexChildPortableEnvironment') {
    $found = @($ast.FindAll({
        param($n)
        $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq $name
    }, $false))
    if ($found.Count -ne 1) { throw "Missing or ambiguous launcher helper: $name" }
    . ([scriptblock]::Create($found[0].Extent.Text))
}
$PortableWindowsRoot = Get-CodexTrustedWindowsRoot
$PortablePsModules = $null
$flag = 'CODEX_PORTABLE_MANUAL_LOGIN'
if (Get-ChildItem Env: | Where-Object Name -Match '^(CODEX_|OPENAI_)') { throw 'Expected a clean runner' }
$env:PORTABLE_PROBE_PARENT_ONLY = '1'

function Start-Fixture([string]$Mode) {
    $dir = Join-Path $env:RUNNER_TEMP ([Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($dir)
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Probe
    $info.UseShellExecute = $false
    $info.WorkingDirectory = $dir
    $info.Arguments = $Mode
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    Set-CodexChildPortableEnvironment -ProcessStartInfo $info
    foreach ($key in 'CODEX_HOME', 'HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'TMPDIR') {
        Set-ProcessEnvironmentValue $info $key $dir
    }
    # This is an explicit opt-in in the fixture, not a change to the launcher.
    if ($Mode -ne 'default') {
        $value = @{ manual = '1'; off = '0'; invalid = 'false' }[$Mode]
        Set-ProcessEnvironmentValue $info $flag $value
    }
    return [Diagnostics.Process]::Start($info)
}

function Assert-Ready($Child, [string]$Mode) {
    $expected = if ($Mode -eq 'manual') { 0 } else { 6 }
    $line = $Child.StandardOutput.ReadLineAsync()
    if (-not $line.Wait(30000) -or
        $line.Result -cne "READY $Mode pid=$($Child.Id) frames=10 links=10 callbacks=$expected") {
        throw "Native probe failed or timed out ($Mode); child output withheld"
    }
    $Child.Refresh()
    if ($Child.HasExited -or $Child.MainWindowHandle -ne [IntPtr]::Zero) { throw "Unexpected window or exit: $Mode" }
    Write-Host "PASS $Mode pid=$($Child.Id) frames=10 links=10 browser-callbacks=$expected"
}

function Complete-Fixture($Child) {
    # Use a fixed wire format rather than the runner console's text encoding.
    $pipe = $Child.StandardInput.BaseStream
    $end = [Text.Encoding]::ASCII.GetBytes("finish" + [char]10)
    $pipe.Write($end, 0, $end.Length)
    $pipe.Flush()
    if (-not $Child.WaitForExit(10000)) { throw "Probe timeout: PID $($Child.Id)" }
    if ($Child.ExitCode -ne 0) {
        throw "Native probe failed: PID $($Child.Id), exit $($Child.ExitCode); child output withheld"
    }
    $done = $Child.StandardOutput.ReadLine()
    if ($done -cnotin @("DONE pid=$($Child.Id) wire=ascii", "DONE pid=$($Child.Id) wire=bom")) {
        throw 'Missing end-of-probe receipt; child output withheld'
    }
    Write-Host $done
    if ($Child.StandardOutput.ReadToEnd().Length -ne 0 -or $Child.StandardError.ReadToEnd().Length -ne 0) {
        throw 'Unexpected native probe output; child output withheld'
    }
}

function Test-Pair([string]$First, [string]$Second) {
    $a = $null
    $b = $null
    try {
        $a = Start-Fixture $First
        $b = Start-Fixture $Second
        if ($a.Id -eq $b.Id) { throw 'Expected distinct processes' }
        Assert-Ready $a $First
        Assert-Ready $b $Second
        Complete-Fixture $a
        if ($b.HasExited) { throw "Exit of $First also stopped $Second" }
        Complete-Fixture $b
        if (Test-Path "Env:$flag") { throw 'Child setting leaked to parent' }
        Write-Host "PASS pair $First + $Second; separate windows-free processes and independent exit"
    } finally {
        foreach ($child in $a, $b) {
            if ($null -ne $child) {
                if (-not $child.HasExited) { $child.StandardInput.Close() }
                $child.Dispose()
            }
        }
    }
}

Test-Pair manual default
Test-Pair off manual
Test-Pair manual invalid
Write-Host 'PASS: 60 login links and frame requests; 30 opt-in without callbacks, 18 positive-control callbacks, 3 pairs'
Write-Host 'Synthetic issuer and inert callbacks only; not the packaged client, a live account, or an interactive desktop.'
