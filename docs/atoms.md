# Oxygen Atoms

Atoms add features to Oxygen. Unlike extensions, they can also change the browser
itself: its tabs, colors and downloads, and even start programs. Oxygen's own
features use them too: YouTube ad blocking is part of "Block ads".

This page explains how Atoms work, how Oxygen keeps them safe, and how to write
one.

## For users

Open **oxygen://atoms**, or choose **Customize** and then **Atoms** in the Oxygen
menu. The page lists:

- **Atoms of Oxygen.** They come with the browser and are part of it. Only "Reject
  cookie banners" is on from the start; see the table below.
- **Installed.** Atoms that you installed from a file and allowed.
- **From folders.** Atoms that you load while writing them, in developer mode.
- **Not running.** Atoms that Oxygen found in its folder but that you didn't
  install through this page, or that changed since you allowed them. They never
  run. Remove them if you don't know them.

The Atoms of Oxygen:

| Atom | What it does |
| --- | --- |
| Reject cookie banners | Rejects optional cookies for you. Never accepts. |
| Resource Manager | Pauses tabs that you left, then suspends them to free memory, with limits and rules for sites. Never touches tabs that play, are in a call or hold text you typed. |
| File System | Sorts downloads into folders below your downloads folder, renames them and opens them in your apps. |
| Automata | Runs blocks of actions when something happens: a site opens, a tab plays sound, a download finishes, a time comes. |
| YouTube Downloader | Adds a download button to YouTube. It runs [yt-dlp](https://github.com/yt-dlp/yt-dlp), which it downloads with [ffmpeg](https://ffmpeg.org) and [deno](https://deno.com) when you first use it (about 190 MB). |
| Theme Studio | Colors every part of the browser, with a live preview. |
| Midnight, Daylight | A dark blue theme, and colors that follow the time of day. |

Download only videos that you may download.

To install an Atom, choose **Install from file…** and pick its `.oxatom` file.
Oxygen shows, in a dialog of its own, what the Atom can do, which sites it runs
on, and the key it was signed with. It only runs once you choose **Yes**.

Atoms from outside Oxygen don't run in incognito windows.

## How Oxygen keeps Atoms safe

An Atom can change the pages it runs on, so Oxygen makes sure that only Atoms you
chose run, and only as you saw them:

- **Signed.** An `.oxatom` file carries an Ed25519 signature over every file it
  contains. A changed byte breaks it.
- **Allowed by you, for exactly this content.** Your approval names the Atom, the
  key that signed it and the hash of its content. A different version, even from
  the same publisher, needs your approval again. A version signed with another
  key is refused until you remove the old one.
- **Approvals can't be faked by editing files.** They carry a MAC made with a key
  that Windows encrypts for your account on this PC (DPAPI). Editing the profile,
  or copying it to another PC, doesn't approve anything. The same protects
  developer mode.
- **Checked on every start.** Installed Atoms are verified each time they load.
  An Atom that changed on disk stops and is listed under "Not running".
- **Dropping files does nothing.** Oxygen never runs an Atom just because it is
  in its folder. Installing only works through the Atoms page and a file dialog,
  and the final question comes from a dialog of the browser, which the page can't
  answer.
- **Atoms of Oxygen are compiled into the browser** with their hashes, so files
  next to it can't change them.
- **Limited.** An Atom can use only what its `atom.json` asks for. The browser
  checks every call, and takes the Atom from the address of its page, not from
  what the page says. Oxygen shows these permissions before you allow the Atom,
  with a warning first if it runs programs.
- **Programs are pinned.** An Atom names each program with the SHA-256 of its
  content. Oxygen refuses a download that differs, and checks the file again,
  locked against changes, before each start. It starts programs directly,
  without a shell, and ends them with the browser. Programs that you choose on
  your PC yourself, in a file dialog, may update and so have no pinned content.
- **Isolated.** A script runs in an isolated world unless it asks for the page's
  own one, and each Atom gets a world of its own. Atoms only run on the sites
  their manifest names.

Allowing an Atom that **runs programs** means trusting it like any program that
you install: what it starts has the same rights as you.

What this can't stop: a program that already runs as your Windows user can
change any file you can, including Oxygen itself, and can use your DPAPI key.
Atoms are protected against being slipped in or changed behind your back, not
against malware that already controls your account.

## Writing an Atom

An Atom is a folder with an `atom.json` and the files it names:

```
dark-pages/
  atom.json
  dark.css
  fix.js
```

```json
{
  "format": 1,
  "id": "dark-pages",
  "name": "Dark pages",
  "version": "1.0.0",
  "description": "Gives news sites a dark background.",
  "scripts": [
    {
      "file": "fix.js",
      "sites": ["example.com", "news.example.org"],
      "world": "isolated",
      "run_at": "document_end",
      "all_frames": false
    }
  ],
  "styles": [
    {"file": "dark.css", "sites": ["example.com"], "all_frames": true}
  ]
}
```

### atom.json

| Key | Meaning |
| --- | --- |
| `format` | Always `1`. |
| `id` | 3 to 64 lowercase letters, digits and `-`. Stays the same across versions. |
| `name` | 1 to 64 characters. |
| `version` | Up to four numbers, like `1.2.0`. |
| `description` | Optional, up to 300 characters. |
| `scripts` | Up to 20 scripts, see below. |
| `styles` | Up to 20 style sheets, see below. |

| `theme` | Colors for parts of the browser, see [Themes](#themes). |
| `background` | A `.js` module that runs while the Atom is on, see [The background part](#the-background-part). |
| `options` | A `.html` page for settings. The Atoms page links to it. |
| `assets` | Up to 50 more files that these two load: `.js`, `.css`, `.html`, `.json`, `.svg`, `.png`. |
| `permissions` | What the background part and the settings page may use. |
| `programs` | Up to 5 programs to download and run, see [Programs](#programs). |

An Atom needs a script, a style, a theme or a background part. Unknown keys are
errors, so a typo can't make a setting silently disappear.

Each script:

| Key | Meaning |
| --- | --- |
| `file` | A `.js` file in the folder. Paths use `/`, letters, digits, `-` and `_`. |
| `sites` | 1 to 50 host names. `example.com` also covers its subdomains; `"*"` means every http(s) site. |
| `world` | `isolated` (default): the script shares only the DOM with the page. `main`: it runs with the page's own scripts and can change what they see. Oxygen warns users about `main`. |
| `run_at` | `document_start` (before any script of the page), `document_end` (once the document is parsed) or `document_idle` (default, after loading). |
| `all_frames` | `true` to also run in frames, `false` (default) for the top-level page only. |

Each style has `file` (a `.css` file), `sites` and `all_frames`. Styles are
added when the document starts.

### Themes

```json
"theme": {"frame": "#0B1020", "toolbar": "#161E36", "toolbar_text": "#E4E9F7"}
```

The parts are `frame`, `frame_inactive`, `toolbar`, `toolbar_text`,
`toolbar_icon`, `tab_text`, `tab_inactive`, `tab_inactive_text`, `omnibox`,
`omnibox_text`, `bookmarks_text`, `ntp_background`, `ntp_text` and `accent`.
Parts that you leave out keep the colors of the user's theme. A theme needs no
other file. To change colors while the browser runs, use `oxygen.theme`.

### The background part

`background` is a JavaScript module in a hidden page of its own. It starts with
the browser and stops when the Atom is switched off. Each Atom has its own origin
and process, so it costs memory like a small tab: use one only if you need it.
Chromium slows down timers in hidden pages to about one a minute, so prefer events.

The background part and the settings page have the `oxygen` interface. Load
scripts of the settings page with `type="module"`, so that it is there when they
start. `/_oxygen/page.css` gives the page the look of Oxygen.

| Call | Permission |
| --- | --- |
| `storage.get(key)`, `storage.set(key, value)`, `storage.remove(key)` | `storage` |
| `tabs.query()` | `tabs` |
| `tabs.onEvent((type, tab) => …)`: `created`, `activated`, `updated`, `removed` | `tabs` |
| `tabs.open(url, {active})`, `tabs.activate(id)`, `tabs.close(id)` | `tabs` |
| `tabs.discard(id)`, `tabs.freeze(id, frozen)`, `tabs.mute(id, muted)`, `tabs.pin(id, pinned)`, `tabs.zoom(id, factor)` | `tabs` |
| `tabs.group(id, name, color)`, `tabs.focusGroup(windowId, name)` | `tabs` |
| `system.memory()` | `tabs` |
| `theme.setColors({part: color})`, `theme.reset()` | `theme` |
| `browser.run(command, tabId)`: `reading_mode`, `new_tab`, `new_window`, `reload`, `fullscreen`, `tab_search` | `browser` |
| `downloads.onDecidePath(download => path)` | `downloads` |
| `downloads.onEvent(download => …)`, `downloads.open(id)`, `downloads.show(id)` | `downloads` |
| `programs.prepare(name, onProgress)`, `programs.run(name, args, {folder, onOutput})`, `programs.stop(id)` | `programs` |
| `programs.pick(name)`, only from the settings page | `programs` |
| `programs.folder(which)`, `programs.showFile(path)` | `programs` or `downloads` |
| `pages.onMessage((message, sender) => reply)` | none |

All but the listeners return promises. Some limits:

- Storage holds up to 256 kB of JSON per Atom.
- Incognito tabs are never listed, and the open tab is never suspended.
- `onDecidePath` returns a path below the downloads folder, like
  `Pictures/cat.png`, or nothing. It can't change the file's type, and has
  3 seconds to answer.
- `downloads.open` opens pictures, sound, video, PDF and text only.
- Without the `network` permission, these pages can't reach any server: not with
  `fetch`, images or frames, nor by going to another address. With it, they can
  connect to https addresses.

### Talking to pages

Scripts in an **isolated** world can send messages to the background part:

```js
// In the page:
const answer = await oxygen.sendMessage({type: 'start', video: 'abc'});

// In the background part:
oxygen.pages.onMessage(({type, video}, {tabId, url}) => {
  return {state: 'started'};
});
```

Messages and answers are JSON, up to 1 MB. The answer is `null` if there is none
within a minute. The page's own scripts don't see `oxygen`, but they share the
page with yours: check `event.isTrusted` before acting on a click, and treat what
you read from a page as untrusted in the background part.

### Programs

```json
"permissions": ["programs"],
"programs": [
  {
    "name": "tool",
    "url": "https://example.com/tool-1.2.zip",
    "sha256": "<SHA-256 of the download, uppercase>",
    "extract": "tool-1.2/bin/tool.exe",
    "file_sha256": "<SHA-256 of tool.exe, uppercase>"
  }
]
```

Leave out `extract` and `file_sha256` if the download is the program itself. Use
addresses of exact versions: a "latest" address breaks the Atom with the next
release.

```js
const path = await oxygen.programs.prepare('tool');
const {id, exit} = await oxygen.programs.run('tool', ['--fast', input], {
  folder: 'downloads',  // or 'data', a folder of the Atom
  onOutput: line => console.log(line),
});
console.log('It ended with', await exit);
```

`prepare` downloads the program if it is missing or changed. Arguments go to the
program one by one, without a shell. Put `--` before values from pages, so that
they can't become options.

### Signing and packing

`scripts/oxygen_atom.py` needs only Python:

```powershell
python scripts\oxygen_atom.py keygen my-key.txt
python scripts\oxygen_atom.py pack dark-pages --key my-key.txt
python scripts\oxygen_atom.py verify dark-pages-1.0.0.oxatom
```

`keygen` makes your signing key and prints how Oxygen will show it. Keep the key
file private and backed up: updates of your Atoms must be signed with it, and
whoever has it can sign in your name. `pack` writes a signed `.oxatom` file, and
`verify` checks one.

### Developer mode

While you write an Atom, you don't need to sign it:

1. In oxygen://atoms, switch on **Developer mode** and confirm.
2. Choose **Load folder…** and pick your Atom's folder.
3. After changing files, choose **Reload** on its card. Until then the changed
   Atom doesn't run, so that nothing else can change it unnoticed.

To debug a background part, start Oxygen with `--remote-debugging-port=9222` and
inspect the page that ends in `/_oxygen/background.html` from another Chromium
browser.

Switching developer mode off removes the folders' approvals.

### The .oxatom format

A JSON object with exactly these keys:

```json
{
  "oxygen_atom": 1,
  "manifest": "<the text of atom.json>",
  "files": {"dark.css": "<base64>", "fix.js": "<base64>"},
  "publisher_key": "<base64 of the 32-byte Ed25519 public key>",
  "signature": "<base64 of the 64-byte signature>"
}
```

The signature covers `"OxygenAtomSignature/1"`, a zero byte, and the content
digest: SHA-256 of `"OxygenAtom/1\n"`, the uppercase hex SHA-256 of the manifest
and a newline, then for each file in byte order of its path: the path, a space,
the uppercase hex SHA-256 of the file and a newline. Files must be exactly those
that the manifest names. A file is at most 8 MB.
