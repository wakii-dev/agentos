"""Spec kb-doc-faq-lifecycle T-7 (R-19, D-11): AI FAQ-generation quality metrics M1–M9.

A hand-built dataset (rows written directly with the stage-1 columns, the journal rows
and revision snapshots the engine writes) and the numbers expected from the requirement
doc §11.1 / §11.2, computed BY HAND in the table below. Each test is red when the rule it
names is removed from :mod:`services.runtime.knowledge.faq_quality_sql`.

Window W = [2026-10-01, 2026-10-08) UTC. Doc A (dept ``hr``, TEXT, model m1, prompt p1),
doc C (dept ``fin``, OCR, model m2, prompt p2). L1 = a ``stage_approved`` journal row
(level 1 passed it on) before the decision; "edited" = content changed before it.

====  ======  ==========  ====================================  =========================
id    origin  decision    how                                   counts in
====  ======  ==========  ====================================  =========================
a1    AI      published   L1, not edited                        M2d M3d(orig) M5n
a2    AI      published   L1, edited                            M2d M3d(edit) M6n
a3    AI      published   level 2 at Mở, not edited, override   M4d M5n gate_overridden
a4    AI      cancel      lvl 1 stage 1 SAI_NOI_DUNG            M2n M2d
a5    AI      cancel      L1, lvl 2 stage 2 THIEU_Y, original   M2d M3n M3d(orig)
a6    AI      cancel      L1, lvl 2 stage 2 KHONG_CO…, edited   M2d M3n M3d(edit)
a7    AI      cancel      lvl 2 stage 1 TRUNG_LAP               M4n M4d
a8    AI      cancel      lvl 1 NHAY_CAM (counts_for_ai=false)  M7 only (excluded)
a9    AI      cancel      lvl 1 KHAC (+ note)                   M2n M2d, flagged
a10   LEAD    published   L1, not edited                        M2d M3d(orig) M5n
m1/2  MANUAL  published   author / lead add                     M9n
x1    AI      published   decided BEFORE W                      nothing
x2    AI      (removed)   CASCADE_VB_GO, never decided          removed_before_decision
x3    AI      candidate   undecided                             nothing
c1    AI      published   L1, not edited (doc C)                M2d M3d(orig) M5n
c2    AI      cancel      lvl 1 SAI_NOI_DUNG (doc C)            M2n M2d
====  ======  ==========  ====================================  =========================

⇒ decided 11 (a8 out), cancelled 6, published 5 · M1 6/11 · M2 3/9 · M3 2/6 · M3a orig 1/4,
edited 1/2 · M4 1/2 · M5 4/11 · M6 1/5 · M7 total 7 (SAI_NOI_DUNG 2) · M8 A 5/9, C 1/2 ·
M9 2/7.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_quality_metrics as fqm, faq_store

from .test_kb_faq_approval import LEAVE_DOC, TENANT, _ingest

SINCE = datetime(2026, 10, 1, tzinfo=timezone.utc)
UNTIL = datetime(2026, 10, 8, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def _sql(sql: str, params: tuple = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()
    return rows


def _document(code: str, department: str) -> int:
    doc = _ingest(LEAVE_DOC + f"\n\nPhụ lục {code}.\n", doc_code=code)
    slug = f"quality-{department}"
    _sql("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
         "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
         (TENANT, slug, f"Danh mục {department}", department))
    _sql("UPDATE kb_document SET category_id = (SELECT id FROM kb_category WHERE slug = %s "
         "AND tenant_id = %s) WHERE id = %s", (slug, TENANT, doc))
    return doc


def faq(doc: int, name: str, *, origin: str = "AI", decision: str | None = None,
        at: datetime | None = None, l1: bool = False, edited: bool = False,
        cancel: tuple | None = None, override: bool = False, model: str = "m1",
        prompt: str = "p1", source: str = "TEXT", removal: str | None = None,
        created: datetime | None = None) -> int:
    """One FAQ row as the engine leaves it. ``cancel`` = (level, stage, code)."""
    answer = f"Câu trả lời {name}."
    status = {"published": "published", "rejected": "rejected"}.get(decision or "",
                                                                     "candidate")
    if removal:
        status = "retracted"
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(conn, TENANT, question=f"Câu hỏi {name}?",
                                      answer=answer, answer_spans=[answer], document_id=doc,
                                      status=status)
        conn.commit()
    manual = origin.startswith("MANUAL")
    _sql("UPDATE kb_faq SET origin_kind = %s, ai_model_version = %s, prompt_version = %s, "
         "source_kind = %s, removal_code = %s, created_at = COALESCE(%s, created_at) "
         "WHERE id = %s", (origin, None if manual else model, None if manual else prompt,
                           source, removal, created, faq_id))
    if decision:
        _sql("UPDATE kb_faq SET first_decision = %s, first_decided_at = %s WHERE id = %s",
             (decision, at, faq_id))
    if cancel:
        level, stage, code = cancel
        _sql("UPDATE kb_faq SET cancel_by_level = %s, cancel_stage = %s, "
             "cancel_reason_code = %s, cancel_note = %s, cancel_edited_before = %s "
             "WHERE id = %s", (level, stage, code, "ghi chú" if code == "KHAC" else None,
                               None if manual else edited, faq_id))
    if override:
        _sql("UPDATE kb_faq SET gate_override = %s::jsonb WHERE id = %s",
             ('{"by": "lead", "at": "2026-10-02", "reason": "OCR sai", "verdict": {}}',
              faq_id))
    if at is not None:
        _revision(faq_id, 1, f"Câu hỏi {name}?", answer, at - timedelta(hours=3))
        if decision == "published":   # the release snapshots what it releases
            _revision(faq_id, 2, f"Câu hỏi {name}?",
                      answer + (" (đã sửa)" if edited else ""), at - timedelta(minutes=5))
        if l1:
            _sql("INSERT INTO kb_gate_log (tenant_id, subject_kind, subject_id, document_id, "
                 "decision, actor, created_at) VALUES (%s, 'faq', %s, %s, 'stage_approved', "
                 "'nv', %s)", (TENANT, faq_id, doc, at - timedelta(hours=1)))
    return faq_id


def _revision(faq_id: int, revision: int, question: str, answer: str,
              at: datetime) -> None:
    _sql("INSERT INTO kb_faq_revision (faq_id, tenant_id, revision, question, answer, "
         "created_at) VALUES (%s, %s, %s, %s, %s, %s)",
         (faq_id, TENANT, revision, question, answer, at))


@pytest.fixture()
def dataset() -> dict:
    a = _document("QĐ-Q-A", "hr")
    c = _document("QĐ-Q-C", "fin")
    t = SINCE + DAY + timedelta(hours=12)      # 2026-10-02 12:00 UTC, inside W
    ids = {
        "a1": faq(a, "a1", decision="published", at=t, l1=True),
        "a2": faq(a, "a2", decision="published", at=t, l1=True, edited=True),
        "a3": faq(a, "a3", decision="published", at=t + DAY, override=True),
        "a4": faq(a, "a4", decision="rejected", at=t, cancel=(1, 1, "SAI_NOI_DUNG")),
        "a5": faq(a, "a5", decision="rejected", at=t, l1=True, cancel=(2, 2, "THIEU_Y")),
        "a6": faq(a, "a6", decision="rejected", at=t, l1=True, edited=True,
                  cancel=(2, 2, "KHONG_CO_TRONG_VB")),
        "a7": faq(a, "a7", decision="rejected", at=t, cancel=(2, 1, "TRUNG_LAP")),
        "a8": faq(a, "a8", decision="rejected", at=t, cancel=(1, 1, "NHAY_CAM")),
        "a9": faq(a, "a9", decision="rejected", at=t, cancel=(1, 1, "KHAC")),
        "a10": faq(a, "a10", origin="LEAD", decision="published", at=t, l1=True),
        "m1": faq(a, "m1", origin="MANUAL_AUTHOR", decision="published", at=t),
        "m2": faq(a, "m2", origin="MANUAL_LEAD", decision="published", at=t + DAY),
        "x1": faq(a, "x1", decision="published", at=SINCE - 10 * DAY, l1=True),
        "x2": faq(a, "x2", removal="CASCADE_VB_GO", created=t),
        "x3": faq(a, "x3"),
        "c1": faq(c, "c1", decision="published", at=t + 2 * DAY, l1=True, model="m2",
                  prompt="p2", source="OCR"),
        "c2": faq(c, "c2", decision="rejected", at=t + 2 * DAY, model="m2", prompt="p2",
                  source="OCR", cancel=(1, 1, "SAI_NOI_DUNG")),
    }
    return {"a": a, "c": c, "ids": ids}


def compute(**kwargs) -> dict:
    with kb_connection() as conn:
        return fqm.compute(conn, TENANT, since=kwargs.pop("since", SINCE),
                           until=kwargs.pop("until", UNTIL), **kwargs)


def _r(n: int, d: int) -> dict:
    return fqm.ratio(n, d)


# ── every metric on the hand-computed dataset ───────────────────────────────


def test_every_metric_matches_the_hand_computed_numbers(dataset):
    m = compute()
    assert (m["decided"], m["cancelled"], m["published"]) == (11, 6, 5)
    assert m["M1"] == _r(6, 11)
    assert m["M2"] == _r(3, 9)
    assert m["M3"] == _r(2, 6)
    assert m["M3a"] == {"original": _r(1, 4), "edited": _r(1, 2)}
    assert m["M4"] == _r(1, 2)
    assert m["M5"] == _r(4, 11)
    assert m["M6"] == _r(1, 5)
    assert m["M9"] == _r(2, 7)
    assert m["M1"]["value"] == pytest.approx(0.5455)


def test_m7_keeps_every_ai_cancel_code_including_the_excluded_ones(dataset):
    m7 = compute()["M7"]
    assert m7["total"] == 7
    by_code = {r["code"]: r for r in m7["reasons"]}
    assert {c: r["count"] for c, r in by_code.items()} == {
        "SAI_NOI_DUNG": 2, "THIEU_Y": 1, "KHONG_CO_TRONG_VB": 1, "TRUNG_LAP": 1,
        "NHAY_CAM": 1, "KHAC": 1}
    assert by_code["SAI_NOI_DUNG"]["share"] == pytest.approx(2 / 7, abs=1e-4)
    assert by_code["NHAY_CAM"]["counts_for_ai"] is False
    assert by_code["SAI_NOI_DUNG"]["counts_for_ai"] is True
    assert m7["reasons"][0]["code"] == "SAI_NOI_DUNG", "most frequent first"


def test_m8_is_per_document_worst_first(dataset):
    m8 = compute()["M8"]
    assert m8["documents"] == 2
    first, second = m8["top"]
    assert (first["document_id"], first["M8"]) == (dataset["a"], _r(5, 9))
    assert (second["document_id"], second["M8"]) == (dataset["c"], _r(1, 2))
    assert first["M9"] == _r(2, 6) and second["M9"] == _r(0, 1)
    assert (first["department"], second["department"]) == ("hr", "fin")


def test_documents_list_is_paged(dataset):
    with kb_connection() as conn:
        page = fqm.documents(conn, TENANT, since=SINCE, until=UNTIL, limit=1, offset=1)
        big = fqm.documents(conn, TENANT, since=SINCE, until=UNTIL, min_decided=5)
    assert page["total"] == 2 and [d["document_id"] for d in page["items"]] == [dataset["c"]]
    assert [d["document_id"] for d in big["items"]] == [dataset["a"]]


# ── exclusions §11.1 ─────────────────────────────────────────────────────────


def test_non_ai_cancel_codes_are_excluded_and_reported(dataset):
    m = compute()
    assert m["excluded"]["cancel_codes"] == {"NHAY_CAM": 1}
    assert dataset["ids"]["a8"] not in m["flagged_manual_review"]["faq_ids"]


def test_flipping_counts_for_ai_moves_a_code_in_or_out_of_the_denominator(dataset):
    _sql("UPDATE kb_cancel_reason SET counts_for_ai = TRUE WHERE code = 'NHAY_CAM' "
         "AND tenant_id IS NULL")
    m = compute()
    assert m["M1"] == _r(7, 12) and m["excluded"]["cancel_codes"] == {}
    _sql("INSERT INTO kb_cancel_reason (tenant_id, code, label, counts_for_ai) "
         "VALUES (%s, 'TRUNG_LAP', 'Trùng (tenant)', FALSE)", (TENANT,))
    m = compute()
    assert m["excluded"]["cancel_codes"] == {"TRUNG_LAP": 1}, "the tenant row wins"
    assert m["M4"] == _r(0, 1)


def test_khac_is_counted_but_flagged_for_manual_review(dataset):
    flag = compute()["flagged_manual_review"]
    assert flag == {"code": "KHAC", "count": 1, "faq_ids": [dataset["ids"]["a9"]]}


def test_removed_before_any_decision_is_excluded_and_counted_apart(dataset):
    m = compute()
    assert m["excluded"]["removed_before_decision"] == 1
    assert m["decided"] == 11


def test_a_decided_row_without_first_decided_at_has_no_metric_provenance(dataset):
    _sql("UPDATE kb_faq SET first_decision = NULL, first_decided_at = NULL WHERE id = %s",
         (dataset["ids"]["a4"],))
    m = compute()
    assert m["decided"] == 10 and m["M2"] == _r(2, 8)


def test_only_the_first_decision_counts_not_a_later_edit(dataset):
    """UC9 (edit after release) must not turn a1 into an "edited" release."""
    a1 = dataset["ids"]["a1"]
    _revision(a1, 3, "Câu hỏi a1?", "đã sửa sau khi duyệt",
              SINCE + 5 * DAY)
    _revision(a1, 4, "Câu hỏi a1?", "lần sửa khác", SINCE + 5 * DAY)
    m = compute()
    assert m["M5"] == _r(4, 11) and m["M6"] == _r(1, 5)


def test_manual_adds_only_feed_m9(dataset):
    m = compute()
    assert m["published"] == 5, "m1 / m2 are not AI decisions"
    assert m["M9"] == _r(2, 7)


def test_gate_overridden_rows_are_counted_separately(dataset):
    assert compute()["gate_overridden"] == {"ai": 1, "all": 1}


# ── slicing ─────────────────────────────────────────────────────────────────


def test_slice_by_department(dataset):
    hr = compute(department_slug="hr")
    assert hr["decided"] == 9 and hr["M1"] == _r(5, 9) and hr["M9"] == _r(2, 6)
    fin = compute(department_slug="fin")
    assert fin["decided"] == 2 and fin["M1"] == _r(1, 2)


def test_slice_by_visible_departments(dataset):
    m = compute(departments=frozenset({"fin"}))
    assert m["decided"] == 2 and m["M8"]["documents"] == 1


def test_slice_by_source_kind(dataset):
    ocr = compute(source_kind="ocr")
    assert ocr["decided"] == 2 and ocr["filters"]["source_kind"] == "OCR"
    assert compute(source_kind="TEXT")["decided"] == 9


def test_slice_by_model_and_prompt_applies_to_ai_rows_only(dataset):
    m2 = compute(model_version="m2")
    assert m2["decided"] == 2 and m2["M1"] == _r(1, 2)
    assert m2["M9"] == _r(2, 7), "manual adds carry no model: M9 is not sliced by it"
    p1 = compute(prompt_version="p1")
    assert p1["decided"] == 9 and p1["M7"]["total"] == 6
    assert compute(model_version="m1", prompt_version="p2")["decided"] == 0


def test_slice_by_time_window(dataset):
    late = compute(since=SINCE + 2 * DAY)          # only a3 (10-03), c1 / c2 (10-04)
    assert late["decided"] == 3 and late["M4"] == _r(0, 1) and late["M1"] == _r(1, 3)
    early = compute(since=SINCE - 30 * DAY, until=SINCE)
    assert early["decided"] == 1, "x1 lives before W"


def test_an_empty_slice_answers_none_not_zero(dataset):
    m = compute(since=UNTIL, until=UNTIL + DAY)
    assert m["decided"] == 0
    for key in ("M1", "M2", "M3", "M4", "M5", "M6", "M9"):
        assert m[key] == {"numerator": 0, "denominator": 0, "value": None}, key
    assert m["M8"] == {"documents": 0, "top": []}


def test_other_tenants_rows_are_never_counted(dataset):
    with kb_connection() as conn:
        m = fqm.compute(conn, "other-tenant", since=SINCE, until=UNTIL)
    assert m["decided"] == 0 and m["M9"]["denominator"] == 0


# ── counter ─────────────────────────────────────────────────────────────────


def test_record_decision_increments_the_prometheus_counter():
    from prometheus_client import REGISTRY

    labels = {"level": "2", "decision": "rejected", "reason_code": "THIEU_Y",
              "origin_kind": "AI"}
    before = REGISTRY.get_sample_value("agentos_kb_faq_decision_total", labels) or 0.0
    fqm.record_decision(level=2, decision="rejected", reason_code="THIEU_Y",
                        origin_kind="AI")
    assert REGISTRY.get_sample_value("agentos_kb_faq_decision_total", labels) == before + 1
    fqm.record_decision(level=1, decision="published")
    assert REGISTRY.get_sample_value("agentos_kb_faq_decision_total", {
        "level": "1", "decision": "published", "reason_code": "none",
        "origin_kind": "unknown"}) >= 1
