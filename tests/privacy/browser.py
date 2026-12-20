# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Starts and stops Oxygen with throwaway profiles for the privacy tests."""

from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import subprocess
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

DEFAULT_BROWSER = Path(r"O:\src\out\Default\oxygen.exe")

# The four switches of the Oxygen menu (chrome/browser/oxygen/privacy).
PROTECTIONS = (
    "ad_blocking",
    "tracker_blocking",
    "fingerprinting_protection",
    "tracking_parameter_stripping",
)
ALL_ON = {name: True for name in PROTECTIONS}
ALL_OFF = {name: False for name in PROTECTIONS}


# Values of oxygen.privacy.fingerprinting.identity_lifetime: IdentityLifetime in
# chrome/browser/oxygen/privacy/oxygen_privacy_prefs.h.
UNTIL_RESET, PER_SESSION = 0, 1

# Values of oxygen.privacy.fingerprinting.level: FingerprintingLevel in the same
# file.
STANDARD, STRONG = 0, 1

# Noise is off by default. The checks of the noise need it.
NOISE = {"canvas": True, "audio": True}


def write_profile(user_data_dir: Path, switches: dict[str, bool] | None,
                  exempt_sites: Iterable[str] = (),
                  settings: dict[str, Any] | None = None,
                  notification_sites: Iterable[str] = (),
                  languages: Iterable[str] = (),
                  disabled_atoms: Iterable[str] = ()) -> None:
    """Creates a profile that has finished onboarding.

    `switches` None leaves every Oxygen setting at its default, as in a new profile.
    `settings` go below oxygen.privacy, next to the switches; nested dictionaries
    stand for dotted names. `notification_sites` may show notifications. `languages`
    are those that the user prefers pages to be in. `disabled_atoms` are Oxygen Atoms
    that the user switched off.
    """
    default = user_data_dir / "Default"
    default.mkdir(parents=True)
    prefs: dict[str, Any] = {}
    if switches is not None:
        prefs["oxygen"] = {"privacy": {**switches, **(settings or {}),
                                       "exempt_sites": list(exempt_sites)}}
    if disabled_atoms := list(disabled_atoms):
        prefs.setdefault("oxygen", {})["atoms"] = {"disabled": disabled_atoms}
    if languages := ",".join(languages):
        prefs["intl"] = {"selected_languages": languages, "accept_languages": languages}
    if notification_sites:
        prefs["profile"] = {"content_settings": {"exceptions": {"notifications": {
            f"https://{site}:443,*": {"setting": 1} for site in notification_sites}}}}
    (default / "Preferences").write_text(json.dumps(prefs), encoding="utf-8")
    (default / "oxygen_onboarding.json").write_text(
        json.dumps({"completed": True}), encoding="utf-8")


def read_history(user_data_dir: Path) -> dict[str, int]:
    """How often each URL was visited, from the History database of a closed browser."""
    database = user_data_dir / "Default" / "History"
    if not database.exists():
        return {}
    with contextlib.closing(sqlite3.connect(f"{database.as_uri()}?mode=ro",
                                            uri=True)) as connection:
        return dict(connection.execute("SELECT url, visit_count FROM urls"))


def remove_profile(user_data_dir: Path) -> None:
    """Deletes a profile. Windows frees a killed process's files a little late."""
    for _ in range(20):
        shutil.rmtree(user_data_dir, ignore_errors=True)
        if not user_data_dir.exists():
            return
        time.sleep(0.25)


class Browser:
    """One running browser. Closing it never touches any other browser window."""

    def __init__(self, executable: Path, user_data_dir: Path,
                 urls: Sequence[str], flags: Sequence[str] = ()) -> None:
        self._process = subprocess.Popen(
            [str(executable), f"--user-data-dir={user_data_dir}",
             "--no-first-run", "--no-default-browser-check", *flags, *urls],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)

    @property
    def process_id(self) -> int:
        return self._process.pid

    def is_running(self) -> bool:
        return self._process.poll() is None

    def has_exited_within(self, seconds: float) -> bool:
        try:
            self._process.wait(timeout=seconds)
            return True
        except subprocess.TimeoutExpired:
            return False

    def kill(self) -> None:
        if self.is_running():
            self._taskkill("/F", "/T")
        self._process.wait(timeout=30)

    def close(self) -> None:
        """Closes the windows like a user would, so that the profile is saved."""
        if self.is_running():
            self._taskkill()
        try:
            self._process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.kill()

    def _taskkill(self, *options: str) -> None:
        subprocess.run(["taskkill", *options, "/PID", str(self._process.pid)],
                       capture_output=True, check=False)
