#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Environment & Disk Readiness Doctor

Audits disk capacity (workspace drive + Windows system drive), Python toolchain,
Visual Studio C++ / ATL-MFC components, Windows SDK version required by the
pinned Chromium release, 7-Zip, and Windows MAX_PATH configuration.
"""

from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import winreg
from dataclasses import dataclass
from pathlib import Path

from _paths import (
    DEFAULT_VHDX_DRIVE,
    LOCAL_BUILD_DIR,
    ROOT_DIR,
    UPSTREAM_CORE_DIR,
    UPSTREAM_WIN_DIR,
    get_active_build_dir,
    get_volume_filesystem,
)

# Chromium 159.x Windows SDK requirement (from build/vs_toolchain.py & upstream CI)
REQUIRED_WINDOWS_SDK = "10.0.28000.0"

# Disk thresholds in GiB
WORKSPACE_RECOMMENDED_GIB = 110.0
WORKSPACE_LOWDISK_MIN_GIB = 80.0
SYSTEM_DRIVE_RECOMMENDED_GIB = 15.0
SYSTEM_DRIVE_MIN_GIB = 8.0


@dataclass
class CheckResult:
    name: str
    status: str  # PASS, WARN, FAIL
    summary: str
    remediation: str = ""


def _bytes_to_gib(num_bytes: int) -> float:
    return num_bytes / (1024 ** 3)


def _get_system_ram_gib() -> float:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(stat)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
    return _bytes_to_gib(stat.ullTotalPhys)


def check_versions() -> CheckResult:
    oxy_ver_file = ROOT_DIR / "oxygen_version.txt"
    chr_ver_file = UPSTREAM_CORE_DIR / "chromium_version.txt"
    if not chr_ver_file.exists():
        return CheckResult(
            "Upstream Submodules",
            "FAIL",
            "upstream/ungoogled-chromium-windows submodule is not initialized.",
            "Run: git submodule update --init --recursive",
        )
    oxy_ver = oxy_ver_file.read_text(encoding="utf-8").strip() if oxy_ver_file.exists() else "unknown"
    chr_ver = chr_ver_file.read_text(encoding="utf-8").strip()
    return CheckResult(
        "Project & Upstream Versions",
        "PASS",
        f"Oxygen {oxy_ver} on ungoogled-chromium {chr_ver}",
    )


def check_workspace_disk() -> CheckResult:
    active_build = get_active_build_dir()
    host_fs = get_volume_filesystem(ROOT_DIR)
    build_fs = get_volume_filesystem(active_build)

    # Always check underlying physical free space on workspace drive too
    host_usage = shutil.disk_usage(ROOT_DIR)
    host_free_gib = _bytes_to_gib(host_usage.free)
    host_total_gib = _bytes_to_gib(host_usage.total)

    if build_fs.upper() != "NTFS":
        return CheckResult(
            f"Build Filesystem ({active_build.drive or active_build})",
            "FAIL",
            f"Workspace is formatted as {build_fs} ({host_free_gib:.1f} GiB free). Chromium requires NTFS (exFAT 128 KB clusters waste ~75+ GiB and lack symlinks/hardlinks).",
            r"Mount Oxygen's expandable NTFS VHDX (O:\) without reformatting E:\: powershell -ExecutionPolicy Bypass -File scripts\mount_build_disk.ps1",
        )

    build_usage = shutil.disk_usage(active_build)
    effective_free_gib = min(host_free_gib, _bytes_to_gib(build_usage.free))

    label = (
        f"Build Disk ({active_build} NTFS VHDX on {ROOT_DIR.drive} {host_fs})"
        if active_build == DEFAULT_VHDX_DRIVE
        else f"Workspace Disk ({ROOT_DIR.drive} NTFS)"
    )

    if effective_free_gib >= WORKSPACE_RECOMMENDED_GIB:
        return CheckResult(
            label,
            "PASS",
            f"{effective_free_gib:.1f} GiB effective NTFS capacity available ({host_free_gib:.1f} GiB physical free on {ROOT_DIR.drive} / {host_total_gib:.1f} GiB)",
        )
    if effective_free_gib >= WORKSPACE_LOWDISK_MIN_GIB:
        return CheckResult(
            label,
            "WARN",
            f"{effective_free_gib:.1f} GiB effective NTFS capacity (tight; standard build needs ~{WORKSPACE_RECOMMENDED_GIB:.0f}+ GiB)",
            "Use `--tarball --low-disk` when building, or free an extra 25-35 GiB for comfortable incremental rebuilds.",
        )
    shortfall_low = WORKSPACE_LOWDISK_MIN_GIB - effective_free_gib
    shortfall_std = WORKSPACE_RECOMMENDED_GIB - effective_free_gib
    return CheckResult(
        label,
        "WARN",
        f"{effective_free_gib:.1f} GiB free (below {WORKSPACE_LOWDISK_MIN_GIB:.0f} GiB low-disk floor / {WORKSPACE_RECOMMENDED_GIB:.0f} GiB recommended)",
        f"Free at least ~{shortfall_low:.0f}-15 GiB for `--tarball --low-disk`, or ~{shortfall_std:.0f}+ GiB for standard PGO builds.",
    )


def check_system_disk() -> CheckResult:
    sys_drive = os.environ.get("SystemDrive", "C:") + "\\"
    usage = shutil.disk_usage(sys_drive)
    free_gib = _bytes_to_gib(usage.free)
    total_gib = _bytes_to_gib(usage.total)

    if free_gib >= SYSTEM_DRIVE_RECOMMENDED_GIB:
        return CheckResult(
            f"System Disk ({sys_drive.rstrip(chr(92))})",
            "PASS",
            f"{free_gib:.1f} GiB free of {total_gib:.1f} GiB",
        )
    if free_gib >= SYSTEM_DRIVE_MIN_GIB:
        return CheckResult(
            f"System Disk ({sys_drive.rstrip(chr(92))})",
            "WARN",
            f"{free_gib:.1f} GiB free of {total_gib:.1f} GiB (tight for SDK installs & Windows pagefile)",
            f"Oxygen redirects TEMP/TMP/CARGO/PIP to {ROOT_DIR / 'build' / 'tmp'}, but ~{SYSTEM_DRIVE_RECOMMENDED_GIB:.0f}+ GiB free on C: is recommended.",
        )
    return CheckResult(
        f"System Disk ({sys_drive.rstrip(chr(92))})",
        "FAIL",
        f"CRITICAL: Only {free_gib:.1f} GiB free on C:! Installing Windows SDK {REQUIRED_WINDOWS_SDK} (~3 GiB) + LTO pagefile needs ~{SYSTEM_DRIVE_RECOMMENDED_GIB:.0f}+ GiB.",
        "Free ~12-15+ GiB on C: (e.g., uninstall unused side-by-side Visual Studio 2022 or old Windows SDK 10.0.20348.0 if no longer needed, clear %TEMP% / WinSxS / caches).",
    )


def check_python_env() -> CheckResult:
    ver = sys.version_info
    if (ver.major, ver.minor) < (3, 11):
        return CheckResult(
            "Python Runtime",
            "FAIL",
            f"Running Python {ver.major}.{ver.minor}.{ver.micro}, but >= 3.11 is required.",
            r"Run scripts using Oxygen's venv: .\.venv\Scripts\python.exe scripts\doctor.py",
        )

    missing = []
    try:
        import httplib2  # type: ignore
        if getattr(httplib2, "__version__", "") != "0.22.0":
            missing.append(f"httplib2==0.22.0 (found {getattr(httplib2, '__version__', 'unknown')})")
    except ImportError:
        missing.append("httplib2==0.22.0")

    if importlib.util.find_spec("clang") is None:
        missing.append("clang==21.1.7")

    if missing:
        return CheckResult(
            "Python Runtime & Packages",
            "FAIL",
            f"Python {ver.major}.{ver.minor}.{ver.micro} missing required packages: {', '.join(missing)}",
            r"Run: .\.venv\Scripts\python.exe -m pip install httplib2==0.22.0 clang==21.1.7",
        )

    return CheckResult(
        "Python Runtime & Packages",
        "PASS",
        f"Python {ver.major}.{ver.minor}.{ver.micro} ({sys.executable}) with httplib2==0.22.0 & clang bindings",
    )


def check_long_paths() -> CheckResult:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\FileSystem",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
            if int(val) == 1:
                return CheckResult("Windows MAX_PATH Lift", "PASS", "LongPathsEnabled = 1")
    except OSError:
        pass
    return CheckResult(
        "Windows MAX_PATH Lift",
        "FAIL",
        "LongPathsEnabled is not set to 1 (paths > 260 chars will break Chromium builds).",
        r"Run in Admin PowerShell: Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name 'LongPathsEnabled' -Value 1",
    )


def check_7zip() -> CheckResult:
    candidates = [
        shutil.which("7z"),
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return CheckResult("7-Zip Extractor", "PASS", f"Found at {path}")
    return CheckResult(
        "7-Zip Extractor",
        "FAIL",
        "7z.exe not found.",
        "Install 7-Zip via: winget install --id 7zip.7zip -e",
    )


def check_visual_studio() -> CheckResult:
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = Path(pf86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.exists():
        return CheckResult(
            "Visual Studio C++ Toolchain",
            "FAIL",
            "vswhere.exe not found.",
            "Install Visual Studio 2022 or 2026 with 'Desktop development with C++' + ATL/MFC.",
        )

    res = subprocess.run(
        [str(vswhere), "-products", "*", "-format", "json"],
        capture_output=True,
        text=True,
        check=True,
    )
    instances = json.loads(res.stdout or "[]")
    if not instances:
        return CheckResult(
            "Visual Studio C++ Toolchain",
            "FAIL",
            "No Visual Studio instances reported by vswhere.",
            "Install Visual Studio 2022 or 2026 with 'Desktop development with C++' + ATL/MFC.",
        )

    valid_installs = []
    all_names = []
    for inst in instances:
        disp = inst.get("displayName", inst.get("installationVersion", "VS"))
        all_names.append(disp)
        install_path = Path(inst["installationPath"])
        vcvars = install_path / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
        msvc_root = install_path / "VC" / "Tools" / "MSVC"
        has_atlmfc = False
        if msvc_root.exists():
            toolsets = sorted(msvc_root.iterdir())
            if toolsets:
                has_atlmfc = (toolsets[-1] / "atlmfc").exists()
        if vcvars.exists() and has_atlmfc:
            valid_installs.append(f"{disp} ({install_path})")

    if not valid_installs:
        return CheckResult(
            "Visual Studio C++ Toolchain",
            "FAIL",
            f"Found {', '.join(all_names)}, but vcvars64.bat or C++ ATL/MFC is missing.",
            "Open Visual Studio Installer and add 'Desktop development with C++' + C++ ATL/MFC for x64.",
        )

    note = ""
    if len(instances) > 1:
        note = (
            f"Tip: {len(instances)} VS editions are installed side-by-side ({', '.join(all_names)}). "
            "Chromium 159 natively supports VS 2026, so removing an unused older VS install can reclaim ~10-15 GiB on C:."
        )
    return CheckResult(
        "Visual Studio C++ Toolchain",
        "PASS",
        f"Ready: {'; '.join(valid_installs)}",
        note,
    )


def check_windows_sdk() -> CheckResult:
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    kits_root = Path(pf86) / "Windows Kits" / "10"
    inc_root = kits_root / "Include"
    installed = sorted(p.name for p in inc_root.iterdir() if p.is_dir()) if inc_root.exists() else []
    cdb_exists = (kits_root / "Debuggers" / "x64" / "cdb.exe").exists()

    has_req = REQUIRED_WINDOWS_SDK in installed
    if has_req and cdb_exists:
        return CheckResult(
            "Windows SDK & Debuggers",
            "PASS",
            f"SDK {REQUIRED_WINDOWS_SDK} + x64 Debugging Tools (cdb.exe) installed (all SDKs: {', '.join(installed)})",
        )

    problems = []
    if not has_req:
        problems.append(f"SDK {REQUIRED_WINDOWS_SDK} not installed (found: {', '.join(installed) or 'none'})")
    if not cdb_exists:
        problems.append("Debugging Tools for Windows (cdb.exe) missing")

    return CheckResult(
        "Windows SDK & Debuggers",
        "FAIL",
        "; ".join(problems),
        (
            f"After freeing space on C:, install Windows SDK {REQUIRED_WINDOWS_SDK} (with Desktop C++ x64 & Debugging Tools) "
            "via Visual Studio Installer or run `python scripts/doctor.py --print-sdk-install` for the unattended installer command."
        ),
    )


def check_cpu_ram() -> CheckResult:
    ram_gib = _get_system_ram_gib()
    cores = os.cpu_count() or 4
    rec_jobs = min(cores, max(2, int(ram_gib // 2)))
    if ram_gib < 15.0:
        return CheckResult(
            "Memory & CPU Parallelism",
            "WARN",
            f"{ram_gib:.1f} GiB RAM, {cores} logical cores (low RAM for parallel Chromium LTO).",
            f"Pass `-j {rec_jobs}` to scripts/build.py to avoid out-of-memory crashes.",
        )
    return CheckResult(
        "Memory & CPU Parallelism",
        "PASS",
        f"{ram_gib:.1f} GiB RAM, {cores} logical cores (recommended Ninja parallelism: `-j {min(cores, 14)}` to `-j {cores}`)",
    )


def print_sdk_install_command() -> None:
    print(
        f"""# Run in an elevated (Administrator) PowerShell AFTER freeing >= 12-15 GiB on C::
$tmpDir = "{ROOT_DIR}\\build\\tmp"
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
$installer = "$tmpDir\\winsdksetup.exe"
Invoke-WebRequest -Uri "https://download.microsoft.com/download/38ab8f6d-3676-4860-ae84-3361308b9d7f/KIT_BUNDLE_WINDOWSSDK_MEDIACREATION/winsdksetup.exe" -OutFile $installer
Start-Process -FilePath $installer -ArgumentList "/features OptionId.DesktopCPPx64 OptionId.DesktopCPPx86 OptionId.DesktopCPPArm64 OptionId.WindowsDesktopDebuggers OptionId.UWPCPP OptionId.SigningTools /q /norestart /ceip off" -Wait -NoNewWindow
"""
    )


def main() -> int:
    if "--print-sdk-install" in sys.argv:
        print_sdk_install_command()
        return 0

    checks = [
        check_versions(),
        check_workspace_disk(),
        check_system_disk(),
        check_python_env(),
        check_long_paths(),
        check_7zip(),
        check_visual_studio(),
        check_windows_sdk(),
        check_cpu_ram(),
    ]

    print("=" * 74)
    print("  OXYGEN BROWSER — BUILD ENVIRONMENT & DISK READINESS REPORT")
    print("=" * 74)

    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for item in checks:
        counts[item.status] += 1
        badge = {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]"}[item.status]
        print(f"{badge} {item.name}: {item.summary}")
        if item.remediation:
            print(f"       -> {item.remediation}")

    print("-" * 74)
    print(
        f"Summary: {counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} blockers"
    )
    print("=" * 74)
    return 1 if counts["FAIL"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
