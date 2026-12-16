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
$adapter = Join-Path $PSScriptRoot "run-$provider.ps1"
$item = Get-Item -LiteralPath $adapter -Force
if ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    ([string]$item.Mode).Contains('l')) { throw 'Unsafe AI adapter.' }
$global:LASTEXITCODE = 0
& $adapter @forward
# Ctrl+C or an explicit provider cancellation is Back in the menu, not a failure.
# Explicit CLI invocations still return the real cancellation status to scripts.
if ($picker -and $LASTEXITCODE -eq 130) { exit 80 }
# A busy Google window is not a failed startup; the same picker can open Codex.
if ($picker -and $provider -eq 'antigravity' -and $LASTEXITCODE -eq 81) { exit 80 }
$googleMenu = $provider -eq 'antigravity' -and $forward.Count -eq 1 -and $forward[0] -ceq '--antigravity-menu'
if ($LASTEXITCODE -eq 80 -and !$picker -and (!$forward.Count -or $googleMenu)) { exit 0 }
exit $LASTEXITCODE
