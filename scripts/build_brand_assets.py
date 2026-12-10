"""Build brand image assets from static/img/brand/vanpere-logo.png.

This script is the single generator for derived logo assets. The source PNG is
never modified. Run from the repository root:

    python scripts/build_brand_assets.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "static" / "img" / "brand"
SOURCE = BRAND / "vanpere-logo.png"

# Brand background used for tiles/share image (matches platform theme).
NAVY = (36, 59, 83, 255)       # #243B53
CREAM = (248, 246, 241, 255)   # #F8F6F1


def load_source() -> Image.Image:
    if not SOURCE.exists():
        raise SystemExit(f"Missing source logo: {SOURCE}")
    img = Image.open(SOURCE).convert("RGBA")
    return img


def trim_transparent(img: Image.Image, padding: int = 0) -> Image.Image:
    bbox = img.split()[-1].getbbox()
    if bbox is None:
        return img
    left, top, right, bottom = bbox
    left = max(0, left - padding)
    top = max(0, top - padding)
    right = min(img.width, right + padding)
    bottom = min(img.height, bottom + padding)
    return img.crop((left, top, right, bottom))


def fit(img: Image.Image, width: int, height: int) -> Image.Image:
    out = img.copy()
    out.thumbnail((width, height), Image.LANCZOS)
    return out


def fit_height(img: Image.Image, height: int) -> Image.Image:
    if img.height == 0:
        return img
    width = max(1, round(img.width * (height / img.height)))
    return img.resize((width, height), Image.LANCZOS)


def canvas(size: tuple[int, int], color: tuple[int, int, int, int]) -> Image.Image:
    return Image.new("RGBA", size, color)


def center_on(bg: Image.Image, fg: Image.Image) -> Image.Image:
    out = bg.copy()
    x = (out.width - fg.width) // 2
    y = (out.height - fg.height) // 2
    out.alpha_composite(fg, (x, y))
    return out


def rounded_tile(img: Image.Image, padding_ratio: float = 0.08, radius_ratio: float = 0.12,
                 bg: tuple[int, int, int, int] = CREAM) -> Image.Image:
    # Place logo on a rounded light tile so it is readable on dark backgrounds.
    side = max(img.width, img.height)
    pad = max(8, round(side * padding_ratio))
    tile_w = img.width + pad * 2
    tile_h = img.height + pad * 2
    radius = max(8, round(min(tile_w, tile_h) * radius_ratio))
    tile = Image.new("RGBA", (tile_w, tile_h), (0, 0, 0, 0))
    mask = Image.new("L", (tile_w, tile_h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, tile_w - 1, tile_h - 1], radius=radius, fill=255)
    color = Image.new("RGBA", (tile_w, tile_h), bg)
    tile.paste(color, (0, 0), mask)
    tile.alpha_composite(img, (pad, pad))
    return tile


def save_png(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG", optimize=True)


def save_webp(img: Image.Image, path: Path, quality: int = 90) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="WEBP", quality=quality, method=6)


def save_ico(img: Image.Image, path: Path, sizes: list[int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = []
    for s in sizes:
        frame = img.copy()
        frame.thumbnail((s, s), Image.LANCZOS)
        # ensure exact size on transparent canvas
        sq = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        sq.alpha_composite(frame, ((s - frame.width) // 2, (s - frame.height) // 2))
        frames.append(sq)
    frames[0].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[1:])


def make_mark_square(img: Image.Image, size: int, padding_ratio: float = 0.06) -> Image.Image:
    # The source is nearly square already; fit it into a square with padding.
    pad = max(1, round(size * padding_ratio))
    inner = size - pad * 2
    fitted = img.copy()
    fitted.thumbnail((inner, inner), Image.LANCZOS)
    sq = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sq.alpha_composite(fitted, ((size - fitted.width) // 2, (size - fitted.height) // 2))
    return sq


def make_maskable(img: Image.Image, size: int = 512) -> Image.Image:
    # Maskable icons need safe padding (logo inside central ~80%).
    safe = round(size * 0.76)
    fitted = img.copy()
    fitted.thumbnail((safe, safe), Image.LANCZOS)
    bg = Image.new("RGBA", (size, size), CREAM)
    bg.alpha_composite(fitted, ((size - fitted.width) // 2, (size - fitted.height) // 2))
    return bg


def make_social(img: Image.Image) -> Image.Image:
    # 1200x630 with logo centred on brand background.
    bg = Image.new("RGBA", (1200, 630), CREAM)
    # subtle navy border bottom for brand feel
    draw = ImageDraw.Draw(bg)
    draw.rectangle([0, 610, 1200, 630], fill=NAVY)
    fitted = img.copy()
    fitted.thumbnail((760, 420), Image.LANCZOS)
    bg.alpha_composite(fitted, ((1200 - fitted.width) // 2, (610 - fitted.height) // 2))
    return bg


def main() -> None:
    BRAND.mkdir(parents=True, exist_ok=True)
    src = load_source()
    print(f"Source: {SOURCE} ({src.width}x{src.height}, {src.mode})")

    # Horizontal/wide logo: keep full logo (it's nearly square but is the brand mark).
    # Provide 160px and 320px heights as requested.
    wide_160 = fit_height(src, 160)
    wide_320 = fit_height(src, 320)
    save_png(wide_160, BRAND / "vanpere-logo-wide.png")
    save_png(wide_320, BRAND / "vanpere-logo-wide-2x.png")
    save_webp(wide_160, BRAND / "vanpere-logo-wide.webp")
    save_webp(wide_320, BRAND / "vanpere-logo-wide-2x.webp")

    # Dark-background variant: logo on a light rounded tile (source is dark on light).
    wide_dark_160 = rounded_tile(wide_160, padding_ratio=0.10, radius_ratio=0.16, bg=CREAM)
    wide_dark_320 = rounded_tile(wide_320, padding_ratio=0.10, radius_ratio=0.16, bg=CREAM)
    save_png(wide_dark_160, BRAND / "vanpere-logo-wide-dark.png")
    save_png(wide_dark_320, BRAND / "vanpere-logo-wide-dark-2x.png")
    save_webp(wide_dark_160, BRAND / "vanpere-logo-wide-dark.webp")
    save_webp(wide_dark_320, BRAND / "vanpere-logo-wide-dark-2x.webp")

    # Square mark/icon sizes.
    for size in (32, 48, 64, 180, 192, 512):
        mark = make_mark_square(src, size)
        save_png(mark, BRAND / f"vanpere-mark-{size}.png")
        save_webp(mark, BRAND / f"vanpere-mark-{size}.webp")

    # Apple touch icon (180x180) - also save conventional name.
    apple = make_mark_square(src, 180)
    save_png(apple, BRAND / "apple-touch-icon.png")

    # Maskable 512.
    maskable = make_maskable(src, 512)
    save_png(maskable, BRAND / "vanpere-mark-512-maskable.png")

    # Favicon: ICO with 16,32,48 plus PNG.
    save_ico(src, BRAND / "favicon.ico", [16, 32, 48])
    save_png(make_mark_square(src, 32), BRAND / "favicon-32.png")
    save_png(make_mark_square(src, 16), BRAND / "favicon-16.png")

    # Social share image 1200x630.
    social = make_social(src)
    save_png(social, BRAND / "vanpere-social-1200x630.png")
    save_webp(social, BRAND / "vanpere-social-1200x630.webp")

    # Report generated files.
    files = sorted(p for p in BRAND.iterdir() if p.is_file())
    print(f"Generated {len(files)} files in {BRAND}:")
    for p in files:
        print(f"  {p.name:40s} {p.stat().st_size:>8} bytes")


if __name__ == "__main__":
    main()
