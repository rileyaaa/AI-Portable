#Requires -Version 5.1
# Actual production auth helpers, with synthetic files in an owned fixture.
# No real account, API request, official login or host credential store.
param([string]$BaselineCommit = '')
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$tokens=$null; $errors=$null
if ($BaselineCommit) {
    if ($BaselineCommit -notmatch '^[a-f0-9]{40}$') { throw 'Invalid baseline commit.' }
    $lines = & git -C $repoRoot show ($BaselineCommit + ':run-codex.ps1')
    if ($LASTEXITCODE -ne 0) { throw 'Could not read baseline.' }
    $source = $lines -join "`n"
    $ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$tokens,[ref]$errors)
} else {
    $source=[IO.File]::ReadAllText((Join-Path $repoRoot 'run-codex.ps1'))
    $ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$tokens,[ref]$errors)
}
if ($errors.Count) { throw 'Launcher parse failed.' }
$definitions=@($ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]},$true))
$helpers=@('Test-IsUnderDirectory','Assert-PortablePath','Assert-PortableRegularInputFile',
    'Test-CodexAuthFile','Write-PortableNewUtf8File','Move-TemporaryFileIntoPlace',
    'Move-InvalidCodexAuthFile','Copy-CodexAuthAtomic','Read-CodexAuthMode','Write-CodexAuthMode',
    'Remove-PortableAuthStateFile','Test-CodexAuthTransitionPending','Start-CodexAuthTransition',
    'Complete-CodexAuthTransition','Repair-CodexAuthTransition','Get-CodexLogoutBlockPath',
    'Test-CodexLogoutBlocked','Set-CodexLogoutBlock','Clear-CodexLogoutBlockAfterFreshLogin',
    'Backup-LegacyAccountJsonAuthForBrowser')
if (-not $BaselineCommit) { $helpers+=@('Invoke-CodexFreshLogin','Test-CodexInteractiveLogin') }
foreach ($name in $helpers) {
    $nodes=@($definitions | Where-Object {$_.Name -eq $name})
    if ($nodes.Count -ne 1) { throw ('Missing production function: '+$name) }
    . ([scriptblock]::Create($nodes[0].Extent.Text))
}
. (Join-Path $PSScriptRoot 'fixtures/codex-auth-startup.ps1')
$recover = Get-TestCodexStartupRecovery -Ast $ast -Source $source -Historical:([bool]$BaselineCommit)
$StandaloneCodexInfo = $StandaloneCodexInfoArg = $ReadOnlyCodexLoginStatus = $false
function Assert-Case {param([bool]$Condition,[string]$Label) if (-not $Condition) {throw $Label}}
$cursor=[IO.Path]::GetFullPath($repoRoot).TrimEnd('\')
while ($cursor) {
    $item=Get-Item -LiteralPath $cursor -Force
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe fixture ancestor.' }
    $cursor=[IO.Path]::GetDirectoryName($cursor)
}
$scratch=Join-Path $repoRoot 'tmp'
if (-not (Test-Path -LiteralPath $scratch)) { [void](New-Item -ItemType Directory -Path $scratch) }
$si=Get-Item -LiteralPath $scratch -Force
if (-not $si.PSIsContainer -or ($si.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe tmp.' }
$Root=Join-Path $scratch ('auth-transition-test-'+[guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $Root)
$oldHome=$env:CODEX_HOME
try {
    $env:CODEX_HOME=Join-Path $Root 'home'
    [void](New-Item -ItemType Directory -Path $env:CODEX_HOME)
    $ActiveAuthPath=Join-Path $env:CODEX_HOME 'auth.json'
    $AccountJsonAuthPath=Join-Path $env:CODEX_HOME 'auth-account-json.json'
    $BrowserAuthPath=Join-Path $env:CODEX_HOME 'auth-browser.json'
    $AuthModePath=Join-Path $env:CODEX_HOME 'mode'
    $api='{"auth_mode":"apikey","OPENAI_API_KEY":"synthetic-key"}'
    $json='{"auth_mode":"chatgpt","tokens":{"refresh_token":"synthetic-json","access_token":"synthetic-json-access"}}'
    $browser='{"auth_mode":"chatgpt","tokens":{"refresh_token":"synthetic-browser","access_token":"synthetic-browser-access"}}'
    function Put-Auth {param([string]$Path,[string]$Content) [IO.File]::WriteAllText($Path,$Content)}
    function Read-Auth {param([string]$Path) return [IO.File]::ReadAllText($Path)}
    # Extract both actual pre-login commit tails and the actual fresh-login
    # branch. Execute those statements with real filesystem helpers, but no
    # external client or login service.
    if ($BaselineCommit) {
        $normalized = $source.Replace("`r`n", "`n")
        $menuStart=$normalized.IndexOf('$SelectedAuthMode = if ($UseAccountJsonLogin)')
        $menuEnd=$normalized.IndexOf('$StartupModel = Select-CodexStartupModel',$menuStart)
        if ($menuEnd -lt 0) { $menuEnd=$normalized.IndexOf('$ReasoningMenu = Get-ModelReasoningMenuInfo',$menuStart) }
        $cliStart=$normalized.IndexOf('if ($ConfiguredAuthMode -ne "menu"', $menuEnd)
        if ($menuStart -lt 0 -or $menuEnd -le $menuStart -or $cliStart -lt 0) { throw 'Commit tail not found.' }
        $menuCommit=[scriptblock]::Create($normalized.Substring($menuStart,$menuEnd-$menuStart))
        # CLI tail ends at the closing brace on a line of its own, after either
        # the old unconditional completion or new conditional completion.
        $cliText=$normalized.Substring($cliStart)
        $cliMatch=[regex]::Match($cliText,'(?s)\A(.*?)\n\}')
        if (-not $cliMatch.Success) { throw 'CLI commit tail not found.' }
        $cliCommit=[scriptblock]::Create($cliMatch.Groups[1].Value)
    } else {
        # Current menu commits official auth after model/network setup. Pick
        # only the actual assignment and auth branch, not interactive prompts.
        $menu = @($ast.FindAll({param($n)
            $n -is [Management.Automation.Language.IfStatementAst] -and
                $n.Clauses[0].Item1.Extent.Text -ceq '$ShowStartupMenu'
        }, $true) | Where-Object {
            @($_.Clauses[0].Item2.Statements | Where-Object {
                $_ -is [Management.Automation.Language.AssignmentStatementAst] -and
                    $_.Left.Extent.Text -ceq '$SelectedAuthMode'
            }).Count -eq 1
        })
        if ($menu.Count -ne 1) { throw 'Expected one startup menu with auth selection.' }
        $menuStatements = $menu[0].Clauses[0].Item2.Statements
        $modeStatement = @($menuStatements | Where-Object {
            $_ -is [Management.Automation.Language.AssignmentStatementAst] -and
                $_.Left.Extent.Text -ceq '$SelectedAuthMode'
        })
        $browserCommit = @($menuStatements | Where-Object {
            $_ -is [Management.Automation.Language.IfStatementAst] -and
                $_.Clauses[0].Item1.Extent.Text -ceq '$UseBrowserLogin' -and
                $_.Find({param($node)
                    $node -is [Management.Automation.Language.CommandAst] -and
                        $node.GetCommandName() -ceq 'Complete-CodexAuthTransition'
                }, $true)
        })
        if ($browserCommit.Count -ne 1) { throw 'Expected one guarded menu auth commit.' }
        $menuCommit = [scriptblock]::Create($modeStatement[0].Extent.Text + "`n" + $browserCommit[0].Extent.Text)
        $cli = @($ast.FindAll({param($n)
            $n -is [Management.Automation.Language.IfStatementAst] -and
                $n.Clauses[0].Item1.Extent.Text -ceq '-not $ShowStartupMenu'
        }, $true) | Where-Object {
            $_.Find({param($node)
                $node -is [Management.Automation.Language.SwitchStatementAst] -and
                    $node.Condition.Extent.Text -ceq '$EffectiveAuthMode'
            }, $true)
        })
        if ($cli.Count -ne 1) { throw 'Expected one CLI auth selection branch.' }
        $cliTail = @($cli[0].Clauses[0].Item2.Statements | Where-Object {
            $_ -is [Management.Automation.Language.IfStatementAst] -and
                $_.Find({param($node)
                    $node -is [Management.Automation.Language.CommandAst] -and
                        $node.GetCommandName() -cin @('Write-CodexAuthMode','Complete-CodexAuthTransition')
                }, $true)
        })
        if ($cliTail.Count -ne 2) { throw 'Expected separate CLI mode and transition commit guards.' }
        $cliCommit = [scriptblock]::Create(($cliTail | ForEach-Object { $_.Extent.Text }) -join "`n")
    }
    $loginNodes=@($ast.FindAll({
        param($node)
        $node -is [Management.Automation.Language.IfStatementAst] -and
            $node.Clauses[0].Item1.Extent.Text -ceq '$UseBrowserLogin -and $BrowserLoginRequired'
    },$true))
    if ($loginNodes.Count -ne 1) { throw 'Fresh-login branch not found.' }
    $freshLogin=[scriptblock]::Create($loginNodes[0].Extent.Text)
    $script:LoginCalls=0
    $script:FailSnapshot=$false
    $ExplicitBrowserLogin=$false
    function Invoke-CodexOfficialAccountLogin {
        param([string]$Flow)
        if ($Flow -cne 'device_auth') { throw 'Original default login flow changed.' }
        $script:LoginCalls++
        if (-not (Test-CodexAuthTransitionPending)) { throw 'Login launched without a pending transition.' }
        Put-Auth $ActiveAuthPath $browser
        return 0
    }
    # Inject only a synthetic failure at the existing durable snapshot copy.
    $originalCopy=(Get-Command Copy-CodexAuthAtomic -CommandType Function).ScriptBlock
    function Copy-CodexAuthAtomic {
        param([string]$Source,[string]$Destination,[switch]$FreshLogin)
        if ($script:FailSnapshot -and $FreshLogin) { throw 'Synthetic snapshot commit failure.' }
        & $originalCopy -Source $Source -Destination $Destination -FreshLogin:$FreshLogin
    }

    Put-Auth $AccountJsonAuthPath $json
    Write-CodexAuthMode 'account_json'
    $UseAccountJsonLogin=$false
    $UseBrowserLogin=$true
    $BrowserLoginFlow='device_auth'
    $ConfiguredAuthMode='browser'
    $EffectiveAuthMode='browser'

    foreach ($tail in @($menuCommit,$cliCommit)) {
        $BrowserLoginRequired=$true
        Write-CodexAuthMode 'account_json'
        if ($BaselineCommit) {
            Start-CodexAuthTransition
            & $tail
            $pending=Test-CodexAuthTransitionPending
        } else {
            & $tail
            Assert-Case ((Read-CodexAuthMode) -ceq 'account_json' -and -not (Test-CodexAuthTransitionPending)) 'An uncompleted login replaced the previous mode before attempting authorization.'
            # Model a process stopped after the real login would have started
            # its transaction, before the launcher has the child's result.
            Start-CodexAuthTransition
            $pending=Test-CodexAuthTransitionPending
        }
        # Simulate interruption after the official child has written auth.json
        # but before the wrapper has received a success exit and committed it.
        Put-Auth $ActiveAuthPath $browser
        & $recover
        if ($BaselineCommit) {
            Assert-Case (-not $pending -and (Test-Path -LiteralPath $BrowserAuthPath) -and
                (Read-Auth $BrowserAuthPath) -ceq $browser) 'Previous incomplete login promotion did not reproduce.'
            Remove-Item -LiteralPath $BrowserAuthPath,$ActiveAuthPath -Force
        } else {
            Assert-Case ($pending -and -not (Test-Path -LiteralPath $BrowserAuthPath) -and
                -not (Test-Path -LiteralPath $ActiveAuthPath)) 'Incomplete login was promoted or not quarantined.'
            Assert-Case (-not (Test-CodexAuthTransitionPending)) 'Existing recovery did not clear marker.'
        }
        Assert-Case ((Read-Auth $AccountJsonAuthPath) -ceq $json) 'Unrelated snapshot changed.'
    }
    if ($BaselineCommit) {
        Write-Output 'REPRODUCED both previous menu and CLI paths promoted interrupted official login into durable snapshot'
        return
    }
    Assert-Case (@(Get-ChildItem -LiteralPath $env:CODEX_HOME -File -Filter 'auth.json.invalid-transition-*').Count -eq 2) 'Incomplete credentials were not preserved separately.'
    Write-Output 'PASS both menu and CLI retain transition through incomplete fresh login and preserve unrelated snapshot'
    # A real saved-account restore needs a valid snapshot. The menu owns
    # the transaction; direct CLI starts its transaction during selection.
    Put-Auth $BrowserAuthPath $browser
    $BrowserLoginRequired=$false
    & $menuCommit
    Assert-Case (-not (Test-CodexAuthTransitionPending) -and (Read-Auth $ActiveAuthPath) -ceq $browser) 'Existing menu snapshot restore no longer commits normally.'
    Start-CodexAuthTransition
    Copy-CodexAuthAtomic -Source $BrowserAuthPath -Destination $ActiveAuthPath
    & $cliCommit
    Assert-Case (-not (Test-CodexAuthTransitionPending) -and (Read-Auth $ActiveAuthPath) -ceq $browser) 'Existing CLI snapshot restore no longer commits normally.'
    Remove-Item -LiteralPath $BrowserAuthPath -Force
    $BrowserLoginRequired=$true
    & $cliCommit
    $script:FailSnapshot=$true
    $failed=$false
    try { & $freshLogin } catch {
        if ($_.Exception.Message -cne 'Synthetic snapshot commit failure.') { throw }
        $failed=$true
    }
    Assert-Case ($failed -and (Test-CodexAuthTransitionPending) -and -not (Test-Path -LiteralPath $BrowserAuthPath)) 'Failed durable copy falsely completed transition.'
    & $recover
    Assert-Case (-not (Test-Path -LiteralPath $ActiveAuthPath)) 'Failed durable copy was recycled.'
    $script:FailSnapshot=$false
    Set-CodexLogoutBlock 'browser'
    & $menuCommit
    & $freshLogin
    Assert-Case ((Read-Auth $BrowserAuthPath) -ceq $browser -and -not (Test-CodexAuthTransitionPending) -and
        -not (Test-CodexLogoutBlocked 'browser') -and $script:LoginCalls -eq 2) 'Successful fresh login did not commit normally.'
    Assert-Case ((Read-Auth $AccountJsonAuthPath) -ceq $json) 'Successful fresh login changed unrelated snapshot.'
    Write-Output 'PASS existing snapshot restore, failed durable write recovery and successful fresh-login commit'
    # Only the CLI's browser-selection logic, not the environment changes above it.
    $switches=@($ast.FindAll({
        param($n)
        $n -is [Management.Automation.Language.SwitchStatementAst] -and
            $n.Condition.Extent.Text -ceq '$EffectiveAuthMode'
    },$true))
    if ($switches.Count -ne 1) { throw 'Missing CLI mode selection.' }
    $branches=@($switches[0].Clauses | Where-Object { $_.Item1.Value -ceq 'browser' })
    if ($branches.Count -ne 1) { throw 'Missing CLI browser branch.' }
    $tail=$branches[0].Item2.Statements[-2..-1]
    if ($tail[0].Left.Extent.Text -cne '$ExplicitBrowserLogin' -or
        $tail[1].Clauses[0].Item1.Extent.Text -cne '$ExplicitBrowserLogin') { throw 'Unexpected CLI browser selection.' }
    $selectBrowser=[scriptblock]::Create(($tail[0].Extent.Text + "`n" + $tail[1].Extent.Text))
    $script:CodexRootCommand='login'
    $StartupInteractiveEnabled=$true
    $CodexLaunchArgs=@('login','status')
    Assert-Case (-not (Test-CodexInteractiveLogin)) 'Status is a local query, never a reauthorization request.'
    $CodexLaunchArgs=@('login')
    $StartupInteractiveEnabled=$false
    Assert-Case (-not (Test-CodexInteractiveLogin)) 'Noninteractive setting was ignored.'
    $StartupInteractiveEnabled=$true
    $script:CodexRootCommand='resume'
    Assert-Case (-not (Test-CodexInteractiveLogin)) 'An ordinary resume requested reauthorization.'
    $script:CodexRootCommand='login'
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or
        [Environment]::GetCommandLineArgs() -contains '-NonInteractive') {
        Assert-Case (-not (Test-CodexInteractiveLogin)) 'Redirected invocation requested reauthorization.'
    }
    function Test-CodexInteractiveLogin { return $script:TerminalLogin }
    $script:TerminalLogin=$false
    $BrowserLoginRequired=$ExplicitBrowserLogin=$false
    . $selectBrowser
    & $cliCommit
    Assert-Case (-not $BrowserLoginRequired -and -not (Test-CodexAuthTransitionPending) -and
        (Read-Auth $ActiveAuthPath) -ceq $browser) 'Redirected or normal startup did not reuse saved account.'
    $script:TerminalLogin=$true
    Put-Auth $ActiveAuthPath $json
    Write-CodexAuthMode 'account_json'
    . $selectBrowser
    & $cliCommit
    Assert-Case ($BrowserLoginRequired -and $ExplicitBrowserLogin -and (Read-CodexAuthMode) -ceq 'account_json' -and
        (Read-Auth $ActiveAuthPath) -ceq $json -and -not (Test-CodexAuthTransitionPending)) 'Explicit terminal login reused old account or changed selection too early.'
    # The native process is replaced by a script emitting only synthetic
    # states. Exercise cancellation, malformed completion and a real rollback.
    $nextBrowser=$browser.Replace('synthetic-browser','synthetic-replacement')
    $script:attempts=0
    function Invoke-CodexOfficialAccountLogin {
        param([string]$Flow)
        $script:attempts++
        Assert-Case ($Flow -ceq $script:testFlow -and (Test-CodexAuthTransitionPending) -and
            -not (Test-Path -LiteralPath $ActiveAuthPath)) 'Official attempt used wrong flow or saw an old active file.'
        switch ($script:outcome) {
            'cancel' { return 130 }
            'missing' { return 0 }
            'invalid' { Put-Auth $ActiveAuthPath $api; return 0 }
            'partial' { Put-Auth $ActiveAuthPath $nextBrowser; return 1 }
            'exception' { throw 'Synthetic unavailable service.' }
            'ok' { Put-Auth $ActiveAuthPath $nextBrowser; return 0 }
            default { throw 'Unknown fixture.' }
        }
    }
    foreach ($testFlow in @('manual_url','device_auth')) {
        foreach ($outcome in @('cancel','missing','invalid','partial','exception')) {
            $expected = if ($script:outcome -eq 'cancel') { 130 } else { 1 }
            try {
                $rc=Invoke-CodexFreshLogin -Explicit -Flow $script:testFlow
                Assert-Case ($rc -eq $expected -and $script:outcome -ne 'exception') 'Unconfirmed login succeeded or cancellation status changed.'
            } catch {
                if ($_.Exception.Message -cne 'Synthetic unavailable service.' -or $script:outcome -ne 'exception') { throw }
            }
            Assert-Case (-not (Test-CodexAuthTransitionPending) -and
                (Read-Auth $ActiveAuthPath) -ceq $json -and (Read-CodexAuthMode) -ceq 'account_json' -and
                (Read-Auth $BrowserAuthPath) -ceq $browser -and (Read-Auth $AccountJsonAuthPath) -ceq $json) 'Unconfirmed login changed prior credentials or mode.'
        }
    }
    $beforeCount=@(Get-ChildItem -LiteralPath $env:CODEX_HOME -File -Filter 'auth.json.invalid-transition-*').Count
    $script:testFlow=$BrowserLoginFlow='manual_url'
    $script:outcome='ok'
    & $freshLogin
    Assert-Case ($script:attempts -eq 11 -and (Read-CodexAuthMode) -ceq 'browser' -and
        (Read-Auth $BrowserAuthPath) -ceq $nextBrowser -and (Read-Auth $ActiveAuthPath) -ceq $nextBrowser -and
        (Read-Auth $AccountJsonAuthPath) -ceq $json -and -not (Test-CodexAuthTransitionPending) -and
        @(Get-ChildItem -LiteralPath $env:CODEX_HOME -File -Filter 'auth.json.invalid-transition-*').Count -eq $beforeCount) 'Successful login retained stale state or affected the JSON account.'
    Write-Output 'PASS explicit login reauthorization, 10 cancellation and rollback paths, and saved account retention'

    # Reuse the exact first-run official menu selection, before any login.
    $menuChoices=@($ast.FindAll({
        param($n)
        $n -is [Management.Automation.Language.IfStatementAst] -and
            $n.Clauses.Count -eq 1 -and $n.Clauses[0].Item1.Extent.Text -ceq '$ShowStartupMenu'
    },$true))
    Assert-Case ($menuChoices.Count -eq 1) 'Missing original startup menu.'
    $official=@($menuChoices[0].Clauses[0].Item2.Statements | Where-Object {
        $_ -is [Management.Automation.Language.IfStatementAst] -and
            $_.Clauses.Count -gt 1 -and $_.Clauses[1].Item1.Extent.Text -ceq '$LoginChoice -in @(''3'',''4'')'
    })
    Assert-Case ($official.Count -eq 1) 'Missing original official account selection.'
    $selectMenu=[scriptblock]::Create(($official[0].Clauses[1].Item2.Statements | ForEach-Object { $_.Extent.Text }) -join [Environment]::NewLine)
    foreach ($start in @([pscustomobject]@{Select=$selectMenu;Commit=$menuCommit},
                        [pscustomobject]@{Select=$selectBrowser;Commit=$cliCommit})) {
        foreach ($testFlow in @('manual_url','device_auth')) {
            foreach ($outcome in @('cancel','partial')) {
                Remove-Item -LiteralPath $BrowserAuthPath -Force -ErrorAction SilentlyContinue
                Put-Auth $ActiveAuthPath $json
                Write-CodexAuthMode 'account_json'
                $UseBrowserLogin=$true
                $UseAccountJsonLogin=$false
                $BrowserLoginRequired=$ExplicitBrowserLogin=$false
                $BrowserLoginFlow=$script:testFlow
                $LoginChoice = if ($testFlow -ceq 'device_auth') { '4' } else { '3' }
                $script:TerminalLogin=$false
                $selected=$start.Select; . $selected
                $commit=$start.Commit; & $commit
                Assert-Case ($BrowserLoginRequired -and -not (Test-CodexAuthTransitionPending) -and
                    (Read-Auth $ActiveAuthPath) -ceq $json -and (Read-CodexAuthMode) -ceq 'account_json') 'First official login changed the existing account while still choosing settings.'
                $oldCount=@(Get-ChildItem -LiteralPath $env:CODEX_HOME -File -Filter 'auth.json.invalid-transition-*').Count
                # Execute the same transaction option used by the production
                # launcher, without terminating this test on a cancellation.
                $expected=if ($script:outcome -ceq 'cancel') { 130 } else { 1 }
                $code=Invoke-CodexFreshLogin -Explicit -Flow $BrowserLoginFlow
                Assert-Case ($code -eq $expected -and -not (Test-CodexAuthTransitionPending) -and
                    (Read-Auth $ActiveAuthPath) -ceq $json -and (Read-CodexAuthMode) -ceq 'account_json' -and
                    (Read-Auth $AccountJsonAuthPath) -ceq $json -and -not (Test-Path -LiteralPath $BrowserAuthPath)) 'First official login did not keep the previous mode and credentials after cancellation or failure.'
                $expectedQuarantine=if ($script:outcome -ceq 'partial') { $oldCount+1 } else { $oldCount }
                Assert-Case (@(Get-ChildItem -LiteralPath $env:CODEX_HOME -File -Filter 'auth.json.invalid-transition-*').Count -eq $expectedQuarantine) 'A partial unconfirmed result was not isolated.'
            }
        }
    }
    $freshTail=$loginNodes[0].Clauses[0].Item2.Statements[0].Extent.Text
    Assert-Case ($freshTail -cmatch 'Invoke-CodexFreshLogin -Flow \$BrowserLoginFlow -Explicit(\s|$)') 'The main launcher is not using the rollback tested above.'
    Write-Output 'PASS first official login cancellation/failure leaves original mode and account active across menu and CLI'
} finally {
    $env:CODEX_HOME=$oldHome
    if (Test-Path -LiteralPath $Root) {
        $item=Get-Item -LiteralPath $Root -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Unsafe fixture cleanup.'}
        foreach ($child in @(Get-ChildItem -LiteralPath $Root -Force -Recurse)) {
            if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Linked fixture cleanup refused.'}
        }
        Remove-Item -LiteralPath $Root -Recurse -Force
    }
}
