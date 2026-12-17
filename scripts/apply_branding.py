#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Binary Icon & BRANDING Overlay Applier

Copies Oxygen's `branding/BRANDING` metadata and multi-resolution Pure Ring
`.ico` / `.png` / `.svg` assets from `branding/icons/` into `build/src`'s
`chrome/app/theme/` directories, plus the New Tab Page emblem.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from _paths import ROOT_DIR, get_active_build_dir

BRANDING_DIR = ROOT_DIR / "branding"
ICONS_DIR = BRANDING_DIR / "icons"
# The Pure Ring cut out of the app icon, without its squircle background.
RING_DIR = ICONS_DIR / "ring"


def apply_branding_overlay(source_tree: Path) -> None:
    if not source_tree.exists():
        raise FileNotFoundError(f"Chromium source tree does not exist: {source_tree}")

    theme_root = source_tree / "chrome" / "app" / "theme"
    chromium_theme = theme_root / "chromium"
    if not chromium_theme.exists():
        raise FileNotFoundError(f"Expected Chromium theme directory missing: {chromium_theme}")

    # 1. Overlay BRANDING metadata
    branding_file = BRANDING_DIR / "BRANDING"
    if branding_file.exists():
        shutil.copy2(branding_file, chromium_theme / "BRANDING")

    # 2. Top-level product_logo_*.png / .svg
    for name in (
        "product_logo.svg",
        "product_logo_animation.svg",
        "product_logo_256.png",
        "product_logo_128.png",
        "product_logo_64.png",
        "product_logo_48.png",
        "product_logo_24.png",
        "product_logo_22_mono.png",
        "product_logo_16.png",
    ):
        src = ICONS_DIR / name
        if src.exists():
            shutil.copy2(src, chromium_theme / name)

    # 3. Windows .ico containers and Start Menu tiles
    win_src = ICONS_DIR / "win"
    win_dst = chromium_theme / "win"
    if win_src.exists() and win_dst.exists():
        for item in win_src.rglob("*"):
            if item.is_file():
                rel = item.relative_to(win_src)
                dst = win_dst / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dst)

    # 4. 100% and 200% DPI theme assets, plus the ring of the Oxygen toolbar
    #    button (theme_resources.grd, from the privacy-menu patch)
    for scale_dir in ("default_100_percent", "default_200_percent"):
        s_src = ICONS_DIR / scale_dir
        s_dst = theme_root / scale_dir / "chromium"
        if s_src.exists() and s_dst.exists():
            for item in s_src.iterdir():
                if item.is_file():
                    shutil.copy2(item, s_dst / item.name)
        ring_src = RING_DIR / scale_dir / "oxygen"
        ring_dst = theme_root / scale_dir / "oxygen"
        ring_dst.mkdir(parents=True, exist_ok=True)
        for item in ring_src.iterdir():
            shutil.copy2(item, ring_dst / item.name)

    # 5. chrome://version wordmark logos in components/resources
    comp_res_root = source_tree / "components" / "resources"
    for src_sub, dst_sub in (
        ("components_100_percent", "default_100_percent"),
        ("components_200_percent", "default_200_percent"),
    ):
        c_src = ICONS_DIR / src_sub
        c_dst = comp_res_root / dst_sub / "chromium"
        if c_src.exists() and c_dst.exists():
            for item in c_src.iterdir():
                if item.is_file():
                    shutil.copy2(item, c_dst / item.name)

    # 6. Ring logo of the New Tab Page and the Oxygen menu (listed in their
    #    BUILD.gn files by the UI and privacy-menu patches)
    resources_dir = source_tree / "chrome" / "browser" / "resources"
    for webui in ("new_tab_page_third_party", "oxygen_menu"):
        if (resources_dir / webui).exists():
            shutil.copy2(RING_DIR / "oxygen_ring_256.png",
                         resources_dir / webui / "oxygen_logo.png")

    # Logos of the search engines offered during onboarding
    ntp_dir = resources_dir / "new_tab_page_third_party"
    if ntp_dir.exists():
        for logo in (BRANDING_DIR / "search_engines").glob("engine_*.png"):
            shutil.copy2(logo, ntp_dir / logo.name)

    # 7. The logo WebUI page headers (History, Settings, ...) show in dark mode
    webui_images = source_tree / "ui" / "webui" / "resources" / "images"
    if webui_images.exists():
        shutil.copy2(RING_DIR / "oxygen_ring_webui.svg",
                     webui_images / "chrome_logo_dark.svg")

    print(f"[oxygen-branding] Overlaid Pure Ring icons and BRANDING onto {theme_root}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--src",
        type=Path,
        default=get_active_build_dir() / "src",
        help="Path to Chromium source tree",
    )
    args = parser.parse_args()
    apply_branding_overlay(args.src)
    return 0


if __name__ == "__main__":
    sys.exit(main())
