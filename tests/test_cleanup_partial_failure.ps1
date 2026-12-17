#Requires -Version 5.1
# Run the real factory-cleanup BAT in the existing disposable Windows ConPTY
# harness. No live install, external file, real profile, login or download.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -cne 'true' -or $env:OS -ne 'Windows_NT') {
    throw 'Disposable Windows GitHub runner required for real factory reset transaction tests.'
}
$Root = Split-Path -Parent $PSScriptRoot
& python -I -B -X utf8 (Join-Path $Root 'ci/ai-windows/public-launchers.py') --factory-reset-transaction
exit $LASTEXITCODE
