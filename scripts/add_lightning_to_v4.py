#!/usr/bin/env python3
"""v4 Pharos logo + gold lightning bolts."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend/public/alexandria-logo-v4.png"
OUTS = [
    ROOT / "frontend/public/alexandria-logo.png",
    ROOT / "frontend/android/app/src/main/assets/public/alexandria-logo.png",
]

GOLD = (240, 196, 24, 255)
GOLD_BRIGHT = (255, 230, 120, 255)
GOLD_DARK = (201, 148, 18, 255)


def filled_bolt(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]]) -> None:
    draw.polygon(points, fill=GOLD_DARK)
    inset = [(x + (256 - x) * 0.06, y + (256 - y) * 0.04) for x, y in points]
    draw.polygon(inset, fill=GOLD)
    core = [(x + (256 - x) * 0.12, y + (256 - y) * 0.08) for x, y in points]
    draw.polygon(core, fill=GOLD_BRIGHT)


def main() -> None:
    img = Image.open(SRC).convert("RGBA")
    w, h = img.size
    cx = w / 2

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Main lightning in lantern
    filled_bolt(
        draw,
        [
            (cx + 6, h * 0.252),
            (cx - 14, h * 0.298),
            (cx + 4, h * 0.298),
            (cx - 18, h * 0.352),
            (cx + 22, h * 0.318),
            (cx + 2, h * 0.318),
            (cx + 12, h * 0.278),
        ],
    )

    # Small bolt on tower
    filled_bolt(
        draw,
        [
            (cx + 8, h * 0.418),
            (cx - 2, h * 0.448),
            (cx + 10, h * 0.448),
            (cx - 4, h * 0.488),
            (cx + 16, h * 0.468),
        ],
    )

    result = Image.alpha_composite(img, overlay)
    for out in OUTS:
        out.parent.mkdir(parents=True, exist_ok=True)
        result.convert("RGB").save(out, "PNG", optimize=True)
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
