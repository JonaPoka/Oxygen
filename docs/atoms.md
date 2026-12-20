# Oxygen Atoms

Atoms add features to Oxygen. Unlike extensions, they can also change the browser
itself: its tabs, colors and downloads, and even start programs. Oxygen's own
features use them too: YouTube ad blocking is part of "Block ads".

This page explains how Atoms work, how Oxygen keeps them safe, and how to write
one.

## For users

Open **oxygen://atoms**, or choose **Customize** and then **Atoms** in the Oxygen
menu. The page lists:

- **Installed.** Atoms that are on this PC. "Reject cookie banners" comes with the
  browser and is on from the start.
- **More from Oxygen.** Official Atoms that **Get** downloads from the
  [Oxygen Atoms repository](https://github.com/JonaPoka/Oxygen-Atoms).
- **From folders.** Atoms that you load while writing them, in developer mode.
- **Not running.** Atoms that Oxygen found in its folder but that you didn't
  install through this page, or that changed since you allowed them. They never
  run. Remove them if you don't know them.

The official Atoms:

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
- **Official Atoms are signed with Oxygen's own key**, which is built into the
  browser and never put on GitHub. They update once a day, never to an older
  version, and an update that asks for more waits for you. **Update Atoms
  automatically** switches this off. The two Atoms that come with the browser
  are compiled into it with their hashes.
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

The guide to writing Atoms, with the full `oxygen` interface, is the wiki of the
[Oxygen Atoms repository](https://jonapoka.github.io/Oxygen-Atoms/). The official
Atoms and the tool to sign Atoms are there too.
