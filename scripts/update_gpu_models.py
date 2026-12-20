#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Graphics Card List Updater

Updates the graphics cards that fingerprinting protection picks from. Downloads the
model names that driver makers publish with the PCI device IDs, and groups the cards
like Dawn (WebGPU) does, because pages can ask for that group. Writes
gpu_model_list.inc in the Chromium tree; run export_patches.py afterwards.

    python scripts/update_gpu_models.py [--source-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Iterator, NamedTuple

DEFAULT_CHROMIUM = Path("O:/src")
GPU_INFO = "third_party/dawn/src/dawn/gpu_info.json"
OUTPUT = ("third_party/blink/renderer/platform/fingerprinting_protection/"
          "gpu_model_list.inc")
SOURCES = {
    "amdgpu.ids": "https://gitlab.freedesktop.org/mesa/drm/-/raw/main/data/amdgpu.ids",
    "nvidia_readme.md": "https://raw.githubusercontent.com/NVIDIA/"
                        "open-gpu-kernel-modules/main/README.md",
    "iris_pci_ids.h": "https://gitlab.freedesktop.org/mesa/mesa/-/raw/main/"
                      "include/pci_ids/iris_pci_ids.h",
    "pci.ids": "https://raw.githubusercontent.com/pciutils/pciids/master/pci.ids",
}

# Only models whose Windows driver uses the same name. Workstation cards, variants
# for few buyers and generic names ("Intel(R) UHD Graphics") are left out.
AMD_DESKTOP = re.compile(r"AMD Radeon RX \d{4}( XT| XTX| GRE)?")
AMD_LAPTOP = re.compile(r"AMD Radeon RX \d{4}[MS]( XT)?")
AMD_INTEGRATED = re.compile(r"AMD Radeon \d{3}M Graphics")
NVIDIA = re.compile(r"NVIDIA GeForce (GTX \d{3,4}|RTX (?!2050)\d{4})( Ti)?( SUPER)?"
                    r"( [346]GB)?( Laptop GPU)?")
INTEL = re.compile(r"Intel\(R\) (UHD Graphics 7\d0|Arc\(TM\) [AB]\d{3}(M?) Graphics)")


class Model(NamedTuple):
    name: str
    device_id: int
    kind: str  # "desktop", "laptop" or "integrated".


def by_strength(model: Model) -> tuple[int, str, int]:
    """RTX 4060, RTX 4060 Ti, RTX 4070, ..."""
    return int(re.findall(r"\d{3,4}", model.name)[0]), model.name, model.device_id


def amd_models(ids: str) -> Iterator[Model]:
    for match in re.finditer(r"^([0-9A-F]{4}),\s*[0-9A-F]+,\s*(.+?)\s*$", ids, re.M):
        for pattern, kind in ((AMD_DESKTOP, "desktop"), (AMD_LAPTOP, "laptop"),
                              (AMD_INTEGRATED, "integrated")):
            if pattern.fullmatch(match[2]):
                yield Model(match[2], int(match[1], 16), kind)


def nvidia_models(readme: str, pci_ids: str) -> Iterator[Model]:
    section = re.search(r"^10de  .*\n((?:[\t#].*\n)+)", pci_ids, re.M)[1]
    chips = dict(re.findall(r"^\t([0-9a-f]{4})  (\w+)", section, re.M))
    for match in re.finditer(r"^\| (NVIDIA .+?)\s*\| ([0-9A-F]{4})\s*\|", readme, re.M):
        name, device_id = match[1], match[2]
        # Chips for laptops end in M, as in AD107M. Some have the name of a desktop
        # card, so the name alone doesn't tell.
        is_laptop = chips.get(device_id.lower(), "").endswith("M")
        if NVIDIA.fullmatch(name) and is_laptop == name.endswith("Laptop GPU"):
            yield Model(name, int(device_id, 16), "laptop" if is_laptop else "desktop")
    # The readme starts with Turing, but older cards are still common.
    for match in re.finditer(r"^\t([0-9a-f]{4})  G[MP]\d{3} \[(GeForce GTX [^]]+)\]$",
                             section, re.M):
        if NVIDIA.fullmatch(name := "NVIDIA " + match[2]):
            yield Model(name, int(match[1], 16), "desktop")


def intel_models(header: str) -> Iterator[Model]:
    for match in re.finditer(r'^CHIPSET\(0x(\w+), \w+, "[^"]*", "([^"]+)"', header,
                             re.M):
        name = re.sub(r" \([^()]* GT[^()]*\)$", "", match[2]).replace("(tm)", "(TM)")
        if found := INTEL.fullmatch(name):
            yield Model(name, int(match[1], 16), "laptop" if found[2] else "desktop")


def architecture(vendor_info: dict, device_id: int) -> str | None:
    """What WebGPU calls the generation of a card."""
    # Masks with more bits are exceptions from the others.
    for block in sorted(vendor_info["devices"],
                        key=lambda block: -int(block["mask"], 16).bit_count()):
        for name, ids in block["architecture"].items():
            if any(device_id & int(block["mask"], 16) == int(value, 16)
                   for value in ids):
                return name
    return None


def read_sources(source_dir: Path | None) -> dict[str, str]:
    if source_dir:
        return {name: (source_dir / name).read_text(encoding="utf-8") for name in SOURCES}
    result = {}
    for name, url in SOURCES.items():
        with urllib.request.urlopen(url, timeout=60) as response:
            result[name] = response.read().decode("utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chromium", type=Path, default=DEFAULT_CHROMIUM)
    parser.add_argument("--source-dir", type=Path,
                        help="use the files in here instead of downloading them")
    args = parser.parse_args()

    sources = read_sources(args.source_dir)
    vendors = json.loads((args.chromium / GPU_INFO).read_text(encoding="utf-8"))["vendors"]
    groups: dict[str, set[Model]] = defaultdict(set)
    for vendor, models in {
            "AMD": amd_models(sources["amdgpu.ids"]),
            "Nvidia": nvidia_models(sources["nvidia_readme.md"], sources["pci.ids"]),
            "Intel": intel_models(sources["iris_pci_ids.h"])}.items():
        for model in models:
            if generation := architecture(vendors[vendor], model.device_id):
                groups[f"{vendor} {generation}, {model.kind}"].add(model)
    # A card that is alone has none to be mistaken for.
    groups = {title: models for title, models in sorted(groups.items())
              if len({model.name for model in models}) > 1}

    lines = ["// Generated by scripts/update_gpu_models.py in the Oxygen repository.",
             "// Each group is sorted by strength."]
    for number, (title, models) in enumerate(groups.items()):
        lines.append(f"// {title}.")
        lines += [f'{{{number}, "{model.name}", 0x{model.device_id:04X}}},'
                  for model in sorted(models, key=by_strength)]
    output = args.chromium / OUTPUT
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{sum(map(len, groups.values()))} cards in {len(groups)} groups: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
