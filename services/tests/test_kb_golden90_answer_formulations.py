"""Golden ≥90 — the turn's FORMULATIONS feed T2's pool, not just T1's FAQ gate.

T1 has always offered its gate BOTH wordings of a follow-up — the employee's own
and the rewrite — because "the rewrite is a model HYPOTHESIS, so letting it REPLACE
the question bets the turn on the model" (``kb_answer_router.find_faq_for_turn``).
T2 used only the rewrite: ``rewrite_phase`` overwrites ``turn.search_question`` and
retrieval never sees anything else.

Measured in the api pod on golden ``20261017-ci-restore-s200t`` — 4-gram coverage of
the expected answer by the ADMITTED pool, retrieved with the rewrite vs with both
formulations (the 14 turns that refused at T2 with ``composer_no_answer``):

====================  =========  ========
turn                  rewrite    both
====================  =========  ========
``g_multi_000405`` t2 0.00       **1.00**
``g_multi_000196`` t2 0.02       **1.00**
``g_multi_000844`` t1 0.02       **1.00**
``g_multi_000561`` t3 0.10       **0.76**
``g_multi_000160`` t3 0.32       **1.00**
====================  =========  ========

Five turns whose evidence the rewrite's pool simply did not contain. (The other
nine already carried the answer and are decided after this stage — see the
stage-1-L3 handoff; nothing here pretends to fix those.)

What is asserted below is that widening is *additive and order-preserving*, because
that is what makes it safe: the evidence gate reads ``hits[0]["score"]``, so the
primary query's best hit must stay first and keep its own measurements.

Red when the fix is reverted:

* drop the ``formulations_mod.widen`` call from ``kb_answer_stages.retrieve`` ⇒ the
  wiring tests see one search and no added passage;
* make :func:`kb_formulations.formulations` return only the rewrite ⇒ same;
* let :func:`kb_formulations.append_new` prepend or re-sort ⇒ the order tests fail.
"""
from __future__ import annotations

from types import SimpleNamespace

from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_formulations as formulations
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai.chat_turn_redaction import TurnRedaction
from services.runtime.ai.gateway import capture_spec_policy
from services.runtime.ai.kb_answer_frames import KbTurn
from services.tests.test_kb_faq_evidence import GROUPS, ROLES, TENANT, USER, _ingest

ASKED = "còn trợ cấp chuyển vùng thì sao"
REWRITTEN = "Nhân viên được nghỉ phép năm bao nhiêu ngày?"


def _hit(chunk_id: int, score: float, **extra) -> dict:
    row = {"chunk_id": chunk_id, "document_id": 1, "text": f"c{chunk_id}",
           "score": score, "fts_rank": 1, "vector_rank": None}
    row.update(extra)
    return row


# ══════════════════════════════════════════════════════════════════════════
# the merge is additive and order-preserving (pure)
# ══════════════════════════════════════════════════════════════════════════


def test_the_primary_pool_keeps_its_order_and_its_leader():
    primary = [_hit(1, 0.031), _hit(2, 0.028)]
    extra = [_hit(9, 0.099), _hit(8, 0.050)]
    merged = formulations.append_new(primary, extra)
    assert [h["chunk_id"] for h in merged] == [1, 2, 9, 8]
    # the gate reads hits[0] — a higher-scoring late arrival must NOT become it
    assert merged[0]["chunk_id"] == 1 and merged[0]["score"] == 0.031


def test_a_passage_both_formulations_found_keeps_the_primary_measurements():
    primary = [_hit(1, 0.031, fts_rank=4, vector_rank=2)]
    extra = [_hit(1, 0.9, fts_rank=1, vector_rank=1)]
    merged = formulations.append_new(primary, extra)
    assert len(merged) == 1
    assert merged[0]["score"] == 0.031
    assert (merged[0]["fts_rank"], merged[0]["vector_rank"]) == (4, 2)


def test_the_second_formulation_is_capped():
    primary = [_hit(1, 0.03)]
    extra = [_hit(n, 0.02) for n in range(10, 20)]
    merged = formulations.append_new(primary, extra)
    assert len(merged) == 1 + formulations.MAX_SECOND_FORMULATION_HITS
    assert formulations.MAX_SECOND_FORMULATION_HITS == 3


def test_widening_never_removes_a_passage():
    primary = [_hit(1, 0.03), _hit(2, 0.02)]
    for extra in ([], [_hit(1, 0.04)], [_hit(3, 0.01)]):
        merged = formulations.append_new(primary, extra)
        assert {h["chunk_id"] for h in primary} <= {h["chunk_id"] for h in merged}


def test_a_hit_without_a_chunk_id_is_ignored_rather_than_crashing():
    assert formulations.append_new([_hit(1, 0.03)], [{"score": 0.9}]) == [_hit(1, 0.03)]


# ══════════════════════════════════════════════════════════════════════════
# which wordings a turn has
# ══════════════════════════════════════════════════════════════════════════


def _turn(conn, *, asked: str, rewritten: str = "") -> KbTurn:
    cid = kbstore.create_conversation(conn, TENANT, USER, title="")
    turn = KbTurn(
        conn=conn, tenant_id=TENANT, user_sub=USER, conversation_id=cid,
        question=asked, clean_question=asked, groups=list(GROUPS),
        roles=list(ROLES), turn_id="kbt_g90_f", locale="vi",
        red=TurnRedaction(capture_spec_policy(), TENANT), started=0.0)
    if rewritten:
        turn.standalone_question = rewritten
        turn.search_question = rewritten
    return turn


def test_a_turn_with_no_rewrite_has_exactly_one_wording(pg_conn):
    turn = _turn(pg_conn, asked=ASKED)
    assert formulations.formulations(turn) == (turn.search_question,)


def test_a_rewritten_turn_carries_both_resolved_first(pg_conn):
    turn = _turn(pg_conn, asked=ASKED, rewritten=REWRITTEN)
    found = formulations.formulations(turn)
    assert found == (REWRITTEN, formulations.asked_question(turn))
    assert found[1] != found[0]


def test_the_employees_wording_is_normalised_the_way_t1_normalises_it(pg_conn):
    """Chat shorthand expanded, nothing else — one expression of "their wording",
    shared with the T1 FAQ lookup, so the two tiers cannot disagree."""
    from services.runtime.ai.kb_query_norm import normalize_query

    turn = _turn(pg_conn, asked="nghỉ phép dc bn ngày", rewritten=REWRITTEN)
    assert formulations.asked_question(turn) == normalize_query("nghỉ phép dc bn ngày")


# ══════════════════════════════════════════════════════════════════════════
# the wiring: the cascade stage searches every wording
# ══════════════════════════════════════════════════════════════════════════


def test_the_cascade_searches_both_wordings_of_a_rewritten_turn(pg_conn, monkeypatch):
    _ingest(pg_conn, TENANT)
    turn = _turn(pg_conn, asked=ASKED, rewritten=REWRITTEN)
    seen: list[str] = []
    real = formulations._search

    def spy(turn_, requested, question, *, top_n):
        seen.append(question)
        return real(turn_, requested, question, top_n=top_n)

    monkeypatch.setattr(formulations, "_search", spy)

    hits = stages.retrieve(turn, SimpleNamespace(scope=None), top_n=5)

    # the primary call stays in the cascade stage (R-7's seam), the widening call
    # is the one this module makes
    assert seen == [formulations.asked_question(turn)]
    assert hits, "the seeded document is retrievable"


def test_a_turn_with_no_rewrite_pays_for_no_second_search(pg_conn, monkeypatch):
    """The common path must stay free — no extra query, no extra embedding."""
    _ingest(pg_conn, TENANT)
    turn = _turn(pg_conn, asked=REWRITTEN)          # self-contained: no rewrite
    seen: list[str] = []
    monkeypatch.setattr(formulations, "_search",
                        lambda *a, **kw: seen.append(a[2]) or [])

    stages.retrieve(turn, SimpleNamespace(scope=None), top_n=5)

    assert seen == [], "a turn whose wording was not replaced must not search twice"
