"""Stage A — label-balanced scoring, family caps, and the SQL that feeds it (R-6, R-7).

Pure tests drive :func:`stage_a.score_labels` / :func:`stage_a.shortlist` on numbers;
the PG tests drive :func:`stage_a.fetch_stats` on a real ``intent_example`` table and
pin that RBAC stays INSIDE the statement (a label the caller may not use never gets a
score — same invariant as ``router._INTENT_SQL``).
"""
from __future__ import annotations

import math
import random

import pytest

from services.runtime.intent import events, stage_a
from services.runtime.intent.schema_ddl import apply_to
from services.runtime.intent.stage_a import LabelStats, Scored

TENANT = "fptshop"
OWNER = "finance.lead"


def _stats(label, sims, centroid, n=None):
    return LabelStats(label, tuple(sorted(sims, reverse=True)[: stage_a.TOP_M]), centroid,
                      n if n is not None else len(sims))


# ── pure: the balanced score ──────────────────────────────────────────────────

def test_the_balanced_score_is_the_documented_mix():
    assert stage_a.balanced_score((0.9, 0.8, 0.7), 0.6) == pytest.approx(
        stage_a.W_MEAN * 0.8 + stage_a.W_CENTROID * 0.6)


def test_one_lucky_neighbour_cannot_carry_a_label():
    """RED when the score is the raw max again: a label whose ONE example is closest
    loses to a label whose top-m and centroid are consistently close."""
    lucky = _stats("kb:default", [0.95, 0.70, 0.69], 0.70, n=1980)
    steady = _stats("workflow:wf_a", [0.92, 0.91, 0.90], 0.91, n=11)
    ranked = stage_a.score_labels([lucky, steady])
    assert ranked[0].label == "workflow:wf_a"
    assert ranked[0].best < lucky.top_sims[0]   # the raw max would have picked KB


def test_scores_are_ordered_deterministically():
    a = _stats("kb:b", [0.8], 0.8)
    b = _stats("kb:a", [0.8], 0.8)
    assert [c.label for c in stage_a.score_labels([a, b])] == ["kb:a", "kb:b"]


def test_families_come_from_the_label_prefix():
    assert [stage_a.family_of(x) for x in (
        "kb:hr", "smalltalk", "out_of_scope", "workflow:w", "skill:report",
        "action:tbl_lookup", "status", "status:w", "teach", "brain")] == [
        "question", "question", "question", "task", "task", "task", "status", "status",
        "teach", "teach"]
    with pytest.raises(ValueError):
        stage_a.family_of("clarify")


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (
        math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def _label_stats(label, query, vectors):
    sims = [_cos(query, v) for v in vectors]
    centroid = [sum(col) / len(vectors) for col in zip(*vectors)]
    return _stats(label, sims, _cos(query, centroid), len(vectors))


def test_a_bigger_corpus_moves_the_balanced_score_less_than_the_max():
    """R-7 at the scoring layer: growing a DIFFUSE label (KB) from 20 to 2 000 random
    examples raises its raw max by far more than its balanced score — the size
    sensitivity RC-3 measured is damped (the request-mood rule removes the rest,
    ``test_intent_router_decide``; the real-embedder invariance is in
    ``test_intent_router_golden``)."""
    rng = random.Random(7)
    dim = 48
    common = [1.0] + [0.0] * (dim - 1)

    def diffuse():
        return [c + rng.gauss(0, 0.6) for c in common]

    query = [c + rng.gauss(0, 0.6) for c in common]
    small = [diffuse() for _ in range(20)]
    big = small + [diffuse() for _ in range(1980)]
    s_small, s_big = (_label_stats("kb:default", query, v) for v in (small, big))
    grow_max = s_big.top_sims[0] - s_small.top_sims[0]
    grow_bal = (stage_a.balanced_score(s_big.top_sims, s_big.centroid_sim)
                - stage_a.balanced_score(s_small.top_sims, s_small.centroid_sim))
    assert grow_max > 0
    assert grow_bal < grow_max


# ── pure: the shortlist ──────────────────────────────────────────────────────

def _sc(label, score):
    return Scored(label, score, stage_a.family_of(label), score, score)


def test_one_family_cannot_fill_the_shortlist():
    """RED without the per-family cap: eight KB scopes would push every workflow out."""
    scored = [_sc(f"kb:s{i}", 0.99 - i * 0.001) for i in range(8)] + [
        _sc("workflow:wf_a", 0.80), _sc("teach", 0.70)]
    short = stage_a.shortlist(sorted(scored, key=lambda c: -c.score))
    fams = [c.family for c in short]
    assert fams.count("question") == stage_a.PER_FAMILY_CAP
    assert "workflow:wf_a" in {c.label for c in short}


def test_the_kb_fallback_is_always_offered():
    scored = [_sc(f"workflow:wf_{i}", 0.9 - i * 0.01) for i in range(3)] + [
        _sc(f"status:wf_{i}", 0.85 - i * 0.01) for i in range(3)] + [
        _sc("teach", 0.8), _sc("kb:hr", 0.6), _sc("kb:default", 0.5)]
    short = stage_a.shortlist(scored, k=4)
    assert "kb:default" in {c.label for c in short}
    assert len(short) == 4


def test_the_shortlist_never_exceeds_the_decision_alphabet():
    from services.runtime.intent.decision import SYMBOLS

    scored = [_sc(f"workflow:wf_{i}", 0.9 - i * 0.01) for i in range(20)]
    assert stage_a.SHORTLIST_K + 1 <= len(SYMBOLS)   # +1 = the "none" line
    assert len(stage_a.shortlist(scored, per_family=20)) == stage_a.SHORTLIST_K


# ── PG: the statement ────────────────────────────────────────────────────────

@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


def _vec(*head):
    from services.api.config_flags import get_embedding_dim

    return list(head) + [0.0] * (get_embedding_dim() - len(head))


def _seed(conn, label, vector, *, text, owner=None, tenant=TENANT):
    events.upsert_example(conn, tenant_id=tenant, label=label, text=text,
                          embedding=vector, origin="seed", owner_sub=owner)


def test_rbac_is_inside_the_statement(intent_db):
    """RED when ``label = ANY(...)`` / the owner predicate leave ``_STATS_SQL``."""
    _seed(intent_db, "workflow:wf_secret", _vec(1.0), text="bí mật")
    _seed(intent_db, "workflow:wf_mine", _vec(1.0), text="của tôi", owner="someone.else")
    _seed(intent_db, "workflow:wf_other_tenant", _vec(1.0), text="x", tenant="other")
    _seed(intent_db, "kb:default", _vec(0.5, 0.5), text="câu hỏi")
    stats = stage_a.fetch_stats(intent_db, tenant_id=TENANT, query_vector=_vec(1.0),
                                labels=["kb:default", "workflow:wf_mine",
                                        "workflow:wf_other_tenant"], owner_sub=OWNER)
    assert [s.label for s in stats] == ["kb:default"]


def test_top_m_and_the_centroid_come_back_per_label(intent_db):
    for i, head in enumerate(((1.0, 0.0), (0.9, 0.1), (0.8, 0.2), (0.0, 1.0))):
        _seed(intent_db, "kb:default", _vec(*head), text=f"q{i}")
    _seed(intent_db, "workflow:wf_a", _vec(1.0, 0.05), text="chạy a")
    stats = {s.label: s for s in stage_a.fetch_stats(
        intent_db, tenant_id=TENANT, query_vector=_vec(1.0), owner_sub=OWNER,
        labels=["kb:default", "workflow:wf_a"])}
    kb = stats["kb:default"]
    assert kb.n == 4 and len(kb.top_sims) == stage_a.TOP_M
    assert kb.top_sims == tuple(sorted(kb.top_sims, reverse=True))
    assert kb.top_sims[0] == pytest.approx(1.0, abs=1e-6)
    # centroid of the four = (2.7, 1.3)/4 ⇒ cos to the query axis
    assert kb.centroid_sim == pytest.approx(2.7 / math.hypot(2.7, 1.3), abs=1e-4)
    assert stats["workflow:wf_a"].n == 1


def test_no_allowed_labels_means_no_query(intent_db):
    class _Boom:
        def cursor(self):
            raise AssertionError("must not query")

    assert stage_a.fetch_stats(_Boom(), tenant_id=TENANT, query_vector=[0.0],
                               labels=[], owner_sub=OWNER) == ()
