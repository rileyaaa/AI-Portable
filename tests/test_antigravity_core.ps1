#Requires -Version 5.1
# Offline fixture. No user profile or credential store is inspected.
$ErrorActionPreference = 'Stop'
$source = Join-Path (Split-Path -Parent $PSScriptRoot) 'tool'
. (Join-Path $source 'antigravity-core.ps1')
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('antigravity-core-' + [guid]::NewGuid().ToString('N'))
$root = Join-Path $fixture 'portable with spaces'
$toolsDir = Join-Path $root 'cores/antigravity'
$bin = $toolsDir
$exe = Join-Path $bin 'agy.exe'
$bytes = [Text.Encoding]::UTF8.GetBytes("synthetic fixture, never executed")
function Assert-Fails {
    param([scriptblock]$Action, [string]$Expected)
    try { & $Action }
    catch {
        if ($_.Exception.Message -notmatch $Expected) { throw }
        return
    }
    throw "Expected a failure matching $Expected"
}
try {
    [void][IO.Directory]::CreateDirectory($toolsDir)
    $pin = [IO.File]::ReadAllText((Join-Path (Split-Path -Parent $source) 'cores/antigravity/antigravity-core.json')) | ConvertFrom-Json
    if ($pin.version -ne '1.5.29') { throw 'Update the fixture for the audited upstream release.' }
    $sha = [Security.Cryptography.SHA512]::Create()
    try { $pin.sha512 = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
    $pinPath = Join-Path $toolsDir 'antigravity-core.json'
    [IO.File]::WriteAllText($pinPath, ($pin | ConvertTo-Json))
    Assert-Fails { Resolve-AntigravityCore $root } 'offline'
    if ([IO.File]::Exists($exe)) { throw 'Missing core was replaced.' }
    [IO.File]::WriteAllText($exe,'truncated')
    Assert-Fails { Resolve-AntigravityCore $root } 'SHA-512 mismatch'
    if ([IO.File]::ReadAllText($exe) -cne 'truncated') { throw 'Changed a damaged core.' }
    [IO.File]::WriteAllBytes($exe,$bytes)
    $installed = [IO.File]::Open($exe, 'Open', 'Read', 'Read')
    try {
        if ((Resolve-AntigravityCore $root) -cne $exe) { throw 'Cannot verify shared read-only executable.' }
    } finally { $installed.Dispose() }
    $pin.url = $pin.url.Replace('https:', 'http:')
    [IO.File]::WriteAllText($pinPath, ($pin | ConvertTo-Json))
    Assert-Fails { Resolve-AntigravityCore $root } 'Invalid Google'
    $pin.url = $pin.url.Replace('http:', 'https:')
    [IO.File]::WriteAllText($pinPath, ($pin | ConvertTo-Json))

    # Junctions need no elevated symlink privilege on Windows. Remove the link
    # itself before deleting the fixture; never recursively clean a target.
    $link = Join-Path $fixture 'linked-root'
    if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        [void](New-Item -ItemType Junction -Path $link -Target $root)
    } else {
        [void](New-Item -ItemType SymbolicLink -Path $link -Target $root)
    }
    try { Assert-Fails { Resolve-AntigravityCore $link } 'Unsafe Antigravity path' }
    finally { [IO.Directory]::Delete($link) }

    'Bundled Antigravity verifier fixture passed.'
} finally {
    if ([IO.Directory]::Exists($fixture)) { [IO.Directory]::Delete($fixture, $true) }
}
