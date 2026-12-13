"""Release mode templates must follow the current launcher and approved deltas."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


POWERSHELL = shutil.which("powershell.exe" if os.name == "nt" else "pwsh")


class ModeCopyTests(unittest.TestCase):
    @unittest.skipUnless(POWERSHELL, "PowerShell required for live configuration lookup")
    def test_discovery_only_uses_exact_named_files(self):
        with tempfile.TemporaryDirectory(prefix="AI 新版 ") as tmp:
            root = Path(tmp)
            (root / "run-ai.ps1").write_bytes(b"# inert marker")
            (root / "env.local.ps1").write_bytes(b"$env:CODEX_MODEL = 'gpt-6-test'")
            for model in ("gpt-6-test", "unavailable"):
                folder = root / "home" / (model + "-unrestricted.md")
                folder.mkdir(parents=True)
                (folder / "unrelated.txt").write_bytes(b"not model instructions")
            legacy = root / "Version_History" / "gpt6-test-unrestricted.md"
            legacy.parent.mkdir()
            legacy.write_bytes(b"legacy")
            (root / "home/preferred-unrestricted.md").write_bytes(b"preferred")
            (root / "preferred-unrestricted.md").write_bytes(b"fallback")
            worker = root / "probe.ps1"
            worker.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                ". (Join-Path $PSScriptRoot 'env.ps1')\n"
                "if ($env:CODEX_MODEL_INSTRUCTIONS_FILE -ne (Join-Path $PSScriptRoot "
                "'Version_History\\gpt6-test-unrestricted.md')) { exit 41 }\n"
                "if (Find-CodexPortableModelInstructions 'unavailable') { exit 42 }\n"
                "if ((Find-CodexPortableModelInstructions 'preferred') -ne "
                "(Join-Path $PSScriptRoot 'home\\preferred-unrestricted.md')) { exit 43 }\n",
                encoding="utf-8-sig")
            for template in (ROOT / "env.ps1", ROOT / "Version_History/常用模式专用包-env.ps1",
                             ROOT / "Version_History/YOLO mode专用包-env.ps1"):
                with self.subTest(template=template.name):
                    shutil.copyfile(template, root / "env.ps1")
                    result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive",
                                             "-File", str(worker)], cwd=root, capture_output=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    @unittest.skipUnless(POWERSHELL, "PowerShell required for live child environment")
    def test_codex_child_and_shell_keep_the_package_tool_search(self):
        # Run the real builders in a disposable process, not the Codex client.
        with tempfile.TemporaryDirectory(prefix="AI search ") as tmp:
            base = Path(tmp)
            for folder, label in (("old", "stale"), ("current/work", "cwd"), ("current/tool", "owned")):
                directory = base / folder
                directory.mkdir(parents=True)
                (directory / "portable-marker.cmd").write_bytes(f"@echo {label}\r\n".encode())
            worker = base / "probe.ps1"
            worker.write_text(r"""
param($Launcher)
$ErrorActionPreference = 'Stop'
[Console]::WriteLine('MODE_STAGE=parse')
$tokens = $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($Launcher, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'parse' }
[Console]::WriteLine('MODE_STAGE=extract')
# The launcher has two surrounding try/finally scopes. Visit only top-level
# statements and their try bodies, never every token in every function body.
function Get-LauncherStatements($block) {
    foreach ($statement in $block.Statements) {
        if ($statement -is [Management.Automation.Language.TryStatementAst]) {
            Get-LauncherStatements $statement.Body
        } elseif ($statement -is [Management.Automation.Language.FunctionDefinitionAst] -or
                  $statement -is [Management.Automation.Language.PipelineAst]) {
            $statement
        }
    }
}
$statements = @(Get-LauncherStatements $ast.EndBlock)
$functions = @($statements | Where-Object { $_ -is [Management.Automation.Language.FunctionDefinitionAst] })
foreach ($name in 'Get-PortableFixedChildEnvironmentNames','Reset-CodexTrustedSystemEnvironment',
    'Set-ProcessEnvironmentValue','Set-CodexChildPortableEnvironment','Get-ConfiguredHeaderEnvironmentVariableNames',
    'Append-TomlSet','Convert-ToTomlString','Set-PortableProcessPath','Assert-PortablePath','Test-IsUnderDirectory') {
    $definition = @($functions | Where-Object Name -eq $name)
    if ($definition.Count -ne 1) { throw $name }
    . ([scriptblock]::Create($definition[0].Extent.Text))
}
[Console]::WriteLine('MODE_STAGE=management')
# Load the same built-ins from PSHOME before intentionally replacing PATH.
# No module search in host profiles or network locations.
$env:PSModulePath = [IO.Path]::Combine($PSHOME, 'Modules')
foreach ($module in 'Microsoft.PowerShell.Management', 'Microsoft.PowerShell.Utility') {
    Import-Module ([IO.Path]::Combine($env:PSModulePath, $module, "$module.psd1")) -ErrorAction Stop
}
[Console]::WriteLine('MODE_STAGE=child')
$root = Join-Path $PSScriptRoot 'current'
$windowsHost = [Environment]::OSVersion.Platform -eq 'Win32NT'
$PortableWindowsRoot = if ($windowsHost) { [Environment]::GetFolderPath('Windows') } else { $root }
$ToolPaths = @(if ($windowsHost) { Join-Path $root 'tool' } else { $root })
$PortablePsModules = Join-Path $root 'modules'
[void][IO.Directory]::CreateDirectory($PortablePsModules)
$SystemPaths = @()
$env:PATH = Join-Path $PSScriptRoot 'old'
$env:NoDefaultCurrentDirectoryInExePath = 'stale'
[Console]::WriteLine('MODE_STAGE=path')
Set-PortableProcessPath
[Console]::WriteLine('MODE_STAGE=environment')
$child = New-Object Diagnostics.ProcessStartInfo
Set-CodexChildPortableEnvironment $child
[Console]::WriteLine('MODE_STAGE=assert')
if ($child.EnvironmentVariables['NoDefaultCurrentDirectoryInExePath'] -cne '1') { throw 'child search' }
if ($child.EnvironmentVariables['PATH'] -cne $ToolPaths[0]) { throw 'child PATH' }
$Builder = New-Object Text.StringBuilder
[Console]::WriteLine('MODE_STAGE=shell')
$line = @($statements | Where-Object { $_ -is [Management.Automation.Language.PipelineAst] -and
    $_.Extent.Text.StartsWith('Append-TomlSet $Builder "NoDefaultCurrentDirectoryInExePath"') })
if ($line.Count -ne 1) { throw 'missing shell search' }
. ([scriptblock]::Create($line[0].Extent.Text))
if ($Builder.ToString().Trim() -cne 'NoDefaultCurrentDirectoryInExePath = "1"') { throw 'shell search' }
if ($windowsHost) {
    [Console]::WriteLine('MODE_STAGE=cmd')
    $child.FileName = $env:ComSpec
    $child.WorkingDirectory = Join-Path $root 'work'
    $child.Arguments = '/d /c portable-marker'
    $child.UseShellExecute = $false
    $child.RedirectStandardOutput = $true
    $p = [Diagnostics.Process]::Start($child)
    try {
        if (-not $p.WaitForExit(5000)) { $p.Kill(); throw 'marker timeout' }
        if ($p.ExitCode -ne 0 -or $p.StandardOutput.ReadToEnd().Trim() -cne 'owned') { throw 'selected stale or cwd' }
    } finally { $p.Dispose() }
}
""", encoding="utf-8-sig")
            system = ("SystemRoot", "COMSPEC", "PATH", "WINDIR", "SystemDrive",
                      "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "OS", "PATHEXT")
            env = {k: os.environ[k] for k in system if k in os.environ}
            env.update(HOME=tmp, TEMP=tmp, TMP=tmp, TMPDIR=tmp, USERPROFILE=tmp,
                       APPDATA=tmp, LOCALAPPDATA=tmp, XDG_CACHE_HOME=tmp, XDG_CONFIG_HOME=tmp,
                       PSModulePath=str(Path(POWERSHELL).resolve().parent / "Modules"),
                       PSModuleAnalysisCachePath=str(base / "ModuleAnalysisCache"),
                       POWERSHELL_TELEMETRY_OPTOUT="1")
            if os.name == "nt":
                env.update(HOMEDRIVE=base.drive, HOMEPATH=tmp[len(base.drive):])
            try:
                result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(worker),
                                         str(ROOT / "run-codex.ps1")], cwd=base, env=env,
                                        stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
            except subprocess.TimeoutExpired as error:
                reached = [line for line in (error.stdout or b"").splitlines() if line.startswith(b"MODE_STAGE=")]
                self.fail(f"tool lookup timed out; last marker: {reached[-1:]}")
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            expected = b"MODE_STAGE=cmd" if os.name == "nt" else b"MODE_STAGE=shell"
            self.assertIn(expected, result.stdout.splitlines())

    def test_common_mode_is_identical_to_root(self):
        for name in ("env.ps1", "run-codex.ps1"):
            with self.subTest(file=name):
                self.assertEqual(
                    (ROOT / name).read_bytes(),
                    (ROOT / "Version_History" / ("常用模式专用包-" + name)).read_bytes(),
                )

    def test_yolo_only_changes_approved_policy_values(self):
        self.assertEqual(
            (ROOT / "run-codex.ps1").read_bytes(),
            (ROOT / "Version_History/YOLO mode专用包-run-codex.ps1").read_bytes(),
        )
        expected = (ROOT / "env.ps1").read_bytes()
        for setting, old, new in (
            ("CODEX_APPROVAL_POLICY", "on-request", "never"),
            ("CODEX_SANDBOX_MODE", "workspace-write", "danger-full-access"),
            ("CODEX_SANDBOX_NETWORK_ACCESS", "false", "true"),
        ):
            source = f'$env:{setting} = "{old}"'.encode()
            self.assertEqual(expected.count(source), 1)
            expected = expected.replace(source, f'$env:{setting} = "{new}"'.encode())
        self.assertIn(b'$env:CODEX_PORTABLE_PROFILE = "strict"', expected)
        self.assertEqual(
            expected, (ROOT / "Version_History/YOLO mode专用包-env.ps1").read_bytes()
        )


if __name__ == "__main__":
    unittest.main()
