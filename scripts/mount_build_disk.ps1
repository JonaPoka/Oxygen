#Requires -Version 5.1
<#
.SYNOPSIS
    Creates (first run) or re-attaches Oxygen's expandable NTFS build disk (O:\)
    backed by E:\OxygenBrowser\build\oxygen_ntfs.vhdx.

.DESCRIPTION
    Portable SSDs like E:\ are factory-formatted as exFAT with 128 KB clusters.
    Unpacking Chromium's ~650,000 small files directly onto 128 KB exFAT wastes
    ~75-90 GiB in cluster slack and lacks NTFS hardlinks/symlinks required by
    Chromium's toolchain. Mounting a dynamically-expanding 4 KB NTFS VHDX stored
    on E:\ gives Chromium a native NTFS drive (O:\) without reformatting E:\.
#>

param(
    [string]$VhdxPath = "E:\OxygenBrowser\build\oxygen_ntfs.vhdx",
    [string]$DriveLetter = "O",
    [int]$MaxSizeMB = 135000
)

$ErrorActionPreference = "Stop"

if (Test-Path "${DriveLetter}:\.oxygen_build_root") {
    Write-Host "[oxygen-disk] NTFS build volume ${DriveLetter}:\ is already mounted and ready."
    exit 0
}

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)

if (-not $isAdmin) {
    Write-Host "[oxygen-disk] Requesting Administrator elevation (UAC) to mount NTFS VHDX at ${DriveLetter}:\ ..."
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -VhdxPath `"$VhdxPath`" -DriveLetter `"$DriveLetter`" -MaxSizeMB $MaxSizeMB"
    $proc = Start-Process -FilePath "powershell.exe" -ArgumentList $argList -Verb RunAs -PassThru -Wait
    exit $proc.ExitCode
}

$vhdxDir = Split-Path -Parent $VhdxPath
New-Item -ItemType Directory -Force -Path $vhdxDir | Out-Null

$dpScript = Join-Path $vhdxDir "diskpart_mount.txt"

if (-not (Test-Path $VhdxPath)) {
    Write-Host "[oxygen-disk] Creating expandable NTFS VHDX ($MaxSizeMB MB max) at $VhdxPath ..."
    @"
create vdisk file="$VhdxPath" maximum=$MaxSizeMB type=expandable
select vdisk file="$VhdxPath"
attach vdisk
create partition primary
format fs=ntfs unit=4096 label="OxygenBuild" quick
assign letter=$DriveLetter
exit
"@ | Set-Content -Path $dpScript -Encoding ASCII
} else {
    Write-Host "[oxygen-disk] Attaching existing NTFS VHDX $VhdxPath to ${DriveLetter}:\ ..."
    @"
select vdisk file="$VhdxPath"
attach vdisk
select partition 1
assign letter=$DriveLetter
exit
"@ | Set-Content -Path $dpScript -Encoding ASCII
}

try {
    & diskpart.exe /s $dpScript
    if ($LASTEXITCODE -ne 0) {
        throw "diskpart exited with code $LASTEXITCODE"
    }
} finally {
    Remove-Item -Force $dpScript -ErrorAction SilentlyContinue
}

# Wait briefly for volume mount and grant current standard user full access
Start-Sleep -Seconds 2
"Oxygen Browser NTFS Build Volume" | Set-Content -Path "${DriveLetter}:\.oxygen_build_root" -Encoding UTF8
& icacls.exe "${DriveLetter}:\" /grant "*S-1-5-32-545:(OI)(CI)F" | Out-Null
Write-Host "[oxygen-disk] Successfully mounted NTFS volume at ${DriveLetter}:\"
