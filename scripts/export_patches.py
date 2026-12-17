#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Patch Exporter

Regenerates Oxygen's branding, UI, importer, and privacy-menu patches from the edited
source tree (`<build>/src`), diffing each file against its pristine copy in
`<build>/tmp/orig_backup` (the file as it is after the ungoogled-chromium
patches, before any Oxygen patch).

Before editing an upstream file for the first time, copy it into orig_backup
at the same relative path, and add it to the right list below. Files that a
patch creates have no backup and are exported as new files.

The UI string edits in the branding patch came from a one-off pass that
replaced user-visible "Chrome"/"Chromium" with "Oxygen"; new edits to those
files are picked up like any other.
"""

from __future__ import annotations

import difflib
import sys
from pathlib import Path

from _paths import ROOT_DIR, get_active_build_dir

BUILD_DIR = get_active_build_dir()
SRC = BUILD_DIR / "src"
ORIG = BUILD_DIR / "tmp" / "orig_backup"
PATCHES = ROOT_DIR / "patches"

# toolbar_view.cc is edited by two patches: these lines insert the Oxygen
# button and belong to the privacy menu; the rest of the file's changes are
# the theme's.
TOOLBAR_VIEW = "chrome/browser/ui/views/toolbar/toolbar_view.cc"
MENU_LINES = (
    '#include "chrome/browser/ui/views/toolbar/oxygen_button.h"\n',
    "    oxygen_button_ = AddChildView(std::make_unique<OxygenButton>(browser_));\n",
)

BRANDING = [
    # Install mode: product name, user data directory, app and ProgIDs.
    "chrome/install_static/chromium_install_modes.h",
    # The browser executable is oxygen.exe.
    "chrome/BUILD.gn",
    "chrome/app/chrome_exe.ver",
    "chrome/common/chrome_constants.cc",
    "chrome/installer/util/util_constants.h",
    "chrome/chrome_proxy/chrome_proxy_main_win.cc",
    "chrome/installer/launcher_support/chrome_launcher_support.cc",
    "chrome/installer/mini_installer/BUILD.gn",
    "chrome/installer/mini_installer/chrome.release",
    "chrome/installer/setup/setup_constants.cc",
    "chrome/tools/build/win/FILES.cfg",
    # chrome:// pages are shown, and can be typed, as oxygen://.
    "chrome/browser/chrome_content_browser_client.cc",
    "chrome/common/chrome_content_client.cc",
    "chrome/browser/autocomplete/chrome_autocomplete_scheme_classifier.cc",
    "components/omnibox/browser/location_bar_model_impl.cc",
    # UI strings: Chrome and Chromium are called Oxygen.
    "chrome/app/access_code_cast_strings.grdp",
    "chrome/app/actor_strings.grdp",
    "chrome/app/app_management_strings.grdp",
    "chrome/app/certificate_manager.grdp",
    "chrome/app/chromeos_strings.grdp",
    "chrome/app/chromium_strings.grd",
    "chrome/app/extensions_strings.grdp",
    "chrome/app/generated_resources.grd",
    "chrome/app/glic_strings.grdp",
    "chrome/app/media_router_strings.grdp",
    "chrome/app/os_settings_strings.grdp",
    "chrome/app/password_manager_ui_strings.grdp",
    "chrome/app/profiles_strings.grdp",
    "chrome/app/settings_chromium_strings.grdp",
    "chrome/app/settings_strings.grdp",
    "chrome/app/shared_settings_strings.grdp",
    "chrome/app/skills_strings.grdp",
    "chrome/app/support_tool_strings.grdp",
    "components/autofill_payments_strings.grdp",
    "components/autofill_strings.grdp",
    "components/browsing_data_strings.grdp",
    "components/collaboration_strings.grdp",
    "components/commerce_strings.grdp",
    "components/components_chromium_strings.grd",
    "components/contextual_cueing_strings.grdp",
    "components/contextual_tasks_strings.grdp",
    "components/enterprise_strings.grdp",
    "components/error_page_strings.grdp",
    "components/facilitated_payments_strings.grdp",
    "components/heavy_ad_intervention_strings.grdp",
    "components/history_strings.grdp",
    "components/management_strings.grdp",
    "components/new_or_sad_tab_strings.grdp",
    "components/omnibox_pedal_ui_strings.grdp",
    "components/omnibox_strings.grdp",
    "components/page_info_strings.grdp",
    "components/password_manager_strings.grdp",
    "components/payments_strings.grdp",
    "components/permissions_strings.grdp",
    "components/personal_context_strings.grdp",
    "components/policy_strings.grdp",
    "components/privacy_sandbox_strings.grd",
    "components/reset_password_strings.grdp",
    "components/search_engine_choice_strings.grdp",
    "components/security_interstitials_strings.grdp",
    "components/send_tab_to_self_strings.grdp",
    "components/smart_tab_sharing.grdp",
    "components/ssl_errors_strings.grdp",
    "extensions/strings/extensions_chromium_strings.grdp",
    "extensions/strings/extensions_strings.grd",
]

THEME = [
    "ui/color/sys_color_mixer.cc",
    "chrome/browser/ui/color/material_chrome_color_mixer.cc",
    "chrome/browser/ui/color/material_tab_strip_color_mixer.cc",
    "chrome/browser/ui/color/material_new_tab_page_color_mixer.cc",
    "chrome/browser/ui/color/win/native_chrome_color_mixer_win.cc",
    "ui/views/layout/layout_provider.cc",
    "chrome/browser/ui/layout_constants.cc",
    "chrome/browser/ui/tabs/tab_style.cc",
    "chrome/browser/ui/views/tabs/common/horizontal_tab_style_views.cc",
    "chrome/browser/ui/views/tabs/tab_strip_control_button.cc",
    "chrome/browser/ui/views/location_bar/location_bar_view.cc",
    "chrome/browser/ui/views/omnibox/omnibox_result_view.cc",
    "ui/webui/resources/cr_components/searchbox/searchbox_match.css",
    "chrome/browser/ui/views/toolbar/toolbar_button.cc",
    TOOLBAR_VIEW,
    "chrome/browser/history/top_sites_factory.cc",
    "chrome/browser/ui/bookmarks/bookmark_bar_controller.cc",
    "chrome/browser/ui/pdf/infobar/pdf_infobar_controller.cc",
    "chrome/browser/search/search.cc",
    "chrome/browser/resources/new_tab_page_incognito_guest/incognito_and_guest_tab.css",
    "chrome/browser/resources/new_tab_page_third_party/BUILD.gn",
    "chrome/browser/resources/new_tab_page_third_party/new_tab_page_third_party.html",
    "chrome/browser/resources/new_tab_page_third_party/new_tab_page_third_party.ts",
    "chrome/browser/ui/webui/new_tab_page_third_party/BUILD.gn",
    "chrome/browser/ui/webui/new_tab_page_third_party/new_tab_page_third_party.mojom",
    "chrome/browser/ui/webui/new_tab_page_third_party/new_tab_page_third_party_handler.h",
    "chrome/browser/ui/webui/new_tab_page_third_party/new_tab_page_third_party_handler.cc",
    "chrome/browser/ui/webui/new_tab_page_third_party/new_tab_page_third_party_ui.cc",
]

IMPORTER = [
    "components/user_data_importer/common/importer_type.h",
    "chrome/common/importer/profile_import_process_param_traits_macros.h",
    "chrome/browser/importer/importer_uma.cc",
    "chrome/browser/importer/importer_list.cc",
    "chrome/utility/BUILD.gn",
    "chrome/utility/importer/importer_creator.cc",
    "chrome/utility/importer/chromium_profile_importer.h",
    "chrome/utility/importer/chromium_profile_importer.cc",
]

MENU = [
    "chrome/browser/oxygen/privacy/BUILD.gn",
    "chrome/browser/oxygen/privacy/oxygen_privacy_prefs.h",
    "chrome/browser/oxygen/privacy/oxygen_privacy_prefs.cc",
    "chrome/browser/prefs/BUILD.gn",
    "chrome/browser/prefs/browser_prefs.cc",
    "chrome/app/theme/theme_resources.grd",
    "chrome/browser/ui/views/toolbar/BUILD.gn",
    "chrome/browser/ui/views/toolbar/toolbar_view.h",
    TOOLBAR_VIEW,
    "chrome/browser/ui/views/toolbar/oxygen_button.h",
    "chrome/browser/ui/views/toolbar/oxygen_button.cc",
    "chrome/browser/ui/webui/oxygen_menu/BUILD.gn",
    "chrome/browser/ui/webui/oxygen_menu/oxygen_menu.mojom",
    "chrome/browser/ui/webui/oxygen_menu/oxygen_menu_ui.h",
    "chrome/browser/ui/webui/oxygen_menu/oxygen_menu_ui.cc",
    "chrome/browser/ui/webui/oxygen_menu/oxygen_menu_page_handler.h",
    "chrome/browser/ui/webui/oxygen_menu/oxygen_menu_page_handler.cc",
    "chrome/browser/resources/oxygen_menu/BUILD.gn",
    "chrome/browser/resources/oxygen_menu/oxygen_menu.html",
    "chrome/browser/resources/oxygen_menu/oxygen_menu.ts",
    "chrome/browser/resources/BUILD.gn",
    "chrome/browser/ui/webui/BUILD.gn",
    "chrome/browser/ui/webui/chrome_web_ui_configs.cc",
    "chrome/browser/BUILD.gn",
    "chrome/browser/chrome_browser_interface_binders_webui_parts_desktop.cc",
    "chrome/chrome_paks.gni",
    "tools/gritsettings/resource_ids.spec",
    "tools/metrics/histograms/metadata/page/histograms.xml",
]


def read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return text.splitlines(keepends=True)


def without_menu_lines(lines: list[str]) -> list[str]:
    stripped = [line for line in lines if line not in MENU_LINES]
    if len(lines) - len(stripped) != len(MENU_LINES):
        raise SystemExit(f"Expected the Oxygen button lines in {TOOLBAR_VIEW}")
    return stripped


def unified_diff(rel: str, before: list[str], after: list[str],
                 is_new: bool) -> str:
    if before == after:
        raise SystemExit(f"No changes in {rel}; drop it from its patch list.")
    text = "".join(
        difflib.unified_diff(before, after,
                             fromfile="/dev/null" if is_new else f"a/{rel}",
                             tofile=f"b/{rel}"))
    return text if text.endswith("\n") else text + "\n"


def export(name: str, files: list[str], layer: str) -> None:
    chunks = []
    for rel in files:
        current = read_lines(SRC / rel)
        original_path = ORIG / rel
        if rel == TOOLBAR_VIEW:
            base = without_menu_lines(current)
            if layer == "menu":
                chunks.append(unified_diff(rel, base, current, False))
            else:
                chunks.append(
                    unified_diff(rel, read_lines(original_path), base, False))
            continue
        chunks.append(
            unified_diff(rel, read_lines(original_path), current,
                         not original_path.exists()))
    (PATCHES / name).write_text("".join(chunks), encoding="utf-8", newline="\n")
    print(f"[oxygen-patches] Wrote {name} ({len(files)} files)")


def main() -> int:
    if not ORIG.exists():
        raise SystemExit(f"Missing pristine copies: {ORIG}")
    export("branding/oxygen-product-branding.patch", BRANDING, "branding")
    export("ui/oxygen-apple-minimal-theme.patch", THEME, "theme")
    export("features/oxygen-browser-importer.patch", IMPORTER, "importer")
    export("features/oxygen-privacy-menu.patch", MENU, "menu")
    return 0


if __name__ == "__main__":
    sys.exit(main())
