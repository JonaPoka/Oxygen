# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""The two levels of fingerprinting protection.

Standard only hides what makes the device stand out. Strong also draws the text in
canvases like another real device would, and shows the memory, screen and touch
support of another device, which differ per identity. Neither adds noise.
"""

from __future__ import annotations

import functools
import re
from typing import Any

from browser import STRONG, UNTIL_RESET
from checks import (RESTART, RUNS, Failed, Run, Skipped, control, expect_equal, new_identity,
                    protection)
from fingerprinting_checks import (BOTH_SITES, CONTEXTS, FRAME_CONTEXTS, PAGES, SITE_A,
                                   SITE_B, WORKERS, everywhere, expect_fonts_hidden,
                                   expect_memory_header_agrees, probe)
from leak_server import Log
from windows_fonts import BROWSER_LIST

RUNS.update({
    "level-standard": Run(BOTH_SITES),
    "level-strong": Run(BOTH_SITES, settings={"fingerprinting": {
        "level": STRONG, "identity_lifetime": UNTIL_RESET}},
        restarts=(RESTART, new_identity("new-identity", SITE_A))),
})


def canvas_hash(log: Log, site: str, context: str = "page") -> str:
    return probe(log, site, context)["canvas"]["paths"]["getImageData"]


@functools.cache
def listed_graphics_cards() -> tuple[str, ...]:
    """The cards that the browser knows, as in "AMD Radeon RX 7600 (0x00007480)"."""
    cards = (BROWSER_LIST.parent / "gpu_model_list.inc").read_text(encoding="utf-8")
    return tuple(f"{name} (0x0000{device_id})" for name, device_id
                 in re.findall(r'"([^"]+)", 0x(\w{4})', cards))


def device(log: Log, site: str) -> dict[str, Any]:
    result = probe(log, site)
    return {"memory": result["deviceMemory"], **result["device"]["page"]}


def expect_real(off: Log, log: Log, names: tuple[str, ...]) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            for name in names:
                if probe(log, site, context)[name] != probe(off, site, context)[name]:
                    raise Failed(f"{name} is altered on {site} ({context})")


@protection("levels/standard-hides-fonts", "fingerprint-off", "level-standard")
def standard_hides_fonts(off: Log, standard: Log) -> None:
    expect_fonts_hidden(off, standard)


@control("levels/standard-changes-nothing-else", "fingerprint-off", "level-standard")
def standard_is_otherwise_real(off: Log, standard: Log) -> None:
    expect_real(off, standard, ("canvas", "webgl", "audio", "hardwareConcurrency",
                                "deviceMemory", "device", "graphicsCard"))


@protection("levels/strong-hides-fonts", "fingerprint-off", "level-strong")
def strong_hides_fonts(off: Log, strong: Log) -> None:
    expect_fonts_hidden(off, strong)


@protection("levels/strong-draws-canvas-text-differently",
            "fingerprint-off", "level-strong")
def strong_changes_canvas_text(off: Log, strong: Log) -> None:
    for site in (SITE_A, SITE_B):
        for context in CONTEXTS:
            if canvas_hash(strong, site, context) == canvas_hash(off, site, context):
                raise Failed(f"the canvas shows the real device on {site} ({context})")


@control("levels/strong-adds-no-noise", "fingerprint-off", "level-strong")
def strong_is_otherwise_real(off: Log, strong: Log) -> None:
    expect_real(off, strong, ("webgl", "audio"))


@protection("levels/strong-shows-another-device", "fingerprint-off", "level-strong")
def strong_shows_another_device(off: Log, strong: Log) -> None:
    for site in (SITE_A, SITE_B):
        shown, real = device(strong, site), device(off, site)
        if all(shown[key] == real[key] for key in ("hdr", "touchPoints")):
            raise Failed(f"the screen and touch support are real on {site}")


@protection("levels/strong-shows-another-graphics-card", "fingerprint-off",
            "level-strong")
def strong_shows_another_card(off: Log, strong: Log) -> None:
    real = probe(off, SITE_A)["graphicsCard"]
    if not real or not any(card in real for card in listed_graphics_cards()):
        raise Skipped(f"the browser has no other cards for {real}")
    for where, result in everywhere(strong):
        shown = result["graphicsCard"]
        if shown == real:
            raise Failed(f"the graphics card is the real one on {where}")
        if not any(card in shown for card in listed_graphics_cards()):
            raise Failed(f"{shown} on {where} is not a known graphics card")


@control("levels/strong-shows-no-more-processors-than-there-are",
         "fingerprint-off", "level-strong")
def strong_processors_exist(off: Log, strong: Log) -> None:
    real = probe(off, SITE_A)["hardwareConcurrency"]
    real_tier = probe(off, SITE_A)["cpuPerformance"]
    for where, result in everywhere(strong):
        processors = result["hardwareConcurrency"]
        if not real / 2 <= processors <= real:
            raise Failed(f"{processors} processors on {where}, but "
                         f"the device has {real}")
        # Pages only have the tier, workers don't.
        if result["cpuPerformance"] is not None and real_tier:
            tier = 1 if processors <= 1 else 2 if processors <= 4 else (
                3 if processors <= 10 else 4)
            expect_equal(result["cpuPerformance"], min(tier, real_tier),
                         f"CPU tier for {processors} processors on {where}")


@control("levels/strong-device-is-plausible", "level-strong")
def strong_device_is_plausible(strong: Log) -> None:
    """Windows has HDR, a wide gamut and 10 bits per color together or not at all, and
    so are the signs of a touchscreen."""
    for site in (SITE_A, SITE_B):
        shown = device(strong, site)
        hdr, touch = shown["hdr"], shown["touchPoints"] > 0
        expect_equal(
            {key: value for key, value in shown.items() if key != "memory"},
            {"colorDepth": 30 if hdr else 24, "pixelDepth": 30 if hdr else 24,
             "bitsPerColor": 10 if hdr else 8, "wideGamut": hdr, "hdr": hdr,
             "touchPoints": shown["touchPoints"],
             "touchHandlers": touch, "touchPointer": touch,
             "mousePointer": shown["mousePointer"]},
            f"device on {site}")


@control("levels/strong-device-is-consistent", "level-strong")
def strong_device_is_consistent(strong: Log) -> None:
    for site in (SITE_A, SITE_B):
        page = probe(strong, site)
        for context in CONTEXTS:
            for name in ("deviceMemory", "hardwareConcurrency", "graphicsCard"):
                expect_equal(probe(strong, site, context)[name], page[name],
                             f"{name} on {site} ({context})")
        for context in PAGES:
            seen = probe(strong, site, context)["device"]
            for source, values in seen.items():
                for key, value in values.items():
                    expect_equal(value, page["device"]["page"][key],
                                 f"{key} on {site} ({context}, {source})")
    expect_memory_header_agrees(strong)


@control("levels/strong-canvas-is-consistent", "level-strong")
def strong_canvas_is_consistent(strong: Log) -> None:
    for where, result in everywhere(strong):
        for path, value in result["canvas"]["paths"].items():
            expect_equal(value, result["canvas"]["paths"]["getImageData"],
                         f"{path} on {where}")
    for site in (SITE_A, SITE_B):
        for context in (*WORKERS, *FRAME_CONTEXTS):
            expect_equal(canvas_hash(strong, site, context), canvas_hash(strong, site),
                         f"canvas on {site} ({context}), compared with the page")


@control("levels/strong-canvas-survives-a-restart",
         "level-strong", "level-strong/restarted")
def strong_canvas_lasts(first: Log, restarted: Log) -> None:
    for site in (SITE_A, SITE_B):
        expect_equal(canvas_hash(restarted, site), canvas_hash(first, site),
                     f"canvas on {site}")
        expect_equal(device(restarted, site), device(first, site), f"device on {site}")


@protection("levels/new-identity-changes-the-strong-canvas",
            "level-strong/restarted", "level-strong/new-identity")
def new_identity_changes_canvas(before: Log, after: Log) -> None:
    if canvas_hash(before, SITE_A) == canvas_hash(after, SITE_A):
        raise Failed(f"the canvas stayed the same on {SITE_A}")


@protection("levels/new-identity-changes-the-strong-device",
            "level-strong/restarted", "level-strong/new-identity")
def new_identity_changes_device(before: Log, after: Log) -> None:
    if all(device(before, SITE_A)[key] == device(after, SITE_A)[key]
           for key in ("hdr", "touchPoints")):
        raise Failed(f"the screen and touch support stayed the same on {SITE_A}")


@control("levels/new-identity-leaves-other-canvases",
         "level-strong/restarted", "level-strong/new-identity")
def new_identity_leaves_other_sites(before: Log, after: Log) -> None:
    expect_equal(canvas_hash(after, SITE_B), canvas_hash(before, SITE_B),
                 f"canvas on {SITE_B}")
    expect_equal(device(after, SITE_B), device(before, SITE_B), f"device on {SITE_B}")
