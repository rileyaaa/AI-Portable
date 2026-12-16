# Pinned, bundled Google CLI only. Dot-source for reporting, run -Offline to verify.
[CmdletBinding()]
param([switch]$Offline)

function Test-AntigravityPath {
    param([string]$Path, [switch]$Directory, [switch]$AllowMissing)
    $parent = [IO.Path]::GetDirectoryName($Path)
    if ($parent) { [void](Test-AntigravityPath -Path $parent -Directory) }
    try { $attrs = [IO.File]::GetAttributes($Path) }
    catch [IO.FileNotFoundException] {
        if ($AllowMissing) { return $false }
        throw
    }
    catch [IO.DirectoryNotFoundException] {
        if ($AllowMissing) { return $false }
        throw
    }
    if (($attrs -band [IO.FileAttributes]::ReparsePoint) -or
        ([bool]($attrs -band [IO.FileAttributes]::Directory) -ne [bool]$Directory)) {
        throw "Unsafe Antigravity path: $Path"
    }
    if (-not $Directory) {
        $file = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        if ($file.LinkType -or ([string]$file.Mode).Contains('l')) { throw "Unsafe Antigravity path: $Path" }
    }
    return $true
}

function Assert-AntigravityHash {
    param([string]$Path, [string]$Expected)
    [void](Test-AntigravityPath -Path $Path)
    $stream = [IO.File]::Open($Path, 'Open', 'Read', 'Read')
    try {
        $hash = [Security.Cryptography.SHA512]::Create()
        try { $actual = [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '') }
        finally { $hash.Dispose() }
    } finally { $stream.Dispose() }
    if ($actual -ne $Expected) { throw "Antigravity SHA-512 mismatch: $Path" }
}

function Resolve-AntigravityCore {
    [CmdletBinding()]
    param([Parameter(Mandatory=$true)][string]$Root)
    $ErrorActionPreference = 'Stop'
    $Root = [IO.Path]::GetFullPath($Root)
    [void](Test-AntigravityPath -Path $Root -Directory)
    $manifest = Join-Path $Root 'cores/antigravity/antigravity-core.json'
    [void](Test-AntigravityPath -Path $manifest)
    $pin = [IO.File]::ReadAllText($manifest) | ConvertFrom-Json
    if ($pin.version -cnotmatch '\A[0-9]+\.[0-9]+\.[0-9]+\z' -or
        $pin.sha512 -cnotmatch '\A[0-9a-f]{128}\z' -or
        $pin.url -cnotmatch ('\Ahttps://storage\.googleapis\.com/antigravity-public/antigravity-cli/' +
            [regex]::Escape($pin.version) + '-[0-9]+/windows-x64/cli_windows_x64\.exe\z')) {
        throw 'Invalid Google Antigravity release pin.'
    }
    $bin = Join-Path $Root 'cores/antigravity'
    $exe = Join-Path $bin 'agy.exe'
    if (Test-AntigravityPath -Path $bin -Directory -AllowMissing) {
        if (Test-AntigravityPath -Path $exe -AllowMissing) {
            Assert-AntigravityHash $exe $pin.sha512
            return $exe
        }
    }
    throw 'Pinned Antigravity CLI is missing in offline mode.'
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    if (-not $Offline) { throw 'Use -Offline for the bundled core check.' }
    try {
        [void](Resolve-AntigravityCore -Root (Split-Path -Parent $PSScriptRoot))
    } catch {
        $cause = $_.Exception
        while ($cause.InnerException) { $cause = $cause.InnerException }
        # Win32 sharing/lock violations are temporary, not proof of damaged bytes.
        if ($cause -is [IO.IOException] -and (($cause.HResult -band 0xffff) -in @(32,33))) {
            [Console]::Error.WriteLine('Pinned Google CLI verification is temporarily blocked by a file lock.')
            exit 4
        }
        throw
    }
}
