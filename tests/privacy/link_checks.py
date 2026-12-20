# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Tracking-link cleaning: what servers see in the URLs of page visits."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlsplit

from browser import ALL_ON
from checks import (RUNS, Broken, Failed, Run, control, expect_equal,
                    protection)
from leak_server import Log, redirect_path

SHOP = "shop.example"

# Parameters that identify a person or a click, and nothing else.
CLICK_IDS = (
    "fbclid", "gclid", "gbraid", "wbraid", "dclid", "msclkid", "yclid", "twclid",
    "ttclid", "mc_eid", "mkt_tok", "_hsenc",
)
CAMPAIGN_PARAMETERS = (
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
)

# Paths on shop.example. The first one mixes tracking parameters with ordinary
# ones that are repeated, empty, without a value, and encoded in different ways.
MIXED = ("/landing/mixed?b=2&utm_source=x&a=1&b=3&q=a%20b+c%2Fd&fbclid=y&empty="
         "&flag&u=%e2%9c%93&gclid=z")
MIXED_CLEANED = "/landing/mixed?b=2&a=1&b=3&q=a%20b+c%2Fd&empty=&flag&u=%e2%9c%93"
ONLY_TRACKING = "/landing/only-tracking?fbclid=y"
ADDED_BY_REDIRECT = "/landing/redirected?b=2&gclid=z&a=1"
CLICKED = "/landing/link?b=2&fbclid=x&a=1"  # In sites/news.example/links.html.
POSTED = "/landing/form?b=2&fbclid=x&a=1"  # In the same file.
EVERY_CLICK_ID = "/landing/click-ids?keep=1&" + "&".join(
    f"{name}=x" for name in CLICK_IDS)
EVERY_CAMPAIGN = "/landing/campaign?keep=1&" + "&".join(
    f"{name}=x" for name in CAMPAIGN_PARAMETERS)
# Nothing here is a tracking parameter of this URL.
LOOKALIKES = ("/landing/lookalikes?my_fbclid=1&gclid_help=2&utmost=3&ref=fbclid"
              "&next=https%3A%2F%2Fa.example%2F%3Ffbclid%3D4#gclid=5")
TYPED = "/landing/typed?b=2&gclid=z&a=1"
STICKY = "/landing/sticky"  # Redirects until it gets a gclid; see leak_server.
# Its script does the same; see sites/shop.example.
INSISTENT = "/insistent.html"

REDIRECT = redirect_path(f"https://{SHOP}{ADDED_BY_REDIRECT}")

OPENED = (MIXED + "#part", ONLY_TRACKING, EVERY_CLICK_ID, EVERY_CAMPAIGN,
          LOOKALIKES, STICKY, INSISTENT + "?gclid=script")
URLS = (
    *(f"https://{SHOP}{path}" for path in OPENED),
    f"https://news.example{REDIRECT}",
    "https://news.example/links.html?link",
    "https://news.example/links.html?form",
)
PAGES = tuple(SHOP + urlsplit(path).path for path in
              (*OPENED, ADDED_BY_REDIRECT, CLICKED, POSTED))

RUNS.update({
    "links-on": Run(URLS, pages=PAGES),
    "links-off": Run(URLS, {**ALL_ON, "tracking_parameter_stripping": False},
                     pages=PAGES),
    "links-exempt": Run(URLS, exempt_sites=(SHOP,), pages=PAGES),
    "links-typed": Run((f"https://{SHOP}{TYPED}",)),
    "links-offline": Run(("https://app.example/install.html",),
                         pages=("app.example/app",)),
})


def visits(log: Log, url_path: str) -> list[str]:
    """What the shop was asked for, for one of the paths above."""
    page = urlsplit(url_path).path
    return [path for path in log.paths_for(SHOP) if urlsplit(path).path == page]


def expect_only_keep_left(log: Log, url_path: str) -> None:
    leaked = {name for path in visits(log, url_path)
              for name, _ in parse_qsl(urlsplit(path).query)} - {"keep"}
    if leaked:
        raise Failed(f"reached the server: {', '.join(sorted(leaked))}")


@protection("links/click-ids-removed", "links-on")
def click_ids_are_removed(log: Log) -> None:
    expect_only_keep_left(log, EVERY_CLICK_ID)


@protection("links/campaign-parameters-removed", "links-on")
def campaign_parameters_are_removed(log: Log) -> None:
    expect_only_keep_left(log, EVERY_CAMPAIGN)


@protection("links/other-parameters-unchanged", "links-on")
def other_parameters_are_unchanged(log: Log) -> None:
    expect_equal(visits(log, MIXED), [MIXED_CLEANED], "request")


@protection("links/only-tracking-parameters", "links-on")
def query_of_only_tracking_parameters(log: Log) -> None:
    expect_equal([path.removesuffix("?") for path in visits(log, ONLY_TRACKING)],
                 ["/landing/only-tracking"], "request")


@protection("links/page-sees-clean-url", "links-on")
def page_url_is_clean(log: Log) -> None:
    expect_equal(log.reports[f"{SHOP}/landing/mixed"]["url"],
                 f"https://{SHOP}{MIXED_CLEANED}#part", "location.href")


@protection("links/typed-or-opened-from-another-app", "links-typed")
def typed_url_is_cleaned(log: Log) -> None:
    expect_equal(visits(log, TYPED), ["/landing/typed?b=2&a=1"], "request")


@protection("links/clicked-on-another-site", "links-on")
def clicked_link_is_cleaned(log: Log) -> None:
    expect_equal(visits(log, CLICKED), ["/landing/link?b=2&a=1"], "request")


@protection("links/added-by-a-redirect", "links-on")
def parameter_added_by_redirect_is_removed(log: Log) -> None:
    expect_equal(visits(log, ADDED_BY_REDIRECT),
                 ["/landing/redirected?b=2&a=1"], "request")


@control("links/lookalikes-kept", "links-on")
def lookalikes_are_kept(log: Log) -> None:
    expect_equal(visits(log, LOOKALIKES), [LOOKALIKES.split("#")[0]], "request")
    expect_equal(log.reports[f"{SHOP}/landing/lookalikes"]["url"],
                 f"https://{SHOP}{LOOKALIKES}", "location.href")


@control("links/nested-url-kept", "links-on")
def url_inside_a_parameter_is_kept(log: Log) -> None:
    redirects = [path for path in log.paths_for("news.example")
                 if path.startswith("/redirect")]
    expect_equal(redirects, [REDIRECT], "request")


@control("links/form-posts-untouched", "links-on")
def form_posts_are_untouched(log: Log) -> None:
    posts = [r.path for r in log.requests if r.method == "POST"]
    expect_equal(posts, [POSTED], "POST requests")


@control("links/subresources-untouched", "links-on")
def subresources_are_untouched(log: Log) -> None:
    expect_equal(set(visits(log, "/photo.gif")), {"/photo.gif?b=2&gclid=keep&a=1"},
                 "image requests")


@protection("links/answered-by-a-service-worker", "links-offline")
def offline_page_url_is_clean(log: Log) -> None:
    if any(path.startswith("/app") for path in log.paths_for("app.example")):
        raise Broken("the service worker did not answer")
    report = log.reports["app.example/app"]
    for reader in ("worker", "url"):
        expect_equal(report[reader], "https://app.example/app?b=2&a=1",
                     f"URL seen by the {'page' if reader == 'url' else reader}")


@control("links/no-redirect-loop", "links-on")
def site_that_insists_on_its_parameter_still_opens(log: Log) -> None:
    # Reporting at all means that the page opened.
    if (count := len(visits(log, STICKY))) > 5:
        raise Failed(f"opened only after {count} requests")


@control("links/no-script-loop", "links-on")
def script_that_insists_on_its_parameter_gets_along(log: Log) -> None:
    # One visit without the parameter and one with it. Two more are tolerable.
    if (count := log.reports[SHOP + INSISTENT]["visits"]) > 4:
        raise Failed(f"the page's script was still reloading after {count} visits")


def expect_links_untouched(log: Log) -> None:
    for path in (MIXED, ONLY_TRACKING, EVERY_CLICK_ID, EVERY_CAMPAIGN, LOOKALIKES,
                 ADDED_BY_REDIRECT, CLICKED, POSTED):
        expect_equal(visits(log, path), [path.split("#")[0]], "request")


@control("links/switch-off", "links-off")
def switch_off_leaves_links_alone(log: Log) -> None:
    expect_links_untouched(log)


@control("links/exempt-site", "links-exempt")
def exempt_site_gets_links_untouched(log: Log) -> None:
    expect_links_untouched(log)
