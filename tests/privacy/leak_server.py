#!/usr/bin/env python3
# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""A local web server that stands in for the whole internet during privacy
tests and records every request it receives.

The browser under test is started with --host-resolver-rules mapping every
hostname to this server, so a request that a protection failed to stop shows
up in the log instead of leaving the machine. One port serves both plain HTTP
and HTTPS: the first byte of each connection tells a TLS handshake apart, and
TLS connections get a throwaway self-signed certificate (the browser runs with
--ignore-certificate-errors).

Pages are served from the `sites/` directory next to this file, by host:
`sites/<host>/<path>`, falling back to `sites/_default/<path>`. A few dynamic
paths exist for redirect tests; see `LeakHandler.do_GET`.
"""

from __future__ import annotations

import http.server
import json
import socket
import socketserver
import ssl
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

SITES_DIR = Path(__file__).with_name("sites")
OPENSSL = Path(r"C:\Program Files\Git\usr\bin\openssl.exe")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript",
    ".css": "text/css",
    ".png": "image/png",
    ".gif": "image/gif",
    ".json": "application/json",
}

# A 1x1 transparent GIF, returned for requests with no matching file so that
# tracking pixels and the like load "successfully" when they are not blocked.
PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000"
    "010001000002024401003b")


@dataclass(frozen=True)
class Request:
    time: float
    scheme: str
    method: str
    host: str
    path: str
    query: dict[str, list[str]]
    referer: str

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.host}{self.path}"


class LeakHandler(http.server.BaseHTTPRequestHandler):
    server: "LeakServer"
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass  # Requests are recorded in LeakServer.requests instead.

    def _record(self) -> tuple[str, str]:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        parts = urlsplit(self.path)
        self.server.record(Request(
            time=time.time(),
            scheme=getattr(self.connection, "oxygen_scheme", "http"),
            method=self.command,
            host=host,
            path=self.path,
            query=parse_qs(parts.query, keep_blank_values=True),
            referer=self.headers.get("Referer", ""),
        ))
        return host, parts.path

    def _send(self, status: int, body: bytes, content_type: str,
              headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        host, path = self._record()
        query = urlsplit(self.path).query

        # /redirect?to=<url>: a server-side redirect, for link-cleaning tests.
        if path == "/redirect":
            target = parse_qs(query).get("to", ["/"])[0]
            self._send(302, b"", "text/plain", {"Location": target})
            return

        for base in (SITES_DIR / host, SITES_DIR / "_default"):
            file = (base / path.lstrip("/")).resolve()
            if file.is_dir():
                file = file / "index.html"
            # Never serve anything outside sites/.
            if SITES_DIR.resolve() in file.parents and file.is_file():
                self._send(200, file.read_bytes(),
                           CONTENT_TYPES.get(file.suffix, "application/octet-stream"))
                return
        self._send(200, PIXEL, "image/gif")

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self._record()
        self._send(204, b"", "text/plain")


class LeakServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, ssl_context: ssl.SSLContext | None) -> None:
        super().__init__(("127.0.0.1", 0), LeakHandler)
        self._ssl_context = ssl_context
        self._lock = threading.Lock()
        self.requests: list[Request] = []

    @property
    def port(self) -> int:
        return self.server_address[1]

    def record(self, request: Request) -> None:
        with self._lock:
            self.requests.append(request)

    def clear(self) -> None:
        with self._lock:
            self.requests.clear()

    def snapshot(self) -> list[Request]:
        with self._lock:
            return list(self.requests)

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(10)
        try:
            first = sock.recv(1, socket.MSG_PEEK)
        except OSError:
            first = b""
        if first == b"\x16" and self._ssl_context:  # TLS handshake record.
            sock = self._ssl_context.wrap_socket(sock, server_side=True)
            sock.oxygen_scheme = "https"
        return sock, address

    def handle_error(self, request, client_address) -> None:
        pass  # Aborted or refused connections are expected while blocking.


def make_tls_context(workdir: Path) -> ssl.SSLContext | None:
    """A context with a fresh self-signed certificate, or None without openssl."""
    if not OPENSSL.exists():
        return None
    cert, key = workdir / "cert.pem", workdir / "key.pem"
    subprocess.run(
        [str(OPENSSL), "req", "-x509", "-newkey", "rsa:2048", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-days", "2",
         "-subj", "/CN=oxygen-leak-test"],
        check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    return context


def start_server() -> LeakServer:
    workdir = Path(tempfile.mkdtemp(prefix="oxygen-leak-"))
    server = LeakServer(make_tls_context(workdir))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    srv = start_server()
    print(f"Listening on 127.0.0.1:{srv.port}. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
            for req in srv.snapshot():
                print(json.dumps(req.__dict__))
            srv.clear()
    except KeyboardInterrupt:
        pass
