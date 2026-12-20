# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""New identity, and the settings of fingerprinting protection.

A new identity for a site deletes everything the site stored, and what third
parties stored while embedded in it, and gives the site a new fingerprint. Other
sites keep both. The tests trigger it with --oxygen-new-identity at startup.
"""

from __future__ import annotations

from browser import ALL_ON, NOISE, UNTIL_RESET
from checks import (RESTART, RUNS, Broken, Failed, Run, Skipped, control,
                    new_identity, protection)
from fingerprinting_checks import (BOTH_SITES, CONTEXTS, SITE_A, SITE_B, SURFACES,
                                   check_same_as_unprotected, expect_fonts_hidden,
                                   probe)
from leak_server import Log

STORAGE_PAGE = "/storage.html"
UNTIL_RESET_SETTING = {"fingerprinting": {
    **NOISE, "identity_lifetime": UNTIL_RESET}}
URLS = (*BOTH_SITES, *(f"https://{site}{STORAGE_PAGE}" for site in (SITE_A, SITE_B)))

# The surfaces that each switch below oxygen.privacy.fingerprinting covers.
SURFACE_SWITCHES = {
    "canvas": ("canvas", "webgl"),
    "audio": ("audio", "analyser-waveform", "analyser-spectrum"),
    "fonts": (),
}

RUNS.update({
    # A session, a plain restart, and a restart with a new identity for site A.
    "identity": Run(URLS, settings=UNTIL_RESET_SETTING, notification_sites=(SITE_A,),
                    restarts=(RESTART, new_identity("new-identity", SITE_A)),
                    reads_history=True),
    "identity-all": Run(URLS, settings=UNTIL_RESET_SETTING,
                        restarts=(new_identity("new-identity", "all"),)),
    "identity-unprotected": Run(URLS, {**ALL_ON, "fingerprinting_protection": False},
                                settings=UNTIL_RESET_SETTING,
                                restarts=(new_identity("new-identity", SITE_A),)),
    "fingerprint-new-profile": Run(BOTH_SITES, None),
    **{f"fingerprint-{switch}-off": Run(BOTH_SITES, settings={
        "fingerprinting": {**NOISE, switch: False}}) for switch in SURFACE_SWITCHES},
})


# Storage -------------------------------------------------------------------------

def storage(log: Log, site: str) -> dict[str, bool]:
    """What sites/_default/storage.js found of what was stored in the last session,
    for the site and for a third party embedded in it."""
    report = log.reports[site + STORAGE_PAGE]
    for result in (report, report.get("embedded", {})):
        if "error" in result:
            raise Broken(f"the storage page failed on {site}: {result['error']}")
    found = {f"{site}: {kind}": was_found for kind, was_found in report["found"].items()}
    found |= {f"third party under {site}: {kind}": was_found
              for kind, was_found in report["embedded"].items()}
    # A cached script that is asked for again was no longer in the HTTP cache.
    asked_for = {(r.host, r.path.partition("under=")[2]) for r in log.requests
                 if r.path.startswith("/cached/")}
    found[f"{site}: HTTP cache"] = (site, "top") not in asked_for
    found[f"third party under {site}: HTTP cache"] = ("embed.example",
                                                      site) not in asked_for
    return found


def expect_storage_persists(restarted: Log) -> None:
    """Without this, data that is missing after a new identity proves nothing."""
    for site in (SITE_A, SITE_B):
        if lost := [kind for kind, kept in storage(restarted, site).items() if not kept]:
            raise Broken(f"lost in a plain restart already: {', '.join(lost)}")


def expect_cleared(log: Log, *sites: str) -> None:
    for site in sites:
        if kept := [kind for kind, was_kept in storage(log, site).items() if was_kept]:
            raise Failed(f"still there after a new identity: {', '.join(kept)}")


def expect_kept(log: Log, *sites: str, ignored: str = "") -> None:
    for site in sites:
        if lost := [kind for kind, kept in storage(log, site).items()
                    if not kept and not (ignored and kind.endswith(ignored))]:
            raise Failed(f"lost: {', '.join(lost)}")


@control("identity/storage-survives-a-restart", "identity/restarted")
def storage_survives_a_restart(restarted: Log) -> None:
    expect_kept(restarted, SITE_A, SITE_B)


@protection("identity/new-identity-clears-the-site",
            "identity/restarted", "identity/new-identity")
def site_data_is_cleared(restarted: Log, renewed: Log) -> None:
    expect_storage_persists(restarted)
    expect_cleared(renewed, SITE_A)


@control("identity/other-sites-keep-their-data",
         "identity/restarted", "identity/new-identity")
def other_sites_keep_their_data(restarted: Log, renewed: Log) -> None:
    expect_storage_persists(restarted)
    # The browser cannot tell which site embedded a cached response, so it empties
    # the whole HTTP cache. That costs other sites nothing but a download.
    expect_kept(renewed, SITE_B, ignored="HTTP cache")


@protection("identity/new-identity-for-all-clears-every-site",
            "identity/restarted", "identity-all/new-identity")
def all_site_data_is_cleared(restarted: Log, renewed: Log) -> None:
    expect_storage_persists(restarted)
    expect_cleared(renewed, SITE_A, SITE_B)


@control("identity/history-and-permissions-survive",
         "identity", "identity/new-identity")
def history_and_permissions_survive(first: Log, renewed: Log) -> None:
    page = SITE_A + STORAGE_PAGE
    if first.reports[page]["notifications"] != "granted":
        raise Broken("the notification permission written into the profile was "
                     "not taken up")
    if renewed.reports[page]["notifications"] != "granted":
        raise Failed("the site lost its notification permission")
    visits = renewed.history.get(f"https://{page}")
    if visits is None:
        raise Broken("the history has no visits at all" if not renewed.history
                     else "the history lacks the visits of the site")
    if visits != 3:  # One in each session.
        raise Failed(f"the history has {visits} visit(s) of {page} instead of 3")


@control("identity/data-is-kept-without-protection",
         "identity/restarted", "identity-unprotected/new-identity")
def unprotected_data_is_kept(restarted: Log, renewed: Log) -> None:
    expect_storage_persists(restarted)
    expect_kept(renewed, SITE_A, SITE_B)


@control("identity/fingerprint-stays-real-without-protection",
         "fingerprint-off", "identity-unprotected/new-identity")
def unprotected_fingerprint_stays_real(off: Log, renewed: Log) -> None:
    for site in (SITE_A, SITE_B):
        if changed := differences(hashes(off, site), hashes(renewed, site)):
            raise Failed(f"different from an unprotected browser on {site}: "
                         f"{', '.join(changed)}")


# Fingerprints ----------------------------------------------------------------------

def hashes(log: Log, site: str, surfaces: tuple[str, ...] = tuple(SURFACES)
           ) -> dict[str, str]:
    """The hash of each surface in each context, without WebGL where it is missing."""
    result = {}
    for surface in surfaces:
        read, contexts = SURFACES[surface]
        for context in contexts:
            try:
                result[f"{surface} ({context})"] = read(log, site, context)
            except Skipped:
                pass
    return result


def differences(first: dict[str, str], second: dict[str, str]) -> list[str]:
    return [name for name in first if first[name] != second[name]]


def same(first: dict[str, str], second: dict[str, str]) -> list[str]:
    return [name for name in first if first[name] == second[name]]


@protection("identity/fingerprint-lasts-until-reset",
            "fingerprint-off", "identity", "identity/restarted")
def fingerprint_survives_a_restart(off: Log, first: Log, restarted: Log) -> None:
    for site in (SITE_A, SITE_B):
        if unprotected := same(hashes(off, site), hashes(first, site)):
            raise Failed(f"not protected on {site}: {', '.join(unprotected)}")
        if changed := differences(hashes(first, site), hashes(restarted, site)):
            raise Failed(f"changed in a plain restart on {site}: {', '.join(changed)}")


@protection("identity/new-identity-changes-the-site-fingerprint",
            "identity/restarted", "identity/new-identity")
def site_fingerprint_changes(restarted: Log, renewed: Log) -> None:
    if unchanged := same(hashes(restarted, SITE_A), hashes(renewed, SITE_A)):
        raise Failed(f"unchanged on {SITE_A}: {', '.join(unchanged)}")


@control("identity/other-sites-keep-their-fingerprint",
         "identity/restarted", "identity/new-identity")
def other_fingerprints_stay(restarted: Log, renewed: Log) -> None:
    if changed := differences(hashes(restarted, SITE_B), hashes(renewed, SITE_B)):
        raise Failed(f"changed on {SITE_B}: {', '.join(changed)}")


@control("identity/fonts-stay-the-same", "identity/restarted", "identity/new-identity")
def fonts_stay(restarted: Log, renewed: Log) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            if probe(restarted, site, context)["fonts"] != probe(renewed, site,
                                                                 context)["fonts"]:
                raise Failed(f"other fonts after a new identity on {site} ({context})")


@protection("identity/new-identity-for-all-changes-every-fingerprint",
            "identity-all", "identity-all/new-identity")
def every_fingerprint_changes(first: Log, renewed: Log) -> None:
    for site in (SITE_A, SITE_B):
        if unchanged := same(hashes(first, site), hashes(renewed, site)):
            raise Failed(f"unchanged on {site}: {', '.join(unchanged)}")


# Settings ----------------------------------------------------------------------------

check_same_as_unprotected("new-profile-is-unprotected", "fingerprint-new-profile",
                          (SITE_A, SITE_B))


def check_surface_switch(switch: str, surfaces: tuple[str, ...]) -> None:
    run = f"fingerprint-{switch}-off"
    others = tuple(surface for surface in SURFACES if surface not in surfaces)

    @control(f"fingerprinting/{switch}-switch-off-leaves-it-real",
             "fingerprint-off", run)
    def switched_off_surface_is_real(off: Log, log: Log) -> None:
        for site in (SITE_A, SITE_B):
            if switch == "fonts":
                for context in CONTEXTS:
                    if probe(off, site, context)["fonts"] != probe(log, site,
                                                                   context)["fonts"]:
                        raise Failed(f"fonts are altered on {site} ({context})")
            elif altered := differences(hashes(off, site, surfaces),
                                        hashes(log, site, surfaces)):
                raise Failed(f"altered on {site}: {', '.join(altered)}")

    @protection(f"fingerprinting/{switch}-switch-off-keeps-the-rest-protected",
                "fingerprint-off", run)
    def other_surfaces_stay_protected(off: Log, log: Log) -> None:
        for site in (SITE_A, SITE_B):
            if unprotected := same(hashes(off, site, others), hashes(log, site, others)):
                raise Failed(f"not protected on {site}: {', '.join(unprotected)}")
        if switch != "fonts":
            expect_fonts_hidden(off, log)


for name, covered in SURFACE_SWITCHES.items():
    check_surface_switch(name, covered)
