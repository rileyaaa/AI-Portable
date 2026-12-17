#Requires -Version 5.1
# Select production auth recovery as syntax, not a variable name or line indent.
function Get-TestCodexStartupRecovery {
    param([Management.Automation.Language.ScriptBlockAst]$Ast, [string]$Source, [switch]$Historical)
    # The launcher lives inside a process-environment try/finally. Locate
    # recovery through the AST, excluding helper function bodies and choosing
    # the outermost guard so diagnostics cannot accidentally run its else arm.
    $candidates = @($Ast.FindAll({param($node)
        if ($node -isnot [Management.Automation.Language.IfStatementAst]) { return $false }
        for ($parent = $node.Parent; $parent; $parent = $parent.Parent) {
            if ($parent -is [Management.Automation.Language.FunctionDefinitionAst]) { return $false }
        }
        return ($null -ne $node.Find({param($child)
            $child -is [Management.Automation.Language.CommandAst] -and
                $child.GetCommandName() -ceq 'Repair-CodexAuthTransition'
        }, $true) -and $null -ne $node.Find({param($child)
            $child -is [Management.Automation.Language.CommandAst] -and
                $child.GetCommandName() -ceq 'Read-CodexAuthMode'
        }, $true))
    }, $true))
    $guards = @($candidates | Where-Object {
        $candidate = $_
        -not @($candidates | Where-Object {
            $_.Extent.StartOffset -lt $candidate.Extent.StartOffset -and
            $_.Extent.EndOffset -gt $candidate.Extent.EndOffset
        }).Count
    })
    if ($guards.Count -eq 1) { return [scriptblock]::Create($guards[0].Extent.Text) }
    if ($guards.Count -ne 0 -or -not $Historical) { throw 'Expected one guarded startup recovery block.' }
    # Only explicit historical controls may use the old unguarded layout.
    $normalized = $Source.Replace("`r`n", "`n")
    $begin = $normalized.IndexOf("Repair-CodexAuthTransition`n`$PreviousAuthMode = Read-CodexAuthMode")
    if ($begin -lt 0) { throw 'Historical startup recovery source not found.' }
    $end = $normalized.IndexOf('$ConfiguredAuthMode = $env:CODEX_AUTH_MODE', $begin)
    if ($end -le $begin) { throw 'Historical recovery end not found.' }
    return [scriptblock]::Create($normalized.Substring($begin, $end - $begin))
}

# Use production argument classification rather than manufacturing its booleans.
function Get-TestCodexDiagnosticFlags {
    param([Management.Automation.Language.ScriptBlockAst]$Ast)
    $assignments = foreach ($name in @('$nativeHelpFlags', '$StandaloneCodexInfo', '$ReadOnlyCodexLoginStatus')) {
        $nodes = @($Ast.FindAll({param($node)
            $node -is [Management.Automation.Language.AssignmentStatementAst] -and
                $node.Left.Extent.Text -ceq $name
        }, $true))
        if ($nodes.Count -ne 1) { throw ('Expected one diagnostic assignment: ' + $name) }
        $nodes[0].Extent.Text
    }
    return [scriptblock]::Create($assignments -join "`n")
}
