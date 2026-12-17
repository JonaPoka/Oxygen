#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Oxygen Browser — Pure Ring Icon & Windows/Chromium Asset Generator

Extracts the alpha-transparent Cupertino squircle from the chosen master render
(`branding/logo-options/renders/option_a_pure_ring.jpg`) using 720-angle radial
contour tracing + 4x supersampled anti-aliasing, and builds the complete suite
of Chromium PNGs and multi-resolution Windows `.ico` containers under
`branding/icons/`.
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
MASTER_RENDER = ROOT_DIR / "branding" / "logo-options" / "renders" / "option_a_pure_ring.jpg"
PURE_RING_SVG = ROOT_DIR / "branding" / "logo-options" / "vectors" / "option_a_pure_ring.svg"
ICONS_DIR = ROOT_DIR / "branding" / "icons"


def extract_clean_squircle(src_img: Image.Image, inset_px: float = 1.5) -> Image.Image:
    """
    Traces the outer dark squircle contour from outside-in across 720 angles,
    applies a 4x supersampled anti-aliased polygon mask, and crops cleanly to a
    padded square canvas suitable for Windows/macOS app icons.
    """
    rgb = src_img.convert("RGB")
    w, h = rgb.size
    px = rgb.load()
    cx, cy = w / 2.0, h / 2.0

    num_samples = 720
    radii: list[float] = []
    max_search_r = int(min(w, h) * 0.49)

    for i in range(num_samples):
        theta = (2.0 * math.pi * i) / num_samples
        dx, dy = math.cos(theta), math.sin(theta)
        hit = 300.0
        for r in range(max_search_r, 150, -1):
            x = int(round(cx + r * dx))
            y = int(round(cy + r * dy))
            r_c, g_c, b_c = px[x, y]
            if (r_c + g_c + b_c) / 3.0 < 112.0:
                hit = float(r)
                break
        radii.append(hit)

    # Symmetrize across 4 quadrants & smooth with a 7-tap circular window for
    # mathematical smoothness around all 4 corners.
    smoothed: list[float] = []
    half = num_samples // 2
    quarter = num_samples // 4
    for i in range(num_samples):
        # Average symmetric angles (theta, pi-theta, pi+theta, 2pi-theta)
        i1 = i % num_samples
        i2 = (half - i) % num_samples
        i3 = (half + i) % num_samples
        i4 = (-i) % num_samples
        sym_r = 0.25 * (radii[i1] + radii[i2] + radii[i3] + radii[i4])
        smoothed.append(sym_r)

    final_r: list[float] = []
    win = 4
    for i in range(num_samples):
        acc = sum(smoothed[(i + k) % num_samples] for k in range(-win, win + 1))
        final_r.append((acc / (2 * win + 1)) - inset_px)

    # 4x supersampled anti-aliased alpha mask
    ss = 4
    mask_hi = Image.new("L", (w * ss, h * ss), 0)
    draw_hi = ImageDraw.Draw(mask_hi)
    poly_pts = [
        (
            (cx + final_r[i] * math.cos(2.0 * math.pi * i / num_samples)) * ss,
            (cy + final_r[i] * math.sin(2.0 * math.pi * i / num_samples)) * ss,
        )
        for i in range(num_samples)
    ]
    draw_hi.polygon(poly_pts, fill=255)
    mask = mask_hi.resize((w, h), Image.Resampling.LANCZOS)

    rgba = rgb.convert("RGBA")
    rgba.putalpha(mask)

    # Crop tightly around the non-zero alpha bounding box, then place into a
    # clean square canvas with standard 6.25% breathing margin (32px at 512,
    # 64px at 1024) for large icons, and tight 2% margin for small 16-32px icons.
    bbox = mask.getbbox()
    assert bbox is not None
    cropped = rgba.crop(bbox)
    return cropped


def place_on_square(cropped: Image.Image, target_size: int, margin_ratio: float = 0.045) -> Image.Image:
    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    inner = max(1, int(round(target_size * (1.0 - 2.0 * margin_ratio))))
    # Preserve aspect ratio cleanly into inner x inner
    cw, ch = cropped.size
    scale = min(inner / cw, inner / ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = (target_size - nw) // 2
    oy = (target_size - nh) // 2
    canvas.alpha_composite(resized, (ox, oy))
    return canvas


def make_incognito_variant(cropped: Image.Image) -> Image.Image:
    """Creates a stealth darkened indigo-obsidian Pure Ring variant for Private windows."""
    r, g, b, a = cropped.split()
    rgb = Image.merge("RGB", (r, g, b))
    rgb = ImageEnhance.Brightness(rgb).enhance(0.72)
    rgb = ImageEnhance.Contrast(rgb).enhance(1.15)
    # Subtle cool midnight-indigo tint so Private taskbar icons are distinguishable at a glance
    px = rgb.load()
    w, h = rgb.size
    for y in range(h):
        for x in range(w):
            rv, gv, bv = px[x, y]
            px[x, y] = (
                min(255, int(rv * 0.88)),
                min(255, int(gv * 0.92)),
                min(255, int(bv * 1.12 + 8)),
            )
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


def make_mono_ring(size: int = 22) -> Image.Image:
    """Clean 4x supersampled monochrome white torus ring for product_logo_22_mono.png."""
    ss = 4
    hi = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(hi)
    pad = int(2.2 * ss)
    thick = int(3.4 * ss)
    draw.ellipse([pad, pad, size * ss - pad, size * ss - pad], outline=(255, 255, 255, 240), width=thick)
    return hi.resize((size, size), Image.Resampling.LANCZOS)


def make_wordmark_png(
    cropped: Image.Image, height: int, white_text: bool, fixed_width: int | None = None
) -> Image.Image:
    """Generates wordmark PNGs used in About/Version UI (`22px` and `32px`/`64px`)."""
    width = fixed_width if fixed_width is not None else int(round(height * 4.4))
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    icon = place_on_square(cropped, height, margin_ratio=0.04)
    canvas.alpha_composite(icon, (0, 0))

    draw = ImageDraw.Draw(canvas)
    font_size = int(round(height * 0.66))
    font = None
    for candidate in (
        r"C:\Windows\Fonts\SegUIVar.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if Path(candidate).exists():
            font = ImageFont.truetype(candidate, font_size)
            break
    if font is None:
        font = ImageFont.load_default()

    fill = (245, 245, 247, 255) if white_text else (29, 29, 31, 255)
    bbox = draw.textbbox((0, 0), "Oxygen", font=font)
    th = bbox[3] - bbox[1]
    ty = (height - th) // 2 - bbox[1]
    tx = int(round(height * 1.24))
    draw.text((tx, ty), "Oxygen", font=font, fill=fill)
    return canvas


def save_multi_size_ico(cropped: Image.Image, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    sizes = [256, 128, 64, 48, 32, 24, 16]
    frames = [
        place_on_square(cropped, sz, margin_ratio=(0.015 if sz <= 32 else 0.04))
        for sz in sizes
    ]
    frames[0].save(
        dst,
        format="ICO",
        sizes=[(sz, sz) for sz in sizes],
        append_images=frames[1:],
    )


def build_qa_sheet(cropped: Image.Image, out_path: Path) -> None:
    sheet = Image.new("RGBA", (880, 320), (240, 242, 245, 255))
    draw = ImageDraw.Draw(sheet)
    # Left panel: pure dark taskbar/dock (#141416)
    draw.rectangle([0, 0, 440, 320], fill=(20, 20, 22, 255))
    # Right panel: crisp light quartz (#F5F5F7)
    draw.rectangle([440, 0, 880, 320], fill=(245, 245, 247, 255))

    for base_x in (24, 464):
        x_cursor = base_x
        for sz, margin in ((192, 0.04), (64, 0.04), (32, 0.015), (16, 0.015)):
            ic = place_on_square(cropped, sz, margin_ratio=margin)
            y_pos = (320 - sz) // 2
            sheet.alpha_composite(ic, (x_cursor, y_pos))
            x_cursor += sz + 22

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)


def main() -> None:
    src = Image.open(MASTER_RENDER)
    cropped = extract_clean_squircle(src, inset_px=1.6)
    incog_cropped = make_incognito_variant(cropped)

    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    (ICONS_DIR / "win" / "tiles").mkdir(parents=True, exist_ok=True)
    (ICONS_DIR / "default_100_percent").mkdir(parents=True, exist_ok=True)
    (ICONS_DIR / "default_200_percent").mkdir(parents=True, exist_ok=True)
    (ICONS_DIR / "components_100_percent").mkdir(parents=True, exist_ok=True)
    (ICONS_DIR / "components_200_percent").mkdir(parents=True, exist_ok=True)

    # Master 1024 PNG
    place_on_square(cropped, 1024, margin_ratio=0.045).save(ICONS_DIR / "oxygen_icon_1024.png")

    # Standard Chromium PNG sizes
    for sz in (256, 128, 64, 48, 32, 24, 16):
        margin = 0.015 if sz <= 32 else 0.04
        img = place_on_square(cropped, sz, margin_ratio=margin)
        img.save(ICONS_DIR / f"product_logo_{sz}.png")

    # 100% and 200% DPI theme PNGs
    place_on_square(cropped, 16, margin_ratio=0.015).save(
        ICONS_DIR / "default_100_percent" / "product_logo_16.png"
    )
    place_on_square(cropped, 32, margin_ratio=0.015).save(
        ICONS_DIR / "default_100_percent" / "product_logo_32.png"
    )
    place_on_square(cropped, 32, margin_ratio=0.015).save(
        ICONS_DIR / "default_200_percent" / "product_logo_16.png"
    )
    place_on_square(cropped, 64, margin_ratio=0.03).save(
        ICONS_DIR / "default_200_percent" / "product_logo_32.png"
    )

    make_wordmark_png(cropped, 22, white_text=False).save(
        ICONS_DIR / "default_100_percent" / "product_logo_name_22.png"
    )
    make_wordmark_png(cropped, 22, white_text=True).save(
        ICONS_DIR / "default_100_percent" / "product_logo_name_22_white.png"
    )
    make_wordmark_png(cropped, 44, white_text=False).save(
        ICONS_DIR / "default_200_percent" / "product_logo_name_22.png"
    )
    make_wordmark_png(cropped, 44, white_text=True).save(
        ICONS_DIR / "default_200_percent" / "product_logo_name_22_white.png"
    )

    make_mono_ring(22).save(ICONS_DIR / "product_logo_22_mono.png")

    # Windows tiles
    place_on_square(cropped, 150, margin_ratio=0.08).save(ICONS_DIR / "win" / "tiles" / "Logo.png")
    place_on_square(cropped, 70, margin_ratio=0.06).save(ICONS_DIR / "win" / "tiles" / "SmallLogo.png")

    # Multi-resolution Windows .ico files
    for ico_name in ("chromium.ico", "app_list.ico", "chromium_doc.ico", "chromium_pdf.ico", "isolated.ico", "omnibox_everywhere.ico"):
        save_multi_size_ico(cropped, ICONS_DIR / "win" / ico_name)
    save_multi_size_ico(incog_cropped, ICONS_DIR / "win" / "incognito.ico")

    # Copy Pure Ring vector SVG as product_logo.svg and product_logo_animation.svg
    (ICONS_DIR / "product_logo.svg").write_bytes(PURE_RING_SVG.read_bytes())
    (ICONS_DIR / "product_logo_animation.svg").write_bytes(PURE_RING_SVG.read_bytes())

    # chrome://version wordmark logos (171x32 @ 100%, 342x64 @ 200%)
    make_wordmark_png(cropped, 32, white_text=False, fixed_width=171).save(
        ICONS_DIR / "components_100_percent" / "product_logo.png"
    )
    make_wordmark_png(cropped, 32, white_text=True, fixed_width=171).save(
        ICONS_DIR / "components_100_percent" / "product_logo_white.png"
    )
    make_wordmark_png(cropped, 64, white_text=False, fixed_width=342).save(
        ICONS_DIR / "components_200_percent" / "product_logo.png"
    )
    make_wordmark_png(cropped, 64, white_text=True, fixed_width=342).save(
        ICONS_DIR / "components_200_percent" / "product_logo_white.png"
    )

    qa_path = Path(r"O:\tmp\icon_qa_sheet.png")
    build_qa_sheet(cropped, qa_path)
    print(f"Generated complete Oxygen Pure Ring icon suite in {ICONS_DIR}")
    print(f"Wrote QA sheet to {qa_path}")


if __name__ == "__main__":
    main()
