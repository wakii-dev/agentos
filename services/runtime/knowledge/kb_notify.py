"""KB lifecycle notifications (spec kb-doc-faq-lifecycle R-16, BR-15, OQ-5).

Observability + Governance component of the harness. Two halves:

* :func:`emit` — called INSIDE the caller's transaction by every event path. It writes
  one outbox row in ``kb_job_run`` (``job = 'kb_notify.<event>'``, ``outcome =
  'running'`` = pending, ``detail`` = the payload), so a rolled-back event leaves no
  message and a committed one is never lost. ``dedupe_key`` makes a re-emit a no-op
  (the daily job's digests, one BR-06 (a) notice per empty episode).
* :func:`deliver_pending` — resolves recipients at delivery time (Cấp 2 of the document
  category's department from the identity directory — ``department_access.level_holders``,
  ADR-0097; a directory fault ends the row ``failed`` / ``directory_unavailable``; the
  author named in the payload; the AI-quality team from ``kb_lifecycle_setting``
  ``ai_quality_recipients``), looks their address up through the SAME directory the
  ``notify_send`` activity uses, and sends through the ONE registered sender
  ``services.notifications.service.send_text``. Each row ends ``ok`` / ``partial`` /
  ``failed`` with the per-recipient result in ``detail.delivery`` — fail-loud (ERROR
  log + ``agentos_kb_notify_total{event,outcome}``) and never raised to the caller:
  FPT Chat on CI is known-broken (TD-2060) and the Portal (``routes_kb_warnings`` +
  the approval badges) is the guaranteed channel. Delivery is at-most-once: a failed
  row is not re-sent (no spam on a broken channel); the Portal still shows the work.

The daily job flushes every pending row (backstop); the API write wrappers
(``faq_errors`` / ``doc_errors``) call :func:`flush_emitted` AFTER their commit so the
events of that request go out at once ("báo ngay"), off the request thread.
"""
from __future__ import annotations

import json
import logging
import threading
from collections import Counter as _Tally
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Iterator

from prometheus_client import Counter
from psycopg.rows import dict_row

from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

logger = logging.getLogger(__name__)

JOB_PREFIX = "kb_notify."
#: Tenants whose events this context enqueued and has not flushed yet (:func:`flush_emitted`).
_EMITTED: ContextVar[frozenset[str]] = ContextVar("kb_notify_emitted", default=frozenset())
PORTAL_PATH = "/kb-admin"
SETTING_AI_RECIPIENTS = "ai_quality_recipients"

EVENT_FAQ_WAITING_AUTHOR = "faq_waiting_author"      # FAQ ở Mở → người upload
EVENT_FAQ_WAITING_LEAD = "faq_waiting_lead"          # FAQ chờ Cấp 2 (cả thêm lẻ)
EVENT_FAQ_CHANGED_BY_LEAD = "faq_changed_by_lead"    # Cấp 2 sửa / huỷ → NV đã duyệt/thêm
EVENT_EMPTY_FAQ_SERVING = "empty_faq_serving"        # BR-06 (a) báo ngay
EVENT_EMPTY_FAQ_DIGEST = "empty_faq_digest"          # BR-06 danh sách của job
EVENT_AI_NO_FAQ = "ai_no_faq"                        # AI sinh 0 FAQ
EVENT_PROCESSING_ERROR = "processing_error"          # lỗi xử lý kỹ thuật
EVENT_CUTOVER_OVERDUE = "cutover_overdue"            # cutover hoãn quá hạn
EVENT_EXPIRING_SOON = "expiring_soon"                # sắp hết hiệu lực
EVENT_OCR_OVER_SLA = "ocr_over_sla"                  # chờ duyệt OCR quá SLA
EVENT_QUALITY_BREACH = "quality_breach"              # chỉ số AI vượt ngưỡng (BR-17)
EVENT_FAQ_OVER_SLA = "faq_over_sla"                  # FAQ chờ duyệt quá SLA (v2 R-32)

#: Who receives each event (BR-15). ``uploader`` = ``kb_document.uploader_username``;
#: ``lead`` = ``kb.lead`` holders of the document's (or payload's) department, from the
#: identity directory (``department_access.level_holders``);
#: ``author`` = ``payload['author']``; ``ai_team`` = setting ``ai_quality_recipients``.
RECIPIENTS: dict[str, tuple[str, ...]] = {
    EVENT_FAQ_WAITING_AUTHOR: ("uploader",),
    EVENT_FAQ_WAITING_LEAD: ("lead",),
    EVENT_FAQ_CHANGED_BY_LEAD: ("author",),
    EVENT_EMPTY_FAQ_SERVING: ("lead",),
    EVENT_EMPTY_FAQ_DIGEST: ("lead",),
    EVENT_AI_NO_FAQ: ("uploader", "lead"),
    EVENT_PROCESSING_ERROR: ("uploader", "lead"),
    EVENT_CUTOVER_OVERDUE: ("lead",),
    EVENT_EXPIRING_SOON: ("lead",),
    EVENT_OCR_OVER_SLA: ("uploader",),
    EVENT_QUALITY_BREACH: ("ai_team",),
    EVENT_FAQ_OVER_SLA: ("uploader", "lead"),
}
EVENT_KINDS = tuple(RECIPIENTS)

_TEMPLATES: dict[str, str] = {
    EVENT_FAQ_WAITING_AUTHOR:
        "Văn bản {doc} có {count} FAQ đang ở trạng thái Mở, chờ anh/chị duyệt cấp 1.",
    EVENT_FAQ_WAITING_LEAD:
        "Văn bản {doc} có {count} FAQ đang chờ Trưởng bộ phận duyệt.",
    EVENT_FAQ_CHANGED_BY_LEAD:
        "FAQ {faq} của văn bản {doc} đã được Trưởng bộ phận {action}{reason}.",
    EVENT_EMPTY_FAQ_SERVING:
        "Văn bản {doc} đang tra cứu nhưng không còn FAQ Đã duyệt nào. Anh/chị hãy gỡ "
        "văn bản, thêm lẻ FAQ hoặc từ chối thay thế nếu là bản thay thế.",
    EVENT_EMPTY_FAQ_DIGEST:
        "Danh sách văn bản thiếu FAQ cần kiểm tra ({count}): {docs}.",
    EVENT_AI_NO_FAQ:
        "AI xử lý xong văn bản {doc} nhưng không sinh được FAQ nào. Anh/chị có thể "
        "thêm lẻ FAQ cho văn bản này.",
    EVENT_PROCESSING_ERROR:
        "Xử lý văn bản {doc} bị lỗi{reason}. Người upload có thể gỡ hoặc tải lại file.",
    EVENT_CUTOVER_OVERDUE:
        "Bản thay thế {doc} đã tới ngày hiệu lực {date} nhưng chưa đủ điều kiện thay "
        "thế. FAQ chưa duyệt: {faqs}.",
    EVENT_EXPIRING_SOON:
        "Văn bản {doc} sẽ hết hiệu lực ngày {date}.",
    EVENT_OCR_OVER_SLA:
        "Văn bản {doc} đang chờ duyệt OCR quá {sla} ngày làm việc.",
    EVENT_QUALITY_BREACH:
        "Chỉ số chất lượng FAQ do AI sinh vượt ngưỡng: {breaches}.",
    EVENT_FAQ_OVER_SLA:
        "Văn bản {doc} có {count} FAQ chờ duyệt quá {sla} ngày làm việc.",
}
if set(_TEMPLATES) != set(RECIPIENTS):  # drift ⇒ fail at import
    raise RuntimeError("kb_notify templates and recipients drifted")

KB_NOTIFY_TOTAL = Counter(
    "agentos_kb_notify_total", "KB lifecycle notifications by event and final outcome",
    ["event", "outcome"])


def _count(event: str, outcome: str) -> None:
    try:
        KB_NOTIFY_TOTAL.labels(event, outcome).inc()
    except Exception:  # noqa: BLE001 - metrics are best-effort, never change an outcome
        logger.debug("kb notify metric failed", exc_info=True)


def _rows(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


# ── emit (outbox write, caller's transaction) ────────────────────────────────


def emit(conn: Any, tenant_id: str, event: str, *, document_id: int | None = None,
         dedupe_key: str | None = None, **payload: Any) -> int | None:
    """Enqueue one notification. Returns the outbox row id, ``None`` when
    ``dedupe_key`` was already enqueued for this event, or when it concerns the technical
    department ``eval`` (D-17: no notifications). Unknown event ⇒ ``ValueError``."""
    if event not in RECIPIENTS:
        raise ValueError(f"unknown kb notify event {event!r}")
    if EVAL_DEPARTMENT in (payload.get("department_slug"),
                           _document(conn, tenant_id, document_id).get("department_slug")):
        _count(event, "suppressed_eval")   # golden category: measured, never notified
        return None
    job = JOB_PREFIX + event
    if dedupe_key and _rows(conn, "SELECT 1 FROM kb_job_run WHERE tenant_id = %s AND job = %s "
                                  "AND detail->>'dedupe_key' = %s LIMIT 1",
                            (tenant_id, job, dedupe_key)):
        return None
    detail = {"event": event, "document_id": document_id, "dedupe_key": dedupe_key,
              "payload": payload}
    row = _rows(conn, "INSERT INTO kb_job_run (tenant_id, job, outcome, detail) "
                      "VALUES (%s, %s, 'running', %s::jsonb) RETURNING id",
                (tenant_id, job, json.dumps(detail, default=str)))
    _EMITTED.set(_EMITTED.get() | {tenant_id})
    return int(row[0]["id"])


# ── recipients ───────────────────────────────────────────────────────────────


def _document(conn: Any, tenant_id: str, document_id: int | None) -> dict[str, Any]:
    if document_id is None:
        return {}
    rows = _rows(conn,
                 "SELECT d.id, d.display_code, d.title, d.uploader_username, "
                 "NULLIF(c.owner_department_slug, '') AS department_slug "
                 "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
                 "LEFT JOIN kb_category c ON c.id = d.category_id "
                 "WHERE d.id = %s AND col.tenant_id = %s", (int(document_id), tenant_id))
    return rows[0] if rows else {}


#: ``(tenant_id, department, level) -> usernames`` — the directory lookup (injectable).
Holders = Callable[[str, str, str], list[str]]


def _default_holders(tenant_id: str, department: str, level: str) -> list[str]:
    from .department_access import level_holders

    return level_holders(tenant_id, department, level)


def department_leads(tenant_id: str, department: str | None, *,
                     holders: Holders | None = None) -> list[str]:
    """``kb.lead`` holders of ``department`` (identity directory). Raises
    ``DirectoryUnavailableError`` when the directory cannot answer."""
    from services.runtime.migrations.kb_doc_faq_lifecycle_data import ROLE_LEAD

    if not department:
        return []
    return list((holders or _default_holders)(tenant_id, department, ROLE_LEAD))


def resolve_recipients(conn: Any, tenant_id: str, event: str, *,
                       document_id: int | None = None,
                       payload: dict[str, Any] | None = None,
                       holders: Holders | None = None) -> list[str]:
    """Usernames that receive ``event`` (BR-15), sorted, de-duplicated (case-blind)."""
    from .kb_warnings import lifecycle_setting

    payload = payload or {}
    doc = _document(conn, tenant_id, document_id)
    names: list[str] = []
    for who in RECIPIENTS[event]:
        if who == "uploader":
            names.append(str(doc.get("uploader_username") or ""))
        elif who == "lead":
            names += department_leads(tenant_id, payload.get("department_slug")
                                      or doc.get("department_slug"), holders=holders)
        elif who == "author":
            names.append(str(payload.get("author") or ""))
        elif who == "ai_team":
            configured = lifecycle_setting(conn, tenant_id, SETTING_AI_RECIPIENTS, default=[])
            names += [str(n) for n in (configured or [])]
    seen: dict[str, str] = {}
    for name in names:
        if name.strip():
            seen.setdefault(name.strip().lower(), name.strip())
    return sorted(seen.values(), key=str.lower)


# ── render ───────────────────────────────────────────────────────────────────


def _doc_label(doc: dict[str, Any], payload: dict[str, Any]) -> str:
    code = doc.get("display_code") or payload.get("display_code") or ""
    title = doc.get("title") or payload.get("title") or ""
    label = " – ".join(p for p in (code, f"«{title}»" if title else "") if p)
    return label or f"#{doc.get('id') or payload.get('document_id') or '?'}"


def _breach(b: dict[str, Any]) -> str:
    """One threshold breach (``faq_quality_metrics.check_thresholds`` item)."""
    scope = b.get("scope") or {}
    where = (scope.get("display_code") or (f"{scope.get('since', '')}–{scope.get('until', '')}"
             if scope.get("since") else "")) if isinstance(scope, dict) else str(scope)
    reason = f" [{b['reason_code']}]" if b.get("reason_code") else ""
    return (f"{b.get('metric')}{reason} {b.get('value')} > "
            f"{b.get('max_ratio', b.get('threshold'))}" + (f" ({where})" if where else ""))


def render(event: str, doc: dict[str, Any], payload: dict[str, Any], *, link: str) -> str:
    fields = {"doc": _doc_label(doc, payload), "count": payload.get("count", ""),
              "faq": payload.get("faq_label") or f"#{payload.get('faq_id', '?')}",
              "action": "huỷ" if payload.get("action") == "cancel" else "sửa",
              "reason": f" ({payload['reason']})" if payload.get("reason") else "",
              "date": payload.get("date", ""), "sla": payload.get("sla", ""),
              "docs": "; ".join(payload.get("documents") or []) or "—",
              "faqs": "; ".join(f"F{f.get('display_seq') or f.get('faq_id')}: "
                                f"{f.get('question', '')}"
                                for f in payload.get("pending_faq") or []) or "không có",
              "breaches": "; ".join(_breach(b) for b in payload.get("breaches") or []) or "—"}
    return f"{_TEMPLATES[event].format(**fields)} Xem tại {link}"


def _portal_link(tenant_id: str) -> str:
    from services.api.config_tunables import integration_url

    base = (integration_url("portal", "", tenant_id) or "").rstrip("/")
    return f"{base}{PORTAL_PATH}"


# ── delivery ─────────────────────────────────────────────────────────────────


def _default_send(recipients: list[str], text: str, *, tenant_id: str) -> Any:
    from services.notifications.service import send_text

    return send_text(recipients, text, tenant_id=tenant_id)


def _default_email_of(username: str) -> str | None:
    from services.runtime.activities.notify_send import _keycloak_email

    return _keycloak_email(username)


def _deliver_one(conn: Any, tenant_id: str, row: dict[str, Any], *,
                 send: Callable[..., Any], email_of: Callable[[str], str | None],
                 holders: Holders | None = None) -> dict:
    from services.runtime.keycloak_client import DirectoryUnavailableError

    detail = row["detail"] if isinstance(row["detail"], dict) else json.loads(row["detail"])
    event, payload = detail["event"], detail.get("payload") or {}
    try:
        users = resolve_recipients(conn, tenant_id, event, payload=payload,
                                   document_id=detail.get("document_id"), holders=holders)
    except DirectoryUnavailableError as exc:   # fail-loud: recorded, never "no recipient"
        return {"outcome": "failed", "reason": "directory_unavailable",
                "error": exc.reason, "recipients": []}
    if not users:
        reason = ("ai_quality_recipients_not_configured"
                  if "ai_team" in RECIPIENTS[event] else "no_recipients")
        return {"outcome": "failed", "reason": reason, "recipients": []}
    emails, missing = [], {}
    for user in users:
        try:
            email = email_of(user)
        except Exception as exc:  # noqa: BLE001 - directory fault recorded per recipient
            missing[user] = f"directory_unavailable:{type(exc).__name__}"
            continue
        if email:
            emails.append(email)
        else:
            missing[user] = "no_address"
    if not emails:
        return {"outcome": "failed", "reason": "no_address", "recipients": users,
                "missing": missing}
    doc = _document(conn, tenant_id, detail.get("document_id"))
    result = send(emails, render(event, doc, payload, link=_portal_link(tenant_id)),
                  tenant_id=tenant_id)
    channel = str(getattr(result, "outcome", "") or "error")
    if channel == "disabled":  # the channel is off by configuration: Portal only (OQ-5)
        outcome = "ok"
    elif channel == "sent":
        outcome = "partial" if missing else "ok"
    else:
        outcome = "failed"
    return {"outcome": outcome, "channel": channel, "recipients": users, "missing": missing,
            "error": str(getattr(result, "error", "") or "")}


def deliver_pending(conn: Any, tenant_id: str, *, send: Callable[..., Any] | None = None,
                    email_of: Callable[[str], str | None] | None = None,
                    holders: Holders | None = None, limit: int = 500) -> dict[str, Any]:
    """Send every pending notification of ``tenant_id`` once. Never raises for one
    event: its fault is recorded on its row (``failed`` + reason) and counted.

    At-most-once: rows are claimed ONE at a time (``SKIP LOCKED``) and each outcome is
    COMMITTED right after its send, so neither a concurrent flusher nor a later failure
    / retry of the caller can send a delivered row again."""
    send, email_of = send or _default_send, email_of or _default_email_of
    tally: _Tally[str] = _Tally()
    delivered = 0
    while delivered < int(limit):
        claimed = _rows(conn, "SELECT id, job, detail FROM kb_job_run WHERE tenant_id = %s "
                              "AND job LIKE %s AND outcome = 'running' ORDER BY id LIMIT 1 "
                              "FOR UPDATE SKIP LOCKED", (tenant_id, JOB_PREFIX + "%"))
        if not claimed:
            break
        row = claimed[0]
        delivered += 1
        event = str(row["job"])[len(JOB_PREFIX):]
        try:
            with conn.transaction():
                delivery = _deliver_one(conn, tenant_id, row, send=send, email_of=email_of,
                                        holders=holders)
        except Exception as exc:  # noqa: BLE001 - one bad event must not stop the rest
            logger.exception("kb notify %s (row %s) crashed", event, row["id"])
            delivery = {"outcome": "failed", "reason": f"error:{type(exc).__name__}"}
        outcome = delivery.pop("outcome")
        _rows(conn, "UPDATE kb_job_run SET outcome = %s, finished_at = NOW(), "
                    "detail = detail || jsonb_build_object('delivery', %s::jsonb) "
                    "WHERE id = %s", (outcome, json.dumps(delivery, default=str), row["id"]))
        conn.commit()
        _count(event, outcome)
        tally[outcome] += 1
        if outcome == "failed":
            logger.error("kb notify %s FAILED tenant=%s row=%s: %s", event, tenant_id,
                         row["id"], delivery)
        elif outcome == "partial":
            logger.warning("kb notify %s partial tenant=%s row=%s: %s", event, tenant_id,
                           row["id"], delivery.get("missing"))
    return {"delivered": delivered, "outcomes": dict(tally)}


@contextmanager
def _connection() -> Iterator[Any]:
    from services.runtime.store import Store

    with Store()._conn() as conn:  # noqa: SLF001 - the canonical pooled door
        yield conn


def flush_emitted(start: Callable[..., Any] | None = None) -> list[str]:
    """R-16 "báo ngay": deliver what this context's (committed) events enqueued, on a
    daemon thread so the request never waits on the directory / channel. Call AFTER the
    commit; returns the tenants scheduled. A fault is logged and the rows stay pending
    for the daily job (backstop) — never raised to the caller."""
    tenants = sorted(_EMITTED.get())
    _EMITTED.set(frozenset())
    for tenant_id in tenants:
        (start or _start_thread)(_flush_logged, tenant_id)
    return tenants


def _start_thread(target: Callable[..., Any], tenant_id: str) -> None:
    threading.Thread(target=target, args=(tenant_id,), daemon=True,
                     name=f"kb-notify-{tenant_id}").start()


def _flush_logged(tenant_id: str) -> None:
    try:
        flush(tenant_id)
    except Exception:  # noqa: BLE001 - background delivery: rows stay pending for the job
        logger.exception("kb notify flush failed tenant=%s — rows stay pending", tenant_id)


def flush(tenant_id: str, **kwargs: Any) -> dict[str, Any]:
    """Deliver pending rows on a fresh connection — call AFTER the event committed."""
    with _connection() as conn:
        result = deliver_pending(conn, tenant_id, **kwargs)
        conn.commit()
    return result


__all__ = [
    "EVENT_AI_NO_FAQ", "EVENT_CUTOVER_OVERDUE", "EVENT_EMPTY_FAQ_DIGEST",
    "EVENT_EMPTY_FAQ_SERVING", "EVENT_EXPIRING_SOON", "EVENT_FAQ_CHANGED_BY_LEAD",
    "EVENT_FAQ_WAITING_AUTHOR", "EVENT_FAQ_WAITING_LEAD", "EVENT_KINDS",
    "EVENT_FAQ_OVER_SLA", "EVENT_OCR_OVER_SLA", "EVENT_PROCESSING_ERROR", "EVENT_QUALITY_BREACH",
    "JOB_PREFIX",
    "KB_NOTIFY_TOTAL", "RECIPIENTS", "SETTING_AI_RECIPIENTS", "deliver_pending",
    "department_leads", "emit", "flush", "flush_emitted", "render", "resolve_recipients",
]
