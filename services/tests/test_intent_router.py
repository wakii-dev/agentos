"""T0 router: RBAC inside the SQL, per-label scoring, and the pure decision.

The first test is the one that matters most: a label the caller may not use is
seeded with the EXACT query text (cosine ≈ 1.0) and must still never appear in
the candidates. Delete the ``label = ANY(...)`` / ``owner_sub`` predicate from
``router._INTENT_SQL`` and it goes red — which is the point (SDD 3.10 test (a)).
"""
from __future__ import annotations

import pytest

from services.runtime.intent import config as intent_config
from services.runtime.intent import events, router
from services.runtime.intent.schema_ddl import apply_to

TENANT = "fptshop"
OWNER = "finance.lead"
OTHER = "someone.else"


@pytest.fixture
def intent_db(pg_conn):
    """The gateway tables on a real PostgreSQL (the migration is IR-1)."""
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


def _vec(seed: float, dim: int) -> list[float]:
    """A deterministic unit-ish vector; ``seed`` steers the direction."""
    return [seed] + [0.0] * (dim - 1)


def _seed(conn, label, text, *, sim_axis=1.0, owner=None, origin="seed"):
    from services.api.config_flags import get_embedding_dim

    return events.upsert_example(
        conn, tenant_id=TENANT, label=label, text=text,
        embedding=_vec(sim_axis, get_embedding_dim()), origin=origin,
        owner_sub=owner)


# ── RBAC before similarity ───────────────────────────────────────────────────

def test_a_label_outside_the_allowed_set_never_scores(intent_db):
    """RED when the RBAC predicate leaves the SQL."""
    from services.api.config_flags import get_embedding_dim

    _seed(intent_db, "workflow:wf_secret", "đối soát mbbank hôm nay")
    _seed(intent_db, "kb:finance", "quy định đối soát")
    query = _vec(1.0, get_embedding_dim())

    top = router.knn(intent_db, tenant_id=TENANT, query_vector=query,
                     labels=["kb:finance"], owner_sub=OWNER, top_k=5)

    assert [c.label for c in top] == ["kb:finance"]
    assert all(c.label != "workflow:wf_secret" for c in top)


def test_another_users_personal_example_never_scores(intent_db):
    """RED when ``owner_sub IS NULL OR owner_sub = %s`` is dropped."""
    from services.api.config_flags import get_embedding_dim

    _seed(intent_db, "workflow:wf_a", "chạy việc này", owner=OTHER,
          origin="confirmed")
    top = router.knn(intent_db, tenant_id=TENANT,
                     query_vector=_vec(1.0, get_embedding_dim()),
                     labels=["workflow:wf_a"], owner_sub=OWNER, top_k=5)
    assert top == ()


def test_my_own_personal_example_does_score(intent_db):
    from services.api.config_flags import get_embedding_dim

    _seed(intent_db, "workflow:wf_a", "chạy việc này", owner=OWNER,
          origin="confirmed")
    top = router.knn(intent_db, tenant_id=TENANT,
                     query_vector=_vec(1.0, get_embedding_dim()),
                     labels=["workflow:wf_a"], owner_sub=OWNER, top_k=5)
    assert [c.label for c in top] == ["workflow:wf_a"]
    assert top[0].origin == "confirmed"


def test_another_tenants_rows_never_score(intent_db):
    from services.api.config_flags import get_embedding_dim

    events.upsert_example(intent_db, tenant_id="long_chau", label="kb:finance",
                          text="x", embedding=_vec(1.0, get_embedding_dim()))
    top = router.knn(intent_db, tenant_id=TENANT,
                     query_vector=_vec(1.0, get_embedding_dim()),
                     labels=["kb:finance"], owner_sub=OWNER, top_k=5)
    assert top == ()


def test_no_allowed_labels_means_no_candidates_and_no_query(intent_db):
    """A principal with nothing to run is a state, not an error."""
    assert router.knn(intent_db, tenant_id=TENANT, query_vector=[0.0],
                      labels=[], owner_sub=OWNER, top_k=5) == ()


# ── One score per label, not a global top-k ──────────────────────────────────

def test_every_allowed_label_is_scored_even_when_one_label_dominates(intent_db):
    """The corpus is imbalanced by construction; a global LIMIT would starve the
    minority labels of a score (the v2 bug this inherits the fix for)."""
    from services.api.config_flags import get_embedding_dim

    for index in range(8):
        _seed(intent_db, "kb:finance", f"câu kb số {index}", sim_axis=0.9)
    _seed(intent_db, "workflow:wf_a", "đối soát", sim_axis=0.5)

    top = router.knn(intent_db, tenant_id=TENANT,
                     query_vector=_vec(1.0, get_embedding_dim()),
                     labels=["kb:finance", "workflow:wf_a"], owner_sub=OWNER,
                     top_k=5)
    assert sorted(c.label for c in top) == ["kb:finance", "workflow:wf_a"]


def test_candidates_are_ordered_deterministically(intent_db):
    from services.api.config_flags import get_embedding_dim

    _seed(intent_db, "kb:b", "x", sim_axis=0.8)
    _seed(intent_db, "kb:a", "y", sim_axis=0.8)
    top = router.knn(intent_db, tenant_id=TENANT,
                     query_vector=_vec(1.0, get_embedding_dim()),
                     labels=["kb:a", "kb:b"], owner_sub=OWNER, top_k=5)
    assert [c.label for c in top] == ["kb:a", "kb:b"]  # tie → label asc


# ── The pure decision ────────────────────────────────────────────────────────

S = intent_config.IntentSettings()


def _c(label, sim):
    return router.Candidate(label=label, sim=sim)


def test_confident_and_separated_routes():
    decision = router.decide([_c("workflow:wf_a", 0.95), _c("kb:finance", 0.70)], S)
    assert (decision.decision, decision.label) == ("route", "workflow:wf_a")


def test_below_tau_route_falls_back_to_the_kb_cascade():
    decision = router.decide([_c("workflow:wf_a", 0.50)], S)
    assert decision.decision == "fallback"
    assert decision.label == "kb:default"
    assert decision.reason == "below_tau_route"


def test_a_tight_margin_escalates_to_the_decision_tier():
    decision = router.decide([_c("workflow:wf_a", 0.90), _c("kb:hr", 0.89)], S)
    assert decision.decision == "t1"
    assert decision.reason == "ambiguous"


def test_an_end_turn_label_needs_the_higher_bar():
    """``smalltalk`` ends the turn with a canned reply, so a weak hit must not
    refuse an answerable question."""
    decision = router.decide([_c("smalltalk", 0.85), _c("kb:hr", 0.60)], S)
    assert decision.decision == "fallback"
    assert decision.reason == "short_circuit_guard"

    confident = router.decide([_c("smalltalk", 0.95), _c("kb:hr", 0.60)], S)
    assert confident.decision == "route"


def test_an_informational_turn_on_an_effectful_label_escalates():
    """"log nghỉ phép ở đâu" vs "log nghỉ phép giúp em" share every content word;
    the mood is what differs, and it is deterministic."""
    decision = router.decide([_c("workflow:wf_leave", 0.95), _c("kb:hr", 0.60)],
                             S, question="log nghỉ phép ở đâu em")
    assert decision.decision == "t1"
    assert decision.reason == "mood_conflict"


def test_a_request_on_an_effectful_label_routes():
    decision = router.decide([_c("workflow:wf_leave", 0.95), _c("kb:hr", 0.60)],
                             S, question="log giúp em đơn nghỉ phép thứ ba")
    assert decision.decision == "route"


def test_a_progress_question_on_a_run_twin_routes_to_the_status_twin():
    """RED when ``decide`` loses ``_mood_label``: "xong chưa" sits between a workflow
    and its status twin (inside the margin) and the decision tier picked the RUN
    (intent golden over the ingress, 2026-10-20 — a false run on a question)."""
    top = [_c("workflow:wf_tax", 0.93), _c("status:wf_tax", 0.925)]
    decision = router.decide(top, S, question="doi soat thue xong chua")
    assert (decision.decision, decision.label, decision.reason) == (
        "route", "status:wf_tax", "mood_resolved")
    bare = router.decide([_c("status", 0.93), _c("kb:default", 0.70)], S,
                         question="việc em nhờ chạy tới đâu rồi")
    assert bare.label == "status"


def test_a_request_to_teach_routes_to_teach_even_near_a_workflow():
    """RED when a teach request is left to the decision tier, which read
    "dạy em quy trình …" as "teach me how" (KB) 6/11 times."""
    top = [_c("workflow:wf_recon", 0.92), _c("status:wf_recon", 0.915),
           _c("kb:default", 0.90)]
    decision = router.decide(top, S, question="dạy em quy trình đối soát công nợ nhé")
    assert (decision.decision, decision.label) == ("route", "teach")


def test_mood_never_turns_a_question_into_a_run_or_a_teach():
    """The mood rule only produces read-only labels, and a real question is not a
    teach request."""
    top = [_c("workflow:wf_recon", 0.95), _c("kb:default", 0.70)]
    asked = router.decide(top, S, question="quy trình đối soát thuế làm thế nào")
    assert asked.reason == "mood_conflict"
    status_noun = router.decide(top, S, question="tiến độ mấy việc tự động hôm nay sao rồi")
    assert status_noun.label == "status:wf_recon"


def test_what_questions_read_as_questions_wherever_the_object_sits():
    from services.runtime.ai.kb_answer_router import asks_for_information

    assert asks_for_information("đối soát sao kê gồm những bước gì")
    assert asks_for_information("cần quyền gì trên cổng hoá đơn")
    assert not asks_for_information("chạy đối soát giúp em nhé")


def test_no_candidate_falls_back():
    decision = router.decide([], S)
    assert (decision.decision, decision.label) == ("fallback", "kb:default")


# ── Thresholds come from Settings, every turn ────────────────────────────────

def test_thresholds_are_read_per_turn_not_cached(monkeypatch):
    """RED if a module-level cache creeps in: a Settings change must take effect
    on the NEXT turn (SDD 3.10 test (f))."""
    store: dict[str, str] = {}
    monkeypatch.setattr(intent_config, "_readers",
                        lambda: (_float_reader(store), _int_reader(store),
                                 lambda key, tenant: store.get(key)))

    assert intent_config.load(TENANT).tau_route == intent_config.DEFAULT_TAU_ROUTE
    store[intent_config.KEY_TAU_ROUTE] = "0.5"
    assert intent_config.load(TENANT).tau_route == 0.5


def test_top_k_is_clamped_to_the_symbol_alphabet(monkeypatch):
    store = {intent_config.KEY_TOP_K: "99"}
    monkeypatch.setattr(intent_config, "_readers",
                        lambda: (_float_reader(store), _int_reader(store),
                                 lambda key, tenant: store.get(key)))
    assert intent_config.load(TENANT).top_k == intent_config.MAX_TOP_K


def test_a_malformed_setting_falls_through_to_the_default(monkeypatch):
    store = {intent_config.KEY_TAU_ROUTE: "không phải số"}
    monkeypatch.setattr(intent_config, "_readers",
                        lambda: (_float_reader(store), _int_reader(store),
                                 lambda key, tenant: store.get(key)))
    assert intent_config.load(TENANT).tau_route == intent_config.DEFAULT_TAU_ROUTE


def test_learn_from_confirmed_reads_boolean_literals(monkeypatch):
    store = {intent_config.KEY_LEARN_FROM_CONFIRMED: "false"}
    monkeypatch.setattr(intent_config, "_readers",
                        lambda: (_float_reader(store), _int_reader(store),
                                 lambda key, tenant: store.get(key)))
    assert intent_config.load(TENANT).learn_from_confirmed is False


def _float_reader(store):
    def read(key, tenant, default):
        raw = store.get(key)
        if raw is None:
            return default
        try:
            return float(raw)
        except ValueError:
            return default
    return read


def _int_reader(store):
    def read(key, tenant, default):
        raw = store.get(key)
        if raw is None:
            return default
        try:
            return int(raw)
        except ValueError:
            return default
    return read


def test_the_done_yet_frame_reads_as_a_progress_question():
    from services.runtime.intent.mood import asks_status

    assert asks_status("bảng tổng hợp đã gửi nhân sự chưa em")
    assert not asks_status("đối soát hoá đơn cho cửa hàng giúp em")
