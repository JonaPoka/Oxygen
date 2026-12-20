# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Ad and tracker blocking: which requests may leave the browser."""

from __future__ import annotations

from browser import ALL_OFF, ALL_ON
from checks import (RUNS, Broken, Failed, Run, Skipped, control,
                    protection)
from leak_server import Log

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

NEWS = "https://news.example/"
VECTORS = "https://news.example/vectors.html"
ALLOWED = "https://news.example/allowed.html"
TRACKER_SITE = "https://www.hotjar.com/"

RUNS.update({
    "blocking-on": Run((NEWS, VECTORS, ALLOWED, TRACKER_SITE)),
    "blocking-off": Run((NEWS, VECTORS, ALLOWED, TRACKER_SITE), ALL_OFF),
    "ads-off": Run((NEWS,), {**ALL_ON, "ad_blocking": False}),
    "trackers-off": Run((NEWS,), {**ALL_ON, "tracker_blocking": False}),
    "news-exempt": Run((NEWS, VECTORS), exempt_sites=("news.example",)),
    "embed-exempt": Run((VECTORS,), exempt_sites=("embed.example",)),
})

# The requests made by sites/news.example/vectors.js and worker.js, each to its
# own subdomain of hotjar.com.
REQUEST_VECTORS = (
    "script", "stylesheet", "image", "iframe", "fetch", "fetch-keepalive", "xhr",
    "beacon", "prefetch", "websocket",
    "redirect-script", "redirect-image", "redirect-iframe", "redirect-fetch",
    "worker-fetch", "worker-import", "worker-websocket",
    "blob-worker-fetch", "blob-worker-import", "blob-worker-websocket",
    "shared-worker-fetch", "shared-worker-import", "shared-worker-websocket",
    "service-worker",
    "embedded-frame", "srcdoc-frame", "blank-frame",
)

# What sites/news.example/allowed.js loads.
ALLOWED_HOSTS = (
    "cdn.jsdelivr.net", "cdnjs.cloudflare.com", "www.google.com",
    "js.hcaptcha.com", "challenges.cloudflare.com", "js.stripe.com",
    "www.paypal.com", "fonts.googleapis.com", "fonts.gstatic.com",
    "api.news.example", "images.example", "live.news.example",
)


def tracker_host(vector: str) -> str:
    return f"{vector}.hotjar.com"


def expect_reached(log: Log, hosts: set[str], why: str) -> None:
    if missing := sorted(hosts - {r.host for r in log.requests}):
        raise Failed(f"blocked although {why}: {', '.join(missing)}")


def expect_not_contacted(log: Log, hosts: set[str]) -> None:
    if leaked := sorted(hosts & log.contacted()):
        raise Failed(f"contacted: {', '.join(leaked)}")


@protection("blocking/ads", "blocking-on")
def ads_are_blocked(on: Log) -> None:
    expect_not_contacted(on, AD_HOSTS)


@protection("blocking/trackers", "blocking-on")
def trackers_are_blocked(on: Log) -> None:
    expect_not_contacted(on, TRACKER_HOSTS)


@protection("blocking/trackers-with-ads-allowed", "ads-off")
def ad_switch_leaves_trackers_blocked(log: Log) -> None:
    expect_not_contacted(log, TRACKER_HOSTS)


@protection("blocking/ads-with-trackers-allowed", "trackers-off")
def tracker_switch_leaves_ads_blocked(log: Log) -> None:
    expect_not_contacted(log, AD_HOSTS)


def check_vector(vector: str) -> None:
    @protection(f"blocking/tracker-by-{vector}", "blocking-off", "blocking-on")
    def vector_is_blocked(off: Log, on: Log) -> None:
        if tracker_host(vector) not in off.contacted():
            raise Skipped("the page cannot make this request even with blocking off")
        expect_not_contacted(on, {tracker_host(vector)})


for name in REQUEST_VECTORS:
    check_vector(name)


@protection("blocking/exemption-follows-the-top-level-site", "embed-exempt")
def exempting_a_frame_does_not_exempt_it_elsewhere(log: Log) -> None:
    if "/frame.html" not in log.paths_for("embed.example"):
        raise Broken("the exempt site's frame was not requested")
    expect_not_contacted(log, {tracker_host("embedded-frame")})


@control("blocking/ad-switch-off", "ads-off")
def ads_load_with_switch_off(log: Log) -> None:
    expect_reached(log, AD_HOSTS, "ad blocking is off")


@control("blocking/tracker-switch-off", "trackers-off")
def trackers_load_with_switch_off(log: Log) -> None:
    expect_reached(log, TRACKER_HOSTS, "tracker blocking is off")


@control("blocking/all-switches-off", "blocking-off")
def every_vector_works_with_switches_off(log: Log) -> None:
    expect_reached(log, AD_HOSTS | TRACKER_HOSTS |
                   {tracker_host(v) for v in REQUEST_VECTORS},
                   "every protection is off")


@control("blocking/exempt-site-with-its-frames-and-workers", "news-exempt")
def exempt_site_loads_everything(log: Log) -> None:
    expect_reached(log, AD_HOSTS | TRACKER_HOSTS |
                   {tracker_host(v) for v in REQUEST_VECTORS},
                   "the site is exempt")


@control("blocking/tracker-company-site-opens", "blocking-on")
def tracker_site_opens(log: Log) -> None:
    if log.reports["www.hotjar.com/"] != "opened":
        raise Failed("the page did not load")
    expect_reached(log, {"static.hotjar.com"}, "it is the tracker's own site")


@control("blocking/needed-third-parties-load", "blocking-on")
def harmless_requests_are_allowed(log: Log) -> None:
    expect_reached(log, set(ALLOWED_HOSTS), "sites need it")


@control("blocking/first-party-requests-load", "blocking-on")
def first_party_is_allowed(log: Log) -> None:
    if log.reports["news.example/"].get("app") != "ok":
        raise Failed("the site's own /app.js did not run")
    if "/logo.png" not in log.paths_for("news.example"):
        raise Failed("the site's own /logo.png was not requested")


@control("blocking/uploads-and-websockets-intact", "blocking-on")
def allowed_traffic_is_passed_through(log: Log) -> None:
    broken = [name for name, works in
              log.reports["news.example/allowed.html"].items() if not works]
    if broken:
        raise Failed(f"broken: {', '.join(broken)}")


@control("blocking/blocked-requests-end", "blocking-on")
def blocked_requests_do_not_hang(log: Log) -> None:
    hanging = [vector for vector, outcome in
               log.reports["news.example/vectors.html"].items()
               if outcome == "timeout"]
    if hanging:
        raise Failed(f"neither loaded nor failed: {', '.join(hanging)}")
