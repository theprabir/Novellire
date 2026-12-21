# Install or update Novellire for the current user.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File installer\install.ps1
#   powershell -ExecutionPolicy Bypass -File installer\install.ps1 -PackagePath .\Novellire-1.0.0-win64.zip
#   powershell -ExecutionPolicy Bypass -File installer\install.ps1 -PackageUrl https://example/Novellire.zip -Checksum <sha256>
#
# The package is verified before use. No administrator rights are needed.
# Novel folders are never touched.

[CmdletBinding()]
param(
    [string]$PackagePath,
    [string]$PackageUrl,
    [string]$Checksum,
    [switch]$NoStartMenu,
    [switch]$NoPath
)

$ErrorActionPreference = "Stop"

function Stop-Install([string]$Message) {
    Write-Error $Message
    exit 1
}

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
    [Environment]::OSVersion.Version.Major -lt 10) {
    Stop-Install "Novellire needs Windows 10 or Windows 11."
}

$DataRoot = [System.IO.Path]::GetPathRoot($env:LOCALAPPDATA)
if ($DataRoot) {
    $Drive = New-Object System.IO.DriveInfo($DataRoot)
    if ($Drive.AvailableFreeSpace -lt 300MB) {
        Stop-Install "Novellire needs at least 300 MB of free space on $DataRoot"
    }
}

[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

if (-not $PackagePath -and -not $PackageUrl) {
    $localPackages = @(
        Get-ChildItem -Path $PSScriptRoot -Filter "Novellire-*-win64.zip" -File |
            Sort-Object LastWriteTime -Descending
    )
    if ($localPackages.Count -eq 0) {
        Stop-Install "No package found. Pass -PackagePath or -PackageUrl."
    }
    $PackagePath = $localPackages[0].FullName
}

$TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("novellire-install-" + [guid]::NewGuid())
New-Item -ItemType Directory -Force -Path $TempRoot | Out-Null

try {
    $Source = $null
    if ($PackagePath) {
        $Source = (Resolve-Path -LiteralPath $PackagePath).Path
    } else {
        if (-not $PackageUrl.StartsWith("https://") -and
            -not $PackageUrl.StartsWith("http://127.0.0.1")) {
            Stop-Install "The download URL must use HTTPS."
        }
        $Source = Join-Path $TempRoot "Novellire-win64.zip"
        Write-Host "Downloading $PackageUrl"
        Invoke-WebRequest -Uri $PackageUrl -OutFile $Source -UseBasicParsing
    }

    if (-not $Checksum) {
        $ChecksumFile = "$Source.sha256"
        if (-not (Test-Path -LiteralPath $ChecksumFile)) {
            Stop-Install "The checksum file is missing: $ChecksumFile"
        }
        $Checksum = ((Get-Content -LiteralPath $ChecksumFile -First 1) -split "\s+")[0]
    }
    if ($Checksum -notmatch "^[0-9a-fA-F]{64}$") {
        Stop-Install "The SHA256 checksum is not valid."
    }
    $Actual = (Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash
    if ($Actual -ne $Checksum) {
        Stop-Install "The package checksum does not match. Installation stopped."
    }

    $ExtractDir = Join-Path $TempRoot "payload"
    Expand-Archive -LiteralPath $Source -DestinationPath $ExtractDir -Force
    $Exe = Join-Path $ExtractDir "Novellire.exe"
    if (-not (Test-Path -LiteralPath $Exe)) {
        $found = Get-ChildItem -Path $ExtractDir -Filter "Novellire.exe" -Recurse -File |
            Select-Object -First 1
        if ($null -eq $found) { Stop-Install "The package does not contain Novellire.exe." }
        $ExtractDir = $found.DirectoryName
    }

    if (Get-Process -Name "Novellire" -ErrorAction SilentlyContinue) {
        Stop-Install "Novellire is running. Close it, then run the installer again."
    }

    $InstallRoot = Join-Path $env:LOCALAPPDATA "Programs\Novellire"
    $AppDir = Join-Path $InstallRoot "app"
    $BinDir = Join-Path $InstallRoot "bin"
    $DataDir = Join-Path $env:LOCALAPPDATA "Novellire"
    $WasInstalled = Test-Path -LiteralPath $AppDir

    if ($WasInstalled -and (Test-Path -LiteralPath $DataDir)) {
        $BackupRoot = Join-Path $env:LOCALAPPDATA "Novellire-backups"
        $BackupDir = Join-Path $BackupRoot (Get-Date -Format "yyyyMMdd-HHmmss")
        New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
        Copy-Item -Path (Join-Path $DataDir "*") -Destination $BackupDir -Recurse -Force
        Write-Host "Saved a settings backup in $BackupDir"
    }

    New-Item -ItemType Directory -Force -Path $InstallRoot, $BinDir | Out-Null
    $OldDir = $null
    if ($WasInstalled) {
        $OldDir = "$AppDir.old-" + (Get-Date -Format "yyyyMMddHHmmss")
        Move-Item -LiteralPath $AppDir -Destination $OldDir
    }

    try {
        New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
        Copy-Item -Path (Join-Path $ExtractDir "*") -Destination $AppDir -Recurse -Force
    } catch {
        if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }
        if ($OldDir -and (Test-Path -LiteralPath $OldDir)) {
            Move-Item -LiteralPath $OldDir -Destination $AppDir
        }
        throw
    }
    if ($OldDir -and (Test-Path -LiteralPath $OldDir)) {
        Remove-Item -LiteralPath $OldDir -Recurse -Force
    }

    $Uninstaller = Join-Path $ExtractDir "uninstall.ps1"
    if (Test-Path -LiteralPath $Uninstaller) {
        Copy-Item -LiteralPath $Uninstaller -Destination (Join-Path $InstallRoot "uninstall.ps1") -Force
    }

    $ShimContent = @'
@echo off
"%~dp0..\app\Novellire.exe" %*
'@
    Set-Content -LiteralPath (Join-Path $BinDir "novellire.cmd") -Value $ShimContent -Encoding ASCII

    if (-not $NoPath) {
        $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
        $Parts = @()
        if ($UserPath) { $Parts = @($UserPath -split ";" | Where-Object { $_ }) }
        $Found = $false
        foreach ($Part in $Parts) {
            if ($Part.TrimEnd("\") -ieq $BinDir.TrimEnd("\")) { $Found = $true }
        }
        if (-not $Found) {
            $Parts += $BinDir
            [Environment]::SetEnvironmentVariable("Path", ($Parts -join ";"), "User")
        }
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "User")
        $PathOk = @($env:Path -split ";" | Where-Object { $_.TrimEnd("\") -ieq $BinDir.TrimEnd("\") })
        if ($PathOk.Count -eq 0) {
            throw "Could not add $BinDir to the user PATH."
        }
    }

    if (-not $NoStartMenu) {
        $ShortcutPath = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Novellire.lnk"
        $Shell = New-Object -ComObject WScript.Shell
        $Shortcut = $Shell.CreateShortcut($ShortcutPath)
        $Shortcut.TargetPath = (Join-Path $AppDir "Novellire.exe")
        $Documents = [Environment]::GetFolderPath("MyDocuments")
        if (-not $Documents) { $Documents = $env:USERPROFILE }
        $Shortcut.WorkingDirectory = $Documents
        $Shortcut.Description = "Novellire novel-writing studio"
        $Shortcut.Save()
    }

    $VersionOutput = & (Join-Path $AppDir "Novellire.exe") --version 2>&1
    if ($LASTEXITCODE -ne 0) {
        Stop-Install "Novellire was installed but did not start correctly: $VersionOutput"
    }

    Write-Host ""
    Write-Host "Novellire installed successfully: $VersionOutput"
    Write-Host "Your novel folders and settings were preserved."
    Write-Host ""
    Write-Host "To start writing:"
    Write-Host "  1. Open a terminal in your novel folder."
    Write-Host "  2. Run: novellire"
    Write-Host ""
    if ($NoPath) {
        Write-Host "The command was not added to PATH. Use: $BinDir\novellire.cmd"
    } else {
        Write-Host "Open a new terminal before using the novellire command."
    }
    Write-Host "To remove Novellire, run: novellire uninstall"
} finally {
    if (Test-Path -LiteralPath $TempRoot) {
        Remove-Item -LiteralPath $TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
