"""AI FAQ-generation quality metrics M1–M9 and thresholds (spec kb-doc-faq-lifecycle R-19, D-11, BR-17).

CONTRACT (fixed by the orchestrator; T-7 implements, the jobs of T-6 call
:func:`check_thresholds`):

* ``compute(conn, tenant_id, *, since, until, model_version=None, prompt_version=None,
  source_kind=None, department_slug=None) -> dict`` — M1..M9 with numerators/denominators.
* ``check_thresholds(conn, tenant_id, *, period, today) -> list[dict]`` — breaches of the
  configured thresholds (``kb_quality_threshold``) for ``period`` in {"document", "week"};
  each item names the metric, scope, value, threshold. Read-only; the caller notifies.

Observability component of the harness: every number is recomputed from the decision
facts (SQL in :mod:`faq_quality_sql`, which also states the §11.1 / §11.2 definitions),
so it is reproducible and never drifts from a second aggregate table (D-11).

Every metric is ``{"numerator", "denominator", "value"}`` — ``value`` is ``None`` when the
denominator is 0 (no data is not 0 %). Both functions take an optional ``departments``
(the caller's visible departments, ``department_access.visible_departments``; ``None`` =
all) so an API caller only ever aggregates what they may see.

Thresholds (§11.3) are DATA: a (metric, period) the seed expects but no active row
configures is reported as ``kind = "not_configured"`` and not checked — never a number
invented here. Items of :func:`check_thresholds`: ``kind`` ∈ {``breach``,
``not_configured``, ``not_supported``}; only ``breach`` items call for a notification.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Collection
from zoneinfo import ZoneInfo

from services.runtime.migrations.kb_doc_faq_lifecycle_data import SEED_QUALITY_THRESHOLDS

from . import faq_quality_sql as q

PERIOD_DOCUMENT = "document"
PERIOD_WEEK = "week"
PERIODS = (PERIOD_DOCUMENT, PERIOD_WEEK)
#: Length of the ``week`` window: the 7 local days BEFORE ``today`` (``[today-7, today)``),
#: so a run on Monday measures the week that just ended.
WEEK_DAYS = 7
#: The cancel code §11.1 counts but flags for a human review.
FLAG_CODE = "KHAC"
#: Size of the M8 extract inside :func:`compute` (the full list is :func:`documents`).
M8_TOP = 20
#: Week metrics whose minimum sample is NOT their own denominator (§11.3): M1 / M3 count
#: "FAQ đã có quyết định trong tuần", M9 "FAQ thêm lẻ", REASON_SHARE every AI cancel.
_WEEK_SAMPLE = {"M1": "decided", "M3": "decided", "M9": "numerator",
                "REASON_SHARE": "cancels"}
_SUPPORTED = {PERIOD_WEEK: {"M1", "M2", "M3", "M4", "M5", "M6", "M9", "REASON_SHARE"},
              PERIOD_DOCUMENT: {"M8", "M9"}}


def record_decision(*, level: Any, decision: str, reason_code: str = "",
                    origin_kind: str = "") -> None:
    """Count one FAQ decision on ``agentos_kb_faq_decision_total`` (D-11). Called by the
    decision writers (approve / release / cancel / manual add) after their write.
    ``level`` 1 | 2; ``reason_code`` the cancel code ('' on a release ⇒ ``none``)."""
    from . import metrics as m

    m.FAQ_DECISION_TOTAL.labels(
        level=str(level or "unknown"), decision=decision or "unknown",
        reason_code=reason_code or "none", origin_kind=origin_kind or "unknown").inc()


def ratio(numerator: int, denominator: int) -> dict[str, Any]:
    """One metric value; ``value`` is ``None`` when nothing was decided."""
    value = round(numerator / denominator, 4) if denominator else None
    return {"numerator": int(numerator), "denominator": int(denominator), "value": value}


def _params(tenant_id: str, since: datetime, until: datetime, *, model_version: str | None,
            prompt_version: str | None, source_kind: str | None, department_slug: str | None,
            departments: Collection[str] | None,
            exclude_departments: Collection[str] | None = None) -> dict[str, Any]:
    return {"t": tenant_id, "since": since, "until": until,
            "dept": department_slug or None,
            "depts": sorted(departments) if departments is not None else None,
            "xdepts": sorted(exclude_departments) if exclude_departments else None,
            "src": (source_kind or "").upper() or None,
            "model": model_version or None, "prompt": prompt_version or None}


def _one(conn: Any, sql: str, params: dict[str, Any]) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return dict(cur.fetchone() or {})


def _all(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _document_item(row: dict[str, Any]) -> dict[str, Any]:
    return {"document_id": int(row["document_id"]), "title": row.get("title") or "",
            "display_code": row.get("display_code"), "department": row.get("department"),
            "M8": ratio(row["cancelled"], row["decided"]),
            "M9": ratio(row["manual_released"], row["released"])}


def compute(conn: Any, tenant_id: str, *, since: datetime, until: datetime,
            model_version: str | None = None, prompt_version: str | None = None,
            source_kind: str | None = None, department_slug: str | None = None,
            departments: Collection[str] | None = None,
            exclude_departments: Collection[str] | None = None) -> dict:
    """M1..M9 over FAQ first decided in ``[since, until)``, sliced by the filters
    (``exclude_departments``: owner departments left out — §11.3 precedence)."""
    p = _params(tenant_id, since, until, model_version=model_version,
                prompt_version=prompt_version, source_kind=source_kind,
                department_slug=department_slug, departments=departments,
                exclude_departments=exclude_departments)
    t = _one(conn, q.TOTALS_SQL, p)
    m9 = _one(conn, q.M9_SQL, p)
    m7_rows = _all(conn, q.M7_SQL, p)
    m7_total = sum(int(r["n"]) for r in m7_rows)
    excluded = {str(r["code"]): int(r["n"]) for r in _all(conn, q.EXCLUDED_SQL, p)}
    removed = int(_one(conn, q.REMOVED_UNDECIDED_SQL, p).get("n") or 0)
    docs = documents(conn, tenant_id, since=since, until=until, model_version=model_version,
                     prompt_version=prompt_version, source_kind=source_kind,
                     department_slug=department_slug, departments=departments,
                     exclude_departments=exclude_departments, limit=M8_TOP)
    decided, cancelled, published = int(t["decided"]), int(t["cancelled"]), int(t["published"])
    return {
        "filters": {"since": since.isoformat(), "until": until.isoformat(),
                    "model_version": p["model"], "prompt_version": p["prompt"],
                    "source_kind": p["src"], "department": p["dept"]},
        "decided": decided, "cancelled": cancelled, "published": published,
        "M1": ratio(cancelled, decided),
        "M2": ratio(t["m2_num"], t["m2_den"]),
        "M3": ratio(t["m3_num"], t["m3_den"]),
        "M3a": {"original": ratio(t["m3a_original_num"], t["m3a_original_den"]),
                "edited": ratio(t["m3a_edited_num"], t["m3a_edited_den"])},
        "M4": ratio(t["m4_num"], t["m4_den"]),
        "M5": ratio(t["m5_num"], decided),
        "M6": ratio(t["m6_num"], published),
        "M7": {"total": m7_total,
               "reasons": [{"code": r["code"], "count": int(r["n"]),
                            "share": ratio(r["n"], m7_total)["value"],
                            "counts_for_ai": str(r["code"]) not in excluded}
                           for r in m7_rows]},
        "M8": {"documents": docs["total"], "top": docs["items"]},
        "M9": ratio(m9["manual_released"], m9["released"]),
        "excluded": {"cancel_codes": excluded,
                     "removed_before_decision": removed},
        "flagged_manual_review": {
            "code": FLAG_CODE, "count": int(t["flagged_khac"]),
            "faq_ids": [int(r["id"]) for r in _all(conn, q.FLAGGED_SQL, p)]},
        "gate_overridden": {"ai": int(t["gate_overridden"]),
                            "all": int(m9["overridden_all"])},
    }


def documents(conn: Any, tenant_id: str, *, since: datetime, until: datetime,
              model_version: str | None = None, prompt_version: str | None = None,
              source_kind: str | None = None, department_slug: str | None = None,
              departments: Collection[str] | None = None, limit: int = 50, offset: int = 0,
              min_decided: int = 0,
              exclude_departments: Collection[str] | None = None) -> dict[str, Any]:
    """M8 (and M9) per document, worst M8 first, paged: ``{"total", "items"}``."""
    p = _params(tenant_id, since, until, model_version=model_version,
                prompt_version=prompt_version, source_kind=source_kind,
                department_slug=department_slug, departments=departments,
                exclude_departments=exclude_departments)
    rows = _all(conn, q.DOCUMENTS_SQL, {**p, "limit": max(1, int(limit)),
                                        "offset": max(0, int(offset)),
                                        "min_decided": max(0, int(min_decided))})
    return {"total": int(rows[0]["total"]) if rows else 0,
            "items": [_document_item(r) for r in rows]}


# ── thresholds (§11.3) ───────────────────────────────────────────────────────


def _zone(conn: Any, tenant_id: str) -> ZoneInfo:
    """The lifecycle's business zone (:func:`.business_date.business_timezone`, BR-08) —
    the same clock as the job and the serving predicate; no silent UTC fallback."""
    from .business_date import business_timezone

    del tenant_id  # one platform clock (business_date module docstring)
    return business_timezone(conn)


def week_window(conn: Any, tenant_id: str, today: date) -> tuple[datetime, datetime]:
    """``[today − 7 days, today)`` in the configured local time zone."""
    zone = _zone(conn, tenant_id)
    until = datetime.combine(today, time.min, tzinfo=zone)
    return until - timedelta(days=WEEK_DAYS), until


def _expected(period: str) -> list[str]:
    return [metric for metric, per, _, _ in SEED_QUALITY_THRESHOLDS if per == period]


def _limit(row: dict[str, Any]) -> dict[str, Any]:
    return {"metric": row["metric"], "period": row["period"],
            "department": row["department_slug"], "max_ratio": float(row["max_ratio"]),
            "min_count": int(row["min_count"])}


def _week_checks(conn: Any, tenant_id: str, row: dict[str, Any], window: tuple,
                 departments: Collection[str] | None,
                 exclude: Collection[str] | None) -> list[dict[str, Any]]:
    since, until = window
    m = compute(conn, tenant_id, since=since, until=until,
                department_slug=row["department_slug"], departments=departments,
                exclude_departments=exclude)
    limit = _limit(row)
    scope = {"since": since.isoformat(), "until": until.isoformat()}
    metric = row["metric"]
    if metric == "REASON_SHARE":
        total = m["M7"]["total"]
        if total < limit["min_count"]:
            return []
        return [{"kind": "breach", **limit, "scope": scope, "reason_code": r["code"],
                 **ratio(r["count"], total), "sample": total}
                for r in m["M7"]["reasons"] if r["share"] is not None
                and r["share"] > limit["max_ratio"]]
    value = m[metric]
    basis = _WEEK_SAMPLE.get(metric, "denominator")
    sample = {"decided": m["decided"], "cancels": m["M7"]["total"],
              "numerator": value["numerator"]}.get(basis, value["denominator"])
    if (value["value"] is None or sample < limit["min_count"]
            or value["value"] <= limit["max_ratio"]):
        return []
    return [{"kind": "breach", **limit, "scope": scope, **value, "sample": sample}]


def _document_checks(conn: Any, tenant_id: str, row: dict[str, Any], today: date,
                     departments: Collection[str] | None,
                     exclude: Collection[str] | None) -> list[dict[str, Any]]:
    limit = _limit(row)
    _, until = week_window(conn, tenant_id, today + timedelta(days=1))
    since = datetime(1970, 1, 1, tzinfo=timezone.utc)
    out: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = documents(conn, tenant_id, since=since, until=until,
                         department_slug=row["department_slug"], departments=departments,
                         exclude_departments=exclude, limit=500, offset=offset)
        for doc in page["items"]:
            value = doc[row["metric"]]
            sample = (value["denominator"] if row["metric"] == "M8"
                      else value["numerator"])
            if (value["value"] is not None and sample >= limit["min_count"]
                    and value["value"] > limit["max_ratio"]):
                out.append({"kind": "breach", **limit, **value, "sample": sample,
                            "scope": {"document_id": doc["document_id"],
                                      "title": doc["title"],
                                      "display_code": doc["display_code"],
                                      "department": doc["department"]}})
        offset += len(page["items"])
        if not page["items"] or offset >= page["total"]:
            return out


def check_thresholds(conn: Any, tenant_id: str, *, period: str, today: date,
                     departments: Collection[str] | None = None,
                     exclude_departments: Collection[str] | None = None) -> list[dict]:
    """Every configured threshold of ``period`` checked once (read-only).

    §11.3 precedence, per (metric, period): department-specific > tenant > shared. The
    tenant row already shadows the shared one in ``THRESHOLDS_SQL``; a general (no
    department) row then judges every department EXCEPT those with their own row for
    that metric — so a department threshold can loosen as well as tighten.
    ``exclude_departments`` (v2 OQ-16: ``eval`` on the Dashboard) is left out of every
    general row and its own rows are not checked."""
    if period not in PERIODS:
        raise ValueError(f"period phải là một trong {PERIODS}, nhận {period!r}.")
    left_out = set(exclude_departments or ())
    rows = _all(conn, q.THRESHOLDS_SQL, {"t": tenant_id, "period": period})
    rows = [r for r in rows if r["department_slug"] not in left_out]
    if departments is not None:
        rows = [r for r in rows if r["department_slug"] is None
                or r["department_slug"] in departments]
    configured = {r["metric"] for r in rows}
    items: list[dict[str, Any]] = [
        {"kind": "not_configured", "metric": metric, "period": period}
        for metric in _expected(period) if metric not in configured]
    window = week_window(conn, tenant_id, today) if period == PERIOD_WEEK else None
    own: dict[str, set[str]] = {}
    for row in rows:
        if row["department_slug"]:
            own.setdefault(row["metric"], set()).add(str(row["department_slug"]))
    for row in rows:
        exclude = (None if row["department_slug"]
                   else (own.get(row["metric"], set()) | left_out) or None)
        if row["metric"] not in _SUPPORTED[period]:
            items.append({"kind": "not_supported", **_limit(row)})
        elif period == PERIOD_WEEK:
            items.extend(_week_checks(conn, tenant_id, row, window, departments, exclude))
        else:
            items.extend(_document_checks(conn, tenant_id, row, today, departments, exclude))
    return items


__all__ = ["FLAG_CODE", "M8_TOP", "PERIODS", "PERIOD_DOCUMENT", "PERIOD_WEEK", "WEEK_DAYS",
           "check_thresholds", "compute", "documents", "ratio", "record_decision",
           "week_window"]
