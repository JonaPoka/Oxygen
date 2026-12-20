# Oxygen Atoms

Atoms add features to Oxygen. Oxygen's own features use them too: YouTube ad
blocking is part of "Block ads", and "Reject cookie banners" is the first Atom
that you can switch on and off yourself.

This page explains how Atoms work, how Oxygen keeps them safe, and how to write
one.

## For users

Open **oxygen://atoms**. The page lists:

- **Atoms of Oxygen.** They come with the browser and are part of it. You can
  switch the visible ones off.
- **Installed.** Atoms that you installed from a file and allowed.
- **From folders.** Atoms that you load while writing them, in developer mode.
- **Not running.** Atoms that Oxygen found in its folder but that you didn't
  install through this page, or that changed since you allowed them. They never
  run. Remove them if you don't know them.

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
- **Isolated.** A script runs in an isolated world unless it asks for the page's
  own one, and each Atom gets a world of its own. Atoms only run on the sites
  their manifest names.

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

An Atom needs at least one script or style. Unknown keys are errors, so a typo
can't make a setting silently disappear.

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

## Coming next

Atoms will get a background part with an `oxygen` interface into the browser,
for tabs, downloads, the browser's look and starting programs. Each of these
abilities will be declared in `atom.json`, checked by the browser on every use,
and shown to users before they allow an Atom.
