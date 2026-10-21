"""R-27 — synonym proposals mined from the corpus: grounded, HITL, never applied.

Runs on the per-test PostgreSQL clone (the dictionary, the corpus and the proposals
are all real rows); the MODEL is faked at ``LLMService.complete``, the one seam the
production call goes through, so the prompt/redaction/parse path is the real one.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestAdmission``  — the deterministic gate. Accept whatever the model says and
                       ``…ungrounded_pair_is_refused`` / ``…number_pair_is_refused``
                       go red (a model inventing "12 ngày" ↔ "mười hai ngày" would
                       widen a question about one number into another).
* ``TestHitl``       — nothing reaches the live dictionary: proposals are
                       ``status='proposed'`` and ``expand_query`` ignores them.
                       Write ``active`` instead and ``…never_answers_before_a_human``
                       fails — that is R-27's acceptance ("0 mục từ điển được ghi mà
                       không có người duyệt").
* ``TestRerun``      — a re-run never overwrites a human decision (accepted stays
                       accepted, rejected stays rejected).
* ``TestDegrade``    — a model that is down still seeds the sample set and SAYS so.
* ``TestRoutes``     — the endpoint's auth + shape, and that review goes through the
                       EXISTING list/patch endpoints (no second review door).
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_query_norm, kb_shorthand_store as store
from services.runtime.ai import kb_synonym_mining as mining
from services.runtime.ai.llm_errors import LLMUnavailableError
from services.runtime.ai.llm_service import LLMResponse, LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor

ADMIN = "finance.lead"
READER = "finance.approver"
TENANT = "fptshop"

SALARY_DOC = """Quyết định QĐ-2026-030 về chế độ lương.

Điều 3. Xét tăng lương
Nhân viên được xét tăng lương mỗi năm một lần.

Điều 4. Giảm lương
Trường hợp giảm lương phải có quyết định của Giám đốc Nhân sự.
"""

#: What the faked model offers. The first two pairs are grounded in the document and
#: are NOT in :data:`mining.SAMPLE_PAIRS`, so they exercise the mining path cleanly;
#: ("tăng lương", "lên lương") IS in the sample set and therefore proves the
#: already-known reporting; the rest is everything the deterministic gate must throw
#: away (ungrounded, numeric, too long, self-pair, junk).
MODEL_PAIRS = [
    {"a": "nhân viên", "b": "người lao động"},
    {"a": "quyết định", "b": "văn bản"},
    {"a": "tăng lương", "b": "lên lương"},
    {"a": "nghỉ phép", "b": "nghỉ việc"},
    {"a": "12 ngày", "b": "mười hai ngày"},
    {"a": "nhân viên", "b": "nhan vien"},
    {"a": "nhân viên", "b": "người làm việc theo hợp đồng lao động công ty"},
    {"a": "nhân viên", "b": ""},
    "not-a-pair",
]


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _fresh_dictionary_cache():
    kb_query_norm.invalidate_cache()
    yield
    kb_query_norm.invalidate_cache()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _ingest(markdown: str = SALARY_DOC, *, tenant: str = TENANT) -> dict:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) "
                "VALUES (%s, NULL, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (tenant, tenant.upper()))
            scope_id = int(cur.fetchone()["id"])
        conn.commit()
        return KnowledgeIngestor(conn, tenant).ingest_document(
            collection_name="policy", markdown=markdown, title="Chế độ lương",
            scope_ids=[scope_id], audience=[{"kind": "all"}], doc_code="QĐ-2026-030")


def _rows(where: str = "", params: tuple = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM kb_shorthand {where} ORDER BY term", params)
        return [dict(r) for r in cur.fetchall()]


def _fake_model(monkeypatch, pairs=MODEL_PAIRS, *, text: str | None = None,
                error: Exception | None = None) -> list[dict]:
    """Patch the ONE seam the production call uses; record what it was asked."""
    seen: list[dict] = []

    def fake(self, **kwargs):
        seen.append(kwargs)
        if error is not None:
            raise error
        body = text if text is not None else json.dumps(
            {"pairs": pairs}, ensure_ascii=False)
        return LLMResponse(text=body, model="gemma4:26b-a4b-test",
                           provider="openai_compat")

    monkeypatch.setattr(LLMService, "complete", fake)
    return seen


def _propose(**kwargs) -> dict:
    with kb_connection() as conn:
        return mining.propose(conn, TENANT, created_by=ADMIN, **kwargs)


def _log_unanswered(question: str, *, reason: str, tenant: str = TENANT,
                    times: int = 1) -> None:
    """Log a REFUSAL the way the cascade does (``kb_answer_store`` shape).

    ``reason`` is explicit on purpose: it is the only thing that separates a
    wording gap from the refusals a dictionary cannot fix, so no test may inherit
    it by default.
    """
    with kb_connection() as conn:
        with conn.cursor() as cur:
            for _ in range(times):
                cur.execute(
                    "INSERT INTO kb_unanswered (tenant_id, question_redacted, "
                    "reason, stopped_at_tier) VALUES (%s, %s, %s, 't2')",
                    (tenant, question, reason),
                )
        conn.commit()


LEXICAL = mining.MINE_REASONS_LEXICAL[0]
#: The abbreviation from issue #2 ("công tác phí"). It appears NOWHERE in the
#: product: not in the code dictionary, not in the seed, not in this module — only
#: in the fixture backlog below. So a proposal carrying it can only have come out
#: of the loop, which is the whole claim of R-5 ("không thêm 1 dòng ctp").
GAP_TERM = "ctp"
GAP_QUESTION = f"cho em hỏi {GAP_TERM} đi công tác tính thế nào"


# ── the deterministic gate ───────────────────────────────────────────────────


class TestAdmission:
    def test_a_grounded_pair_is_proposed_in_both_directions(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch)
        result = _propose()
        assert result["llm"]["available"] is True
        pairs = {(r["term"], r["expansion"]) for r in result["proposed"]}
        assert ("nhân viên", "người lao động") in pairs
        assert ("người lao động", "nhân viên") in pairs, "widening needs both ways"
        assert ("quyết định", "văn bản") in pairs
        assert all(r["kind"] == store.KIND_SYNONYM for r in result["proposed"])
        assert all(r["status"] == "proposed" for r in result["proposed"])

    def test_a_pair_the_dictionary_already_knows_is_reported_not_dropped(
            self, monkeypatch):
        """("tăng lương", "lên lương") ships in the sample set, so the mined write
        leaves it alone — and says so, instead of looking like the model missed it."""
        _ingest()
        _fake_model(monkeypatch)
        result = _propose()
        skipped = {(s["term"], s["expansion"]) for s in result["skipped"]}
        assert ("tăng lương", "lên lương") in skipped
        assert all(s["reason"] == "already_in_dictionary" for s in result["skipped"])

    def test_an_ungrounded_pair_is_refused(self, monkeypatch):
        """Neither "nghỉ phép" nor "nghỉ việc" is in the salary document, so the
        model had nothing to anchor on — the pair is dropped, not stored."""
        _ingest()
        _fake_model(monkeypatch)
        terms = {r["term"] for r in _propose()["proposed"]}
        assert "nghỉ phép" not in terms and "nghỉ việc" not in terms

    @pytest.mark.parametrize("bad", ["12 ngày", "mười hai ngày", "nhan vien",
                                     "người làm việc theo hợp đồng lao động công ty"])
    def test_numbers_duplicates_and_sentences_are_refused(self, monkeypatch, bad):
        _ingest()
        _fake_model(monkeypatch)
        terms = {r["term"] for r in _propose()["proposed"]}
        assert bad not in terms

    def test_the_model_only_sees_a_bounded_corpus_window(self, monkeypatch):
        _ingest()
        seen = _fake_model(monkeypatch)
        _propose()
        assert len(seen) == 1
        sent = seen[0]
        assert sent["feature"] == mining.FEATURE
        assert sent["model_tier"] == "auto", "the tier is config, never a model id"
        assert sent["metadata"]["dataset_kind"] == "synthetic"
        assert len(sent["user_prompt"]) <= mining.CORPUS_CHARS + 2000
        assert "tăng lương" in sent["user_prompt"], "the corpus text is the input"
        assert "response_format" not in sent, "openai_compat answers 501 (TD-0310)"

    def test_unparseable_output_proposes_nothing(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, text="xin lỗi, em không chắc")
        result = _propose()
        assert result["proposed"] == []
        assert result["llm"]["available"] is True, "the model answered, uselessly"

    def test_one_document_can_be_scanned_alone(self, monkeypatch):
        out = _ingest()
        other = _ingest(markdown="Điều 1. Công tác phí\nMức phụ cấp công tác.",
                        tenant=TENANT)
        seen = _fake_model(monkeypatch)
        result = _propose(document_id=out["document_id"])
        assert result["scanned"]["documents"] == [out["document_id"]]
        assert str(other["document_id"]) not in str(result["scanned"]["documents"])
        assert "công tác" not in seen[0]["user_prompt"]
        # provenance travels with the proposal so the review screen can show it
        assert {r["source_document_id"] for r in result["proposed"]} == \
            {out["document_id"]}

    def test_another_tenants_corpus_is_never_scanned(self, monkeypatch):
        _ingest(tenant="long_chau")
        seen = _fake_model(monkeypatch)
        result = _propose()
        assert result["scanned"]["chunks"] == 0
        assert seen == [], "no corpus ⇒ no model call at all"
        assert "chưa có văn bản" in result["llm"]["reason"]


# ── nothing reaches the live dictionary ──────────────────────────────────────


class TestHitl:
    def test_proposals_never_answer_before_a_human(self, monkeypatch):
        """R-27's acceptance: 0 dictionary entries without a reviewer. The proposal
        exists, and query expansion still does NOT use it."""
        _ingest()
        _fake_model(monkeypatch)
        _propose()
        assert all(r["status"] == "proposed" for r in _rows("WHERE source = 'mined'"))
        assert "nhân viên" not in kb_query_norm.expand_query(
            "người lao động được nghỉ bao nhiêu ngày", tenant_id=TENANT)

    def test_accepting_one_makes_it_widen_the_query(self, monkeypatch, client):
        """The review door is the EXISTING patch endpoint — accepting is what turns
        a proposal into retrieval behaviour, and only then."""
        _ingest()
        _fake_model(monkeypatch)
        proposed = _propose()["proposed"]
        row = next(r for r in proposed if r["term"] == "người lao động")
        res = client.patch(f"/kb/shorthand/{row['id']}", headers=_hdr(ADMIN),
                           json={"status": "active"})
        assert res.status_code == 200, res.text
        assert "nhân viên" in kb_query_norm.expand_query(
            "người lao động được nghỉ bao nhiêu ngày", tenant_id=TENANT)

    def test_the_sample_set_is_seeded_as_proposals(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch)
        result = _propose()
        sample = {(r["term"], r["expansion"]) for r in result["sample"]}
        for left, right in mining.SAMPLE_PAIRS:
            assert (left, right) in sample and (right, left) in sample
        seeded = _rows("WHERE source = 'seed' AND tenant_id = %s", (TENANT,))
        assert seeded, "the sample set must be reviewable data, not code"
        assert all(r["status"] == "proposed" for r in seeded)
        assert all(r["kind"] == store.KIND_SYNONYM for r in seeded)

    def test_the_feedback_pairs_are_in_the_sample_set(self):
        """#21 named these: "tăng/lên lương" and "giảm/hạ lương"."""
        pairs = {tuple(sorted(p)) for p in mining.SAMPLE_PAIRS}
        assert tuple(sorted(("tăng lương", "lên lương"))) in pairs
        assert tuple(sorted(("giảm lương", "hạ lương"))) in pairs


class TestRerun:
    def test_a_rerun_keeps_an_accepted_term(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch)
        first = _propose()["proposed"]
        row = next(r for r in first if r["term"] == "người lao động")
        with kb_connection() as conn:
            store.update_shorthand(conn, TENANT, row["id"], status="active",
                                   expansion="nhân viên, cán bộ nhân viên")
        _propose()
        after = _rows("WHERE term = 'người lao động'")[0]
        assert after["status"] == "active"
        assert after["expansion"] == "nhân viên, cán bộ nhân viên", "human wording stands"

    def test_a_rerun_never_revives_a_rejected_term(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch)
        row = next(r for r in _propose()["proposed"] if r["term"] == "người lao động")
        with kb_connection() as conn:
            store.update_shorthand(conn, TENANT, row["id"], status="rejected")
        result = _propose()
        assert all(r["term"] != "người lao động" for r in result["proposed"])
        assert _rows("WHERE term = 'người lao động'")[0]["status"] == "rejected"

    def test_a_rerun_proposes_nothing_new(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch)
        first = _propose()
        second = _propose()
        assert first["proposed"] and second["proposed"] == []
        assert second["sample"] == []


class TestDegrade:
    def test_a_model_that_is_down_still_seeds_the_sample_and_says_so(
            self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        result = _propose()
        assert result["proposed"] == []
        assert result["llm"]["available"] is False
        assert "endpoint down" in result["llm"]["reason"]
        assert result["sample"], "the reviewer still has the sample set to work on"


# ── the HTTP surface ─────────────────────────────────────────────────────────


class TestRoutes:
    def test_requires_kb_admin(self, client):
        assert client.post("/kb/shorthand/synonyms/mine").status_code == 401
        assert client.post("/kb/shorthand/synonyms/mine",
                           headers=_hdr(READER)).status_code == 403

    def test_endpoint_shape(self, client, monkeypatch):
        _ingest()
        _fake_model(monkeypatch)
        res = client.post("/kb/shorthand/synonyms/mine", headers=_hdr(ADMIN),
                          json={"limit": 5})
        assert res.status_code == 200, res.text
        body = res.json()
        assert set(body) >= {"document_id", "scanned", "proposed", "sample", "llm"}
        assert set(body["scanned"]) == {"chunks", "chars", "documents"}
        assert body["llm"]["available"] is True and body["llm"]["model"]
        row = body["proposed"][0]
        assert set(row) >= {"id", "term", "expansion", "kind", "status",
                            "source_document_id"}
        assert row["status"] == "proposed"

    def test_review_uses_the_existing_endpoints(self, client, monkeypatch):
        """No accept/reject endpoint was minted for R-27: the proposals are ordinary
        dictionary rows, listed and decided through the doors that already exist."""
        _ingest()
        _fake_model(monkeypatch)
        client.post("/kb/shorthand/synonyms/mine", headers=_hdr(ADMIN))
        listed = client.get("/kb/shorthand?status=proposed&kind=synonym",
                            headers=_hdr(ADMIN))
        assert listed.status_code == 200
        terms = {r["term"] for r in listed.json()["shorthand"]}
        assert "người lao động" in terms
        row_id = next(r["id"] for r in listed.json()["shorthand"]
                      if r["term"] == "người lao động")
        assert client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                            json={"status": "rejected"}).status_code == 200


# ── R-5 · the refusal backlog is the evidence (deterministic half) ───────────


class TestLexicalGapMining:
    """R-5 red-when-removed: drop the ``no_lexical_support`` source and every test
    in this class goes red — there is no other way for ``ctp`` to appear.

    The model is DOWN in every test here on purpose: this half of the loop must not
    inherit the endpoint's failure mode (degrade-to-resolvable, §0).
    """

    def test_a_repeated_abbreviation_is_proposed_for_review(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=3)
        result = _propose()
        assert result["llm"]["available"] is False, "no model was needed"
        mined = result["shorthand"]
        assert mined["scanned"] == 3 and mined["reasons"] == [LEXICAL]
        assert GAP_TERM in {p["term"] for p in mined["proposed"]}
        row = _rows("WHERE term = %s", (GAP_TERM,))[0]
        assert row["status"] == "proposed", "never applied before a human"
        assert row["source"] == "mined", "the evidence of the loop, not a seed line"
        assert row["kind"] == store.KIND_ABBREVIATION
        assert row["expansion"] == "", "guessing what 'ctp' means is the human's call"
        assert row["tenant_id"] == TENANT and row["created_by"] == ADMIN
        assert GAP_TERM in row["note"], "the example question is the reviewer's context"

    def test_removing_the_lexical_source_proposes_nothing(self, monkeypatch):
        """THE acceptance of R-5 (§Verification): the same questions refused for any
        other reason are not a wording gap, so they must propose nothing."""
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason="abstained", times=3)
        _log_unanswered(GAP_QUESTION, reason="followup_off_topic", times=2)
        mined = _propose()["shorthand"]
        assert mined["scanned"] == 0 and mined["proposed"] == []
        assert _rows("WHERE source = 'mined'") == []

    def test_the_reason_class_is_the_one_the_gate_writes(self):
        """Boundary: the producer of the code owns its spelling. A second literal
        here would keep proposing from a reason nothing ever writes."""
        from services.runtime.ai import kb_evidence_admit as admit

        assert mining.MINE_REASONS_LEXICAL == (admit.REASON_NO_LEXICAL_SUPPORT,)
        assert LEXICAL == "no_lexical_support"

    def test_proposals_are_ranked_by_frequency(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=3)
        _log_unanswered("che do tnld ra sao", reason=LEXICAL)
        proposed = _propose()["shorthand"]["proposed"]
        ranked = [(p["term"], p["hits"]) for p in proposed
                  if p["term"] in (GAP_TERM, "tnld")]
        assert ranked[0][0] == GAP_TERM, f"most-asked gap first, got {ranked}"
        assert [h for _, h in ranked] == sorted((h for _, h in ranked), reverse=True)
        assert dict(ranked) == {GAP_TERM: 3, "tnld": 1}

    def test_no_term_is_hardcoded_anywhere(self, monkeypatch):
        """The proposal exists BECAUSE of the backlog row. Nothing in the code
        dictionary, the migration seed or this module carries ``ctp``."""
        assert GAP_TERM not in kb_query_norm.SHORTHAND
        assert GAP_TERM not in kb_query_norm.SYNONYMS
        assert all(GAP_TERM not in pair for pair in mining.SAMPLE_PAIRS)
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        assert _rows("WHERE term = %s", (GAP_TERM,)) == [], "not seeded"
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=2)
        _propose()
        assert [r["source"] for r in _rows("WHERE term = %s", (GAP_TERM,))] == ["mined"]

    def test_a_rerun_duplicates_nothing(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=2)
        first = _propose()["shorthand"]
        second = _propose()["shorthand"]
        assert GAP_TERM in {p["term"] for p in first["proposed"]}
        assert second["proposed"] == [], "already proposed ⇒ nothing new"
        assert second["scanned"] == first["scanned"], "same population, both runs"
        assert len(_rows("WHERE term = %s", (GAP_TERM,))) == 1

    def test_a_rejected_term_is_never_proposed_again(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=2)
        row_id = next(p["id"] for p in _propose()["shorthand"]["proposed"]
                      if p["term"] == GAP_TERM)
        with kb_connection() as conn:
            store.update_shorthand(conn, TENANT, row_id, status="rejected")
        assert _propose()["shorthand"]["proposed"] == []
        assert _rows("WHERE term = %s", (GAP_TERM,))[0]["status"] == "rejected"

    def test_another_tenants_refusals_are_never_mined(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=3, tenant="long_chau")
        mined = _propose()["shorthand"]
        assert mined["scanned"] == 0 and mined["proposed"] == []

    def test_a_resolved_refusal_is_not_mined(self, monkeypatch):
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=2)
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_unanswered SET resolved_at = NOW()")
            conn.commit()
        assert _propose()["shorthand"]["scanned"] == 0

    def test_one_admin_action_ends_at_the_existing_review_surface(
            self, client, monkeypatch):
        """"Duyệt một cú trên bề mặt đã có": the mining endpoint that exists today
        produces the proposal, the dictionary list shows it and the PATCH that exists
        today is what finally changes how a question is read."""
        _ingest()
        _fake_model(monkeypatch, error=LLMUnavailableError("endpoint down"))
        _log_unanswered(GAP_QUESTION, reason=LEXICAL, times=3)
        res = client.post("/kb/shorthand/synonyms/mine", headers=_hdr(ADMIN))
        assert res.status_code == 200, res.text
        assert GAP_TERM in {p["term"] for p in res.json()["shorthand"]["proposed"]}
        listed = client.get("/kb/shorthand?status=proposed&kind=abbreviation",
                            headers=_hdr(ADMIN))
        row = next(r for r in listed.json()["shorthand"] if r["term"] == GAP_TERM)
        assert kb_query_norm.normalize_query(f"{GAP_TERM} bao nhiêu", tenant_id=TENANT) \
            == f"{GAP_TERM} bao nhiêu", "a proposal changes nothing"
        accepted = client.patch(f"/kb/shorthand/{row['id']}", headers=_hdr(ADMIN),
                                json={"status": "active", "expansion": "công tác phí"})
        assert accepted.status_code == 200, accepted.text
        assert kb_query_norm.normalize_query(f"{GAP_TERM} bao nhiêu",
                                             tenant_id=TENANT) == "công tác phí bao nhiêu"
