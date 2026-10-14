"""Lexical support (TD-0329 / TD-0330): the rule, the probe, and the two real cases.

The defect both debts describe is ONE conflation in the hybrid retrieval's lexical
leg: the minimum-should-match rule was a candidate FILTER *and* a ``top_k``
candidate CUT, while ``kb_answer`` reads "the leg returned this chunk"
(``fts_rank is not None``) as *"this passage has lexical support"* and drops
everything else before the composer. So a passage that satisfies the rule was
classified as unsupported whenever ``top_k`` denser chunks came first.

Measured in the api pod on the live corpus (2026-10-13, 801 chunks, fptshop):

* TD-0330 — "nhân viên bình thường thì nhận lương ngày nào?" (and 6 other ways of
  asking): the answering passage ("Công ty chi trả lương vào ngày 15 hàng tháng")
  matched 3 of the question's 6 lexemes and was **vector rank 1**, but cover
  density put it 44th–56th of 120–177 lexical candidates ⇒ no ``fts_rank`` ⇒
  dropped. 7/7 formulations lost it; the turn answered from the "nhân viên thôi
  việc" passage instead.
* TD-0329 — "log nghỉ phép ở đâu em ?": the bar counted "đâu" (the WHERE
  interrogative, missing from a stopword list that already held
  mấy/bao/nhiêu/nào/gì/sao), so 5 lexemes ⇒ bar 3, and the passage holding the
  answer can only ever match the 2 topical ones ⇒ rejected by the rule itself.
  4 chunks of 801 passed; they were about sick leave and accident forms.

Runs on the PG fidelity lane (``pg_conn``) with the mock embedding backend, so the
semantic leg is hash noise. Where "the vector leg ranks it first" is part of the
case under test, the query embedding is pinned to the target chunk's OWN stored
embedding — the real-world condition, made deterministic.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import hybrid, lexical_leg
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.retrieve import KnowledgeRetriever

T1 = "fptshop"
COLL = "policy"

#: The passage that answers the pay-date question, verbatim in shape from the live
#: corpus (a Q&A row: mentions each query term ONCE ⇒ low cover density).
PAY_ANSWER = (
    "CÂU HỎI: Khi nào Công ty trả lương và tôi nhận lương qua tài khoản nào? "
    "TRẢ LỜI: Công ty chi trả lương vào ngày 15 hàng tháng."
)
#: Dense distractors: table-like rows that repeat the question's words many times
#: — exactly what won the live leg (chunks 296/293 recruitment, 657/658/660
#: "thôi việc"). They are about a NARROWER audience / another topic.
PAY_NOISE = (
    "Nhân viên thôi việc: lương nhân viên thôi việc chi trả ngày 15 hoặc ngày 25 "
    "của tháng kế tiếp; nhân viên nhận lương sau khi nhân viên hoàn tất bàn giao.",
    "Nhân viên thôi việc nhận lương: trước ngày 12 hàng tháng nhân viên và quản lý "
    "xác nhận; nhân viên nhận lương ngày 15; nhân viên nhận lương ngày 25.",
    "Giới thiệu nhân viên mới với các nhân viên phòng ban; nhân viên nhận lương "
    "theo ngày công; nhân viên bình thường và nhân viên thử việc nhận lương.",
    "Xem xét và phê duyệt lương nhân viên: lương ngày, lương tháng, lương nhân "
    "viên thử việc, nhân viên nhận lương theo ngày làm việc.",
)

#: The passage that answers "log nghỉ phép ở đâu" (live chunks 1530/1531/1532).
#: It contains NEITHER "log" nor "đâu" nor "em" — only "nghỉ" and "phép".
LEAVE_ANSWER = (
    "CÂU HỎI: Thao tác thực hiện tạo đơn nghỉ phép trên hệ thống như thế nào? "
    "TRẢ LỜI: Tạo đơn nghỉ phép trên inside theo đường dẫn: "
    "Nhân sự >> Nhân viên >> Tạo đơn nghỉ phép."
)
#: What DID pass the inflated bar on the live corpus: chunks that happen to carry
#: the filler words ("đâu" / "em") next to one topical word.
LEAVE_NOISE = (
    "Nghỉ phép năm có bị trừ nếu nghỉ ốm có giấy bác sĩ không? Em nộp giấy ở đâu, "
    "nộp cho ai, ở đâu em cũng nộp được, em hỏi ở đâu.",
    "Bản tường trình tai nạn: em nộp ở đâu, ở đâu nhận, em gửi ở đâu, hồ sơ nghỉ "
    "ốm em nộp ở đâu, em hỏi ở đâu.",
)


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (T1, None, "FRT·all"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest_one(conn, body: str, *, title: str, audience=None) -> int:
    """One tiny document = one body chunk, so a test can place passages exactly."""
    result = KnowledgeIngestor(conn, T1).ingest_document(
        collection_name=COLL, markdown=f"# {title}\n\n{body}\n", title=title,
        scope_ids=[_scope(conn)],
        audience=[{"kind": "all"}] if audience is None else audience,
    )
    return int(result["document_id"] if isinstance(result, dict) else result)


def _chunk_with(conn, needle: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT id, embedding FROM kb_chunk WHERE text LIKE %s ORDER BY id",
                    (f"%{needle}%",))
        rows = [dict(r) for r in cur.fetchall()]
    assert len(rows) == 1, f"expected exactly one chunk matching {needle!r}, got {len(rows)}"
    return rows[0]


def _pin_query_vector(monkeypatch, conn, needle: str) -> int:
    """Make the chunk holding ``needle`` the VECTOR leg's rank-1 hit, deterministically.

    The stored embedding is its own nearest neighbour, which is what the real e5
    model does for these passages (measured: vector rank 1 on 7/7 pay-date
    formulations). Mock embeddings are hash noise, so without this the semantic
    half of the case under test would not exist.
    """
    chunk = _chunk_with(conn, needle)
    vector = chunk["embedding"]
    if isinstance(vector, str):  # pgvector returns its text form without the adapter
        vector = [float(x) for x in vector.strip("[]").split(",")]
    monkeypatch.setattr("services.runtime.knowledge.retrieve._embed_text",
                        lambda *a, **k: list(vector))
    return int(chunk["id"])


def _search(conn, query: str, **kwargs):
    return KnowledgeRetriever(conn, T1).search(query, groups=[], roles=[], **kwargs)


def _supported(hits: list[dict]) -> list[int]:
    """What ``kb_answer`` keeps as evidence: hits with lexical support."""
    return [h["chunk_id"] for h in hits if h.get("fts_rank") is not None]


# ── the rule: the question-filler class is the bar's denominator (TD-0329) ────

class TestQuestionFillerClass:
    def test_the_where_interrogative_is_dropped_like_its_siblings(self):
        """RED when "đâu" leaves the list: the bar it inflates is what rejected the
        answer to "log nghỉ phép ở đâu em ?"."""
        assert lexical_leg.fts_query_text("log nghỉ phép ở đâu em ?") == "log nghỉ phép em"
        assert lexical_leg.fts_query_text("tạo đơn nghỉ phép ở đâu") == "tạo đơn nghỉ phép"
        # Same word typed without diacritics folds to the same stopword.
        assert lexical_leg.fts_query_text("tao don nghi phep o dau") == "tao don nghi phep"

    def test_every_interrogative_in_the_class_is_dropped(self):
        """The list is a CLASS, not a case list — all of its members behave alike."""
        for word in ("mấy", "bao nhiêu", "nào", "gì", "sao", "thế nào", "đâu"):
            assert lexical_leg.fts_query_text(f"nghỉ phép {word}") == "nghỉ phép"

    def test_topical_words_still_survive(self):
        """Over-stopping is the opposite failure: nothing domain-bearing may go."""
        for term in ("phép", "nghỉ", "lương", "đơn", "công tác", "QĐ-2026-015", "Điều 5"):
            assert term in lexical_leg.fts_query_text(f"{term} ở đâu?")

    def test_a_question_of_only_filler_still_searches_something(self):
        assert lexical_leg.fts_query_text("ở đâu?") == "ở đâu?"
        assert lexical_leg.fts_query_text("") == ""
        assert lexical_leg.fts_query_text(None) == ""  # type: ignore[arg-type]

    def test_hybrid_still_exposes_the_normaliser(self):
        """Re-export: ``hybrid.fts_query_text`` is long-standing public surface."""
        assert hybrid.fts_query_text is lexical_leg.fts_query_text
        assert hybrid.MIN_SHOULD_MATCH == lexical_leg.MIN_SHOULD_MATCH == 0.5


# ── the probe: what it may and may not do (TD-0330) ──────────────────────────

class TestProbeBoundaries:
    def test_it_only_asks_about_candidates_a_leg_nominated(self):
        """It can NEVER introduce a chunk retrieval would not have considered."""
        vector = [{"chunk_id": 7}, {"chunk_id": 8}, {"chunk_id": 9}]
        fts = [{"chunk_id": 9}]
        assert lexical_leg.ids_to_probe(vector, fts, qtext="lương") == [7, 8]

    def test_a_chunk_the_leg_already_ranked_is_never_re_asked(self):
        assert lexical_leg.ids_to_probe([{"chunk_id": 3}], [{"chunk_id": 3}],
                                        qtext="lương") == []

    def test_no_query_text_means_no_probe(self):
        assert lexical_leg.ids_to_probe([{"chunk_id": 1}], [], qtext="") == []

    def test_the_kill_switch_restores_the_pre_probe_path(self, monkeypatch):
        monkeypatch.setattr(lexical_leg, "PROBE_ENABLED", False)
        assert lexical_leg.ids_to_probe([{"chunk_id": 1}], [], qtext="lương") == []

    def test_a_probed_row_is_strictly_weaker_than_the_legs_last_real_hit(self):
        """So the probe alone can never overtake a genuine lexical hit."""
        for top_k in (1, 5, 20, 100):
            rank = lexical_leg.support_rank(top_k)
            assert rank == top_k + 1
            assert 1.0 / (hybrid.RRF_K + top_k) > 1.0 / (hybrid.RRF_K + rank)

    def test_the_probe_statement_keeps_every_acl_filter(self):
        """D-6: the probe is built FROM the shared filters, not beside them."""
        sql = hybrid._SUPPORT_SQL
        for predicate in ("col.tenant_id = %(tenant)s", "d.status = 'ready'",
                          "kb_document_audience", "kb_applicability",
                          "effective_from", "effective_to"):
            assert predicate in sql
        assert "%(support_ids)s" in sql
        assert lexical_leg.SUPPORTED in sql

    def test_the_leg_and_the_probe_share_one_rule(self):
        """Not a copy: the same SQL fragment object appears in both statements."""
        assert lexical_leg.SUPPORTED in hybrid._FTS_SQL
        assert lexical_leg.SUPPORTED in hybrid._SUPPORT_SQL


class TestFusionWithSupportRows:
    def _row(self, chunk_id: int, score: float = 0.1) -> dict:
        return {"chunk_id": chunk_id, "document_id": 1, "text": "t", "section_path": "",
                "page_from": None, "doc_code": None, "title": "", "effective_from": None,
                "effective_to": None, "leg_score": score}

    def test_no_support_rows_is_the_old_fusion(self):
        """RRF arithmetic, unchanged: 1/(k+rank) summed over the legs."""
        hits = hybrid._fuse([self._row(1, 0.9), self._row(2, 0.8)],
                            [self._row(2, 0.5)], top_n=5)
        by_id = {h["chunk_id"]: h for h in hits}
        assert by_id[2]["score"] == pytest.approx(1 / 62 + 1 / 61)
        assert by_id[1]["score"] == pytest.approx(1 / 61)
        assert by_id[1]["fts_rank"] is None

    def test_every_support_row_gets_the_same_rank_and_addend(self):
        """One constant for all: the leg has no opinion on their relative order."""
        rank = lexical_leg.support_rank(20)
        hits = hybrid._fuse(
            [self._row(1), self._row(2), self._row(3)], [self._row(3)], top_n=5,
            support_rows=[self._row(1, 0.4), self._row(2, 0.2)], support_rank=rank)
        by_id = {h["chunk_id"]: h for h in hits}
        assert by_id[1]["fts_rank"] == by_id[2]["fts_rank"] == rank
        assert by_id[1]["score"] == pytest.approx(1 / 61 + 1 / (60 + rank))
        assert by_id[2]["score"] == pytest.approx(1 / 62 + 1 / (60 + rank))
        assert by_id[1]["fts_score"] == pytest.approx(0.4)
        # The genuine leg hit keeps its own rank and score.
        assert by_id[3]["fts_rank"] == 1
        assert by_id[3]["score"] == pytest.approx(1 / 63 + 1 / 61)

    def test_a_genuine_leg_rank_is_never_overwritten(self):
        hits = hybrid._fuse([self._row(1)], [self._row(1, 0.7)], top_n=5,
                            support_rows=[self._row(1, 0.1)], support_rank=21)
        assert hits[0]["fts_rank"] == 1
        assert hits[0]["fts_score"] == pytest.approx(0.7)
        assert hits[0]["score"] == pytest.approx(1 / 61 + 1 / 61)

    def test_a_support_row_cannot_add_a_candidate(self):
        """Belt and braces: even a hand-made row for an unknown id is ignored."""
        hits = hybrid._fuse([self._row(1)], [], top_n=5,
                            support_rows=[self._row(99)], support_rank=21)
        assert [h["chunk_id"] for h in hits] == [1]

    def test_support_rank_none_disables_the_branch(self):
        hits = hybrid._fuse([self._row(1)], [], top_n=5,
                            support_rows=[self._row(1)], support_rank=None)
        assert hits[0]["fts_rank"] is None


# ── the two real cases, end to end on real Postgres ─────────────────────────

class TestPayDateCase:
    """TD-0330: the answer is semantically first and lexically supported, yet the
    cover-density cut classified it as unsupported and the composer never saw it."""

    QUESTION = "nhân viên bình thường thì nhận lương ngày nào?"

    def _corpus(self, conn) -> None:
        _ingest_one(conn, PAY_ANSWER, title="Q&A lương")
        for i, body in enumerate(PAY_NOISE):
            _ingest_one(conn, body, title=f"Thủ tục thôi việc {i}")

    def test_the_answer_is_lexically_supported_even_outside_the_legs_pool(
            self, pg_conn, monkeypatch):
        """THE regression. RED without the probe: ``fts_rank`` stays None and
        ``kb_answer`` drops the only passage that answers the question."""
        self._corpus(pg_conn)
        answer_id = _pin_query_vector(monkeypatch, pg_conn, "ngày 15 hàng tháng")
        hits = _search(pg_conn, self.QUESTION, top_k=2, top_n=5)

        answer = next((h for h in hits if h["chunk_id"] == answer_id), None)
        assert answer is not None, f"answer chunk missing from {_supported(hits)}"
        assert answer["vector_rank"] == 1, "the semantic leg must rank it first"
        assert answer["fts_rank"] == lexical_leg.support_rank(2), (
            "a passage containing enough of the question's words must be reported "
            "as lexically supported even when denser chunks filled the leg's top_k")
        assert answer["fts_score"] is not None and answer["fts_score"] > 0
        assert answer_id in _supported(hits)

    def test_without_the_probe_the_same_passage_is_thrown_away(
            self, pg_conn, monkeypatch):
        """The defect itself, pinned: with the probe off the evidence set loses it
        — which is what the live corpus showed on 7/7 formulations."""
        self._corpus(pg_conn)
        answer_id = _pin_query_vector(monkeypatch, pg_conn, "ngày 15 hàng tháng")
        monkeypatch.setattr(lexical_leg, "PROBE_ENABLED", False)
        hits = _search(pg_conn, self.QUESTION, top_k=2, top_n=5)

        answer = next((h for h in hits if h["chunk_id"] == answer_id), None)
        assert answer is not None and answer["vector_rank"] == 1
        assert answer["fts_rank"] is None
        assert answer_id not in _supported(hits)

    def test_the_probe_does_not_reorder_the_legs_own_hits(self, pg_conn, monkeypatch):
        """Only scores of previously-unsupported candidates may change."""
        self._corpus(pg_conn)
        _pin_query_vector(monkeypatch, pg_conn, "ngày 15 hàng tháng")
        after = _search(pg_conn, self.QUESTION, top_k=2, top_n=20)
        monkeypatch.setattr(lexical_leg, "PROBE_ENABLED", False)
        before = _search(pg_conn, self.QUESTION, top_k=2, top_n=20)

        assert {h["chunk_id"] for h in before} == {h["chunk_id"] for h in after}, (
            "the probe must not change WHICH chunks are candidates")
        ranked_before = {h["chunk_id"]: (h["fts_rank"], h["fts_score"])
                         for h in before if h["fts_rank"] is not None}
        ranked_after = {h["chunk_id"]: (h["fts_rank"], h["fts_score"])
                        for h in after if h["chunk_id"] in ranked_before}
        assert ranked_before == ranked_after
        order_before = [h["chunk_id"] for h in before if h["chunk_id"] in ranked_before]
        order_after = [h["chunk_id"] for h in after if h["chunk_id"] in ranked_before]
        assert order_before == order_after


class TestLeaveRequestCase:
    """TD-0329: the rule's own denominator rejected the answer — "đâu" counted as
    a term the passage had to match, so 2 topical words could never reach a bar of 3."""

    QUESTION = "log nghỉ phép ở đâu em ?"

    def _corpus(self, conn) -> None:
        _ingest_one(conn, LEAVE_ANSWER, title="Q&A nghỉ phép")
        for i, body in enumerate(LEAVE_NOISE):
            _ingest_one(conn, body, title=f"Hồ sơ {i}")

    def test_the_answer_survives_the_lexical_support_filter(self, pg_conn):
        """RED when "đâu" is put back into the bar: the bar becomes 3 of
        {log, nghi, phep, dau, em} and the answer matches only {nghi, phep}."""
        self._corpus(pg_conn)
        hits = _search(pg_conn, self.QUESTION, top_n=5)
        answer = next((h for h in hits if "Nhân sự >> Nhân viên" in h["text"]), None)
        assert answer is not None, f"answer missing from {[h['text'][:40] for h in hits]}"
        assert answer["fts_rank"] is not None, (
            "the passage holding the answer must have lexical support; without it "
            "kb_answer refuses with 'chưa thấy văn bản' on an answerable question")
        assert answer["chunk_id"] in _supported(hits)

    def test_a_colloquial_verb_alone_does_not_sink_the_question(self, pg_conn):
        """"log" is nobody's policy word (document frequency 1 of 801 live chunks).
        The two topical words must still carry the question."""
        self._corpus(pg_conn)
        for phrasing in ("log nghỉ phép ở đâu em ?", "nhập đơn nghỉ phép ở đâu",
                         "xin nghỉ phép thì làm ở đâu"):
            hits = _search(pg_conn, phrasing, top_n=5)
            answers = [h for h in hits
                       if "Nhân sự >> Nhân viên" in h["text"] and h["fts_rank"] is not None]
            assert answers, f"{phrasing!r} lost the answer: {_supported(hits)}"


class TestProbeRespectsVisibility:
    def test_an_invisible_chunk_stays_invisible_to_the_probe(self, pg_conn):
        """Fail-closed (R-03 / D-6): the probe runs the SHARED filters, so a chunk
        with no audience row cannot be surfaced by asking about it directly."""
        _ingest_one(pg_conn, LEAVE_ANSWER, title="Nội bộ", audience=[])
        hidden = _chunk_with(pg_conn, "Nhân sự >> Nhân viên")
        params = hybrid._params(tenant_id=T1, groups=[], roles=[], scope_ids=None,
                                collection_name=None, top_k=20)
        rows = hybrid._run_leg(pg_conn, hybrid._SUPPORT_SQL, {
            **params, "qtext": "tạo đơn nghỉ phép", "support_ids": [int(hidden["id"])],
            "min_match": lexical_leg.MIN_SHOULD_MATCH})
        assert rows == []

    def test_another_tenants_chunk_is_never_probed_into_view(self, pg_conn):
        _ingest_one(pg_conn, LEAVE_ANSWER, title="Q&A nghỉ phép")
        visible = _chunk_with(pg_conn, "Nhân sự >> Nhân viên")
        params = hybrid._params(tenant_id="long_chau", groups=[], roles=[],
                                scope_ids=None, collection_name=None, top_k=20)
        rows = hybrid._run_leg(pg_conn, hybrid._SUPPORT_SQL, {
            **params, "qtext": "tạo đơn nghỉ phép", "support_ids": [int(visible["id"])],
            "min_match": lexical_leg.MIN_SHOULD_MATCH})
        assert rows == []
