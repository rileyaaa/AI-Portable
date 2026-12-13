#Requires -Version 5.1
# No management command may overwrite the saved namespaces, even with both enabled.
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText((Join-Path (Split-Path -Parent $PSScriptRoot) 'run-codex.ps1'))
$tokens = $null; $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($source,[ref]$tokens,[ref]$errors)
if ($errors.Count -or $source.Contains('Save-PortableExtensionCommandResult') -or $source.Contains('$PortableMaintenanceMode')) {
    throw 'Launcher parse failure or retired write-back path present.'
}
$parser = $ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Test-AndNormalizeCodexCliArgs'},$true)
. ([scriptblock]::Create($parser.Extent.Text))
function Stop-UnsafeCodexCliArgument($Argument,$Reason) { throw ('BLOCKED:' + $Argument) }
$ConfiguredAuthMode = 'api'; $PreviousAuthMode = ''
foreach ($enabled in @($false,$true)) {
    $policy = @()
    if ($enabled) { $policy = @('mcp_servers','plugins') }
    $PortableExtensionPolicy = [pscustomobject]@{AllowedNamespaces=$policy}
    foreach ($command in @('mcp','plugin')) {
        foreach ($verb in @('list','add','remove','marketplace')) {
            $arguments = New-Object 'System.Collections.Generic.List[string]'
            $arguments.Add($command); $arguments.Add($verb)
            try {
                $null = Test-AndNormalizeCodexCliArgs -InputArgs $arguments
                throw "Unexpected command acceptance: $command $verb"
            } catch {
                if ($_.Exception.Message -cne ('BLOCKED:' + $command)) { throw }
            }
        }
    }
}
Write-Output 'PASS extension settings protected with and without session activation'
