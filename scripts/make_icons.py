"""Generate the PWA icons (run with a Python that has Pillow)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "pwa" / "icons"
SCALE = 4


def clock(size: int, *, maskable: bool = False) -> Image.Image:
    s = size * SCALE
    image = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    if maskable:
        draw.rectangle([0, 0, s, s], fill=(243, 237, 227, 255))
        margin = 0
        radius = 0
    else:
        margin = int(s * 0.05)
        radius = int(s * 0.22)
        draw.rounded_rectangle(
            [margin, margin, s - margin, s - margin],
            radius=radius,
            fill=(251, 247, 239, 255),
            outline=(226, 214, 197, 255),
            width=max(1, int(s * 0.008)),
        )

    center = s // 2
    ring = int(s * (0.29 if maskable else 0.31))
    width = max(2, int(s * 0.028))
    draw.ellipse(
        [center - ring, center - ring, center + ring, center + ring],
        outline=(191, 91, 61, 255),
        width=width,
    )

    inner = int(ring * 0.72)
    draw.ellipse(
        [center - inner, center - inner, center + inner, center + inner],
        outline=(232, 196, 180, 255),
        width=max(1, int(s * 0.012)),
    )

    hand = int(ring * 0.62)
    hand_width = max(2, int(s * 0.022))
    # 10:10-ish hands, rounded by drawing circles at the tips.
    for angle in (-90, -18):
        rad = math.radians(angle)
        x = center + int(math.cos(rad) * hand)
        y = center + int(math.sin(rad) * hand)
        draw.line([center, center, x, y], fill=(61, 55, 50, 255), width=hand_width)
        draw.ellipse(
            [x - hand_width // 2, y - hand_width // 2, x + hand_width // 2, y + hand_width // 2],
            fill=(61, 55, 50, 255),
        )

    dot = max(2, int(s * 0.026))
    draw.ellipse([center - dot, center - dot, center + dot, center + dot], fill=(191, 91, 61, 255))
    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    clock(512).save(OUT / "icon-512.png")
    clock(192).save(OUT / "icon-192.png")
    clock(512, maskable=True).save(OUT / "icon-maskable-512.png")
    print("wrote", *(str(p) for p in sorted(OUT.glob("*.png"))))


if __name__ == "__main__":
    main()
