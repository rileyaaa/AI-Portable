#Requires -Version 5.1
param([Parameter(Mandatory=$true)][string]$Package)
$ErrorActionPreference = 'Stop'
$Package = [IO.Path]::GetFullPath($Package)
$Temp = [IO.Path]::GetFullPath($env:RUNNER_TEMP)
if ($env:GITHUB_ACTIONS -cne 'true' -or $env:OS -ne 'Windows_NT' -or
    -not $Package.StartsWith("$Temp\", [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use only a relocated disposable Windows package.'
}
$PortableWindowsRoot = [Environment]::GetFolderPath('Windows')
$audited = Join-Path $Package ('tmp\env-child-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($audited)
$native = Join-Path $Package 'tool\python\python.exe'
$probe = Join-Path $audited 'audit-child.py'
$expect = Join-Path $audited 'expected.json'
function Assert-Audit([bool]$Ok, [string]$Purpose) { if (-not $Ok) { throw $Purpose } }
$src = @'
from pathlib import Path
import json, os, sys
from ntpath import normcase
d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
ok = True
for name, val in d["expected"].items():
    seen = os.environ.get(name)
    same = normcase(seen or "") == normcase(val or "") if name.upper() in {"COMSPEC","SYSTEMROOT","WINDIR","SYSTEMDRIVE"} else seen == val
    os_baseline = name.upper() == "NUMBER_OF_PROCESSORS"
    if os_baseline:
        same = bool(seen and seen.isdecimal() and int(seen) > 0)
    print((("ENV_OS_BASELINE_RECEIPT " if os_baseline else "ENV_CHILD_RECEIPT ") if same else "ENV_CHILD_DIFF ") + d["lane"] + " " + name)
    ok &= same
raise SystemExit(0 if ok else 1)
'@
[IO.File]::WriteAllText($probe,$src,[Text.UTF8Encoding]::new($false))
function Start-Receipt($Start,[hashtable]$Expected,[string]$Lane) {
    $data = ConvertTo-Json ([ordered]@{lane=$Lane; expected=$Expected}) -Depth 8 -Compress
    [IO.File]::WriteAllText($expect,$data,[Text.UTF8Encoding]::new($false))
    $process=[Diagnostics.Process]::Start($Start)
    try {
        $out=$process.StandardOutput.ReadToEndAsync()
        $err=$process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(30000)) { $process.Kill(); throw "Child receipt timed out: $Lane" }
        $out.Result.TrimEnd() | Write-Output
        if ($process.ExitCode -ne 0) { throw "Native child did not receive the exact $Lane environment" }
    } finally { $process.Dispose() }
}
function Put([string]$Name,[string]$Value) { [Environment]::SetEnvironmentVariable($Name,$Value,'Process') }
$tok=$null;$errs=$null
$tree=[Management.Automation.Language.Parser]::ParseFile((Join-Path $Package 'run-codex.ps1'),[ref]$tok,[ref]$errs)
Assert-Audit ($errs.Count -eq 0) 'Codex launcher parse'
foreach ($n in 'Reset-CodexTrustedSystemEnvironment','Get-PortableFixedChildEnvironmentNames','Get-ConfiguredHeaderEnvironmentVariableNames','Set-ProcessEnvironmentValue','Set-CodexChildPortableEnvironment') {
    $f=@($tree.FindAll({param($a) $a -is [Management.Automation.Language.FunctionDefinitionAst]},$true) | Where-Object {$_.Name -ceq $n})
    Assert-Audit ($f.Count -eq 1) "Missing packaged launcher function: $n"
    . ([ScriptBlock]::Create($f[0].Extent.Text))
}
$fixed=@(Get-PortableFixedChildEnvironmentNames | Sort-Object -Unique)
Assert-Audit ($fixed.Count -ge 60) 'The proof must cover every fixed child name'
$PortablePsModules = Join-Path $audited 'modules'
$expected = @{}
try {
    # All values deliberately originate in this synthetic task, not the caller's profile.
    foreach ($n in $fixed) {
        $v = Join-Path $audited ("control-" + $n)
        # Windows must resolve its own command processor, not a fixture path.
        if ($n -ieq 'PATH') { $v = Join-Path $Package 'tool\python' }
        Put $n $v
        $expected[$n]=$v
    }
    Put 'QA_PERMITTED_HEADER' 'audit-header-fixture'
    Put 'QA_UNLISTED' 'must-not-propagate'
    Put 'CODEX_ENV_HTTP_HEADERS_TOML' '{ "X-Portable-Audit" = "QA_PERMITTED_HEADER" }'
    Put 'PSExecutionPolicyPreference' 'fixture-marker'
    $expected.QA_PERMITTED_HEADER = 'audit-header-fixture'
    $expected.QA_UNLISTED = $null
    $expected.PSExecutionPolicyPreference = $null
    $expected.CODEX_ENV_HTTP_HEADERS_TOML = '{ "X-Portable-Audit" = "QA_PERMITTED_HEADER" }'
    $expected.SystemRoot=$PortableWindowsRoot
    $expected.WINDIR=$PortableWindowsRoot
    $expected.SystemDrive=[IO.Path]::GetPathRoot($PortableWindowsRoot).TrimEnd('\')
    $expected.ComSpec=Join-Path $PortableWindowsRoot 'System32\cmd.exe'
    $expected.PATHEXT='.COM;.EXE;.BAT;.CMD'
    $expected.NUMBER_OF_PROCESSORS = [string][Environment]::ProcessorCount
    Put 'NUMBER_OF_PROCESSORS' $expected.NUMBER_OF_PROCESSORS
    $expected.NoDefaultCurrentDirectoryInExePath='1'
    $expected.PSModulePath=$PortablePsModules
    # An absent optional tool must remain absent, rather than resolving a host installation.
    foreach ($n in 'JAVA_HOME','ANDROID_HOME','ANDROID_SDK_ROOT') {
        [Environment]::SetEnvironmentVariable($n,$null,'Process')
        $expected[$n]=$null
    }
    $start=New-Object Diagnostics.ProcessStartInfo
    $start.FileName=$native
    $start.WorkingDirectory=$audited
    $start.Arguments='-I -B -X utf8 "' + $probe + '" "' + $expect + '"'
    $start.UseShellExecute=$false
    $start.RedirectStandardOutput=$true
    $start.RedirectStandardError=$true
    Set-CodexChildPortableEnvironment -ProcessStartInfo $start
    Start-Receipt $start $expected 'codex-helper'
    # Different entry and policy: the actual Playwright/desktop child-preparation function.
    . (Join-Path $Package 'tool\automation\portable-automation.ps1')
    $browserExe=Join-Path $Package 'tool\node\node.exe'
    $browserProbe=Join-Path $audited 'audit-child.cjs'
    [IO.File]::WriteAllText($browserProbe, @'
const r=JSON.parse(require("node:fs").readFileSync(process.argv[2], "utf8"));
let ok=true;
for (const [key,value] of Object.entries(r.expected)) {
  const received=process.env[key] ?? null;
  const paths=["COMSPEC","SYSTEMROOT","WINDIR","SYSTEMDRIVE"];
  const osBaseline=key.toUpperCase() === "NUMBER_OF_PROCESSORS";
  const result=osBaseline ? /^[1-9][0-9]*$/.test(received || "") : paths.includes(key.toUpperCase()) ? received?.toLowerCase() === value?.toLowerCase() : received === value;
  process.stdout.write((result ? "ENV_CHILD_RECEIPT " : "ENV_CHILD_DIFF ") + r.lane + " " + key + "\n");
  ok &&= result;
}
process.exitCode=ok ? 0 : 1;
'@,[Text.UTF8Encoding]::new($false))
    $browser=@{
      SystemRoot=$PortableWindowsRoot; WINDIR=$PortableWindowsRoot;
      SYSTEMDRIVE=[IO.Path]::GetPathRoot($PortableWindowsRoot).TrimEnd('\');
      COMSPEC=(Join-Path $PortableWindowsRoot 'System32\cmd.exe');
      PATHEXT='.COM;.EXE;.BAT;.CMD'; PROCESSOR_ARCHITECTURE='AMD64';
      NUMBER_OF_PROCESSORS=[string][Environment]::ProcessorCount;
      HOMEDRIVE=[IO.Path]::GetPathRoot($audited).TrimEnd('\');
      HOMEPATH=$audited.Substring(2); PATH=(Join-Path $Package 'tool\node');
      PLAYWRIGHT_BROWSERS_PATH=(Join-Path $Package 'tool\automation\browsers');
      PLAYWRIGHT_SKIP_BROWSER_GC='1'; PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD='1';
      npm_config_cache=(Join-Path $audited 'npm-cache');
      npm_config_userconfig=(Join-Path $audited 'npmrc');
      npm_config_globalconfig=(Join-Path $audited 'npm-globalrc');
      POWERSHELL_TELEMETRY_OPTOUT='1';
      PSModuleAnalysisCachePath=(Join-Path $audited 'ps-module-cache');
      ANONYMIZED_TELEMETRY='false'; HTTP_PROXY=$null; HTTPS_PROXY=$null; ALL_PROXY=$null;
      NO_PROXY=$null; QA_UNLISTED=$null; QA_PERMITTED_HEADER=$null;
    }
    foreach($n in 'HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP','TMPDIR',
                 'XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME','XDG_STATE_HOME','PROGRAMDATA','ALLUSERSPROFILE','PUBLIC') {
        $browser[$n]=$audited
    }
    Put 'HTTP_PROXY' 'http://127.0.0.1:1'
    Put 'HTTPS_PROXY' 'http://127.0.0.1:1'
    Put 'ALL_PROXY' 'http://127.0.0.1:1'
    Put 'NO_PROXY' 'localhost,127.0.0.1'
    function Browser-Start {
        New-AutomationStartInfo -Root $Package -FilePath $browserExe -WorkingDirectory $audited -SessionDirectory $audited -CaptureOutput -Arguments @($browserProbe,$expect)
    }
    Start-Receipt (Browser-Start) $browser 'browser-direct'
    Put 'CODEX_INSTALL_DIR' $Package
    Put 'CODEX_HOME' (Join-Path $Package 'home')
    foreach($n in 'CODEX_PROXY_ENABLED','CODEX_PROXY_FOR_SUBPROCESS','CODEX_SANDBOX_NETWORK_ACCESS') { Put $n 'true' }
    foreach($n in 'HTTP_PROXY','HTTPS_PROXY','ALL_PROXY') { $browser[$n]='http://127.0.0.1:1' }
    $browser.NO_PROXY='localhost,127.0.0.1'
    Start-Receipt (Browser-Start) $browser 'browser-codex-proxy'
    [Environment]::SetEnvironmentVariable('CODEX_HOME',$null,'Process')
    Put 'ANTIGRAVITY_PORTABLE_ROOT' $Package
    Put 'ANTIGRAVITY_PORTABLE_HOME' (Join-Path $Package 'antigravity\home')
    Put 'ANTIGRAVITY_PORTABLE_PROXY_ENABLED' '1'
    Start-Receipt (Browser-Start) $browser 'browser-agy-proxy'
} finally {
    Remove-Item -LiteralPath $audited -Recurse -Force
}
