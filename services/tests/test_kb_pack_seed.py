"""The HR-leave KB pack and the generic loader that seeds it (Golden 2 · G-15).

Two kinds of test live here, deliberately separated:

* **pure** — the pack file's own contract (PII-clean, exactly one sentence states
  the annual quota, the Q&A rows are recognised without a model). No DB, no model.
* **real Postgres** (``pg_conn``) — the loader driven end to end through the
  production ingest path, then asserted on the rows an employee's turn actually
  reads: ``kb_document.status='ready'``, the audience + applicability rows, the
  chunk that carries the citable article, and the published FAQ found by the T1
  retrieval (``kb_answer_router.find_faq_for_turn``).

What these tests do NOT claim: they do not measure the answer an LLM composes.
That is Stage 2's ``scripts/golden2-leave.sh`` b1–b4 over the real model through
the ingress (rules.md §7.1). Here the point is that the KNOWLEDGE is present,
labelled, visible and citable — the harness half of the problem.

Red-when-removed: :func:`test_the_expectations_are_unmet_before_the_pack_is_seeded`
asserts the same strings are absent on a migrated-but-unseeded database, so every
assertion below is proven to depend on the pack rather than on something the
schema ships.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.knowledge import kb_pack

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "golden2_leave"
PACK_FILE = kb_pack.PACK_DIR / "hr-leave-2026.json"
TENANT = "fptshop"
OTHER_TENANT = "long_chau"


def _expectations() -> dict:
    return json.loads((FIXTURE_DIR / "kb_expectations.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pack() -> kb_pack.KbPack:
    return kb_pack.load_pack(PACK_FILE)


# ── the pack file's own contract (pure) ──────────────────────────────────────


def test_the_pack_parses_and_declares_its_scope(pack):
    assert pack.pack_id == "hr-leave-2026"
    assert pack.tenant_id == TENANT
    assert [s.business_unit for s in pack.scopes] == ["hr"], (
        "the pack must own its kb_scope row: the unique key is "
        "(tenant, business_unit), so an empty business_unit would upsert — and "
        "rename — whatever tenant-wide scope already exists")
    assert pack.documents[0].scopes == ("hr",)


def test_the_expectations_fixture_targets_this_pack():
    expectations = _expectations()
    assert expectations["pack_id"] == "hr-leave-2026"
    assert expectations["tenant_id"] == TENANT


def test_exactly_one_sentence_states_the_annual_quota(pack):
    """RED if a second formulation of the figure appears.

    Two sentences stating the quota is how a corpus starts contradicting itself:
    the publish gate would see two answers for one question, file a
    ``kb_conflict`` and pull BOTH out of T1 (R-25). The Q&A row is allowed to
    QUOTE the article verbatim — that is the same sentence, not a second one.
    """
    markdown = pack.documents[0].markdown
    sentences = {
        line.strip() for line in markdown.replace("- Trả lời: ", "").splitlines()
        if "12 ngày" in line
    }
    assert len(sentences) == 1, f"nhiều hơn một câu nêu số ngày phép: {sentences}"
    assert markdown.count("12 ngày") == 2, (
        "kỳ vọng: 1 lần trong điều khoản + 1 lần trích nguyên văn ở bảng hỏi đáp")


def test_the_quota_sentence_sits_in_a_citable_article(pack):
    """The citation must be able to say "Điều 4", not "trang 1"."""
    from services.runtime.knowledge.structure import split_sections

    needle = _expectations()["citation"]["chunk_must_contain"]
    carrying = [s for s in split_sections(pack.documents[0].markdown)
                if needle in s.text and "Bảng hỏi đáp" not in s.section_path]
    assert len(carrying) == 1
    assert _expectations()["citation"]["section_path_contains"] in carrying[0].section_path


def test_every_curated_qa_row_is_recognised_without_a_model(pack):
    """The FAQ is deterministic BY CONSTRUCTION, not by a lucky model run."""
    from services.runtime.knowledge import faq_gen
    from services.runtime.knowledge.structure import split_sections

    recognised = [faq_gen.qa_row_proposal(section)
                  for section in split_sections(pack.documents[0].markdown)]
    questions = [row.question for row in recognised if row is not None]
    assert questions == [item["question"] for item in _expectations()["faq_questions"]]
    assert pack.documents[0].expect_published_faq == len(questions)


def test_the_pack_is_pii_clean(pack):
    """It is tracked in git, so this is a gate and not a hope (rules.md §9)."""
    import re

    patterns = (
        re.compile(r"[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton"
                   r"|protonmail|fastmail)\.[a-z]{2,}", re.IGNORECASE),
        re.compile(r"(?:\+?84|0)[35789]\d{8}"),
        re.compile(r"\b\d{9,}\b"),
    )
    blob = PACK_FILE.read_text(encoding="utf-8")
    offenders = [p.pattern for p in patterns if p.search(blob)]
    assert offenders == [], f"pack chứa dữ liệu nghi là PII: {offenders}"


def test_a_pack_without_a_scope_is_refused():
    """R-17: content with no applicability must never reach ``ready``."""
    with pytest.raises(kb_pack.PackError):
        kb_pack.parse_pack({"pack_id": "x", "tenant_id": TENANT, "scopes": [],
                            "documents": []})


def test_a_dangling_scope_reference_is_refused():
    with pytest.raises(kb_pack.PackError, match="scope không tồn tại"):
        kb_pack.parse_pack({
            "pack_id": "x", "tenant_id": TENANT,
            "scopes": [{"key": "a", "business_unit": "a", "label": "A"}],
            "documents": [{"key": "d", "title": "T", "markdown": "# T\n\nx",
                           "scopes": ["nope"]}],
        })


def test_an_invalid_intent_label_is_refused():
    with pytest.raises(kb_pack.PackError, match="văn phạm nhãn"):
        kb_pack.parse_pack({
            "pack_id": "x", "tenant_id": TENANT,
            "scopes": [{"key": "a", "business_unit": "a", "label": "A"}],
            "documents": [{"key": "d", "title": "T", "markdown": "# T\n\nx",
                           "scopes": ["a"]}],
            "intent_examples": [{"label": "KHÔNG PHẢI NHÃN", "text": "x",
                                 "source_ref": "r"}],
        })


def test_the_dry_run_plan_is_pure(pack):
    """``--dry-run`` must not need a database: it is the operator's safety net."""
    plan = kb_pack.plan_pack(pack, tenant_id="whoever")
    assert plan["tenant_id"] == "whoever"
    assert plan["documents"][0]["curated_qa_sections"] == 2
    assert plan["intent_examples"]["workflow:wf_leave_request"] >= 8
    assert plan["intent_examples"]["kb:default"] >= 8


# ── the loader on real Postgres ──────────────────────────────────────────────


def _document_row(conn, tenant_id: str, document_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.status, d.title, d.doc_code, d.content, d.effective_from "
            "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE d.id = %s AND c.tenant_id = %s", (int(document_id), tenant_id))
        row = cur.fetchone()
    assert row is not None, "tài liệu không thuộc tenant đang kiểm"
    return dict(row)


def _count(conn, sql: str, params: tuple) -> int:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return int(cur.fetchone()["n"])


def test_the_expectations_are_unmet_before_the_pack_is_seeded(pg_conn):
    """Red-when-removed: the migrated schema alone proves nothing.

    Every later assertion here would be vacuous if the strings were already in
    the database, so this pins the starting point.
    """
    needle = _expectations()["citation"]["chunk_must_contain"]
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_chunk WHERE text LIKE %s",
                  (f"%{needle}%",)) == 0
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_faq WHERE question = %s",
                  (_expectations()["faq_questions"][0]["question"],)) == 0


def test_seeding_writes_a_ready_document_with_visibility_and_applicability(
        pg_conn, pack):
    report = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)

    assert list(report["scope_ids"]) == ["hr"]
    document = report["documents"][0]
    assert document["status"] == "ready"
    assert document["skipped"] is False
    assert document["section_count"] >= 10
    assert document["chunk_count"] >= 1

    document_id = document["document_id"]
    row = _document_row(pg_conn, TENANT, document_id)
    assert row["status"] == "ready"
    assert row["doc_code"] == _expectations()["citation"]["doc_code"]
    assert str(row["effective_from"]) == "2026-01-01"
    # Fail-closed visibility (R-03): zero audience rows = nobody can read it.
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_document_audience "
                           "WHERE document_id = %s AND kind = 'all'",
                  (document_id,)) == 1
    # R-17 applicability: the document is labelled with the pack's scope.
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_applicability WHERE "
                           "subject_kind = 'document' AND subject_id = %s AND "
                           "scope_id = %s", (document_id, report["scope_ids"]["hr"])) == 1
    for needle in _expectations()["document_must_contain"]:
        assert needle in row["content"], f"nội dung thiếu chuỗi {needle!r}"


def test_the_citable_chunk_carries_the_article_and_the_figure(pg_conn, pack):
    report = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    citation = _expectations()["citation"]
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT section_path, text FROM kb_chunk WHERE document_id = %s "
            "AND text LIKE %s ORDER BY ord",
            (report["documents"][0]["document_id"],
             f"%{citation['chunk_must_contain']}%"))
        rows = [dict(r) for r in cur.fetchall()]
    assert rows, "không có đoạn nào chứa số ngày phép — trích dẫn sẽ rỗng"
    assert any(citation["section_path_contains"] in str(r["section_path"])
               for r in rows)


def test_seeding_twice_creates_one_document_and_republishes_nothing(pg_conn, pack):
    """Idempotence comes from the ingest path's own ``content_hash`` check."""
    first = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    second = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)

    assert second["documents"][0]["document_id"] == first["documents"][0]["document_id"]
    assert second["documents"][0]["status"] == "duplicate"
    assert second["documents"][0]["published_faq"] == 0
    assert second["documents"][0]["duplicate_faq"] == first["documents"][0]["published_faq"]
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_document d "
                           "JOIN kb_collection c ON c.id = d.collection_id "
                           "WHERE c.tenant_id = %s AND d.doc_code = %s",
                  (TENANT, _expectations()["citation"]["doc_code"])) == 1
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_faq WHERE tenant_id = %s "
                           "AND status = 'published'", (TENANT,)) == 2


def test_the_publish_gate_runs_without_ever_calling_a_model(pg_conn, pack,
                                                            monkeypatch):
    """RED if a prose article is ever handed to the proposer.

    ``_llm_section`` is replaced with something that raises ``AssertionError`` —
    NOT one of the exception types ``propose_for_sections`` tolerates — so a
    model call cannot be swallowed into ``proposals.errors`` and pass silently.
    """
    from services.runtime.knowledge import faq_gen

    def explode(*_args, **_kwargs):
        raise AssertionError("seeding a pack must never call an LLM")

    monkeypatch.setattr(faq_gen, "_llm_section", explode)
    report = kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    assert report["documents"][0]["published_faq"] == 2
    assert report["documents"][0]["rejected_faq"] == 0


def test_the_published_faq_is_found_by_the_t1_retrieval(pg_conn, pack):
    """The knowledge is reachable by the SAME lookup a chat turn performs."""
    from services.runtime.ai.kb_answer_router import embed_question, find_faq_for_turn

    kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    for item in _expectations()["faq_questions"]:
        question = item["question"]
        hit = find_faq_for_turn(
            pg_conn, TENANT,
            formulations=[(question, embed_question(question))],
            groups=[], roles=[])
        assert hit is not None, f"T1 không tìm thấy FAQ cho câu {question!r}"
        for needle in item["must_contain"]:
            assert needle in hit.answer, (
                f"câu trả lời T1 thiếu {needle!r}: {hit.answer!r}")
        for banned in item["must_not_contain"]:
            assert banned not in hit.answer


def test_another_tenant_cannot_see_the_seeded_faq(pg_conn, pack):
    from services.runtime.ai.kb_answer_router import embed_question, find_faq_for_turn

    kb_pack.seed_kb_pack(pg_conn, pack, tenant_id=TENANT)
    question = _expectations()["faq_questions"][0]["question"]
    assert find_faq_for_turn(
        pg_conn, OTHER_TENANT, formulations=[(question, embed_question(question))],
        groups=[], roles=[]) is None


def test_a_pack_that_cannot_prove_its_faq_count_fails_loud(pg_conn, pack):
    """A silently half-seeded corpus answers some questions and refuses others."""
    import dataclasses

    greedy = dataclasses.replace(pack, documents=tuple(
        dataclasses.replace(doc, expect_published_faq=doc.expect_published_faq + 1)
        for doc in pack.documents))
    with pytest.raises(kb_pack.PackError, match="cổng xuất bản"):
        kb_pack.seed_kb_pack(pg_conn, greedy, tenant_id=TENANT)


def test_seeding_a_scope_twice_updates_instead_of_duplicating(pg_conn, pack):
    first = kb_pack.ensure_scopes(pg_conn, pack, tenant_id=TENANT)
    second = kb_pack.ensure_scopes(pg_conn, pack, tenant_id=TENANT)
    assert first == second
    assert _count(pg_conn, "SELECT count(*) AS n FROM kb_scope WHERE tenant_id = %s "
                           "AND business_unit = %s", (TENANT, "hr")) == 1
