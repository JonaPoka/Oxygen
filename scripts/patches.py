#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Patch Overlay Manager

Manages Oxygen's Quilt-compatible patch series (`patches/series`) on top of an
unpacked `build/src` Chromium tree without touching upstream submodules.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from _paths import ROOT_DIR, get_active_build_dir

PATCHES_DIR = ROOT_DIR / "patches"
SERIES_FILE = PATCHES_DIR / "series"
DEFAULT_SRC_DIR = get_active_build_dir() / "src"
STATE_FILE_NAME = ".oxygen_applied_patches"


def read_series(series_path: Path = SERIES_FILE) -> list[Path]:
    if not series_path.exists():
        return []
    entries: list[Path] = []
    for raw_line in series_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if line:
            entries.append(series_path.parent / line)
    return entries


def find_patch_binary(source_tree: Path) -> Path:
    bundled = source_tree / "third_party" / "git" / "usr" / "bin" / "patch.exe"
    if bundled.exists():
        return bundled
    git_patch = Path(r"C:\Program Files\Git\usr\bin\patch.exe")
    if git_patch.exists():
        return git_patch
    which_patch = shutil.which("patch")
    if which_patch:
        return Path(which_patch)
    raise FileNotFoundError(
        "Could not locate patch.exe (checked build/src/third_party/git and Git for Windows)."
    )


def apply_oxygen_patches(source_tree: Path, dry_run: bool = False) -> None:
    patch_files = read_series()
    if not patch_files:
        print("[oxygen-patches] No active patches listed in patches/series (nothing to apply).")
        return

    if not source_tree.exists():
        raise FileNotFoundError(f"Source tree does not exist yet: {source_tree}")

    patch_bin = find_patch_binary(source_tree)
    state_file = source_tree / STATE_FILE_NAME
    already_applied = set(
        state_file.read_text(encoding="utf-8").splitlines() if state_file.exists() else []
    )

    for patch_path in patch_files:
        rel_name = patch_path.relative_to(PATCHES_DIR).as_posix()
        if not patch_path.exists():
            raise FileNotFoundError(f"Patch listed in series not found: {patch_path}")
        if not dry_run and rel_name in already_applied:
            print(f"[oxygen-patches] Skipping already applied patch: {rel_name}")
            continue

        cmd = [
            str(patch_bin),
            "-p1",
            "--ignore-whitespace",
            "-i",
            str(patch_path),
            "-d",
            str(source_tree),
            "--no-backup-if-mismatch",
            "--forward",
        ]
        if dry_run:
            cmd.append("--dry-run")

        label = "Verifying" if dry_run else "Applying"
        print(f"[oxygen-patches] {label} {rel_name} ...")
        subprocess.run(cmd, check=True)

        if not dry_run:
            already_applied.add(rel_name)
            state_file.write_text("\n".join(sorted(already_applied)) + "\n", encoding="utf-8")


def unapply_oxygen_patches(source_tree: Path) -> None:
    patch_files = read_series()
    state_file = source_tree / STATE_FILE_NAME
    if not state_file.exists():
        print("[oxygen-patches] No applied Oxygen patches recorded in build/src.")
        return

    applied = set(state_file.read_text(encoding="utf-8").splitlines())
    patch_bin = find_patch_binary(source_tree)

    for patch_path in reversed(patch_files):
        rel_name = patch_path.relative_to(PATCHES_DIR).as_posix()
        if rel_name not in applied:
            continue
        print(f"[oxygen-patches] Reversing {rel_name} ...")
        subprocess.run(
            [
                str(patch_bin),
                "-p1",
                "--ignore-whitespace",
                "-R",
                "--remove-empty-files",
                "-i",
                str(patch_path),
                "-d",
                str(source_tree),
                "--no-backup-if-mismatch",
            ],
            check=True,
        )
        applied.remove(rel_name)

    if applied:
        state_file.write_text("\n".join(sorted(applied)) + "\n", encoding="utf-8")
    else:
        state_file.unlink(missing_ok=True)


def show_status(source_tree: Path) -> None:
    patch_files = read_series()
    state_file = source_tree / STATE_FILE_NAME
    applied = set(
        state_file.read_text(encoding="utf-8").splitlines() if state_file.exists() else []
    )
    print(f"Series file : {SERIES_FILE}")
    print(f"Source tree : {source_tree} ({'exists' if source_tree.exists() else 'not unpacked yet'})")
    print(f"Patch count : {len(patch_files)}")
    for idx, p in enumerate(patch_files, 1):
        rel = p.relative_to(PATCHES_DIR).as_posix()
        exists_tag = "OK" if p.exists() else "MISSING FILE"
        applied_tag = "applied" if rel in applied else "pending"
        print(f"  {idx:02d}. {rel} [{exists_tag}, {applied_tag}]")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("status", "apply", "verify", "unapply"),
        help="Patch management command to run.",
    )
    parser.add_argument(
        "--src",
        type=Path,
        default=DEFAULT_SRC_DIR,
        help=f"Path to Chromium source tree (default: {DEFAULT_SRC_DIR})",
    )
    args = parser.parse_args()

    if args.action == "status":
        show_status(args.src)
    elif args.action == "apply":
        apply_oxygen_patches(args.src, dry_run=False)
    elif args.action == "verify":
        apply_oxygen_patches(args.src, dry_run=True)
    elif args.action == "unapply":
        unapply_oxygen_patches(args.src)
    return 0


if __name__ == "__main__":
    sys.exit(main())
