# Building Oxygen

Oxygen is maintained as a set of patches, not as a copy of the Chromium source
tree. The build script downloads Chromium, applies the ungoogled-chromium
patches, then applies Oxygen's changes on top. Building is currently supported
on Windows only.

## Requirements

- Windows 10 or 11 (x64) with 16 GB of RAM; 32 GB is recommended
- About 100 GB of free space on an NTFS drive
- Visual Studio 2026 with *Desktop development with C++* and the ATL/MFC
  components
- Windows SDK 10.0.28000 with Debugging Tools
- Python 3.11 or newer, Git and 7-Zip

## Build

```powershell
git clone --recurse-submodules https://github.com/JonaPoka/Oxygen.git
cd Oxygen
py -3 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# Check disk space, Visual Studio, the Windows SDK and long-path support
.\.venv\Scripts\python.exe scripts\doctor.py

# Download the sources, apply the patches and build
.\.venv\Scripts\python.exe scripts\build.py --tarball --low-disk
```

A full build takes several hours. The result is
`build\src\out\Default\oxygen.exe`. Use `-j` to limit the number of parallel
jobs if the machine runs out of memory.

To rebuild after a change:

```powershell
.\.venv\Scripts\python.exe scripts\build.py --stage compile --targets chrome
```

To create the installer and the portable archive, run `scripts\package.py`.

### Building on an exFAT drive

Chromium's source tree requires NTFS. On other file systems,
`scripts\mount_build_disk.ps1` creates an expanding NTFS virtual disk and
mounts it as `O:`, which the build scripts then use in place of `build\`. The
script requests administrator rights.

## Repository layout

| Path | Contents |
| --- | --- |
| `patches/` | Oxygen's changes to Chromium; `series` defines the order |
| `branding/` | Product name, icons and logos |
| `filters/` | Ad and tracker filter lists, copied into the source tree by `scripts/apply_filters.py` |
| `flags/oxygen.gn` | Build flags added to the upstream configuration |
| `pruning.oxygen.list`, `domain_substitution.oxygen.list` | Additions to the upstream pruning and domain substitution lists |
| `scripts/` | Build, patch and packaging tools |
| `tests/` | Automated tests |
| `upstream/` | Pinned ungoogled-chromium-windows submodule |

## Changing a patch

Patches are edited in the Chromium source tree and exported from it. Register
each file with its patch **before** editing it, so that the original is kept for
comparison:

```powershell
.\.venv\Scripts\python.exe scripts\export_patches.py track ui/example.patch chrome/browser/example.cc
```

Once the change is complete, regenerate the patches:

```powershell
.\.venv\Scripts\python.exe scripts\export_patches.py
```

`scripts\patches.py status` shows which patches are applied to the source tree.

## Automated builds

Pushing a `v*` tag starts the
[Windows build workflow](../.github/workflows/build-windows.yml), which compiles
Oxygen and publishes a pre-release. The workflow can also be started manually
from the Actions tab. Because Chromium exceeds the time limit of a single GitHub
Actions job, the build runs as a chain of jobs and can take more than a day.
