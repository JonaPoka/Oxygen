#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Filter List Overlay Applier

Copies the ad and tracker filter lists from `filters/` into the source tree's
`third_party/easylist/`, where the build compiles them into the browser. The
lists are megabytes of text that change with every update, so they are copied
like the branding assets instead of being part of a patch.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from _paths import ROOT_DIR, get_active_build_dir

FILTERS_DIR = ROOT_DIR / "filters"
FILES = ("easylist.txt", "easyprivacy.txt", "LICENSE", "README.chromium")


def apply_filter_overlay(source_tree: Path) -> None:
    if not source_tree.exists():
        raise FileNotFoundError(f"Chromium source tree does not exist: {source_tree}")

    target = source_tree / "third_party" / "easylist"
    target.mkdir(exist_ok=True)
    for name in FILES:
        shutil.copyfile(FILTERS_DIR / name, target / name)
    print(f"[oxygen-filters] Copied the filter lists to {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--src",
        type=Path,
        default=get_active_build_dir() / "src",
        help="Path to Chromium source tree",
    )
    args = parser.parse_args()
    apply_filter_overlay(args.src)
    return 0


if __name__ == "__main__":
    sys.exit(main())
