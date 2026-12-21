<#
.SYNOPSIS
Build an AmigaBridge SD-card image on Windows 10/11 using WSL 2.
.EXAMPLE
.\scripts\build-image-windows.ps1 -InstallDependencies
.EXAMPLE
.\scripts\build-image-windows.ps1 -Distribution Ubuntu-24.04 -Raw
.EXAMPLE
.\scripts\build-image-windows.ps1 -BaseImage "C:\Downloads\official.img.xz"
#>
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()]
    [string] $Distribution = 'Ubuntu',
    [switch] $InstallDependencies,
    [switch] $Raw,
    [string] $BaseImage
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$wsl = Get-Command wsl.exe -CommandType Application -ErrorAction SilentlyContinue
if (-not $wsl) {
    throw 'WSL is required. Run wsl --install -d Ubuntu in an Administrator PowerShell, reboot if prompted and complete Ubuntu first launch.'
}

$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$runnerPath = Join-Path $repoRoot 'scripts\build-image-wsl.sh'
if (-not (Test-Path -LiteralPath $runnerPath -PathType Leaf)) {
    throw 'Missing scripts/build-image-wsl.sh. Download or clone the full AmigaBridge repository first.'
}

$wslArgs = @('--distribution', $Distribution, '--cd', $repoRoot, '--exec',
             'bash', 'scripts/build-image-wsl.sh')
if ($InstallDependencies) { $wslArgs += '--install-dependencies' }
if ($Raw) { $wslArgs += '--raw' }
if ($BaseImage) {
    if (-not (Test-Path -LiteralPath $BaseImage -PathType Leaf)) {
        throw "Base image not found: $BaseImage"
    }
    $wslArgs += @('--base-image', (Resolve-Path -LiteralPath $BaseImage).Path)
}

Write-Host "Building AmigaBridge with WSL distribution '$Distribution'..."
& $wsl.Source @wslArgs
$buildExit = $LASTEXITCODE
if ($buildExit -ne 0) {
    throw "WSL build failed (exit $buildExit). Check the error above. Use wsl --list --verbose to see installed distributions; use -InstallDependencies to install build prerequisites."
}

$artifact = if ($Raw) { 'AmigaBridge_v1.2.img' } else { 'AmigaBridge_v1.2.img.xz' }
$imagePath = Join-Path (Join-Path $repoRoot 'dist') $artifact
$checksumPath = "$imagePath.sha256"
if (-not (Test-Path -LiteralPath $imagePath -PathType Leaf) -or
    -not (Test-Path -LiteralPath $checksumPath -PathType Leaf)) {
    throw 'Build finished without the expected image and checksum.'
}

# Independently verify the copied Windows artifact before reporting success.
$expected = (Get-Content -LiteralPath $checksumPath -TotalCount 1).Split(' ', [StringSplitOptions]::RemoveEmptyEntries)[0]
$actual = (Get-FileHash -LiteralPath $imagePath -Algorithm SHA256).Hash
if ($expected -notmatch '^[a-fA-F0-9]{64}$' -or $actual -ne $expected) {
    throw "SHA-256 verification failed for $imagePath. Do not flash this file."
}

Write-Host "Built and verified: $imagePath"
Write-Host "Checksum: $checksumPath"
Write-Host 'Use Raspberry Pi Imager > Use custom to flash the image. Select the SD card carefully.'
