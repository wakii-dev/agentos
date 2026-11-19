"""Pixel size of a PNG / JPEG from its header — a measured image quality signal.

Spec document-image-read R-4: a workflow judges "ảnh kém chất lượng" from a number
(the long edge in pixels against its own threshold), not from what a model could not
read. Only the header is parsed (``struct``, no decoder, no new dependency — Pillow is
not a declared dependency of the services image); a broken or unknown image is
``{"width": None, "height": None}``, never an error (the read step decides what a
missing size means).
"""
from __future__ import annotations

import struct

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
#: JPEG start-of-frame markers that carry the frame size (baseline, progressive,
#: lossless, arithmetic). C4 (DHT), C8 (JPG) and CC (DAC) are not frames.
_JPEG_SOF = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                       0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
#: Markers with no length field (TEM, RST0–7, SOI).
_JPEG_STANDALONE = frozenset({0x01, *range(0xD0, 0xD9)})


def _png_size(body: bytes) -> tuple[int, int] | None:
    # signature (8) · IHDR length (4) · "IHDR" (4) · width (4) · height (4)
    if len(body) < 24 or not body.startswith(_PNG_SIGNATURE) or body[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", body[16:24])
    return (width, height) if width > 0 and height > 0 else None


def _jpeg_size(body: bytes) -> tuple[int, int] | None:
    if not body.startswith(b"\xff\xd8"):
        return None
    pos = 2
    while pos + 4 <= len(body):
        if body[pos] != 0xFF:
            return None
        marker = body[pos + 1]
        if marker == 0xFF:  # fill byte before a marker
            pos += 1
            continue
        if marker in _JPEG_STANDALONE:
            pos += 2
            continue
        if marker in (0xD9, 0xDA):  # EOI / start of scan before any frame header
            return None
        (length,) = struct.unpack(">H", body[pos + 2:pos + 4])
        if length < 2:
            return None
        if marker in _JPEG_SOF:
            # length (2) · precision (1) · height (2) · width (2)
            if pos + 9 > len(body):
                return None
            height, width = struct.unpack(">HH", body[pos + 5:pos + 9])
            return (width, height) if width > 0 and height > 0 else None
        pos += 2 + length
    return None


def image_size(body: bytes) -> dict[str, int | None]:
    """``{"width", "height"}`` in pixels of a PNG / JPEG, both ``None`` when unknown."""
    size = None
    if isinstance(body, (bytes, bytearray)):
        size = _png_size(bytes(body)) or _jpeg_size(bytes(body))
    width, height = size if size else (None, None)
    return {"width": width, "height": height}


__all__ = ["image_size"]
