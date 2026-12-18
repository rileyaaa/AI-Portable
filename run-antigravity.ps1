#Requires -Version 5.1
$env:PSModulePath = [IO.Path]::Combine($PSHOME, 'Modules')
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$nativeArgs = @($args)
function Test-AntigravityNeedsSkillSync {
    param([string[]]$Arguments)
    # G, the unconfigured chooser, and account/status menu entries do not
    # use shared skills. The adapter still requires a successful sync before
    # launching an actual session from either menu.
    if ($Arguments.Count -eq 0 -or
        ($Arguments.Count -eq 1 -and $Arguments[0] -ceq '--antigravity-menu')) { return $false }
    # Use the same exact, case-sensitive maintenance forms as the Python adapter.
    # An option's value that happens to say --help or login is not maintenance.
    # Exact native model help must work even if shared skills are unavailable.
    if (($Arguments.Count -eq 1 -and $Arguments[0] -ceq 'help') -or
        ($Arguments.Count -eq 2 -and (($Arguments[0] -ceq 'help' -and $Arguments[1] -ceq 'models') -or
         ($Arguments[0] -ceq 'models' -and $Arguments[1] -cin @('--help','-h'))))) { return $false }
    # Published release notes use the selected Google proxy, but no shared skills.
    if ($Arguments[0] -ceq 'changelog' -and
        ($Arguments.Count -eq 1 -or
         ($Arguments.Count -eq 2 -and $Arguments[1] -cin @('--help','-h')))) { return $false }
    # The local history listing does not use agent skills. Keep it available
    # even when the unrelated shared guides cannot be read or published.
    if ($Arguments.Count -ge 2 -and $Arguments[0] -ceq 'conversations') {
        if ($Arguments.Count -eq 2 -and $Arguments[1] -cin @('--help','-h')) { return $false }
        if ($Arguments[1] -ceq 'list') {
            if ($Arguments.Count -eq 3 -and $Arguments[2] -cin @('--help','-h')) { return $false }
            for ($i = 2; $i -lt $Arguments.Count; $i++) {
                $item = $Arguments[$i]
                if ($item -cmatch '^--(?:sort=(?:size|age)|limit=[0-9]+)$') { continue }
                if ($item -ceq '--sort' -and $i + 1 -lt $Arguments.Count -and
                    $Arguments[$i + 1] -cin @('size','age')) { $i++; continue }
                if ($item -ceq '--limit' -and $i + 1 -lt $Arguments.Count -and
                    $Arguments[$i + 1] -cmatch '^[0-9]+$') { $i++; continue }
                return $true
            }
            return $false
        }
    }

    if ($Arguments.Count -eq 1) {
        return ($Arguments[0] -cnotin @('--antigravity-check','--antigravity-backup-export','--antigravity-backup-restore','--version','-v','--help','-h','login','logout'))
    }
    if ($Arguments.Count -eq 2) {
        if ($Arguments[0] -ceq 'login') {
            return ($Arguments[1] -cnotin @('--status','--no-browser','--help','-h'))
        }
        if ($Arguments[0] -ceq 'logout') {
            return ($Arguments[1] -cnotin @('--help','-h'))
        }
    }
    return $true
}
if ($Root.Contains(';') -or $Root -notmatch '^[A-Za-z]:\\') { throw 'Unsupported package path.' }
$automation = Join-Path $Root 'tool\automation\portable-automation.ps1'
for ($p = $automation; $p; $p = [IO.Path]::GetDirectoryName($p)) {
    $item = Get-Item -LiteralPath $p -Force
    if ($item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        ([string]$item.Mode).Contains('l')) { throw 'Unsafe bootstrap path.' }
}
. $automation
$lockPath = Assert-AutomationPath $Root (Join-Path $Root '.antigravity.instance.lock') -MayNotExist
try { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
catch {
    $cause = $_.Exception
    while ($cause.InnerException) { $cause = $cause.InnerException }
    if ($cause -is [IO.IOException] -and (($cause.HResult -band 0xffff) -in @(32,33))) {
        Write-Host 'Antigravity 已在另一个窗口运行，或便携包正在维护。请等它退出后再试。[AGY-BUSY]'
        exit 81 # The interactive AI picker maps this to Back; direct commands stay nonzero.
    }
    [Console]::Error.WriteLine('无法打开 Antigravity 的便携状态锁，请检查目录的写入权限。[AGY-LOCK-OPEN]')
    exit 2
}

$session = $null
try {
    foreach ($file in @('tool\portable-process.ps1','tool\antigravity-skills.ps1',
        'tool\antigravity\menu.py','tool\antigravity-core.ps1','cores\antigravity\antigravity-core.json',
        'tool\python\python.exe','tool\node\node.exe')) {
        [void](Assert-AutomationPath $Root (Join-Path $Root $file))
    }
    . (Join-Path $Root 'tool\portable-process.ps1')
    . (Join-Path $Root 'tool\antigravity-skills.ps1')
    $private = New-AutomationDirectory $Root (Join-Path $Root 'antigravity')
    $profileHome = New-AutomationDirectory $Root (Join-Path $private 'home')
    $work = New-AutomationDirectory $Root (Join-Path $Root 'work')
    [void](New-AutomationDirectory $Root (Join-Path $Root 'tmp'))
    $session = New-AutomationDirectory $Root (Join-Path $private ('tmp\' + [guid]::NewGuid().ToString('N')))
    # Do not import env.ps1, API configuration or inherited provider credentials.
    $keep = 'COMPUTERNAME','USERNAME','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS',
        'TERM','TERM_PROGRAM','WT_SESSION','COLORTERM','NO_COLOR','LANG','LC_ALL','PSModulePath',
        'SystemRoot','WINDIR','SystemDrive','ComSpec','PSExecutionPolicyPreference','PSModuleAnalysisCachePath'
    foreach ($key in @([Environment]::GetEnvironmentVariables().Keys)) {
        if ($key -notin $keep) { [Environment]::SetEnvironmentVariable($key, $null) }
    }
    $system = [Environment]::SystemDirectory
    $env:SystemRoot = $env:WINDIR = [IO.Path]::GetDirectoryName($system)
    $env:SystemDrive = [IO.Path]::GetPathRoot($system).TrimEnd('\')
    $env:ComSpec = Join-Path $system 'cmd.exe'
    $env:PATHEXT = '.COM;.EXE;.BAT;.CMD'
    $env:NoDefaultCurrentDirectoryInExePath = '1'
    $env:PSModuleAnalysisCachePath = 'NUL'
    $env:POWERSHELL_TELEMETRY_OPTOUT = '1'
    $env:HOME = $env:USERPROFILE = $profileHome
    $env:HOMEDRIVE = $Root.Substring(0,2)
    $env:HOMEPATH = $profileHome.Substring(2)
    $env:TEMP = $env:TMP = $env:TMPDIR = $session
    $env:AGY_CLI_DISABLE_AUTO_UPDATE = 'true'
    $env:AGY_CLI_FORCE_FILE_TOKEN_STORAGE = '1'
    $env:ANTIGRAVITY_PORTABLE_ROOT = $Root
    $env:ANTIGRAVITY_PORTABLE_WORK = $work
    $env:ANTIGRAVITY_PORTABLE_HOME = $profileHome
    $env:ANTIGRAVITY_PORTABLE_SKILLS = Join-Path $Root 'home\skills'
    $env:ANTIGRAVITY_PORTABLE_CHROME = Join-Path $Root 'b01\chrome.exe'
    $env:ANTIGRAVITY_PORTABLE_PLAYWRIGHT = Join-Path $Root 'tool\automation\playwright\node_modules\playwright'
    $env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = '1'
    $dirs = @{
        APPDATA='appdata\roaming'; LOCALAPPDATA='appdata\local'; PROGRAMDATA='appdata\program'
        XDG_CONFIG_HOME='appdata\config'; XDG_DATA_HOME='appdata\data'; XDG_STATE_HOME='appdata\state'
        XDG_CACHE_HOME='cache\xdg'; NPM_CONFIG_CACHE='cache\npm'; NPM_CONFIG_PREFIX='cache\npm-prefix'
        PNPM_STORE_DIR='cache\pnpm-store'; NPM_CONFIG_STORE_DIR='cache\pnpm-store'; PNPM_CONFIG_STORE_DIR='cache\pnpm-store'
        PYTHONUSERBASE='cache\python-userbase'; PYTHONPYCACHEPREFIX='cache\pycache'; PIP_CACHE_DIR='cache\pip'
        NODE_COMPILE_CACHE='cache\node'; COREPACK_HOME='cache\corepack'; PLAYWRIGHT_BROWSERS_PATH='cache\playwright'
        PYINSTALLER_CONFIG_DIR='cache\pyinstaller'; MPLCONFIGDIR='cache\matplotlib'
        DOTNET_CLI_HOME='appdata\dotnet'; NUGET_PACKAGES='cache\nuget'
        NUGET_HTTP_CACHE_PATH='cache\nuget-http'; NUGET_PLUGINS_CACHE_PATH='cache\nuget-plugins'
        GEMINI_HOME='home\.gemini'; ANDROID_USER_HOME='home\.android'; GRADLE_USER_HOME='cache\gradle'
    }
    foreach ($key in $dirs.Keys) {
        [Environment]::SetEnvironmentVariable($key,(New-AutomationDirectory $Root (Join-Path $private $dirs[$key])))
    }
    $env:ALLUSERSPROFILE = $env:PROGRAMDATA
    $env:ANTIGRAVITY_PORTABLE_ANDROID_TOOLS = Join-Path $Root 'tool\android\platform-tools'
    $env:ANDROID_SDK_HOME = $profileHome
    $env:ADB_VENDOR_KEYS = Join-Path $env:ANDROID_USER_HOME 'adbkey'
    $env:ANDROID_ADB_LOG_PATH = Join-Path $session 'adb.log'
    $env:PIP_CONFIG_FILE = 'nul'
    $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
    $env:COREPACK_ENV_FILE = '0'
    $env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
    $env:GIT_TERMINAL_PROMPT = '0'
    $env:PYTHONUTF8 = $env:PYTHONNOUSERSITE = $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:NPM_CONFIG_USERCONFIG = Join-Path $profileHome '.npmrc'
    $env:NPM_CONFIG_GLOBALCONFIG = Join-Path $env:NPM_CONFIG_CACHE 'global.npmrc'
    $env:NPM_CONFIG_UPDATE_NOTIFIER = 'false'
    $env:NODE_REPL_HISTORY = Join-Path $profileHome '.node_repl_history'
    $env:GIT_CONFIG_NOSYSTEM = '1'
    $env:GIT_CONFIG_GLOBAL = Join-Path $profileHome '.gitconfig'
    $env:GIT_CEILING_DIRECTORIES = $Root
    $paths = foreach ($rel in @('bin','python','python\Scripts','node','git\cmd','android\cli\bin',
        'android\sdk\platform-tools','android\jdk\bin')) {
        $path = Join-Path $Root ('tool\' + $rel)
        if ([IO.Directory]::Exists($path)) { Assert-AutomationPath $Root $path -Directory }
    }
    # Global npm commands belong to this profile, after bundled and Windows tools.
    $env:Path = (@($paths) + @($system,$env:SystemRoot,(Join-Path $system 'Wbem'),$PSHOME,$env:NPM_CONFIG_PREFIX)) -join ';'
    foreach ($rel in @('antigravity-cli\settings.json','config\mcp_config.json')) {
        [void](Assert-AutomationPath $Root (Join-Path $env:GEMINI_HOME $rel) -MayNotExist)
    }
    # Diagnostics and standalone account commands do not need to publish skills.
    # Interactive sessions keep the existing sync and all package path checks.
    if (Test-AntigravityNeedsSkillSync $nativeArgs) {
        Sync-AntigravitySkills -Root $Root -Home $profileHome
    }
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = Join-Path $Root 'tool\python\python.exe'
    $psi.WorkingDirectory = $work
    $psi.UseShellExecute = $false
    $psi.EnvironmentVariables.Remove('PSExecutionPolicyPreference')
    $argv = @('-I','-B','-X','utf8','-u',(Join-Path $Root 'tool\antigravity\menu.py')) + $nativeArgs
    $psi.Arguments = (@($argv | ForEach-Object { ConvertTo-AutomationArgument $_ }) -join ' ')
    $result = Invoke-PortableProcess -StartInfo $psi -PackageRoot $Root -TimeoutMs 0
    exit $result.ExitCode
} finally {
    try {
        if ($session) {
            Assert-AutomationTree -Root $Root -Path $session
            Remove-Item -LiteralPath $session -Recurse -Force
        }
    } catch { Write-Warning '本次临时目录未清空，请关闭占用程序后重试。' }
    $lock.Dispose()
}
