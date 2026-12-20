# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Fingerprinting protection: what scripts learn from sites/_default/probe.js.

Protection means that a fingerprint is useless for recognising someone on another
site or after a restart. It must not mean that pages can tell that they are being
lied to, so most of the controls here look for contradictions.
"""

from __future__ import annotations

import base64
from array import array
from collections.abc import Callable, Iterator
from typing import Any

from browser import ALL_OFF, ALL_ON, NOISE, PER_SESSION
from checks import (RESTART, RUNS, Broken, Failed, Run, Skipped, control,
                    expect_equal, protection)
from leak_server import MEMORY_HEADERS, Log
from windows_fonts import BASIC_FONTS, telltale_fonts

SITE_A = "site-a.example"
SITE_B = "site-b.example"
BOTH_SITES = tuple(f"https://{site}/probe.html" for site in (SITE_A, SITE_B))

RUNS.update({
    "fingerprint-on": Run(BOTH_SITES, restarts=(RESTART,), settings={
        "fingerprinting": {**NOISE, "identity_lifetime": PER_SESSION}}),
    "fingerprint-off": Run(BOTH_SITES, ALL_OFF, restarts=(RESTART,)),
    "fingerprint-switch-off": Run(
        BOTH_SITES, {**ALL_ON, "fingerprinting_protection": False},
        settings={"fingerprinting": NOISE}),
    "fingerprint-exempt": Run(BOTH_SITES, settings={"fingerprinting": NOISE},
                              exempt_sites=(SITE_A,)),
})

# probe.html runs the probe in the page, in each kind of worker, and the same again in
# a third-party frame. Only pages have audio.
WORKERS = ("worker", "shared worker", "service worker")
FRAME_CONTEXTS = ("frame page", *(f"frame {worker}" for worker in WORKERS))
CONTEXTS = ("page", *WORKERS, *FRAME_CONTEXTS)
PAGES = ("page", "frame page")


def probe(log: Log, site: str, context: str = "page") -> dict[str, Any]:
    results = log.reports[f"{site}/probe.html"]
    result = results.get(context) or {"error": f"no result, only {', '.join(results)}"}
    if "error" in result:
        raise Broken(f"the probe failed on {site} ({context}): {result['error']}")
    return result


def webgl(log: Log, site: str, context: str = "page") -> dict[str, Any]:
    result = probe(log, site, context)["webgl"]
    if result is None:
        raise Skipped(f"WebGL is unavailable in this headless browser ({context})")
    return result


def everywhere(log: Log, contexts: tuple[str, ...] = CONTEXTS
               ) -> Iterator[tuple[str, dict[str, Any]]]:
    for site in (SITE_A, SITE_B):
        for context in contexts:
            yield f"{site} ({context})", probe(log, site, context)


# One hash for each thing a fingerprinting script would use, and where it can.
SURFACES = {
    "canvas": (lambda *where: probe(*where)["canvas"]["paths"]["getImageData"], CONTEXTS),
    "webgl": (lambda *where: webgl(*where)["paths"]["readPixels"], CONTEXTS),
    "audio": (lambda *where: probe(*where)["audio"]["paths"]["getChannelData"], PAGES),
    "analyser-waveform": (lambda *where: probe(*where)["audio"]["waveformHash"], PAGES),
    "analyser-spectrum": (lambda *where: probe(*where)["audio"]["spectrumHash"], PAGES),
}


def expect_different(first: str, second: str, where: str) -> None:
    if first == second:
        raise Failed(f"same hash {where}: {first}")


def check_surface(surface: str) -> None:
    read, contexts = SURFACES[surface]
    own_contexts = [c for c in contexts if c not in FRAME_CONTEXTS]
    frame_contexts = [c for c in contexts if c in FRAME_CONTEXTS]

    @protection(f"fingerprinting/{surface}-differs-between-sites", "fingerprint-on")
    def differs_between_sites(on: Log) -> None:
        for context in own_contexts:
            expect_different(read(on, SITE_A, context), read(on, SITE_B, context),
                             f"on two sites ({context})")

    @protection(f"fingerprinting/{surface}-differs-after-restart",
                "fingerprint-on", "fingerprint-on/restarted")
    def differs_after_restart(first: Log, second: Log) -> None:
        for site in (SITE_A, SITE_B):
            for context in contexts:
                expect_different(read(first, site, context), read(second, site, context),
                                 f"on {site} before and after a restart ({context})")

    @protection(f"fingerprinting/{surface}-in-frame-differs-by-top-level-site",
                "fingerprint-on")
    def frame_differs_by_top_level_site(on: Log) -> None:
        for context in frame_contexts:
            expect_different(read(on, SITE_A, context), read(on, SITE_B, context),
                             f"for one third party embedded in two sites ({context})")

    @protection(f"fingerprinting/{surface}-hides-the-real-value",
                "fingerprint-off", "fingerprint-on")
    def differs_from_unprotected(off: Log, on: Log) -> None:
        for site in (SITE_A, SITE_B):
            for context in contexts:
                expect_different(read(off, site, context), read(on, site, context),
                                 f"with and without protection on {site} ({context})")


for name in SURFACES:
    check_surface(name)


@protection("fingerprinting/exemption-covers-only-that-site",
            "fingerprint-off", "fingerprint-exempt")
def other_sites_stay_protected(off: Log, exempt: Log) -> None:
    read, _ = SURFACES["canvas"]
    expect_different(read(off, SITE_B), read(exempt, SITE_B),
                     f"on {SITE_B}, which is not exempt")


# Hardware values stay real unless the user asks for common ones.
def check_hardware_value(name: str) -> None:
    @control(f"fingerprinting/{name}-unchanged",
             "fingerprint-off", "fingerprint-on", "fingerprint-on/restarted")
    def value_is_real(off: Log, *on: Log) -> None:
        real = probe(off, SITE_A)[name]
        for log in on:
            for where, result in everywhere(log):
                expect_equal(result[name], real, f"{name} on {where}")


check_hardware_value("hardwareConcurrency")
check_hardware_value("deviceMemory")


@protection("fingerprinting/installed-fonts-hidden",
            "fingerprint-off", "fingerprint-on", "fingerprint-on/restarted")
def installed_fonts_are_hidden(off: Log, *on: Log) -> None:
    expect_fonts_hidden(off, *on)


def expect_fonts_hidden(off: Log, *on: Log) -> None:
    """No installed font that the browser does not count as a Windows font may be
    visible in the `on` logs. `off` is an unprotected browser's."""
    def visible(log: Log) -> dict[str, set[str]]:
        return {f"{where}, {way}": {*found} & {*telltale_fonts()}
                for where, result in everywhere(log)
                for way, found in result["fonts"].items()}

    without_protection = visible(off)
    if not any(without_protection.values()):
        raise Skipped("only fonts that come with Windows are installed here")
    if unseen := [where for where, found in without_protection.items() if not found]:
        raise Broken(f"the probe finds no installed font on {unseen[0]}")
    for log in on:
        for where, found in visible(log).items():
            if found:
                raise Failed(f"{len(found)} fonts that did not come with Windows are "
                             f"visible on {where}, such as {min(found)}")


# Controls: an unprotected browser passes all of these -----------------------------

@control("fingerprinting/unprotected-hashes-are-stable",
         "fingerprint-off", "fingerprint-off/restarted")
def unprotected_hashes_are_stable(*logs: Log) -> None:
    # If this fails, the checks above can pass without any protection.
    for surface, (read, contexts) in SURFACES.items():
        if surface == "webgl" and probe(logs[0], SITE_A)["webgl"] is None:
            continue
        hashes = {read(log, site, context) for log in logs
                  for site in (SITE_A, SITE_B) for context in contexts}
        if len(hashes) != 1:
            raise Failed(f"{surface} gave {len(hashes)} different hashes")


def check_same_as_unprotected(name: str, run: str, sites: tuple[str, ...]) -> None:
    @control(f"fingerprinting/{name}", "fingerprint-off", run)
    def same_as_unprotected(off: Log, log: Log) -> None:
        for site in sites:
            for context in CONTEXTS:
                expected, actual = probe(off, site, context), probe(log, site, context)
                for key in ("canvas", "webgl", "audio", "hardwareConcurrency",
                            "deviceMemory", "fonts"):
                    if actual[key] != expected[key]:
                        raise Failed(f"{key} is altered on {site} ({context})")


check_same_as_unprotected("switch-off-changes-nothing", "fingerprint-switch-off",
                          (SITE_A, SITE_B))
check_same_as_unprotected("exempt-site-changes-nothing", "fingerprint-exempt",
                          (SITE_A,))


@control("fingerprinting/canvas-repeated-reads-agree", "fingerprint-on")
def canvas_reads_are_stable(on: Log) -> None:
    for where, result in everywhere(on):
        canvas = result["canvas"]
        if {*canvas["repeated"]} != {canvas["paths"]["getImageData"]}:
            raise Failed(f"reading or drawing it again gave new pixels on {where}")


@control("fingerprinting/canvas-partial-reads-agree", "fingerprint-on")
def canvas_tiles_match_whole(on: Log) -> None:
    for where, result in everywhere(on):
        canvas = result["canvas"]
        if canvas["tiles"] != canvas["paths"]["getImageData"]:
            raise Failed(f"reading it in pieces gave other pixels on {where}")


@control("fingerprinting/canvas-read-paths-agree", "fingerprint-on")
def canvas_read_paths_agree(on: Log) -> None:
    for where, result in everywhere(on):
        paths = result["canvas"]["paths"]
        odd = [name for name, value in paths.items() if value != paths["getImageData"]]
        if odd:
            raise Failed(f"{', '.join(odd)} disagrees with getImageData on {where}")


@control("fingerprinting/webgl-reads-agree", "fingerprint-on")
def webgl_reads_agree(on: Log) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            result = webgl(on, site, context)
            if len({*result["repeated"]}) != 1:
                raise Failed(f"reading it again gave new pixels on {site} ({context})")
            if len({*result["paths"].values()}) != 1:
                raise Failed(f"readPixels and toBlob disagree on {site} ({context})")


@control("fingerprinting/audio-reads-agree", "fingerprint-on")
def audio_reads_agree(on: Log) -> None:
    for where, result in everywhere(on, PAGES):
        audio = result["audio"]
        hashes = {*audio["paths"].values(), *audio["repeated"]}
        if len(hashes) != 1:
            raise Failed(f"reads of the same sound differ on {where}")


@control("fingerprinting/page-and-workers-agree", "fingerprint-on")
def page_and_workers_agree(on: Log) -> None:
    for site in (SITE_A, SITE_B):
        for contexts in (("page", *WORKERS), FRAME_CONTEXTS):
            page = probe(on, site, contexts[0])
            for context in contexts[1:]:
                worker = probe(on, site, context)
                where = f"on {site} ({context})"
                for way in ("measureText", "local"):
                    expect_equal(worker["fonts"][way], page["fonts"][way],
                                 f"{way} fonts {where}")
                expect_equal(worker["canvas"]["pixels"], page["canvas"]["pixels"],
                             f"canvas pixels {where}", show_values=False)
                if page["webgl"] and worker["webgl"]:
                    expect_equal(worker["webgl"]["pixels"], page["webgl"]["pixels"],
                                 f"WebGL pixels {where}", show_values=False)


@control("fingerprinting/flat-canvases-are-exact", "fingerprint-on")
def flat_canvases_are_exact(on: Log) -> None:
    for where, result in everywhere(on):
        for fill, errors in result["canvas"]["flatErrors"].items():
            if errors:
                raise Failed(f"{errors} wrong bytes in a {fill} canvas on {where}")


@control("fingerprinting/flat-webgl-is-exact", "fingerprint-on")
def flat_webgl_is_exact(on: Log) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            if errors := webgl(on, site, context)["solidErrors"]:
                raise Failed(f"{errors} wrong bytes after a clear on {site} ({context})")


@control("fingerprinting/silence-stays-silent", "fingerprint-on")
def silence_stays_silent(on: Log) -> None:
    for where, result in everywhere(on, PAGES):
        if errors := result["audio"]["silentErrors"]:
            raise Failed(f"{errors} samples of silence are not zero on {where}")


def check_noise(name: str, contexts: tuple[str, ...], item: str, kind: str,
                largest_change: Callable[[Any, Any], float], limit: float) -> None:
    """Compares the values behind the hashes with an unprotected browser's. `kind` is
    their type code in the array module."""
    @control(f"fingerprinting/{name}-noise-is-tiny", "fingerprint-off", "fingerprint-on")
    def noise_is_tiny(off: Log, on: Log) -> None:
        def values(log: Log, site: str, context: str) -> array:
            surface = name.partition("-")[0]
            result = (webgl(log, site, context) if surface == "webgl"
                      else probe(log, site, context)[surface])
            return array(kind, base64.b64decode(result[item]))

        for site in (SITE_A, SITE_B):
            for context in contexts:
                real, shown = values(off, site, context), values(on, site, context)
                if len(real) != len(shown):
                    raise Failed(f"another number of values on {site} ({context})")
                change = max(map(largest_change, real, shown))
                if change > limit:
                    raise Failed(f"values are off by up to {change:.2g} on {site} "
                                 f"({context}); at most {limit:.2g} is allowed")


def relative_change(real: float, shown: float) -> float:
    if real == shown:
        return 0
    return abs(shown - real) / abs(real) if real else float("inf")


# One of 256 levels for each color channel, and 5 millionths of an audio sample.
check_noise("canvas", CONTEXTS, "pixels", "B", lambda a, b: abs(a - b), 1)
check_noise("webgl", CONTEXTS, "pixels", "B", lambda a, b: abs(a - b), 1)
check_noise("audio", PAGES, "samples", "f", relative_change, 5e-6)
check_noise("audio-waveform", PAGES, "waveform", "f", relative_change, 5e-6)


@control("fingerprinting/opaque-canvases-stay-opaque", "fingerprint-on")
def opaque_canvases_stay_opaque(on: Log) -> None:
    for where, result in everywhere(on):
        if {*base64.b64decode(result["canvas"]["pixels"])[3::4]} != {255}:
            raise Failed(f"a fully painted canvas is partly transparent on {where}")


@control("fingerprinting/memory-header-agrees-with-script", "fingerprint-on")
def memory_header_agrees(on: Log) -> None:
    expect_memory_header_agrees(on)


def expect_memory_header_agrees(on: Log) -> None:
    for site in (SITE_A, SITE_B):
        sent = {value for r in on.requests if r.host == site
                for name in MEMORY_HEADERS
                if (value := r.headers.get(name.lower())) is not None}
        if not sent:
            raise Broken(f"no request to {site} had {' or '.join(MEMORY_HEADERS)}")
        expect_equal({float(value) for value in sent},
                     {probe(on, site)["deviceMemory"]}, f"header values on {site}")


@control("fingerprinting/windows-fonts-still-work", "fingerprint-on")
def basic_fonts_are_available(on: Log) -> None:
    for where, result in everywhere(on):
        for way, found in result["fonts"].items():
            if missing := {*BASIC_FONTS} - {*found}:
                raise Failed(f"missing on {where}, {way}: {', '.join(sorted(missing))}")


@control("fingerprinting/layout-and-canvas-see-the-same-fonts", "fingerprint-on")
def font_paths_agree(on: Log) -> None:
    for where, result in everywhere(on, PAGES):
        expect_equal(result["fonts"]["layout"], result["fonts"]["measureText"],
                     f"fonts found through layout on {where}")


@control("fingerprinting/functions-look-native", "fingerprint-off", "fingerprint-on")
def functions_look_native(off: Log, on: Log) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            expected = probe(off, site, context)["functions"]
            for name, looks in probe(on, site, context)["functions"].items():
                expect_equal(looks, expected.get(name), f"{name} on {site} ({context})")
                if "navigator's" not in name and "[native code]" not in looks:
                    raise Failed(f"{name} is not native on {site} ({context}): {looks}")


@control("fingerprinting/browser-identity-unchanged",
         "fingerprint-off", "fingerprint-on")
def identity_is_unchanged(off: Log, on: Log) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            expect_equal(probe(on, site, context)["identity"],
                         probe(off, site, context)["identity"],
                         f"identity on {site} ({context})")


@control("fingerprinting/request-headers-unchanged",
         "fingerprint-off", "fingerprint-on")
def headers_are_unchanged(off: Log, on: Log) -> None:
    ignored: set[str] = set()

    def headers(log: Log) -> set[tuple[str, str, str]]:
        return {(f"{r.host}{r.path}", name, value) for r in log.requests
                if r.path in ("/probe.html", "/probe.js", "/probe_worker.js")
                for name, value in r.headers.items() if name not in ignored}

    if changed := headers(off) ^ headers(on):
        raise Failed(f"changed: {sorted(changed)}")
