#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared path resolution helpers for Oxygen scripts.

Automatically uses the mounted NTFS VHDX volume (`O:\\`) when present (or
`OXYGEN_BUILD_DIR` if set), falling back to `E:\\OxygenBrowser\\build` when the
workspace itself resides on an NTFS volume.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
UPSTREAM_WIN_DIR = ROOT_DIR / "upstream" / "ungoogled-chromium-windows"
UPSTREAM_CORE_DIR = UPSTREAM_WIN_DIR / "ungoogled-chromium"
LOCAL_BUILD_DIR = ROOT_DIR / "build"
DEFAULT_VHDX_DRIVE = Path("O:/")


def get_volume_filesystem(path: Path) -> str:
    drive_root = Path(path.resolve().anchor)
    fs_buf = ctypes.create_unicode_buffer(64)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        str(drive_root),
        None,
        0,
        None,
        None,
        None,
        fs_buf,
        len(fs_buf),
    )
    return fs_buf.value if ok else "Unknown"


def get_active_build_dir() -> Path:
    env_override = os.environ.get("OXYGEN_BUILD_DIR")
    if env_override:
        return Path(env_override).resolve()
    if (DEFAULT_VHDX_DRIVE / ".oxygen_build_root").exists():
        return DEFAULT_VHDX_DRIVE
    return LOCAL_BUILD_DIR
