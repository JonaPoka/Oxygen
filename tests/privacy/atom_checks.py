# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""YouTube ad blocking, which is part of "Block ads", and the Atoms that come with
Oxygen (chrome/browser/oxygen/atoms).

The pages are stand-ins in sites/: a YouTube page whose data schedules ads, and
cookie banners of several kinds that each also offer to accept.
"""

from __future__ import annotations

from typing import Any

from browser import ALL_ON
from checks import RUNS, Broken, Failed, Run, control, expect_equal, protection
from leak_server import Log

YOUTUBE = "www.youtube.com/watch.html"
COOKIE_TOOLS = ("onetrust", "cookiebot", "generic", "late", "none")
COOKIES = tuple(f"https://shop.example/cookies.html?tool={tool}" for tool in COOKIE_TOOLS)
COOKIE_PAGES = tuple(f"shop.example/cookies.html?{tool}" for tool in COOKIE_TOOLS)
AD_KEYS = {"adPlacements", "playerAds", "adSlots"}

RUNS.update({
    "youtube": Run((f"https://{YOUTUBE}",)),
    "youtube-no-ad-blocking": Run((f"https://{YOUTUBE}",),
                                  {**ALL_ON, "ad_blocking": False}),
    "youtube-paused": Run((f"https://{YOUTUBE}",), exempt_sites=("youtube.com",)),
    # Each banner opens in a tab of its own; the reports come in by tool.
    "cookies": Run(COOKIES, pages=COOKIE_PAGES),
    "cookies-atom-off": Run(COOKIES, pages=COOKIE_PAGES,
                            disabled_atoms=("reject-cookies",)),
})


def youtube(log: Log) -> dict[str, Any]:
    result = log.reports[YOUTUBE]
    if "error" in result:
        raise Broken(f"the YouTube page failed: {result['error']}")
    return result


def ads_left(result: dict[str, Any]) -> list[str]:
    left = [f"{key} in {where}" for where in ("initialPlayer", "fetched", "parsed",
                                              "fetchedInner")
            for key in AD_KEYS & set(result[where])]
    left += [f"feed item {item}" for item in result["initialFeed"]
             if "videoRenderer" not in item]
    left += [f"{name} is shown" for name in ("masthead", "slot")
             if result["hidden"][name] != "none"]
    return left


@protection("youtube/ads-removed", "youtube")
def youtube_ads_removed(log: Log) -> None:
    if left := ads_left(youtube(log)):
        raise Failed(f"ads are left: {', '.join(left)}")


@control("youtube/videos-and-other-data-stay", "youtube")
def youtube_keeps_the_rest(log: Log) -> None:
    result = youtube(log)
    expect_equal(result["initialPlayer"], ["responseContext", "videoDetails"],
                 "the player data")
    expect_equal(len(result["initialFeed"]), 2, "videos in the feed")
    expect_equal(result["unrelated"], {"list": [{"adSlotRenderer": 1}]},
                 "data that is not from YouTube")
    if result["hidden"]["video"] == "none":
        raise Failed("a video is hidden")
    for text in result["looksNative"][:3]:
        if "[native code]" not in text:
            raise Failed(f"a replaced function shows its code: {text[:60]}")
    expect_equal(result["looksNative"][3], "parse", "the name of JSON.parse")


@control("youtube/follows-the-ad-blocking-switch", "youtube-no-ad-blocking",
         "youtube-paused")
def youtube_follows_the_switch(*logs: Log) -> None:
    for log in logs:
        if not ads_left(youtube(log)):
            raise Failed("ads were removed with ad blocking off for YouTube")


def cookie_calls(log: Log) -> dict[str, list[str]]:
    return {tool: log.reports[page]["calls"]
            for tool, page in zip(COOKIE_TOOLS, COOKIE_PAGES, strict=True)}


@protection("atoms/reject-cookies-rejects", "cookies")
def cookies_rejected(log: Log) -> None:
    expect_equal(cookie_calls(log), {
        "onetrust": ["OneTrust.RejectAll"],
        "cookiebot": ["Cookiebot false,false,false"],
        "generic": ["Reject all"],
        "late": ["Reject all"],
        "none": [],
    }, "what was clicked or called")


@control("atoms/reject-cookies-can-be-switched-off", "cookies-atom-off")
def cookies_left_alone(log: Log) -> None:
    expect_equal(cookie_calls(log), dict.fromkeys(COOKIE_TOOLS, []),
                 "what was clicked or called")
