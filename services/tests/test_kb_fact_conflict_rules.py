"""R-5 (spec kb-role-clarify-conflict-precision): what counts as a REAL fact conflict.

One predicate (:mod:`fact_conflict_rules`) decides it for both the live publish gate
(``faq_publish._gate_one_fact``) and the dry-run backlog re-scan
(``fact_normalize.rescan_conflicts``). Each group is red when its rule is reverted:

* (a) normalisation — case, diacritics, whitespace, number forms (pure, no DB);
* (b) comparability — only one version lineage (same document / doc_code / supersedes)
  conflicts; documents that merely share a category do not (Rev 3 — per-role documents
  of one category carry different, correct values) (pure + real publish path on PG);
* (c) a genuine conflict keeps today's behaviour: rival retracted, new fact rejected,
  ``kb_conflict`` filed;
* the re-scan reports the same verdicts as the gate.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import fact_conflict_rules as fcr
from services.runtime.knowledge import fact_normalize as fn
from services.runtime.knowledge import fact_store, faq_gen, faq_publish
from services.runtime.knowledge.faq_publish import record_value_conflict
from services.tests.test_kb_faq_gate import TENANT, _ingest, _scope, _sections

# ── (a) normalisation, pure ──────────────────────────────────────────────────


@pytest.mark.parametrize("a,b", [
    ("XuyenTTS", "Xuyentts"),                    # case
    ("Đồng ý", "dong y"),                        # diacritics + đ
    ("Nhân viên   bán hàng", "nhân viên bán hàng"),  # whitespace
    ("1.000.000 đồng", "1000000 đồng"),          # VN thousands grouping
    ("1,000,000", "1000000"),                    # EN thousands grouping
    ("1.000.000", "1,000,000"),
    ("1,5 ngày", "1.5 ngày"),                    # decimal comma = decimal point
    ("1.50", "1.5"),                             # trailing decimal zero
    ("1.000,5", "1,000.5"),                      # mixed grouping + decimal
    ("Chi cùng lương tháng.", "chi cung luong thang"),  # closing sentence punctuation
    ("45 ngày;", "45 ngày"),
])
def test_equivalent_forms_normalise_equal(a, b):
    assert fcr.normalise_value(a) == fcr.normalise_value(b)


@pytest.mark.parametrize("a,b", [
    ("1.5", "15"),            # a decimal is never merged with an integer
    ("1,5", "15"),
    ("1.500", "1.5"),         # 3-digit group = thousands (1500), not 1.5
    ("12", "20"),
    ("12.10.2026", "12.10.2025"),
])
def test_different_values_stay_different(a, b):
    assert fcr.normalise_value(a) != fcr.normalise_value(b)


def test_ambiguous_number_shapes_are_left_untouched():
    assert fcr.normalise_value("12.10.2026") == "12.10.2026"   # a date, not a number
    assert fcr.normalise_value("Điều 1.2.3") == "dieu 1.2.3"   # article numbering


# ── (b) comparability, pure ──────────────────────────────────────────────────


def _lin(doc_id, code="", category=None, supersedes=None):
    return fcr.DocLineage(document_id=doc_id, doc_code=code, category_id=category,
                          supersedes_id=supersedes)


def test_unrelated_documents_are_not_comparable():
    assert not fcr.comparable(_lin(1, "qd-a", 10), _lin(2, "qd-b", 11))
    # Rev 3: one category is not one lineage (per-role documents, kind E2E 2026-10-29).
    assert not fcr.comparable(_lin(1, "qd-a", 7), _lin(2, "qd-b", 7))
    assert not fcr.comparable(_lin(1), _lin(2))          # no code, no category
    assert not fcr.is_value_conflict("12", "20", new_doc=_lin(1), rival_doc=_lin(2))


@pytest.mark.parametrize("a,b", [
    (_lin(1), _lin(1)),                              # same document
    (_lin(1, "qd-a"), _lin(2, "qd-a")),              # same doc_code
    (_lin(1, "qd-a"), _lin(2, "qd-a2", supersedes=1)),  # supersedes link
    (None, _lin(2)),                                 # unknown lineage ⇒ a human decides
])
def test_comparable_documents(a, b):
    assert fcr.comparable(a, b) and fcr.comparable(b, a)


# ── through the real publish path (Postgres) ─────────────────────────────────

ATTR = "muc_thuong_friendsell"


def _doc_md(value: str) -> str:
    return f"Quy định thưởng.\n\nĐiều 1. Mức thưởng\nMức thưởng mỗi đơn là {value}.\n"


def _category(conn, slug: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
            "VALUES (%s, %s, %s, 'hr') RETURNING id", (TENANT, slug, slug))
        cid = int(cur.fetchone()["id"])
    conn.commit()
    return cid


def _set_doc(conn, doc_id: int, **cols) -> None:
    with conn.cursor() as cur:
        for col, val in cols.items():
            assert col in ("doc_code", "category_id", "supersedes_id")
            cur.execute(f"UPDATE kb_document SET {col} = %s WHERE id = %s", (val, doc_id))
    conn.commit()


def _gate_fact(conn, doc_id: int, value: str):
    section = _sections(conn, doc_id)[-1]
    proposals = faq_gen.DerivedProposals(facts=(faq_gen.FactProposal(
        section_ord=int(section.ord), attribute=ATTR, value=value, value_type="text",
        evidence_span=f"Mức thưởng mỗi đơn là {value}."),))
    report = faq_publish.publish_derived(conn, TENANT, doc_id, proposals, actor="test")
    conn.commit()
    return report


def _two_docs(conn, value_a: str, value_b: str):
    scope = _scope(conn)
    doc_a = _ingest(conn, markdown=_doc_md(value_a), scope_ids=[scope], code="QD-THUONG-A",
                    title="Thưởng A")
    first = _gate_fact(conn, doc_a, value_a)
    assert first.published_fact_ids, first.as_dict()
    doc_b = _ingest(conn, markdown=_doc_md(value_b), scope_ids=[scope], code="QD-THUONG-B",
                    title="Thưởng B")
    return doc_a, doc_b, int(first.published_fact_ids[0])


def _status(conn, fact_id: int) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_fact WHERE id = %s", (fact_id,))
        return cur.fetchone()["status"]


def test_gate_unrelated_documents_publish_both_values(pg_conn):
    doc_a, doc_b, fact_a = _two_docs(pg_conn, "50.000 đồng", "80.000 đồng")
    report = _gate_fact(pg_conn, doc_b, "80.000 đồng")
    assert report.conflict_ids == [] and report.published_fact_ids, report.as_dict()
    assert _status(pg_conn, fact_a) == "published", "the old fact must not be retracted"


def test_gate_same_lineage_genuine_conflict_is_still_filed(pg_conn):
    doc_a, doc_b, fact_a = _two_docs(pg_conn, "50.000 đồng", "80.000 đồng")
    _set_doc(pg_conn, doc_b, doc_code="QD-THUONG-A")     # same doc_code lineage
    report = _gate_fact(pg_conn, doc_b, "80.000 đồng")
    assert report.conflict_ids and report.rejected_fact_ids and not report.published_fact_ids
    assert _status(pg_conn, fact_a) == "retracted"
    assert _status(pg_conn, report.rejected_fact_ids[0]) == "rejected"


def test_gate_same_category_different_lineage_publishes_both(pg_conn):
    # Rev 3 (kind E2E 2026-10-29): per-role documents of ONE category each carry their own,
    # correct value — sharing a category is not a version lineage, so nothing is filed.
    doc_a, doc_b, fact_a = _two_docs(pg_conn, "1.130.000 đồng", "1.740.000 đồng")
    cat = _category(pg_conn, "thuong")
    _set_doc(pg_conn, doc_a, category_id=cat)
    _set_doc(pg_conn, doc_b, category_id=cat)
    report = _gate_fact(pg_conn, doc_b, "1.740.000 đồng")
    assert report.conflict_ids == [] and report.published_fact_ids, report.as_dict()
    assert _status(pg_conn, fact_a) == "published"


def test_gate_same_lineage_equal_after_normalising_is_not_a_conflict(pg_conn):
    doc_a, doc_b, fact_a = _two_docs(pg_conn, "50.000 Đồng", "50000 đồng")
    _set_doc(pg_conn, doc_b, doc_code="QD-THUONG-A")
    report = _gate_fact(pg_conn, doc_b, "50000 đồng")
    assert report.conflict_ids == [] and report.published_fact_ids, report.as_dict()
    assert _status(pg_conn, fact_a) == "published"


# ── the re-scan uses the same predicate ──────────────────────────────────────


def test_rescan_matches_the_gate_rules(pg_conn):
    scope = _scope(pg_conn)
    cat = _category(pg_conn, "thuong-rescan")
    docs = {}
    for key, value in (("a", "12"), ("b", "20"), ("c", "12,0"), ("d", "99")):
        docs[key] = _ingest(pg_conn, markdown=_doc_md(value), scope_ids=[scope],
                            code=f"QD-R-{key}", title=f"R {key}")
    for key in ("a", "b", "c"):
        _set_doc(pg_conn, docs[key], doc_code="QD-R-LINE")   # one version lineage
    for key in docs:
        _set_doc(pg_conn, docs[key], category_id=cat)        # d: same category, other line
    facts = {}
    for key, value in (("a", "12"), ("b", "20"), ("c", "12,0"), ("d", "99")):
        sec = _sections(pg_conn, docs[key])[-1]
        section_id = faq_publish.gate.load_sections(
            pg_conn, TENANT, docs[key],
            faq_publish.gate.load_document(pg_conn, TENANT, docs[key])["content"])[
                int(sec.ord)]["id"]
        facts[key] = fact_store.insert_fact(
            pg_conn, TENANT, attribute="ngay_hieu_luc", value=value, value_type="text",
            evidence_span="…", section_id=section_id, status="published")
    for left, right in (("a", "b"), ("a", "c"), ("a", "d")):
        record_value_conflict(pg_conn, TENANT, attribute="fact:ngay_hieu_luc",
                              subject_a=f"fact:{facts[left]}",
                              subject_b=f"document:{docs[right]}",
                              detail=f"{left} vs {right}", scope_id=None)
    pg_conn.commit()

    rep = fn.rescan_conflicts(pg_conn, TENANT)
    assert rep.before_fact == 3
    assert rep.real == 1                                           # a vs b: 12 ≠ 20
    assert rep.by_fake_reason.get(fn.FAKE_REASON_SAME_VALUE) == 1  # a vs c: 12 = 12,0
    assert rep.by_fake_reason.get(fn.FAKE_REASON_DIFF_SUBJECT) == 1  # a vs d: unrelated
