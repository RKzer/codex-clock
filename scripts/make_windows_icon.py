"""Regenerate the Windows .ico from the PWA clock icon.

Uses uncompressed 32-bit BMP/DIB frames (not PNG-compressed frames) because
Windows shortcut icon resolution is more reliable with classic ICO frames.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PIL import Image

SIZES = (16, 24, 32, 48, 64, 128, 256)


def bmp_frame(image: Image.Image) -> bytes:
    image = image.convert("RGBA")
    width, height = image.size
    pixels = image.load()

    # XOR bitmap: bottom-up BGRA, 32-bit.
    xor = bytearray()
    for y in range(height - 1, -1, -1):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            xor += bytes((b, g, r, a))

    # AND mask: 1 bit per pixel, rows padded to 4 bytes, bottom-up.
    mask_row_bytes = ((width + 31) // 32) * 4
    mask = bytearray()
    for y in range(height - 1, -1, -1):
        row = bytearray(mask_row_bytes)
        for x in range(width):
            if pixels[x, y][3] == 0:
                row[x // 8] |= 0x80 >> (x % 8)
        mask += row

    header = struct.pack(
        "<IiiHHIIiiII",
        40,          # biSize
        width,       # biWidth
        height * 2,  # biHeight: XOR + AND
        1,           # biPlanes
        32,          # biBitCount
        0,           # biCompression = BI_RGB
        len(xor) + len(mask),
        0, 0, 0, 0,
    )
    return header + bytes(xor) + bytes(mask)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    source = root / "pwa" / "icons" / "icon-512.png"
    target = root / "pwa" / "icons" / "codex-clock.ico"
    image = Image.open(source).convert("RGBA")

    entries = []
    payloads = []
    offset = 6 + 16 * len(SIZES)
    for size in SIZES:
        frame = image.resize((size, size), Image.LANCZOS)
        payload = bmp_frame(frame)
        entries.append((size, len(payload), offset))
        payloads.append(payload)
        offset += len(payload)

    out = bytearray()
    out += struct.pack("<HHH", 0, 1, len(SIZES))
    for size, length, start in entries:
        out += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,
            size if size < 256 else 0,
            0, 0, 1, 32, length, start,
        )
    for payload in payloads:
        out += payload

    target.write_bytes(out)
    print(f"wrote {target} ({len(out)} bytes, BMP frames {SIZES})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
