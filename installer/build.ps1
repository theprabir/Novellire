# Build the Windows Novellire installer package.
#
# Usage (from any folder):
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 -SkipFrontend
#
# Output: installer\out\Novellire-<version>-win64.zip and its .sha256 file.
# No administrator rights are needed and nothing is installed on this computer.

[CmdletBinding()]
param(
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "The backend virtual environment is missing: $Python"
}
if (-not (Test-Path (Join-Path $Frontend "package.json"))) {
    throw "The frontend folder is missing: $Frontend"
}

if (-not $SkipFrontend) {
    Write-Host "Building the frontend..."
    Push-Location $Frontend
    try {
        if (Test-Path "package-lock.json") {
            npm ci
        } else {
            npm install
        }
        if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "The frontend build failed." }
    } finally {
        Pop-Location
    }
}

if (-not (Test-Path (Join-Path $Frontend "dist\index.html"))) {
    throw "frontend\dist\index.html is missing. Build the frontend first."
}

Write-Host "Installing build tools..."
& $Python -m pip install -r (Join-Path $Backend "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install the build tools." }

$Version = (& $Python -c "import sys; sys.path.insert(0, r'$Backend'); from app import __version__; print(__version__)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $Version) { throw "Could not read the application version." }

$BuildRoot = Join-Path $PSScriptRoot "build"
$DistRoot = Join-Path $BuildRoot "dist"
$WorkRoot = Join-Path $BuildRoot "work"
$OutRoot = Join-Path $PSScriptRoot "out"
$ReleaseDir = Join-Path $OutRoot "Novellire-$Version-win64"
$ZipPath = Join-Path $OutRoot "Novellire-$Version-win64.zip"

if (Test-Path $BuildRoot) { Remove-Item $BuildRoot -Recurse -Force }
if (Test-Path $ReleaseDir) { Remove-Item $ReleaseDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $OutRoot | Out-Null

Write-Host "Packaging Novellire $Version..."
$env:NOVELLIRE_ROOT = $Root
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --distpath $DistRoot `
    --workpath $WorkRoot `
    (Join-Path $PSScriptRoot "windows\Novellire.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
Copy-Item (Join-Path $DistRoot "Novellire\*") $ReleaseDir -Recurse -Force
Copy-Item (Join-Path $Root "README.md") $ReleaseDir
Copy-Item (Join-Path $Root "LICENSE") $ReleaseDir
Copy-Item (Join-Path $PSScriptRoot "install.ps1") $ReleaseDir
Copy-Item (Join-Path $PSScriptRoot "uninstall.ps1") $ReleaseDir

if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path (Join-Path $ReleaseDir "*") -DestinationPath $ZipPath -CompressionLevel Optimal
$Hash = (Get-FileHash $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
$HashLine = "$Hash  " + (Split-Path -Leaf $ZipPath)
Set-Content -Path "$ZipPath.sha256" -Value $HashLine -Encoding ASCII

Write-Host ""
Write-Host "Package:  $ZipPath"
Write-Host "Checksum: $ZipPath.sha256"
Write-Host "SHA256:   $Hash"
