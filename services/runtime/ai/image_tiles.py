"""Deterministic image tiles — geometry + in-memory crop (spec ocr-core-quality R-10).

A dense landscape page image (ticket screenshot, wide table) is read better as a grid of
overlapping tiles than as one picture squeezed into one vision budget (measured on the
82-image golden, Gemma 4, budget 1120: RSA recall .726 → .912, K4 .821 → .911 with a 3×2
grid, 12 % overlap, landscape ≥ 1 MP; portrait phone screens got WORSE when cut, so they
are not cut). The decision WHEN to tile lives in ``knowledge.ocr_page.read_page_image``;
this module only answers "which boxes" and "cut them".

Pure geometry + Pillow, no I/O, no settings, no model. A tile is a deterministic
derivative of the stored bytes + layout + overlap, so tiles are never stored.

The ONE crop loop: ``operations._code_crosscheck.crop_tiles`` (R-5 source b, bands) cuts
through :func:`crop` too, with its own box plan.
"""
from __future__ import annotations

import io
from typing import Callable

Box = tuple[int, int, int, int]  # (left, top, right, bottom), Pillow's crop box

#: Layout name (the ``kb.ocr.tile_layout`` choices minus ``off``) → ``(cols, rows)`` of a
#: LANDSCAPE image. Only layouts that were measured to win are listed; the settings
#: choices are pinned equal to ``("off", *TILE_LAYOUTS)`` by ``test_ocr_tiling``.
TILE_LAYOUTS: dict[str, tuple[int, int]] = {"grid_3x2": (3, 2)}
#: Fraction of a tile's width / height shared with each neighbour — the measured value
#: (E1c, ``TILE_OVERLAP=0.12``); a constant of the method, not a knob.
OCR_TILE_OVERLAP = 0.12


class TileCropError(Exception):
    """The image could not be opened / cut by Pillow."""


def grid_boxes(width: int, height: int, cols: int, rows: int, overlap: float) -> list[Box]:
    """``cols × rows`` overlapping boxes in READING ORDER (row by row, left → right).

    Each box is the regular cell grown by ``overlap`` of the cell size on every inner
    side, clamped to the image — the exact arithmetic of the measured experiment."""
    for name, value in (("width", width), ("height", height), ("cols", cols), ("rows", rows)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"grid_boxes: {name} must be a positive int, got {value!r}")
    if not 0.0 <= overlap < 0.5:
        raise ValueError(f"grid_boxes: overlap must be in [0, 0.5), got {overlap!r}")
    tw, th = width / cols, height / rows
    ox, oy = tw * overlap, th * overlap
    boxes: list[Box] = []
    for r in range(rows):
        for c in range(cols):
            boxes.append((max(0, int(c * tw - ox)), max(0, int(r * th - oy)),
                          min(width, int((c + 1) * tw + ox)),
                          min(height, int((r + 1) * th + oy))))
    return boxes


def crop(body: bytes, media: str, boxes: list[Box] | Callable[[int, int], list[Box]]
         ) -> list[tuple[bytes, tuple[int, int]]]:
    """``[(tile bytes, (w, h))]`` cut from ``body`` in the order of ``boxes`` — a list, or a
    plan ``(width, height) -> boxes`` applied to the decoded image's own size.

    Same byte format as the source (``image/jpeg`` ⇒ JPEG q95, else PNG). Any Pillow
    failure raises :class:`TileCropError` — the caller decides how to degrade."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(body)) as image:
            image.load()
            fmt = "JPEG" if media == "image/jpeg" else "PNG"
            if fmt == "JPEG" and image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            out: list[tuple[bytes, tuple[int, int]]] = []
            for box in (boxes(*image.size) if callable(boxes) else boxes):
                buf = io.BytesIO()
                tile = image.crop(box)
                tile.save(buf, format=fmt, **({"quality": 95} if fmt == "JPEG" else {}))
                out.append((buf.getvalue(), tile.size))
            return out
    except Exception as exc:  # noqa: BLE001 — any decode/crop failure, one loud type
        raise TileCropError(f"{type(exc).__name__}: {exc}") from exc


__all__ = ["OCR_TILE_OVERLAP", "TILE_LAYOUTS", "TileCropError", "crop", "grid_boxes"]
