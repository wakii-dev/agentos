"""R-1 — an infrastructure failure is NOT "chưa tìm thấy văn bản" (PG lane).

Spec ``kb-harness-hardening`` R-1 / G1: when a LEG of the harness failed
(retrieval, embedding, DB, the LLM out of retries) the turn used to end either as a
refusal — which reads to the employee as "no document says so" AND files a
``kb_unanswered`` row, i.e. our own outage counted as a hole in the corpus — or as a
torn ``event: error`` stream whose outcome was recorded as ``aborted``.

After the fix such a turn ends as a complete ``done`` frame with the surface's
"đang bận" copy, verdict ``infra_error``, tier ``busy``, NO backlog row, the leg on
``agentos_kb_infra_error_total{stage}`` and ``kb_message.outcome_reason =
infra_<stage>``.

Red when reverted: drop ``outcome.shielding(...)`` from ``kb_answer.run_kb_turn``
and every ``*_answers_busy`` case fails (the injected exception escapes the
generator instead of becoming a frame).

Three model/infra seams are doubled, so there is NO Redis, NO GPU and NO model —
the same doubles as ``test_kb_answer_cache_wiring``: the composer
(``LLMService.complete_stream``), the guard model, and (per case) the one leg under
test. Runs on the real ``pg_conn`` clone because the verdict/outcome CHECK
constraints are part of the contract.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import psycopg
import pytest

from services.runtime.ai import kb_answer, kb_persona, kb_rewrite
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_turn_outcome as outcome
from services.runtime.ai.kb_answer import run_kb_turn
from services.runtime.ai.llm_service import LLMService, LLMUnavailableError
from services.runtime.knowledge import metrics_extra as kb_metrics  # T-3: v2 knowledge.metrics series
from services.runtime.knowledge import retrieve as retrieve_mod
from services.runtime.knowledge.ingest import KnowledgeIngestor

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
pytestmark = pytest.mark.skipif(
    not _PG_URL, reason="AGENTOPS_TEST_PG_URL not set — infra-outcome PG tests skipped")

TENANT = "long_chau"
USER = "nv.longchau"
GROUPS = ["kb.readers"]
ROLES = ["finance.operator"]
QUESTION = "nghỉ phép hằng năm được bao nhiêu ngày"

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""


# ── doubles ──────────────────────────────────────────────────────────────────
class ScriptedComposerLLM:
    """Scripted ``LLMService.complete_stream`` that COUNTS calls."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedComposerLLM":
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            return iter([
                {"type": "text", "text": outer.text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": outer.text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)
        return self


class AllowGuard:
    def complete(self, *, feature: str, **_kwargs):  # noqa: ANN001 — mirrors LLMService
        return SimpleNamespace(text='{"label":"allow","category":"none"}',
                               model="gemma4:e4b", provider="openai_compat")


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture(autouse=True)
def _no_rewrite(monkeypatch):
    """R-29 rewrite OFF (a second model call) — not under test here."""
    monkeypatch.setattr(
        stages, "rewrite_phase",
        lambda turn, **kwargs: kb_rewrite.Rewrite(
            question=turn.clean_question, outcome=kb_rewrite.OUTCOME_SKIPPED))


@pytest.fixture(autouse=True)
def _allow_guard(monkeypatch):
    from services.runtime.ai.guard import engine

    guard = AllowGuard()
    monkeypatch.setattr(engine, "_llm_service", lambda: guard)
    monkeypatch.setattr(engine, "_redis", lambda: None)
    return guard


@pytest.fixture(autouse=True)
def _no_answer_cache(monkeypatch):
    """No Redis ⇒ the cache is a miss/no-op (fail-safe), so every turn is a real one."""
    from services.runtime.ai import answer_cache as ac

    monkeypatch.setattr(ac, "_redis", lambda: None)


# ── seeding ──────────────────────────────────────────────────────────────────
def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, None, f"{TENANT}·all", [], []))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _fixture(conn) -> int:
    """Ingest the leave policy; return the chunk id carrying the figure."""
    scope_id = _scope(conn)
    doc = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
        scope_ids=[scope_id], audience=[{"kind": "all"}], doc_code="QĐ-2026-015",
        owner_contact="nhansu@example.com")
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_chunk WHERE document_id = %s AND text LIKE %s "
                    "ORDER BY ord", (doc["document_id"], "%12 ngày%"))
        rows = cur.fetchall()
    assert rows, "no chunk carries the figure"
    return int(rows[0]["id"])


def _conversation(conn) -> str:
    from services.runtime.ai import kb_answer_store as store

    return store.create_conversation(conn, TENANT, USER, title="")


def _turn(conn, question=QUESTION, *, conversation_id=None) -> list[dict]:
    return list(run_kb_turn(
        conn, tenant_id=TENANT, user_sub=USER,
        conversation_id=conversation_id or _conversation(conn),
        question=question, groups=list(GROUPS), roles=list(ROLES)))


def _done(events: list[dict]) -> dict:
    return next(e["data"] for e in events if e["event"] == "done")


def _backlog(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_unanswered WHERE tenant_id = %s",
                    (TENANT,))
        return int(cur.fetchone()["n"])


def _user_row(conn, conversation_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT outcome, outcome_reason FROM kb_message "
                    "WHERE conversation_id = %s AND role = 'user' "
                    "ORDER BY created_at DESC, id DESC LIMIT 1", (conversation_id,))
        return dict(cur.fetchone())


def _assistant_row(conn, conversation_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT verdict, tier, content FROM kb_message "
                    "WHERE conversation_id = %s AND role = 'assistant' "
                    "ORDER BY created_at DESC, id DESC LIMIT 1", (conversation_id,))
        row = cur.fetchone()
        return dict(row) if row else {}


def _infra_count(stage: str) -> float:
    return kb_metrics.INFRA_ERROR_TOTAL.labels(stage=stage)._value.get()


# ── the three legs that CAN fail into a turn ─────────────────────────────────
def _break_db(monkeypatch) -> None:
    """The retrieval legs' SQL fails — every statement a turn runs is psycopg's."""
    from services.runtime.knowledge import hybrid

    def boom(*_a, **_kw):
        raise psycopg.OperationalError("connection to server was lost")

    monkeypatch.setattr(hybrid, "_run_leg", boom)


def _break_embedding(monkeypatch) -> None:
    """The embedding provider is unavailable (the deploy-fault class it raises)."""
    def boom(*_a, **_kw):
        raise RuntimeError("embedding_backend='local' requires sentence-transformers")

    monkeypatch.setattr(retrieve_mod, "_embed_text", boom)


def _break_llm(monkeypatch) -> None:
    """The composer gateway is out of retries."""
    def boom(self, **_kwargs):  # noqa: ANN001 — bound to LLMService
        raise LLMUnavailableError("no attempt succeeded after 3 tries")

    monkeypatch.setattr(LLMService, "complete_stream", boom)


LEGS = [
    pytest.param(_break_db, outcome.STAGE_DB, id="db"),
    pytest.param(_break_embedding, outcome.STAGE_EMBEDDING, id="embedding"),
    pytest.param(_break_llm, outcome.STAGE_LLM, id="llm"),
]


@pytest.mark.parametrize(("inject", "stage"), LEGS)
def test_a_failed_leg_answers_busy_and_is_counted_as_an_outage(
    pg_conn, monkeypatch, inject, stage,
):
    """THE requirement: the employee gets "hệ thống đang bận", never "chưa tìm thấy
    văn bản"; the turn leaves ONE outcome naming the leg; the outage is counted; and
    no documentation gap is filed."""
    chunk = _fixture(pg_conn)
    ScriptedComposerLLM(f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}].")\
        .install(monkeypatch)
    conversation_id = _conversation(pg_conn)
    before_backlog, before_metric = _backlog(pg_conn), _infra_count(stage)

    inject(monkeypatch)
    events = _turn(pg_conn, conversation_id=conversation_id)
    done = _done(events)

    assert done["verdict"] == outcome.OUTCOME_INFRA_ERROR == "infra_error"
    assert done["tier"] == "busy"
    assert done["reply"] == kb_persona.GUARD_BUSY_REPLY
    assert kb_persona.REFUSAL_NO_EVIDENCE not in done["reply"]
    # No torn stream: the turn ends with a complete ``done`` frame, no error frame.
    assert [e["event"] for e in events][-1] == "done"
    assert not [e for e in events if e["event"] == "error"]
    # ONE terminal outcome on the turn's own user row, naming the leg (R-1 × R-6).
    assert _user_row(pg_conn, conversation_id) == {
        "outcome": "infra_error", "outcome_reason": f"infra_{stage}"}
    # The transcript keeps the busy answer, so a reopened thread shows what happened.
    assert _assistant_row(pg_conn, conversation_id)["verdict"] == "infra_error"
    # Counted as an outage, NOT filed as a documentation gap.
    assert _infra_count(stage) == before_metric + 1
    assert _backlog(pg_conn) == before_backlog


def test_a_genuine_no_evidence_refusal_still_files_a_gap(pg_conn, monkeypatch):
    """The contrast that makes the R-1 assertion meaningful: with the infrastructure
    HEALTHY, a question the corpus cannot answer still refuses with the "chưa tìm
    thấy" copy AND still files a ``kb_unanswered`` row. The fix distinguishes the two
    cases; it does not silence the backlog."""
    chunk = _fixture(pg_conn)
    ScriptedComposerLLM(f"[c:{chunk}]").install(monkeypatch)
    before_backlog, before_metric = _backlog(pg_conn), _infra_count(outcome.STAGE_DB)

    done = _done(_turn(pg_conn, "quy định về xe đưa rước nhân viên nhà máy"))

    assert done["verdict"] == "abstained"
    assert done["tier"] in (kb_answer.TIER_GATE, kb_answer.TIER_OUT_OF_SCOPE)
    assert _backlog(pg_conn) == before_backlog + 1
    assert _infra_count(outcome.STAGE_DB) == before_metric


def test_a_rerank_hard_failure_still_answers(pg_conn, monkeypatch):
    """R-1's "leg suy giảm có kiểm soát vẫn trả lời": the rerank tier NEVER raises
    into a turn — it returns the fused RRF order on any failure — so a broken
    reranker costs ranking quality, not the answer, and emits no infra outcome."""
    from services.runtime.knowledge import rerank

    chunk = _fixture(pg_conn)
    ScriptedComposerLLM(f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:{chunk}].")\
        .install(monkeypatch)

    class BoomProvider:
        backend = "vllm"

        def score(self, *_a, **_kw):
            raise RuntimeError("reranker endpoint refused the connection")

    monkeypatch.setattr(rerank, "get_rerank_provider", lambda: BoomProvider())
    before = _infra_count(outcome.STAGE_RERANK)

    done = _done(_turn(pg_conn))

    assert done["verdict"] == "answered"
    assert done["tier"] == kb_answer.TIER_COMPOSER
    assert _infra_count(outcome.STAGE_RERANK) == before


def test_an_unclassified_bug_still_fails_loudly(pg_conn, monkeypatch):
    """The shield converts ONLY classified leg failures. A programming error must not
    be dressed up as "hệ thống đang bận" — that would hide it in the very number R-1
    exists to create — so it propagates and the turn is recorded as FAILED."""
    chunk = _fixture(pg_conn)
    ScriptedComposerLLM(f"[c:{chunk}]").install(monkeypatch)
    conversation_id = _conversation(pg_conn)

    def boom(*_a, **_kw):
        raise ValueError("a bug in the cascade, not an outage")

    monkeypatch.setattr(stages, "annotate_sections", boom)

    with pytest.raises(ValueError, match="a bug in the cascade"):
        _turn(pg_conn, conversation_id=conversation_id)

    assert _user_row(pg_conn, conversation_id) == {
        "outcome": "aborted", "outcome_reason": outcome.REASON_FAILED}


# ── the classifier, in isolation ─────────────────────────────────────────────
class TestClassifier:
    def test_only_precise_types_are_infrastructure(self):
        assert outcome.infra_stage(psycopg.OperationalError("x")) == outcome.STAGE_DB
        assert outcome.infra_stage(LLMUnavailableError("x")) == outcome.STAGE_LLM
        assert outcome.infra_stage(
            outcome.InfraFailure(outcome.STAGE_EMBEDDING, "x")) == outcome.STAGE_EMBEDDING
        # A generic bug stays a bug.
        assert outcome.infra_stage(ValueError("x")) is None
        assert outcome.infra_stage(RuntimeError("x")) is None
        assert outcome.infra_stage(KeyError("x")) is None

    def test_the_breaker_is_an_llm_outage(self):
        """``BreakerOpenError`` subclasses ``LLMUnavailableError`` — same leg, same
        user-visible outcome."""
        from services.runtime.ai.llm_errors import BreakerOpenError

        assert outcome.infra_stage(BreakerOpenError("open")) == outcome.STAGE_LLM

    def test_an_unknown_stage_cannot_widen_the_metric(self):
        """A leg name outside the vocabulary folds to a KNOWN label (and the metric
        folds anything else to ``other``), so the label space stays closed."""
        assert outcome.infra_stage(outcome.InfraFailure("martian", "x")) \
            == outcome.STAGE_RETRIEVAL
        before = _infra_count("other")
        kb_metrics.record_infra_error("martian")
        assert _infra_count("other") == before + 1

    def test_the_stage_vocabulary_is_mirrored_by_the_metric(self):
        """The metric duplicates the tuple as a literal (import-light scrape path);
        this is the test that keeps the two from drifting."""
        assert outcome.INFRA_STAGES == kb_metrics.INFRA_STAGES

    def test_the_reason_code_and_the_metric_label_agree(self):
        for stage in outcome.INFRA_STAGES:
            assert outcome.infra_reason(stage) == f"infra_{stage}"

    def test_the_verdict_is_writable_and_comes_from_the_migration(self):
        from services.runtime.ai import kb_answer_store as store
        from services.runtime.migrations.kb_harness_hardening import INFRA_ERROR

        assert outcome.OUTCOME_INFRA_ERROR == INFRA_ERROR
        assert INFRA_ERROR in store.WRITABLE_VERDICTS

    def test_the_bridge_still_covers_needs_clarify(self):
        """Regression guard for the vocabulary bookkeeping: ``needs_clarify`` must
        stay OUTSIDE the pre-R-31 set, or a database created before R-31 silently
        loses every ask-back row (the old ``WRITABLE_VERDICTS[:-1]`` slice broke this
        the moment ``infra_error`` was appended)."""
        from services.runtime.ai import kb_answer_store as store

        assert "needs_clarify" not in store._LEGACY_VERDICTS
        assert "infra_error" not in store._LEGACY_VERDICTS
        assert store._LEGACY_VERDICTS < set(store.WRITABLE_VERDICTS)
