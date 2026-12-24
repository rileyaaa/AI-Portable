# ============================================================
# AI Portable 隔离检查脚本
# 默认只检查包内；读取真实用户目录/注册表属于包外操作，必须显式授权。
# 用法：
#   .\检查隔离.ps1                       # 仅包内
#   .\检查隔离.ps1 -ScanHostResidue      # 本次明确允许只读扫描宿主残留
#   .\检查隔离.ps1 -PromptHostScan       # 交互询问一次
# ============================================================
param(
    [switch]$Pause,
    [switch]$ScanHostResidue,
    [switch]$PromptHostScan,
    [switch]$PackageOnly
)

$ErrorActionPreference = "Stop"
if ($PackageOnly -and ($ScanHostResidue -or $PromptHostScan)) { throw "包内检查不能与宿主扫描同时指定。" }
$Root = [System.IO.Path]::GetFullPath((Split-Path -Parent $MyInvocation.MyCommand.Path)).TrimEnd("\\")
# Match the other direct PS1 entry points: validate the entry and every
# ancestor before creating any runtime directory or reading package state.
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
        throw '隔离检查入口及其祖先目录不能是 hardlink/reparse/link。'
    }
}

function Test-IsUnderDirectory {
    param([string]$Path, [string]$Directory)
    try {
        if ([string]::IsNullOrWhiteSpace($Path) -or [string]::IsNullOrWhiteSpace($Directory)) { return $false }
        $fullPath = [System.IO.Path]::GetFullPath($Path).TrimEnd("\\")
        $baseDir = [System.IO.Path]::GetFullPath($Directory).TrimEnd("\\")
        if (-not (Test-Path -LiteralPath $baseDir)) { return $false }
        $baseItem = Get-Item -LiteralPath $baseDir -Force -ErrorAction Stop
        if (($baseItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
        if ($fullPath.Equals($baseDir, [System.StringComparison]::OrdinalIgnoreCase)) { return $true }
        $prefix = $baseDir + "\"
        if (-not $fullPath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) { return $false }
        $relative = $fullPath.Substring($prefix.Length)
        $current = $baseDir
        foreach ($segment in @($relative -split '\\')) {
            if ([string]::IsNullOrWhiteSpace($segment)) { continue }
            $current = Join-Path $current $segment
            if (Test-Path -LiteralPath $current) {
                $item = Get-Item -LiteralPath $current -Force -ErrorAction Stop
                if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
            }
        }
        return $true
    } catch { return $false }
}

$PortableHome = Join-Path $Root "home-runtime"
$PortableAppData = Join-Path $Root "appdata"
$PortableLocalAppData = Join-Path $Root "localappdata"
$PortableProgramData = Join-Path $Root "programdata"
$PortableTmp = Join-Path $Root "tmp"
$PortableCache = Join-Path $Root "cache"

$env:HOME=$PortableHome; $env:USERPROFILE=$PortableHome
$env:APPDATA=$PortableAppData; $env:LOCALAPPDATA=$PortableLocalAppData
$env:PROGRAMDATA=$PortableProgramData; $env:ALLUSERSPROFILE=$PortableProgramData
$env:TEMP=$PortableTmp; $env:TMP=$PortableTmp; $env:TMPDIR=$PortableTmp
$env:XDG_CACHE_HOME=$PortableCache; $env:XDG_CONFIG_HOME=$PortableAppData
$env:XDG_DATA_HOME=$PortableLocalAppData; $env:XDG_STATE_HOME=Join-Path $PortableLocalAppData "state"
$env:PSModuleAnalysisCachePath='NUL'
$env:PIP_CACHE_DIR=Join-Path $PortableCache "pip"; $env:PYTHONUSERBASE=Join-Path $PortableCache "python-userbase"
$env:PYTHONPYCACHEPREFIX=Join-Path $PortableCache "pycache"; $env:NPM_CONFIG_CACHE=Join-Path $PortableCache "npm"
$env:NPM_CONFIG_PREFIX=Join-Path $PortableCache "npm-prefix"; $env:NPM_CONFIG_GLOBALCONFIG=Join-Path $PortableCache "npm\global.npmrc"
$env:NPM_CONFIG_USERCONFIG=Join-Path $PortableHome ".npmrc"
$env:CODEX_INSTALL_DIR=$Root; $env:POWERSHELL_TELEMETRY_OPTOUT="1"

if ($PromptHostScan -and -not $ScanHostResidue) {
    $answer = Read-Host "隔离检查需要读取真实用户目录和 HKCU 注册表才能扫描包外残留。是否仅本次允许只读扫描宿主？(y/N)"
    if ($answer -match '^(?i:y|yes)$') { $ScanHostResidue = $true }
}

function Get-FixedPackageDirectoryState {
    param([string]$DirectoryRoot,[string]$Relative)
    # Only fixed names under the root already checked by this script's bootstrap.
    $segmentPattern = '(?:[a-z][a-z0-9_-]*|Version_History|Lib|7zip|@npmcli|_internal|pip-26[.]1[.]2[.]dist-info|[.](?:agents|gemini|android|sandbox|sandbox-bin|sandbox-secrets))'
    if ($Relative -cnotmatch ('\A' + $segmentPattern + '(?:\\' + $segmentPattern + ')*\z')) {
        return 'UNVERIFIABLE'
    }
    $current=$DirectoryRoot
    foreach ($segment in ($Relative -split '\\')) {
        try {
            $current=Join-Path $current $segment
            $item=Get-Item -LiteralPath $current -Force -ErrorAction Stop
        } catch {
            if ($_.CategoryInfo.Category -eq [System.Management.Automation.ErrorCategory]::ObjectNotFound -and
                $_.FullyQualifiedErrorId -ceq 'PathNotFound,Microsoft.PowerShell.Commands.GetItemCommand') {
                return 'MISSING'
            }
            return 'UNVERIFIABLE'
        }
        if ($null -eq $item -or $item.PSProvider.Name -ne 'FileSystem' -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
            ($item.PSObject.Properties['LinkType'] -and $item.LinkType) -or
            ([string]$item.Mode).Contains('l')) {
            return 'UNVERIFIABLE'
        }
        if (-not $item.PSIsContainer) { return 'WRONG_TYPE' }
    }
    return 'DIRECTORY'
}

function Write-FixedPackageDirectoryState {
    param([string]$Path,[string]$State,[switch]$Optional)
    switch ($State) {
        'DIRECTORY'  { Write-Host "  OK  $Path" }
        'MISSING'    {
            if ($Optional) { Write-Host "  提示：可选目录缺少：$Path" -ForegroundColor DarkGray }
            else { Write-Host "  缺少目录：$Path" -ForegroundColor Yellow }
        }
        'WRONG_TYPE' { Write-Host "  警告：不是目录（或父路径不是目录）：$Path" -ForegroundColor Yellow }
        default      { Write-Host "  警告：无法验证目录（可能为链接或无法读取）：$Path" -ForegroundColor Yellow }
    }
}

Write-Host "当前便携包目录： $Root" -ForegroundColor Cyan
Write-Host ""
Write-Output 'PACKAGE_PATH_SNAPSHOT=READ_ONLY_FIXED_PATHS_ONLY'
Write-Output 'HOST_WRITE_MONITOR=NOT_RUN'
Write-Host '只读检查固定路径，不初始化目录；未启动工具或监测运行写入。'
Write-Host "包根安全检查：" -ForegroundColor Green
Write-Host "  OK  入口及包根祖先不含 hardlink/junction/symlink/reparse point"

$KnownInside = @('cores\codex','cores\codex\codex-resources','cores\codex\codex-path','cores\antigravity',
    'home','home\skills','config','system','tool','tool\python','tool\node','tool\automation','b01')
$PackageWarnings = $false
Write-Host ""
Write-Host "包内固定目录快照：" -ForegroundColor Green
foreach ($relative in $KnownInside) {
    $state=Get-FixedPackageDirectoryState -DirectoryRoot $Root -Relative $relative
    Write-FixedPackageDirectoryState -Path (Join-Path $Root $relative) -State $state
    if ($state -ne 'DIRECTORY') { $PackageWarnings=$true }
}

# State directories are created on demand. Inspect only metadata for these
# fixed paths, including each ancestor. Never enumerate credentials or history.
Write-Host '按需生成的专属目录和共享浏览器目录：' -ForegroundColor Green
foreach ($relative in @(
    'work','logs','log','sqlite','login_json','tmp','cache','appdata','localappdata','programdata','home-runtime',
    'antigravity\logs','antigravity\log',
    'home\sessions','home\.sandbox','home\.sandbox-bin','home\.sandbox-secrets',
    'home\archived_sessions','home-runtime\.android','localappdata\state',
    'cache\powershell\modules','cache\xdg\node\corepack','cache\yarn','cache\pnpm',
    'cache\pnpm-store','cache\gradle','cache\maven',
    'cache\browser','cache\browser\profile','cache\browser\cache','cache\browser\runtime','cache\browser\runtime\npm-cache','cache\browser\downloads','cache\browser\crashes',
    'antigravity\home','antigravity\home\.gemini','antigravity\home\.gemini\antigravity-cli',
    'antigravity\home\.gemini\config\skills','antigravity\home\.android','antigravity\tmp',
    'antigravity\appdata\roaming','antigravity\appdata\local','antigravity\appdata\program',
    'antigravity\appdata\config','antigravity\appdata\data','antigravity\appdata\state','antigravity\appdata\dotnet',
    'antigravity\cache\xdg','antigravity\cache\npm','antigravity\cache\npm-prefix','antigravity\cache\node',
    'antigravity\cache\pip','antigravity\cache\pycache','antigravity\cache\python-userbase',
    'antigravity\cache\corepack','antigravity\cache\pnpm-store','antigravity\cache\playwright','antigravity\cache\gradle',
    'antigravity\cache\pyinstaller','antigravity\cache\matplotlib','antigravity\cache\nuget',
    'antigravity\cache\nuget-http','antigravity\cache\nuget-plugins')) {
    $state = Get-FixedPackageDirectoryState -DirectoryRoot $Root -Relative $relative
    if ($state -eq 'MISSING') { continue }
    Write-FixedPackageDirectoryState -Path (Join-Path $Root $relative) -State $state -Optional
    if ($state -ne 'DIRECTORY') {
        $PackageWarnings = $true
        Write-Output ('PACKAGE_STATE_INVALID=' + $relative.Replace('\','/'))
    }
}

function Get-CheckedPackageFile([string]$Relative,[switch]$Optional) {
    $parent = ([string](Split-Path -Parent $Relative)).Replace('/','\')
    if ($parent) {
        $state = Get-FixedPackageDirectoryState $Root $parent
        if ($Optional -and $state -eq 'MISSING') { return }
        if ($state -ne 'DIRECTORY') { throw 'Unsafe parent' }
    }
    try {
        $item = Get-Item -LiteralPath (Join-Path $Root $Relative) -Force -ErrorAction Stop
    } catch {
        if ($Optional -and $_.CategoryInfo.Category -eq [System.Management.Automation.ErrorCategory]::ObjectNotFound -and
            $_.FullyQualifiedErrorId -ceq 'PathNotFound,Microsoft.PowerShell.Commands.GetItemCommand') { return }
        throw
    }
    if ($item.PSIsContainer -or $item.LinkType -or ([string]$item.Mode).Contains('l') -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe package file' }
    return $item.FullName
}

# Validate only the three shipped launch profiles with bundled Python. Never
# execute the user's configuration or inspect env.local.ps1/credential values.
try {
    $profileTool = Get-CheckedPackageFile 'system\preferences.py'
    $profilePython = Get-CheckedPackageFile 'tool\python\python.exe'
    $profileState = @(& $profilePython -I -B -S -X utf8 $profileTool check)
    if ($LASTEXITCODE -or $profileState.Count -ne 1 -or $profileState[0] -cne 'PORTABLE_PROFILES=OK') {
        throw 'Invalid portable TOML profiles'
    }
    Write-Output 'PACKAGE_PROFILES=VALID_STATIC'
} catch {
    $PackageWarnings = $true
    Write-Output 'PACKAGE_PROFILES=INVALID'
    Write-Host '  警告：检查 config/codex.toml、antigravity.toml 和 network.toml；不读取账号或用户密钥。' -ForegroundColor Yellow
}

# Missing first-run settings are normal. A directory or link occupying the
# same name is not. Inspect metadata only; never open these state files.
foreach ($relative in @(
    'home\auth.json','home\auth-account-json.json','home\auth-browser.json','home\mode',
    'home\auth-transition.block','home\logout-account_json.block','home\logout-browser.block',
    'home\auth-google-antigravity.dat','data\antigravity\auth\auth-google-antigravity.dat',
    'data\codex\auth\auth-browser.json','data\codex\auth\auth-account-json.json',
    'env.local.ps1','home\config.toml','home-runtime\.npmrc','cache\npm\global.npmrc','home-runtime\.node_repl_history',
    'antigravity\home\.gemini\antigravity-cli\antigravity-oauth-token',
    'antigravity\home\.gemini\antigravity-cli\antigravity-oauth-token-unified',
    'antigravity\home\.gemini\antigravity-cli\antigravity-oauth-token-unified-session',
    'antigravity\home\.gemini\jetski-standalone-oauth-token',
    'antigravity\home\.gemini\jetski-standalone-oauth-token-unified',
    'antigravity\home\.gemini\jetski-standalone-oauth-token-unified-session',
    'antigravity\home\menu.json','antigravity\home\.gitconfig','antigravity\home\.npmrc',
    'antigravity\home\.node_repl_history','antigravity\cache\npm\global.npmrc',
    'antigravity\home\.gemini\antigravity-cli\settings.json','antigravity\home\.gemini\config\mcp_config.json',
    'cache\browser\runtime\npmrc','cache\browser\runtime\npm-globalrc','cache\browser\runtime\ps-module-cache')) {
    try {
        [void](Get-CheckedPackageFile -Relative $relative -Optional)
    } catch {
        $PackageWarnings = $true
        Write-Output ('PACKAGE_STATE_INVALID=' + $relative.Replace('\','/'))
    }
}

# run-codex refuses these even when they are ordinary files. Check the
# fixed slots only: never load settings, execute the installer or remove them.
foreach ($relative in @('home\.env','tool\node\install_tools.bat')) {
    try {
        if ($null -eq (Get-CheckedPackageFile -Relative $relative -Optional)) { continue }
    } catch {
        # A link, wrong type or unverifiable path must not look absent.
    }
    $PackageWarnings = $true
    Write-Output ('PACKAGE_STATE_INVALID=' + $relative.Replace('\','/'))
    Write-Host "  警告：Codex 启动时要求此路径不存在，请检查：$relative" -ForegroundColor Yellow
}

# A pending local restore is a known incomplete login transaction. Never
# open the backup, marker or native slots to diagnose it.
$googlePending = 'home\.agy-google-restore.pending'
try {
    $googleRestoreUnfinished = $null -ne (Get-CheckedPackageFile -Relative $googlePending -Optional)
} catch {
    $googleRestoreUnfinished = $true
}
if ($googleRestoreUnfinished) {
    $PackageWarnings = $true
    Write-Output ('PACKAGE_STATE_INVALID=' + $googlePending.Replace('\','/'))
    Write-Host '  Google 登录还原尚未完成；已保留备份与账号文件。' -ForegroundColor Yellow
}

Write-Host '离线核心校验（不启动 AI）：' -ForegroundColor Green
try {
    # Read only the release digest from the launcher. Do not execute it.
    $launcher = [IO.File]::ReadAllText((Get-CheckedPackageFile 'run-codex.ps1'))
    $pins = [regex]::Matches($launcher, '(?m)^\$ExpectedRuntimeManifestSha256 = "([a-fA-F0-9]{64})"\r?$')
    $manifestPath = Get-CheckedPackageFile 'cores\codex\runtime-manifest.json'
    if ($pins.Count -ne 1 -or (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash -ne $pins[0].Groups[1].Value) {
        throw 'Codex manifest mismatch'
    }
    $runtime = [IO.File]::ReadAllText($manifestPath) | ConvertFrom-Json
    foreach ($entry in $runtime.files.PSObject.Properties) {
        if ($entry.Name -cnotmatch '^cores/codex/(?:codex-path/)?[a-z0-9-]+\.(?:exe|json)$') { throw 'Unexpected runtime path' }
        $file = Get-CheckedPackageFile ($entry.Name.Replace('/','\'))
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $entry.Value.sha256) { throw 'Codex file mismatch' }
    }
    Write-Output 'CODEX_CORE=VERIFIED'
} catch {
    $PackageWarnings = $true
    Write-Output 'CODEX_CORE=UNVERIFIABLE'
    Write-Host '无法验证 cores\codex 的清单或运行组件，请检查完整包。' -ForegroundColor Yellow
}
try {
    $helper = Get-CheckedPackageFile 'tool\antigravity-core.ps1'
    . $helper
    [void](Resolve-AntigravityCore -Root $Root)
    Write-Output 'ANTIGRAVITY_CORE=VERIFIED'
} catch {
    $PackageWarnings = $true
    Write-Output 'ANTIGRAVITY_CORE=UNVERIFIABLE'
    Write-Host '无法验证 cores\antigravity 的清单或 agy.exe，请检查完整包。' -ForegroundColor Yellow
}
Write-Output 'ANTIGRAVITY_CREDENTIAL_STORE=NOT_INSPECTED'

# Check fixed package entry points, not directory names alone. Never execute a
# tool or infer filesystem paths from the browser inventory or user profiles.
function Get-InvalidSharedRuntimeFiles {
    $embedded = @(
        'tool/android/platform-tools/adb.exe', 'tool/android/platform-tools/AdbWinApi.dll',
        'tool/android/platform-tools/AdbWinUsbApi.dll',
        'tool/bin/7z.exe', 'tool/bin/7z.dll', 'tool/licenses/7zip/LICENSE.txt',
        'tool/node/node.exe', 'tool/python/python.exe', 'tool/python/python3.dll',
        'tool/python/python314.dll', 'tool/python/python314._pth', 'tool/python/python314.zip',
        'tool/python/vcruntime140.dll', 'tool/python/vcruntime140_1.dll',
        'tool/python/_ctypes.pyd', 'tool/python/libffi-8.dll', 'tool/python/libcrypto-3.dll',
        'tool/python/_ssl.pyd', 'tool/python/libssl-3.dll', 'tool/python/select.pyd',
        'tool/python/_socket.pyd', 'tool/python/_sqlite3.pyd', 'tool/python/sqlite3.dll',
        'tool/python/Lib/site-packages/pymupdf/_extra.pyd',
        'tool/python/Lib/site-packages/pymupdf/_mupdf.pyd',
        'tool/python/Lib/site-packages/pymupdf/mupdfcpp64.dll',
        'tool/python/Lib/site-packages/pymupdf/__init__.py',
        'tool/python/Lib/site-packages/pymupdf/_build.py',
        'tool/python/Lib/site-packages/pymupdf/_wxcolors.py',
        'tool/python/Lib/site-packages/pymupdf/extra.py',
        'tool/python/Lib/site-packages/pymupdf/mupdf.py',
        'tool/python/Lib/site-packages/pymupdf/table.py',
        'tool/python/Lib/site-packages/pymupdf/utils.py',
        'tool/python/Lib/site-packages/pymupdf4llm/__init__.py',
        'tool/python/Lib/site-packages/pymupdf4llm/helpers/get_text_lines.py',
        'tool/python/Lib/site-packages/pymupdf4llm/helpers/multi_column.py',
        'tool/python/Lib/site-packages/pymupdf4llm/helpers/progress.py',
        'tool/python/Lib/site-packages/pymupdf4llm/helpers/pymupdf_rag.py',
        'tool/python/Lib/site-packages/pymupdf4llm/helpers/utils.py',
        'tool/python/Lib/site-packages/pymupdf4llm/versions_file.py',
        'tool/python/Lib/site-packages/yaml/__init__.py',
        'tool/python/Lib/site-packages/yaml/composer.py',
        'tool/python/Lib/site-packages/yaml/constructor.py',
        'tool/python/Lib/site-packages/yaml/dumper.py',
        'tool/python/Lib/site-packages/yaml/emitter.py',
        'tool/python/Lib/site-packages/yaml/error.py',
        'tool/python/Lib/site-packages/yaml/events.py',
        'tool/python/Lib/site-packages/yaml/loader.py',
        'tool/python/Lib/site-packages/yaml/nodes.py',
        'tool/python/Lib/site-packages/yaml/parser.py',
        'tool/python/Lib/site-packages/yaml/reader.py',
        'tool/python/Lib/site-packages/yaml/representer.py',
        'tool/python/Lib/site-packages/yaml/resolver.py',
        'tool/python/Lib/site-packages/yaml/scanner.py',
        'tool/python/Lib/site-packages/yaml/serializer.py',
        'tool/python/Lib/site-packages/yaml/tokens.py'
    )
    # The launchers require these local Codex history helpers byte-for-byte.
    # This check only reads the fixed package members; it never runs them.
    $pinnedHistoryHelpers = @{
        'tool/codex-repair-resume.py' = 'c818bc960d2bc31f152eb6e5ed6d6864b2b203ad554f7667b05531cb95faa8a8'
        'tool/codex-resolve-resume-title.py' = 'f770a66ece4dd21c18bf83a44f0392f526fdf628ea2ccd62660e14d8e3a14a9d'
    }
    $required = $embedded + @($pinnedHistoryHelpers.Keys) + @(
        '启动AI.bat', '检查login_json.bat', '清理缓存.bat', '清理缓存.ps1', '检查隔离.bat', '检查隔离.ps1',
        'run-ai.ps1', 'run-codex.ps1', 'run-antigravity.ps1', 'env.ps1', 'login-json.ps1',
        'login-json-http.py', 'tool/portable-process.ps1', 'tool/antigravity/menu.py',
        'tool/antigravity-skills.py', 'tool/antigravity-skills.ps1', 'tool/codex-manual-login.py',
        'tool/portable-extension-toml.py','tool/portable-reset.py',
        'Version_History/AI_API_Get_Models_Cherry_Rules.bat',
        'tool/portable-adb.py',
        'tool/socks-http-bridge.py',
        'tool/python/_portable_skill.py',
        'tool/cli-versions.json', 'tool/bin/fd.exe', 'tool/bin/rg.exe', 'tool/bin/jq.exe',
        'tool/bin/portable-python-cli.py',
        'tool/bin/pip.cmd',
        'tool/bin/pip3.cmd',
        'tool/python/Lib/site-packages/pip/__init__.py',
        'tool/python/Lib/site-packages/pip-26.1.2.dist-info/entry_points.txt',
        'tool/python/Lib/site-packages/pip/_internal/cli/main.py',
        'tool/python/Lib/site-packages/pip/_internal/cli/main_parser.py',
        'tool/python/Lib/site-packages/pip/_internal/commands/__init__.py',
        'tool/python/Lib/site-packages/pip/_internal/exceptions.py',
        'tool/node/node_modules/corepack/dist/corepack.js',
        'tool/node/node_modules/corepack/dist/lib/corepack.cjs',
        'tool/node/node_modules/corepack/package.json',
        'tool/node/node_modules/npm/package.json',
        'tool/node/node_modules/npm/bin/npm-cli.js',
        'tool/node/node_modules/npm/bin/npx-cli.js',
        'tool/node/node_modules/npm/node_modules/@npmcli/config/lib/index.js',
        'tool/node/node_modules/npm/node_modules/@npmcli/config/lib/definitions/index.js',
        'tool/node/portable-npm.js', 'tool/node/corepack.cmd', 'tool/node/npm.cmd',
        'tool/node/npx.cmd', 'tool/automation/portable-automation.ps1',
        'tool/automation/start-browser.ps1', 'tool/automation/browser-bridge.js',
        'tool/automation/browser-task.js', 'tool/automation/playwright/node_modules/playwright/index.js',
        'tool/automation/versions.json',
        'tool/automation/browser-manifest.json',
        'tool/automation/dependency-manifest.json',
        'tool/automation/playwright/node_modules/playwright/package.json',
        'tool/automation/playwright/node_modules/playwright-core/package.json',
        'tool/automation/playwright/node_modules/playwright-core/index.js',
        'tool/automation/playwright/node_modules/playwright-core/browsers.json',
        'tool/automation/playwright/node_modules/playwright-core/lib/bootstrap.js',
        'tool/automation/playwright/node_modules/playwright-core/lib/coreBundle.js',
        'tool/automation/playwright/node_modules/playwright-core/lib/utilsBundle.js', 'b01/chrome.exe',
        'b01/chrome.dll', 'b01/chrome_elf.dll',
        'b01/icudtl.dat', 'b01/resources.pak', 'b01/v8_context_snapshot.bin'
    )
    $cli = $null
    $playwright = $null
    $automation = $null
    $inventory = $null
    foreach ($member in $required) {
        try {
            $file = Get-CheckedPackageFile ($member.Replace('/','\'))
            $stream = [IO.File]::OpenRead($file)
            try {
                if ($stream.Length -le 0) { throw 'Empty runtime file' }
                if ($member -match '\.(exe|dll|pyd)$' -and ($stream.ReadByte() -ne 77 -or $stream.ReadByte() -ne 90)) {
                    throw 'Missing Windows payload'
                }
                if ($null -eq $cli -and ($member -cin $embedded -or $member -cmatch '^tool/bin/(fd|rg|jq)[.]exe$')) {
                    $cli = [IO.File]::ReadAllText((Get-CheckedPackageFile 'tool\cli-versions.json')) | ConvertFrom-Json
                }
                if ($member -cin $embedded) {
                    $sha = $cli.runtime_sha256.$member
                    if ($cli.schemaVersion -ne 1 -or $sha -isnot [string] -or $sha -cnotmatch '^[a-f0-9]{64}$' -or
                        @($cli.runtime_sha256.psobject.Properties).Count -ne $embedded.Count -or
                        $member -cnotin $cli.runtime_sha256.psobject.Properties.Name) {
                        throw 'Invalid shared runtime inventory'
                    }
                    $stream.Position = 0
                    if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $sha) {
                        throw 'Shared runtime payload mismatch'
                    }
                }
                if ($pinnedHistoryHelpers.ContainsKey($member)) {
                    $stream.Position = 0
                    if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $pinnedHistoryHelpers[$member]) {
                        throw 'Codex local history helper mismatch'
                    }
                }
                if ($member -cmatch '^tool/bin/(fd|rg|jq)[.]exe$') {
                    $toolName = $Matches[1]
                    $rows = @($cli.tools | Where-Object { $_.name -ceq $toolName })
                    if ($cli.schemaVersion -ne 1 -or $cli.tools -isnot [array] -or $rows.Count -ne 1 -or
                        $rows[0].windows_path -cne $member -or $rows[0].windows_sha256 -cnotmatch '^[a-f0-9]{64}$') {
                        throw 'Invalid shared CLI inventory'
                    }
                    $stream.Position = 0
                    if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $rows[0].windows_sha256) {
                        throw 'Shared CLI payload mismatch'
                    }
                }
                if ($member.StartsWith('tool/automation/playwright/node_modules/')) {
                    # Only fixed entry points are read. The inventory supplies hashes, never paths.
                    if ($null -eq $playwright) {
                        $playwright = [IO.File]::ReadAllText((Get-CheckedPackageFile 'tool\automation\dependency-manifest.json')) | ConvertFrom-Json
                        $automation = [IO.File]::ReadAllText((Get-CheckedPackageFile 'tool\automation\versions.json')) | ConvertFrom-Json
                    }
                    $package = $member.Split('/')[4]
                    $sha = $playwright.files.$member
                    if ($automation.playwright -isnot [string] -or -not $automation.playwright -or
                        $automation.mcpImplementation -isnot [string] -or $automation.mcpImplementation -cne 'playwright-core' -or
                        $automation.playwrightMcp -isnot [string] -or $automation.playwrightMcp -cne $automation.playwright -or
                        $playwright.officialPackages.$package.version -isnot [string] -or
                        $playwright.officialPackages.$package.version -cne $automation.playwright -or
                        $sha -isnot [string] -or $sha -cnotmatch '^[a-f0-9]{64}$' -or
                        (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $sha) {
                        throw 'Playwright version or payload mismatch'
                    }
                    if ($member.EndsWith('/package.json')) {
                        $installed = [IO.File]::ReadAllText($file) | ConvertFrom-Json
                        if ($installed.version -isnot [string] -or $installed.version -cne $automation.playwright) {
                            throw 'Playwright installed version mismatch'
                        }
                    }
                }
                if ($member.StartsWith('b01/')) {
                    if ($null -eq $inventory) {
                        $inventory = [IO.File]::ReadAllText((Get-CheckedPackageFile 'tool\automation\browser-manifest.json')) | ConvertFrom-Json
                    }
                    if ($null -eq $automation) {
                        $automation = [IO.File]::ReadAllText((Get-CheckedPackageFile 'tool\automation\versions.json')) | ConvertFrom-Json
                    }
                    $pin = $inventory.files.$member
                    if ($inventory.schemaVersion -ne 2 -or $inventory.payloadDirectory -cne 'b01' -or
                        $inventory.browserVersion -isnot [string] -or -not $inventory.browserVersion -or
                        $inventory.revision -isnot [string] -or -not $inventory.revision -or
                        $automation.browser.version -isnot [string] -or $automation.browser.revision -isnot [string] -or
                        $inventory.browserVersion -cne $automation.browser.version -or
                        $inventory.revision -cne $automation.browser.revision -or
                        $null -eq $pin -or $pin.size -ne $stream.Length -or $pin.sha256 -cnotmatch '^[a-f0-9]{64}$') {
                        throw 'Invalid browser inventory'
                    }
                    $stream.Position = 0
                    if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $pin.sha256) {
                        throw 'Browser payload mismatch'
                    }
                }
            } finally { $stream.Dispose() }
        } catch { $member }
    }
}
$invalidRuntime = @(Get-InvalidSharedRuntimeFiles)
if ($invalidRuntime.Count) {
    $PackageWarnings = $true
    Write-Output 'SHARED_RUNTIME=UNVERIFIABLE'
    Write-Host '以下启动器或共用工具文件缺失、内容不完整或路径异常：' -ForegroundColor Yellow
    foreach ($member in $invalidRuntime) { Write-Output "SHARED_RUNTIME_MISSING_OR_INVALID=$member" }
} else {
    Write-Output 'SHARED_RUNTIME=OK'
}
# This check does not load libraries or search the host.
Write-Output 'PDF_CPP_RUNTIME=MSVCP140_NOT_PINNED'
Write-Host 'PDF 转换依赖 MSVCP140.dll，本包没有固定该文件。本次只检查包内清单，未验证本机能否加载。' -ForegroundColor Yellow

function Test-LegacyOpenPyxlRootTemp($item) {
    if ($null -eq $item -or $item.PSIsContainer) { return $false }
    if ([System.IO.Path]::GetDirectoryName($item.FullName).TrimEnd('\\') -ne $Root.TrimEnd('\\')) { return $false }
    return $item.Name -like 'openpyxl.*'
}
function Test-LoginJsonTempFile($item) {
    if ($null -eq $item -or $item.PSIsContainer) { return $false }
    return ($item.Name -like 'login-json-http-*' -or $item.Name -like 'login-json-probe-*.json' -or
        $item.Name -like 'login-json-*.body' -or $item.Name -like 'login-json-*.headers' -or
        $item.Name -like 'login-json-*.request.json' -or $item.Name -like 'login-json-*.stderr' -or
        $item.Name -like '__PSScriptPolicyTest_*' -or $item.Name -like 'openpyxl.*')
}
Write-Host ""
Write-Host "包内临时残留检查：" -ForegroundColor Green
$RootTempJunk=@(Get-ChildItem -LiteralPath $Root -Force -File -ErrorAction Stop | Where-Object { Test-LegacyOpenPyxlRootTemp $_ })
$TmpTempJunk=@(); $TmpDir=Join-Path $Root 'tmp'
$TmpState=Get-FixedPackageDirectoryState -DirectoryRoot $Root -Relative 'tmp'
$TmpExamined=$false
if ($TmpState -eq 'DIRECTORY') {
    try {
        $TmpTempJunk=@(Get-ChildItem -LiteralPath $TmpDir -Force -File -ErrorAction Stop | Where-Object { Test-LoginJsonTempFile $_ })
        $TmpExamined=$true
    } catch {}
}
if ($RootTempJunk.Count) { $PackageWarnings=$true; Write-Host "  发现包根旧版 openpyxl 临时残留：$($RootTempJunk.Count) 个" -ForegroundColor Yellow } else { Write-Host "  未发现包根旧版 openpyxl 临时残留" }
if ($TmpState -eq 'MISSING') { Write-Host '  tmp 尚未创建，无需检查其内容。' }
elseif (-not $TmpExamined) { $PackageWarnings=$true; Write-Host "  未检查 tmp 内临时残留：目录无法验证。" -ForegroundColor Yellow }
elseif ($TmpTempJunk.Count) { $PackageWarnings=$true; Write-Host "  发现 tmp 内账号检测临时残留：$($TmpTempJunk.Count) 个" -ForegroundColor Yellow } else { Write-Host "  未发现 tmp 内账号检测临时残留" }

Write-Host ""
# Count immediate entries only, without listing personal filenames,
# following linked directories or treating runtime logs as host leakage.
Write-Host '运行目录快照（只统计顶层条目，非包外写入判定）：' -ForegroundColor Green
foreach ($relative in @('tmp','log','logs','antigravity\tmp','antigravity\log','antigravity\logs')) {
    $state = Get-FixedPackageDirectoryState -DirectoryRoot $Root -Relative $relative
    $label = $relative.Replace('\','/')
    if ($state -eq 'MISSING') { Write-Output "PACKAGE_RUNTIME_ENTRIES=$label|MISSING"; continue }
    try {
        if ($state -ne 'DIRECTORY') { throw 'Invalid runtime directory' }
        $count = 0
        foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries((Join-Path $Root $relative))) { $count++ }
        Write-Output "PACKAGE_RUNTIME_ENTRIES=$label|$count"
    } catch {
        $PackageWarnings = $true
        Write-Output "PACKAGE_RUNTIME_ENTRIES=$label|UNVERIFIABLE"
    }
}
# Match path-shaped values in parsed metadata, not examples or links in
# the human-readable labels/descriptions. Keep other fields conservative.
function Get-MarketplacePathCandidates($Node) {
    if ($null -eq $Node) { return }
    if ($Node -is [string]) {
        foreach ($match in [regex]::Matches($Node, '(\.\.?[/\\][^"'']+|[A-Za-z]:[/\\][^"'']+)')) {
            $match.Value
        }
    } elseif ($Node -is [array]) {
        foreach ($entry in $Node) { Get-MarketplacePathCandidates $entry }
    } elseif ($Node -is [pscustomobject]) {
        foreach ($property in $Node.PSObject.Properties) {
            if ($property.Value -is [string] -and
                $property.Name -cin @('description','shortDescription','summary','displayName','title')) { continue }
            Get-MarketplacePathCandidates $property.Value
        }
    }
}
Write-Host "插件隔离检查（包内）：" -ForegroundColor Green
$CodexHome=Join-Path $Root 'home'; $PluginRoot=Join-Path $CodexHome 'plugins'; $PluginMarketplace=Join-Path $CodexHome '.agents\plugins\marketplace.json'
$PluginRootState=Get-FixedPackageDirectoryState -DirectoryRoot $Root -Relative 'home\plugins'
$MarketplaceParentState=Get-FixedPackageDirectoryState -DirectoryRoot $Root -Relative 'home\.agents\plugins'
Write-FixedPackageDirectoryState -Path $PluginRoot -State $PluginRootState -Optional
Write-FixedPackageDirectoryState -Path (Split-Path -Parent $PluginMarketplace) -State $MarketplaceParentState -Optional
if ($PluginRootState -in @('WRONG_TYPE','UNVERIFIABLE')) { $PackageWarnings=$true }
if ($MarketplaceParentState -in @('WRONG_TYPE','UNVERIFIABLE') -or
    ($MarketplaceParentState -eq 'DIRECTORY' -and -not (Test-IsUnderDirectory -Path $PluginMarketplace -Directory $Root))) {
    $PackageWarnings=$true
    Write-Host "  警告：Marketplace JSON 路径不安全或无法验证，未读取。" -ForegroundColor Yellow
} elseif ($MarketplaceParentState -eq 'DIRECTORY' -and (Test-Path -LiteralPath $PluginMarketplace)) {
    try {
        $marketItem=Get-Item -LiteralPath $PluginMarketplace -Force -ErrorAction Stop
        if ($marketItem.PSIsContainer -or
            ($marketItem.PSObject.Properties['LinkType'] -and $marketItem.LinkType) -or
            ([string]$marketItem.Mode).Contains('l')) {
            throw 'Marketplace must be a regular single-link file.'
        }
        $jsonText=[System.IO.File]::ReadAllText($PluginMarketplace)
        $catalog=$jsonText | ConvertFrom-Json
        Write-Host "  OK  Marketplace JSON 可解析"
        foreach ($ref in @(Get-MarketplacePathCandidates $catalog)) {
            $resolved=if ([IO.Path]::IsPathRooted($ref)){$ref}else{Join-Path $CodexHome $ref}
            if (-not (Test-IsUnderDirectory -Path $resolved -Directory $PluginRoot)) {
                $PackageWarnings=$true
                Write-Host '  警告：Marketplace 引用疑似越界，请检查插件路径。' -ForegroundColor Yellow
            }
        }
    } catch { $PackageWarnings=$true; Write-Host "  警告：Marketplace JSON 非安全普通文件、无法读取或格式错误" -ForegroundColor Yellow }
}
# A path warning is not authorization to enumerate the linked target.
if ($PluginRootState -eq 'DIRECTORY' -and (Test-IsUnderDirectory -Path $PluginRoot -Directory $Root)) {
    foreach ($dir in Get-ChildItem -LiteralPath $PluginRoot -Directory -Force -ErrorAction Stop) {
        $manifest=Join-Path $dir.FullName '.codex-plugin\plugin.json'
        if (-not (Test-IsUnderDirectory -Path $manifest -Directory $Root)) {
            $PackageWarnings=$true
            Write-Host "  警告：插件目录或清单路径不安全：$($dir.FullName)" -ForegroundColor Yellow
            continue
        }
        if (Test-Path -LiteralPath $manifest -PathType Leaf) { Write-Host "  OK  插件清单：$manifest" } else { Write-Host "  提示：缺少插件清单：$($dir.FullName)" -ForegroundColor DarkGray }
    }
}

function Get-RegistryValue { param([string]$Path,[string]$Name)
    try { $item=Get-ItemProperty -LiteralPath $Path -ErrorAction Stop; $prop=$item.PSObject.Properties[$Name]; if($null-ne $prop -and -not [string]::IsNullOrWhiteSpace([string]$prop.Value)){return [string]$prop.Value} } catch {
        if ($_.CategoryInfo.Category -ne [System.Management.Automation.ErrorCategory]::ObjectNotFound) { throw }
    }
    return ''
}
function Get-ActualKnownFolder { param([string]$EnvName,[string]$ShellName,[string]$SpecialFolder)
    $value=Get-RegistryValue 'HKCU:\Volatile Environment' $EnvName
    if([string]::IsNullOrWhiteSpace($value)-and $ShellName){$value=Get-RegistryValue 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders' $ShellName}
    if([string]::IsNullOrWhiteSpace($value)-and $SpecialFolder){$value=[Environment]::GetFolderPath($SpecialFolder)}
    return $value
}

$FoundHostResidue=$false
if ($ScanHostResidue) {
    Write-Host ""
    Write-Host "宿主只读残留检查（已获本次授权；仅检查预设路径是否存在）：" -ForegroundColor Green
    Write-Output 'HOST_RESIDUE_SCOPE=KNOWN_PATHS_ONLY'
    $ActualUserProfile=Get-ActualKnownFolder 'USERPROFILE' '' 'UserProfile'
    $ActualAppData=Get-ActualKnownFolder 'APPDATA' 'AppData' 'ApplicationData'
    $ActualLocalAppData=Get-ActualKnownFolder 'LOCALAPPDATA' 'Local AppData' 'LocalApplicationData'
    if (@($ActualUserProfile,$ActualAppData,$ActualLocalAppData | Where-Object { [string]::IsNullOrWhiteSpace($_) }).Count -gt 0) {
        throw 'Host residue enumeration incomplete: known folder unavailable.'
    }
    $targets=New-Object System.Collections.Generic.List[string]
    foreach($pair in @(
        @($ActualUserProfile,'.gemini'),@($ActualUserProfile,'.antigravity'),@($ActualUserProfile,'.agy'),
        @($ActualAppData,'Antigravity'),@($ActualLocalAppData,'Antigravity'),
        @($ActualAppData,'Google\Antigravity'),@($ActualLocalAppData,'Google\Antigravity'),
        @($ActualLocalAppData,'Programs\Antigravity'),@($ActualLocalAppData,'ms-playwright'),
        @($ActualUserProfile,'.codex'),@($ActualUserProfile,'.openai'),@($ActualUserProfile,'.agents\plugins'),@($ActualUserProfile,'plugins'),@($ActualAppData,'OpenAI'),@($ActualLocalAppData,'OpenAI'),@($ActualLocalAppData,'Programs\OpenAI\Codex'))){
        if(-not [string]::IsNullOrWhiteSpace([string]$pair[0])){$t=Join-Path $pair[0] $pair[1]; if(-not (Test-IsUnderDirectory -Path $t -Directory $Root)){$targets.Add($t)|Out-Null}}
    }
    foreach($p in $targets|Select-Object -Unique){if(Test-Path -LiteralPath $p -ErrorAction Stop){$FoundHostResidue=$true;Write-Host "  发现包外同名路径（来源未知）：$p" -ForegroundColor Yellow}else{Write-Host "  未发现：$p"}}
    $RootDrive=[IO.Path]::GetPathRoot($Root); $driveCache=Join-Path $RootDrive 'Microsoft\Windows\PowerShell\StartupProfileData-NonInteractive'
    if(-not (Test-IsUnderDirectory -Path $driveCache -Directory $Root) -and (Test-Path -LiteralPath $driveCache -ErrorAction Stop)){$FoundHostResidue=$true;Write-Host "  发现盘根 PowerShell 缓存：$driveCache" -ForegroundColor Yellow}
} else {
    Write-Host ""
    Write-Host "宿主残留检查：未执行。" -ForegroundColor DarkGray
    Write-Output 'HOST_RESIDUE_SCOPE=NOT_SCANNED'
    Write-Host "  原因：读取真实用户目录/注册表属于包外只读操作，尚未取得本次授权。" -ForegroundColor DarkGray
    Write-Host "  需要时运行：检查隔离.bat（会询问）或 检查隔离.ps1 -ScanHostResidue" -ForegroundColor DarkGray
}

Write-Host ""
if ($PackageWarnings) { Write-Output 'PACKAGE_CHECK=WARN' } else { Write-Output 'PACKAGE_CHECK=OK' }
if ($FoundHostResidue) { Write-Host "已发现宿主同名路径，可能来自已有安装；本脚本只报告，不删除包外内容。" -ForegroundColor Yellow }
elseif ($ScanHostResidue -and $PackageWarnings) { Write-Host "宿主常见残留未发现；包内仍有警告。" -ForegroundColor Yellow }
elseif ($ScanHostResidue) { Write-Host "宿主常见残留未发现。" -ForegroundColor Green }
elseif ($PackageWarnings) { Write-Host "包内检查完成，但有警告；宿主未扫描。" -ForegroundColor Yellow }
else { Write-Host "包内固定路径快照未发现警告；宿主未扫描。" -ForegroundColor Green }
Write-Host "这个快照不还原初始化前状态，不追踪进程写入，也不能判断已有残留由谁产生。零命中不等于无包外写入。" -ForegroundColor Yellow
Write-Host "仅在干净 Windows 测试环境用前后对照和进程文件访问记录验证实际写入。本脚本不扫描整台电脑、不清除宿主资料。"
Write-Host "注意：Windows 事件日志、杀毒记录、DNS/系统网络缓存等不属于应用目录，便携脚本无法完全阻止。"
if ($Pause) { pause }
