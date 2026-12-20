# Privacy tests

Three suites check Oxygen's protections (ad and tracker blocking,
tracking-link cleaning, fingerprinting protection, and the per-site switch):

| Suite | Where it runs | Costs |
| --- | --- | --- |
| [Local suite](#local-suite): `run_privacy_tests.py` | Offline, headless, about 20 seconds | Nothing |
| [Oxygen menu](#the-oxygen-menu): `test_oxygen_menu.py` | Offline, in a visible window, a few seconds | Nothing |
| [New identity button](#the-new-identity-button): `test_new_identity_button.py` | Offline, headless, a few seconds | Nothing |

All use only the Python standard library. Run them from the repository root with
the project's virtual environment.

## Local suite

```powershell
.\.venv\Scripts\python.exe tests\privacy\run_privacy_tests.py
```

| Option | Meaning |
| --- | --- |
| `--browser PATH` | Browser to test. Default: `O:\src\out\Default\oxygen.exe` |
| `--only PATTERN...` | Run only the checks that match, for example `--only "links/*" "blocking/tracker-by-*"` |
| `--jobs N` | Browsers running at the same time (default 2). Each has its own server and port |
| `--self-test` | Switch every protection off and require all protection checks to fail (see below) |

The suite needs Git for Windows, whose `openssl.exe` makes the throwaway TLS
certificate.

### How it works

Each *run* starts the browser headless with a fresh profile whose four switches and
exempt sites are written into its `Preferences` file. `--host-resolver-rules` sends
every hostname to a local server on the run's own port (`leak_server.py`), which
serves the pages in `sites/` and records every request and every TLS handshake. A
request in that log is a request that would have left the machine, and a handshake
alone already gives a tracker the user's IP address. Test pages report what they
see by posting it to `https://report.example/`. A run ends when every page has
reported and requests have stopped; a page that never reports fails its checks
after 60 seconds.

*Checks* (`blocking_checks.py`, `link_checks.py`, `fingerprinting_checks.py`,
`identity_checks.py`) read
the logs of one or more runs, so many checks share one browser start. Each result
is one of:

- **PASS**: the behaviour is right.
- **FAIL**: it is wrong. The reason is printed. A reason that starts with
  "broken test" (a page never finished, a run crashed) says nothing about the
  browser; one crashed run fails only the checks that need it.
- **SKIP**: it could not be tested on this machine, with the reason. A skip is
  never a pass. Example: WebGL checks skip when headless WebGL is unavailable.

Checks come in two kinds. **Protection** checks need a working protection, so they
must fail on a browser without one. **Controls** guard against breaking websites or
making Oxygen easy to spot, and must pass on any browser. `--self-test` runs
everything with all protections switched off and fails unless every protection
check fails, every control passes and no test is broken. That proves that the protection checks are
able to fail.

### What is checked

**Blocking**: trackers are subdomains of `hotjar.com` (`||hotjar.com^$third-party`
in EasyPrivacy), one subdomain per way of contacting them, so the log shows which
ways got through.

- Ads and trackers on a news page, each switch on its own.
- A tracker reached by script, stylesheet, image, iframe, fetch, fetch with
  keepalive, XHR, `sendBeacon`, prefetch and WebSocket; by a first-party URL that
  redirects to it (script, image, iframe, fetch); from a dedicated, blob and shared
  worker (fetch, `importScripts`, WebSocket) and a service worker; from a
  third-party frame, a `srcdoc` frame and an `about:blank` frame.
- Exempting a site lets everything through on it, including its frames and
  workers. Exempting an embedded site does not exempt it inside other sites.
- Controls: a tracker company's own site still opens; script CDNs, web fonts,
  reCAPTCHA, hCaptcha, Turnstile, Stripe, PayPal, the site's own subdomains and
  harmless redirects load; uploads arrive whole; allowed WebSockets work; blocked
  requests fail quickly instead of hanging.

**Link cleaning**, on main-frame navigations to `shop.example`:

- Click IDs (`fbclid`, `gclid`, `msclkid`, ...) and `utm_*` parameters never reach
  the server, whether the URL is opened from the command line, clicked on another
  site, or added by a redirect. The page sees the clean URL too.
- Other parameters keep their order, repeats, empty values and encoding, and the
  fragment stays.
- Controls: lookalike names (`my_fbclid`, `utmost`, a URL inside a parameter) are
  kept; form POSTs and subresources are untouched; a site that keeps putting its
  click ID back, by redirect or by script, still opens; with the switch off or the site exempt, URLs are
  unchanged.

**Fingerprinting**: `sites/_default/probe.js` reads canvas 2D, WebGL, audio, the
analyser's waveform and spectrum, `hardwareConcurrency`, `deviceMemory` and fonts
(through `measureText`, layout and `@font-face local()`) in the page, in a
dedicated, shared and service worker, and the same in a third-party frame, on
`site-a.example` and `site-b.example`.

- Every hash differs, in every context, between the two sites, between two browser
  sessions of the same profile (with the identity lifetime set to one session), for one third-party frame under two different
  top-level sites, and from an unprotected browser.
- `hardwareConcurrency` and `deviceMemory` stay real at the Standard level (a
  control).
- No installed font outside the browser's own list of Windows fonts, read from
  `third_party/blink/renderer/platform/fingerprinting_protection/windows_fonts.cc`,
  may be visible anywhere.
- Controls: repeated reads, reads in pieces and every read path
  (`getImageData`, `toDataURL`, `toBlob`, `VideoFrame`, `getChannelData`,
  `copyFromChannel`) agree within a site and session; the page and its workers
  agree; solid and blank canvases and WebGL clears read back exactly; silence stays
  silent; noise is at most one level per color channel and 5 millionths of an
  audio sample; the `Device-Memory` header matches `navigator.deviceMemory`; the
  fonts every Windows PC has still work; protected functions still look native;
  the user agent, platform, client hints and other request headers are the same
  with protection on and off; with the switch off or the site exempt, everything
  equals an unprotected browser.

**New identity and settings**: a run can
restart the browser with the same profile, and `--oxygen-new-identity=<url>` or
`=all` makes the new session start with a new identity. `sites/_default/storage.js`
stores a cookie (a partitioned one when embedded), local storage, an IndexedDB
database, a cache, a service worker and a cacheable script, on the site itself and
in a third-party frame.

- A new identity for site A deletes all of this on A and for the third party under
  A, and changes A's canvas, WebGL and audio hashes. "All" does so for every site.
- With the lifetime "until reset", hashes stay the same in a plain restart.
- With the canvas, audio or fonts switch off, the other surfaces stay protected.
- Controls: everything survives a plain restart; site B keeps its data (except for
  the HTTP cache, which can only be emptied as a whole) and its hashes; fonts,
  history and a notification permission stay; a switched-off surface is real; a
  profile without any Oxygen settings behaves like an unprotected browser; a new
  identity changes neither data nor fingerprint while the protection is off.
- Not covered: the session storage of open tabs, which no restart keeps anyway.

**Levels**: Standard hides added fonts and changes nothing else. Strong also draws
canvas text like another real device would, and shows another memory size, screen and
touch support. Scripts, style sheets, request headers, workers and new blank frames of
a site all agree on them. They survive a restart and change with a new identity.
Neither level adds noise.

**Languages**: the optional fonts and voices that Windows has for some languages are
only visible to users of these languages. That includes the fonts that the browser
picks itself, in pages, workers and SVG images. Checks whose fonts or voices are not
installed are skipped. To run them all, add for example Japanese, Hebrew, Korean and
Amharic, and the speech of another language, in the Windows settings.

### The New identity button

The local suite asks for a new identity at startup, when no page is open. This
test presses the real button in the Oxygen menu while a page is open that keeps
writing its identifier back, also while it is being closed:

```powershell
.\.venv\Scripts\python.exe tests\privacy\test_new_identity_button.py
```

It presses the button through DevTools and only uses a page of its own.

### The Oxygen menu

```powershell
.\.venv\Scripts\python.exe tests\privacy\test_oxygen_menu.py
```

Presses the button in the toolbar several times, through UI Automation, so it needs
neither the mouse nor the focus. The menu has to open and close every time, list what
was blocked on the page, and show the new site after the tab went to another one.

**YouTube and Atoms** (`atom_checks.py`): a stand-in YouTube page schedules ads in
its page data, in API answers read with `fetch().json()` and with `JSON.parse()`,
and in feed items. With "Block ads" on, all of them are gone while the video data
stays, data that doesn't come from YouTube is left alone, and the replaced
functions still look built in. With ad blocking off, or paused for youtube.com,
the ads stay. Cookie banners of OneTrust, Cookiebot, a plain banner and one that
appears late are rejected by "Reject cookie banners"; a "Decline" button outside
any banner is never clicked, and nothing happens with the Atom switched off.

