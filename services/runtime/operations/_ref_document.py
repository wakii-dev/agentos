"""``read_ref`` (document) — attachment refs (PDF / image / Office) → ONE text document with
page / region anchors. The text half of ``document_text_extract`` (factory S2b, P1 debt).

Reuse, never a second path (rules §13.1):

* bytes — ``object_refs.read_ref_bytes`` (the one object-store door, size-capped);
* PDF text layer + "which page has no usable text" — ``knowledge.pdf_pages``
  (``inspect_pdf_pages`` / ``thin_text_pages``, the KB per-page observation);
* OCR — ``knowledge.pdf_ocr.ocr_pdf_to_markdown`` (render → page image → presigned url →
  ``LLMService`` vision tier, image-deliverability guard, page cap, metrics). The page images
  land under ``tenants/<t>/workflow-ocr/<run_id>/`` (``workflow_ocr.page_key``, never the KB
  prefix), expire after the tenant's retention, and each OCR is audited ``workflow.ocr``.
  An image attachment is OCR'd straight from its own bytes as one page
  (``pdf_ocr.ocr_image_to_markdown``, spec ocr-core-quality R-3: no PDF wrapper, no render,
  same self-hosted gate, deliverability check, page-image key and audit). Its type is read
  from its BYTES (png / jpeg / webp), never from the mime or extension a person typed
  (#2697); WEBP is re-saved as PNG with Pillow in memory, nothing else is changed;
* DOCX / HTML / Markdown — ``document_content.materialize_document``.

Rules that differ from KB ingest, on purpose: a chứng từ is read for FIELDS, so EVERY page
without a usable text layer is OCR'd (KB keeps a serviceable document on its text layer and
only flags picture pages — an availability concern a workflow step does not have); a page
whose OCR text is short is kept and listed in ``metadata.ocr_low_text_pages`` (the field
step below demotes what it cannot verify, and the document goes to a person — R-8).

Security: page images cannot be redacted, so OCR runs only when the ``vision`` tier is the
self-hosted provider (ADR-0057; anything else ⇒ refuse, never a silent external call). The
TEXT is redacted, fail-closed, by the ``extract`` op before the field model sees it (the
definition that consumes this document). A trial never calls a model: OCR pages come back
empty and are recorded in ``_llm_simulated``. Nothing here logs text or keys.

Output: a ``DocumentEnvelope`` (``document_transport.make_envelope``)::

    text      "<!-- attachment: 1 -->\\n<!-- page: 1 -->\\n…"   (KB page-marker format)
    metadata  {"format": "attachments",
               "attachments": [{index, filename, media_type, pages, sha256, ocr_pages[]}],
               "anchors": [{attachment, page, start, end, source}],  # source: text_layer|ocr|simulated
               "ocr_low_text_pages": [{attachment, page}]}

``start``/``end`` are character offsets of the page's text inside ``text`` (a region a
reviewer can highlight; ``extract`` derives per-field offsets against the same text).
"""
from __future__ import annotations

import hashlib
import io
import logging
from typing import Any

from .base import OpContext, OperationError

logger = logging.getLogger(__name__)

KIND = "read_ref"
MAX_FILES_DEFAULT = 10
MAX_FILES_CEILING = 50
#: Stable, ASCII cause codes carried at the head of every refusal this module raises about the
#: FILE itself (#2054). The message is the only thing a ``for_each`` item report keeps
#: (``report[].error``) and the Vietnamese sentence may change, so a workflow tells "the
#: image has no readable text / is not an image" (the requester can fix it) from "the OCR
#: service failed" (a system fault — AMS) by these codes only. ``OCR_SERVICE_FAILED`` marks
#: every refusal where the file was never judged (vision tier failed / timed out / is not
#: self-hosted, page image not stored or not delivered); any other failure (object store,
#: activity timeout) carries no code — a consumer must treat "no file code" as a system fault.
IMAGE_NO_TEXT = "image_no_text"
IMAGE_BAD = "image_bad"
OCR_SERVICE_FAILED = "ocr_service_failed"
#: ``pdf_ocr.OcrUnavailable.reason`` values that are about the FILE, not the service.
_FILE_OCR_REASONS = frozenset({"open_failed"})
_MEDIA = {  # mime → (family, materialize format id)
    "application/pdf": ("pdf", "pdf"),
    "image/png": ("image", "png"),
    "image/jpeg": ("image", "jpeg"),
    "image/jpg": ("image", "jpeg"),
    "image/webp": ("image", "webp"),
    "text/markdown": ("office", "markdown"),
    "text/html": ("office", "html"),
    "text/plain": ("text", "text"),  # #2830: a mail reply (mail-send-and-reply-flows)
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ("office", "docx"),
}
_EXT = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".webp": "image/webp", ".md": "text/markdown",
        ".html": "text/html", ".txt": "text/plain",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
_MAGIC = {"pdf": (b"%PDF",)}


def _attachments(data: Any) -> list[tuple[str, str]]:
    """``[(ref, mime)]`` from a ref string / ``{ref, mime}`` / a list of them / a frame."""
    import pandas as pd

    if isinstance(data, pd.DataFrame):
        if "ref" not in data.columns:
            raise OperationError("read_ref (document): bảng tệp đính kèm thiếu cột 'ref'",
                                 kind=KIND)
        data = data.to_dict("records")
    items = data if isinstance(data, list) else [data]
    out = []
    for item in items:
        if isinstance(item, str):
            out.append((item, ""))
        elif isinstance(item, dict) and isinstance(item.get("ref"), str):
            mime = item.get("mime") or item.get("mime_type") or ""
            out.append((item["ref"], str(mime) if isinstance(mime, str) else ""))
        else:
            raise OperationError("read_ref (document): mỗi tệp phải là chuỗi tham chiếu "
                                 "hoặc {ref, mime}", kind=KIND)
    if not out:
        raise OperationError("read_ref (document): không có tệp đính kèm nào", kind=KIND)
    return out


def _media(ref: str, mime: str) -> tuple[str, str, str]:
    from services.runtime.object_refs import filename_of

    name = filename_of(ref)
    media = mime.split(";", 1)[0].strip().lower()
    if media not in _MEDIA:
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        media = _EXT.get(ext, "")
    if media not in _MEDIA:
        raise OperationError(f"read_ref (document): [{IMAGE_BAD}] loại tệp không hỗ trợ "
                             "(pdf, png, jpeg, webp, docx, html, md, txt)", kind=KIND)
    family, fmt = _MEDIA[media]
    return name, media, (family if family != "image" else f"image:{fmt}")


def _check_magic(body: bytes, fmt: str) -> None:
    """Byte check of a DECLARED pdf. Images do not trust the declaration: they go through
    :func:`normalize_image` (#2697)."""
    signatures = _MAGIC.get(fmt)
    if signatures and not body.startswith(signatures):
        raise OperationError(f"read_ref (document): [{IMAGE_BAD}] nội dung tệp không phải "
                             f"{fmt}", kind=KIND)


def _sniff_image(body: bytes) -> str | None:
    """The REAL image format from the leading bytes — ``png`` / ``jpeg`` / ``webp`` — or
    ``None``. The extension / mime of an attachment is typed by a person and cannot be
    trusted (#2697: a WEBP named ``.png``)."""
    if body.startswith(b"\x89PNG"):
        return "png"
    if body.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if body[0:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "webp"
    return None


def _webp_to_png(body: bytes) -> bytes:
    """PNG bytes of a WEBP (first frame if animated): the one conversion an image gets
    before OCR / extract (#2697; spec ocr-core-quality R-3). Done in memory; a broken file
    is OUR loud ``[image_bad]``."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(body)) as image:
            image.seek(0)
            alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
            out = io.BytesIO()
            image.convert("RGBA" if alpha else "RGB").save(out, format="PNG")
            return out.getvalue()
    except Exception as exc:  # noqa: BLE001 — a broken image is OUR loud error
        raise OperationError(f"read_ref (document): [{IMAGE_BAD}] không mở được ảnh "
                             f"({type(exc).__name__})", kind=KIND) from exc


def normalize_image(body: bytes, declared: str) -> tuple[bytes, str]:
    """``(png or jpeg bytes, real media type)`` of an image attachment declared as
    ``declared`` — the ONE image-type rule of ``read_ref`` and ``extract`` (#2697).

    The type comes from the BYTES, never from the mime / extension. The media type is the
    real one (``image/png`` | ``image/jpeg`` | ``image/webp``); a WEBP comes back as PNG
    bytes (Pillow, in memory) but keeps ``image/webp`` for metadata. Bytes that are none of
    the three ⇒ loud ``[image_bad]`` naming the declared type."""
    real = _sniff_image(body)
    if real is None:
        raise OperationError(f"read_ref (document): [{IMAGE_BAD}] nội dung tệp không phải "
                             f"{declared} (theo byte: không phải ảnh png/jpeg/webp)", kind=KIND)
    return (_webp_to_png(body) if real == "webp" else body), f"image/{real}"


def _require_self_hosted_vision() -> None:
    from services.api.config_llm import tier_is_self_hosted  # the ONE classification (GOV2)

    if not tier_is_self_hosted("vision"):
        raise OperationError(f"read_ref (document): [{OCR_SERVICE_FAILED}:"
                             "vision_not_self_hosted] OCR chỉ chạy trên tier vision tự host "
                             "(ảnh chứng từ không redact được) — tier vision hiện không "
                             "phải nhà cung cấp tự host", kind=KIND)


def _split_pages(markdown: str) -> dict[int, str]:
    """``{page: text}`` of OCR markdown in the ``<!-- page: N -->`` format pdf_ocr emits."""
    out: dict[int, str] = {}
    current = None
    for line in markdown.split("\n"):
        stripped = line.strip()
        if stripped.startswith("<!-- page:") and stripped.endswith("-->"):
            current = int(stripped[len("<!-- page:"):-3].strip())
            out[current] = ""
        elif current is not None:
            out[current] = (out[current] + "\n" + line) if out[current] else line
    return {k: v.strip() for k, v in out.items()}


def _simulated(ctx: OpContext) -> None:
    """A trial never calls a model: record the OCR it skipped."""
    ctx.extra.setdefault("_llm_simulated", []).append(ctx.extra.get("_current_op_id") or KIND)


def _run_ocr(ctx: OpContext, tenant: str, pages: int, call: Any) -> dict[int, str]:
    """``{page: text}`` of ONE OCR run — the gate, key, refusal codes and audit shared by a
    PDF and an image. ``call(page_key) -> OcrResult`` does the OCR itself."""
    from services.runtime import workflow_ocr
    from services.runtime.knowledge import pdf_ocr

    _require_self_hosted_vision()
    if not tenant:
        raise OperationError("read_ref (document): thiếu tenant — ảnh trang OCR phải "
                             "nằm dưới tiền tố của tenant (fail-closed)", kind=KIND)
    run_id = str(ctx.extra.get("run_id") or "unscoped")
    try:
        result = call(lambda digest, n: workflow_ocr.page_key(tenant, run_id, digest, n))
    except pdf_ocr.OcrPageCapExceeded as exc:
        raise OperationError(f"read_ref (document): {exc.page_count} trang cần OCR, "
                             f"vượt giới hạn {exc.cap}", kind=KIND) from exc
    except pdf_ocr.OcrUnavailable as exc:
        code = IMAGE_BAD if exc.reason in _FILE_OCR_REASONS else OCR_SERVICE_FAILED
        raise OperationError(f"read_ref (document): [{code}:{exc.reason}] OCR không chạy "
                             f"được ({exc.reason})", kind=KIND) from exc
    workflow_ocr.audit_ocr(ctx.extra.get("store"), tenant_id=tenant,
                           run_id=ctx.extra.get("run_id"), pages=pages)
    return _split_pages(result.markdown)


def _pdf_pages(body: bytes, name: str, ctx: OpContext, tenant: str) -> list[tuple[int, str, str]]:
    """``[(page, text, source)]`` of one PDF: text layer, OCR for the thin pages."""
    from services.runtime.knowledge import pdf_ocr
    from services.runtime.knowledge.pdf_pages import inspect_pdf_pages, thin_text_pages

    pages = inspect_pdf_pages(body, name)
    if not pages:
        raise OperationError("read_ref (document): không mở được tệp PDF", kind=KIND)
    thin = thin_text_pages(pages)
    ocr: dict[int, str] = {}
    source = "ocr"
    if thin and ctx.extra.get("trial"):
        _simulated(ctx)
        source = "simulated"
    elif thin:
        ocr = _run_ocr(ctx, tenant, len(thin), lambda key: pdf_ocr.ocr_pdf_to_markdown(
            body, filename=name, tenant_id=tenant, page_count=len(thin), pages=thin,
            page_key=key))
    return [(p.number, ocr.get(p.number, "") if p.number in thin else p.text,
             source if p.number in thin else "text_layer") for p in pages]


def _image_pages(body: bytes, declared: str, name: str, ctx: OpContext,
                 tenant: str) -> tuple[list[tuple[int, str, str]], str]:
    """``([(1, text, source)], real media type)`` of one image: OCR'd as ONE page straight
    from the :func:`normalize_image` bytes (R-3) — never wrapped into a PDF."""
    from services.runtime.knowledge import pdf_ocr

    image, media = normalize_image(body, declared)
    if ctx.extra.get("trial"):
        _simulated(ctx)
        return [(1, "", "simulated")], media
    sent = "image/jpeg" if media == "image/jpeg" else "image/png"  # WEBP arrives as PNG
    ocr = _run_ocr(ctx, tenant, 1, lambda key: pdf_ocr.ocr_image_to_markdown(
        image, media_type=sent, filename=name, tenant_id=tenant, page_key=key))
    return [(1, ocr.get(1, ""), "ocr")], media


def _plain_text(body: bytes, name: str) -> str:
    """A text/plain file as UTF-8 text (strict: a byte that is not UTF-8 fails loud, never
    a silent replacement character). The size cap is read_ref_bytes' MAX_REF_BYTES."""
    try:
        return body.decode("utf-8").removeprefix("\ufeff").strip()
    except UnicodeDecodeError as exc:
        raise OperationError(f"read_ref (document): [{IMAGE_BAD}] tệp {name} không phải chữ "
                             f"UTF-8 (byte {exc.start})", kind=KIND) from exc


def _office_pages(body: bytes, name: str, fmt: str, ctx: OpContext) -> list[tuple[int, str, str]]:
    from services.runtime.document_content import materialize_document
    from services.runtime.document_transport import resolve_document

    envelope = materialize_document(body, format_id=fmt, filename=name,
                                    store=ctx.extra.get("document_store"))
    return [(1, resolve_document(envelope, store=ctx.extra.get("document_store")),
             "text_layer")]


def read_document(data: Any, params: dict, ctx: OpContext) -> dict:
    from services.api.config import settings
    from services.runtime.document_transport import make_envelope
    from services.runtime.knowledge.pdf_pages import MIN_PDF_CHARS_PER_PAGE
    from services.runtime.object_refs import read_ref_bytes

    from .read_ref import MAX_REF_BYTES, _int_param

    max_files = _int_param(params, "max_files", MAX_FILES_DEFAULT, MAX_FILES_CEILING)
    items = _attachments(data)
    if len(items) > max_files:
        raise OperationError(f"read_ref (document): {len(items)} tệp, vượt giới hạn "
                             f"{max_files}", kind=KIND)
    tenant = str(ctx.extra.get("tenant_id") or ctx.extra.get("tenant_of") or "")
    blocks: list[str] = []
    length = 0
    anchors, described, low = [], [], []

    def emit(text: str) -> int:
        nonlocal length
        if blocks:
            length += 1  # the "\n" joiner
        start = length
        blocks.append(text)
        length += len(text)
        return start

    for index, (ref, mime) in enumerate(items, start=1):
        name, media, family = _media(ref, mime)
        body = read_ref_bytes(ref, max_bytes=MAX_REF_BYTES, extra=ctx.extra, kind=KIND)
        if family == "pdf":
            _check_magic(body, "pdf")
            pages = _pdf_pages(body, name, ctx, tenant)
        elif family.startswith("image:"):
            pages, media = _image_pages(body, family.split(":", 1)[1], name, ctx,
                                        tenant)  # real type, not the claim
        elif family == "text":
            pages = [(1, _plain_text(body, name), "text_layer")]
        else:
            pages = _office_pages(body, name, _MEDIA[media][1], ctx)
        emit(f"<!-- attachment: {index} -->")
        for number, text, source in pages:
            emit(f"<!-- page: {number} -->")
            start = emit(text) if text else length
            anchors.append({"attachment": index, "page": number, "start": start,
                            "end": start + len(text), "source": source})
            if source == "ocr" and len(text) < MIN_PDF_CHARS_PER_PAGE:
                low.append({"attachment": index, "page": number})
        described.append({"index": index, "filename": name, "media_type": media,
                          "pages": len(pages), "sha256": hashlib.sha256(body).hexdigest(),
                          "ocr_pages": [p for p, _t, s in pages if s != "text_layer"]})
    text = "\n".join(blocks)
    if not any(a["end"] > a["start"] for a in anchors) and not ctx.extra.get("trial"):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào "
                             "từ tệp đính kèm — cần người kiểm chứng từ", kind=KIND)
    logger.info("read_ref document: %d file(s), %d page(s), %d OCR'd", len(described),
                len(anchors), sum(len(d["ocr_pages"]) for d in described))
    metadata = {"format": "attachments", "attachments": described, "anchors": anchors,
                "ocr_low_text_pages": low}
    return make_envelope(text, metadata, inline_max_bytes=settings.doc_inline_max_bytes,
                         store=ctx.extra.get("document_store"),
                         run_id=str(ctx.extra.get("run_id") or "unscoped"),
                         step_id=str(ctx.extra.get("step_id") or KIND))


__all__ = ["IMAGE_BAD", "IMAGE_NO_TEXT", "MAX_FILES_CEILING", "MAX_FILES_DEFAULT",
           "OCR_SERVICE_FAILED", "normalize_image", "read_document"]
