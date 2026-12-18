"""ONE page image → Markdown through the vision tier: the single model door of OCR.

Split out of ``pdf_ocr`` (spec ocr-core-quality T-3) so a scanned PDF page and an image
attachment (R-3) share the same call, the same deliverability check, the same sanitiser,
the same degenerate guard and the same vision budget — one path, no second one.
``pdf_ocr`` re-exports every public name below, so ``pdf_ocr.X`` keeps working.

Per call (``_ocr_page``):

* the image must be DELIVERABLE first (``ai.image_fetch.can_deliver_image``, TD-0451),
  otherwise the gateway would drop it and the model would invent the page;
* the vision budget comes from the admin settings by the image's pixel size
  (``ai.image_budget``, R-2): ``kb.ocr.image_tokens`` / ``_dense`` for the read,
  ``kb.ocr.image_tokens_retry`` for the one retry of a page that hit ``max_tokens`` (R-4);
* the output ceiling is ``OCR_MAX_TOKENS_PER_PAGE``; on a frame with ``loop_stop``
  (R-14: the ``image`` frame, the only one measured) a tile's ceiling is
  ``kb.ocr.tile_max_tokens`` and ``kb.ocr.repetition_stop_count`` > 0 asks the endpoint
  to end a looping generation — the guard below then cuts the repeats. A
  ``document_page`` read (whole or tile) is sent exactly as before;
* the read is sanitised (``sanitize_ocr_markdown``) and run through
  ``ocr_degenerate.resolve_degenerate`` (loop ⇒ retry once ⇒ cut; cap ⇒ retry once with
  the retry budget, never cut text that does not repeat).

Per page IMAGE (``read_page_image``, R-10): a dense landscape image is read as a grid of
overlapping tiles (``kb.ocr.tile_layout``), each tile through the same ``_ocr_page``,
up to ``kb.ocr.tile_parallel`` tiles at a time (R-15).

Failures are loud: :class:`OcrUnavailable` (``image_undelivered`` / ``model_failed``).
"""
from __future__ import annotations

import base64
import contextvars
import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, NamedTuple

from .metrics_extra import (
    OCR_FAILURES, OCR_PAGES, OCR_SANITIZED, OCR_STAGE_SECONDS, OCR_TILED_IMAGES, OCR_TOKENS,
)
from .ocr_degenerate import OCR_RETRY_HINT, resolve_degenerate

logger = logging.getLogger("agentos.knowledge.pdf_ocr")  # one log stream for the OCR path

#: Gateway feature id — the label every ``ai_invocations`` row + cost metric for
#: this path carries (R-10).
OCR_FEATURE = "kb.ocr"
#: Output ceiling for ONE page (R-5). The densest measured page produced 674
#: completion tokens, so 3000 leaves ~4x headroom while bounding a runaway page.
OCR_MAX_TOKENS_PER_PAGE = 3000
#: Read timeout for ONE page call (R-5). Measured 2.5–3.9 s/page; 120 s only
#: trips on a wedged endpoint, and the gateway's own retry sits inside it.
OCR_PAGE_TIMEOUT_S = 120.0

#: R-14 (#2986): the shortest / longest repeating pattern, in tokens, the endpoint's
#: loop stop looks for (vLLM ``repetition_detection``). 1..80 covers one looping glyph up
#: to a looping block of table rows; the repeat count that triggers the stop is the admin
#: setting ``kb.ocr.repetition_stop_count``. Measured with these values on the golden.
OCR_REPETITION_MIN_PATTERN_TOKENS = 1
OCR_REPETITION_MAX_PATTERN_TOKENS = 80

SYSTEM_PROMPT = (
    "Bạn là công cụ OCR cho văn bản nội bộ tiếng Việt (quy định, quy trình, hợp đồng).\n"
    "Nhiệm vụ: đọc ảnh một TRANG tài liệu và ghi lại nguyên văn nội dung dưới dạng Markdown.\n"
    "Quy tắc bắt buộc:\n"
    "- Giữ NGUYÊN VĂN chữ, số, ngày, mã hiệu trên ảnh. Không diễn giải, không tóm tắt, "
    "không sửa chính tả, không bổ sung thông tin không có trên ảnh.\n"
    "- Giữ cấu trúc: tiêu đề (CHƯƠNG, Mục, Điều, Khoản) thành dòng riêng; danh sách "
    "thành gạch đầu dòng; bảng thành bảng Markdown đúng số cột.\n"
    "- Không thêm lời bình, không thêm tiêu đề 'Trang N', không mô tả ảnh.\n"
    "- Chữ không đọc được: ghi [không đọc được] tại đúng vị trí đó.\n"
    "- Trang trắng hoặc không có chữ: trả về chuỗi rỗng."
)

#: The image frame (#2896): an image ATTACHMENT is a screenshot (phone, desktop, web,
#: POS, chat app) or a photo of a paper document — not a page of an internal policy.
#: Same transcription rules as :data:`SYSTEM_PROMPT`, plus: every visible string,
#: including the screen chrome a page frame lets the model skip.
IMAGE_SYSTEM_PROMPT = (
    "Bạn là công cụ OCR cho ảnh đính kèm tiếng Việt.\n"
    "Ảnh có thể là ảnh chụp màn hình (điện thoại, máy tính, trang web, máy bán hàng, "
    "ứng dụng chat) hoặc ảnh chụp một tài liệu giấy.\n"
    "Nhiệm vụ: ghi lại nguyên văn MỌI chữ nhìn thấy trên ảnh dưới dạng Markdown.\n"
    "Quy tắc bắt buộc:\n"
    "- Ghi MỌI chuỗi chữ nhìn thấy, kể cả: thanh trạng thái và thanh tác vụ (giờ, ngày), "
    "phần đầu trang, thanh địa chỉ (URL), các tab, nút bấm, nhãn, huy hiệu, chuỗi phiên "
    "bản, chữ trong logo, thông báo nổi và cửa sổ bật lên.\n"
    "- Đọc theo thứ tự từ trên xuống dưới, từ trái sang phải.\n"
    "- Giữ NGUYÊN VĂN chữ, số, ngày, mã hiệu trên ảnh. Không diễn giải, không tóm tắt, "
    "không sửa chính tả, không bổ sung thông tin không có trên ảnh.\n"
    "- Mã, số và cách viết lạ giữ đúng như trên ảnh; không thêm hay bớt khoảng trắng "
    "bên trong một mã.\n"
    "- Giữ cấu trúc: danh sách thành gạch đầu dòng; bảng thành bảng Markdown đúng số cột.\n"
    "- Không thêm lời bình, không thêm tiêu đề, không mô tả ảnh.\n"
    "- Chữ không đọc được: ghi [không đọc được] tại đúng vị trí đó.\n"
    "- Ảnh không có chữ: trả về chuỗi rỗng."
)


class OcrFrame(NamedTuple):
    """What the model is told the input IS: the system prompt + the user prompt of a
    whole read and of one tile (``{i}``/``{n}``). ``loop_stop`` (R-14, #2986): reads of
    this frame carry the endpoint's repetition stop and its tiles the tile output
    ceiling. Only a frame the package was MEASURED on sets it: a PDF page holds
    legitimate long same-token runs (leader dots, rule lines) nobody measured."""

    system_prompt: str
    whole_prompt: str
    tile_prompt: str
    loop_stop: bool = False


_PAGE_USER = ("Đây là ảnh trang {i}/{n} của một văn bản nội bộ. "
              "Ghi lại nguyên văn nội dung trang này dưới dạng Markdown.")

#: The ONE frame table (#2896). The kind comes from the deterministic entry point, never
#: from a classifier: ``ocr_pdf_to_markdown`` ⇒ ``document_page`` (the prompt of before,
#: byte-identical — a PDF page tile keeps it too); ``ocr_image_to_markdown`` ⇒ ``image``.
OCR_FRAMES: dict[str, OcrFrame] = {
    "document_page": OcrFrame(SYSTEM_PROMPT, _PAGE_USER, _PAGE_USER),
    "image": OcrFrame(
        IMAGE_SYSTEM_PROMPT,
        "Đây là ảnh đính kèm. Ghi lại nguyên văn mọi chữ nhìn thấy trên ảnh dưới dạng "
        "Markdown.",
        "Đây là ô {i}/{n} của một ảnh đính kèm (ảnh được cắt thành nhiều ô chồng mép). "
        "Ghi lại nguyên văn mọi chữ nhìn thấy trong ô này dưới dạng Markdown.",
        loop_stop=True),
}
OCR_SOURCES = frozenset(OCR_FRAMES)


def ocr_frame(source: str) -> OcrFrame:
    """The frame of ``source``; an unknown kind fails loud (no silent default frame)."""
    try:
        return OCR_FRAMES[source]
    except KeyError:
        raise ValueError(f"OCR source {source!r} is not one of {sorted(OCR_SOURCES)}") \
            from None


class OcrUnavailable(Exception):
    """OCR could not run (or could not finish) for this document.

    The caller keeps the pre-existing ``scanned_pdf`` refusal — a document is
    never ingested with a missing page."""

    def __init__(self, message: str, *, reason: str) -> None:
        self.reason = reason
        super().__init__(message)


def pixel_size(image: bytes) -> tuple[int, int] | None:
    """``(width, height)`` of PNG / JPEG bytes from the header, ``None`` when unknown —
    the same header rule ``extract`` measures images with (``operations._image_meta``).
    Unknown ⇒ the regular budget (``image_budget.choose_image_tokens``)."""
    from services.runtime.operations._image_meta import image_size

    size = image_size(image)
    width, height = size["width"], size["height"]
    return (width, height) if width and height else None


# ── The model call (the gateway, one door) ───────────────────────────────────


def repetition_stop_body() -> dict[str, Any] | None:
    """The per-call endpoint fields of the loop stop (R-14), ``None`` when
    ``kb.ocr.repetition_stop_count`` is 0 (off — nothing is sent)."""
    from ..kb_settings_store import effective

    count = int(effective("kb.ocr.repetition_stop_count"))
    if count <= 0:
        return None
    return {"repetition_detection": {"max_pattern_size": OCR_REPETITION_MAX_PATTERN_TOKENS,
                                     "min_pattern_size": OCR_REPETITION_MIN_PATTERN_TOKENS,
                                     "min_count": count}}


def _ocr_page(service: Any, image_url: str, *, page_no: int, total: int,
              tenant_id: str, image_bytes: int | None = None,
              image_size: tuple[int, int] | None = None,
              image_tokens: int | None = None, source: str = "document_page",
              tile: bool = False) -> tuple[str, int]:
    """One page → ``(markdown, tokens)`` via the vision tier.

    The image is proven DELIVERABLE first (TD-0451): ``images=[url]`` is best-effort
    inside the gateway, so a url its SSRF guard refuses — or a render over
    ``AGENTOS_IMAGE_MAX_BYTES`` — was dropped there and the model answered from the
    prompt alone, fabricating a page nobody read (measured ``tokens_in=242``,
    ``tokens_out=3000``). Asking before calling makes that a loud failure with no
    model call for this page at all.

    ``image_size`` (pixels) picks the vision budget (R-2); the retry of a page that
    stopped at ``max_tokens`` gets ``kb.ocr.image_tokens_retry`` (R-4). ``image_tokens``
    overrides the size rule for the read (a tile of a dense image reads at
    ``kb.ocr.image_tokens_dense``, R-10); ``None`` = the size rule. Any other failure
    also raises :class:`OcrUnavailable`: the gateway already retried, so a hard failure
    here means this page has no text — and a document with a silently missing page is
    worse than a refused one. ``source`` / ``tile`` pick the prompt frame
    (:data:`OCR_FRAMES`, #2896); the retry keeps the same frame. The output ceiling of a
    tile of a ``loop_stop`` frame is ``kb.ocr.tile_max_tokens`` (R-14); every other read
    keeps ``OCR_MAX_TOKENS_PER_PAGE``; reaching either is the same ``cap_hit`` (counted,
    retried once with the same ceiling)."""
    frame = ocr_frame(source)  # fail loud before any check or model call
    from services.runtime.ai.image_budget import choose_image_tokens, load_budget
    from services.runtime.ai.image_fetch import can_deliver_image

    from ..kb_settings_store import effective

    if not can_deliver_image(image_url, size_bytes=image_bytes):
        OCR_FAILURES.labels(reason="image_undelivered").inc()
        raise OcrUnavailable(
            f"Ảnh trang {page_no}/{total} không giao được cho model (URL không phải "
            "https, host ngoài AGENTOS_IMAGE_HOST_ALLOWLIST, hoặc ảnh vượt "
            f"AGENTOS_IMAGE_MAX_BYTES: {image_bytes} byte) ⇒ gateway sẽ bỏ ảnh và "
            "model sẽ 'đọc' trang bằng suy diễn.",
            reason="image_undelivered")
    budget = load_budget()  # one settings read for both budgets of this page
    read_tokens = (choose_image_tokens(image_size, budget) if image_tokens is None
                   else image_tokens)
    max_tokens = (int(effective("kb.ocr.tile_max_tokens")) if tile and frame.loop_stop
                  else OCR_MAX_TOKENS_PER_PAGE)
    text, tokens, cap_hit = _complete_page(service, image_url, page_no=page_no, total=total,
                                           tenant_id=tenant_id, image_tokens=read_tokens,
                                           source=source, tile=tile, max_tokens=max_tokens)

    def _retry(image_tokens: int | None = None) -> tuple[str, int, bool] | None:
        """The one retry: the read's budget for a loop (R-8), the retry budget after a
        cap (``resolve_degenerate`` passes it)."""
        try:
            return _complete_page(service, image_url, page_no=page_no, total=total,
                                  tenant_id=tenant_id, hint=OCR_RETRY_HINT,
                                  image_tokens=read_tokens if image_tokens is None
                                  else image_tokens, source=source, tile=tile,
                                  max_tokens=max_tokens)
        except OcrUnavailable as exc:  # the first read is still there to be cut
            logger.warning("kb ocr page %d/%d: degenerate-retry failed (%s)", page_no,
                           total, exc.reason)
            return None

    # R-8 (#2354) + R-4 (#2823): a looping read or a read that hit the cap is retried
    # ONCE; a repeat is cut, text that does not repeat is never cut.
    text, tokens = resolve_degenerate(text, tokens, _retry, page_no=page_no, total=total,
                                      cap_hit=cap_hit,
                                      retry_image_tokens=budget.image_tokens_retry)
    OCR_PAGES.labels(outcome="ok" if text else "empty").inc()
    return text, tokens


# ── One page IMAGE: whole, or as a grid of tiles (R-10) ──────────────────────


def data_uri(media_type: str, data: bytes) -> str:
    """``data:<media_type>;base64,…`` — how an image's bytes are handed to the model."""
    return f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"


def tile_plan(size: tuple[int, int] | None, layout: str,
              dense_min_megapixels: float) -> list[tuple[int, int, int, int]] | None:
    """The tile boxes for an image of ``size`` pixels, or ``None`` = read it whole.

    Tiled only when ALL hold (the measured rule, E1c): ``layout`` is not ``off``; the
    image is LANDSCAPE (``w > h`` — portrait phone screens read worse when cut);
    ``w × h ≥ kb.ocr.dense_min_megapixels`` (the one "dense image" threshold, shared
    with the vision budget). An unknown size is never tiled. A layout the geometry
    does not know raises (settings and ``image_tiles.TILE_LAYOUTS`` drifted)."""
    from services.runtime.ai.image_tiles import OCR_TILE_OVERLAP, TILE_LAYOUTS, grid_boxes

    if layout == "off" or size is None:
        return None
    if layout not in TILE_LAYOUTS:
        raise ValueError(f"kb.ocr.tile_layout {layout!r} has no geometry in image_tiles")
    width, height = size
    if width <= height or width * height < dense_min_megapixels * 1_000_000:
        return None
    cols, rows = TILE_LAYOUTS[layout]
    return grid_boxes(width, height, cols, rows, OCR_TILE_OVERLAP)


def read_page_image(service: Any, data: bytes, media_type: str, image_url: str, *,
                    page_no: int, total: int, tenant_id: str,
                    source: str = "document_page") -> tuple[str, int]:
    """ONE page image (a PDF page render or an image attachment) → ``(markdown, tokens)``.

    Not eligible for tiling (:func:`tile_plan`) ⇒ exactly the one ``_ocr_page`` call of
    before. Eligible ⇒ the image (``data``, already stored once by the caller as
    provenance) is cut into overlapping tiles in memory; each tile goes through the
    SAME ``_ocr_page`` (deliverability, sanitiser, degenerate/cap guard per tile) at
    ``kb.ocr.image_tokens_dense``, with the prompt of the measured run (tile ``i/n``);
    texts are joined in reading order with a blank line, no marker. One tile failing
    ⇒ :class:`OcrUnavailable` for the whole image (same reason), never a partial text
    and never a silent whole-image read. Up to ``kb.ocr.tile_parallel`` tiles are read
    at the same time (R-15, #2995; 1 = one after another, stopping at the first failed
    tile): each on a worker thread inside the caller's context variables; every tile
    finishes before this returns or raises, the result is put together in tile order
    and the failure reported is the lowest failing tile. Pillow unable to cut ⇒ the
    whole-image read, logged + counted ``crop_failed`` (resolvable, visible). ``source``
    is the input kind (:data:`OCR_FRAMES`, #2896) every read of this image — whole or
    tile — is framed as."""
    ocr_frame(source)
    from services.runtime.ai.image_budget import load_budget
    from services.runtime.ai.image_tiles import TileCropError, crop

    from ..kb_settings_store import effective

    size = pixel_size(data)
    layout = str(effective("kb.ocr.tile_layout"))
    budget = load_budget()
    boxes = tile_plan(size, layout, budget.dense_min_megapixels)

    def _whole() -> tuple[str, int]:
        return _ocr_page(service, image_url, page_no=page_no, total=total,
                         tenant_id=tenant_id, image_bytes=len(data), image_size=size,
                         source=source)

    if boxes is None:
        return _whole()
    try:
        tiles = crop(data, media_type, boxes)
    except TileCropError as exc:
        OCR_TILED_IMAGES.labels(layout=layout, outcome="crop_failed").inc()
        logger.warning("kb ocr page %d/%d: image not tiled (%s) — read whole", page_no,
                       total, exc)
        return _whole()
    count = len(tiles)

    def _tile(i: int) -> tuple[str, int]:
        tile, tile_size = tiles[i - 1]
        return _ocr_page(
            service, data_uri(media_type, tile), page_no=i, total=count,
            tenant_id=tenant_id, image_bytes=len(tile), image_size=tile_size,
            image_tokens=budget.image_tokens_dense, source=source, tile=True)

    numbers = range(1, count + 1)
    workers = min(int(effective("kb.ocr.tile_parallel")), count)
    reads: list[Callable[[], tuple[str, int]]]
    if workers <= 1:
        reads = [lambda i=i: _tile(i) for i in numbers]  # read when asked, in order
    else:
        # The pool is joined before any result is looked at: no tile outlives this call.
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ocr-tile") as pool:
            reads = [pool.submit(contextvars.copy_context().run, _tile, i).result
                     for i in numbers]
    parts: list[str] = []
    tokens = 0
    for i, read in zip(numbers, reads, strict=True):
        try:
            text, tile_tokens = read()
        except OcrUnavailable as exc:
            OCR_TILED_IMAGES.labels(layout=layout, outcome="failed").inc()
            raise OcrUnavailable(f"Trang {page_no}/{total}, ô {i}/{count} ({layout}): "
                                 f"{exc}", reason=exc.reason) from exc
        tokens += tile_tokens
        if text:
            parts.append(text)
    OCR_TILED_IMAGES.labels(layout=layout, outcome="tiled").inc()
    return "\n\n".join(parts), tokens


def _complete_page(service: Any, image_url: str, *, page_no: int, total: int,
                   tenant_id: str, hint: str = "",
                   image_tokens: int | None = None, source: str = "document_page",
                   tile: bool = False,
                   max_tokens: int = OCR_MAX_TOKENS_PER_PAGE) -> tuple[str, int, bool]:
    """ONE gateway call for one page → ``(sanitized markdown, tokens, cap_hit)``.

    ``hint`` extends the user prompt (the degenerate retry); ``image_tokens`` is the
    vision budget (R-2); ``source`` / ``tile`` pick the frame (#2896); every other
    parameter is identical. ``cap_hit`` = the call stopped at ``max_tokens`` — the page
    ceiling, or the tile ceiling the caller hands in (counted ``token_cap_hit`` here, R-4).
    On a ``loop_stop`` frame with ``kb.ocr.repetition_stop_count`` > 0 the call carries
    the endpoint's loop stop (R-14) through the gateway's per-call ``extra_body`` door
    (openai_compat only); any other frame sends the body of before."""
    frame = ocr_frame(source)
    from services.runtime.ai.gateway import with_extra_body

    service = with_extra_body(service, repetition_stop_body() if frame.loop_stop else None)
    user_prompt = (frame.tile_prompt if tile else frame.whole_prompt).format(i=page_no,
                                                                          n=total)
    started = time.perf_counter()
    try:
        resp = service.complete(
            feature=OCR_FEATURE,
            system_prompt=frame.system_prompt,
            user_prompt=user_prompt + (f" {hint}" if hint else ""),
            model_tier="vision",
            images=[image_url],
            temperature=0,
            max_tokens=max_tokens,
            cache_static=False,
            timeout=OCR_PAGE_TIMEOUT_S,
            image_tokens=image_tokens,
            metadata={"tenant_id": tenant_id, "dataset_kind": "synthetic",
                      "page_no": page_no},
        )
    except Exception as exc:  # noqa: BLE001 — re-raised as our own loud type
        OCR_FAILURES.labels(reason="model_failed").inc()
        raise OcrUnavailable(
            f"OCR trang {page_no}/{total} thất bại: {type(exc).__name__}: {exc}",
            reason="model_failed",
        ) from exc
    finally:
        OCR_STAGE_SECONDS.labels(stage="model").observe(time.perf_counter() - started)

    usage = getattr(resp, "usage", None) or {}
    tokens_in = int(usage.get("input_tokens") or 0)
    tokens_out = int(usage.get("output_tokens") or 0)
    if tokens_in:
        OCR_TOKENS.labels(direction="input").inc(tokens_in)
    if tokens_out:
        OCR_TOKENS.labels(direction="output").inc(tokens_out)
    cap_hit = tokens_out >= max_tokens
    if cap_hit:
        # Measured 2026-10-15: 5/8 pages of a real scan stopped exactly at the cap
        # while the transcription itself was complete (trailing runaway, TD-0350
        # class). The page text is kept — the human OCR review (R-8) reads it — but
        # the event is counted and logged so a genuinely cut-off page is visible;
        # the caller retries it once with the retry budget (R-4).
        OCR_SANITIZED.labels(kind="token_cap_hit").inc()
        logger.warning("kb ocr page %d/%d hit max_tokens=%d — review this page for "
                       "truncation", page_no, total, max_tokens)
    raw = (getattr(resp, "text", "") or "").replace("\r\n", "\n").replace("\r", "\n")
    text, dropped = sanitize_ocr_markdown(raw)
    if dropped:
        OCR_SANITIZED.labels(kind="fabricated_image").inc(dropped)
        logger.warning("kb ocr page %d/%d: dropped %d markdown image embed(s) the model "
                       "produced — a scan carries no image URLs", page_no, total, dropped)
    return text, tokens_in + tokens_out, cap_hit


# A markdown image embed ``![alt](target)``. A scanned page is pixels: it cannot
# carry an image URL, so ANY embed in OCR output is model-invented (measured
# 2026-10-15 on a real scan: a signature stamp came back as
# ``![con dấu](https://files.catbox.moe/…png)`` — a host that is not in the
# document). Kept as the bracketed alt text so the reader still sees "[con dấu]".
_MD_IMAGE = re.compile(r"!\[([^\]\n]*)\]\([^)\n]*\)")
# Runs of horizontal whitespace the model pads lines with (seen: 130 chars).
_WS_RUN = re.compile(r"[ \t]{4,}")


def sanitize_ocr_markdown(text: str) -> tuple[str, int]:
    """Deterministic clean-up of one OCR page → ``(text, image_embeds_dropped)``.

    Validation, not prompting: the model is told to transcribe only what is on the
    page, but that is a request, not a guarantee — so the two failure shapes seen on
    a real scan are removed here, where the rule holds for every model:

    * markdown image embeds are replaced by their alt text in brackets (a scan has
      no URLs to embed; a fabricated one would make the UI fetch a foreign host and
      put invented content behind a citation);
    * horizontal whitespace runs collapse to one space.

    Plain-text URLs are KEPT: real policy documents print them (e.g. an SSC portal
    address), and the human OCR review (R-8) is where a wrong one is caught.
    """
    dropped = 0

    def _alt(m: re.Match[str]) -> str:
        nonlocal dropped
        dropped += 1
        alt = m.group(1).strip()
        return f"[{alt}]" if alt else ""

    text = _MD_IMAGE.sub(_alt, text)
    text = _WS_RUN.sub(" ", text)
    return text.strip(), dropped


__all__ = [
    "IMAGE_SYSTEM_PROMPT", "OCR_FEATURE", "OCR_FRAMES", "OCR_MAX_TOKENS_PER_PAGE",
    "OCR_PAGE_TIMEOUT_S", "OCR_REPETITION_MAX_PATTERN_TOKENS",
    "OCR_REPETITION_MIN_PATTERN_TOKENS", "OCR_SOURCES", "OcrFrame", "OcrUnavailable",
    "SYSTEM_PROMPT", "data_uri", "ocr_frame", "pixel_size", "read_page_image",
    "repetition_stop_body", "sanitize_ocr_markdown", "tile_plan",
]
