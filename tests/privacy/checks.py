# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""How the privacy tests are described: browser runs, and checks on their logs.

A Run starts the browser once, opens its URLs and waits until every page
has reported. A check is a function that gets the log of each run it names and
raises Failed or Skipped, so many checks can share one browser start.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from browser import ALL_ON


class Failed(Exception):
    """The browser did something wrong."""


class Broken(Failed):
    """The check found out nothing, for example because a page never finished. The
    self-test does not take this for the failure it expects."""


class Skipped(Exception):
    """This cannot be tested here."""


class PassesAnyway(Exception):
    """The result is right, but on this PC an unprotected browser gives it too, so a
    protection check is only a control here."""


@dataclass(frozen=True)
class Restart:
    """Opening the URLs again after restarting the browser with the same profile.
    Its log is called "<run name>/<name>"."""
    name: str
    flags: tuple[str, ...] = ()


RESTART = Restart("restarted")


def new_identity(name: str, site: str) -> Restart:
    """A restart that gives `site` a new identity first. "all" means every site."""
    target = site if site == "all" else f"https://{site}/"
    return Restart(name, (f"--oxygen-new-identity={target}",))


@dataclass(frozen=True)
class Run:
    urls: tuple[str, ...]
    # None leaves every Oxygen setting at its default, as in a new profile.
    switches: dict[str, bool] | None = field(default_factory=lambda: dict(ALL_ON))
    exempt_sites: tuple[str, ...] = ()
    # More settings below oxygen.privacy; see browser.write_profile().
    settings: dict[str, Any] = field(default_factory=dict)
    # Sites that may show notifications.
    notification_sites: tuple[str, ...] = ()
    # The user's languages, if not those of this PC. The first is the browser's own.
    languages: tuple[str, ...] = ()
    # Oxygen Atoms that the user switched off.
    disabled_atoms: tuple[str, ...] = ()
    # The pages to wait for, as host and path, when they aren't simply `urls`.
    pages: tuple[str, ...] = ()
    restarts: tuple[Restart, ...] = ()
    # Read the profile's history after the last session, into its log.
    reads_history: bool = False

    def expected_pages(self) -> set[str]:
        return set(self.pages) or {
            parts.netloc + parts.path for parts in map(urlsplit, self.urls)}


@dataclass(frozen=True)
class Check:
    name: str
    runs: tuple[str, ...]
    function: Callable[..., None]
    # True if the check needs a protection to work, so it must fail on a browser
    # without protections. The others are controls: they guard against breaking
    # websites and must pass on any browser.
    is_protection: bool


RUNS: dict[str, Run] = {}
CHECKS: list[Check] = []


def protection(name: str, *runs: str):
    return _register(name, runs, is_protection=True)


def control(name: str, *runs: str):
    return _register(name, runs, is_protection=False)


def _register(name: str, runs: tuple[str, ...], is_protection: bool):
    def decorate(function: Callable[..., None]) -> Callable[..., None]:
        CHECKS.append(Check(name, runs, function, is_protection))
        return function
    return decorate


def expect_equal(actual: object, expected: object, what: str,
                 show_values: bool = True) -> None:
    if actual != expected:
        raise Failed(f"{what}: expected {expected!r}, got {actual!r}" if show_values
                     else f"{what} are different")
