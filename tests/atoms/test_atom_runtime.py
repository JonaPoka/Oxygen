# Copyright 2026 The Oxygen Browser Authors
# Use of this source code is governed by a BSD-style license that can be
# found in the LICENSE file.
"""Runs the Atoms of Oxygen in a real browser, and tries to get around their limits.

The browser opens a window and pages of a local server. DevTools looks into the
pages and into the hidden background parts.

  python tests/atoms/test_atom_runtime.py [--browser PATH] [--only NAME...]
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import os
import http.server
import json
import sys
import tempfile
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1] / "privacy"))
from browser import ALL_ON, DEFAULT_BROWSER, Browser, write_profile  # noqa: E402
from test_new_identity_button import (MENU_URL, DevTools,  # noqa: E402
                                      DevToolsError, connect)

TIMEOUT = 20
# The signed files of the official Atoms, as GitHub Pages serves them.
ATOMS = Path(os.environ.get("OXYGEN_ATOMS_REPO", r"E:\Oxygen-Atoms")) / "docs" / "atoms"
DOWNLOADS = {"/cat.png": "image/png", "/notes.pdf": "application/pdf",
             "/data.bin": "application/octet-stream"}


class Failed(Exception):
    pass


def expect(condition: object, problem: str) -> None:
    if not condition:
        raise Failed(problem)


class Server(http.server.ThreadingHTTPServer):
    """A page at every address, and some files to download. Remembers requests."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.requests: list[str] = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, site: str, path: str = "/") -> str:
        return f"http://{site}.localhost:{self.server_port}{path}"


class Handler(http.server.BaseHTTPRequestHandler):
    server: Server

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass

    def do_GET(self) -> None:  # noqa: N802
        self.server.requests.append(self.path)
        self.send_response(200)
        if mime := DOWNLOADS.get(self.path):
            self.send_header("Content-Type", mime)
            self.send_header("Content-Disposition",
                             f'attachment; filename="{self.path[1:]}"')
        else:
            self.send_header("Content-Type", "text/html")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(b"<!doctype html><title>Page</title><input id=text>"
                         if not mime else b"data")


def wait_for(read: Callable[[], Any], what: str, timeout: float = TIMEOUT) -> Any:
    deadline = time.monotonic() + timeout
    while True:
        with contextlib.suppress(DevToolsError, OSError):
            if value := read():
                return value
        if time.monotonic() > deadline:
            raise Failed(f"timed out waiting for {what}")
        time.sleep(0.1)


class Session:
    """A browser with some Atoms switched on."""

    def __init__(self, devtools: DevTools, server: Server, profile: Path,
                 downloads: Path) -> None:
        self.devtools, self.server = devtools, server
        self.profile, self.downloads = profile, downloads

    def targets(self) -> list[dict[str, Any]]:
        # Hidden pages are only listed on request. A tab is listed next to its page.
        return self.devtools.call("Target.getTargets", filter=[
            {"type": "tab", "exclude": True}, {}])["targetInfos"]

    def attach(self, target_id: str) -> str:
        return self.devtools.call("Target.attachToTarget", targetId=target_id,
                                  flatten=True)["sessionId"]

    def attach_url(self, part: str) -> str:
        target = wait_for(lambda: next((t for t in self.targets() if part in t["url"]),
                                       None), f"a page at {part}")
        session = self.attach(target["targetId"])
        wait_for(lambda: self.evaluate(session, "document.readyState === 'complete'"),
                 f"{part} to load")
        return session

    def open(self, url: str, background: bool = False) -> str:
        target = self.devtools.call("Target.createTarget", url=url,
                                    background=background)["targetId"]
        session = self.attach(target)
        wait_for(lambda: self.evaluate(session, "document.readyState === 'complete' && "
                                                "location.href !== 'about:blank'"), url)
        return session

    def evaluate(self, session: str, script: str) -> Any:
        return self.devtools.evaluate(session, script)

    def background(self, count: int = 1) -> list[str]:
        """The sessions of the Atoms' background parts, once their API is there."""
        def find() -> list[dict[str, Any]]:
            found = [t for t in self.targets() if t["url"].endswith("/background.html")]
            return found if len(found) == count else []
        sessions = [self.attach(t["targetId"])
                    for t in wait_for(find, f"{count} background parts")]
        for session in sessions:
            wait_for(lambda s=session: self.evaluate(s, "typeof oxygen === 'object'"),
                     "the oxygen interface")
        return sessions

    def settings(self, name: str) -> str:
        """Opens an Atom's settings page like a user."""
        page = self.open("about:blank#atoms")
        # DevTools may not create a tab with this address, but may go there.
        self.devtools.call("Page.navigate", page, url="chrome://atoms")
        wait_for(lambda: self.evaluate(page, f"""(() => {{
            const card = [...document.querySelectorAll('.atom')].find(
                card => card.querySelector('h3')?.textContent === '{name}');
            const link = [...(card?.querySelectorAll('button.link') || [])].find(
                button => button.textContent === 'Settings');
            link?.click();
            return !!link;
        }})()"""), f"the settings link of {name}")
        session = self.attach_url("/settings.html")
        wait_for(lambda: self.evaluate(session, "typeof oxygen === 'object'"),
                 "the settings page's interface")
        return session

    def tabs(self, session: str) -> list[dict[str, Any]]:
        return self.evaluate(session, "oxygen.tabs.query()")

    def tab(self, session: str, part: str) -> dict[str, Any]:
        return next((tab for tab in self.tabs(session) if part in tab["url"]), {})


@contextlib.contextmanager
def browser_with(executable: Path, *atoms: str,
                 storage: dict[str, dict[str, Any]] | None = None) -> Iterator[Session]:
    server = Server()
    with tempfile.TemporaryDirectory(prefix="oxygen-atoms-",
                                     ignore_cleanup_errors=True) as directory:
        profile, downloads = Path(directory) / "profile", Path(directory) / "downloads"
        downloads.mkdir()
        write_profile(profile, ALL_ON)
        preferences = profile / "Default" / "Preferences"
        prefs = json.loads(preferences.read_text(encoding="utf-8"))
        prefs["oxygen"]["atoms"] = {
            "enabled": list(atoms),
            "storage": {atom: {key: json.dumps(value) for key, value in values.items()}
                        for atom, values in (storage or {}).items()}}
        prefs["download"] = {"default_directory": str(downloads),
                             "prompt_for_download": False}
        preferences.write_text(json.dumps(prefs), encoding="utf-8")
        atoms_server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietFiles, directory=str(ATOMS)))
        threading.Thread(target=atoms_server.serve_forever, daemon=True).start()
        browser = Browser(executable, profile, [server.url("start")], [
            "--remote-debugging-port=0",
            f"--oxygen-atoms-url=http://127.0.0.1:{atoms_server.server_port}/"])
        try:
            yield Session(connect(profile), server, profile, downloads)
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            atoms_server.shutdown()
            atoms_server.server_close()


class QuietFiles(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


TESTS: dict[str, Callable[[Path], None]] = {}


def atom_test(function: Callable[[Path], None]) -> Callable[[Path], None]:
    TESTS[function.__name__] = function
    return function


@atom_test
def off_by_default(executable: Path) -> None:
    with browser_with(executable) as session:
        page = session.open("about:blank#atoms")
        session.devtools.call("Page.navigate", page, url="chrome://atoms")
        lists = """Object.fromEntries(['installed', 'available'].map(id => [id,
            [...document.querySelectorAll(`#${id} .atom h3`)].map(e => e.textContent)]))"""
        # The page gets the catalog when it opens.
        found = wait_for(lambda: (lambda f: f if len(f["available"]) == 7 else None)(
            session.evaluate(page, lists)), "the Atoms that can be downloaded")
        expect(found["installed"] == ["Reject cookie banners"],
               f"installed at first: {found['installed']}")
        expect(not any("oxygen-atom-" in t["url"] for t in session.targets()),
               "background parts run without Atoms")
        # Each card has a thumbnail and a banner, decoded by the browser.
        wait_for(lambda: session.evaluate(
            page, "[...document.querySelectorAll('.atom img')]"
                  ".filter(i => i.complete && i.naturalWidth).length") == 16,
                 "the pictures of all 8 Atoms")

        # "Get" downloads it and switches it on; the switch stops it again.
        card = """[...document.querySelectorAll('.atom')].find(card =>
            card.querySelector('h3').textContent === 'Daylight')"""
        session.evaluate(page, f"{card}.querySelector('.control button').click()")
        session.background(1)
        wait_for(lambda: session.evaluate(
            page, f"{card}?.querySelector('.switch')?.getAttribute('aria-checked')")
            == "true", "Daylight to be listed as installed")
        session.evaluate(page, f"{card}.querySelector('.switch').click()")
        wait_for(lambda: not any("oxygen-atom-" in t["url"] for t in session.targets()),
                 "the background part to stop")


@atom_test
def menu_link(executable: Path) -> None:
    with browser_with(executable) as session:
        menu = session.open("about:blank#menu", background=True)
        session.devtools.call("Page.navigate", menu, url=MENU_URL)
        wait_for(lambda: session.evaluate(
            menu, "document.readyState === 'complete' && "
                  "!!document.getElementById('atoms')"), "the Oxygen menu")
        session.evaluate(menu, "document.getElementById('atoms').click()")
        session.attach_url("chrome://atoms")


@atom_test
def permissions_hold(executable: Path) -> None:
    """Daylight may only change colors. Everything else must fail."""
    with browser_with(executable, "daylight") as session:
        atom, = session.background(1)

        def refused(script: str) -> bool:
            return session.evaluate(
                atom, f"({script}).then(value => !value || value === -1, () => true)")

        for script in ("oxygen.tabs.query()", "oxygen.tabs.open('https://a.example')",
                       "oxygen.tabs.close(1)", "oxygen.storage.set('a', 1)",
                       "oxygen.storage.get('a')", "oxygen.browser.run('new_tab')",
                       "oxygen.downloads.open(1)", "oxygen.downloads.show(1)",
                       "oxygen.programs.prepare('yt-dlp')",
                       "oxygen.programs.run('yt-dlp', [])",
                       "oxygen.programs.run('cmd', ['/c', 'echo'])",
                       "oxygen.programs.pick('tool')",
                       "oxygen.programs.folder('downloads')",
                       "oxygen.programs.showFile('C:\\\\Windows\\\\win.ini')",
                       "oxygen.theme.setColors({toolbar: 'red'})",
                       "oxygen.theme.setColors({nothing: '#102030'})"):
            expect(refused(script), f"not refused: {script}")
        memory = session.evaluate(atom, "oxygen.system.memory()")
        expect(memory["totalMb"] == 0, "it can read the PC's memory")

        # Without "network", nothing leaves, in any way that a page knows.
        session.server.requests.clear()
        url = session.server.url("leak", "/leak")
        session.evaluate(atom, f"fetch('{url}').catch(() => 0)")
        session.evaluate(atom, f"""new Promise(resolve => {{
            const image = new Image();
            image.onload = image.onerror = () => resolve();
            image.src = '{url}';
        }})""")
        session.evaluate(atom, f"""(() => {{
            const frame = document.createElement('iframe');
            frame.src = '{url}';
            document.body.append(frame);
            navigator.sendBeacon('{url}', 'x');
            open('{url}');
            const link = Object.assign(document.createElement('a'),
                                       {{href: '{url}', target: '_blank'}});
            document.body.append(link);
            link.click();
            const form = Object.assign(document.createElement('form'), {{action: '{url}'}});
            document.body.append(form);
            form.submit();
            location.href = '{url}';
        }})()""")
        time.sleep(2)
        expect("/leak" not in session.server.requests, "it reached a server")
        expect(session.evaluate(atom, "location.pathname") == "/_oxygen/background.html",
               "its page went elsewhere")


@atom_test
def pages_cannot_reach_atoms(executable: Path) -> None:
    with browser_with(executable, "resource-manager") as session:
        atom, = session.background(1)
        origin = session.evaluate(atom, "location.origin")
        page = session.open(session.server.url("web"))
        expect(session.evaluate(page, "typeof oxygen") == "undefined",
               "a page sees the oxygen interface")
        session.evaluate(page, f"""new Promise(resolve => {{
            const frame = document.createElement('iframe');
            frame.onload = () => resolve();
            setTimeout(resolve, 2000);
            frame.src = '{origin}/settings.html';
            document.body.append(frame);
        }})""")
        expect(not any(origin in t["url"] and "settings" in t["url"]
                       for t in session.targets()), "a page can frame an Atom's settings")
        with contextlib.suppress(DevToolsError):  # The page may be replaced.
            session.evaluate(page, f"void (location.href = '{origin}/settings.html')")
        time.sleep(1)
        expect(not any(origin in t["url"] and "settings" in t["url"]
                       for t in session.targets()), "a page can open an Atom's settings")


@atom_test
def resource_manager(executable: Path) -> None:
    settings = {"pauseAfter": 0, "suspendAfter": 0, "minFreePercent": 0, "maxLoaded": 2,
                "tabLimitMb": 0, "keepPinned": True,
                "sites": [{"site": "keep.localhost", "policy": "keep"}]}
    with browser_with(executable, "resource-manager",
                      storage={"resource-manager": {"settings": settings}}) as session:
        page = session.settings("Resource Manager")
        expect(session.evaluate(page, "document.querySelector('[name=maxLoaded]').value")
               == "2", "the settings page doesn't show the settings")
        for site in ("keep", "old"):
            session.open(session.server.url(site), background=True)
        wait_for(lambda: session.tab(page, "old.localhost"), "the tabs")
        expect(session.tab(page, "keep.localhost")["memoryKb"] >= 0, "no memory")
        tab = session.tab(page, "old.localhost")
        expect(session.evaluate(page, f"oxygen.tabs.freeze({tab['id']})"), "not paused")
        expect(session.tab(page, "old.localhost")["frozen"], "not shown as paused")
        active = next(tab for tab in session.tabs(page) if tab["active"])
        expect(not session.evaluate(page, f"oxygen.tabs.discard({active['id']})"),
               "it suspends the open tab")
        # The background part does its round at least once a minute.
        wait_for(lambda: session.tab(page, "old.localhost").get("discarded"),
                 "the old tab to be suspended", 75)
        expect(not session.tab(page, "keep.localhost")["discarded"],
               "a site on the list was suspended")


@atom_test
def file_system(executable: Path) -> None:
    rules = [{"type": "any", "site": "", "contains": "notes", "then": "",
              "folder": "From {site}", "name": "{name} sorted"},
             {"type": "pictures", "site": "", "contains": "", "then": "",
              "folder": "Pictures", "name": "{name}"}]
    with browser_with(executable, "file-system",
                      storage={"file-system": {"rules": rules}}) as session:
        atom, = session.background(1)

        def download(path: str) -> None:
            # A page may start only one download by itself.
            page = session.open(session.server.url("files"))
            session.evaluate(page, f"""Object.assign(document.createElement('a'),
                {{href: '{path}', download: ''}}).click()""")

        for path in DOWNLOADS:
            download(path)
        for name in ("Pictures/cat.png", "From files.localhost/notes sorted.pdf",
                     "data.bin"):
            wait_for((session.downloads / name).exists, name)

        # A decision can't leave the folder or change the type of a file.
        for attempt in ("../outside.bin", "C:/outside.bin", "data.exe", "data.bin:stream"):
            session.evaluate(atom, f"oxygen.downloads.onDecidePath(() => '{attempt}')")
            before = len(list(session.downloads.glob("data*.bin")))
            download("/data.bin")
            wait_for(lambda n=before: len(list(session.downloads.glob("data*.bin"))) > n,
                     f"the plain name instead of {attempt}")
        expect(not (session.downloads.parent / "outside.bin").exists(), "it got out")
        # Nor does an answer that never comes hold up a download.
        session.evaluate(atom, "oxygen.downloads.onDecidePath(() => new Promise(() => {}))")
        count = len(list(session.downloads.glob("data*.bin")))
        download("/data.bin")
        wait_for(lambda: len(list(session.downloads.glob("data*.bin"))) > count,
                 "a download without an answer")
        # Opening is for files that can't run.
        ids = session.evaluate(atom, "oxygen.downloads.open(99999)")
        expect(not ids, "it opens downloads that don't exist")


@atom_test
def automata(executable: Path) -> None:
    rules = [{"id": "1", "name": "News", "enabled": True,
              "when": {"type": "site_opens", "site": "news.localhost"},
              "then": [{"type": "workspace", "name": "Reading", "color": "green"},
                       {"type": "mute"}, {"type": "reading"}]},
             {"id": "2", "name": "Off", "enabled": False,
              "when": {"type": "site_opens", "site": ""}, "then": [{"type": "close"}]}]
    with browser_with(executable, "automata",
                      storage={"automata": {"rules": rules}}) as session:
        session.background(1)
        page = session.settings("Automata")
        expect(session.evaluate(page, "document.querySelectorAll('.rule').length") == 2,
               "the rules aren't shown")
        expect(session.evaluate(page, "document.querySelectorAll('.block').length") == 6,
               "the blocks aren't shown")
        session.open(session.server.url("other"))
        session.open(session.server.url("news"))
        tab = wait_for(lambda: (lambda t: t if t.get("muted") else None)(
            session.tab(page, "news.localhost")), "the news tab to be muted")
        expect(tab["group"] == "Reading", f"the group is {tab['group']!r}")
        expect(not session.tab(page, "other.localhost")["group"],
               "another site was put in the group")
        wait_for(lambda: any("read-anything" in t["url"] for t in session.targets()),
                 "reading mode")

        # Adding a block by hand saves it.
        session.evaluate(page, """(() => {
            const menu = [...document.querySelectorAll('select.menu')].find(
                menu => menu.options[0].text === 'Add a block');
            menu.value = 'pin';
            menu.dispatchEvent(new Event('change'));
        })()""")
        wait_for(lambda: session.evaluate(page, "oxygen.storage.get('rules').then("
                                                "rules => rules[0].then.at(-1).type)")
                 == "pin", "the new block to be saved")


@atom_test
def themes(executable: Path) -> None:
    with browser_with(executable, "theme-studio") as session:
        page = session.settings("Theme Studio")
        # The new tab page shows the browser's colors as CSS variables.
        colors = session.open("about:blank#colors")
        session.devtools.call("Page.navigate", colors, url="chrome://newtab")
        read = """new Promise((resolve, reject) => {
            const link = document.createElement('link');
            link.rel = 'stylesheet';
            link.href = `chrome://theme/colors.css?sets=ui,chrome&${Date.now()}`;
            link.onload = () => resolve(getComputedStyle(document.documentElement)
                .getPropertyValue('--color-toolbar').toLowerCase());
            link.onerror = reject;
            document.head.append(link);
        })"""

        def toolbar() -> str:
            return session.evaluate(colors, read) or ""

        session.evaluate(page, "oxygen.theme.setColors({toolbar: '#123456'})")
        wait_for(lambda: "#123456" in toolbar(), "the toolbar's new color")
        session.evaluate(page, "oxygen.theme.reset()")
        wait_for(lambda: "#123456" not in toolbar(), "the old color")


@atom_test
def background_restarts(executable: Path) -> None:
    with browser_with(executable, "resource-manager") as session:
        atom, = session.background(1)
        before = next(t for t in session.targets() if t["url"].endswith("/background.html"))
        with contextlib.suppress(DevToolsError, OSError):
            session.devtools.call("Page.enable", atom)
            session.devtools._send(json.dumps(  # It never answers.
                {"id": 0, "method": "Page.crash", "params": {},
                 "sessionId": atom}).encode())
        wait_for(lambda: any(t["url"].endswith("/background.html")
                             and t["targetId"] != before["targetId"]
                             for t in session.targets()), "a new background part", 30)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browser", type=Path, default=DEFAULT_BROWSER)
    parser.add_argument("--only", nargs="+", choices=TESTS, default=list(TESTS))
    args = parser.parse_args()
    failures = 0
    for name in args.only:
        try:
            TESTS[name](args.browser)
            print(f"PASS  {name}", flush=True)
        except Failed as problem:
            failures += 1
            print(f"FAIL  {name}: {problem}", flush=True)
        except Exception:
            failures += 1
            print(f"FAIL  {name}\n{traceback.format_exc()}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
