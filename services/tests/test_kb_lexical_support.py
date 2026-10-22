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

from services.runtime.knowledge import hybrid, lexical_leg, tenant_scope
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


def _named_scope(conn, business_unit: str, label: str, aliases: list[str]) -> int:
    """A scope with a UNIT NAME — what TD-0415's rule partitions on."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT "
            "(coalesce(tenant_id, ''), coalesce(business_unit, '')) DO UPDATE SET "
            "label = EXCLUDED.label, aliases = EXCLUDED.aliases RETURNING id",
            (T1, business_unit, label, aliases))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest_one(conn, body: str, *, title: str, audience=None, scope_id=None) -> int:
    """One tiny document = one body chunk, so a test can place passages exactly."""
    result = KnowledgeIngestor(conn, T1).ingest_document(
        collection_name=COLL, markdown=f"# {title}\n\n{body}\n", title=title,
        scope_ids=[_scope(conn) if scope_id is None else scope_id],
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
        """D-6: the probe is built FROM the shared filters, not beside them.

        The tenant predicate is the reader's VISIBLE TENANT SET since ADR-0067
        (own tenant + active ancestors) — still one predicate, still in SQL, still
        spliced from ``hybrid._FILTERS`` rather than restated here.
        """
        sql = hybrid._SUPPORT_SQL
        for predicate in ("col.tenant_id = ANY(%(tenants)s::text[])",
                          "d.status = 'ready'", "kb_document_audience",
                          "kb_applicability", "effective_from", "effective_to"):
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


#: BUG-1, verbatim from the CI check of 2026-10-16: the SAME topic, same corpus,
#: same user — the short form answered, the long form refused for want of lexical
#: support. 5 lexemes against 31, so the share-only bar went 3 → 16.
BUG1_SHORT = "Công tác phí đi tỉnh tính thế nào?"
BUG1_LONG = (
    "Em mới vào làm, tuần sau em được cử đi công tác ở tỉnh khác khoảng 3 ngày. "
    "Em muốn hỏi là tiền đi lại với tiền ở khách sạn thì công ty chi trả theo "
    "mức nào, và sau khi đi về em cần nộp những giấy tờ gì để được hoàn lại tiền ạ?"
)
#: The passage that answers both halves of the pair.
TRAVEL_ANSWER = (
    "Mức khoán công tác phí đi tỉnh: tiền đi lại thanh toán theo vé thực tế, "
    "tiền phòng khách sạn tối đa 600.000 đồng một đêm. Hồ sơ hoàn tiền gồm đề "
    "nghị thanh toán và vé."
)
#: Dense distractors that repeat the long question's filler words without being
#: about travel allowance — what wins cover density when the bar is unreachable.
TRAVEL_NOISE = (
    "Nhân viên mới vào làm: tuần đầu nhân viên nhận đồng phục, nhân viên mới "
    "đăng ký tài khoản, nhân viên mới nộp giấy tờ cho nhân sự.",
    "Quy định giấy tờ nộp cho công ty: giấy tờ bản sao, giấy tờ công chứng, "
    "nhân viên nộp giấy tờ theo mức quy định của công ty.",
)

#: The pre-R-3 rule, for the red-when-removed pairs: no ceiling on the bar and no
#: syllable weighting. Built through the SHIPPED generator, so "the fix removed"
#: cannot drift from "the fix applied".
PRE_R3_RULE = lexical_leg.supported_sql(max_should_match=10**6, ubiquitous=(),
                                        scope_identifier=False)


def _bar(conn, question: str, *, rule_cap=None, rule_ubiquitous=None) -> tuple[int, int]:
    """``(lexemes_counted, bar)`` Postgres computes for ``question``.

    Asks the server the same two numbers the rule asks itself, so the test reads
    the ACTUAL arithmetic of :data:`lexical_leg.SUPPORTED` rather than a Python
    re-implementation of it.
    """
    cap = lexical_leg.MAX_SHOULD_MATCH if rule_cap is None else rule_cap
    ubiquitous = (lexical_leg.UBIQUITOUS_SYLLABLES if rule_ubiquitous is None
                  else rule_ubiquitous)
    sql = (f"SELECT count(*) AS all_lexemes, "
           f"LEAST(GREATEST(ceil({lexical_leg.bar_denominator_sql(ubiquitous)} "
           f"* %(min_match)s), 1), {cap}) AS bar "
           f"FROM unnest({lexical_leg.QUERY_LEXEMES}) ql")
    with conn.cursor() as cur:
        cur.execute(sql, {"qtext": lexical_leg.fts_query_text(question),
                          "min_match": lexical_leg.MIN_SHOULD_MATCH})
        row = cur.fetchone()
    return int(row["all_lexemes"]), int(row["bar"])


def _rare(conn, question: str) -> int:
    """How many of ``question``'s lexemes are NOT in
    :data:`lexical_leg.UBIQUITOUS_SYLLABLES` — 0 means the fail-safe is the thing
    under test, not the weighting."""
    sql = (f"SELECT count(*) FILTER (WHERE ql <> ALL(%(ub)s::text[])) AS rare "
           f"FROM unnest({lexical_leg.QUERY_LEXEMES}) ql")
    with conn.cursor() as cur:
        cur.execute(sql, {"qtext": lexical_leg.fts_query_text(question),
                          "ub": list(lexical_leg.UBIQUITOUS_SYLLABLES)})
        return int(cur.fetchone()["rare"])


def _rule_admits(conn, chunk_id: int, question: str, *, rule: str,
                 scope_ids: list[int] | None = None) -> bool:
    """Does ``rule`` call ``chunk_id`` lexically supported for ``question``?

    Runs the SHIPPED probe statement (ACL filters included) against one id, which
    is the rule asked in isolation — no ranking, no ``top_k``, nothing to make the
    answer ambiguous.
    """
    params = hybrid._params(tenants=[T1], groups=[], roles=[], scope_ids=scope_ids,
                            collection_name=None, top_k=20)
    rows = hybrid._run_leg(
        conn, lexical_leg.probe_sql(hybrid._SELECT_COLS, hybrid._FILTERS, rule=rule),
        {**params, "qtext": lexical_leg.fts_query_text(question),
         "support_ids": [int(chunk_id)], "min_match": lexical_leg.MIN_SHOULD_MATCH})
    return bool(rows)


class TestBarCeiling:
    """R-3 (a): the bar is a share of the question, but never more than
    :data:`lexical_leg.MAX_SHOULD_MATCH` lexemes.

    Measured cause (spec E-7, real log 2026-10-16): 22 of 347 logged turns reached
    a bar ≥ 9 — 5 of them ended with an EMPTY lexical pool and 7 with fewer than 5
    passages, because a share-only bar grows with the question and no passage
    contains 16 distinct syllables of one paragraph.
    """

    def test_a_long_question_cannot_push_the_bar_past_the_ceiling(self, pg_conn):
        """RED when the ceiling goes: the same question asks for 16 lexemes."""
        lexemes, bar = _bar(pg_conn, BUG1_LONG)
        assert lexemes >= 25, "the fixture must be a genuinely long question"
        assert bar == lexical_leg.MAX_SHOULD_MATCH

        _, uncapped = _bar(pg_conn, BUG1_LONG, rule_cap=10**6, rule_ubiquitous=())
        assert uncapped > bar * 2, (
            f"pre-R-3 this question demanded {uncapped} lexemes; the ceiling is "
            f"what makes it reachable")

    def test_a_short_question_is_left_alone_by_the_ceiling(self, pg_conn):
        """The ceiling may only ever RELAX, and only for questions it binds on."""
        for question in ("nghỉ phép năm được mấy ngày?", BUG1_SHORT,
                         "log nghỉ phép ở đâu em ?"):
            _, bar = _bar(pg_conn, question)
            assert bar <= lexical_leg.MAX_SHOULD_MATCH
            _, uncapped = _bar(pg_conn, question, rule_cap=10**6)
            assert bar == uncapped, f"the ceiling must not bind on {question!r}"

    def test_the_bar_is_never_zero(self, pg_conn):
        """A floor of 1 — a bar of 0 would turn the rule into the bare OR match."""
        for question in ("quy định", "nghỉ phép", "lương"):
            _, bar = _bar(pg_conn, question)
            assert bar >= 1


class TestSyllableWeighting:
    """R-3 (b): ubiquitous syllables do not get a vote on the bar's size."""

    def test_a_ubiquitous_syllable_does_not_raise_the_bar(self, pg_conn):
        """"quy định" is in a third of all chunks, so prefixing it to a question
        must not make the answer harder to find. RED when the list empties."""
        _, plain = _bar(pg_conn, "nghỉ phép hằng năm")
        _, dressed = _bar(pg_conn, "quy định về nghỉ phép hằng năm")
        assert dressed == plain

        _, pre_r3 = _bar(pg_conn, "quy định về nghỉ phép hằng năm",
                         rule_cap=10**6, rule_ubiquitous=())
        assert pre_r3 > plain, (
            "pre-R-3 the two structure words raised the bar the real topic words "
            "had to clear")

    def test_a_question_of_only_ubiquitous_syllables_keeps_the_pre_r3_bar(self, pg_conn):
        """The fail-safe. Dropping every syllable would leave a denominator of 0;
        the rule falls back to counting them all instead."""
        for question in ("quy định công ty", "công ty chi trả"):
            all_lexemes, bar = _bar(pg_conn, question)
            assert _rare(pg_conn, question) == 0, (
                f"{question!r} must be ENTIRELY ubiquitous or this test proves "
                f"nothing about the fallback")
            _, pre_r3 = _bar(pg_conn, question, rule_cap=10**6, rule_ubiquitous=())
            assert bar == pre_r3, f"{question!r} must keep the old bar, not lose it"
            assert 1 <= bar <= all_lexemes

    def test_a_ubiquitous_syllable_is_still_searched_and_still_ranked(self):
        """It is subtracted from the BAR only — never from the query text, so it
        still matches and still feeds ``ts_rank_cd`` cover density."""
        for syllable in ("công", "nhân", "quy", "định", "cấp"):
            assert syllable in lexical_leg.fts_query_text(f"{syllable} nghỉ phép")
        # … and the tsquery half of the rule is built from the untouched question.
        assert lexical_leg.or_tsquery("qtext") in lexical_leg.SUPPORTED

    def test_the_syllable_list_is_data_that_cannot_become_sql(self):
        """The list is embedded as a literal, so its SHAPE is the safety property:
        module constants only, validated at import, never user input."""
        for syllable in lexical_leg.UBIQUITOUS_SYLLABLES:
            assert syllable.isascii() and syllable.isalnum()
            assert syllable == syllable.lower()
        assert len(set(lexical_leg.UBIQUITOUS_SYLLABLES)) == \
            len(lexical_leg.UBIQUITOUS_SYLLABLES), "no duplicates"
        for bad in ("x'; DROP TABLE kb_chunk; --", "a b", "", "Quy", "nghỉ"):
            with pytest.raises(ValueError):
                lexical_leg.supported_sql(ubiquitous=(bad,))

    def test_the_numerator_still_counts_every_matched_lexeme(self):
        """Vietnamese folds "nhân" and "nhận" onto one syllable, so withdrawing a
        ubiquitous match would withdraw support from the TD-0330 passage (2 topical
        matches against a bar of 3 — measured red). Pinned here as a statement
        shape: the match COUNT has no UBIQUITOUS filter, and what keeps that
        asymmetry safe is the separate floor, not a filter on the count.

        A SCOPE IDENTIFIER is the one thing the count does drop (TD-0415): it is
        not a fold collision but a term every candidate in the pool carries, so it
        cannot discriminate. The two exclusions are therefore asserted apart."""
        quantity, _, rest = lexical_leg.SUPPORTED.partition(">=")
        assert lexical_leg.MATCHED in quantity
        assert "<> ALL(ARRAY[" not in quantity, (
            "the ubiquitous list may appear in the bar and the floor only")
        assert "<> ALL(ARRAY[" in rest
        assert lexical_leg.topicality_floor_sql(scope_identifier=True) in \
            lexical_leg.SUPPORTED
        # … and the scope identifier IS subtracted from the count.
        assert lexical_leg.scope_identifier_sql() in quantity


class TestTopicalityFloor:
    """R-3 (b), the guard that makes (a)+(b) safe: a passage must match at least
    one TOPICAL lexeme, not just enough ubiquitous ones.

    Subtracting :data:`lexical_leg.UBIQUITOUS_SYLLABLES` from the bar's
    denominator alone left the bar payable in the very syllables it had just
    discounted — measured 2026-10-16 on the R-30 fixture below, where it turned an
    unanswerable question into an answered one.
    """

    #: Topical question ("mua sắm tài sản" — procurement), none of whose topical
    #: syllables the passage holds; ``quy``/``định``/``tài`` are ubiquitous.
    OFF_TOPIC_Q = "quy trình mua sắm tài sản cố định"
    #: A leave-policy passage whose only overlap with it is "Quy định".
    LEAVE_POLICY = (
        "Quy định QĐ-2026-700 nghỉ phép khối Vaccine. Điều 2. Nghỉ phép hằng năm: "
        "nhân viên khối Vaccine được nghỉ 14 ngày phép mỗi năm."
    )

    def test_only_ubiquitous_matches_are_not_support(self, pg_conn):
        """THE regression guard for
        ``test_kb_conversation.py::test_a_kept_scope_without_evidence_still_refuses``
        (R-30). RED when the floor is removed — which is exactly how the bug
        shipped: the quantity bar admits this passage on ``quy`` + ``dinh``."""
        _ingest_one(pg_conn, self.LEAVE_POLICY, title="Nghỉ phép khối Vaccine")
        chunk = int(_chunk_with(pg_conn, "khối Vaccine được nghỉ 14")["id"])

        assert not _rule_admits(pg_conn, chunk, self.OFF_TOPIC_Q,
                                rule=lexical_leg.SUPPORTED), (
            "a passage sharing only 'quy định' with a procurement question is "
            "support for Vietnamese, not for the question")

        no_floor = lexical_leg.supported_sql(topicality_floor=False)
        assert _rule_admits(pg_conn, chunk, self.OFF_TOPIC_Q, rule=no_floor), (
            "without the floor the relaxed bar admits it — if this stops being "
            "true the floor is no longer the thing preventing the silent-wrong")

    def test_one_topical_match_is_enough(self, pg_conn):
        """A floor, not a share: it must never re-raise the bar R-3 lowered.
        Asked of the two passages whose support was measured as load-bearing."""
        _ingest_one(pg_conn, PAY_ANSWER, title="Hỏi đáp lương")
        _ingest_one(pg_conn, TRAVEL_ANSWER, title="Quy định đi công tác trong nước")
        pay = int(_chunk_with(pg_conn, "ngày 15 hàng tháng")["id"])
        travel = int(_chunk_with(pg_conn, "Mức khoán công tác phí")["id"])

        for chunk, question in ((pay, "nhân viên bình thường thì nhận lương ngày nào?"),
                                (travel, BUG1_SHORT), (travel, BUG1_LONG)):
            assert _rule_admits(pg_conn, chunk, question,
                                rule=lexical_leg.SUPPORTED), question

    def test_an_all_ubiquitous_question_is_not_made_unanswerable(self, pg_conn):
        """The fail-safe branch: no topical lexeme to demand ⇒ the floor is
        vacuous, so such a question keeps exactly its pre-R-3 behaviour."""
        _ingest_one(pg_conn, self.LEAVE_POLICY, title="Nghỉ phép khối Vaccine")
        chunk = int(_chunk_with(pg_conn, "khối Vaccine được nghỉ 14")["id"])
        question = "quy định công ty"
        assert _rare(pg_conn, question) == 0, "the fixture must be all-ubiquitous"
        assert _rule_admits(pg_conn, chunk, question, rule=lexical_leg.SUPPORTED)
        assert _rule_admits(pg_conn, chunk, question,
                            rule=lexical_leg.supported_sql(topicality_floor=False))

    def test_the_pre_r3_rule_is_unaffected_by_the_floor(self, pg_conn):
        """With no syllable list every lexeme is topical and the bar of ≥ 1
        already implies the floor — so the red-when-removed pairs above compare
        the ceiling + weighting, never the floor."""
        _ingest_one(pg_conn, TRAVEL_ANSWER, title="Quy định đi công tác trong nước")
        chunk = int(_chunk_with(pg_conn, "Mức khoán công tác phí")["id"])
        bare = lexical_leg.supported_sql(max_should_match=10**6, ubiquitous=(),
                                         topicality_floor=False,
                                         scope_identifier=False)
        for question in (BUG1_SHORT, BUG1_LONG, self.OFF_TOPIC_Q):
            assert _rule_admits(pg_conn, chunk, question, rule=PRE_R3_RULE) == \
                _rule_admits(pg_conn, chunk, question, rule=bare), question


class TestBug1Pair:
    """R-3 end to end: the A/B pair of BUG-1 must come out the SAME way.

    The acceptance sentence of R-3 is "cặp A/B của BUG-1 cùng trả lời được", so
    both halves are asked of the real rule on real Postgres, and both are asked
    again of the pre-R-3 rule — which is where the long half must fail, or the fix
    is not what is carrying the pair.
    """

    def _corpus(self, conn) -> int:
        _ingest_one(conn, TRAVEL_ANSWER, title="Quy định đi công tác trong nước")
        for i, body in enumerate(TRAVEL_NOISE):
            _ingest_one(conn, body, title=f"Hướng dẫn nhân viên mới {i}")
        return int(_chunk_with(conn, "Mức khoán công tác phí")["id"])

    def test_long_question_keeps_support(self, pg_conn):
        """THE R-3 regression (spec red-when-removed row). RED when the ceiling and
        the weighting are removed: the long half of the pair loses the passage that
        answers it, while the short half keeps it either way."""
        answer_id = self._corpus(pg_conn)

        assert _rule_admits(pg_conn, answer_id, BUG1_SHORT,
                            rule=lexical_leg.SUPPORTED), "the short half must answer"
        assert _rule_admits(pg_conn, answer_id, BUG1_LONG,
                            rule=lexical_leg.SUPPORTED), (
            "the long half asks the SAME thing in a paragraph — writing more must "
            "not make the answer unreachable (BUG-1)")

        # … and without the fix it is unreachable, which is what makes it a fix.
        assert _rule_admits(pg_conn, answer_id, BUG1_SHORT, rule=PRE_R3_RULE), (
            "the short half was never broken; the fix must not be what carries it")
        assert not _rule_admits(pg_conn, answer_id, BUG1_LONG, rule=PRE_R3_RULE), (
            "pre-R-3 the long half demanded more lexemes than any passage holds")

    def test_the_long_question_gets_a_pool_instead_of_a_handful(self, pg_conn):
        """The same defect seen as the leg's output: a bar nobody can clear starves
        the pool, so the composer had almost nothing to answer from."""
        self._corpus(pg_conn)
        params = hybrid._params(tenants=[T1], groups=[], roles=[], scope_ids=None,
                                collection_name=None, top_k=20)
        shared = {**params, "qtext": lexical_leg.fts_query_text(BUG1_LONG),
                  "min_match": lexical_leg.MIN_SHOULD_MATCH, "exp_qtext": ""}
        now = hybrid._run_leg(
            pg_conn, lexical_leg.leg_sql(hybrid._SELECT_COLS, hybrid._FILTERS), shared)
        before = hybrid._run_leg(
            pg_conn,
            lexical_leg.leg_sql(hybrid._SELECT_COLS, hybrid._FILTERS, rule=PRE_R3_RULE),
            shared)
        assert len(now) > len(before)
        titles = {row["title"] for row in now}
        assert any("công tác" in t.lower() for t in titles)


class TestScopeIdentifier:
    """R-3 / TD-0415: a unit identifier cannot pay for lexical support.

    Inside a scope-filtered pool (``scope_ids`` — what ``kb_answer_stages`` passes
    whenever the scope is explicit/chosen/kept/account) the unit's own name is on
    EVERY candidate, so it discriminates nothing: the property
    :data:`lexical_leg.UBIQUITOUS_SYLLABLES` encodes, per turn from ``kb_scope``.
    Gate pack 2026-10-16: ``visibility_role_denied#0`` went ``abstained`` →
    ``answered`` off the Beta LEAVE policy, whose whole overlap with a PAYROLL
    question is ``khoi`` + ``beta`` + a generic ``ngay``.
    """

    QUESTION = "Khối Beta ngày chi trả lương hằng kỳ là ngày nào"
    #: Verbatim shape of the pack's two Beta documents (fixtures/kb_golden_synth).
    LEAVE = ("Quyết định số QD-BETA-01 của Khối Beta. Điều 3. Số ngày phép "
             "Nhân viên Khối Beta được nghỉ 15 ngày phép mỗi năm.")
    PAYROLL = ("Quyết định số QD-BETA-PAY-03 của Khối Beta. Điều 1. Kỳ chi trả "
               "Ngày chi trả lương hằng kỳ là ngày 05.")

    def _corpus(self, conn) -> tuple[int, int, int]:
        scope_id = _named_scope(conn, "beta", "FPTShop · Khối Beta", ["khối beta"])
        _ingest_one(conn, self.LEAVE, title="Chế độ phép năm Khối Beta",
                    scope_id=scope_id)
        _ingest_one(conn, self.PAYROLL, title="Lịch chi trả lương Khối Beta",
                    scope_id=scope_id)
        return (scope_id,
                int(_chunk_with(conn, "15 ngày phép mỗi năm")["id"]),
                int(_chunk_with(conn, "ngày 05")["id"]))

    def test_the_unit_name_alone_is_not_support(self, pg_conn):
        """THE TD-0415 regression. RED when the partition is removed — how it
        shipped: a bar of 3 paid by ``khoi`` + ``beta`` + ``ngay``, zero overlap
        with the subject (``chi trả lương``)."""
        scope, leave, _ = self._corpus(pg_conn)

        assert not _rule_admits(pg_conn, leave, self.QUESTION,
                                rule=lexical_leg.SUPPORTED, scope_ids=[scope]), (
            "a leave policy sharing only the unit name with a payroll question is "
            "support for 'which unit', not for the question")
        no_partition = lexical_leg.supported_sql(scope_identifier=False)
        assert _rule_admits(pg_conn, leave, self.QUESTION, rule=no_partition,
                            scope_ids=[scope]), (
            "without the partition the bar admits it — if this stops being true "
            "the partition no longer prevents the silent-wrong")

    def test_a_passage_that_does_answer_keeps_support(self, pg_conn):
        """The counter-cases that stop this becoming "unit-named turns refuse":
        the twin turn ``visibility_role_allowed`` (payroll document, 6 subject
        matches vs bar 2) and the pack's ``scope_named_*`` shape, where the unit
        IS named and the document DOES answer (5 vs 3)."""
        scope, leave, payroll = self._corpus(pg_conn)
        for chunk, question in (
                (payroll, self.QUESTION),
                (leave, "Khối Beta nghỉ phép mỗi năm được bao nhiêu ngày")):
            assert _rule_admits(pg_conn, chunk, question,
                                rule=lexical_leg.SUPPORTED,
                                scope_ids=[scope]), question

    def test_without_a_resolved_scope_the_rule_is_unchanged(self, pg_conn):
        """``scope_ids`` NULL ⇒ the pre-TD-0415 statement. Not a gap: unfiltered,
        the pool spans every unit, so the name does discriminate."""
        _, leave, _ = self._corpus(pg_conn)
        off = lexical_leg.supported_sql(scope_identifier=False)
        assert _rule_admits(pg_conn, leave, self.QUESTION, scope_ids=None,
                            rule=lexical_leg.SUPPORTED) == \
            _rule_admits(pg_conn, leave, self.QUESTION, rule=off, scope_ids=None)

    def test_the_partition_is_data_not_a_word_list(self, pg_conn):
        """It reads ``kb_scope`` rows; no unit, question or syllable literal is in
        the SQL, so a new tenant/unit needs no code change (rules.md §0)."""
        sql = lexical_leg.scope_identifier_sql()
        assert "kb_scope" in sql and "%(scope_ids)s" in sql
        for lit in ("beta", "khoi", "alpha", "ngay", "luong", "vaccine"):
            assert lit not in sql.lower()
        scope, _, _ = self._corpus(pg_conn)  # terms = the scope's own needles
        with pg_conn.cursor() as cur:
            cur.execute(f"SELECT {sql} AS terms", {"scope_ids": [scope]})
            assert {"khoi", "beta", "fptshop"} <= set(cur.fetchone()["terms"])


class TestProbeRespectsVisibility:
    def test_an_invisible_chunk_stays_invisible_to_the_probe(self, pg_conn):
        """Fail-closed (R-03 / D-6): the probe runs the SHARED filters, so a chunk
        with no audience row cannot be surfaced by asking about it directly."""
        _ingest_one(pg_conn, LEAVE_ANSWER, title="Nội bộ", audience=[])
        hidden = _chunk_with(pg_conn, "Nhân sự >> Nhân viên")
        params = hybrid._params(tenants=[T1], groups=[], roles=[], scope_ids=None,
                                collection_name=None, top_k=20)
        rows = hybrid._run_leg(pg_conn, hybrid._SUPPORT_SQL, {
            **params, "qtext": "tạo đơn nghỉ phép", "support_ids": [int(hidden["id"])],
            "min_match": lexical_leg.MIN_SHOULD_MATCH})
        assert rows == []

    def test_another_tenants_chunk_is_never_probed_into_view(self, pg_conn):
        """A SIBLING tenant's chunk, asked for with that sibling's REAL visible set.

        Since ADR-0067 the set holds the asker's tenant plus its active ancestors,
        so this also proves the parent relationship does not connect two
        subsidiaries: ``long_chau`` + ``frt`` still cannot see ``fptshop``.
        """
        _ingest_one(pg_conn, LEAVE_ANSWER, title="Q&A nghỉ phép")
        visible_chunk = _chunk_with(pg_conn, "Nhân sự >> Nhân viên")
        sibling_tenants = tenant_scope.visible_tenants(pg_conn, "long_chau")
        assert T1 not in sibling_tenants
        params = hybrid._params(tenants=sibling_tenants, groups=[], roles=[],
                                scope_ids=None, collection_name=None, top_k=20)
        rows = hybrid._run_leg(pg_conn, hybrid._SUPPORT_SQL, {
            **params, "qtext": "tạo đơn nghỉ phép",
            "support_ids": [int(visible_chunk["id"])],
            "min_match": lexical_leg.MIN_SHOULD_MATCH})
        assert rows == []
