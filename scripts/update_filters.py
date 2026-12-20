#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Filter List Updater

Downloads the current EasyList and EasyPrivacy from easylist.to into `filters/`.
Each list is checked first, so a truncated download or an error page never
replaces a good copy. Run this before a release: the browser itself never
downloads lists.
"""

from __future__ import annotations

import re
import sys
import urllib.request

from _paths import ROOT_DIR

FILTERS_DIR = ROOT_DIR / "filters"
BASE_URL = "https://easylist.to/easylist/"
# File name -> title in the list's header.
LISTS = {"easylist.txt": "EasyList", "easyprivacy.txt": "EasyPrivacy"}

# Both lists have had more than 50,000 rules and 1 MB for years.
MIN_RULES = 40_000
MIN_BYTES = 1_000_000
MAX_BYTES = 20_000_000


def header_field(text: str, field: str) -> str | None:
    header = "\n".join(text.splitlines()[:30])
    match = re.search(rf"^! {field}: (.+)$", header, re.MULTILINE)
    return match.group(1).strip() if match else None


def count_rules(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip() and line[0] not in "![")


def find_problem(text: str, title: str) -> str | None:
    """Returns what is wrong with a downloaded list, or None if it looks right."""
    if not text.startswith("[Adblock Plus"):
        return "it does not start with an [Adblock Plus] line"
    if header_field(text, "Title") != title:
        return f"its title is {header_field(text, 'Title')!r}, not {title!r}"
    if not re.fullmatch(r"\d{12}", header_field(text, "Version") or ""):
        return "it has no version"
    if len(text) < MIN_BYTES:
        return f"it has only {len(text):,} characters"
    rules = count_rules(text)
    if rules < MIN_RULES:
        return f"it has only {rules:,} rules"
    return None


def download(name: str) -> str:
    # easylist.to answers Python's default User-Agent with 403 Forbidden.
    request = urllib.request.Request(
        BASE_URL + name, headers={"User-Agent": "filter-list-updater"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SystemExit(f"{name} is larger than {MAX_BYTES:,} bytes; not updating.")
    return data.decode("utf-8").replace("\r\n", "\n")


def main() -> int:
    downloaded = {}
    for name, title in LISTS.items():
        text = download(name)
        problem = find_problem(text, title)
        if problem:
            raise SystemExit(f"{name} was not updated: {problem}.")
        downloaded[name] = text

    for name, text in downloaded.items():
        path = FILTERS_DIR / name
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"[oxygen-filters] {name}: version {header_field(old, 'Version')} -> "
              f"{header_field(text, 'Version')}, {count_rules(old):,} -> "
              f"{count_rules(text):,} rules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
