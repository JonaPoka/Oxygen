# Oxygen Browser

**Oxygen** is a privacy-focused desktop web browser built as a clean, modular overlay on top of [ungoogled-chromium](https://github.com/ungoogled-software/ungoogled-chromium) and [ungoogled-chromium-windows](https://github.com/ungoogled-software/ungoogled-chromium-windows).

Rather than checking a ~30 GB Chromium source tree directly into Git, Oxygen maintains an overlay architecture (GN flags, Quilt patch series, branding assets, extra binary pruning, and domain substitution lists) layered over pinned upstream submodules. This keeps the repository lightweight (< 50 MB) and makes rebasing onto new Chromium security updates fast and predictable.

## Repository Layout

```text
E:\OxygenBrowser\
├── branding\                       # Oxygen product branding metadata & future icons/assets
│   └── BRANDING
├── flags\
│   └── oxygen.gn                   # Oxygen GN build flags (overrides upstream flags)
├── patches\                        # Quilt-compatible patch overlay applied after upstream
│   ├── series                      # Ordered list of Oxygen patches
│   ├── branding\                   # Product identity, installer, UI strings
│   ├── privacy\                    # Hardened defaults, anti-fingerprinting, network isolation
│   └── ui\                         # Browser UI & privacy controls
├── scripts\
│   ├── mount_build_disk.ps1        # Creates/mounts the 4 KB NTFS build VHDX at O:\
│   ├── doctor.py                   # Pre-flight disk space, NTFS & toolchain readiness check
│   ├── build.py                    # Staged build orchestrator (with C: protection & --low-disk)
│   ├── patches.py                  # Apply, verify, reverse, or inspect Oxygen patches
│   └── package.py                  # Package Oxygen installer (.exe) and portable (.zip)
├── upstream\
│   └── ungoogled-chromium-windows\ # Pinned upstream Windows & core ungoogled-chromium submodules
├── domain_substitution.oxygen.list # Additional Oxygen domain substitutions
├── pruning.oxygen.list             # Additional Oxygen binary pruning rules
└── oxygen_version.txt              # Oxygen release version
```

## Quick Start

All scripts run using the local Python 3.12 virtual environment on `E:` (`.venv`) and automatically redirect `TEMP`, `TMP`, `PIP_CACHE_DIR`, and `CARGO_HOME` to `E:\OxygenBrowser\build\tmp` so `C:` is never filled during builds.

### 1. Mount NTFS Build Disk (`O:\`) & Check Environment

Because `E:\` is formatted as `exFAT` (128 KB clusters), Oxygen stores the Chromium source and Ninja build directory inside a dynamically-expanding **4 KB NTFS `.vhdx`** (`E:\OxygenBrowser\build\oxygen_ntfs.vhdx`) mounted at `O:\`. Re-run `mount_build_disk.ps1` after a Windows reboot to re-attach `O:\`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\mount_build_disk.ps1
.\.venv\Scripts\python.exe scripts\doctor.py
```

### 2. Fetch, Patch, Configure, and Compile

- **Space-optimized build (`~75–85 GB` peak on `E:`)** — uses the `0.91 GB` lite tarball (`chrome_pgo_phase=0`), skips unused x86/arm64 Rust downloads, and purges `build\download_cache` before compilation:
  ```powershell
  .\.venv\Scripts\python.exe scripts\build.py --tarball --low-disk -j 14
  ```

- **Full PGO official build (`~95–115 GB` peak on `E:`)**:
  ```powershell
  .\.venv\Scripts\python.exe scripts\build.py -j 14
  ```

- **Incremental development stages** (after initial `--stage prepare` and `--stage configure`):
  ```powershell
  # Re-generate out\Default\args.gn after editing flags\oxygen.gn:
  .\.venv\Scripts\python.exe scripts\build.py --stage configure --tarball

  # Fast incremental compile of chrome.exe only:
  .\.venv\Scripts\python.exe scripts\build.py --stage compile --targets chrome -j 14
  ```

### 3. Package Portable `.zip` & Installer `.exe`

```powershell
.\.venv\Scripts\python.exe scripts\package.py
```
