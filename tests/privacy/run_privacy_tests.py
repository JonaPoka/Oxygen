#!/usr/bin/env python3
# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""End-to-end leak tests for Oxygen's privacy protections.

Each test starts Oxygen headless with a fresh profile whose privacy switches
are set through its Preferences file, sends every hostname to the local
leak_server, loads a test page, and then checks which requests reached the
server. A request in that log is a request that would have left the machine.

Usage:
  python tests/privacy/run_privacy_tests.py [--browser PATH] [--only NAME ...]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).parent))
from leak_server import LeakServer, Request, start_server  # noqa: E402

DEFAULT_BROWSER = Path(r"O:\src\out\Default\oxygen.exe")

AD_HOSTS = {
    "pagead2.googlesyndication.com",
    "securepubads.g.doubleclick.net",
    "ad.doubleclick.net",
}
TRACKER_HOSTS = {
    "www.google-analytics.com",
    "www.googletagmanager.com",
    "connect.facebook.net",
    "www.facebook.com",
}

ALL_ON = {
    "ad_blocking": True,
    "tracker_blocking": True,
    "fingerprinting_protection": True,
    "tracking_parameter_stripping": True,
}


@dataclass
class Result:
    requests: list[Request]
    dom: str

    def hosts(self) -> set[str]:
        return {r.host for r in self.requests}

    def paths_for(self, host: str) -> list[str]:
        return [r.path for r in self.requests if r.host == host]


@dataclass
class Test:
    name: str
    url: str
    check: Callable[[Result], list[str]]  # Returns failure messages.
    switches: dict[str, bool] = field(default_factory=lambda: dict(ALL_ON))
    exempt_sites: list[str] = field(default_factory=list)


def write_profile(profile: Path, test: Test) -> None:
    default = profile / "Default"
    default.mkdir(parents=True)
    prefs = {"oxygen": {"privacy": {**test.switches,
                                    "exempt_sites": test.exempt_sites}}}
    (default / "Preferences").write_text(json.dumps(prefs), encoding="utf-8")
    (default / "oxygen_onboarding.json").write_text(
        json.dumps({"completed": True}), encoding="utf-8")


def run_browser(browser: Path, server: LeakServer, test: Test) -> Result:
    profile = Path(tempfile.mkdtemp(prefix="oxygen-privacy-test-"))
    try:
        write_profile(profile, test)
        server.clear()
        proc = subprocess.run(
            [str(browser), "--headless", f"--user-data-dir={profile}",
             "--no-first-run", "--no-default-browser-check",
             f"--host-resolver-rules=MAP * 127.0.0.1:{server.port}",
             "--ignore-certificate-errors",
             "--virtual-time-budget=15000", "--dump-dom", test.url],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120)
        time.sleep(0.5)  # Let in-flight requests reach the log.
        return Result(server.snapshot(), proc.stdout)
    finally:
        shutil.rmtree(profile, ignore_errors=True)


# Checks ----------------------------------------------------------------------

def page_loaded(result: Result) -> list[str]:
    failures = []
    if "news.example" not in result.hosts():
        failures.append("the test page itself was never requested")
    if "/app.js" not in result.paths_for("news.example"):
        failures.append("first-party /app.js was blocked (over-blocking)")
    return failures


def none_of(hosts: set[str], what: str) -> Callable[[Result], list[str]]:
    def check(result: Result) -> list[str]:
        leaked = sorted(hosts & result.hosts())
        return page_loaded(result) + (
            [f"{what} leaked to: {', '.join(leaked)}"] if leaked else [])
    return check


def all_of(hosts: set[str], what: str) -> Callable[[Result], list[str]]:
    def check(result: Result) -> list[str]:
        missing = sorted(hosts - result.hosts())
        return page_loaded(result) + (
            [f"{what} were blocked although switched off: {', '.join(missing)}"]
            if missing else [])
    return check


def both(*checks: Callable[[Result], list[str]]) -> Callable[[Result], list[str]]:
    def check(result: Result) -> list[str]:
        failures: list[str] = []
        for c in checks:
            failures += [f for f in c(result) if f not in failures]
        return failures
    return check


NEWS = "https://news.example/"

TESTS = [
    Test("ads-blocked", NEWS, none_of(AD_HOSTS, "ad requests")),
    Test("trackers-blocked", NEWS, none_of(TRACKER_HOSTS, "tracker requests")),
    Test("ads-switch-off", NEWS,
         both(all_of(AD_HOSTS, "ads"), none_of(TRACKER_HOSTS, "tracker requests")),
         switches={**ALL_ON, "ad_blocking": False}),
    Test("trackers-switch-off", NEWS,
         both(all_of(TRACKER_HOSTS, "trackers"), none_of(AD_HOSTS, "ad requests")),
         switches={**ALL_ON, "tracker_blocking": False}),
    Test("site-exempt", NEWS,
         both(all_of(AD_HOSTS, "ads"), all_of(TRACKER_HOSTS, "trackers")),
         exempt_sites=["news.example"]),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browser", type=Path, default=DEFAULT_BROWSER)
    parser.add_argument("--only", nargs="*", help="Run only these tests.")
    parser.add_argument("--verbose", action="store_true",
                        help="Print every request the server received.")
    args = parser.parse_args()

    server = start_server()
    failed = 0
    for test in TESTS:
        if args.only and test.name not in args.only:
            continue
        result = run_browser(args.browser, server, test)
        failures = test.check(result)
        failed += bool(failures)
        print(f"{'PASS' if not failures else 'FAIL'}  {test.name}")
        for failure in failures:
            print(f"      {failure}")
        if args.verbose:
            for request in result.requests:
                print(f"      > {request.method} {request.url}")
    print(f"\n{failed} failed" if failed else "\nall passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
