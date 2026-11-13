"""R-8 (spec ``kb-learning-loop`` T-6) — retrieval fixes from the 2026-10-29 RCA.

One group per fix, each test RED when its fix is reverted:

* **lexical length normalisation** (group B "lexical magnet") — cover density per
  character, floored at 100: a long chunk that repeats the question's syllables no
  longer heads the lexical leg (``lexical_rank``);
* **unaccented question, vector leg** — the question re-spelt from the lexical leg's
  own candidates and the two vector searches unioned (``query_reaccent``);
* **lead-in kept with its list/table** (``structure.chunk_section_text`` +
  ``chunk_pack._span_bodies``);
* **follow-up gate over the admitted set** (group H, ``kb_followup_topic.on_topic``).

All passages are invented; nothing is copied from the RCA evidence.
"""
from __future__ import annotations

from services.runtime.ai import kb_evidence_admit as admit
from services.runtime.ai import kb_followup_topic as followup
from services.runtime.knowledge import hybrid, lexical_leg, lexical_rank, query_reaccent
from services.runtime.knowledge._hybrid_sql import _FILTERS, _SELECT_COLS
from services.runtime.knowledge.chunk_pack import pack_bodies
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.retrieve import KnowledgeRetriever
from services.runtime.knowledge.structure import (
    chunk_section_text,
    lead_in_line,
    split_sections,
)

T1 = "fptshop"

# ── 1 · lexical length normalisation ────────────────────────────────────────

ANSWER = "Hồ sơ đăng ký người phụ thuộc được nộp tại bộ phận tiền lương."
#: A flowchart-shaped chunk that repeats the generic syllables of the question.
MAGNET = " ".join(
    f"Bước {i}: nhân viên nộp hồ sơ đăng ký cho bộ phận tiếp nhận, bộ phận trả hồ sơ "
    f"đăng ký, nhân viên nộp lại hồ sơ cho bộ phận phê duyệt người phụ trách."
    for i in range(1, 9))
QUESTION = "nộp hồ sơ đăng ký người phụ thuộc ở bộ phận nào"


def _ingest(conn, title: str, body: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id", (T1, None, "FRT·all"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    KnowledgeIngestor(conn, T1).ingest_document(
        collection_name="policy", markdown=f"# {title}\n\n{body}\n", title=title,
        scope_ids=[scope_id], audience=[{"kind": "all"}])


def _lexical_order(conn) -> list[str]:
    hits = KnowledgeRetriever(conn, T1).search(QUESTION, groups=[], roles=[], top_n=10)
    ranked = sorted((h for h in hits if h.get("fts_rank") is not None),
                    key=lambda h: h["fts_rank"])
    return ["answer" if "tiền lương" in h["text"] else "magnet" for h in ranked]


def test_the_rank_is_density_floored_at_the_measured_length():
    assert lexical_rank.LENGTH_FLOOR_CHARS == 100
    floored = "GREATEST(100, char_length(c.text))"
    assert floored in lexical_leg.leg_sql(_SELECT_COLS, _FILTERS)
    assert floored in lexical_leg.probe_sql(_SELECT_COLS, _FILTERS)
    assert lexical_rank.normalised_rank_sql("q", floor=0) == "ts_rank_cd(c.tsv, q)"


def test_a_repetitive_long_chunk_no_longer_heads_the_lexical_leg(pg_conn, monkeypatch):
    """RED on revert: with the raw rank (no length term) the magnet is lexical rank 1."""
    _ingest(pg_conn, "Đăng ký người phụ thuộc", ANSWER)
    _ingest(pg_conn, "Lưu đồ tiếp nhận hồ sơ", MAGNET)

    assert _lexical_order(pg_conn)[0] == "answer"

    monkeypatch.setattr(hybrid, "_FTS_SQL", lexical_leg.leg_sql(
        _SELECT_COLS, _FILTERS, floor=0))
    assert _lexical_order(pg_conn)[0] == "magnet"  # the pre-R-8 defect, reproduced


# ── 2 · unaccented question → re-spelt vector search, unioned ───────────────

def test_restore_uses_the_corpus_spelling_bigram_first():
    passages = ["Nhân viên nhận lương vào ngày 10.", "nhân viên nhân viên nhân sự"]
    assert query_reaccent.restore("nhan vien nhan luong", passages) == \
        "nhân viên nhận lương"
    assert query_reaccent.restore("Nghỉ phép năm", passages) == "Nghỉ phép năm"
    assert query_reaccent.restore("zzz qqq", passages) == "zzz qqq"
    assert query_reaccent.restore("nhan luong", []) == "nhan luong"


def test_merge_keeps_every_candidate_and_the_best_similarity():
    first = [{"chunk_id": 1, "leg_score": 0.4}, {"chunk_id": 2, "leg_score": 0.3}]
    second = [{"chunk_id": 3, "leg_score": 0.9}, {"chunk_id": 2, "leg_score": 0.5}]
    merged = query_reaccent.merge_vector_rows(first, second, top_k=3)
    assert [(r["chunk_id"], r["leg_score"]) for r in merged] == [
        (3, 0.9), (2, 0.5), (1, 0.4)]
    assert query_reaccent.merge_vector_rows(first, [], top_k=1) == first


def test_an_unaccented_question_searches_the_vector_leg_twice(monkeypatch):
    """RED on revert: without the second search the restored spelling never reaches
    the embedder and the vector leg stays the as-typed one."""
    embedded: list[str] = []
    monkeypatch.setattr(hybrid, "_run_leg", lambda conn, sql, params: [
        {"chunk_id": 9, "leg_score": 0.95}])
    fts = [{"chunk_id": 5, "section_path": "", "text": "Chưa nhận được hợp đồng thử việc"}]
    rows = hybrid._reaccented_vector_rows(
        object(), params={"top_k": 20}, query_text="chua nhan duoc hop dong",
        embed=lambda text: embedded.append(text) or [0.0],
        vector_rows=[{"chunk_id": 1, "leg_score": 0.2}], fts_rows=fts)
    assert embedded == ["chưa nhận được hợp đồng"]
    assert [r["chunk_id"] for r in rows] == [9, 1]

    embedded.clear()
    same = [{"chunk_id": 1, "leg_score": 0.2}]
    for question, embed in (("chưa nhận hợp đồng", lambda t: [0.0]),  # accented
                            ("chua nhan duoc hop dong", None)):       # no embedder
        assert hybrid._reaccented_vector_rows(
            object(), params={"top_k": 20}, query_text=question, embed=embed,
            vector_rows=same, fts_rows=fts) is same


# ── 3 · a lead-in stays with its list / table ───────────────────────────────

LEAD = "Khi dùng mạng xã hội, cán bộ quản lý cần tuân thủ:"


def test_lead_in_line_is_the_last_line_ending_with_a_colon():
    assert lead_in_line(f"Điều 2. Trách nhiệm\n{LEAD}\n") == LEAD
    assert lead_in_line("Điều 2. Trách nhiệm") == ""


def test_a_lead_in_never_ends_a_chunk_and_reopens_every_list_chunk():
    """RED on revert: the lead-in closes chunk 1 and the list chunks lack it."""
    items = "\n\n".join(f"- mục {i}: " + "nội dung chi tiết " * 30 for i in range(4))
    pieces = chunk_section_text("Đoạn mở đầu. " + "văn bản " * 120 + f"\n\n{LEAD}\n\n{items}")
    assert not any(p.rstrip().endswith(":") for p in pieces)
    list_chunks = [p for p in pieces if "- mục" in p]
    assert len(list_chunks) >= 2 and all(p.startswith(LEAD) for p in list_chunks)


def test_a_lead_in_before_a_table_travels_with_the_table():
    table = "\n".join(f"| {i} | " + "ô " * 30 + "|" for i in range(20))
    pieces = chunk_section_text("Mở đầu " + "chữ " * 260 + f"\n\nMức áp dụng như sau:\n{table}")
    assert [p.startswith("Mức áp dụng như sau:") for p in pieces if "|" in p] == [True]


def test_an_article_lead_in_heads_every_clause_chunk():
    """RED on revert: the article head becomes a chunk of its own (topic, no
    content) and the clause chunks never say what they are about."""
    clauses = "\n".join(f"{i}. Không thực hiện việc số {i}, " + "chi tiết " * 45
                        for i in range(1, 5))
    bodies = [body for body, _ in pack_bodies(split_sections(
        f"Điều 2. Trách nhiệm\n{LEAD}\n{clauses}"))]
    assert len(bodies) == 4
    assert all(LEAD in body for body in bodies)
    assert not any(body.rstrip().endswith(":") for body in bodies)


# ── 4 · the follow-up gate judges the admitted set ──────────────────────────

def _hit(document_id: int, chunk_id: int, score: float, text: str) -> dict:
    return {"chunk_id": chunk_id, "document_id": document_id, "score": score,
            "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8, "text": text,
            "section_path": "Điều 1", "section_id": chunk_id, "title": ""}


NOISE = _hit(70, 701, 0.033, "Bảng các giai đoạn mở cửa hàng mới và bộ phận phụ trách.")
NOTICE = _hit(71, 711, 0.030, "Nhân viên nghỉ việc phải báo trước 30 ngày làm việc.")


def test_a_self_contained_question_answered_lower_in_the_pool_is_kept():
    """RED on revert (top-1 gate): the noise chunk heads the pool, the answer is
    second, and the question was refused as an off-topic follow-up."""
    question = "nghỉ việc phải báo trước bao lâu"
    kept = followup.on_topic([NOISE, NOTICE], question, followup.Anchor(frozenset({99})))
    assert kept[0] is NOTICE and NOISE in kept  # reordered, nothing dropped
    assert followup.pool_confirms_topic([NOISE, NOTICE], question) is True


def test_the_gate_still_refuses_what_nothing_confirms():
    assert followup.on_topic([NOISE, NOTICE], "còn cái kia") == []
    assert followup.on_topic([NOISE], "nghỉ việc phải báo trước bao lâu") == []


def test_words_that_fit_several_documents_none_leading_are_refused():
    """The #16 hazard under the wider gate: a qualifier both look-alikes mention."""
    a = _hit(80, 801, 0.020, "Không áp dụng cho nhân viên khối văn phòng.")
    b = _hit(81, 811, 0.019, "Áp dụng cho nhân viên khối văn phòng và cửa hàng.")
    assert followup.on_topic([NOISE, a, b], "nhân viên khối văn phòng thì sao") == []


def test_the_threads_own_document_wins_when_it_confirms():
    a = _hit(80, 801, 0.020, "Không áp dụng cho nhân viên khối văn phòng.")
    b = _hit(81, 811, 0.031, "Áp dụng cho nhân viên khối văn phòng và cửa hàng.")
    kept = followup.on_topic([b, a], "nhân viên khối văn phòng thì sao",
                             followup.Anchor(frozenset({80})))
    assert {h["document_id"] for h in kept} == {80}


def test_admission_answers_from_the_confirming_passage_first():
    class _Turn:
        turn_id = "kbt_r8"
        search_question = "nghỉ việc phải báo trước bao lâu"
        clean_question = search_question
        standalone_question = ""
        _kb_history_rows = [
            {"role": "user", "content": "phép năm được bao nhiêu ngày", "verdict": None,
             "citations": None, "standalone_question": None},
            {"role": "assistant", "verdict": "answered", "content": "…",
             "citations": [{"document_id": 99}], "standalone_question": ""},
            {"role": "user", "content": search_question, "verdict": None,
             "citations": None, "standalone_question": None}]

    got = admit.candidates(_Turn(), [NOISE, NOTICE])
    assert got.reason is None and got.hits and got.hits[0]["chunk_id"] == 711
