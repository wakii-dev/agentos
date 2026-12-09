"""A code read on an image needs a second, independent source (spec ocr-core-quality R-5).

A ``code`` field (order code, order number, transaction reference) read on an image is
``verified`` only when two of these agree after the grounding's code normalisation
(``grounding.normalize_code``):

  (a) the read of the WHOLE image — the extract call itself;
  (b) a second read of the same image cut into deterministic, overlapping tiles, each sent
      at the closer budget ``kb.ocr.image_tokens_retry`` (no coordinates needed);
  (c) ``params.code_candidates`` — codes the pack already knows deterministically (typed in
      the ticket, returned by its source system).

The OCR text of the same model (``cross_text``) does not verify a code the whole-image read
filled; it counts only as a re-read of an EMPTY code field, through the same candidate and
``pattern`` gate as (b) (``extraction_validation.promoted_code``, B 2026-12-09). This module
gathers (b) and parses (c); the ONE verdict is ``validate_extraction_result``
(``ai/eval/extraction_validation.py``).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import Any, Callable

from services.runtime.ai.eval.grounding import normalize_code
from services.runtime.ai.extraction_contract import (
    CODE_TYPE,
    build_tool,
    matches_pattern,
    validate_raw_result,
)

from .base import OperationError

logger = logging.getLogger(__name__)

#: A param value that is still a whole, unbound ``${name}`` token (#2323).
UNBOUND_TOKEN = re.compile(r"^\$\{[A-Za-z_]\w*\}$")
#: Tiles are full-width horizontal bands of half the image height, every quarter height:
#: [0, ½], [¼, ¾], [½, 1]. A line of text up to a quarter of the image high lies whole in
#: at least one band, and a code is never cut across its length (bands are full width).
_BAND_HEIGHT, _BAND_STEP = 0.5, 0.25
TILE_USER_PROMPT = ("Ảnh là một phần cắt của chứng từ. Đọc các trường của tool trên chính "
                    "phần ảnh này; mã bị cắt dở hoặc không thấy rõ thì để trống.")


def code_candidates(params: dict) -> list[str]:
    """``params.code_candidates`` (source (c)): a list of strings, or absent. A value that
    is still a ``${name}`` token was never bound — refused loud, like ``cross_text``; a
    wrong shape too (a typo would silently leave every code unverified)."""
    value = params.get("code_candidates")
    if value is None:
        return []
    unbound = [value] if isinstance(value, str) and UNBOUND_TOKEN.match(value) else (
        [v for v in value if isinstance(v, str) and UNBOUND_TOKEN.match(v)]
        if isinstance(value, list) else [])
    if unbound:
        raise OperationError(
            f"code_candidates chưa được thay ({unbound[0]}) — kiểm khai báo đầu vào của skill",
            kind="extract")
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise OperationError("code_candidates phải là danh sách chuỗi.", kind="extract")
    return [v for v in value if normalize_code(v)]


def tile_boxes(width: int, height: int) -> list[tuple[int, int, int, int]]:
    """The deterministic, overlapping ``(left, top, right, bottom)`` tiles of an image."""
    band = max(1, round(height * _BAND_HEIGHT))
    tops = sorted({min(round(height * k * _BAND_STEP), height - band) for k in range(3)})
    return [(0, top, width, top + band) for top in tops]


def crop_tiles(body: bytes, media: str) -> list[tuple[bytes, tuple[int, int]]]:
    """``[(tile bytes, (w, h))]`` cut from ``body`` (same format, in memory) through the one
    crop loop (``ai.image_tiles.crop``) with the :func:`tile_boxes` plan. An image Pillow
    cannot open has no tiles: source (b) is then simply absent (the code stays unverified
    — resolvable by a person), never an error of the whole read."""
    from services.runtime.ai.image_tiles import TileCropError, crop

    try:
        return crop(body, media, tile_boxes)
    except TileCropError as exc:  # degrade to "no source (b)", logged
        logger.warning("code re-read: image not tiled (%s)", str(exc).split(":", 1)[0])
        return []


def fields_to_reread(fields: list[dict], raw: Any, candidates: list[str]) -> list[dict]:
    """The ``code`` fields the tiles can still decide: a whole-image value (a) that is not
    already one of (c) and has the field's ``pattern`` (a wrong shape is held whatever the
    tiles read, R-11); or an EMPTY value when a candidate (c) matches the field's own
    ``pattern`` — the only case a tile read may become the value
    (``extraction_validation.promoted_code``). No pattern or no candidates ⇒ no re-read
    of an empty field."""
    data = raw.get("data") if isinstance(raw, dict) else None
    if not isinstance(data, dict):
        return []
    known = {normalize_code(c) for c in candidates}
    out = []
    for field in fields:
        if field["type"] != CODE_TYPE:
            continue
        value = data.get(field["name"])
        if isinstance(value, int) and not isinstance(value, bool):
            value = str(value)
        code = normalize_code(value) if isinstance(value, str) else ""
        if code:
            if code not in known and matches_pattern(field, value):
                out.append(field)
        elif field.get("pattern") is not None \
                and any(matches_pattern(field, c) for c in candidates):
            out.append(field)
    return out


def _tile_values(result: Any, fields: list[dict]) -> dict[str, str]:
    """``{name: value}`` read on one tile; a malformed answer is "nothing read there"."""
    try:
        data = validate_raw_result(result, fields, image_input=True)["data"]
    except OperationError:
        logger.warning("code re-read: one tile answered a malformed result")
        return {}
    return {name: value for name, value in data.items() if isinstance(value, str) and value}


async def reread_codes(body: bytes, media: str, fields: list[dict], raw: Any,
                       candidates: list[str], *, call: Callable[..., Any]) -> dict[str, list]:
    """Source (b): ``{field name: [value read on each tile, in tile order]}`` for the code
    fields that need it. ``call(image_uri=…, tool=…, image_tokens=…)`` is the caller's ONE
    vision call (``LLMService.complete_with_tool``); a failed call fails loud like the
    whole-image read."""
    todo = fields_to_reread(fields, raw, candidates)
    if not todo:
        return {}
    from services.runtime.ai.image_budget import retry_image_tokens
    from services.runtime.ai.image_fetch import can_deliver_image

    tool, tokens = build_tool(todo), retry_image_tokens()
    uris = []
    for tile, _size in crop_tiles(body, media):
        uri = f"data:{media};base64,{base64.b64encode(tile).decode('ascii')}"
        if can_deliver_image(uri):
            uris.append(uri)
        else:
            logger.warning("code re-read: one tile is not deliverable to the model")
    try:
        answers = await asyncio.gather(*(asyncio.to_thread(
            call, image_uri=uri, tool=tool, image_tokens=tokens) for uri in uris))
    except Exception as exc:
        raise OperationError(f"AI extraction không khả dụng (đọc lại mã): {exc}",
                             kind="extract") from exc
    reads: dict[str, list] = {field["name"]: [] for field in todo}
    for answer in answers:
        for name, value in _tile_values(getattr(answer, "tool_input", None), todo).items():
            reads[name].append(value)
    return reads


__all__ = ["TILE_USER_PROMPT", "UNBOUND_TOKEN", "code_candidates", "crop_tiles",
           "fields_to_reread", "reread_codes", "tile_boxes"]
