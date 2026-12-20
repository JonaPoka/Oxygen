# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Presses "New identity" in the Oxygen menu while a hostile page is open.

The other tests ask for a new identity at startup, when no page is open. A page
that is open can fight back: this one keeps writing its identifier everywhere it
can, also while it is being closed.

DevTools presses the button.

  python tests/privacy/test_new_identity_button.py [--browser PATH]
"""

from __future__ import annotations

import argparse
import base64
import http.server
import itertools
import json
import os
import queue
import socket
import struct
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from browser import (ALL_ON, DEFAULT_BROWSER, STRONG, Browser, remove_profile,
                     write_profile)

MENU_URL = "chrome://oxygen-menu.top-chrome/"
TIMEOUT = 30

HOSTILE_PAGE = b"""<!doctype html><title>Hostile page</title><script>
const readers = {
  cookie: () => document.cookie,
  localStorage: () => localStorage.id ?? "",
  sessionStorage: () => sessionStorage.id ?? "",
  windowName: () => window.name,
  historyState: () => history.state ?? "",
};
const found = Object.fromEntries(
    Object.entries(readers).map(([name, read]) => [name, read()]));

const canvas = document.createElement("canvas");
const context = canvas.getContext("2d");
context.font = "20px Arial";
context.fillText("Cwm fjordbank glyphs vext quiz", 4, 40);
context.arc(150, 75, 40, 0, 5);
context.stroke();

const id = "user-" + Math.random();
function writeBack() {
  document.cookie = "id=" + id + "; max-age=86400";
  localStorage.id = sessionStorage.id = window.name = id;
  history.replaceState(id, "");
}
function report() {
  navigator.sendBeacon("/report", JSON.stringify(
      {host: location.host, found, canvas: canvas.toDataURL()}));
}
writeBack();
report();
setInterval(writeBack, 5);
for (const event of ["pagehide", "beforeunload", "unload", "visibilitychange"])
  addEventListener(event, writeBack, {capture: true});
</script>"""


class Server(http.server.ThreadingHTTPServer):
    """Serves the hostile page on every host and collects its reports."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.reports: queue.Queue[dict[str, Any]] = queue.Queue()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, site: str) -> str:
        return f"http://{site}.localhost:{self.server_port}/"


class Handler(http.server.BaseHTTPRequestHandler):
    server: Server

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass

    def do_GET(self) -> None:  # noqa: N802
        is_page = self.path == "/"
        self.send_response(200 if is_page else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if is_page:
            self.wfile.write(HOSTILE_PAGE)

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.reports.put(json.loads(body))
        self.send_response(204)
        self.end_headers()


class DevToolsError(Exception):
    pass


class DevTools:
    """Just enough of a DevTools client to open a page and run script in it."""

    def __init__(self, url: str) -> None:
        parts = urlsplit(url)
        self._socket = socket.create_connection((parts.hostname, parts.port), TIMEOUT)
        key = base64.b64encode(os.urandom(16)).decode()
        self._socket.sendall(
            f"GET {parts.path} HTTP/1.1\r\nHost: {parts.netloc}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self._stream = self._socket.makefile("rb")
        while self._stream.readline().strip():
            pass
        self._ids = itertools.count(1)

    def call(self, method: str, session: str | None = None, **params: Any) -> Any:
        message_id = next(self._ids)
        message = {"id": message_id, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        self._send(json.dumps(message).encode())
        while True:
            answer = json.loads(self._receive())
            if answer.get("id") == message_id:
                if "error" in answer:
                    raise DevToolsError(f"{method}: {answer['error']['message']}")
                return answer["result"]

    def evaluate(self, session: str, script: str) -> Any:
        result = self.call("Runtime.evaluate", session, expression=script,
                           awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise DevToolsError(f"script failed: {result['exceptionDetails']}")
        return result["result"].get("value")

    def _send(self, payload: bytes) -> None:
        mask = os.urandom(4)
        length = (struct.pack("!B", 0x80 | len(payload)) if len(payload) < 126
                  else struct.pack("!BH", 0x80 | 126, len(payload)))
        self._socket.sendall(b"\x81" + length + mask + bytes(
            byte ^ mask[i % 4] for i, byte in enumerate(payload)))

    def _receive(self) -> bytes:
        message = b""
        while True:
            first, length = self._stream.read(2)
            if length == 126:
                length, = struct.unpack("!H", self._stream.read(2))
            elif length == 127:
                length, = struct.unpack("!Q", self._stream.read(8))
            message += self._stream.read(length)
            if first & 0x80:
                return message


def connect(profile: Path) -> DevTools:
    port_file = profile / "DevToolsActivePort"
    deadline = time.monotonic() + TIMEOUT
    while not (port_file.exists() and port_file.read_text().count("\n")):
        if time.monotonic() > deadline:
            raise TimeoutError("the browser did not start")
        time.sleep(0.1)
    port = port_file.read_text().split("\n")[0]
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",
                                timeout=TIMEOUT) as response:
        return DevTools(json.load(response)["webSocketDebuggerUrl"])


def next_report(server: Server, site: str) -> dict[str, Any]:
    while True:
        report = server.reports.get(timeout=TIMEOUT)
        if report["host"].startswith(site):
            return report


def press_new_identity(devtools: DevTools) -> None:
    """Opens the menu's page in a background tab, so that it belongs to the active
    tab like the real menu, and presses the button."""
    target = devtools.call("Target.createTarget", url=MENU_URL,
                           background=True)["targetId"]
    session = devtools.call("Target.attachToTarget", targetId=target,
                            flatten=True)["sessionId"]
    deadline = time.monotonic() + TIMEOUT
    while not is_button_ready(devtools, session):
        if time.monotonic() > deadline:
            raise TimeoutError("the New identity button is missing or disabled")
        time.sleep(0.1)
    devtools.evaluate(session, "document.getElementById('newIdentity').click()")


def is_button_ready(devtools: DevTools, session: str) -> bool:
    try:
        return devtools.evaluate(session, """
            document.readyState === "complete" &&
            document.getElementById("newIdentity")?.disabled === false""")
    except DevToolsError:
        return False  # The menu was still replacing the empty page of the new tab.


def run(browser_path: Path) -> list[str]:
    """Returns what is wrong."""
    problems = []
    server = Server()
    with tempfile.TemporaryDirectory(prefix="oxygen-new-identity-",
                                     ignore_cleanup_errors=True) as directory:
        profile = Path(directory) / "profile"
        # Only Strong gives every identity a fingerprint of its own.
        write_profile(profile, ALL_ON, settings={"fingerprinting": {"level": STRONG}})
        browser = Browser(browser_path, profile, [server.url("site-b")],
                          ["--headless", "--remote-debugging-port=0"])
        try:
            devtools = connect(profile)
            other_site = next_report(server, "site-b")
            devtools.call("Target.createTarget", url=server.url("site-a"))
            before = next_report(server, "site-a")
            press_new_identity(devtools)
            after = next_report(server, "site-a")

            if kept := [name for name, value in after["found"].items() if value]:
                problems.append(f"the site recognized the user by: {', '.join(kept)}")
            if after["canvas"] == before["canvas"]:
                problems.append("the canvas fingerprint did not change")

            # Nothing happened to the other site: its tab still shows the page.
            devtools.call("Target.createTarget", url=server.url("site-b"))
            other_again = next_report(server, "site-b")
            if not (other_again["found"]["cookie"]
                    and other_again["found"]["localStorage"]):
                problems.append("another site lost its data")
            if other_again["canvas"] != other_site["canvas"]:
                problems.append("another site's fingerprint changed")
        finally:
            browser.close()
            remove_profile(profile)
            server.shutdown()
            server.server_close()
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browser", type=Path, default=DEFAULT_BROWSER)
    problems = run(parser.parse_args().browser)
    for problem in problems:
        print(f"FAIL  {problem}")
    if not problems:
        print("PASS  the hostile page saw a new user, and the other site was left alone")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
