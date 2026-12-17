<p align="center">
  <img src="branding/icons/ring/oxygen_ring_256.png" width="112" alt="Oxygen">
</p>

<h1 align="center">Oxygen</h1>

<p align="center">A calm, privacy-focused browser built on
<a href="https://github.com/ungoogled-software/ungoogled-chromium">ungoogled-chromium</a>.</p>

<p align="center">
<a href="https://github.com/JonaPoka/Oxygen/actions/workflows/build-windows.yml"><img src="https://github.com/JonaPoka/Oxygen/actions/workflows/build-windows.yml/badge.svg" alt="Windows build"></a>
</p>

> **Status:** early alpha, Windows only. The privacy switches in the Oxygen
> menu are saved but not enforced yet: ad blocking and fingerprinting
> protection are the next things being built.

## Download

Builds are published on the [Releases](https://github.com/JonaPoka/Oxygen/releases)
page: an installer (`..._installer_x64.exe`) and a portable zip. Windows
SmartScreen may warn about them because the builds aren't code-signed yet.

Releases come from GitHub Actions: pushing a `v*` tag builds Oxygen on
Windows and publishes it; the workflow can also be run by hand from the
Actions tab. Chromium is too big to compile within one GitHub job, so the
workflow chains up to 16 jobs and a build takes roughly a day.

Linux and macOS aren't supported yet. Oxygen's build scripts are Windows-only
for now, and macOS releases would also need an Apple Developer ID to sign and
notarize the app.

## What's inside

- **Frost design.** Obsidian Dark and Ceramic White themes, floating tabs, a
  centered address bar, and glass-and-ice accents instead of Chrome's blue.
- **A quiet new tab page.** The Oxygen ring and your bookmarks, nothing else.
- **First-run setup.** Pick a theme and a privacy-respecting search engine
  (DuckDuckGo, Brave Search, Startpage, Qwant, Mojeek, Ecosia), then import
  bookmarks, history and autofill from Chrome, Brave, Edge, Vivaldi, Opera or
  Firefox. Installed browsers are found automatically.
- **The Oxygen menu.** The ring next to the address bar opens per-site and
  global switches for ad blocking, tracker blocking, fingerprinting protection
  and tracking-link cleaning.
- **Oxygen all the way through.** The browser runs as `oxygen.exe`, internal
  pages show as `oxygen://settings` and friends, and the interface says Oxygen
  instead of Chrome. The user agent still reports Chrome, so websites keep
  working and Oxygen doesn't stand out to fingerprinting.
- **Everything ungoogled-chromium removes stays removed:** no Google services,
  no telemetry, no background requests to Google.

## How the repository works

Oxygen doesn't contain Chromium's ~30 GB source tree. It pins
[ungoogled-chromium-windows](https://github.com/ungoogled-software/ungoogled-chromium-windows)
as a submodule, and the build script downloads Chromium, applies
ungoogled-chromium's patches, then layers Oxygen on top:

| Path | What it holds |
| --- | --- |
| `patches/` | Oxygen's patch series (`series` lists the order): branding, UI, importer, privacy menu |
| `branding/` | Product name and logo assets; `scripts/apply_branding.py` copies them into the tree |
| `flags/oxygen.gn` | GN build flags added after upstream's |
| `pruning.oxygen.list`, `domain_substitution.oxygen.list` | Extra pruning and domain substitution |
| `scripts/` | Build, patch and packaging tools |
| `upstream/` | Pinned ungoogled-chromium-windows (and ungoogled-chromium) |

## Building on Windows

You need:

- Windows 10 or 11, x64, with 16 GB of RAM (32 GB recommended)
- About 100 GB free on an **NTFS** drive
- Visual Studio 2026 with *Desktop development with C++* and the ATL/MFC
  components
- Windows SDK 10.0.28000 with Debugging Tools
- Python 3.11 or newer, Git and 7-Zip

```powershell
git clone --recurse-submodules https://github.com/JonaPoka/Oxygen.git
cd Oxygen
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# Checks disk space, Visual Studio, the SDK and long-path support.
.\.venv\Scripts\python.exe scripts\doctor.py

# Downloads Chromium, applies all patches and builds. Takes hours.
.\.venv\Scripts\python.exe scripts\build.py --tarball --low-disk -j 14
```

The browser ends up in `build\src\out\Default\oxygen.exe`. After a change,
rebuild only what changed with:

```powershell
.\.venv\Scripts\python.exe scripts\build.py --stage compile --targets chrome -j 14
```

`scripts\package.py` makes the installer and a portable zip.

**exFAT drives:** Chromium's tree needs NTFS. On an exFAT drive,
`scripts\mount_build_disk.ps1` creates an expanding NTFS virtual disk next to
the repository and mounts it as `O:` (it asks for administrator rights), and
the scripts build there automatically.

## Changing Oxygen's patches

Edit files directly in `build\src`, then regenerate the patches:

```powershell
.\.venv\Scripts\python.exe scripts\export_patches.py
```

The exporter diffs each file against its pristine copy in
`build\tmp\orig_backup`. Before editing an upstream file for the first time,
copy it there at the same relative path and add it to the matching list in
`scripts\export_patches.py`. `scripts\patches.py status` shows which patches
are applied.

## License

Oxygen is released under the [BSD-3-Clause license](LICENSE), like Chromium
and ungoogled-chromium, whose code the patches modify.
