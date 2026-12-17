# Oxygen Patch Overlay

Oxygen maintains its customizations as a clean Quilt-compatible patch series applied **on top of** `ungoogled-chromium` and `ungoogled-chromium-windows`. This keeps Oxygen decoupled from the ~30 GB Chromium source tree and makes rebasing onto new Chromium security releases straightforward.

## Directory Layout

- `series` — Ordered list of patch files to apply.
- `branding/` — Product name, icons, installer branding, `chrome://version` strings.
- `privacy/` — Hardened default preferences, fingerprinting protections, network isolation, telemetry/ping removal beyond upstream.
- `ui/` — Browser chrome, New Tab Page, settings UI, privacy controls.

## Guidelines

- Always keep LF (`\n`) line endings in `.patch` and `series` files (enforced by `.gitattributes`).
- Verify or apply Oxygen patches against `build/src` using:
  ```powershell
  .\.venv\Scripts\python.exe scripts\patches.py status
  .\.venv\Scripts\python.exe scripts\patches.py apply
  ```
