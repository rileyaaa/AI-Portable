# ============================================================
# [codex-clean-cache] AI Portable - 缓存 / 运行残留清理脚本
# 默认只清可重建缓存；额外状态必须明确传入 Clean 开关。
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

function Resolve-FullPath([string]$Path) {
    return [IO.Path]::GetFullPath($Path).TrimEnd([IO.Path]::DirectorySeparatorChar)
}
function Test-IsUnderDirectory {
    param([string]$Path, [string]$Directory, [switch]$FailOnInspectionError)
    try {
        if ([string]::IsNullOrWhiteSpace($Path) -or [string]::IsNullOrWhiteSpace($Directory)) { return $false }
        $fullPath = Resolve-FullPath $Path
        $baseDir = Resolve-FullPath $Directory
        $sep = [IO.Path]::DirectorySeparatorChar
        $prefix = $baseDir + $sep
        if (-not $fullPath.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) -or
            $fullPath.Length -le $prefix.Length) { return $false }
        $baseAttributes = [IO.File]::GetAttributes($baseDir)
        if (($baseAttributes -band [IO.FileAttributes]::Directory) -eq 0 -or
            ($baseAttributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
        $current = $baseDir
        foreach ($segment in $fullPath.Substring($prefix.Length).Split($sep)) {
            if ([string]::IsNullOrWhiteSpace($segment)) { return $false }
            $current = Join-Path $current $segment
            try {
                if (([IO.File]::GetAttributes($current) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
            } catch [IO.FileNotFoundException] {
                # A missing candidate need not exist to be classified as lexical/package-local.
                return $true
            } catch [IO.DirectoryNotFoundException] {
                return $true
            }
        }
        return $true
    } catch {
        if ($FailOnInspectionError) { throw }
        return $false
    }
}
function Assert-PackagePath([string]$Path) {
    if (-not (Test-IsUnderDirectory -Path $Path -Directory $Root)) { throw "拒绝包外或包根路径：$Path" }
}

# 与启动器/账号检查共用包根独占文件锁：运行中的便携包不允许同时清缓存。
$CleanupPackageFileLock = $null
$CleanupBrowserFileLock = $null
$CleanupGoogleLock = $null
$CleanupPackageLockPath = Join-Path $Root '.codex-portable.instance.lock'
Assert-PackagePath $CleanupPackageLockPath
if (Test-Path -LiteralPath $CleanupPackageLockPath -PathType Leaf) {
    $lockItem = Get-Item -LiteralPath $CleanupPackageLockPath -Force -ErrorAction Stop
    $lockLinkTypeProperty = $lockItem.PSObject.Properties['LinkType']
    $lockLinkType = if ($null -ne $lockLinkTypeProperty) { [string]$lockLinkTypeProperty.Value } else { '' }
    if (($lockItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 -or
        $lockLinkType -eq 'HardLink' -or ([string]$lockItem.Mode).Contains('l')) {
        Write-Host "[安全终止] 包级锁文件是 hardlink/reparse/link；未清理任何文件。" -ForegroundColor Red
        exit 2
    }
}
try {
try {
    $CleanupPackageFileLock = [System.IO.File]::Open(
        $CleanupPackageLockPath,
        [System.IO.FileMode]::OpenOrCreate,
        [System.IO.FileAccess]::ReadWrite,
        [System.IO.FileShare]::None
    )
} catch {
    Write-Host "[安全终止] Codex 便携包正在运行，或无法安全创建包级锁文件；未清理任何文件。" -ForegroundColor Red
    exit 2
}
# Only maintenance holds both locks. Launchers never acquire each other's lock.
try {
    $googleLockPath = Join-Path $Root '.antigravity.instance.lock'
    Assert-PackagePath $googleLockPath
    if (Test-Path -LiteralPath $googleLockPath) {
        $item = Get-Item -LiteralPath $googleLockPath -Force -ErrorAction Stop
        if ($item.PSIsContainer -or $item.LinkType -or ([string]$item.Mode).Contains('l')) { throw 'Unsafe lock' }
    }
    $CleanupGoogleLock = [IO.File]::Open($googleLockPath, 'OpenOrCreate', 'ReadWrite', 'None')
} catch {
    Write-Host 'Antigravity 正在运行或状态锁不可用，未清理任何文件。' -ForegroundColor Red
    exit 2
}
# A browser task may run independently of Codex. Hold its own lock for the whole
# preview/cleanup operation so persistent profiles cannot be deleted during use.
try {
    $CleanupBrowserFileLock = & {
        param([string]$PackageRoot)
        $helper = Join-Path $PackageRoot 'tool\automation\portable-automation.ps1'
        # Inspect the complete helper ancestry before loading any project code.
        $ancestors = New-Object System.Collections.Stack
        $cursor = [IO.Path]::GetFullPath($helper)
        while ($cursor) {
            $ancestors.Push($cursor)
            $parent = Split-Path -Parent $cursor
            if ($parent -eq $cursor) { break }
            $cursor = $parent
        }
        while ($ancestors.Count -gt 0) {
            $item = Get-Item -LiteralPath $ancestors.Pop() -Force -ErrorAction Stop
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
                ($item.PSObject.Properties['LinkType'] -and $item.LinkType) -or
                (-not $item.PSIsContainer -and ([string]$item.Mode).Contains('l'))) {
                throw 'Browser cleanup helper path must not contain links.'
            }
        }
        if ($item.PSIsContainer) { throw 'Browser cleanup helper must be an ordinary file.' }
        # The child scope keeps helper StrictMode and functions out of this script.
        . $helper
        Open-AutomationBrowserLock -Root $PackageRoot
    } $Root
} catch {
    Write-Host '[安全终止] 浏览器正在运行，或浏览器状态锁/清理助手不安全；未清理任何文件。' -ForegroundColor Red
    exit 2
}
function Read-YesNo([string]$Prompt, [string]$Default = 'N') {
    while ($true) {
        $ans = ([string](Read-Host "$Prompt [Y/N，默认 $Default]")).Trim()
        if ([string]::IsNullOrWhiteSpace($ans)) { $ans = $Default }
        switch -Regex ($ans) {
            '^(y|yes|是)$' { return $true }
            '^(n|no|否)$' { return $false }
            default { Write-Host "输入无效，请输入 Y 或 N。" -ForegroundColor Yellow }
        }
    }
}

# 默认和交互双击都只选可重建缓存，不把普通确认变成状态重置。
# Preserve 开关仍能缩小同一范围的显式 Clean 请求。
$FullReset = [bool]$CleanAll
$PreserveSkills = [bool]$PreserveSkills -or -not ($FullReset -or $CleanSkills)
$PreserveWork = [bool]$PreserveWork -or -not ($FullReset -or $CleanWork)
$PreservePlugins = [bool]$PreservePlugins -or -not ($FullReset -or $CleanPlugins)

$PortableHome = Join-Path $Root 'home-runtime'
$PortableAppData = Join-Path $Root 'appdata'
$PortableLocalAppData = Join-Path $Root 'localappdata'
$PortableProgramData = Join-Path $Root 'programdata'
$PortableTmp = Join-Path $Root 'tmp'
$PortableCache = Join-Path $Root 'cache'
$env:CODEX_HOME = Join-Path $Root 'home'
$env:CODEX_SQLITE_HOME = Join-Path $Root 'sqlite'
# Keep the BAT's isolated startup profile/temp paths throughout this process.
# No external runtime is launched here. Rebinding the live WinPS process to
# business directories before confirmation can recreate them during planning.
# A direct invocation in an already-running shell does not launch a new host.
$env:XDG_CACHE_HOME = $PortableCache; $env:XDG_CONFIG_HOME = $PortableAppData
$env:XDG_DATA_HOME = $PortableLocalAppData; $env:XDG_STATE_HOME = Join-Path $PortableLocalAppData 'state'
$env:PIP_CACHE_DIR = Join-Path $PortableCache 'pip'; $env:PYTHONUSERBASE = Join-Path $PortableCache 'python-userbase'
$env:PYTHONPYCACHEPREFIX = Join-Path $PortableCache 'pycache'; $env:NPM_CONFIG_CACHE = Join-Path $PortableCache 'npm'
$env:NPM_CONFIG_PREFIX = Join-Path $PortableCache 'npm-prefix'; $env:NPM_CONFIG_GLOBALCONFIG = Join-Path $PortableCache 'npm\global.npmrc'
$env:NPM_CONFIG_USERCONFIG = Join-Path $PortableHome '.npmrc'
$env:CODEX_INSTALL_DIR = $Root; $env:POWERSHELL_TELEMETRY_OPTOUT = '1'
$env:ANDROID_HOME = Join-Path $Root 'tool\android\sdk'
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:ANDROID_USER_HOME = Join-Path $Root 'home-runtime\.android'
$env:ANDROID_SDK_HOME = Join-Path $Root 'home-runtime'
$env:JAVA_HOME = Join-Path $Root 'tool\android\jdk'
$env:ADB_VENDOR_KEYS = Join-Path $Root 'home-runtime\.android\adbkey'
$env:APKTOOL_FRAMEWORK_DIR = Join-Path $PortableCache 'android\apktool-framework'
$env:FRIDA_CACHE_DIR = Join-Path $PortableCache 'android\frida'
$env:MITMPROXY_HOME = Join-Path $PortableCache 'android\mitmproxy'
$env:APPIUM_HOME = Join-Path $PortableCache 'android\appium'
$env:APK_LAB_CACHE_DIR = Join-Path $PortableCache 'android\apk-lab'
$env:APK_LAB_TMP_DIR = Join-Path $Root 'tmp\android'
$env:APK_LAB_JOBS_DIR = Join-Path $Root 'work\apk-jobs'

# 预览和取消不创建运行目录；只在确认执行后重建必要的安全骨架。
$PluginKeep = Join-Path $Root 'home\plugins\.keep'
function Restore-CleanupSkeleton {
    foreach ($dir in @('home','home\plugins','home\skills')) {
        $dirPath = Join-Path $Root $dir
        Assert-PackagePath $dirPath
        New-Item -ItemType Directory -Force -Path $dirPath | Out-Null
    }
    Assert-PackagePath $PluginKeep
    if (-not (Test-Path -LiteralPath $PluginKeep)) { New-Item -ItemType File -Path $PluginKeep | Out-Null }
}

$Protected = New-Object System.Collections.Generic.List[object]
# Authorization rules are persistent policy, not cache, even under -CleanAll.
[void]$Protected.Add([pscustomobject]@{Name='Rules'; Path=(Join-Path $Root 'home\rules')})
if ($PreserveSkills) { $Protected.Add([pscustomobject]@{Name='Skills'; Path=(Join-Path $Root 'home\skills')}) | Out-Null }
if ($PreserveWork) { $Protected.Add([pscustomobject]@{Name='work'; Path=(Join-Path $Root 'work')}) | Out-Null }
if ($PreservePlugins) {
    $Protected.Add([pscustomobject]@{Name='Plugins'; Path=(Join-Path $Root 'home\plugins')}) | Out-Null
    $Protected.Add([pscustomobject]@{Name='Plugins Marketplace'; Path=(Join-Path $Root 'home\.agents\plugins')}) | Out-Null
}
function Test-IsProtectedPath([string]$Path) {
    # Failed transactions retain these paths for recovery, not cache disposal.
    $full = Resolve-FullPath $Path
    $baseRoot = Resolve-FullPath $Root
    if ($full.StartsWith($baseRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        $relative = $full.Substring($baseRoot.Length + 1).Replace('/','\')
        if ($relative -match '^tmp\\codex-official-update-[0-9a-f]{32}(\\|$)' -or
            $relative -match '^home\\[^\\]+\.bak-[0-9a-f]{32}$') { return $true }
    }
    foreach ($entry in $Protected) {
        $full = Resolve-FullPath $Path; $base = Resolve-FullPath $entry.Path
        if ($full.Equals($base, [System.StringComparison]::OrdinalIgnoreCase) -or $full.StartsWith($base + [IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}
$PersistentHomeFilePaths = @(
    'auth.json','auth-account-json.json','auth-browser.json','auth-transition.block','logout-browser.block','logout-account_json.block','installation_id','mode','portable-extensions.toml','cap_sid'
) | ForEach-Object { Resolve-FullPath (Join-Path $Root ('home\' + $_)) }
# Persistent files must be visible to both the planner and the recursive
# deletion guard. Do not execute env.ps1 or env.local.ps1 while cleaning.
foreach ($relative in @('home-runtime\.npmrc','cache\npm\global.npmrc','home\portable-extensions.legacy.toml',
                        'home-runtime\.android\adbkey','home-runtime\.android\adbkey.pub')) {
    [void]$Protected.Add([pscustomobject]@{Name='Persistent configuration'; Path=(Join-Path $Root $relative)})
}
foreach ($path in $PersistentHomeFilePaths) {
    [void]$Protected.Add([pscustomobject]@{Name='Persistent home state'; Path=$path})
}
$instructionHome = Join-Path $Root 'home'
if (Test-Path -LiteralPath $instructionHome -PathType Container -ErrorAction Stop) {
    Assert-PackagePath $instructionHome
    foreach ($md in @(Get-ChildItem -LiteralPath $instructionHome -Filter '*.md' -File -Force -ErrorAction Stop)) {
        Assert-PackagePath $md.FullName
        [void]$Protected.Add([pscustomobject]@{Name='Persistent instructions'; Path=$md.FullName})
    }
}
foreach ($name in @('env.ps1','env.local.ps1')) {
    $configSource = Join-Path $Root $name
    if (-not (Test-Path -LiteralPath $configSource -ErrorAction Stop)) { continue }
    Assert-PackagePath $configSource
    $sourceItem = Get-Item -LiteralPath $configSource -Force -ErrorAction Stop
    if ($sourceItem.PSIsContainer -or ($sourceItem.PSObject.Properties['LinkType'] -and $sourceItem.LinkType) -or ([string]$sourceItem.Mode).Contains('l')) {
        throw 'Cannot safely inspect instruction references; no cleanup performed.'
    }
    foreach ($line in ([IO.File]::ReadAllLines($configSource,(New-Object Text.UTF8Encoding($false,$true))))) {
        if ($line -notmatch '^\s*\$env:CODEX_MODEL_INSTRUCTIONS_FILE\s*=') { continue }
        if ($line -match '^\s*\$env:CODEX_MODEL_INSTRUCTIONS_FILE\s*=\s*"([^"]*)"\s*(?:#.*)?$') { $reference = $Matches[1] }
        elseif ($line -match '^\s*\$env:CODEX_MODEL_INSTRUCTIONS_FILE\s*=\s*''((?:''''|[^''])*)''\s*(?:#.*)?$') { $reference = $Matches[1].Replace("''", "'") }
        elseif ($name -eq 'env.ps1' -and $line -match '^\s*\$env:CODEX_MODEL_INSTRUCTIONS_FILE\s*=\s*Find-CodexPortableModelInstructions -Model \$env:CODEX_MODEL\s*$') { continue }
        else { throw 'Unsupported model instruction reference; no cleanup performed.' }
        $reference = $reference.Trim()
        if (-not $reference) { continue }
        if (-not [IO.Path]::IsPathRooted($reference)) { $reference = Join-Path $instructionHome $reference }
        $reference = Resolve-FullPath $reference
        Assert-PackagePath $reference
        if ($reference -ieq (Join-Path $instructionHome 'config.toml')) { throw 'Instruction file conflicts with generated configuration; no cleanup performed.' }
        if (Test-Path -LiteralPath $reference -ErrorAction Stop) {
            $item = Get-Item -LiteralPath $reference -Force -ErrorAction Stop
            if ($item.PSIsContainer -or ($item.PSObject.Properties['LinkType'] -and $item.LinkType) -or ([string]$item.Mode).Contains('l')) { throw 'Unsafe instruction reference; no cleanup performed.' }
        }
        [void]$Protected.Add([pscustomobject]@{Name='Referenced instructions'; Path=$reference})
    }
}
# `.keep` is a package skeleton marker only at known package-owned locations. Do not
# preserve an arbitrary user/project file merely because its basename is `.keep`.
$ExpectedKeepFilePaths = @(
    'appdata\.keep',
    'cache\.keep','cache\aws\.keep','cache\azure\.keep','cache\cargo\.keep','cache\composer\.keep',
    'cache\docker\.keep','cache\dotnet\.keep','cache\gradle\.keep','cache\maven\.keep',
    'cache\npm\.keep','cache\nuget\.keep','cache\pip\.keep','cache\pnpm\.keep','cache\pycache\.keep',
    'cache\ruby\.keep','cache\rustup\.keep','cache\yarn\.keep',
    'home-runtime\.keep','home\.keep','home\.sandbox\.keep','home\plugins\.keep',
    'localappdata\.keep','logs\.keep','programdata\.keep','sqlite\.keep','tmp\.keep','work\.keep'
) | ForEach-Object { Resolve-FullPath (Join-Path $Root $_) }
function Test-ContainsProtectedPath([string]$Path) {
    $full = Resolve-FullPath $Path
    foreach ($entry in $Protected) {
        $base = Resolve-FullPath $entry.Path
        if ($base.StartsWith($full + [IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}
function Get-RemovableItems([string]$dir) {
    $out = New-Object System.Collections.Generic.List[object]
    foreach ($child in (Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)) {
        if (Test-IsProtectedPath $child.FullName) { continue }
        if (-not (Test-IsUnderDirectory -Path $child.FullName -Directory $Root -FailOnInspectionError)) { continue }
        if (-not $child.PSIsContainer) {
            $childFullPath = Resolve-FullPath $child.FullName
            $homeRootForState = Resolve-FullPath (Join-Path $Root 'home')
            $isPersistentHomeFile = $childFullPath -in $PersistentHomeFilePaths
            $isExpectedKeep = $childFullPath -in $ExpectedKeepFilePaths
            $isInvalidAuthBackup = ((Resolve-FullPath ([System.IO.Path]::GetDirectoryName($child.FullName))) -eq $homeRootForState) -and
                                   ($child.Name -like 'auth*.json.invalid-*')
            if (-not $isPersistentHomeFile -and -not $isExpectedKeep -and -not $isInvalidAuthBackup) { $out.Add($child) }
        } else {
            if (($child.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
            $expectedKeepPath = Resolve-FullPath (Join-Path $child.FullName '.keep')
            $hasKeep = ($expectedKeepPath -in $ExpectedKeepFilePaths) -and (Test-Path -LiteralPath $expectedKeepPath -PathType Leaf -ErrorAction Stop)
            $mustRecurseSafely = $hasKeep -or (Test-ContainsProtectedPath $child.FullName) -or (Test-ContainsReparsePoint $child.FullName)
            if ($mustRecurseSafely) { foreach ($sub in (Get-RemovableItems $child.FullName)) { $out.Add($sub) } }
            else { $out.Add($child) }
        }
    }
    return $out
}
function Test-ContainsReparsePoint([string]$Path) {
    Assert-PackagePath $Path
    try {
        $rootItem = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        if (($rootItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { return $true }
        if (-not $rootItem.PSIsContainer) { return $false }

        # 不使用 Get-ChildItem -Recurse：手工遍历并在重解析点处立即停止，
        # 避免枚举器本身跟随 junction/symlink 进入包外。
        $pending = New-Object 'System.Collections.Generic.Stack[string]'
        $pending.Push($rootItem.FullName)
        while ($pending.Count -gt 0) {
            $dir = $pending.Pop()
            foreach ($entry in (Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)) {
                if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { return $true }
                if ($entry.PSIsContainer) { $pending.Push($entry.FullName) }
            }
        }
        return $false
    } catch {
        # An incomplete scan is a plan failure, not an empty or protected tree.
        throw
    }
}

function Get-SafeTreeSnapshot([string]$Path) {
    Assert-PackagePath $Path
    $directories = New-Object 'System.Collections.Generic.List[object]'
    $files = New-Object 'System.Collections.Generic.List[object]'
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    try {
        $rootItem = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        if (($rootItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            return [pscustomobject]@{ Safe=$false; Reason='root-reparse'; Directories=@(); Files=@() }
        }
        if (-not $rootItem.PSIsContainer) {
            return [pscustomobject]@{ Safe=$true; Reason=''; Directories=@(); Files=@($rootItem) }
        }
        $pending.Push($rootItem.FullName)
        while ($pending.Count -gt 0) {
            $dir = $pending.Pop()
            $dirItem = Get-Item -LiteralPath $dir -Force -ErrorAction Stop
            if (($dirItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                return [pscustomobject]@{ Safe=$false; Reason=('reparse:' + $dir); Directories=$directories.ToArray(); Files=$files.ToArray() }
            }
            if (Test-IsProtectedPath $dir) {
                return [pscustomobject]@{ Safe=$false; Reason=('protected:' + $dir); Directories=$directories.ToArray(); Files=$files.ToArray() }
            }
            [void]$directories.Add($dirItem)
            foreach ($entry in @(Get-ChildItem -LiteralPath $dir -Force -ErrorAction Stop)) {
                if (-not (Test-IsUnderDirectory -Path $entry.FullName -Directory $Root -FailOnInspectionError)) {
                    return [pscustomobject]@{ Safe=$false; Reason=('outside:' + $entry.FullName); Directories=$directories.ToArray(); Files=$files.ToArray() }
                }
                if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                    return [pscustomobject]@{ Safe=$false; Reason=('reparse:' + $entry.FullName); Directories=$directories.ToArray(); Files=$files.ToArray() }
                }
                if (Test-IsProtectedPath $entry.FullName) {
                    return [pscustomobject]@{ Safe=$false; Reason=('protected:' + $entry.FullName); Directories=$directories.ToArray(); Files=$files.ToArray() }
                }
                if ($entry.PSIsContainer) { $pending.Push($entry.FullName) } else { [void]$files.Add($entry) }
            }
        }
        return [pscustomobject]@{ Safe=$true; Reason=''; Directories=$directories.ToArray(); Files=$files.ToArray() }
    } catch {
        return [pscustomobject]@{ Safe=$false; Reason=('enumeration:' + $_.Exception.Message); Directories=$directories.ToArray(); Files=$files.ToArray() }
    }
}
function Get-ItemSize($item) {
    if (-not $item.PSIsContainer) { return [long]$item.Length }
    $snapshot = Get-SafeTreeSnapshot $item.FullName
    if (-not $snapshot.Safe) {
        if ($snapshot.Reason -like 'enumeration:*') { throw 'Unable to enumerate planned directory.' }
        return 0L
    }
    [long]$sum = 0L
    foreach ($file in @($snapshot.Files)) { $sum += [long]$file.Length }
    return $sum
}
function Save-UnmigratedExtensionConfig {
    $config = Join-Path $Root 'home\config.toml'
    $store = Join-Path $Root 'home\portable-extensions.toml'
    $legacy = Join-Path $Root 'home\portable-extensions.legacy.toml'
    foreach ($path in @($config,$store,$legacy)) { Assert-PackagePath $path }
    # An existing sidecar is authoritative, including an empty store. An
    # existing legacy recovery is never overwritten by a later bootstrap.
    foreach ($path in @($store,$legacy)) {
        if (Test-Path -LiteralPath $path -ErrorAction Stop) {
            $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
            if ($item.PSIsContainer -or ($item.PSObject.Properties['LinkType'] -and $item.LinkType) -or ([string]$item.Mode).Contains('l')) { throw 'Unsafe extension migration state; no cleanup performed.' }
            return
        }
    }
    if (-not (Test-Path -LiteralPath $config -ErrorAction Stop)) { return }
    $source = Get-Item -LiteralPath $config -Force -ErrorAction Stop
    if ($source.PSIsContainer -or ($source.PSObject.Properties['LinkType'] -and $source.LinkType) -or ([string]$source.Mode).Contains('l')) { throw 'Unsafe legacy extension source; no cleanup performed.' }
    $stage = Join-Path (Split-Path -Parent $legacy) ('.extension-recovery-' + [Guid]::NewGuid().ToString('N') + '.tmp')
    Assert-PackagePath $stage
    $owned = $false
    try {
        $inputStream = [IO.File]::Open($config,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
        try {
            $outputStream = [IO.File]::Open($stage,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
            $owned = $true
            try { $inputStream.CopyTo($outputStream); $outputStream.Flush($true) }
            finally { $outputStream.Dispose() }
        } finally { $inputStream.Dispose() }
        Assert-PackagePath $legacy
        [IO.File]::Move($stage,$legacy)
        $owned = $false
    } finally {
        if ($owned) { [IO.File]::Delete($stage) }
    }
}

function Write-SafeBootstrapConfig {
    $configPath = Join-Path $Root 'home\config.toml'
    Assert-PackagePath $configPath
    if (Test-Path -LiteralPath $configPath -PathType Leaf) {
        $existing = Get-Item -LiteralPath $configPath -Force -ErrorAction Stop
        $linkTypeProperty = $existing.PSObject.Properties['LinkType']
        $linkType = if ($null -ne $linkTypeProperty) { [string]$linkTypeProperty.Value } else { '' }
        if (($existing.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 -or
            $linkType -eq 'HardLink' -or ([string]$existing.Mode).Contains('l')) {
            throw '拒绝覆盖 hardlink/reparse/link 的 home\config.toml。'
        }
    } elseif (Test-Path -LiteralPath $configPath) {
        throw 'home\config.toml 存在但不是普通文件。'
    }

    $bootstrap = @"
# Bootstrap-only safe fallback. run-codex.ps1 replaces this file on every supported launch.
# Do not put secrets, machine-specific absolute paths, or trusted-project state here.

check_for_update_on_startup = false
cli_auth_credentials_store = "file"
mcp_oauth_credentials_store = "file"
sandbox_mode = "read-only"
approval_policy = "on-request"

[history]
persistence = "none"

[windows]
sandbox = "unelevated"
"@
    $tmp = Join-Path (Split-Path -Parent $configPath) ('.config.toml.bootstrap-' + [Guid]::NewGuid().ToString('N') + '.tmp')
    $replaceBackup = Join-Path (Split-Path -Parent $configPath) ('.config.toml.bootstrap-backup-' + [Guid]::NewGuid().ToString('N') + '.bak')
    Assert-PackagePath $tmp
    Assert-PackagePath $replaceBackup
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $bytes = $utf8NoBom.GetBytes($bootstrap)
    $stream = $null; $temporaryOwned = $false
    try {
        $stream = New-Object System.IO.FileStream($tmp, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
        $temporaryOwned = $true
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
        $stream.Dispose(); $stream = $null
        if (Test-Path -LiteralPath $configPath -PathType Leaf) {
            if (Test-Path -LiteralPath $replaceBackup) { throw 'bootstrap config replace-backup collision' }
            [System.IO.File]::Replace($tmp, $configPath, $replaceBackup, $true)
            $temporaryOwned = $false
            $backupItem = Get-Item -LiteralPath $replaceBackup -Force -ErrorAction Stop
            $backupLinkProperty = $backupItem.PSObject.Properties['LinkType']
            $backupLinkType = if ($null -ne $backupLinkProperty) { [string]$backupLinkProperty.Value } else { '' }
            if ($backupItem.PSIsContainer -or ($backupItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 -or
                $backupLinkType -eq 'HardLink' -or ([string]$backupItem.Mode).Contains('l')) {
                throw 'bootstrap config replace backup is not a safe regular file'
            }
            Remove-Item -LiteralPath $replaceBackup -Force -ErrorAction Stop
        } else {
            [System.IO.File]::Move($tmp, $configPath)
            $temporaryOwned = $false
        }
    } finally {
        if ($null -ne $stream) { try { $stream.Dispose() } catch {} }
        if ($temporaryOwned) { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
    }
}

function Remove-PortableItem($item) {
    $path = $item.FullName
    if (Test-IsProtectedPath $path) { Write-Host "[跳过] 保护区：$path" -ForegroundColor DarkGray; return $false }
    if (-not (Test-IsUnderDirectory -Path $path -Directory $Root)) { Write-Host "[跳过] 拒绝清理包外路径：$path" -ForegroundColor Yellow; return $false }
    if (-not $item.PSIsContainer) {
        # 包根文件不属于运行期缓存，不能根据文件名推断归属。
        if ((Resolve-FullPath ([System.IO.Path]::GetDirectoryName($path))) -eq (Resolve-FullPath $Root)) { return $false }
        Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
        return (-not (Test-Path -LiteralPath $path))
    }

    $snapshot = Get-SafeTreeSnapshot $path
    if (-not $snapshot.Safe) {
        Write-Host "[跳过] 目录树无法安全验证，拒绝清理：$path [$($snapshot.Reason)]" -ForegroundColor Yellow
        return $false
    }
    foreach ($file in @($snapshot.Files)) { Remove-Item -LiteralPath $file.FullName -Force -ErrorAction Stop }
    foreach ($dir in @($snapshot.Directories | Sort-Object { $_.FullName.Length } -Descending)) {
        Remove-Item -LiteralPath $dir.FullName -Force -ErrorAction Stop
    }
    return (-not (Test-Path -LiteralPath $path))
}

# Scope names and file shapes are based on this package's pip CacheControl,
# npm cacache v5/v2 and 3.14 bytecode prefix. Unknown contents are not cache.
function Get-PortableCleanupTargets {
    param([bool]$FullReset,[bool]$KeepSkills,[bool]$KeepWork,[bool]$KeepPlugins)
    if ($FullReset) {
        foreach ($relative in @('home','home-runtime','sqlite','appdata','localappdata','programdata','tmp','work','logs','cache','Microsoft')) {
            [pscustomobject]@{Relative=$relative; Kind='legacy-reset'}
        }
        return
    }
    # Only the known cache subtrees of Codex session-state directories.
    # Never remove the session itself or treat arbitrary tmp children as cache.
    $prefixes = @('cache','antigravity\cache')
    $tmp = Join-Path $Root 'tmp'
    Assert-PackagePath $tmp
    if (Test-Path -LiteralPath $tmp -PathType Container -ErrorAction Stop) {
        foreach ($entry in Get-ChildItem -LiteralPath $tmp -Filter 'session-state-*' -Force -Directory -ErrorAction Stop) {
            if ($entry.Name -cmatch '^session-state-[0-9a-f]{32}$') {
                Assert-PackagePath $entry.FullName
                $prefixes += 'tmp\' + $entry.Name
            }
        }
    }
    # The browser supervisor places npm's cache under runtime, separately
    # from both provider caches. Never include the runtime or its npmrc files.
    $npmRoots = @('cache\browser\runtime\npm-cache')
    foreach ($prefix in $prefixes) {
        [pscustomobject]@{Relative=($prefix + '\pycache'); Kind='pyc'}
        [pscustomobject]@{Relative=($prefix + '\pip\http-v2'); Kind='pip-http'}
        $npmRoots += $prefix + '\npm'
    }
    foreach ($npmRoot in $npmRoots) {
        [pscustomobject]@{Relative=($npmRoot + '\_cacache\index-v5'); Kind='npm-index'}
        [pscustomobject]@{Relative=($npmRoot + '\_cacache\content-v2\sha512'); Kind='npm-content'}
    }
    [pscustomobject]@{Relative='antigravity\cache\node'; Kind='node-compile'}
    [pscustomobject]@{Relative='cache\browser\cache'; Kind='chromium-http'}
    if (-not $KeepSkills) { [pscustomobject]@{Relative='home\skills'; Kind='explicit'} }
    if (-not $KeepWork) { [pscustomobject]@{Relative='work'; Kind='explicit'} }
    if (-not $KeepPlugins) {
        [pscustomobject]@{Relative='home\plugins'; Kind='explicit'}
        [pscustomobject]@{Relative='home\.agents\plugins'; Kind='explicit'}
    }
}

function Test-CpythonRecord($Item) {
    # CPython 3.14 module cache: 16-byte header, marshalled code object,
    # no function arguments, and an even, bounded bytecode string. Never load it.
    if ($Item.Length -lt 64) { return $false }
    $reader = $null
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Item.FullName))
        if ($reader.ReadUInt32() -ne 0x0a0d0e2b -or $reader.ReadUInt32() -notin @(0,1,3)) { return $false }
        $reader.BaseStream.Position = 16
        if (($reader.ReadByte() -band 0x7f) -ne 0x63 -or $reader.ReadUInt64() -ne 0 -or
            $reader.ReadUInt32() -ne 0) { return $false }
        $reader.BaseStream.Position = 37
        if (($reader.ReadByte() -band 0x7f) -ne 0x73) { return $false }
        $length = $reader.ReadUInt32()
        return ($length -gt 0 -and $length % 2 -eq 0 -and 42L + $length -lt $reader.BaseStream.Length)
    } catch { return $false }
    finally { if ($null -ne $reader) { $reader.Dispose() } }
}

function Test-NpmIndexRecord($Item,[string]$Bucket) {
    # npm cacache index-v5: one or more LF-prefixed, checksummed records.
    # Decline nonstandard layouts; never print or deserialize cached metadata.
    if ($Item.Length -lt 80 -or $Item.Length -gt 1MB) { return $false }
    $stream = $sha1 = $sha256 = $null
    try {
        $stream = [IO.File]::OpenRead($Item.FullName)
        if ($stream.Length -ne $Item.Length) { return $false }
        $bytes = [byte[]]::new([int]$stream.Length)
        if ($stream.Read($bytes,0,$bytes.Length) -ne $bytes.Length) { return $false }
        $utf8 = [Text.UTF8Encoding]::new($false,$true)
        $rows = $utf8.GetString($bytes).Split([char]10)
        if ($rows.Count -lt 2 -or $rows.Count -gt 513 -or $rows[0] -cne '') { return $false }
        $sha1 = [Security.Cryptography.SHA1]::Create() # format checksum, not a trust decision
        $sha256 = [Security.Cryptography.SHA256]::Create()
        for ($i=1; $i -lt $rows.Count; $i++) {
            if ($rows[$i] -cnotmatch '\A([a-f0-9]{40})\t(\{"key":"([^"\\\x00-\x1f]+)","integrity":(?:"sha[0-9]+-[A-Za-z0-9+/=]+"|null),"time":[0-9]+(?:,.*)?\})\z') { return $false }
            $check = [BitConverter]::ToString($sha1.ComputeHash($utf8.GetBytes($Matches[2]))).Replace('-','')
            if ($check -ine $Matches[1]) { return $false }
            $key = [BitConverter]::ToString($sha256.ComputeHash($utf8.GetBytes($Matches[3]))).Replace('-','')
            if ($key -ine $Bucket) { return $false }
        }
        return $true
    } catch { return $false }
    finally {
        foreach ($handle in $stream,$sha1,$sha256) { if ($null -ne $handle) { $handle.Dispose() } }
    }
}

function Read-PipStringLength([IO.BinaryReader]$Reader) {
    # MessagePack fixstr, str8, str16 only. Decline unbounded headers.
    $code = $Reader.ReadByte()
    if (($code -band 0xe0) -eq 0xa0) { return ($code -band 0x1f) }
    if ($code -eq 0xd9) { return $Reader.ReadByte() }
    if ($code -eq 0xda) { return (256 * [int]$Reader.ReadByte() + $Reader.ReadByte()) }
    throw 'Unknown pip header string layout.'
}

function Test-PipCacheHeader($Item,[long]$BodyLength) {
    # pip 26.1.2 serializes cc=4, response, empty body and headers in this
    # order for http-v2. Accept only the known empty-Vary form and decline
    # partial metadata. Match the opaque body by size as well as by name.
    if ($Item.Length -lt 76 -or $Item.Length -gt 1MB) { return $false }
    $reader = $null
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Item.FullName))
        if ([BitConverter]::ToString($reader.ReadBytes(31)) -cne
            '63-63-3D-34-2C-82-A8-72-65-73-70-6F-6E-73-65-86-A4-62-6F-64-79-C4-00-A7-68-65-61-64-65-72-73') { return $false }
        if ($BodyLength -ge 0) {
            $map = $reader.ReadByte()
            if (($map -band 0xf0) -eq 0x80) { $count = $map -band 0x0f }
            elseif ($map -eq 0xde) { $count = 256 * [int]$reader.ReadByte() + $reader.ReadByte() }
            else { return $false }
            if ($count -gt 128) { return $false }
            $matched = $false
            for ($i=0; $i -lt $count; $i++) {
                $n = Read-PipStringLength $reader
                $isLength = $n -eq 14 -and [Text.Encoding]::ASCII.GetString($reader.ReadBytes(14)) -ieq 'Content-Length'
                if ($n -ne 14) { $reader.BaseStream.Position += $n }
                $size = Read-PipStringLength $reader
                if ($isLength) {
                    if ($matched -or $size -lt 1 -or $size -gt 19 -or
                        [Text.Encoding]::ASCII.GetString($reader.ReadBytes($size)) -cne [string]$BodyLength) { return $false }
                    $matched = $true
                } else {
                    # Skip all other values without decoding or displaying them.
                    $reader.BaseStream.Position += $size
                }
            }
            if (-not $matched -or [BitConverter]::ToString($reader.ReadBytes(7)) -cne 'A6-73-74-61-74-75-73') { return $false }
            # Do not jump from "status" to the footer. A truncated inner map can
            # retain both delimiters and still say nothing about its opaque body.
            $status = [int]$reader.ReadByte()
            if ($status -eq 0xcc) { $status = [int]$reader.ReadByte() }
            elseif ($status -eq 0xcd) { $status = 256 * [int]$reader.ReadByte() + $reader.ReadByte() }
            elseif ($status -gt 127) { return $false }
            if ($status -lt 100 -or $status -gt 599 -or
                [BitConverter]::ToString($reader.ReadBytes(8)) -cne 'A7-76-65-72-73-69-6F-6E' -or
                $reader.ReadByte() -gt 127 -or
                [BitConverter]::ToString($reader.ReadBytes(7)) -cne 'A6-72-65-61-73-6F-6E') { return $false }
            $reasonSize = Read-PipStringLength $reader
            if ($reader.BaseStream.Position + $reasonSize -ne $reader.BaseStream.Length - 22L) { return $false }
        }
        $reader.BaseStream.Position = $reader.BaseStream.Length - 22L
        return ([BitConverter]::ToString($reader.ReadBytes(22)) -cmatch
            '\AAE-64-65-63-6F-64-65-5F-63-6F-6E-74-65-6E-74-C[23]-A4-76-61-72-79-80\z')
    } catch { return $false }
    finally { if ($null -ne $reader) { $reader.Dispose() } }
}


function Test-NodeCompileRecord($Item) {
    # Only the x64 JavaScript format. Stripped TypeScript and other layouts
    # have no recognized V8 header here. Do not deserialize the cache.
    if ($Item.Length -le 52) { return $false }
    $reader = $null
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Item.FullName))
        $stream = $reader.BaseStream
        if ($reader.ReadUInt32() -ne [Convert]::ToUInt32('8adfdbb2',16)) { return $false }
        $stream.Position = 8 # Node's third uint32 is the cache size.
        $length = $reader.ReadUInt32()
        if ($length -le 32 -or 20L + $length -ne $stream.Length) { return $false }
        $stream.Position = 22 # Top half of V8's magic number.
        if ($reader.ReadUInt16() -ne 0xc0de) { return $false }
        $stream.Position = 40 # Payload length within the aligned V8 header.
        return (32L + $reader.ReadUInt32() -eq $length)
    } catch { return $false }
    finally { if ($null -ne $reader) { $reader.Dispose() } }
}

function Test-ChromiumSimpleIndex($Item) {
    # Chromium 158 FakeIndexData for an ordinary, unencrypted Simple HTTP cache.
    # A record header alone cannot distinguish a live cache from leftover files.
    $reader = $null
    try {
        $path = [IO.Path]::Combine($Item.DirectoryName, 'index')
        if (-not (Test-IsUnderDirectory -Path $path -Directory $Root) -or
            (Test-IsProtectedPath $path)) { return $false }
        $marker = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if ($marker.PSIsContainer -or $marker.Name -cne 'index' -or $marker.Length -ne 24 -or
            ($marker.Attributes -band ([IO.FileAttributes]::ReparsePoint -bor [IO.FileAttributes]::ReadOnly)) -ne 0 -or
            ($marker.PSObject.Properties['LinkType'] -and $marker.LinkType) -or
            ([string]$marker.Mode).Contains('l')) { return $false }
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($path))
        return ($reader.BaseStream.Length -eq 24 -and
            $reader.ReadUInt64() -eq [Convert]::ToUInt64('fcfb6d1ba7725c30',16) -and
            $reader.ReadUInt32() -eq 9 -and $reader.ReadUInt32() -eq 0 -and
            $reader.ReadUInt32() -eq 0 -and $reader.ReadUInt32() -eq 0)
    } catch { return $false }
    finally { if ($null -ne $reader) { $reader.Dispose() } }
}

function Get-ChromiumBlockfileFolders($Snapshot) {
    # Scan once per snapshot, not once per record. A mixed folder is ambiguous
    # even with a valid Simple marker. Do not exclude independent sibling caches.
    $mixed = @{}
    foreach ($item in ($Snapshot.Files + $Snapshot.Directories)) {
        if ($item.Name -match '\A(?:data_[0-9]+|f_[0-9a-f]{6,})\z') {
            $mixed[[IO.Path]::GetDirectoryName($item.FullName)] = $true
        }
    }
    return $mixed
}

function Test-ChromiumSimpleRecord($Item) {
    # Limit the existing name/path allowlist to known Simple Cache layouts.
    # Inspect fixed-size metadata only. Never read the key or cached payload.
    if ($Item.Length -lt 49) { return $false }
    $reader = $null
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Item.FullName))
        $stream = $reader.BaseStream
        if ($reader.ReadUInt64() -ne [Convert]::ToUInt64('fcfb6d1ba7725c30',16)) { return $false }
        $version = $reader.ReadUInt32()
        $keyLength = $reader.ReadUInt32()
        if ($keyLength -eq 0) { return $false }
        $payload = 24L + $keyLength
        if ($Item.Name.EndsWith('_s')) {
            if ($version -ne 9 -or $stream.Length -lt ($payload + 32L)) { return $false }
            # A sparse file is a sequence of complete ranges, not just one valid prefix.
            # Keep unusually fragmented layouts rather than scanning unbounded metadata.
            $ranges = 0
            $rangeMagic = [Convert]::ToUInt64('eb97bf016553676b',16)
            while ($payload -lt $stream.Length) {
                $ranges++
                if ($ranges -gt 4096 -or $stream.Length - $payload -lt 32L) { return $false }
                $stream.Position = $payload
                if ($reader.ReadUInt64() -ne $rangeMagic) { return $false }
                $offset = $reader.ReadUInt64()
                $length = $reader.ReadUInt64()
                $payload += 32L
                if ($length -eq 0 -or $length -gt ($stream.Length - $payload) -or
                    [decimal]$offset + [decimal]$length -gt [decimal][uint64]::MaxValue) { return $false }
                $payload += [long]$length
            }
            return ($payload -eq $stream.Length)
        }
        # Chromium SimpleFileEOF: _1 stores only stream 2. In _0 the final
        # stream 0 footer locates the earlier stream 1 footer, skipping an
        # optional 32-byte key digest. Never load keys or stream contents.
        $twin = $Item.Name.EndsWith('_0')
        $magic = [Convert]::ToUInt64('f4fa6f45970d41d8',16)
        $last = $stream.Length - 24L
        if ($version -ne 5 -or $last -lt $payload) { return $false }
        $stream.Position = $last
        if ($reader.ReadUInt64() -ne $magic) { return $false }
        $flags = $reader.ReadUInt32()
        $stream.Position = $last + 16L
        $size = $reader.ReadUInt32()
        if (-not $twin) { return ($flags -le 1 -and $size -eq 0) }
        if ($flags -gt 3 -or $size -ge [int]::MaxValue) { return $false }
        $inner = $last - 24L - [long]$size
        if ($flags -band 2) { $inner -= 32L }
        if ($inner -lt $payload) { return $false }
        $stream.Position = $inner
        if ($reader.ReadUInt64() -ne $magic -or $reader.ReadUInt32() -gt 1) { return $false }
        $stream.Position = $inner + 16L
        return ($reader.ReadUInt32() -eq 0)
    } catch [IO.IOException] { return $false }
      catch [UnauthorizedAccessException] { return $false }
    finally { if ($null -ne $reader) { $reader.Dispose() } }
}

function Test-RebuildableCacheLeaf($Item,[string]$Directory,[string]$Kind,[long]$BodyLength=-1) {
    if ($Item.PSIsContainer -or ($Item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        ($Item.PSObject.Properties['LinkType'] -and $Item.LinkType) -or
        ([string]$Item.Mode).Contains('l') -or
        ($Item.Attributes -band [IO.FileAttributes]::ReadOnly) -ne 0) { return $false }
    if (-not (Test-IsUnderDirectory -Path $Item.FullName -Directory $Directory -FailOnInspectionError)) { return $false }
    if (-not (Test-IsUnderDirectory -Path $Item.FullName -Directory $Root -FailOnInspectionError)) { return $false }
    if (Test-IsProtectedPath $Item.FullName) { return $false }
    $relative = (Resolve-FullPath $Item.FullName).Substring((Resolve-FullPath $Directory).Length + 1).Replace('\','/')
    switch ($Kind) {
        'pyc' {
            return ($Item.Name -cmatch '\A.+\.cpython-314(?:\.opt-[12])?\.pyc\z' -and (Test-CpythonRecord $Item))
        }
        'node-compile' {
            return ($relative -cmatch '\Av[0-9]+\.[0-9]+\.[0-9]+-x64-[0-9a-f]{8}(-[0-9]+)?/[0-9a-f]{8}\z' -and
                (Test-NodeCompileRecord $Item))
        }
        'chromium-http' {
            # Windows Chromium may use a single Blockfile database instead of Simple.
            # Never select its index or any data segment for file-by-file removal.
            if ($Item.Name -ceq 'index' -and $Item.Length -ge 4) {
                $reader = $null
                try {
                    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Item.FullName))
                    if ($reader.ReadUInt32() -eq [Convert]::ToUInt32('c103cac3',16)) {
                        [Console]::WriteLine('CHROMIUM_BLOCKFILE=RETAINED')
                        Write-Host '[保留] 检测到 Chromium 整体式 HTTP 缓存。为避免损坏或误删，本次不拆除其索引及数据文件。' -ForegroundColor Yellow
                    }
                } catch [IO.IOException] { return $false }
                  catch [UnauthorizedAccessException] { return $false }
                finally { if ($null -ne $reader) { $reader.Dispose() } }
                return $false
            }
            # Simple Cache records only, never profile, downloads, cookies or site storage.
            if ($relative -cnotmatch '^(?:Default/)?(?:Cache/)?Cache_Data/[0-9a-f]{16}_[01s]$') { return $false }
            return ((Test-ChromiumSimpleIndex $Item) -and (Test-ChromiumSimpleRecord $Item))
        }
        'pip-http' {
            if ($relative -cnotmatch '^([a-f0-9])/([a-f0-9])/([a-f0-9])/([a-f0-9])/([a-f0-9])/([a-f0-9]{56})(?:\.body)?$') { return $false }
            if (-not $Matches[6].StartsWith(($Matches[1]+$Matches[2]+$Matches[3]+$Matches[4]+$Matches[5]),[StringComparison]::Ordinal)) { return $false }
            if (-not $relative.EndsWith('.body',[StringComparison]::Ordinal)) { return (Test-PipCacheHeader $Item $BodyLength) }
            # An opaque .body alone is not evidence of a pip download.
            $metadata = [IO.Path]::Combine($Item.DirectoryName, $Matches[6])
            try {
                $partner = Get-Item -LiteralPath $metadata -Force -ErrorAction Stop
                return (Test-RebuildableCacheLeaf $partner $Directory $Kind $Item.Length)
            } catch { return $false }
        }
        'npm-index' {
            if ($relative -cnotmatch '^[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{60}$') { return $false }
            return (Test-NpmIndexRecord $Item $relative.Replace('/',''))
        }
        'npm-content' {
            if ($relative -cnotmatch '^[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{124}$') { return $false }
            return $true
        }
        default { return $false }
    }
}

function Get-RebuildableCacheItems([string]$Directory,[string]$Kind) {
    $snapshot = Get-SafeTreeSnapshot $Directory
    if (-not $snapshot.Safe) {
        if ($snapshot.Reason -like 'enumeration:*') { throw 'Unable to enumerate rebuildable cache.' }
        $reason = switch -Regex ([string]$snapshot.Reason) {
            '\Aprotected:' { '目录含受保护项目'; break }
            '\A(?:root-reparse|reparse|outside)(?::|\z)' { '路径或链接检查未通过'; break }
            default { '无法确认目录安全' }
        }
        Write-Host ("[跳过] 无法安全扫描缓存：{0}（{1}）" -f (Format-CleanupRelativePath $Directory),$reason) -ForegroundColor Yellow
        return
    }
    if ($Kind -eq 'chromium-http') { $mixed = Get-ChromiumBlockfileFolders $snapshot }
    if ($Kind -eq 'pip-http') {
        # Freeze verified pairs only. Remove the opaque body first so its
        # metadata is still present when the deletion guard rechecks it.
        foreach ($file in @($snapshot.Files)) {
            if ($file.Name -cnotmatch '\.body\z' -or -not (Test-RebuildableCacheLeaf $file $Directory $Kind)) { continue }
            $file
            Get-Item -LiteralPath ($file.FullName.Substring(0,$file.FullName.Length - 5)) -Force -ErrorAction Stop
        }
        return
    }
    foreach ($file in @($snapshot.Files)) {
        if ($Kind -eq 'chromium-http' -and $file.Name -cne 'index' -and $mixed.ContainsKey($file.DirectoryName)) { continue }
        if (Test-RebuildableCacheLeaf $file $Directory $Kind) { $file }
    }
}

function Get-FrozenExplicitNodes([string]$Directory) {
    foreach ($item in @(Get-RemovableItems $Directory)) {
        if (-not $item.PSIsContainer) { $item; continue }
        $snapshot = Get-SafeTreeSnapshot $item.FullName
        if (-not $snapshot.Safe) { throw 'Cannot freeze this explicit cleanup selection.' }
        $snapshot.Files
        $snapshot.Directories | Sort-Object { $_.FullName.Length } -Descending
    }
}

function Test-PlannableCleanupNode($Item,[string]$Directory,[string]$Kind) {
    if (-not (Test-IsUnderDirectory -Path $Item.FullName -Directory $Root -FailOnInspectionError) -or
        -not (Test-IsUnderDirectory -Path $Item.FullName -Directory $Directory -FailOnInspectionError) -or
        (Test-IsProtectedPath $Item.FullName)) { return $false }
    if ($Kind -ne 'explicit') { return (Test-RebuildableCacheLeaf $Item $Directory $Kind) }
    return (($Item.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0 -and
        -not ($Item.PSObject.Properties['LinkType'] -and $Item.LinkType) -and
        -not ([string]$Item.Mode).Contains('l') -and
        ($Item.Attributes -band [IO.FileAttributes]::ReadOnly) -eq 0)
}

function Get-FrozenCleanupEntry($Item,[string]$Directory,[string]$Kind) {
    if (-not (Test-IsUnderDirectory -Path $Item.FullName -Directory $Root -FailOnInspectionError)) { throw 'Unsafe planned path.' }
    $current = Get-Item -LiteralPath $Item.FullName -Force -ErrorAction Stop
    if (-not (Test-PlannableCleanupNode $current $Directory $Kind)) { throw 'Unsafe item in exact cleanup selection.' }
    $metadataDigest = ''
    $metadataStamp = 0L
    if ($Kind -eq 'pip-http' -and $current.Name.EndsWith('.body',[StringComparison]::Ordinal)) {
        $metadata = $current.FullName.Substring(0,$current.FullName.Length - 5)
        $metadataStamp = [IO.File]::GetLastWriteTimeUtc($metadata).Ticks
        $metadataDigest = (Get-FileHash -LiteralPath $metadata -Algorithm SHA256 -ErrorAction Stop).Hash
        if ([IO.File]::GetLastWriteTimeUtc($metadata).Ticks -ne $metadataStamp) { throw 'Changed pip pair during cleanup planning.' }
    }
    $size = if ($current.PSIsContainer) { 0L } else { [long]$current.Length }
    $stamp = [long]$current.LastWriteTimeUtc.Ticks
    # cacache content-v2 is addressed by the bytes' SHA-512. Reuse the
    # snapshot pass instead of hashing potentially large downloads twice.
    $algorithm = if ($Kind -eq 'npm-content') { 'SHA512' } else { 'SHA256' }
    $sha = if ($current.PSIsContainer) { '' } else { (Get-FileHash -LiteralPath $current.FullName -Algorithm $algorithm).Hash }
    if ($Kind -eq 'npm-content') {
        $address = (Resolve-FullPath $current.FullName).Substring((Resolve-FullPath $Directory).Length + 1) -replace '[/\\]',''
        if ($address -ine $sha) { return }
    }
    $current.Refresh()
    if (-not $current.Exists -or [long]$current.LastWriteTimeUtc.Ticks -ne $stamp -or
        (-not $current.PSIsContainer -and [long]$current.Length -ne $size)) { throw 'Changed during cleanup planning.' }
    [pscustomobject]@{FullName=$current.FullName; IsDirectory=[bool]$current.PSIsContainer;
        PortablePlannedSize=$size; MtimeUtc=$stamp; Digest=$sha; PipMetadataDigest=$metadataDigest;
        PipMetadataMtimeUtc=$metadataStamp}
}

function Test-FrozenCleanupEntry($Entry,[string]$Directory,[string]$Kind,[switch]$ForRemoval) {
    if (-not (Test-IsUnderDirectory -Path $Entry.FullName -Directory $Root -FailOnInspectionError)) { return $false }
    $current = Get-Item -LiteralPath $Entry.FullName -Force -ErrorAction Stop
    if (-not (Test-PlannableCleanupNode $current $Directory $Kind) -or
        [bool]$current.PSIsContainer -ne $Entry.IsDirectory) { return $false }
    if ($Entry.IsDirectory) {
        # A previously removed listed child can legitimately change directory mtime.
        return ($ForRemoval.IsPresent -or [long]$current.LastWriteTimeUtc.Ticks -eq $Entry.MtimeUtc)
    }
    if ([long]$current.Length -ne $Entry.PortablePlannedSize -or
        [long]$current.LastWriteTimeUtc.Ticks -ne $Entry.MtimeUtc) { return $false }
    # Even before the first deletion, detect in-place rewrites that restore
    # both original length and last-write time. Recheck at removal as well.
    $algorithm = if ($Kind -eq 'npm-content') { 'SHA512' } else { 'SHA256' }
    $digest = (Get-FileHash -LiteralPath $current.FullName -Algorithm $algorithm).Hash
    if ($digest -cne $Entry.Digest) { return $false }
    if ($Kind -eq 'pip-http') {
        if ($current.Name.EndsWith('.body',[StringComparison]::Ordinal)) {
            # A replacement header can have identical contents (e.g. a refresh
            # of the same metadata). Compare the partner's frozen time too.
            $metadata = $current.FullName.Substring(0,$current.FullName.Length - 5)
            if ((Get-FileHash -LiteralPath $metadata -Algorithm SHA256 -ErrorAction Stop).Hash -cne
                $Entry.PipMetadataDigest -or
                [IO.File]::GetLastWriteTimeUtc($metadata).Ticks -ne $Entry.PipMetadataMtimeUtc) { return $false }
        } elseif ($ForRemoval -and (Test-Path -LiteralPath ($current.FullName + '.body') -ErrorAction Stop)) {
            # If the body could not be removed, retain its metadata too.
            return $false
        }
    }
    $current.Refresh()
    return ($current.Exists -and [long]$current.Length -eq $Entry.PortablePlannedSize -and
        [long]$current.LastWriteTimeUtc.Ticks -eq $Entry.MtimeUtc -and
        (-not $ForRemoval -or (Test-PlannableCleanupNode $current $Directory $Kind)))
}

function Remove-FrozenCleanupEntry($Entry,[string]$Directory,[string]$Kind,[hashtable]$Pair) {
    # Absence is not a receipt: another writer could have moved the body
    # since preview. Only this pass's successful body deletion authorizes its header.
    if ($Kind -eq 'pip-http' -and ($null -eq $Pair -or
        (-not $Entry.FullName.EndsWith('.body',[StringComparison]::Ordinal) -and
         $Pair['body'] -cne ($Entry.FullName + '.body')))) { return $false }
    if (-not (Test-FrozenCleanupEntry $Entry $Directory $Kind -ForRemoval)) { return $false }
    if ($Entry.IsDirectory) {
        # Never follow or recursively consume children that arrived after the preview.
        [IO.Directory]::Delete($Entry.FullName, $false)
    } else {
        [IO.File]::Delete($Entry.FullName)
    }
    if (Test-Path -LiteralPath $Entry.FullName -ErrorAction Stop) { return $false }
    if ($Kind -eq 'pip-http') { $Pair['body'] = $Entry.FullName }
    return $true
}

function Format-CleanupRelativePath([string]$Path) {
    $relative = (Resolve-FullPath $Path).Substring((Resolve-FullPath $Root).Length + 1)
    # Quote the relative path; no absolute paths, hash values or file contents.
    $quoted = ConvertTo-Json -InputObject $relative -Compress
    return [regex]::Replace($quoted, '[\p{Cc}\p{Cf}]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
}

$targets = @(Get-PortableCleanupTargets -FullReset:$FullReset -KeepSkills:$PreserveSkills -KeepWork:$PreserveWork -KeepPlugins:$PreservePlugins)
Write-Host ""
Write-Host "AI Portable - 缓存 / 运行残留清理" -ForegroundColor Cyan
Write-Host '以下路径均相对于当前便携包。'
Write-Host "本次清理范围："
Write-Host ("  Skills  ：" + $(if ($PreserveSkills) {'保留'} else {'清理'}))
Write-Host ("  work    ：" + $(if ($PreserveWork) {'保留'} else {'清理'}))
Write-Host ("  Plugins ：" + $(if ($PreservePlugins) {'保留'} else {'清理'}))
if ($FullReset) {
    Write-Host '  旧版重置范围：Codex 对话、历史、工具资料和共享浏览器网站登录。保留受保护认证和规则，不处理 antigravity 目录。' -ForegroundColor Red
} else {
    Write-Host '  仅清已识别的双核心和浏览器可重建缓存；保留本地对话、认证、配置、浏览器 Cookies / 网站登录和未明确选择的用户资料。'
}
if (-not $PreserveSkills) { Write-Host '注意：会删除 home\skills 下的内置技能、用户修改和自定义技能；要保留请使用 -PreserveSkills。' -ForegroundColor Red }
if (-not $PreserveWork) { Write-Host "注意：本次会清理 work 工作区中的项目文件。" -ForegroundColor Red }

$plan=@(); $grand=0L
try {
# 仅枚举已定义的运行期目录；包根的用户工作簿等文件不进入清理计划。
foreach ($target in $targets) {
    $p = Join-Path $Root $target.Relative
    Assert-PackagePath $p
    if (-not (Test-Path -LiteralPath $p -PathType Container -ErrorAction Stop)) { continue }
    if (Test-IsProtectedPath $p) { continue }
    if ($FullReset) {
        $items = @(Get-RemovableItems $p)
        foreach ($it in $items) { $it | Add-Member PortablePlannedSize ([long](Get-ItemSize $it)) -Force }
    } else {
        $nodes = @(if ($target.Kind -eq 'explicit') { Get-FrozenExplicitNodes $p } else { Get-RebuildableCacheItems $p $target.Kind })
        $items = @(foreach ($node in $nodes) { Get-FrozenCleanupEntry $node $p $target.Kind })
    }
    if ($items.Count -eq 0) { continue }
    $size = 0L
    foreach ($it in $items) { $size += [long]$it.PortablePlannedSize }
    $plan += [pscustomobject]@{Dir=$target.Relative;Path=$p;Kind=$target.Kind;Items=$items;Count=$items.Count;Size=$size}
    $grand+=$size
}
} catch {
    Write-Host ("CLEANUP_PLAN_FAILED rows=" + $plan.Count + " (incomplete enumeration; no cleanup performed)") -ForegroundColor Red
    exit 1
}
if ($plan.Count -eq 0) {
    Write-Host "没有选中可安全清理的项目。" -ForegroundColor Green
}

Write-Host ""
Write-Host "将清理以下内容：" -ForegroundColor Yellow
foreach ($row in $plan) {
    $scope = if ($FullReset) { '完整重置' }
             elseif ($row.Kind -eq 'explicit') { '手动选择' }
             elseif ($row.Dir.StartsWith('cache\browser\')) { '共享浏览器' }
             elseif ($row.Dir.StartsWith('antigravity\')) { 'Antigravity' }
             elseif ($row.Dir.StartsWith('tmp\')) { 'Codex' }
             else { '基础工具' }
    Write-Host ("  [{0}] {1,-18} {2,5} 项  {3,12:N0} 字节" -f $scope,$row.Dir,$row.Count,$row.Size)
}
Write-Host ("  ---- 合计约 " + [math]::Round($grand / 1MB, 2) + " MB ----") -ForegroundColor Yellow
if ($FullReset) {
    Write-Host '完整重置仅显示上方范围摘要：执行时会按原规则重新检查已选目录，并可能重建配置；不是逐路径清单。' -ForegroundColor Red
} else {
    Write-Host '本次逐路径清单（只会处理这些项目；目录到删除时必须为空）：'
    foreach ($row in $plan) {
        foreach ($entry in $row.Items) {
            $label = if ($entry.IsDirectory) { '空目录' } else { '文件' }
            Write-Host ("  [{0}] {1}" -f $label,(Format-CleanupRelativePath $entry.FullName))
        }
    }
}
if ($WhatIf) { [Console]::WriteLine('CLEANUP_PREVIEW'); Write-Host "[预览模式] 未删除任何文件。" -ForegroundColor Cyan; if ($null -ne $CleanupPackageFileLock) { $CleanupPackageFileLock.Dispose(); $CleanupPackageFileLock = $null }; exit 0 }
if (-not $Yes) { if (-not (Read-YesNo "确认执行清理？" 'N')) { [Console]::WriteLine(); [Console]::WriteLine('CLEANUP_CANCELLED'); Write-Host "已取消，未删除任何文件。" -ForegroundColor Cyan; if ($null -ne $CleanupPackageFileLock) { $CleanupPackageFileLock.Dispose(); $CleanupPackageFileLock = $null }; exit 0 } }
# Preserve the exact legacy bytes before the first destructive operation.
# The next launcher parses them strictly and commits the sidecar before removal.
if ($FullReset) {
    try { Save-UnmigratedExtensionConfig }
    catch { Write-Host 'CLEANUP_LEGACY_PRESERVATION_FAILED; no cleanup performed.' -ForegroundColor Red; exit 1 }
}
if (-not $FullReset) {
    try {
        foreach ($row in $plan) {
            if ($row.Kind -eq 'chromium-http') {
                $snapshot = Get-SafeTreeSnapshot $row.Path
                if (-not $snapshot.Safe) { throw 'Cleanup snapshot changed.' }
                $mixed = Get-ChromiumBlockfileFolders $snapshot
            }
            foreach ($entry in $row.Items) {
                if ($row.Kind -eq 'chromium-http' -and $mixed.ContainsKey([IO.Path]::GetDirectoryName($entry.FullName))) {
                    throw 'Cache layout changed.'
                }
                if (-not (Test-FrozenCleanupEntry $entry $row.Path $row.Kind)) { throw 'Cleanup snapshot changed.' }
            }
        }
    } catch {
        Write-Host 'CLEANUP_SNAPSHOT_CHANGED：计划已变化，未删除任何文件；请重新预览。' -ForegroundColor Yellow
        exit 1
    }
}

$freed=0L; $errs=0
# A locked/unremovable child can make directory removal throw after earlier
# items have already been removed (including generated config.toml).
# Count that item as failed and finish the existing cleanup/bootstrap path.
# Each remaining item still goes through its original path/tree checks.
foreach ($row in $plan) {
    $pair = @{}
    foreach ($item in $row.Items) {
        try {
            $removed = if ($FullReset) { Remove-PortableItem $item } else { Remove-FrozenCleanupEntry $item $row.Path $row.Kind $pair }
            if ($removed) {
                if ($item.PSObject.Properties['PortablePlannedSize']) { $freed += [long]$item.PortablePlannedSize }
            } else {
                $errs++
                if (-not $FullReset) {
                    Write-Host ("[跳过] 项目已变化、受保护或无法清理：" + (Format-CleanupRelativePath $item.FullName)) -ForegroundColor Yellow
                }
            }
        } catch {
            $errs++
            Write-Host ("[失败] 无法完整清理：" + (Format-CleanupRelativePath $item.FullName)) -ForegroundColor Yellow
        }
    }
}
if ($FullReset) {
    try {
        Restore-CleanupSkeleton
        # config.toml is generated runtime state, not persistent user configuration.
        # Recreate a location-independent fail-safe bootstrap instead of preserving a
        # possibly stale maintenance/YOLO snapshot. portable-extensions.toml is kept.
        # cap_sid is intentionally preserved once Windows creates it: it is a sandbox
        # capability-SID ledger tied to NTFS ACLs, not an ordinary disposable cache.
        Write-SafeBootstrapConfig
    } catch {
        $errs++
        Write-Host ("[失败] 无法重建安全 bootstrap config：" + $_.Exception.Message) -ForegroundColor Red
    }
}
Write-Host ""
if ($errs -eq 0) { Write-Host ("清理完成，释放约 " + [math]::Round($freed / 1MB, 2) + " MB。") -ForegroundColor Green }
else { Write-Host ("清理基本完成（释放约 " + [math]::Round($freed / 1MB, 2) + " MB），但有 $errs 项失败或受保护未删除。") -ForegroundColor Yellow }
if ($null -ne $CleanupPackageFileLock) { $CleanupPackageFileLock.Dispose(); $CleanupPackageFileLock = $null }
if ($errs -gt 0) { exit 1 }
exit 0

} finally {
    if ($null -ne $CleanupGoogleLock) { $CleanupGoogleLock.Dispose() }
    if ($null -ne $CleanupBrowserFileLock) {
        try { $CleanupBrowserFileLock.Dispose() } catch {}
        $CleanupBrowserFileLock = $null
    }
    if ($null -ne $CleanupPackageFileLock) {
        try { $CleanupPackageFileLock.Dispose() } catch {}
        $CleanupPackageFileLock = $null
    }
}
