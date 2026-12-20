# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Opens the Oxygen menu with its button in the toolbar, several times.

Opens a real window, because headless browsers have no toolbar. Also checks that the
menu lists what was blocked on the page, and follows when the tab shows another site.

  python tests/privacy/test_oxygen_menu.py [--browser PATH]
"""

from __future__ import annotations

import argparse
import http.server
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from browser import ALL_ON, DEFAULT_BROWSER, Browser, remove_profile, write_profile
from test_new_identity_button import MENU_URL, DevTools, connect

PRESSES = 5

# Blocked before they leave the PC.
BLOCKED = {"doubleclick.net": ("https://ad.doubleclick.net/a.js",
                               "https://ad.doubleclick.net/b.js"),
           "google-analytics.com": ("https://www.google-analytics.com/analytics.js",)}
PAGE = "<!doctype html><title>Menu test</title>" + "".join(
    f'<script src="{url}"></script>' for urls in BLOCKED.values() for url in urls)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200 if self.path == "/" else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if self.path == "/":
            self.wfile.write(PAGE.encode())

    def log_message(self, *args) -> None:
        pass


def press_button(browser_id: int, times: int) -> list[str]:
    """Whether the menu was open after each press."""
    script = Path(__file__).with_name("press_menu_button.ps1")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
         "-BrowserId", str(browser_id), "-Times", str(times)],
        capture_output=True, text=True, timeout=120, check=False)
    return result.stdout.split("\n")[:-1]


def attach(devtools: DevTools, url: str) -> str:
    target = next(target for target in devtools.call("Target.getTargets")["targetInfos"]
                  if target["url"].startswith(url))
    return devtools.call("Target.attachToTarget", targetId=target["targetId"],
                         flatten=True)["sessionId"]


def read_menu(devtools: DevTools) -> dict[str, object]:
    return devtools.evaluate(attach(devtools, MENU_URL), """({
        title: document.getElementById("title").textContent,
        blocked: document.getElementById("blockedText").textContent,
        sites: Object.fromEntries([...document.querySelectorAll("#blockedSites li")].map(
            item => [...item.children].map(child => child.textContent))),
    })""")


def run(browser_path: Path) -> list[str]:
    """Returns what is wrong."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = Path(tempfile.mkdtemp(prefix="oxygen-menu-test-"))
    first_site, second_site = (f"http://site-{letter}.localhost:{server.server_port}/"
                               for letter in "ab")
    try:
        write_profile(profile, ALL_ON)
        browser = Browser(browser_path, profile,
                          [first_site],
                          ("--remote-debugging-port=0", "--force-renderer-accessibility"))
        try:
            states = press_button(browser.process_id, PRESSES)
            expected = ["open" if i % 2 == 0 else "closed" for i in range(PRESSES)]
            if states != expected:
                return [f"after each press the menu was {', '.join(states)}, "
                        f"not {', '.join(expected)}"]
            count = sum(map(len, BLOCKED.values()))
            devtools = connect(profile)
            menu = read_menu(devtools)
            wanted = {"title": "site-a.localhost",
                      "blocked": f"{count} ads and trackers blocked",
                      "sites": {site: str(len(urls)) for site, urls in BLOCKED.items()}}
            problems = [f"{key} is {menu[key]!r}, not {value!r}"
                        for key, value in wanted.items() if menu[key] != value]

            # Close the menu, go to another site, and open it again.
            press_button(browser.process_id, 1)
            devtools.call("Page.navigate", attach(devtools, first_site), url=second_site)
            press_button(browser.process_id, 1)
            if (title := read_menu(devtools)["title"]) != "site-b.localhost":
                problems.append(f"the menu shows {title} after going to site-b.localhost")
            return problems
        finally:
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        remove_profile(profile)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browser", type=Path, default=DEFAULT_BROWSER)
    problems = run(parser.parse_args().browser)
    for problem in problems:
        print(f"FAIL  {problem}")
    if not problems:
        print("PASS  the menu opens and closes every time, and lists what was blocked")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
