# Remove Novellire from this computer.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File installer\uninstall.ps1
#   powershell -ExecutionPolicy Bypass -File installer\uninstall.ps1 -RemoveUserData
#   powershell -ExecutionPolicy Bypass -File installer\uninstall.ps1 -AllowRunning
#
# Application files and the launcher are removed. Novel folders are never
# touched. Application settings are removed only after an explicit answer.

[CmdletBinding()]
param(
    [switch]$RemoveUserData,
    [switch]$AllowRunning
)

$ErrorActionPreference = "Stop"

if (-not $AllowRunning -and (Get-Process -Name "Novellire" -ErrorAction SilentlyContinue)) {
    Write-Error "Novellire is running. Close it, then run the uninstaller again."
    exit 1
}

$InstallRoot = Join-Path $env:LOCALAPPDATA "Programs\Novellire"
$AppDir = Join-Path $InstallRoot "app"
$BinDir = Join-Path $InstallRoot "bin"
$DataDir = Join-Path $env:LOCALAPPDATA "Novellire"
$ShortcutPath = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Novellire.lnk"

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath) {
    $Parts = @($UserPath -split ";" | Where-Object { $_ -and ($_.TrimEnd("\") -ine $BinDir.TrimEnd("\")) })
    [Environment]::SetEnvironmentVariable("Path", ($Parts -join ";"), "User")
}

if (Test-Path -LiteralPath $ShortcutPath) {
    Remove-Item -LiteralPath $ShortcutPath -Force
}
if (Test-Path -LiteralPath $InstallRoot) {
    Remove-Item -LiteralPath $InstallRoot -Recurse -Force
}

$DeleteData = $RemoveUserData
if (-not $DeleteData -and (Test-Path -LiteralPath $DataDir)) {
    $Answer = Read-Host "Delete Novellire settings and provider keys in $DataDir? [y/N]"
    if ($Answer -match "^(y|yes)$") { $DeleteData = $true }
}
if ($DeleteData -and (Test-Path -LiteralPath $DataDir)) {
    Remove-Item -LiteralPath $DataDir -Recurse -Force
    Write-Host "Application settings removed."
} elseif (Test-Path -LiteralPath $DataDir) {
    Write-Host "Application settings kept in $DataDir"
}

Write-Host "Novellire was removed. Your novel folders were not changed."
