#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Windows Release Packager

Packages `build/src/out/Default` into:
  - `build/oxygen_<oxygen_ver>_chromium-<chromium_ver>_installer_<cpu>.exe`
  - `build/oxygen_<oxygen_ver>_chromium-<chromium_ver>_windows_<cpu>.zip`
"""

from __future__ import annotations

import argparse
import platform
import shutil
import sys
from pathlib import Path

from _paths import LOCAL_BUILD_DIR, ROOT_DIR, UPSTREAM_CORE_DIR, get_active_build_dir

sys.path.insert(0, str(UPSTREAM_CORE_DIR / "utils"))
import filescfg  # type: ignore  # noqa: E402
from _common import ENCODING, get_chromium_version  # type: ignore  # noqa: E402
sys.path.pop(0)


def get_oxygen_version() -> str:
    return (ROOT_DIR / "oxygen_version.txt").read_text(encoding=ENCODING).strip()


def detect_target_cpu(build_outputs: Path) -> str:
    args_gn = (build_outputs / "args.gn").read_text(encoding=ENCODING)
    for cpu in ("x64", "x86", "arm64"):
        if f'target_cpu="{cpu}"' in args_gn:
            return cpu
    raise RuntimeError(f"Could not determine target_cpu from {build_outputs / 'args.gn'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cpu-arch",
        default=platform.architecture()[0],
        choices=("64bit", "32bit", "arm"),
        help="Target architecture filter for FILES.cfg (default: %(default)s)",
    )
    args = parser.parse_args()

    active_build = get_active_build_dir()
    output_dir = LOCAL_BUILD_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    src_dir = active_build / "src"
    build_outputs = src_dir / "out" / "Default"
    if not build_outputs.exists():
        raise FileNotFoundError(f"Build output directory does not exist: {build_outputs}")

    oxy_ver = get_oxygen_version()
    chr_ver = get_chromium_version()
    cpu = detect_target_cpu(build_outputs)

    installer_src = build_outputs / "mini_installer.exe"
    if installer_src.exists():
        installer_dst = output_dir / f"oxygen_{oxy_ver}_chromium-{chr_ver}_installer_{cpu}.exe"
        shutil.copy2(installer_src, installer_dst)
        print(f"[oxygen-package] Created installer: {installer_dst}")

    timestamp = None
    committime_file = src_dir / "build" / "util" / "LASTCHANGE.committime"
    if committime_file.exists():
        timestamp = int(committime_file.read_text(encoding=ENCODING).strip())

    zip_dst = output_dir / f"oxygen_{oxy_ver}_chromium-{chr_ver}_windows_{cpu}.zip"
    excluded_files = {
        Path("mini_installer.exe"),
        Path("mini_installer_exe_version.rc"),
        Path("setup.exe"),
        Path("chrome.packed.7z"),
    }
    files_generator = filescfg.filescfg_generator(
        src_dir / "chrome" / "tools" / "build" / "win" / "FILES.cfg",
        build_outputs,
        args.cpu_arch,
        excluded_files,
    )
    filescfg.create_archive(files_generator, tuple(), build_outputs, zip_dst, timestamp)
    print(f"[oxygen-package] Created portable archive: {zip_dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
