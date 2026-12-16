#Requires -Version 5.1
# Offline production-function tests: no client launch, account data or host browser.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Passed = 0
$SavedFlow = [Environment]::GetEnvironmentVariable('CODEX_BROWSER_LOGIN_FLOW', 'Process')
$Fixture = $null

function Assert-Equal {
    param($Expected, $Actual, [string]$Description)
    if ($Expected -cne $Actual) { throw "$Description (expected '$Expected', got '$Actual')" }
}

function Test-Case {
    param([string]$Name, [scriptblock]$Body)
    & $Body
    $script:Passed++
    Write-Output "PASS $Name"
}

function Read-SourceAst {
    param([string]$Path)
    $Tokens = $null
    $Errors = $null
    $Ast = [Management.Automation.Language.Parser]::ParseFile($Path, [ref]$Tokens, [ref]$Errors)
    if ($Errors.Count -gt 0) { throw "Parse failure: $($Errors[0].Message)" }
    return $Ast
}

$LauncherAst = Read-SourceAst (Join-Path $Root 'run-codex.ps1')
$EnvAst = Read-SourceAst (Join-Path $Root 'env.ps1')
foreach ($Pair in @(
    @($LauncherAst, 'ConvertTo-CodexNumericMenuInput'),
    @($LauncherAst, 'Read-CodexLoginChoice'),
    @($LauncherAst, 'Get-CodexBrowserLoginFlow'),
    @($LauncherAst, 'Invoke-CodexOfficialAccountLogin'),
    @($EnvAst, 'Import-CodexPortableLocalEnv')
)) {
    $Definitions = @($Pair[0].FindAll({
        param($Node)
        $Node -is [Management.Automation.Language.FunctionDefinitionAst]
    }, $true) | Where-Object { $_.Name -eq $Pair[1] })
    Assert-Equal 1 $Definitions.Count 'Expected one production function'
    . ([scriptblock]::Create($Definitions[0].Extent.Text))
}

function Invoke-CodexChildInteractive {
    param([object[]]$LaunchArgs)
    $script:Attempts.Add([string[]]@($LaunchArgs))
    return $script:LoginExitCode
}

function Invoke-CodexManualLogin {
    $script:Attempts.Add([string[]]@('manual_url'))
    return $script:LoginExitCode
}

function Reset-LoginStub {
    param([int]$ExitCode = 0)
    $script:Attempts = New-Object 'System.Collections.Generic.List[object]'
    $script:LoginExitCode = $ExitCode
}

try {
    Test-Case 'Invalid login-menu input returns to AI selection instead of selecting API' {
        function Read-Host { return $answer }
        foreach ($answer in @('', ' ', '0', '1', '2', '3', '4', ' 3 ')) {
            Assert-Equal ($answer.Trim()) (Read-CodexLoginChoice) 'Valid selection changed'
        }
        for ($digit = 0; $digit -le 4; $digit++) {
            $answer = [string][char](0xff10 + $digit)
            Assert-Equal ([string]$digit) (Read-CodexLoginChoice) 'Valid full-width selection changed'
        }
        foreach ($answer in @($null, '5', '33', '04', 'q', 'api', '3 4', [string][char]0xff15)) {
            Assert-Equal '0' (Read-CodexLoginChoice) 'Invalid selection could overwrite saved mode'
        }
    }

    Test-Case 'Package default replaces an inherited system-browser setting' {
        $Assignments = @($EnvAst.FindAll({
            param($Node)
            $Node -is [Management.Automation.Language.AssignmentStatementAst] -and
                $Node.Left.Extent.Text -ceq '$env:CODEX_BROWSER_LOGIN_FLOW'
        }, $true))
        Assert-Equal 1 $Assignments.Count 'Expected one explicit package default'
        $env:CODEX_BROWSER_LOGIN_FLOW = 'system_browser'
        . ([scriptblock]::Create($Assignments[0].Extent.Text))
        Assert-Equal 'manual_url' $env:CODEX_BROWSER_LOGIN_FLOW 'Package must explicitly default to manual URL'
    }

    Test-Case 'Missing, empty and whitespace choices use manual URL' {
        foreach ($Value in @($null, '', '   ')) {
            Reset-LoginStub
            Assert-Equal 0 (Invoke-CodexOfficialAccountLogin -Flow $Value) 'Default login result'
            Assert-Equal 1 $script:Attempts.Count 'Only one login attempt is allowed'
            Assert-Equal 'manual_url' ($script:Attempts[0] -join '|') 'Default login uses manual URL'
        }
    }

    Test-Case 'Failed manual attempt never falls back to device or browser' {
        Reset-LoginStub -ExitCode 1
        Assert-Equal 1 (Invoke-CodexOfficialAccountLogin ' MANUAL_URL ') 'Manual failure'
        Assert-Equal 1 $script:Attempts.Count 'Failed manual login must have one attempt'
        Assert-Equal 'manual_url' ($script:Attempts[0] -join '|') 'Manual flow only'
    }

    Test-Case 'Explicit device authentication is normalized and retained' {
        Reset-LoginStub
        Assert-Equal 'device_auth' (Get-CodexBrowserLoginFlow ' DEVICE_AUTH ') 'Normalized flow'
        Assert-Equal 0 (Invoke-CodexOfficialAccountLogin ' DEVICE_AUTH ') 'Device login result'
        Assert-Equal 'login|--device-auth' ($script:Attempts[0] -join '|') 'Explicit device-auth arguments'
    }

    Test-Case 'System-browser choices fail before any process invocation' {
        foreach ($Value in @('system_browser', ' SYSTEM_BROWSER ')) {
            Reset-LoginStub
            $Rejected = $false
            try { $null = Invoke-CodexOfficialAccountLogin $Value } catch { $Rejected = $true }
            Assert-Equal $true $Rejected 'System browser must remain unsupported'
            Assert-Equal 0 $script:Attempts.Count 'Rejected flow must not launch a process'
        }
    }

    Test-Case 'Unknown values fail before any process invocation' {
        foreach ($Value in @('browser', 'auto', 'false', '--device-auth', 'device_auth system_browser')) {
            Reset-LoginStub
            $Rejected = $false
            try { $null = Invoke-CodexOfficialAccountLogin $Value } catch { $Rejected = $true }
            Assert-Equal $true $Rejected 'Invalid flow must be rejected'
            Assert-Equal 0 $script:Attempts.Count 'Invalid flow must not launch a process'
        }
    }

    Test-Case 'Device-auth failure returns its code without browser fallback' {
        Reset-LoginStub -ExitCode 37
        Assert-Equal 37 (Invoke-CodexOfficialAccountLogin 'device_auth') 'Failure code must reach launcher'
        Assert-Equal 1 $script:Attempts.Count 'Failed device auth must not retry'
        Assert-Equal 'login|--device-auth' ($script:Attempts[0] -join '|') 'Failure must not start browser login'
    }

    Test-Case 'Device-code cancellation keeps the deliberate cancel exit status' {
        # STATUS_CONTROL_C_EXIT is a signed Win32 process exit. On a Windows
        # runner obtain it from an owned cmd fixture, without making an auth request.
        $nativeCancelled = -1073741510
        if ($env:OS -ieq 'Windows_NT') {
            $child = New-Object Diagnostics.ProcessStartInfo
            $child.FileName = Join-Path ([Environment]::SystemDirectory) 'cmd.exe'
            $child.Arguments = '/d /c exit /b -1073741510'
            $child.UseShellExecute = $false
            $child.CreateNoWindow = $true
            $process = [Diagnostics.Process]::Start($child)
            try {
                if (-not $process.WaitForExit(5000)) { $process.Kill(); throw 'Owned cancellation fixture timed out' }
                Assert-Equal $nativeCancelled $process.ExitCode 'Native Windows exit status'
                $nativeCancelled = $process.ExitCode
            } finally { $process.Dispose() }
        }
        foreach ($rc in @(130,$nativeCancelled)) {
            Reset-LoginStub -ExitCode $rc
            Assert-Equal 130 (Invoke-CodexOfficialAccountLogin 'device_auth') 'Intentional cancellation must not become a login failure'
            Assert-Equal 1 $script:Attempts.Count 'Cancellation must not restart official login'
            Assert-Equal 'login|--device-auth' ($script:Attempts[0] -join '|') 'Cancellation must stay in the chosen flow'
        }
        Reset-LoginStub -ExitCode 130
        Assert-Equal 130 (Invoke-CodexOfficialAccountLogin 'manual_url') 'Existing manual cancellation'
        Assert-Equal 1 $script:Attempts.Count 'Manual cancel still uses one attempt'
    }

    Test-Case 'Local configuration permits only an explicitly configured supported flow' {
        $Scratch = Join-Path $Root 'tmp'
        $Cursor = $Scratch
        while (-not [string]::IsNullOrWhiteSpace($Cursor)) {
            $Item = Get-Item -LiteralPath $Cursor -Force -ErrorAction SilentlyContinue
            if ($null -ne $Item -and (-not $Item.PSIsContainer -or
                ($Item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
                throw 'Unsafe synthetic test fixture ancestor'
            }
            $Cursor = Split-Path -Parent $Cursor
        }
        $null = New-Item -ItemType Directory -Force -Path $Scratch
        $script:Fixture = Join-Path $Scratch ('login-flow-test-' + [guid]::NewGuid().ToString('N'))
        $null = New-Item -ItemType Directory -Path $script:Fixture
        $LocalFile = Join-Path $script:Fixture 'synthetic-local.ps1'
        $Encoding = New-Object Text.UTF8Encoding($true)
        [IO.File]::WriteAllText($LocalFile, '$env:CODEX_BROWSER_LOGIN_FLOW = "device_auth"', $Encoding)
        Import-CodexPortableLocalEnv -Path $LocalFile
        Assert-Equal 'device_auth' (Get-CodexBrowserLoginFlow $env:CODEX_BROWSER_LOGIN_FLOW) 'Supported local setting'
        foreach ($Value in @('system_browser', ' SYSTEM_BROWSER ', 'auto')) {
            [IO.File]::WriteAllText($LocalFile, ('$env:CODEX_BROWSER_LOGIN_FLOW = "' + $Value + '"'), $Encoding)
            Import-CodexPortableLocalEnv -Path $LocalFile
            Reset-LoginStub
            $Rejected = $false
            try { $null = Invoke-CodexOfficialAccountLogin $env:CODEX_BROWSER_LOGIN_FLOW } catch { $Rejected = $true }
            Assert-Equal $true $Rejected 'Unsupported local choice must be rejected'
            Assert-Equal 0 $script:Attempts.Count 'Unsupported local choice must not launch a process'
        }
    }
} finally {
    [Environment]::SetEnvironmentVariable('CODEX_BROWSER_LOGIN_FLOW', $SavedFlow, 'Process')
    if ($null -ne $Fixture -and (Test-Path -LiteralPath $Fixture)) {
        Remove-Item -LiteralPath $Fixture -Recurse -Force
    }
}

Write-Output "PASS $Passed browser login flow checks (offline)"
