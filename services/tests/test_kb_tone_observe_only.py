"""R-2 (spec kb-golden-90): a TONE finding is observed, never enforced.

Before this wave ``faq_clean``/``faq_publish`` wrote their tone finding into
``kb_faq.needs_review``, and ``kb_answer_router._FAQ_SQL`` filters that column
(``AND NOT f.needs_review``) — so a gate-verified, verbatim, approved answer was
withdrawn from T1 because its wording said "Bạn". Measured on the CI corpus
(2026-10-17): 89 ``fptshop`` + 8 ``long_chau`` published rows carried
``needs_review_reason = 'tone_pronoun'`` and 7 golden turns came back "not in the
knowledge base" while the approved answer sat in the table (diagnosis §3.4, C3).

Two halves, both proven here on real Postgres:

* the CODE fix — the publish gate no longer writes the flag, the finding goes to the
  journal + ``agentos_kb_tone_violations_total`` instead, and the answer is served by
  the REAL T1 statement (``kb_faq_sql.FAQ_SQL`` and ``router.find_faq``);
* the DATA fix — :mod:`services.runtime.knowledge.faq_tone_unflag` clears the flags
  already in the table, dry-run by default, journalled, idempotent, and it never
  touches a flag that means "the facts may be wrong" (``source_changed``).

Every test is red when its half is reverted (see the handoff for the measured output).
"""
from __future__ import annotations

from services.runtime.ai import kb_tone
from services.runtime.ai import kb_answer_router as router
from services.runtime.ai.kb_faq_sql import FAQ_SQL
from services.runtime.knowledge import (
    faq_clean, faq_gate as gate, faq_gen, faq_publish, faq_store, faq_tone_unflag,
)
from services.runtime.knowledge.ingest import KnowledgeIngestor, _embed_text

TENANT = "fptshop"
COLL = "policy"

#: Same shape as ``test_faq_clean.SHEET_DOC``: a Q&A sheet section that is not a
#: curated row, so the proposer's span is the whole "- TRẢ LỜI: …" line. The first
#: answer addresses the reader ("Bạn") and the second does not — one document gives
#: both the case under test and its control.
SHEET_DOC = """Sổ tay hỏi đáp HRQA-2026-002.

Điều 1. Cập nhật CCCD trên VssID
- TRẢ LỜI: Bạn cần truy cập trang dichvucong để cập nhật số CCCD.

Điều 2. Ngày phép hằng năm
- TRẢ LỜI: Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""

PRONOUN_ANSWER = "Bạn cần truy cập trang dichvucong để cập nhật số CCCD."


# ── helpers (same ladder as test_faq_clean.py) ──────────────────────────────


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, None, f"{TENANT}·all"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, code: str) -> int:
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=SHEET_DOC, title="Sổ tay hỏi đáp",
        doc_code=code, scope_ids=[_scope(conn)], audience=[{"kind": "all"}])
    conn.commit()
    return int(result["document_id"])


def _release(conn, faq_ids) -> None:
    """Walk the approval chain to ``published`` (R-19), exactly as test_faq_clean does."""
    from services.runtime.knowledge import faq_approval

    from services.tests._kb_faq_support import as_hr, file_under_hr

    chain = faq_approval.load_chain(conn, TENANT)
    for faq_id in list(faq_ids or ()):
        # v2 R-25: the reviewer acts in the document's department (filed under hr)
        file_under_hr(conn, int(faq_store.get_faq(conn, TENANT, faq_id)["source_document_id"]))
        for _ in range(len(chain) + 1):
            row = faq_store.get_faq(conn, TENANT, faq_id)
            stage = faq_approval.pending_stage(chain, row)
            if stage is None:
                break
            if stage.granularity == faq_approval.GRANULARITY_PER_DOCUMENT:
                faq_approval.approve_document(
                    conn, TENANT, int(row["source_document_id"]), actor="test",
                    roles=as_hr(stage.role), stage_key=stage.stage_key)
            else:
                faq_approval.approve(conn, TENANT, faq_id, actor="test",
                                     roles=as_hr(stage.role))
    conn.commit()


def _publish_sheet(conn, *, code: str) -> tuple[int, dict]:
    """Ingest + gate + release the sheet; returns ``(document_id, the "Bạn…" row)``."""
    from services.runtime.knowledge import faq_gate as _gate
    from services.runtime.knowledge.structure import split_sections

    document_id = _ingest(conn, code=code)
    doc = _gate.load_document(conn, TENANT, document_id)
    eligible = _gate.load_sections(conn, TENANT, document_id, doc["content"])
    sections = [s for s in split_sections(doc["content"]) if int(s.ord) in eligible]
    proposals = faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=True)
    report = faq_publish.publish_derived(conn, TENANT, document_id, proposals,
                                         actor="test")
    conn.commit()
    _release(conn, report.published_faq_ids)
    rows = faq_store.list_faq(conn, TENANT, status="published", document_id=document_id,
                              limit=50)
    dirty = [r for r in rows if "Bạn" in str(r["answer"])]
    assert dirty, f"the sheet must publish a 'Bạn…' answer, got {[r['answer'][:40] for r in rows]}"
    return document_id, dirty[0]


def _vec_literal(vector) -> str:
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def _faq_sql_ids(conn, asked: str) -> list[int]:
    """Candidate ids the REAL T1 statement returns for ``asked`` (no gate applied)."""
    with conn.cursor() as cur:
        cur.execute(FAQ_SQL, {
            "tenants": [TENANT], "qvec": _vec_literal(_embed_text(asked, kind="query")),
            "groups": [], "roles": [], "scope_ids": None, "top_k": 10,
        })
        return [int(r["id"]) for r in cur.fetchall()]


def _flag(conn, faq_id: int, reason: str) -> None:
    """Put a row in the pre-R-2 state: published but withdrawn from T1."""
    faq_store.update_faq(conn, TENANT, faq_id, needs_review=True,
                         needs_review_reason=reason)
    conn.commit()


def _legacy_row(conn, document_id: int, *, question: str, answer: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_section WHERE document_id = %s ORDER BY ord "
                    "LIMIT 1", (int(document_id),))
        section_id = int(cur.fetchone()["id"])
    faq_id = faq_store.insert_faq(
        conn, TENANT, question=question, answer=answer, answer_spans=[answer],
        document_id=document_id, section_id=section_id, origin="generated",
        status="published", published_by="test:legacy")
    conn.commit()
    return faq_id


# ── the code fix: publishing never withdraws for tone ───────────────────────


def test_the_counter_is_the_only_thing_a_tone_finding_moves():
    """``observe_tone`` is pure except for the metric — no DB, no flag, no decision."""
    label = kb_tone.TONE_VIOLATIONS.labels(kind=kb_tone.KIND_WRONG_PRONOUN)
    before = label._value.get()
    assert faq_clean.observe_tone(PRONOUN_ANSWER) == ["wrong_pronoun:bạn"]
    assert label._value.get() == before + 1
    # a clean body costs nothing
    assert faq_clean.observe_tone("Nhân viên được nghỉ 12 ngày phép mỗi năm.") == []
    assert label._value.get() == before + 1


def test_a_pronoun_answer_publishes_without_the_serving_flag(pg_conn):
    _doc, row = _publish_sheet(pg_conn, code="TONE-2026-001")
    assert row["status"] == "published"
    assert row["needs_review"] is False, (
        "R-2: a tone finding must never set the flag the T1 statement filters on")
    assert row["needs_review_reason"] is None


def test_the_tone_finding_is_journalled_so_an_admin_still_sees_it(pg_conn):
    """Observe-only must not mean invisible: the reason stays in ``kb_gate_log``."""
    _doc, row = _publish_sheet(pg_conn, code="TONE-2026-002")
    entries = [e for e in faq_store.list_gate_log(pg_conn, TENANT, limit=200)
               if e["subject_id"] == row["id"]
               and e["reason_code"] == faq_clean.REASON_TONE_PRONOUN]
    assert entries, "the finding vanished — it must be readable by a KB admin"
    assert "T1" in str(entries[0]["detail"])


def test_a_pronoun_answer_is_served_by_t1(pg_conn):
    """The boundary both ways: the writer's row ↔ the real serving statement."""
    _doc, row = _publish_sheet(pg_conn, code="TONE-2026-003")
    asked = str(row["question"])
    assert int(row["id"]) in _faq_sql_ids(pg_conn, asked), (
        "FAQ_SQL dropped the row — `AND NOT f.needs_review` is still withdrawing it")
    hit = router.find_faq(pg_conn, TENANT, _embed_text(asked, kind="query"),
                          groups=[], roles=[], question_text=asked)
    assert hit is not None and hit.id == int(row["id"])
    assert "Bạn" in hit.answer, "T1 serves the verbatim extract, stiff voice and all"


def test_a_fact_flag_still_withdraws_the_row(pg_conn):
    """The flag keeps its meaning: ``source_changed`` DOES pull a row out of T1."""
    _doc, row = _publish_sheet(pg_conn, code="TONE-2026-004")
    asked = str(row["question"])
    assert int(row["id"]) in _faq_sql_ids(pg_conn, asked)
    _flag(pg_conn, int(row["id"]), gate.REASON_SOURCE_CHANGED)
    assert int(row["id"]) not in _faq_sql_ids(pg_conn, asked)


# ── the data fix: the one-shot unflag CLI ───────────────────────────────────


def test_dry_run_counts_the_flagged_rows_and_writes_nothing(pg_conn):
    document_id = _ingest(pg_conn, code="TONE-2026-005")
    faq_id = _legacy_row(pg_conn, document_id, question="Cập nhật CCCD thế nào?",
                         answer=PRONOUN_ANSWER)
    _flag(pg_conn, faq_id, faq_clean.REASON_TONE_PRONOUN)

    report = faq_tone_unflag.unflag_tone_only(pg_conn, TENANT, apply=False)
    pg_conn.rollback()
    assert report.found >= 1 and faq_id in report.ids
    assert report.cleared == 0
    assert report.by_reason[faq_clean.REASON_TONE_PRONOUN] >= 1
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["needs_review"] is True
    assert faq_store.list_gate_log(pg_conn, TENANT,
                                   decision=gate.DECISION_RESTORED, limit=50) == []


def test_apply_clears_the_flag_journals_it_and_is_idempotent(pg_conn):
    document_id = _ingest(pg_conn, code="TONE-2026-006")
    faq_id = _legacy_row(pg_conn, document_id, question="Cập nhật CCCD thế nào?",
                         answer=PRONOUN_ANSWER)
    _flag(pg_conn, faq_id, faq_clean.REASON_TONE_PRONOUN)
    before = faq_store.get_faq(pg_conn, TENANT, faq_id)["revision"]

    applied = faq_tone_unflag.unflag_tone_only(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert applied.cleared == applied.found >= 1
    row = faq_store.get_faq(pg_conn, TENANT, faq_id)
    assert row["needs_review"] is False and row["needs_review_reason"] is None
    assert row["status"] == "published", "the row is restored, not re-published"
    assert int(row["revision"]) == int(before) + 1

    journal = [e for e in faq_store.list_gate_log(
        pg_conn, TENANT, decision=gate.DECISION_RESTORED, limit=50)
        if e["subject_id"] == faq_id]
    assert len(journal) == 1, journal
    assert journal[0]["actor"] == faq_tone_unflag.ACTOR
    assert journal[0]["reason_code"] == faq_clean.REASON_TONE_PRONOUN
    assert faq_store.list_revisions(pg_conn, TENANT, faq_id), "history not snapshotted"

    # second run: nothing left to find ⇒ no write, no second journal row
    again = faq_tone_unflag.unflag_tone_only(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert again.found == 0 and again.cleared == 0
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["revision"] == row["revision"]
    assert len([e for e in faq_store.list_gate_log(
        pg_conn, TENANT, decision=gate.DECISION_RESTORED, limit=50)
        if e["subject_id"] == faq_id]) == 1


def test_a_source_changed_flag_is_never_cleared(pg_conn):
    """ADR-0055 §6b: a flag that means "the facts may be wrong" is not ours to reset."""
    document_id = _ingest(pg_conn, code="TONE-2026-007")
    faq_id = _legacy_row(pg_conn, document_id, question="Nghỉ phép bao nhiêu ngày?",
                         answer="Nhân viên được nghỉ 12 ngày phép mỗi năm.")
    _flag(pg_conn, faq_id, gate.REASON_SOURCE_CHANGED)

    report = faq_tone_unflag.unflag_tone_only(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    assert faq_id not in report.ids
    row = faq_store.get_faq(pg_conn, TENANT, faq_id)
    assert row["needs_review"] is True
    assert row["needs_review_reason"] == gate.REASON_SOURCE_CHANGED


def test_only_the_requested_status_is_repaired(pg_conn):
    """``--status`` is honoured; ``all`` reaches a row that is not published yet."""
    document_id = _ingest(pg_conn, code="TONE-2026-008")
    faq_id = _legacy_row(pg_conn, document_id, question="Cập nhật CCCD thế nào?",
                         answer=PRONOUN_ANSWER)
    faq_store.update_faq(pg_conn, TENANT, faq_id, status=faq_store.STATUS_CANDIDATE,
                         needs_review=True,
                         needs_review_reason=faq_clean.REASON_TONE_PRONOUN)
    pg_conn.commit()

    assert faq_tone_unflag.unflag_tone_only(pg_conn, TENANT, apply=True).found == 0
    pg_conn.commit()
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["needs_review"] is True

    report = faq_tone_unflag.unflag_tone_only(pg_conn, TENANT, apply=True, status=None)
    pg_conn.commit()
    assert faq_id in report.ids and report.cleared >= 1
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["needs_review"] is False
