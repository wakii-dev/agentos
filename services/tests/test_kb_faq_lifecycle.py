"""T-17/T-21 (spec kb-policy-chatbot R-25): feedback-driven FAQ auto-retract.

Rule under test (ADR-0055 §6c, B 2026-10-08): **≥ 3 👎 within 30 days ⇒ retracted**
from T1 — the row stays in the DB (T2 still answers from the source document), the
threshold and window come from config, and one assistant message can only ever count
once so a reader cannot manufacture a retraction by toggling.

Also covers the wiring contract the chat feedback route needs
(:func:`faq_lifecycle.faq_id_for_message`): exact when the citation carries
``faq_id``, derived from document+section otherwise, and ``None`` (never a guess)
when the mapping is ambiguous.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.knowledge import faq_lifecycle, faq_store

TENANT = "fptshop"


# ── fixtures ────────────────────────────────────────────────────────────────


def _document(conn, tenant=TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'policy') "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = 'policy' "
                    "RETURNING id", (tenant,))
        cid = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_document (collection_id, content, status, title) "
                    "VALUES (%s, 'Nhân viên được nghỉ 12 ngày phép.', 'ready', 'QĐ') "
                    "RETURNING id", (cid,))
        doc = int(cur.fetchone()["id"])
    conn.commit()
    return doc


def _faq(conn, *, document_id: int, question="Nghỉ phép mấy ngày?",
         section_path="Điều 5", status="published") -> int:
    faq_id = faq_store.insert_faq(
        conn, TENANT, question=question, answer="Nhân viên được nghỉ 12 ngày phép.",
        answer_spans=["Nhân viên được nghỉ 12 ngày phép."], document_id=document_id,
        section_path=section_path, status=status, published_by="gate:v1",
        embedding=[0.0] * 768)
    conn.commit()
    return faq_id


def _message(conn, *, message_id: str, citations: list[dict], tier="T1_faq") -> str:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_conversation (id, tenant_id, user_sub) "
                    "VALUES (%s, %s, 'u1') ON CONFLICT (id) DO NOTHING",
                    (f"conv-{message_id}", TENANT))
        cur.execute(
            "INSERT INTO kb_message (id, conversation_id, tenant_id, role, content, "
            "    citations, tier, verdict) "
            "VALUES (%s, %s, %s, 'assistant', 'x', %s, %s, 'answered')",
            (message_id, f"conv-{message_id}", TENANT,
             json.dumps(citations, ensure_ascii=False), tier))
    conn.commit()
    return message_id


# ── auto-retract ────────────────────────────────────────────────────────────


def test_threshold_comes_from_config():
    assert faq_lifecycle.thresholds() == (3, 30)


def test_three_downvotes_retract_the_faq(pg_conn):
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc)
    threshold, window = faq_lifecycle.thresholds()

    for i in range(threshold - 1):
        out = faq_lifecycle.record_faq_feedback(pg_conn, TENANT, faq_id, False,
                                                message_id=f"m{i}")
        pg_conn.commit()
        assert out["recorded"] is True
        assert out["retracted"] is False, "must not fire below the threshold"
        assert out["unhelpful_in_window"] == i + 1
        assert faq_store.get_faq(pg_conn, TENANT, faq_id)["status"] == "published"

    out = faq_lifecycle.record_faq_feedback(pg_conn, TENANT, faq_id, False,
                                            message_id="m-last")
    pg_conn.commit()
    assert out["retracted"] is True
    assert out["unhelpful_in_window"] == threshold
    assert out["window_days"] == window

    row = faq_store.get_faq(pg_conn, TENANT, faq_id)
    assert row["status"] == "retracted"
    assert row["retract_reason"] == "negative_feedback"
    # The row survives (T2 still answers from the document) and is journalled.
    log = faq_store.list_gate_log(pg_conn, TENANT, decision="retracted", limit=10)
    assert any(e["reason_code"] == "negative_feedback" and e["subject_id"] == faq_id
               for e in log)
    assert faq_store.list_revisions(pg_conn, TENANT, faq_id), "history is appended"


def test_upvotes_never_retract(pg_conn):
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc)
    for i in range(5):
        faq_lifecycle.record_faq_feedback(pg_conn, TENANT, faq_id, True,
                                          message_id=f"up{i}")
    pg_conn.commit()
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["status"] == "published"


def test_one_message_counts_once_even_when_toggled(pg_conn):
    """👎 → 👍 → 👎 on the SAME answer is one vote, not three."""
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc)
    for helpful in (False, True, False):
        faq_lifecycle.record_faq_feedback(pg_conn, TENANT, faq_id, helpful,
                                          message_id="same-message")
        pg_conn.commit()
    assert faq_lifecycle.unhelpful_in_window(pg_conn, TENANT, faq_id, 30) == 1
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["status"] == "published"


def test_downvotes_outside_the_window_do_not_count(pg_conn):
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc)
    for i in range(3):
        faq_lifecycle.record_faq_feedback(pg_conn, TENANT, faq_id, False,
                                          message_id=f"old{i}")
    with pg_conn.cursor() as cur:   # age them past the window
        cur.execute("UPDATE kb_faq_feedback SET created_at = NOW() - INTERVAL '45 days' "
                    "WHERE faq_id = %s", (faq_id,))
        cur.execute("UPDATE kb_faq SET status = 'published', retract_reason = NULL "
                    "WHERE id = %s", (faq_id,))
    pg_conn.commit()
    assert faq_lifecycle.unhelpful_in_window(pg_conn, TENANT, faq_id, 30) == 0
    assert faq_lifecycle.maybe_retract_faq(pg_conn, TENANT, faq_id)["retracted"] is False


def test_feedback_on_another_tenants_faq_is_a_noop(pg_conn):
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc)
    out = faq_lifecycle.record_faq_feedback(pg_conn, "long_chau", faq_id, False,
                                            message_id="x")
    pg_conn.commit()
    assert out["recorded"] is False
    assert faq_store.get_faq(pg_conn, TENANT, faq_id)["status"] == "published"


def test_maybe_retract_is_idempotent_on_an_already_retracted_row(pg_conn):
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc, status="retracted")
    for i in range(4):
        faq_lifecycle.record_faq_feedback(pg_conn, TENANT, faq_id, False,
                                          message_id=f"r{i}")
    pg_conn.commit()
    assert faq_lifecycle.maybe_retract_faq(pg_conn, TENANT, faq_id)["retracted"] is False


# ── message → faq id (the feedback route's wiring) ──────────────────────────


def test_explicit_faq_id_in_the_citation_is_used(pg_conn):
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc)
    msg = _message(pg_conn, message_id="exact",
                   citations=[{"faq_id": faq_id, "document_id": doc,
                               "section_path": "Điều 5"}])
    assert faq_lifecycle.faq_id_for_message(pg_conn, TENANT, msg) == faq_id


def test_falls_back_to_document_and_section_path(pg_conn):
    """Today's ``citation_from_faq`` emits no ``faq_id``; the derivation covers it."""
    doc = _document(pg_conn)
    faq_id = _faq(pg_conn, document_id=doc, section_path="Điều 5")
    msg = _message(pg_conn, message_id="derived",
                   citations=[{"chunk_id": None, "document_id": doc,
                               "section_path": "Điều 5"}])
    assert faq_lifecycle.faq_id_for_message(pg_conn, TENANT, msg) == faq_id


def test_ambiguous_mapping_returns_none(pg_conn):
    """Two FAQ on the same section ⇒ no attribution (a 👎 must not hit a guess)."""
    doc = _document(pg_conn)
    _faq(pg_conn, document_id=doc, question="Câu hỏi A?", section_path="Điều 5")
    _faq(pg_conn, document_id=doc, question="Câu hỏi B?", section_path="Điều 5")
    msg = _message(pg_conn, message_id="ambig",
                   citations=[{"document_id": doc, "section_path": "Điều 5"}])
    assert faq_lifecycle.faq_id_for_message(pg_conn, TENANT, msg) is None


@pytest.mark.parametrize("tier,citations", [
    ("T2", [{"document_id": 1, "section_path": "Điều 5"}]),   # not a T1 answer
    ("T1_faq", []),                                          # no citation
    ("T1_faq", [{"chunk_id": 7}]),                           # no document id
])
def test_non_t1_or_unmappable_messages_return_none(pg_conn, tier, citations):
    msg = _message(pg_conn, message_id=f"n-{tier}-{len(citations)}",
                   citations=citations, tier=tier)
    assert faq_lifecycle.faq_id_for_message(pg_conn, TENANT, msg) is None


def test_unknown_message_returns_none(pg_conn):
    assert faq_lifecycle.faq_id_for_message(pg_conn, TENANT, "does-not-exist") is None


# ── document leaving service ────────────────────────────────────────────────


def test_retract_for_document_pulls_every_derived_row(pg_conn):
    doc = _document(pg_conn)
    a = _faq(pg_conn, document_id=doc, question="Câu hỏi A?")
    b = _faq(pg_conn, document_id=doc, question="Câu hỏi B?")
    retracted = faq_lifecycle.retract_for_document(pg_conn, TENANT, doc,
                                                   reason="source_changed")
    pg_conn.commit()
    assert sorted(retracted) == sorted([a, b])
    for faq_id in (a, b):
        row = faq_store.get_faq(pg_conn, TENANT, faq_id)
        assert row["status"] == "retracted"
        assert row["retract_reason"] == "source_changed"
