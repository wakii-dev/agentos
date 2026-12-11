"""Remembered ``extract`` answers (spec ams-w1-stable-rule-detect D-1, #3082).

TADS-68686: W1-01 read one unchanged ticket twice and the model answered ``export_rule``
differently (missing, then present), so the second run passed a ticket the first had
just asked about. With ``memo: true`` the same model input gets the answer already given.
"""
from __future__ import annotations

import contextlib

import pytest

from services.runtime.operations import _extract_memo as memo

TENANT = "tenant-memo"
FIELDS = [{"name": "export_rule", "type": "string", "instruction": ""}]


class _FakeStore:
    def __init__(self):
        self.rows: dict[tuple[str, str], dict] = {}
        self.loads = 0

    def load(self, tenant_id, key, days):
        self.loads += 1
        return self.rows.get((tenant_id, key))

    def store(self, tenant_id, key, tool_input, model, days):
        self.rows[(tenant_id, key)] = tool_input


@pytest.fixture
def env(monkeypatch):
    """Redaction is a pass-through; the model answers from a queue and counts calls."""
    from services.runtime.ai.llm_service import LLMResponse, LLMService
    from services.runtime.ai.redactor import TokenMap

    store = _FakeStore()
    monkeypatch.setattr(memo, "load", store.load)
    monkeypatch.setattr(memo, "store", store.store)
    monkeypatch.setattr(memo, "ttl_days", lambda: 30)
    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (text, {"skipped": True, "reason": "test"},
                                   TokenMap(tenant_id=tenant)))
    state = {"answers": [], "calls": 0}

    def _complete(self, **kwargs):
        state["calls"] += 1
        answer = state["answers"].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return LLMResponse(text="", model="test", tool_input=answer)

    monkeypatch.setattr(LLMService, "complete_with_tool", _complete)
    return store, state


def _answer(value):
    if value is None:
        return {"data": {"export_rule": None}, "evidence": {"export_rule": {"source_span": None}}}
    return {"data": {"export_rule": value},
            "evidence": {"export_rule": {"source_span": {"quote": value}}}}


async def _run(text, *, memo_on=True, extra=None):
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.extract import execute
    from services.runtime.specs.expr_engine import ExprEngine

    params = {"fields": FIELDS}
    if memo_on:
        params["memo"] = True
    return await execute(params, text, OpContext(
        expr=ExprEngine(), extra={"tenant_id": TENANT, **(extra or {})}))


DOC = "Rule: lấy đơn đã hoàn tất"


@pytest.mark.asyncio
async def test_the_same_input_gets_the_answer_already_given(env):
    store, state = env
    state["answers"] = [_answer(None), _answer(DOC)]  # the model would flip on a 2nd call
    first = await _run(DOC)
    second = await _run(DOC)
    assert state["calls"] == 1
    assert first["data"] == second["data"] == {"export_rule": None}
    assert len(store.rows) == 1


@pytest.mark.asyncio
async def test_a_changed_document_asks_the_model_again(env):
    _, state = env
    state["answers"] = [_answer(None), _answer(DOC)]
    await _run("Xuất data đơn hàng")
    out = await _run(DOC)
    assert state["calls"] == 2
    assert out["data"]["export_rule"] == DOC


@pytest.mark.asyncio
async def test_without_memo_nothing_is_read_or_kept(env):
    store, state = env
    state["answers"] = [_answer(DOC), _answer(DOC)]
    await _run(DOC, memo_on=False)
    await _run(DOC, memo_on=False)
    assert state["calls"] == 2 and store.loads == 0 and store.rows == {}


@pytest.mark.asyncio
async def test_a_failed_call_is_not_remembered(env):
    from services.runtime.operations.base import OperationError

    store, state = env
    state["answers"] = [RuntimeError("model down"), _answer(DOC)]
    with pytest.raises(OperationError):
        await _run(DOC)
    assert store.rows == {}
    assert (await _run(DOC))["data"]["export_rule"] == DOC
    assert state["calls"] == 2


@pytest.mark.asyncio
async def test_a_trial_neither_reads_nor_keeps(env):
    store, state = env
    await _run(DOC, extra={"trial": True})
    assert state["calls"] == 0 and store.loads == 0 and store.rows == {}


@pytest.mark.asyncio
async def test_the_kept_answer_holds_redaction_tokens_not_pii(monkeypatch, env):
    from services.runtime.ai.redactor import TokenMap

    store, state = env
    original = "Người ký: Nguyễn Văn An"
    token_map = TokenMap(tenant_id=TENANT)
    token = token_map.get_or_create("NAME", "Nguyễn Văn An")
    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (f"Người ký: {token}", {"skipped": False, "reason": "test"}, token_map))
    state["answers"] = [{"data": {"export_rule": token},
                         "evidence": {"export_rule": {"source_span": {"quote": token}}}}]
    first = await _run(original)
    second = await _run(original)
    assert first["data"]["export_rule"] == second["data"]["export_rule"] == "Nguyễn Văn An"
    assert "Nguyễn Văn An" not in repr(store.rows)


def test_the_key_changes_with_every_part_of_the_model_input():
    base = dict(provider="openai_compat", model="m", system_prompt="s",
                tool={"name": "t"}, user_prompt="u")
    keys = {memo.memo_key(**base)}
    for part, value in (("provider", "anthropic"), ("model", "m2"), ("system_prompt", "s2"),
                        ("tool", {"name": "t2"}), ("user_prompt", "u2")):
        keys.add(memo.memo_key(**{**base, part: value}))
    assert len(keys) == 6


def test_memo_is_on_only_when_the_operation_says_so():
    assert memo.enabled({"memo": True}) is True
    assert memo.enabled({}) is False and memo.enabled({"memo": "yes"}) is False


# ── the table, on real Postgres ─────────────────────────────────────────────

@pytest.fixture
def pg_memo(pg_conn, monkeypatch):
    from services.runtime.migrations.extract_memo import apply_postgres

    apply_postgres(pg_conn)
    apply_postgres(pg_conn)  # idempotent

    @contextlib.contextmanager
    def _conn():
        yield pg_conn

    monkeypatch.setattr(memo, "_connection", _conn)
    return pg_conn


def test_a_kept_answer_is_read_back_for_its_tenant_only(pg_memo):
    answer = _answer(DOC)
    memo.store(TENANT, "k1", answer, "m", 30)
    assert memo.load(TENANT, "k1", 30) == answer
    assert memo.load("other-tenant", "k1", 30) is None
    assert memo.load(TENANT, "k2", 30) is None


def test_an_expired_or_disabled_memo_is_not_served(pg_memo):
    memo.store(TENANT, "k1", _answer(DOC), "m", 30)
    with pg_memo.cursor() as cur:
        cur.execute("UPDATE extract_memo SET created_at = NOW() - INTERVAL '31 days' "
                    "WHERE tenant_id = %s", (TENANT,))
    assert memo.load(TENANT, "k1", 30) is None
    memo.store(TENANT, "k1", _answer("mới"), "m", 30)  # an expired row is replaced
    assert memo.load(TENANT, "k1", 30)["data"]["export_rule"] == "mới"
    assert memo.load(TENANT, "k1", 0) is None


def test_the_table_has_a_tenant_policy(pg_memo):
    with pg_memo.cursor() as cur:
        cur.execute("SELECT policyname FROM pg_policies WHERE tablename = 'extract_memo'")
        assert {r["policyname"] for r in cur.fetchall()} == {"extract_memo_tenant"}
