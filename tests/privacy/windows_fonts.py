# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Which fonts on this PC would help to recognise it: those that the browser does not
count as Windows fonts."""

from __future__ import annotations

import functools
import re
import winreg

from browser import DEFAULT_BROWSER

FONTS_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"

# The fonts that pages may see with fingerprinting protection on. Read from the
# browser's source, so that the tests and the browser cannot disagree.
BROWSER_LIST = (DEFAULT_BROWSER.parents[2] / "third_party/blink/renderer/platform"
                / "fingerprinting_protection/windows_fonts.cc")

# What the browser's list has for fonts that come with every Windows PC, instead of
# the script of the languages that Windows installs them for.
ALWAYS = "COMMON"

# Present on every Windows PC, so a page must always be able to use them.
BASIC_FONTS = ("Arial", "Courier New", "Georgia", "Segoe UI", "Tahoma",
               "Times New Roman", "Verdana")

# Ends of full font names that are not part of the family's name.
STYLE = re.compile(r" (Regular|Bold|Italic|Oblique|Variable|Black|Demibold|ExtraLight"
                   r"|Light|Medium|Semibold|Semilight)$", re.IGNORECASE)


@functools.cache
def browser_families() -> dict[str, str]:
    """The script of each family that comes with Windows, or ALWAYS."""
    source = BROWSER_LIST.read_text(encoding="utf-8")
    return dict(re.findall(r'\{"([^"]+)", USCRIPT_(\w+)\}', source))


def family_names(full_name: str) -> list[str]:
    """The full name, and what is left of it without one style word after another."""
    names = [full_name]
    while (shorter := STYLE.sub("", names[-1])) != names[-1]:
        names.append(shorter)
    return names


@functools.cache
def installed_fonts() -> dict[str, str | None]:
    """The full and family names of the installed fonts, each with its script in the
    browser's list, or None if the font did not come with Windows."""
    fonts = {}
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            key = winreg.OpenKey(root, FONTS_KEY)
        except FileNotFoundError:
            continue
        with key:
            for index in range(winreg.QueryInfoKey(key)[1]):
                # Such as "MS Mincho & MS PMincho (TrueType)". Entries without a
                # type are bitmap fonts, which browsers cannot use.
                entry = re.match(r"(.+) \((True|Open)Type\)",
                                 winreg.EnumValue(key, index)[0])
                for name in entry[1].split(" & ") if entry else ():
                    names = family_names(name)
                    script = next((browser_families()[n.lower()] for n in names
                                   if n.lower() in browser_families()), None)
                    fonts.update(dict.fromkeys(names, script))
    return dict(sorted(fonts.items()))


def telltale_fonts() -> tuple[str, ...]:
    """Installed fonts that pages must not see."""
    return tuple(font for font, script in installed_fonts().items() if script is None)


def optional_fonts() -> dict[str, str]:
    """Installed families that Windows has only for some languages, and their script."""
    return {font: script for font, script in installed_fonts().items()
            if script not in (None, ALWAYS) and font.lower() in browser_families()}


def always_installed_fonts() -> tuple[str, ...]:
    return tuple(font for font, script in installed_fonts().items()
                 if script == ALWAYS and font.lower() in browser_families())
