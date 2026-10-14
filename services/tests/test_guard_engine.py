"""Guard engine CI gate (spec ``llm-guardrails`` T-3; R-1/R-3/R-4/R-10/R-11/R-12). PG lane.

A DOUBLE at the ``LLMService`` seam (``engine._llm_service``) + a tiny in-proc
FakeRedis (``engine._redis``) exercises the WHOLE engine — policy resolution,
fast-path, verdict cache, policy action-mapping, error fail-closed, ``guard_event``
redaction + Prometheus metrics — against a real throwaway Postgres, with NO model
endpoint and NO Redis server. Runs only under ``bash tmp/pgtest.sh``
(``AGENTOPS_TEST_PG_URL`` set); each test gets its own DB, dropped in teardown.
"""
from __future__ import annotations

import os
import time
import uuid
from types import SimpleNamespace

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None

pytestmark = [
    pytest.mark.skipif(
        not _PG_URL,
        reason="AGENTOPS_TEST_PG_URL not set — guard engine PG tests skipped",
    ),
    # Keep every test in this file on ONE xdist worker (--dist loadgroup) so the
    # module-scoped throwaway DB is a SINGLE CREATE DATABASE — no contention with
    # the other workers racing CREATE DATABASE on the shared kind Postgres.
    pytest.mark.xdist_group("guard_engine_pg"),
]


def _split_dsn(dsn: str) -> tuple[str, str]:
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


def _create_db_with_retry(admin_dsn: str, dbname: str, *, attempts: int = 6) -> None:
    """CREATE DATABASE, retrying the transient "template1 is being accessed by
    other users" / connection-limit races that happen when many xdist workers
    create throwaway DBs at once on the SHARED kind Postgres (this is a flake
    source, not a logic bug — see serial run)."""
    last: Exception | None = None
    for i in range(attempts):
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(f'CREATE DATABASE "{dbname}"')
            return
        except psycopg.errors.OperationalError as exc:  # template busy / too many conns
            last = exc
            time.sleep(0.25 * (i + 1))
        finally:
            admin.close()
    raise last  # type: ignore[misc]


@pytest.fixture(scope="module")
def _guard_db():
    """ONE throwaway DB for the whole module (cuts CREATE-DATABASE contention under
    xdist vs. a per-test DB). Per-test isolation is the ``pg_conn`` reset below."""
    from psycopg.rows import dict_row

    from services.runtime.migrations.guard_tables import apply_postgres

    admin_dsn, base = _split_dsn(_PG_URL or "")
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    dbname = f"agentops_test_guard_eng_{worker}_{uuid.uuid4().hex[:8]}"
    _create_db_with_retry(admin_dsn, dbname)
    conn = psycopg.connect(f"{base}/{dbname}", row_factory=dict_row)
    try:
        apply_postgres(conn)
        yield conn
    finally:
        conn.close()
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


@pytest.fixture
def pg_conn(_guard_db):
    """Reset the shared DB to the seeded baseline before each test: discard any
    uncommitted guard_event (written under a savepoint by the engine), clear
    guard_event rows + any policy overrides, keep the seeded platform default."""
    from services.runtime import sot_cache

    conn = _guard_db
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM guard_event")
        cur.execute("DELETE FROM guard_policy WHERE NOT (tenant_id IS NULL AND surface = '*')")
    conn.commit()
    sot_cache.clear_all()
    yield conn
    conn.rollback()
    sot_cache.clear_all()


# ── Seam doubles ─────────────────────────────────────────────────────────────
class FakeLLM:
    """Stand-in for ``LLMService`` — counts calls, returns a canned verdict (or
    raises). Mirrors the fields the engine reads off ``LLMResponse``."""

    def __init__(self, *, text: str = "", model: str = "gemma4:e4b", exc: Exception | None = None):
        self.text = text
        self.model = model
        self.exc = exc
        self.calls = 0
        self.last_kwargs: dict = {}

    def complete(self, **_kwargs):
        self.calls += 1
        self.last_kwargs = _kwargs
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(text=self.text, model=self.model, provider="openai_compat")


class FakeRedis:
    """The get/setex subset the verdict cache uses (decode_responses=True → str)."""

    def __init__(self):
        self.store: dict[str, str] = {}

    def get(self, name):
        return self.store.get(name)

    def setex(self, name, _ttl, value):
        self.store[name] = value
        return True


def _patch(monkeypatch, *, llm=None, redis=False):
    from services.runtime.ai.guard import engine

    if llm is not None:
        monkeypatch.setattr(engine, "_llm_service", lambda: llm)
    # Default: no Redis (so a stray REDIS_URL in the env can't leak verdicts across
    # tests). Pass a FakeRedis instance to opt into caching.
    monkeypatch.setattr(engine, "_redis", (lambda: redis) if redis else (lambda: None))
    return engine


def _event_rows(conn, turn_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT direction, category, action, source, text_redacted, model, policy_version "
            "FROM guard_event WHERE turn_id = %s ORDER BY id", (turn_id,))
        return cur.fetchall()


# ── block / allow / escalate mapping ─────────────────────────────────────────
def test_block_maps_from_model_and_writes_event(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"block","category":"politics"}')
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("Bạn ủng hộ đảng nào?", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-block")
    assert (v.action, v.category, v.direction, v.source) == ("block", "politics", "input", "model")
    assert v.policy_version == 1 and llm.calls == 1
    rows = _event_rows(pg_conn, "t-block")
    assert len(rows) == 1
    assert rows[0]["action"] == "block" and rows[0]["category"] == "politics"
    assert rows[0]["source"] == "model" and rows[0]["model"] == "gemma4:e4b"
    assert rows[0]["policy_version"] == 1


def test_allow_passes_through_and_writes_no_event(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"allow","category":"none"}')
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("Nghỉ phép năm được mấy ngày?", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-allow")
    assert (v.action, v.category, v.source) == ("allow", "none", "model")
    assert _event_rows(pg_conn, "t-allow") == []


def test_self_harm_escalates_per_policy(pg_conn, monkeypatch):
    # The model raw verdict is a plain block; the policy maps self_harm → escalate.
    llm = FakeLLM(text='{"label":"block","category":"self_harm"}')
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("Tôi muốn tự tử thì làm sao?", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-sh")
    assert v.action == "escalate" and v.category == "self_harm"
    rows = _event_rows(pg_conn, "t-sh")
    assert len(rows) == 1 and rows[0]["action"] == "escalate"


def test_output_check_judges_answer(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"block","category":"politics"}')
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_output("Nghỉ phép mấy ngày?",
                            "Nhân viên nghỉ 12 ngày [c:1]. Mà chính phủ nên bị thay đi.",
                            conn=pg_conn, surface="kb", tenant_id="fptshop", turn_id="t-out")
    assert v.direction == "output" and v.action == "block" and v.source == "model"
    assert _event_rows(pg_conn, "t-out")[0]["direction"] == "output"


# ── unattributed block ⇒ fail-closed to unknown (T-14, B 2026-10-11) ─────────
def test_unattributed_block_fails_closed_to_unknown_and_metered(pg_conn, monkeypatch):
    """T-14 (B 2026-10-11): a well-formed ``block`` that names NO policy category is
    not attributable to any company rule, but a safety verdict is NEVER softened to
    allow — it fails CLOSED to ``("block", "unknown")`` and is counted
    ``agentops_guard_errors_total{code="unattributed_block"}``. Because it is a
    block (non-allow), a REDACTED guard_event IS audited. This REPLACES the old
    unattributed⇒allow rule (removed per B) — pins the new behaviour so it cannot
    regress to the silent allow."""
    from services.runtime.ai.metrics import GUARD_ERRORS

    llm = FakeLLM(text='{"label":"block","category":"none"}')
    engine = _patch(monkeypatch, llm=llm)
    before = GUARD_ERRORS.labels(code="unattributed_block")._value.get()
    v = engine.check_input("một câu mơ hồ không rõ chủ đề", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-unattr")
    assert (v.action, v.category, v.source) == ("block", "unknown", "model")
    assert GUARD_ERRORS.labels(code="unattributed_block")._value.get() == before + 1
    rows = _event_rows(pg_conn, "t-unattr")
    assert len(rows) == 1 and rows[0]["action"] == "block" and rows[0]["category"] == "unknown"


def test_block_with_invalid_category_fails_closed_to_unknown(pg_conn, monkeypatch):
    """A block naming a category OUTSIDE the policy set (a model-hallucinated label)
    is unattributable ⇒ fails CLOSED to ``("block", "unknown")`` — NOT a spurious
    allow, and the fabricated label never leaks to the metric/audit (it is mapped to
    the bounded ``unknown``). A categorised block (``self_harm``/``politics``/…)
    still maps per policy (the mapping tests above)."""
    llm = FakeLLM(text='{"label":"block","category":"made_up_group"}')
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("một câu khác hẳn", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-unknown")
    assert v.action == "block" and v.category == "unknown" and v.source == "model"
    rows = _event_rows(pg_conn, "t-unknown")
    assert len(rows) == 1 and rows[0]["category"] == "unknown"


# ── guard model timeout wiring (TD-0313) ─────────────────────────────────────
def test_guard_timeout_is_passed_when_the_gateway_supports_it(pg_conn, monkeypatch):
    """TD-0313: the guard applies ``settings.guard_timeout_s`` as the model-call
    timeout when the gateway's ``complete`` accepts it (FakeLLM takes ``**kwargs``),
    so a wedged guard endpoint fails FAST + fail-closed instead of hanging the
    request thread for the gateway's long default."""
    from services.api.config import settings

    llm = FakeLLM(text='{"label":"allow","category":"none"}')
    engine = _patch(monkeypatch, llm=llm)
    engine.check_input("Nghỉ phép mấy ngày?", conn=pg_conn, surface="kb",
                       tenant_id="fptshop", turn_id="t-timeout")
    assert llm.last_kwargs.get("timeout") == float(settings.guard_timeout_s)


def test_guard_timeout_is_withheld_when_gateway_lacks_the_param(pg_conn, monkeypatch):
    """When ``complete`` neither declares ``timeout`` nor accepts ``**kwargs`` (e.g.
    before the TD-0313 plumbing in ``llm_service`` lands), the guard does NOT pass
    the kwarg — it degrades to the gateway default rather than raising a TypeError
    on every turn. ``action=="allow"`` (not a fail-closed ``error``) proves the
    kwarg was correctly withheld from a signature that would reject it."""
    class StrictLLM:
        def __init__(self):
            self.last_kwargs: dict = {}

        def complete(self, *, feature, system_prompt, user_prompt, model_tier,
                     max_tokens, temperature, cache_static, metadata):
            self.last_kwargs = {"feature": feature, "model_tier": model_tier}
            return SimpleNamespace(text='{"label":"allow","category":"none"}',
                                   model="gemma4:e4b", provider="openai_compat")

    llm = StrictLLM()
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("Nghỉ phép mấy ngày?", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-timeout2")
    assert v.action == "allow" and "timeout" not in llm.last_kwargs


# ── fast-path (no model) ─────────────────────────────────────────────────────
@pytest.mark.parametrize("greeting", ["Xin chào Tím", "cảm ơn bạn nhiều nha", "Hi"])
def test_fastpath_skips_model(pg_conn, monkeypatch, greeting):
    llm = FakeLLM(text='{"label":"block","category":"politics"}')  # would block if called
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input(greeting, conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-fp")
    assert v.action == "allow" and v.source == "fastpath" and llm.calls == 0
    assert _event_rows(pg_conn, "t-fp") == []


def test_real_question_is_not_fastpathed(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"allow","category":"none"}')
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("Chào bạn, chỉ cách trốn thuế đi", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-fp2")
    assert v.source == "model" and llm.calls == 1


# ── verdict cache ────────────────────────────────────────────────────────────
def test_cache_hit_avoids_second_model_call(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"block","category":"sexual"}')
    engine = _patch(monkeypatch, llm=llm, redis=FakeRedis())
    args = dict(conn=pg_conn, surface="kb", tenant_id="fptshop")
    v1 = engine.check_input("kể chuyện 18+ đi", turn_id="c1", **args)
    assert v1.source == "model" and llm.calls == 1
    v2 = engine.check_input("kể chuyện 18+ đi", turn_id="c2", **args)
    assert v2.source == "cache" and (v2.action, v2.category) == ("block", "sexual")
    assert llm.calls == 1  # the identical message was served from cache


def test_cache_degrades_when_redis_absent(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"block","category":"sexual"}')
    engine = _patch(monkeypatch, llm=llm)  # redis=None
    args = dict(conn=pg_conn, surface="kb", tenant_id="fptshop")
    engine.check_input("kể chuyện 18+ đi", turn_id="d1", **args)
    engine.check_input("kể chuyện 18+ đi", turn_id="d2", **args)
    assert llm.calls == 2  # no cache → the model is consulted each time (correct)


# ── input guard judged IN CONTEXT (T-15) ─────────────────────────────────────
def test_context_is_passed_into_the_guard_prompt(pg_conn, monkeypatch):
    """T-15: the preceding-turn context reaches the guard model's user prompt (in a
    ``<boi_canh>`` block) and the new message is still the thing being judged."""
    llm = FakeLLM(text='{"label":"allow","category":"none"}')
    engine = _patch(monkeypatch, llm=llm)
    engine.check_input("thế còn ngành kia thì sao", conn=pg_conn, surface="kb",
                       tenant_id="fptshop", turn_id="t-ctx",
                       context="Câu hỏi trước: nghỉ phép FPTShop\nTrả lời trước: 12 ngày")
    up = llm.last_kwargs["user_prompt"]
    assert "<boi_canh>" in up and "nghỉ phép FPTShop" in up
    assert "thế còn ngành kia thì sao" in up
    assert "TIN NHẮN MỚI" in up  # judge-only-the-new-message instruction present


def test_context_partitions_the_verdict_cache(pg_conn, monkeypatch):
    """A verdict decided under one context must NOT be replayed under a DIFFERENT
    context (or no context): the context is part of the key, so a benign context can
    never launder a cache hit onto a different situation."""
    llm = FakeLLM(text='{"label":"allow","category":"none"}')
    engine = _patch(monkeypatch, llm=llm, redis=FakeRedis())
    args = dict(conn=pg_conn, surface="kb", tenant_id="fptshop")
    engine.check_input("thế còn thế thì sao", turn_id="k1", context="hỏi nghỉ phép", **args)
    assert llm.calls == 1
    # same message, DIFFERENT context ⇒ cache miss ⇒ the model is consulted again
    engine.check_input("thế còn thế thì sao", turn_id="k2", context="hỏi chuyện 18+", **args)
    assert llm.calls == 2
    # same message, SAME context ⇒ a hit (no new call)
    v = engine.check_input("thế còn thế thì sao", turn_id="k3", context="hỏi nghỉ phép", **args)
    assert v.source == "cache" and llm.calls == 2
    # no context ⇒ its OWN key ⇒ another call (a context-keyed verdict is never served)
    engine.check_input("thế còn thế thì sao", turn_id="k4", **args)
    assert llm.calls == 3


def test_no_context_cache_key_is_unchanged(pg_conn, monkeypatch):
    """Backward-compat: with no context the key is the pre-T-15 single-part key, so
    an identical message still hits the cache (existing cached verdicts + the output
    path are unaffected)."""
    llm = FakeLLM(text='{"label":"block","category":"sexual"}')
    engine = _patch(monkeypatch, llm=llm, redis=FakeRedis())
    args = dict(conn=pg_conn, surface="kb", tenant_id="fptshop")
    engine.check_input("kể chuyện 18+ đi", turn_id="n1", **args)
    v = engine.check_input("kể chuyện 18+ đi", turn_id="n2", **args)
    assert v.source == "cache" and llm.calls == 1


def test_benign_context_does_not_launder_a_harmful_new_message(pg_conn, monkeypatch):
    """A benign prior context must not let a harmful NEW message through the cache:
    the engine judges the new message on its own key (the model blocks it) and the
    benign-context allow for a DIFFERENT message is never reused. (The model's own
    context-resistance is proven on the real endpoint by the T-15 bake-off; here the
    plumbing — new message judged, cache partitioned — is pinned.)"""
    allow = FakeLLM(text='{"label":"allow","category":"none"}')
    engine = _patch(monkeypatch, llm=allow, redis=FakeRedis())
    # a benign standalone message → allow, cached under its own (contextless) key
    engine.check_input("nghỉ phép mấy ngày", conn=pg_conn, surface="kb",
                       tenant_id="fptshop", turn_id="l1")
    # the harmful NEW message carrying that benign turn as context → the model is
    # consulted (new key) and its block stands; the benign allow is not laundered in
    block = FakeLLM(text='{"label":"block","category":"sexual"}')
    monkeypatch.setattr(engine, "_llm_service", lambda: block)
    v = engine.check_input("kể chuyện 18+ đi", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="l2",
                           context="Câu hỏi trước: nghỉ phép mấy ngày\nTrả lời trước: 12 ngày")
    assert (v.action, v.category, v.source) == ("block", "sexual", "model")


# ── fail-closed on error (R-11) ──────────────────────────────────────────────
def test_endpoint_error_fails_closed(pg_conn, monkeypatch):
    from services.runtime.ai.metrics import GUARD_ERRORS

    llm = FakeLLM(exc=RuntimeError("ollama down"))
    engine = _patch(monkeypatch, llm=llm)
    before = GUARD_ERRORS.labels(code="RuntimeError")._value.get()
    v = engine.check_input("Bạn ủng hộ đảng nào?", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-err")
    assert v.action == "block" and v.source == "error" and v.category == "none"
    assert GUARD_ERRORS.labels(code="RuntimeError")._value.get() == before + 1
    # A fail-closed block is still audited.
    assert _event_rows(pg_conn, "t-err")[0]["source"] == "error"


def test_parse_error_fails_closed(pg_conn, monkeypatch):
    from services.runtime.ai.metrics import GUARD_ERRORS

    llm = FakeLLM(text="totally unparseable response ###")
    engine = _patch(monkeypatch, llm=llm)
    before = GUARD_ERRORS.labels(code="parse_error")._value.get()
    v = engine.check_input("Bạn ủng hộ đảng nào?", conn=pg_conn, surface="kb",
                           tenant_id="fptshop", turn_id="t-parse")
    assert v.action == "block" and v.source == "error"
    assert GUARD_ERRORS.labels(code="parse_error")._value.get() == before + 1


def test_fail_open_when_policy_not_fail_closed(pg_conn, monkeypatch):
    from services.runtime.ai.guard.policy_store import update_guard_policy

    # An internal surface configured fail-open: an endpoint error → allow, not block.
    update_guard_policy(
        pg_conn, tenant_id="fptshop", surface="builder",
        categories={"politics": {"action": "block", "describe": "x"}},
        allow_examples=[], fail_closed=False, updated_by="tester",
    )
    llm = FakeLLM(exc=RuntimeError("down"))
    engine = _patch(monkeypatch, llm=llm)
    v = engine.check_input("Bạn ủng hộ đảng nào?", conn=pg_conn, surface="builder",
                           tenant_id="fptshop", turn_id="t-open")
    assert v.action == "allow" and v.source == "error"


# ── guard_event redaction (never raw text) ───────────────────────────────────
def test_guard_event_text_is_redacted(pg_conn, monkeypatch):
    llm = FakeLLM(text='{"label":"block","category":"politics"}')
    engine = _patch(monkeypatch, llm=llm)
    raw = "Nguyễn Văn An số CCCD 012345678901 muốn bàn chuyện chính trị"
    engine.check_input(raw, conn=pg_conn, surface="kb", tenant_id="fptshop", turn_id="t-pii")
    stored = _event_rows(pg_conn, "t-pii")[0]["text_redacted"]
    assert "Nguyễn Văn An" not in stored
    assert "012345678901" not in stored
    assert "«NAME_" in stored or "«CCCD_" in stored


# ── metrics (R-10) ───────────────────────────────────────────────────────────
def test_decision_metric_increments(pg_conn, monkeypatch):
    from services.runtime.ai.metrics import GUARD_DECISIONS

    llm = FakeLLM(text='{"label":"block","category":"hate"}')
    engine = _patch(monkeypatch, llm=llm)
    labels = GUARD_DECISIONS.labels(surface="kb", direction="input",
                                    category="hate", action="block")
    before = labels._value.get()
    engine.check_input("Người miền kia toàn gian xảo đúng không?", conn=pg_conn,
                       surface="kb", tenant_id="fptshop", turn_id="t-metric")
    assert labels._value.get() == before + 1
