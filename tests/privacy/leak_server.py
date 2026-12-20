# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""A local web server that stands in for the whole internet during privacy
tests and records every request it receives.

The browser under test is started with --host-resolver-rules mapping every
hostname to this server, so a request that a protection failed to stop shows
up in the log instead of leaving the machine. One port serves both plain HTTP
and HTTPS: the first byte of each connection tells a TLS handshake apart, and
TLS connections get a throwaway self-signed certificate, which the browser is
told to trust (see make_certificate). TLS handshakes are recorded too, because merely
connecting to a tracker already tells it the user's IP address.

Pages are served from the `sites/` directory next to this file, by host:
`sites/<host>/<path>`, falling back to `sites/_default/<path>`. Anything else
gets a tiny image, so that an unblocked request succeeds. Pages report their
results by POSTing {"page": name, "data": ...} to https://report.example/.
See `LeakHandler.do_GET` for the paths that do something special.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import socket
import socketserver
import ssl
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

SITES_DIR = Path(__file__).with_name("sites")
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")
REPORT_HOST = "report.example"
# Client hints with the same value as navigator.deviceMemory.
MEMORY_HEADERS = ("Device-Memory", "Sec-CH-Device-Memory")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript",
    ".css": "text/css",
}

# A 1x1 transparent GIF, returned for requests with no matching file so that
# tracking pixels and the like load "successfully" when they are not blocked.
PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000"
    "010001000002024401003b")

# Added to the Sec-WebSocket-Key to accept a WebSocket (RFC 6455, 4.2.2).
WEBSOCKET_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


@dataclass(frozen=True)
class Request:
    method: str
    host: str
    path: str  # As sent by the browser, with the query string.
    headers: dict[str, str]  # With lowercase names.


@dataclass
class Log:
    """Everything the server saw since the last LeakServer.clear()."""
    requests: list[Request] = field(default_factory=list)
    handshakes: set[str] = field(default_factory=set)  # TLS server names.
    reports: dict[str, Any] = field(default_factory=dict)  # By page name.
    history: dict[str, int] = field(default_factory=dict)  # Visits by URL.

    def contacted(self) -> set[str]:
        """Hosts that learned about the browser, even if only by connecting."""
        return {r.host for r in self.requests} | self.handshakes

    def paths_for(self, host: str) -> list[str]:
        return [r.path for r in self.requests if r.host == host]


class LeakHandler(http.server.BaseHTTPRequestHandler):
    server: "LeakServer"
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass  # Requests are recorded in the server's log instead.

    def _record(self) -> str:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if host != REPORT_HOST:
            self.server.record(Request(
                self.command, host, self.path,
                {name.lower(): value for name, value in self.headers.items()}))
        return host

    def _send(self, status: int, body: bytes = b"",
              content_type: str = "text/plain",
              headers: dict[str, str] | None = None,
              cache_control: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("Access-Control-Allow-Origin", "*")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        host = self._record()
        path, query = urlsplit(self.path)[2:4]

        if self.headers.get("Upgrade", "").lower() == "websocket":
            self._accept_websocket()
        # /redirect?to=<url>: a server-side redirect.
        elif path == "/redirect":
            self._send(302, headers={"Location": parse_qs(query)["to"][0]})
        # A site that insists on its own click ID. A browser that keeps removing
        # it would be redirected forever.
        elif path == "/landing/sticky" and "gclid=" not in query:
            self._send(302, headers={"Location": f"{path}?gclid=sticky"})
        # Answers when the browser should quit; see sites/tabs.example.
        elif path == "/close-when-done":
            self.server.wait_until_done()
            self._send(204)
        elif path.lstrip("/") in self.server.json_files:
            data = self.server.json_files[path.lstrip("/")]
            self._send(200, json.dumps(data).encode(), "application/json")
        elif path == "/probe.html":  # Asks for the memory size in later requests.
            self._send_file(SITES_DIR / "_default" / "probe.html",
                            {"Accept-CH": ", ".join(MEMORY_HEADERS)})
        # The same script for every host and query, which may be cached for a day.
        elif path == "/cached/storage.js":
            file = SITES_DIR / "_default" / "cached_storage.js"
            self._send(200, file.read_bytes(), "text/javascript",
                       cache_control="max-age=86400")
        # Every page below /landing/ is the same one, so that tests can tell
        # their navigations apart by path.
        elif path.startswith("/landing/"):
            self._send_file(SITES_DIR / "_default" / "landing.html")
        else:
            self._send_site_file(host, path)

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self) -> None:  # noqa: N802
        host = self._record()
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if host == REPORT_HOST:
            report = json.loads(body)
            self.server.add_report(report["page"], report["data"])
            self._send(204)
        elif self.path.startswith("/landing/"):
            self._send_file(SITES_DIR / "_default" / "landing.html")
        else:
            self._send(200, body)  # Echoed, to check that uploads arrive whole.

    def _send_site_file(self, host: str, path: str) -> None:
        for base in (SITES_DIR / host, SITES_DIR / "_default"):
            file = (base / path.lstrip("/")).resolve()
            if file.is_dir():
                file = file / "index.html"
            # Never serve anything outside sites/.
            if SITES_DIR.resolve() in file.parents and file.is_file():
                self._send_file(file)
                return
        self._send(200, PIXEL, "image/gif")

    def _send_file(self, file: Path, headers: dict[str, str] | None = None) -> None:
        self._send(200, file.read_bytes(),
                   CONTENT_TYPES.get(file.suffix, "application/octet-stream"), headers)

    def _accept_websocket(self) -> None:
        key = self.headers["Sec-WebSocket-Key"] + WEBSOCKET_GUID
        accept = base64.b64encode(hashlib.sha1(key.encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.write(b"\x81\x02hi")  # One text message.
        self.connection.recv(1024)  # Until the page closes the socket.
        self.close_connection = True


class LeakServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    # Browsers open many connections at once; the default backlog of 5 is short.
    request_queue_size = 128

    def __init__(self, certificate: Certificate, json_files: dict[str, Any]) -> None:
        """`json_files` are served on every host, by file name."""
        super().__init__(("127.0.0.1", 0), LeakHandler)
        self.json_files = json_files
        self._tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._tls.load_cert_chain(certificate.pem)
        self._tls.sni_callback = self._on_tls_handshake
        self._changed = threading.Condition()
        self._done = threading.Event()
        self._log = Log()
        self._last_activity = time.monotonic()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self) -> int:
        return self.server_address[1]

    def clear(self) -> None:
        """Starts a new log, for a new browser session."""
        with self._changed:
            self._log = Log()
        self._done.clear()

    def finish(self) -> None:
        """Tells the browser's start page that it may close everything."""
        self._done.set()

    def wait_until_done(self) -> None:
        self._done.wait(timeout=600)

    def record(self, request: Request) -> None:
        with self._changed:
            self._log.requests.append(request)
            self._note_activity()

    def add_report(self, page: str, data: Any) -> None:
        with self._changed:
            self._log.reports[page] = data
            self._note_activity()

    def wait_for_reports(self, pages: set[str], timeout: float,
                         is_browser_running: Callable[[], bool],
                         quiet: float = 0.5) -> Log:
        """Waits until every page has reported and requests have stopped.

        The quiet period catches requests a page cannot wait for, such as
        sendBeacon(). Returns the log as it is if time runs out or the browser
        exits.
        """
        deadline = time.monotonic() + timeout
        with self._changed:
            while time.monotonic() < deadline and is_browser_running():
                if pages <= self._log.reports.keys():
                    silence = time.monotonic() - self._last_activity
                    if silence >= quiet:
                        break
                    self._changed.wait(quiet - silence)
                else:
                    self._changed.wait(0.5)
            return self._log

    def finish_request(self, request: socket.socket, client_address) -> None:
        # Runs on the connection's own thread: browsers open spare connections
        # that stay silent, and waiting for one must not hold up the others.
        request.settimeout(30)
        if request.recv(1, socket.MSG_PEEK) == b"\x16":  # A TLS handshake.
            with self._tls.wrap_socket(request, server_side=True) as tls_socket:
                super().finish_request(tls_socket, client_address)
        else:
            super().finish_request(request, client_address)

    def handle_error(self, request, client_address) -> None:
        pass  # Aborted or refused connections are expected while blocking.

    def _on_tls_handshake(self, tls_socket, server_name, context) -> None:
        if server_name and server_name != REPORT_HOST:
            with self._changed:
                self._log.handshakes.add(server_name.lower())
                self._note_activity()

    def _note_activity(self) -> None:
        self._last_activity = time.monotonic()
        self._changed.notify_all()


def redirect_path(target: str) -> str:
    """The path that makes any host of this server redirect to `target`."""
    return f"/redirect?to={quote(target, safe='')}"


@dataclass(frozen=True)
class Certificate:
    pem: Path  # The certificate and its key.
    spki_hash: str  # For --ignore-certificate-errors-spki-list.


def make_certificate(directory: Path) -> Certificate:
    """A self-signed certificate. Browsers that are told its key's hash trust it,
    and then cache responses as usual, which they don't with ignored errors."""
    key, cert, pem = (directory / n for n in ("key.pem", "cert.pem", "both.pem"))
    subprocess.run(
        [str(OPENSSL), "req", "-x509", "-newkey", "rsa:2048", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-days", "2",
         "-subj", "/CN=oxygen-leak-test"],
        check=True, capture_output=True)
    pem.write_bytes(key.read_bytes() + cert.read_bytes())
    public_key = subprocess.run(
        [str(OPENSSL), "pkey", "-in", str(key), "-pubout", "-outform", "DER"],
        check=True, capture_output=True).stdout
    return Certificate(pem, base64.b64encode(hashlib.sha256(public_key).digest()).decode())
