# ============================================================
# [codex-clean-cache] AI Portable - 缓存 / 运行残留清理脚本
# 按发布包清单还原。默认保留工作区、插件及技能。仅本机终端明确确认后修改。
# 参数：-CleanSkills -CleanWork -CleanPlugins -CleanAll -Preserve* -WhatIf -Yes
# ============================================================
param(
    [switch]$WhatIf,
    [switch]$Yes,
    [switch]$PreserveSkills,
    [switch]$PreserveWork,
    [switch]$PreservePlugins,
    [switch]$CleanSkills,
    [switch]$CleanWork,
    [switch]$CleanPlugins,
    [switch]$CleanAll,
    [switch]$InteractiveMode
)
$ErrorActionPreference = 'Stop'
# Cleanup needs no persistent module-analysis cache; the BAT sets NUL before WinPS starts.
$env:PSModuleAnalysisCachePath = 'NUL'
$Root = $PSScriptRoot
# Reject a linked package ancestor before checking markers or opening either lock.
$bootstrapAncestors = New-Object System.Collections.Stack
$bootstrapCursor = [IO.Path]::GetFullPath($PSCommandPath)
while ($bootstrapCursor) {
    $bootstrapAncestors.Push($bootstrapCursor)
    $bootstrapParent = Split-Path -Parent $bootstrapCursor
    if ($bootstrapParent -eq $bootstrapCursor) { break }
    $bootstrapCursor = $bootstrapParent
}
while ($bootstrapAncestors.Count -gt 0) {
    $bootstrapItem = Get-Item -LiteralPath $bootstrapAncestors.Pop() -Force -ErrorAction Stop
    if (($bootstrapItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        ($bootstrapItem.PSObject.Properties['LinkType'] -and $bootstrapItem.LinkType) -or
        (-not $bootstrapItem.PSIsContainer -and ([string]$bootstrapItem.Mode).Contains('l'))) {
        throw '缓存清理入口及其祖先目录不能是 hardlink/reparse/link。'
    }
}

foreach ($g in @('run-ai.ps1', 'run-codex.ps1', 'env.ps1')) {
    if (-not (Test-Path -LiteralPath (Join-Path $Root $g))) {
        Write-Host "[安全终止] 当前目录不像 AI 便携包（缺少 $g），未删除任何文件。" -ForegroundColor Red
        exit 1
    }
}


$FactoryDigest = '@@FACTORY_SHA@@'
$Bootstrap = @{
# @@BOOTSTRAP@@
}
if ($FactoryDigest -notmatch '^[a-f0-9]{64}$' -or
    -not $Bootstrap.ContainsKey('tool/portable-reset.py') -or
    -not $Bootstrap.ContainsKey('tool/python/python.exe')) {
    throw 'CLEANUP_NOT_PACKAGED: 请使用完整发布包，拒绝从源码目录清理。'
}
if ($args.Count -or ($CleanWork -and $PreserveWork) -or
    ($CleanSkills -and $PreserveSkills) -or ($CleanPlugins -and $PreservePlugins)) {
    throw 'CLEANUP_ARGUMENTS: 未知或冲突的选项。'
}
# Never dot-source user settings, launcher hooks or code found in a cache.
$Held = New-Object 'System.Collections.Generic.List[System.IO.FileStream]'
$code = 1
try {
    foreach ($dir in @('tool','tool/python','tool/python/Lib','tool/python/Lib/site-packages')) {
        $item = Get-Item -LiteralPath (Join-Path $Root $dir) -Force -ErrorAction Stop
        if (-not $item.PSIsContainer -or $item.LinkType -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'CLEANUP_UNSAFE_RUNTIME' }
    }
    # Do not allow pre-start .pth files, sitecustomize hooks or replacement
    # Python loaders to run before the inventory is checked. Keep this process local.
    $env:SETUPTOOLS_USE_DISTUTILS = 'stdlib'
    foreach ($relativeDir in @('tool/python', 'tool/python/Lib/site-packages')) {
        $path = Join-Path $Root $relativeDir
        foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($path)) {
            $child = [IO.Path]::GetFileName($entry)
            $relative = "$relativeDir/$child"
            if ($Bootstrap.ContainsKey($relative)) { continue }
            if (($child -match '^(sitecustomize|usercustomize)(\.|$)|\.(?:_?pth)$') -or
                ($relativeDir -eq 'tool/python' -and
                 ($child -match '\.(?:py|pyc|pyd|dll|zip|exe)$' -or
                  (([IO.File]::GetAttributes($entry) -band [IO.FileAttributes]::Directory) -and
                   $child -notin @('Lib','Scripts','__pycache__'))))) {
                throw 'CLEANUP_UNSAFE_RUNTIME: Python 目录发现未知启动组件，请先核对完整包。'
            }
        }
    }
    foreach ($relative in $Bootstrap.Keys) {
        $path = Join-Path $Root $relative
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if ($item.PSIsContainer -or $item.LinkType -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'CLEANUP_UNSAFE_RUNTIME' }
        $stream = [IO.File]::Open($path, 'Open', 'Read', 'Read')
        $Held.Add($stream)
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $actual = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
        finally { $sha.Dispose() }
        if ($actual -ne $Bootstrap[$relative]) {
            throw "CLEANUP_BAD_RUNTIME: 运行组件已改变，请重新解压原始包：$relative"
        }
    }
    $python = Join-Path $Root 'tool/python/python.exe'
    $helper = Join-Path $Root 'tool/portable-reset.py'
    $flags = @($FactoryDigest)
    if ($WhatIf) { $flags += '--preview' }
    if ($CleanWork -or ($CleanAll -and -not $PreserveWork)) { $flags += '--work' }
    if ($CleanPlugins -or ($CleanAll -and -not $PreservePlugins)) { $flags += '--plugins' }
    if ($CleanSkills -or ($CleanAll -and -not $PreserveSkills)) { $flags += '--skills' }
    if ($PreserveWork) { $flags += '--keep-work' }
    if ($PreservePlugins) { $flags += '--keep-plugins' }
    if ($PreserveSkills) { $flags += '--keep-skills' }
    if ($InteractiveMode -or (-not $WhatIf -and -not $CleanAll -and -not $CleanWork -and
        -not $CleanSkills -and -not $CleanPlugins -and -not $PreserveWork -and
        -not $PreservePlugins -and -not $PreserveSkills)) { $flags += '--menu' }
    # A historical -Yes must never count as authorization for a factory reset.
    if ($Yes -and -not $WhatIf) { $flags += '--decline' }
    & $python -I -B -S -X utf8 $helper @flags
    $code = $LASTEXITCODE
} finally {
    foreach ($stream in $Held) { $stream.Dispose() }
}
exit $code
# AI_FACTORY_BASE64:@@FACTORY_DATA@@
