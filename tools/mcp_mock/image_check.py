"""Pure-stdlib check that a synthetic scan image actually shows something.

A blank sample (one flat colour) makes a vision-tier OCR step return nothing, and the
gap only shows once a real VL model reads it (CI factory smoke, HR-08 ``giay-thai-san.png``).
``selftest`` runs :func:`blank_png_reason` over every ``files/**/*.png`` so an image like
that fails the mock's own build.
"""
from __future__ import annotations

import struct
import zlib

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
#: bytes per pixel of an 8-bit, non-palette colour type
_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}
#: share of pixels that must differ from the dominant one ("there is ink on the page")
MIN_INK_FRACTION = 0.002


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


def _pixels(data: bytes) -> list[bytes]:
    if not data.startswith(_SIGNATURE):
        raise ValueError("not a PNG")
    pos, idat, header = len(_SIGNATURE), b"", None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    if header is None:
        raise ValueError("PNG without IHDR")
    width, height, depth, colour, _c, _f, interlace = header
    if depth != 8 or colour not in _CHANNELS or interlace:
        raise ValueError(f"unsupported PNG (depth {depth}, colour {colour}, "
                         f"interlace {interlace}); write 8-bit L/RGB/RGBA, non-interlaced")
    bpp = _CHANNELS[colour]
    stride = width * bpp
    raw = zlib.decompress(idat)
    rows: list[bytes] = []
    prev = bytearray(stride)
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if kind == 1:
                line[i] = (line[i] + a) & 0xFF
            elif kind == 2:
                line[i] = (line[i] + b) & 0xFF
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 0xFF
            elif kind == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 0xFF
        rows.append(bytes(line))
        prev = line
    return [row[x:x + bpp] for row in rows for x in range(0, stride, bpp)]


def blank_png_reason(data: bytes) -> str | None:
    """``None`` when the PNG shows content, else why it is blank (or unreadable)."""
    try:
        pixels = _pixels(data)
    except (ValueError, zlib.error, struct.error) as exc:
        return f"unreadable PNG: {exc}"
    if not pixels:
        return "empty PNG"
    counts: dict[bytes, int] = {}
    for p in pixels:
        counts[p] = counts.get(p, 0) + 1
    ink = 1 - max(counts.values()) / len(pixels)
    if ink < MIN_INK_FRACTION:
        return (f"blank image: {ink:.4%} of pixels differ from the background "
                f"(need ≥ {MIN_INK_FRACTION:.1%})")
    return None


__all__ = ["MIN_INK_FRACTION", "blank_png_reason"]
