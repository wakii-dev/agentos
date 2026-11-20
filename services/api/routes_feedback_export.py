"""``GET /feedback/export`` — the AI team's report export (spec platform-feedback 1d,
R-22, R-23, AD-38…AD-40; contract operation ``export_feedback``).

Own file to keep ``routes_feedback.py`` under its 400-LOC budget (AD-39), registered by
``_v2_bootstrap`` BEFORE the feedback router: ``/feedback/{feedback_id}`` would
otherwise capture ``/feedback/export``. Same gates as the triage queue — the kill
switch (router dependency, 404 while off), a HUMAN with ``feedback.triage`` (service
principals ⇒ 403) — and the same filter rule (``listing.filters``), so the file matches
the queue the team filtered. Pull, not push (AD-38): no sync to an outside sheet.

Over :data:`~services.runtime.feedback.export.MAX_ROWS` matched rows the request fails
LOUD (422 ``FEEDBACK_EXPORT_TOO_LARGE`` with the matched count) — never a truncated
file. Every export is audited (``feedback.exported``: filters + row count).
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from services.runtime import feedback as fb
from services.runtime.feedback import export as fb_export
from services.runtime.feedback import listing as fb_listing

from .auth import Principal
from .config_integrations import get_portal_public_url
from .routes_feedback import _errors, _feature_gate, _get_store, require_triage

router = APIRouter(prefix="/feedback", tags=["feedback"],
                   dependencies=[Depends(_feature_gate)])


@router.get("/export")
def export_feedback(
    format: str = Query("xlsx", description="xlsx | csv"),  # noqa: A002 — contract name
    status: str | None = Query(None),
    category: str | None = Query(None),
    tenant_id: str | None = Query(None),
    p: Principal = Depends(require_triage),
) -> Response:
    """Filtered reports as ``xlsx`` ("Báo cáo" + "Tổng hợp" + "Tệp đính kèm") or
    ``csv``, newest first, with absolute report + file download links (R-26)."""
    filters = {"status": status, "category": category, "tenant_id": tenant_id or None}
    with _errors():
        if format not in fb_export.FORMATS:
            raise fb.FeedbackValidationError(
                f"format không hợp lệ: {format!r} (cho phép: {fb_export.FORMATS})")
        store = _get_store()
        rows = fb_listing.export_rows(store, **filters, max_rows=fb_export.MAX_ROWS)
        if len(rows) > fb_export.MAX_ROWS:
            total = fb_listing.count_rows(store, **filters)
            fb.count("agentos_feedback_rejected_total", "Feedback requests refused",
                     reason="FEEDBACK_EXPORT_TOO_LARGE")
            raise HTTPException(422, {
                "error": "FEEDBACK_EXPORT_TOO_LARGE",
                "detail": (f"Có {total} báo cáo khớp bộ lọc, vượt giới hạn "
                           f"{fb_export.MAX_ROWS} dòng mỗi lần xuất. Hãy lọc theo trạng "
                           "thái, loại hoặc tenant rồi xuất lại."),
                "total": total, "max_rows": fb_export.MAX_ROWS})
        files = fb_listing.export_attachments(store, [r["feedback_id"] for r in rows])
        rows, files = fb_export.with_links(rows, files, get_portal_public_url())
        body = fb_export.render(rows, format, files)
    store.audit(event_type="feedback.exported", actor=p.username,
                tenant_id=tenant_id or "",
                payload={"format": format, "filters": filters, "row_count": len(rows)})
    filename = f"feedback-{datetime.now(fb_export.BUSINESS_TZ):%Y%m%d}.{format}"
    return Response(content=body, media_type=fb_export.MEDIA_TYPES[format], headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store"})


__all__ = ["export_feedback", "router"]
