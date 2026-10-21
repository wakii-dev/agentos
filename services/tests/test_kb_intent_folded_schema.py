"""R-15 / T-6: the T0 intent kNN compares ONE surface, and scores a label by the MEAN
of its nearest examples (spec ``docs/specs/kb-harness-wave-3.html``).

Closes **TD-0468** (a policy question typed without diacritics — *"muc ho tro xang xe
luan chuyen la bao nhieu"* — ended at ``T0_smalltalk``) and **TD-0475** (there was no
embedding of folded example text, so an unaccented question could not be compared
in-distribution at all).

Three things are pinned here, each at the tier that caused the failure:

1. **The folded surface is the DB's own** — ``kb_intent_example.text_folded`` is
   GENERATED and must equal :func:`services.runtime.ai.kb_scope.fold` character for
   character, so the SQL side and the Python side cannot drift apart silently.
2. **The router scores like with like** — an unaccented question is scored against
   ``embedding_folded``; the SAME question on the accented column ranks a smalltalk
   example above the policy example that IS the same sentence, which is exactly the
   measured failure. Both halves are asserted, so reverting the lane choice turns the
   suite red instead of quietly costing a tier.
3. **A label's score is the mean of its ``INTENT_TOP_K`` nearest, not its best** — a
   majority class with 200 examples no longer wins on one lucky outlier. The expected
   mean is computed from the fixture geometry, so the test also pins ``k`` itself: at
   ``k=5`` the number would be 0.26, at ``k=3`` it is 0.3667.

The geometry is exact (vectors built at a chosen cosine from the real query vector),
so the suite needs no GPU and cannot drift with the embedding model.
"""
from __future__ import annotations

import json
import math

import pytest

from services.runtime.ai import kb_answer_router as router
from services.runtime.ai.kb_scope import fold
from services.runtime.knowledge import intent_seed
from services.runtime.knowledge.ingest import _embed_batch
from services.runtime.migrations import kb_intent_folded as migration

TENANT = "long_chau"

#: The real failing questions of TD-0468 / TD-0475, accented twin first. Used as
#: fixture TEXT (the examples), and their folded form as the question typed by the
#: employee — the pair is the point, not either string on its own.
XANG_XE = "mức hỗ trợ xăng xe luân chuyển là bao nhiêu"
CONG_TAC = "tôi muốn được hỗ trợ xác nhận thời gian công tác tại công ty"


# ── 1. the folded surface is the DB's own ────────────────────────────────────


@pytest.mark.parametrize("text", [
    XANG_XE, CONG_TAC,
    "  Tôi   muốn   xin nghỉ phép  ",            # collapse + trim
    "ĐƠN xin nghỉ phép nộp cho ai duyệt",        # upper + Đ (no combining mark)
    "Quy định QĐ-2026-015",                      # punctuation kept
    "xin chào",
])
def test_db_fold_matches_python_fold(pg_conn, text):
    """The GENERATED ``text_folded`` mirrors ``kb_scope.fold`` byte-for-byte, so the
    folded VECTOR is always the vector of what the router folds a question into."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example (tenant_id, intent, text, origin) "
            "VALUES (%s, 'policy_question', %s, 'seed') RETURNING text_folded",
            (TENANT, text))
        db_folded = cur.fetchone()["text_folded"]
    pg_conn.commit()
    assert db_folded == fold(text)


def test_the_fold_expression_is_the_one_kb_entity_uses():
    """ONE folding rule in SQL: the same expression ``kb_entity.name_folded`` carries.
    A copy that drifts is a silently depressed similarity, never an error."""
    from services.runtime.migrations import kb_entity_layer

    entity_ddl = "\n".join(kb_entity_layer._entity_ddl())
    assert migration._FOLD_SQL.replace("text", "canonical_name") in entity_ddl


def test_both_columns_and_the_partial_hnsw_index_exist(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'kb_intent_example' "
            "  AND column_name IN ('text_folded', 'embedding_folded')")
        cols = {r["column_name"] for r in cur.fetchall()}
        cur.execute("SELECT indexdef FROM pg_indexes "
                    "WHERE indexname = 'idx_kb_intent_embedding_folded'")
        index = cur.fetchone()
    assert cols == {"text_folded", "embedding_folded"}
    assert index is not None, "the folded lane's ANN probe has no index to serve it"
    definition = index["indexdef"]
    assert "USING hnsw" in definition and "vector_cosine_ops" in definition
    # PARTIAL on the router's own predicate — pgvector 0.8.2 (verified via Context7,
    # 2026-10-19) indexes only the rows the folded lane can score.
    assert "WHERE (embedding_folded IS NOT NULL)" in definition


def test_applying_the_migration_twice_changes_nothing(pg_conn):
    """``migrations.apply`` runs on every ``Store()`` construction."""
    assert migration.schema_complete(pg_conn) is True
    migration.apply_postgres(pg_conn)
    migration.apply_postgres(pg_conn)
    assert migration.schema_complete(pg_conn) is True


# ── 2. the router scores like with like ──────────────────────────────────────


def _vec(text: str) -> list[float]:
    return _embed_batch([text], kind="query")[0]


def _put(conn, intent: str, text: str, *, accented: list[float],
         folded: list[float]) -> None:
    """One example row with BOTH vectors set explicitly (exact geometry)."""
    lit = router._vector_literal
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding, embedding_folded) "
            "VALUES (%s, %s, %s, 'seed', %s::vector, %s::vector)",
            (TENANT, intent, text, lit(accented), lit(folded)))
    conn.commit()


@pytest.mark.parametrize("accented", [XANG_XE, CONG_TAC])
def test_an_unaccented_question_lands_on_the_same_intent_as_its_accented_twin(
        pg_conn, accented):
    """TD-0468/TD-0475, the pg lane. The example is accented policy text; the employee
    types the same sentence without diacritics. Both must reach ``policy_question``
    through the kNN (``path='knn'``), not through the default fall-through."""
    unaccented = fold(accented)
    assert unaccented != accented, "the pair must really differ in surface"
    _put(pg_conn, router.INTENT_POLICY, accented,
         accented=_vec(accented), folded=_vec(unaccented))
    # A smalltalk row whose ACCENTED vector sits exactly on the unaccented question —
    # the measured accident of TD-0468 (an unaccented policy request scoring smalltalk
    # 0.880), reproduced rather than hoped for.
    _put(pg_conn, router.INTENT_SMALLTALK, "chào bạn nhé",
         accented=_vec(unaccented), folded=_vec("chao ban nhe"))

    accented_decision = router.route_intent(
        pg_conn, TENANT, _vec(accented), question=accented)
    folded_decision = router.route_intent(
        pg_conn, TENANT, _vec(unaccented), question=unaccented)

    assert accented_decision.intent == folded_decision.intent == router.INTENT_POLICY
    assert accented_decision.path == folded_decision.path == "knn"
    assert folded_decision.score == pytest.approx(1.0, abs=1e-4)


@pytest.mark.parametrize("accented", [XANG_XE, CONG_TAC])
def test_the_accented_column_ranks_the_wrong_label_for_that_same_question(
        pg_conn, accented):
    """Why the lane choice is the fix and not a nicety: on ``embedding`` the SAME
    unaccented question ranks the smalltalk example ABOVE the policy example that is
    literally the same sentence, and the policy score lands under ``TAU_INTENT`` —
    the T0 tier is lost (today's withhold rule only stops it from being *answered* as
    smalltalk). Revert the lane choice and this is what the router would see."""
    unaccented = fold(accented)
    _put(pg_conn, router.INTENT_POLICY, accented,
         accented=_vec(accented), folded=_vec(unaccented))
    _put(pg_conn, router.INTENT_SMALLTALK, "chào bạn nhé",
         accented=_vec(unaccented), folded=_vec("chao ban nhe"))

    with pg_conn.cursor() as cur:
        cur.execute(router._INTENT_SQL, {
            "tenant": TENANT, "qvec": router._vector_literal(_vec(unaccented)),
            "intents": list(router.INTENTS)})
        cross_surface = {r["intent"]: float(r["sim"]) for r in cur.fetchall()}
        cur.execute(router._INTENT_SQL_FOLDED, {
            "tenant": TENANT, "qvec": router._vector_literal(_vec(unaccented)),
            "intents": list(router.INTENTS)})
        same_surface = {r["intent"]: float(r["sim"]) for r in cur.fetchall()}

    assert cross_surface[router.INTENT_SMALLTALK] > cross_surface[router.INTENT_POLICY]
    assert cross_surface[router.INTENT_POLICY] < router.TAU_INTENT
    # Same question, one surface on both sides: the ranking is right and the score is
    # a real one.
    assert same_surface[router.INTENT_POLICY] > same_surface[router.INTENT_SMALLTALK]
    assert same_surface[router.INTENT_POLICY] >= router.TAU_INTENT_FOLDED


def test_the_seed_writes_both_vectors_and_backfills_a_row_that_predates_them(pg_conn):
    """``intent_seed`` is the writer; the folded column must not depend on a one-off
    script. A row inserted before R-15 (no ``embedding_folded``) is back-filled by the
    next ingest, and the pass is still idempotent afterwards."""
    with pg_conn.cursor() as cur:  # a pre-R-15 row: accented vector only
        cur.execute(
            "INSERT INTO kb_intent_example (tenant_id, intent, text, origin, embedding) "
            "VALUES (%s, 'policy_question', %s, 'seed', %s::vector)",
            (TENANT, XANG_XE, router._vector_literal(_vec(XANG_XE))))
    pg_conn.commit()
    examples = {"policy_question": (XANG_XE, CONG_TAC)}

    written = intent_seed.ensure_intent_seed(pg_conn, TENANT, examples)
    pg_conn.commit()
    assert written == 2, "one insert + one folded back-fill"

    rows = pg_conn.execute(
        "SELECT text, text_folded, embedding::text AS v, "
        "       embedding_folded::text AS vf FROM kb_intent_example "
        "WHERE tenant_id = %s ORDER BY text", (TENANT,)).fetchall()
    assert len(rows) == 2
    for row in rows:
        assert row["vf"] is not None, "a row without the folded vector is invisible"
        assert row["text_folded"] == fold(row["text"])
        fresh = _vec(row["text_folded"])
        from services.runtime.knowledge import reembed
        assert reembed._cos(json.loads(row["vf"]), fresh) > 0.9999
    # Nothing left to do ⇒ the derive activity's re-run is free.
    assert intent_seed.ensure_intent_seed(pg_conn, TENANT, examples) == 0


def test_the_folded_bars_are_a_separate_knob_defaulted_to_the_accented_ones():
    """No bake-off has measured the folded lane's similarity DISTRIBUTION (spec OQ-19
    defers calibration to the next wave), so the honest default is the accented value
    — but it is its OWN constant, so calibrating it later cannot move the accented
    lane. Reading that bar is all ``folded=True`` changes."""
    assert router.TAU_INTENT_FOLDED == router.TAU_INTENT
    assert router.TAU_SHORT_CIRCUIT_FOLDED == router.TAU_SHORT_CIRCUIT
    assert router.decide_intent({"faq": router.TAU_INTENT_FOLDED - 0.01},
                                folded=True).path == "default"
    assert router.decide_intent({"faq": router.TAU_INTENT_FOLDED},
                                folded=True).path == "knn"


# ── 3. a label's score is the MEAN of its INTENT_TOP_K nearest ───────────────


def _at_cosine(base: list[float], cos: float) -> list[float]:
    """A unit vector at exactly ``cos`` from the unit vector ``base``."""
    companion = [1.0] + [0.0] * (len(base) - 1)
    dot = sum(a * b for a, b in zip(companion, base))
    ortho = [a - dot * b for a, b in zip(companion, base)]
    norm = math.sqrt(sum(v * v for v in ortho))
    ortho = [v / norm for v in ortho]
    sin = math.sqrt(max(0.0, 1.0 - cos * cos))
    return [cos * a + sin * b for a, b in zip(base, ortho)]


def test_top_k_mean_picks_the_consistent_label_over_a_lucky_outlier(pg_conn):
    """The imbalance TD-0475 names: ``policy_question`` grows with the corpus (1575 /
    2536 rows measured 2026-10-12) while a hand-written label keeps 3. Under MAX the
    big class wins on its single luckiest row; under the mean of its 3 nearest it
    does not. Both rules are computed here, so reverting to MAX is red."""
    question = "chế độ công tác phí áp dụng thế nào"
    qvec = _vec(question)
    lit = router._vector_literal
    outlier, far, steady = (_at_cosine(qvec, 0.90), _at_cosine(qvec, 0.10),
                            _at_cosine(qvec, 0.86))
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding, embedding_folded) "
            "VALUES (%s, 'policy_question', 'outlier', 'generated', "
            "        %s::vector, %s::vector)", (TENANT, lit(outlier), lit(outlier)))
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding, embedding_folded) "
            "SELECT %s, 'policy_question', 'policy ' || g, 'generated', "
            "       %s::vector, %s::vector FROM generate_series(1, 199) g",
            (TENANT, lit(far), lit(far)))
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding, embedding_folded) "
            "SELECT %s, 'faq', 'faq ' || g, 'seed', %s::vector, %s::vector "
            "  FROM generate_series(1, 3) g", (TENANT, lit(steady), lit(steady)))
    pg_conn.commit()

    decision = router.route_intent(pg_conn, TENANT, qvec, question=question)

    # The OLD rule, measured on the very same rows: max per intent → the big class.
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT intent, max(1 - (embedding <=> %(qvec)s::vector)) AS sim "
            "FROM kb_intent_example WHERE tenant_id = %(tenant)s GROUP BY intent",
            {"tenant": TENANT, "qvec": lit(qvec)})
        by_max = {r["intent"]: float(r["sim"]) for r in cur.fetchall()}
    assert by_max[router.INTENT_POLICY] > by_max[router.INTENT_FAQ], \
        "fixture must reproduce the imbalance: MAX favours the 200-example label"

    assert decision.intent == router.INTENT_FAQ
    assert decision.path == "knn"
    assert decision.score == pytest.approx(0.86, abs=1e-3)


def test_the_lateral_probe_is_bounded_by_intent_top_k(pg_conn):
    """``INTENT_TOP_K`` is the ``LIMIT`` of the probe, not a comment: the score of the
    200-example label is the mean of its 3 nearest (0.90 + 0.10 + 0.10)/3 = 0.3667.
    At ``k=5`` it would be 0.26, at ``k=1`` 0.90 — so this pins k in the SQL."""
    assert router.INTENT_TOP_K == 3
    question = "quy trình thanh toán công tác phí"
    qvec = _vec(question)
    lit = router._vector_literal
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding) "
            "VALUES (%s, 'policy_question', 'outlier', 'generated', %s::vector)",
            (TENANT, lit(_at_cosine(qvec, 0.90))))
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding) "
            "SELECT %s, 'policy_question', 'policy ' || g, 'generated', %s::vector "
            "  FROM generate_series(1, 199) g", (TENANT, lit(_at_cosine(qvec, 0.10))))
    pg_conn.commit()

    with pg_conn.cursor() as cur:
        cur.execute(router._INTENT_SQL, {
            "tenant": TENANT, "qvec": lit(qvec), "intents": list(router.INTENTS)})
        scored = {r["intent"]: float(r["sim"]) for r in cur.fetchall()}
    expected = (0.90 + 0.10 + 0.10) / 3
    assert scored[router.INTENT_POLICY] == pytest.approx(expected, abs=1e-3)
    assert set(scored) == {router.INTENT_POLICY}, \
        "a label with no example is absent, not scored 0 — the probe is per label"


def test_a_degenerate_stored_vector_cannot_poison_its_whole_label(pg_conn):
    """An all-zero vector makes pgvector's cosine distance NaN. With a MEAN that would
    propagate over the label — and a missing ``policy_question`` is what makes the
    short-circuit margin fail unsafe. It is filtered, not propagated.

    The filter must be ``sim <> 'NaN'``: Postgres defines NaN as EQUAL to itself, so
    the usual IEEE ``sim = sim`` idiom filters nothing (verified on PG 16.4 — this
    test caught exactly that). NaN sorts last, so only a label with fewer than
    ``INTENT_TOP_K`` scorable rows picks it up, which is every minority label.
    """
    question = "nghỉ phép năm được bao nhiêu ngày"
    qvec = _vec(question)
    lit = router._vector_literal
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example "
            "       (tenant_id, intent, text, origin, embedding) "
            "VALUES (%s, 'policy_question', 'good', 'seed', %s::vector), "
            "       (%s, 'policy_question', 'degenerate', 'seed', %s::vector)",
            (TENANT, lit(_at_cosine(qvec, 0.90)), TENANT, lit([0.0] * len(qvec))))
        # The premise: NaN really is what a zero vector produces here.
        cur.execute("SELECT (1 - (%s::vector <=> %s::vector)) <> 'NaN'::float8 AS ok, "
                    "       (1 - (%s::vector <=> %s::vector)) = 'NaN'::float8 AS pg_eq",
                    (lit([0.0] * len(qvec)), lit(qvec),
                     lit([0.0] * len(qvec)), lit(qvec)))
        premise = cur.fetchone()
    pg_conn.commit()
    assert premise["ok"] is False and premise["pg_eq"] is True

    with pg_conn.cursor() as cur:
        cur.execute(router._INTENT_SQL, {
            "tenant": TENANT, "qvec": lit(qvec), "intents": list(router.INTENTS)})
        scored = {r["intent"]: r["sim"] for r in cur.fetchall()}
    assert router.INTENT_POLICY in scored, "the label must still be scored"
    assert float(scored[router.INTENT_POLICY]) == pytest.approx(0.90, abs=1e-3)
    # … and the router reads it as a real score, not a NaN that slips past TAU.
    decision = router.route_intent(pg_conn, TENANT, qvec, question=question)
    assert decision.intent == router.INTENT_POLICY and decision.path == "knn"
