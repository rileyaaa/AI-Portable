#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
if (!$env:AI_ROOT -or !$env:GITHUB_ACTIONS) { throw 'A disposable extracted package is required' }
foreach ($file in (Get-ChildItem *.ps1,system/*.ps1)) {
    $errors = $null
    [void][Management.Automation.Language.Parser]::ParseFile($file.FullName,[ref]$null,[ref]$errors)
    if ($errors) { throw ($errors | Out-String) }
}
foreach ($test in 'test_r3_profiles','test_r3_stdio','test_antigravity_skills','test_antigravity_menu','test_google_account_backup','test_portable_reset',
                   'test_parameter_audit','test_variable_audit','test_r3_runtime_adoption') {
    .\tool\python\python.exe -I -B -X utf8 "tests/$test.py"
    if ($LASTEXITCODE) { throw $test }
}
.\tool\node\node.exe tests/test_r3_web.js
if ($LASTEXITCODE) { throw 'Reader tests' }
foreach ($test in 'test_r3_windows','test_startup_model_picker') {
    powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "tests/$test.ps1"
    if ($LASTEXITCODE) { throw $test }
}
