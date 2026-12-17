#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Patch Exporter

Oxygen's patches are edited directly in the build tree (`<build>/src`) and
exported from it with this script. `patches/patch_files.json` lists the files
of each patch; `patches/series` gives the order.

Each file's diff is taken between two snapshots:
  - before: the file just before this patch — its pristine copy in
    `<build>/tmp/orig_backup` (after the ungoogled-chromium patches and domain
    substitution, before any Oxygen patch), or, when an earlier Oxygen patch
    also edits the file, the snapshot in `<build>/tmp/patch_bases/<patch>/`;
  - after: the next patch's snapshot of the file, or the current file.
Files a patch creates have no "before" and are exported as new files.

Commands:
  export_patches.py              regenerate every patch in the series
  export_patches.py track PATCH FILE...
      Run BEFORE editing a file for a patch. Records the file in the
      manifest, saves the snapshot the diff will start from, and adds a new
      patch to the series. FILE paths are relative to the source tree.
"""

from __future__ import annotations

import argparse
import difflib
import json
import shutil
import sys
from pathlib import Path

from _paths import ROOT_DIR, get_active_build_dir

BUILD_DIR = get_active_build_dir()
SRC = BUILD_DIR / "src"
ORIG = BUILD_DIR / "tmp" / "orig_backup"
BASES = BUILD_DIR / "tmp" / "patch_bases"
PATCHES = ROOT_DIR / "patches"
MANIFEST = PATCHES / "patch_files.json"
SERIES = PATCHES / "series"


def read_series() -> list[str]:
    entries = []
    for line in SERIES.read_text(encoding="utf-8").splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            entries.append(entry)
    return entries


def read_manifest() -> dict[str, list[str]]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def write_manifest(manifest: dict[str, list[str]]) -> None:
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8",
                        newline="\n")


def read_lines(path: Path) -> list[str] | None:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return text.splitlines(keepends=True)


def base_path(patch: str, rel: str) -> Path:
    return BASES / patch / rel


def patches_touching(rel: str, order: list[str],
                     manifest: dict[str, list[str]]) -> list[str]:
    return [p for p in order if rel in manifest.get(p, [])]


def before_after(patch: str, rel: str, order: list[str],
                 manifest: dict[str, list[str]]) -> tuple[list[str] | None, list[str]]:
    layers = patches_touching(rel, order, manifest)
    index = layers.index(patch)
    if index == 0:
        before = read_lines(ORIG / rel)
    else:
        snapshot = base_path(patch, rel)
        if not snapshot.exists():
            raise SystemExit(
                f"{rel} is edited by {layers[index - 1]} and {patch}, but there is "
                f"no snapshot at {snapshot}. Run `track` before editing.")
        before = read_lines(snapshot)
    if index + 1 < len(layers):
        after = read_lines(base_path(layers[index + 1], rel))
    else:
        after = read_lines(SRC / rel)
    if after is None:
        raise SystemExit(f"{rel} is listed in {patch} but does not exist.")
    return before, after


def unified_diff(rel: str, before: list[str] | None, after: list[str]) -> str:
    if before == after:
        raise SystemExit(f"No changes in {rel}; remove it from its patch.")
    text = "".join(difflib.unified_diff(
        before or [], after,
        fromfile="/dev/null" if before is None else f"a/{rel}",
        tofile=f"b/{rel}"))
    return text if text.endswith("\n") else text + "\n"


def export_all() -> int:
    order = read_series()
    manifest = read_manifest()
    missing = [p for p in order if p not in manifest]
    if missing:
        raise SystemExit(f"Patches in series but not in the manifest: {missing}")
    for patch in order:
        chunks = [unified_diff(rel, *before_after(patch, rel, order, manifest))
                  for rel in manifest[patch]]
        target = PATCHES / patch
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(chunks), encoding="utf-8", newline="\n")
        print(f"[oxygen-patches] Wrote {patch} ({len(manifest[patch])} files)")
    return 0


def track(patch: str, files: list[str]) -> int:
    order = read_series()
    manifest = read_manifest()
    if patch not in order:
        with SERIES.open("a", encoding="utf-8", newline="\n") as series:
            series.write(f"{patch}\n")
        order.append(patch)
        print(f"[oxygen-patches] Added {patch} to the series.")
    manifest.setdefault(patch, [])

    for rel in (f.replace("\\", "/") for f in files):
        if rel in manifest[patch]:
            print(f"  {rel}: already tracked")
            continue
        current = SRC / rel
        earlier = [p for p in patches_touching(rel, order, manifest)
                   if order.index(p) < order.index(patch)]
        later = [p for p in patches_touching(rel, order, manifest)
                 if order.index(p) > order.index(patch)]
        if later:
            raise SystemExit(f"{rel} is also edited by later patch {later[0]}; "
                             "edit it there or reorder the series.")
        if earlier:
            snapshot = base_path(patch, rel)
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(current, snapshot)
            print(f"  {rel}: snapshot after {earlier[-1]}")
        elif current.exists():
            pristine = ORIG / rel
            if not pristine.exists():
                pristine.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(current, pristine)
            print(f"  {rel}: pristine copy saved")
        else:
            print(f"  {rel}: new file")
        manifest[patch].append(rel)
    write_manifest(manifest)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command")
    track_parser = sub.add_parser("track", help="start editing files for a patch")
    track_parser.add_argument("patch", help="e.g. privacy/oxygen-content-blocking.patch")
    track_parser.add_argument("files", nargs="+")
    args = parser.parse_args()
    if not ORIG.exists():
        raise SystemExit(f"Missing pristine copies: {ORIG}")
    if args.command == "track":
        return track(args.patch, args.files)
    return export_all()


if __name__ == "__main__":
    sys.exit(main())
