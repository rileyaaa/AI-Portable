# One invocation selects exactly one adapter. No provider state or lock here.
$env:PSModulePath = [IO.Path]::Combine($PSHOME, 'Modules')
$ErrorActionPreference = 'Stop'
$forward = @($args)
$picker = ($forward.Count -eq 0)
$provider = 'codex'
if ($picker) {
    do {
        Write-Host "`n========== AI Portable =========="
        Write-Host '[1] OpenAI Codex'
        Write-Host '[2] Google Antigravity'
        Write-Host '[G] Google 设置与历史会话'
        Write-Host '[0] 退出'
        $answer = Read-Host '请选择'
        if ($null -eq $answer) { exit 0 }
        # Accept the Chinese IME's full-width versions of these picker keys only.
        $answer = $answer.Trim().Replace('０','0').Replace('１','1').Replace('２','2').Replace('Ｇ','G').Replace('ｇ','g')
        if ($answer -eq '0') { exit 0 }
    } until ($answer -in @('1','2','G'))
    if ($answer -in @('2','G')) { $provider = 'antigravity' }
    if ($answer -eq 'G') { $forward = @('--antigravity-menu') }
} elseif ($forward[0] -in @('--codex','--antigravity')) {
    $provider = $forward[0].Substring(2).ToLowerInvariant()
    $forward = @($forward | Select-Object -Skip 1)
}

if (!$picker -and $provider -eq 'codex' -and $forward.Count -ge 1 -and $forward[0] -ceq '--repair-moved-session') {
    $id = [Guid]::Empty
    if ($forward.Count -ne 3 -or $forward[1] -cnotin @('preview','apply','undo') -or
        -not [Guid]::TryParseExact($forward[2], 'D', [ref]$id)) {
        Write-Host '用法：启动AI.bat --codex --repair-moved-session preview|apply|undo <ID>' -ForegroundColor Yellow
        exit 2
    }
    $repair = Join-Path $PSScriptRoot 'tool/codex-repair-resume.py'
    $python = Join-Path $PSScriptRoot 'tool/python/python.exe'
    foreach ($entry in @($repair, $python)) {
        $leaf = Get-Item -LiteralPath $entry -Force
        if ($leaf.PSIsContainer -or $leaf.LinkType -or ([string]$leaf.Mode).Contains('l')) {
            throw 'Unsafe package repair entry.'
        }
        for ($check = $entry; $check; $check = [IO.Path]::GetDirectoryName($check)) {
            $node = Get-Item -LiteralPath $check -Force
            if (($node.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Unsafe repair bootstrap path.' }
        }
    }
    if ((Get-FileHash -LiteralPath $repair -Algorithm SHA256).Hash.ToLowerInvariant() -cne 'c818bc960d2bc31f152eb6e5ed6d6864b2b203ad554f7667b05531cb95faa8a8') {
        throw 'Portable index repair failed its source digest check.'
    }
    & $python -I -B -S -X utf8 $repair $forward[1] ($id.ToString('D'))
    exit $LASTEXITCODE
}
$PortableAISharedPicker = $picker -and $provider -eq 'codex'
$adapter = Join-Path $PSScriptRoot "run-$provider.ps1"
$item = Get-Item -LiteralPath $adapter -Force
if ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    ([string]$item.Mode).Contains('l')) { throw 'Unsafe AI adapter.' }
# Windows PowerShell 5.1 -File otherwise reports 0 for Ctrl+C, even
# when the adapter did not finish. Only fix explicit commands in our own host.
$codexNativeStart = 0
if ($provider -eq 'codex') {
    # The launcher strips these prefix switches before handing native args
    # to Codex. Match the task command without changing its actual argv.
    while ($codexNativeStart -lt $forward.Count) {
        $token = [string]$forward[$codexNativeStart]
        if ($token -eq '--portable-auth' -and $codexNativeStart + 1 -lt $forward.Count) {
            $codexNativeStart += 2
        } elseif ($token -eq '--portable-extensions' -or
                  $token.StartsWith('--portable-auth=', [StringComparison]::OrdinalIgnoreCase)) {
            $codexNativeStart++
        } else { break }
    }
}
$codexNonInteractiveTask = $provider -eq 'codex' -and $codexNativeStart -lt $forward.Count -and
    $forward[$codexNativeStart] -cin @('exec','e','review')
$googleOfflineCheck = $provider -eq 'antigravity' -and $forward.Count -eq 1 -and $forward[0] -ceq '--antigravity-check'
$googleManualLogin = $provider -eq 'antigravity' -and $forward.Count -in @(1,2) -and
    $forward[0] -ceq 'login' -and ($forward.Count -eq 1 -or $forward[1] -ceq '--no-browser')
$codexAccountLogin = $provider -eq 'codex' -and $forward.Count -in @(1,2) -and
    $forward[0] -ceq 'login' -and ($forward.Count -eq 1 -or $forward[1] -ceq '--device-auth')
$ownsCancelableFileHost = $false
if (!$picker -and ($codexNonInteractiveTask -or $googleManualLogin -or $googleOfflineCheck -or $codexAccountLogin)) {
    $hostArguments = [Environment]::GetCommandLineArgs()
    for ($i = 1; $i -lt ($hostArguments.Length - 1); $i++) {
        if ($hostArguments[$i] -ieq '-NoExit') { break }
        if ($hostArguments[$i] -ieq '-File') {
            try { $ownsCancelableFileHost = [IO.Path]::GetFullPath($hostArguments[$i + 1]) -ieq $PSCommandPath }
            catch [ArgumentException] {}
            break
        }
    }
}
$global:LASTEXITCODE = 0
$adapterCompleted = $false
$adapterFailed = $false
try {
    & $adapter @forward
    $adapterCompleted = $true
} catch {
    $adapterFailed = $true
    throw
} finally {
    if ($ownsCancelableFileHost -and !$adapterCompleted -and !$adapterFailed) {
        # An externally stopped runspace skips catch and the final 'exit'.
        # This is only our -File process, after the adapter's cleanup unwinds.
        [Environment]::Exit(130)
    }
}
# Ctrl+C or an explicit provider cancellation is Back in the menu, not a failure.
# Explicit CLI invocations still return the real cancellation status to scripts.
if ($picker -and $LASTEXITCODE -eq 130) { exit 80 }
# A busy Google window is not a failed startup; the same picker can open Codex.
if ($picker -and $provider -eq 'antigravity' -and $LASTEXITCODE -eq 81) { exit 80 }
$googleMenu = $provider -eq 'antigravity' -and $forward.Count -eq 1 -and $forward[0] -ceq '--antigravity-menu'
if ($LASTEXITCODE -eq 80 -and !$picker -and (!$forward.Count -or $googleMenu)) { exit 0 }
exit $LASTEXITCODE
