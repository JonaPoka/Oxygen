#!/usr/bin/env python3
# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""End-to-end tests for Oxygen's privacy protections. See README.md.

Each run starts Oxygen headless with a fresh profile whose privacy switches are
set through its Preferences file, sends every hostname to its own local server,
and opens test pages. The checks then look at what reached the server and what
the pages reported. Nothing leaves the machine.

Results:
  PASS  the behaviour is right
  FAIL  it is wrong, or the test itself did not work
  SKIP  it could not be tested here; the reason is given. Never counts as a pass.
A failure that starts with "broken test" says nothing about the browser: a page never
finished, for example.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import blocking_checks  # noqa: E402, F401  Importing registers the checks.
import fingerprinting_checks  # noqa: E402, F401
import identity_checks  # noqa: E402, F401
import language_checks  # noqa: E402, F401
import atom_checks  # noqa: E402, F401
import level_checks  # noqa: E402, F401
import link_checks  # noqa: E402, F401
from browser import (ALL_OFF, DEFAULT_BROWSER, Browser,  # noqa: E402
                     read_history, remove_profile, write_profile)
from checks import (CHECKS, RUNS, Broken, Check, Failed,  # noqa: E402
                    PassesAnyway, Restart, Run, Skipped)
from leak_server import (Certificate, LeakServer, Log,  # noqa: E402
                         make_certificate)
from windows_fonts import (BASIC_FONTS, always_installed_fonts,  # noqa: E402
                           optional_fonts, telltale_fonts)

PAGE_TIMEOUT = 60


def execute(browser_path: Path, certificate: Certificate, run: Run,
            switches: dict[str, bool] | None) -> dict[str, Log]:
    """Returns the log of each browser session of the run, by name: "" for the
    first one, and then the names of the restarts."""
    server = LeakServer(certificate, {
        "fonts.json": [*BASIC_FONTS, *telltale_fonts()],
        "language_fonts.json": {"always": always_installed_fonts(),
                                "optional": [*optional_fonts()]},
        "tabs.json": run.urls,
    })
    sessions = (Restart(""), *run.restarts)
    # Headless mode takes a single URL, so a page opens the others. It also closes
    # them, so that the browser quits normally and saves what the pages stored.
    must_save = len(sessions) > 1 or run.reads_history
    start_url = ("https://tabs.example/" if len(run.urls) > 1 or must_save
                 else run.urls[0])
    profile = Path(tempfile.mkdtemp(prefix="oxygen-privacy-test-"))
    logs = {}
    try:
        write_profile(profile, switches, run.exempt_sites, run.settings,
                      run.notification_sites, run.languages, run.disabled_atoms)
        for session in sessions:
            server.clear()
            browser = Browser(browser_path, profile, [start_url], flags=(
                "--headless",
                f"--ignore-certificate-errors-spki-list={certificate.spki_hash}",
                "--disable-popup-blocking",
                *(f"--lang={language}" for language in run.languages[:1]),
                f"--host-resolver-rules=MAP * 127.0.0.1:{server.port}",
                *session.flags))
            try:
                logs[session.name] = server.wait_for_reports(
                    run.expected_pages(), PAGE_TIMEOUT, browser.is_running)
            finally:
                server.finish()
                if not (must_save and browser.has_exited_within(15)):
                    browser.kill()
        if run.reads_history:
            logs[sessions[-1].name].history = read_history(profile)
        return logs
    finally:
        server.shutdown()
        server.server_close()
        remove_profile(profile)


def collect_logs(check: Check,
                 sessions: dict[str, Future[dict[str, Log]]]) -> list[Log]:
    logs = []
    for name in check.runs:
        run_name, _, session = name.partition("/")
        try:
            log = sessions[run_name].result()[session]
        except Exception as error:
            raise Broken(f"run {name} crashed: {error!r}") from error
        if unfinished := RUNS[run_name].expected_pages() - log.reports.keys():
            raise Broken(f"never finished in run {name}: "
                         f"{', '.join(sorted(unfinished))}")
        logs.append(log)
    return logs


@dataclass(frozen=True)
class Result:
    outcome: str  # PASS, FAIL or SKIP.
    is_protection: bool
    reason: str = ""
    is_broken: bool = False


def evaluate(check: Check, sessions: dict[str, Future[dict[str, Log]]]) -> Result:
    try:
        check.function(*collect_logs(check, sessions))
    except PassesAnyway as reason:
        return Result("PASS", False, str(reason))
    except Skipped as reason:
        return Result("SKIP", check.is_protection, str(reason))
    except Broken as problem:
        return Result("FAIL", check.is_protection, f"broken test: {problem}", True)
    except Failed as failure:
        return Result("FAIL", check.is_protection, str(failure))
    except Exception as error:  # One bad log must not end the other checks.
        return Result("FAIL", check.is_protection, f"broken test: {error!r}", True)
    return Result("PASS", check.is_protection)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browser", type=Path, default=DEFAULT_BROWSER)
    parser.add_argument("--only", nargs="+", metavar="PATTERN", default=["*"],
                        help="run only matching checks, e.g. 'links/*'")
    parser.add_argument("--jobs", type=int, default=2,
                        help="browsers to run at the same time (default: 2)")
    parser.add_argument("--self-test", action="store_true",
                        help="switch every protection off and require all "
                        "protection checks to fail, which proves that they can")
    args = parser.parse_args()
    if not args.browser.is_file():
        parser.error(f"there is no browser at {args.browser}")

    checks = [check for check in CHECKS
              if any(fnmatch(check.name, pattern) for pattern in args.only)]
    if not checks:
        parser.error("no check matches --only")
    needed = {name.partition("/")[0] for check in checks for name in check.runs}

    started = time.monotonic()
    results: list[Result] = []
    with (tempfile.TemporaryDirectory(prefix="oxygen-certificate-") as directory,
          ThreadPoolExecutor(max_workers=args.jobs) as pool):
        certificate = make_certificate(Path(directory))
        sessions = {
            name: pool.submit(execute, args.browser, certificate, run,
                              ALL_OFF if args.self_test else run.switches)
            for name, run in RUNS.items() if name in needed}
        for check in checks:
            result = evaluate(check, sessions)
            results.append(result)
            kind = "protection" if result.is_protection else "control"
            print(f"{result.outcome}  {kind:<10}  {check.name}", flush=True)
            if result.reason:
                print(f"      {result.reason}", flush=True)

    counts = Counter((result.is_protection, result.outcome) for result in results)
    broken = sum(result.is_broken for result in results)
    print()
    for is_protection, kind in ((True, "Protection checks"), (False, "Controls")):
        print(f"{kind + ':':<19}" + ", ".join(
            f"{counts[is_protection, outcome]} {label}" for outcome, label in
            (("PASS", "passed"), ("FAIL", "failed"), ("SKIP", "skipped"))))
    if broken:
        print(f"{broken} of the failures are broken tests, which say nothing about the "
              "protections.")
    print(f"{len(needed)} browser runs in {time.monotonic() - started:.0f} s")

    if args.self_test:
        sound = not (counts[True, "PASS"] or counts[False, "FAIL"] or broken)
        print("Self-test passed: no protection check passed without its protection."
              if sound else "Self-test FAILED: see the passed protection checks, the "
              "failed controls and the broken tests above.")
        return 0 if sound else 1
    return 1 if counts[True, "FAIL"] or counts[False, "FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
