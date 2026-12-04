"""M5 lát (e), #2692 (spec cowork-untrusted-page-content R-8, §Design E).

A value of a step fed by external data (a page read on the person's machine) reaches an
``llm_generate`` / ``agentic_enrich`` prompt. The step executor
(``run_skill_spec_exec.execute_skill_spec_step_detailed``) sets the step's sources in
``ctx.extra["_untrusted_sources"]``; the ops wrap each substituted value in
``untrusted_block``. Inverts the Pha 1 repro ``test_repro_g3_llm_generate_prompt_has_
injection_and_no_guard`` (G-3)."""
from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace

import pandas as pd
import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.tools.mcp_provenance import untrusted_block

from ._m5_support import INJECTION

KEY = "_untrusted_sources"
OPEN = "<du_lieu_ben_ngoai"

READ = {"id": "read", "type": "activity", "activity": "edge_dispatch",
        "inputs": {"kind": "replay_web"}}


def _definition(summary_ref: str, *, depends: bool = True) -> dict:
    step = {"id": "sum", "type": "ai_generated", "inputs": {"text": summary_ref},
            "config": {"skill_spec": {"operations": []}}}
    if depends:
        step["depends_on"] = ["read"]
    return {"steps": [READ, step]}


# ── llm_generate seams ───────────────────────────────────────────────────────


@pytest.fixture()
def llm(monkeypatch):
    """Real op, doubled gateway: records what ``complete_text`` would send."""
    from services.runtime.ai import gateway, llm_service
    from services.runtime.operations import llm_generate

    calls: list[dict] = []

    def fake_complete_text(_llm, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text="Tóm tắt giả")

    monkeypatch.setattr(gateway, "complete_text", fake_complete_text)
    monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: object())
    monkeypatch.setattr(llm_generate, "_is_trial_or_mock", lambda *a, **k: None)
    monkeypatch.setattr(llm_generate, "_budget_ceiling", lambda params: 0.0)

    def run(params: dict, extra: dict | None = None):
        ctx = OpContext(expr=ExprEngine(), extra={
            "_current_op_id": "sum", "tenant_id": "t1",
            "_blackboard": {"read": {"caption": INJECTION, "title": "Bài đăng"}},
            **(extra or {})})
        return asyncio.run(llm_generate.execute(params, None, ctx))

    run.calls = calls
    return run


def test_flagged_step_wraps_each_substituted_value(llm):
    """G-3 inverted: the machine value sits inside the labelled block, the author's
    instruction outside it; two refs ⇒ two blocks."""
    out = llm({"prompt": "Tóm tắt: ${read.caption}\nTiêu đề: ${read.title}"},
              {KEY: ("read",)})
    assert out == "Tóm tắt giả"
    sent = llm.calls[0]["user_prompt"]
    assert sent == (f"Tóm tắt: {untrusted_block(INJECTION)}\n"
                    f"Tiêu đề: {untrusted_block('Bài đăng')}")
    assert sent.count(OPEN) == 2
    assert sent.startswith("Tóm tắt: " + OPEN)


def test_flagged_step_refuses_ref_in_system_prompt_only(llm, monkeypatch):
    from services.runtime.operations import llm_generate

    with pytest.raises(OperationError, match="system_prompt"):
        llm({"prompt": "Tóm tắt", "system_prompt": "Vai trò: ${read.caption}"},
            {KEY: ("read",)})
    assert llm.calls == []

    # ungrounded_fallback with a ref: not refused, not wrapped (never sent to the model).
    seen: dict = {}

    def fake_ground(text, prompt_tmpl, blackboard, fallback, *a):
        seen["fallback"] = fallback
        return fallback

    monkeypatch.setattr(llm_generate, "_ground", fake_ground)
    out = llm({"prompt": "Tóm tắt: ${read.caption}", "system_prompt": "Bạn là trợ lý.",
               "ungrounded_fallback": "Không đủ căn cứ: ${read.title}",
               "ground_identifiers": True}, {KEY: ("read",)})
    assert out == seen["fallback"] == "Không đủ căn cứ: Bài đăng"
    assert llm.calls[0]["system_prompt"] == "Bạn là trợ lý."


def test_unflagged_step_prompt_unchanged(llm):
    llm({"prompt": "Tóm tắt: ${read.caption}", "system_prompt": "Vai trò: ${read.title}"})
    llm({"prompt": "Tóm tắt: ${read.caption}"}, {KEY: ()})
    assert [c["user_prompt"] for c in llm.calls] == [f"Tóm tắt: {INJECTION}"] * 2
    assert llm.calls[0]["system_prompt"] == "Vai trò: Bài đăng"
    assert OPEN not in llm.calls[0]["user_prompt"]


# ── step executor seams ──────────────────────────────────────────────────────


class _Store:
    """A DB store double: ``_conn`` only (no ``_fetchone`` ⇒ ``run_scope`` declares
    nothing). ``fail`` ⇒ the connection cannot be opened."""

    def __init__(self, fail: bool = False):
        self.fail = fail

    @contextlib.contextmanager
    def _conn(self):
        if self.fail:
            raise RuntimeError("db down")
        yield SimpleNamespace(cursor=lambda: contextlib.nullcontext(object()))


@pytest.fixture()
def step(monkeypatch):
    """``execute_skill_spec_step_detailed`` with the run's definition doubled; returns the
    ``extra`` and ``inputs`` the interpreter received."""
    from services.runtime.tools import mcp_external_call
    from services.runtime.specs.run_skill_spec_exec import execute_skill_spec_step_detailed

    seen: dict = {}

    async def run_skill_spec(self, spec, inputs, **kwargs):
        seen["extra"], seen["inputs"] = kwargs["extra"], inputs
        return SimpleNamespace(outputs={}, warnings=[], trace=[], op_outputs={})

    monkeypatch.setattr("services.runtime.specs.interpreter.Interpreter.run_skill_spec",
                        run_skill_spec)
    monkeypatch.setattr(mcp_external_call, "zones_by_cursor",
                        lambda cur, tenant_id, probe=False: {}.get)

    def go(definition: dict, *, run_id="run1", step_id="sum", store=None, persist=False):
        monkeypatch.setattr(mcp_external_call, "run_definition",
                            lambda conn, rid: (definition, ()))
        asyncio.run(execute_skill_spec_step_detailed(
            {"skill_id": "sum", "operations": []}, {"text": "x"}, run_id=run_id,
            step_id=step_id, store=_Store() if store is None else store,
            tenant_id="t1", persist=persist))
        return seen

    return go


def test_flag_is_not_in_inputs_or_job_payload(step):
    from services.runtime.activities.edge_dispatch_kinds import job_payload

    seen = step(_definition("${read.caption}"))
    assert seen["extra"][KEY] == ("read",)
    assert KEY not in seen["inputs"]
    payload, _key = job_payload({**seen["inputs"], KEY: ("read",)}, kind="replay_web",
                                level=1, tenant_id="t1", run_id="run1", step_id="sum")
    assert KEY not in payload


def test_lineage_lookup_error_flags_step_wrap_only(step, llm):
    seen = step(_definition("${read.caption}"), store=_Store(fail=True))
    assert seen["extra"][KEY] == ("unknown",)
    llm({"prompt": "Tóm tắt: ${read.caption}", "system_prompt": "Vai trò: ${read.title}"},
        {KEY: seen["extra"][KEY]})
    assert llm.calls[0]["user_prompt"] == f"Tóm tắt: {untrusted_block(INJECTION)}"
    assert llm.calls[0]["system_prompt"] == f"Vai trò: {untrusted_block('Bài đăng')}"


def test_empty_definition_flags_unknown_wrap_only(step, llm):
    seen = step({})
    assert seen["extra"][KEY] == ("unknown",)
    llm({"prompt": "Tóm tắt: ${read.caption}", "system_prompt": "Vai trò: ${read.title}"},
        {KEY: seen["extra"][KEY]})  # not refused: the lineage proved nothing
    assert OPEN in llm.calls[0]["user_prompt"]


def test_flat_ref_llm_generate_is_flagged(step):
    seen = step(_definition("${caption}", depends=False))
    assert seen["extra"][KEY] == ("read",)


def test_flag_computed_when_persist_false_with_run_id(step, llm):
    """N-1: the correction re-run (``resolution_backend.py:82-89``) passes
    ``persist=False``, a real ``run_id`` and ``step_id=<resolution>:<step>``."""
    seen = step(_definition("${read.caption}"), step_id="res1:sum", persist=False)
    assert seen["extra"][KEY] == ("read",)
    llm({"prompt": "Tóm tắt: ${read.caption}"}, {KEY: seen["extra"][KEY]})
    assert llm.calls[0]["user_prompt"] == f"Tóm tắt: {untrusted_block(INJECTION)}"


def test_no_flag_without_run_id(step, monkeypatch):
    assert KEY not in step(_definition("${read.caption}"), run_id="")["extra"]
    # No DB behind the store (store=None / an in-memory double) ⇒ no flag either.
    assert KEY not in step(_definition("${read.caption}"), store=object())["extra"]
    # A step with no external source in its lineage ⇒ no flag.
    trusted = {"steps": [{"id": "sum", "type": "ai_generated", "inputs": {}}]}
    assert KEY not in step(trusted)["extra"]


def _map_definition() -> dict:
    """The folded map ``map_step.compile_map_steps`` stores: a device body + a skill body."""
    return {"steps": [{
        "id": "map_0", "type": "noop", "kind": "map", "inputs": {},
        "map": {"over": {"param_set_id": None},
                "body": {"device": {"id": "fetch_0__device", "activity": "edge_dispatch",
                                    "inputs": {"kind": "replay_web"}},
                         "skill": {"id": "fetch_0", "type": "ai_generated",
                                   "config": {"skill_spec": {"operations": []}}}}}}]}


def test_map_skill_child_is_flagged_with_its_map(step, llm):
    """F-1: ``fetch_0[2]`` (skill child of a map whose body reads a page) gets the map as
    its source; the map step's own id and a correction re-run id give the same flag."""
    assert step(_map_definition(), step_id="fetch_0[2]")["extra"][KEY] == ("map_0",)
    assert step(_map_definition(), step_id="res1:fetch_0[2]")["extra"][KEY] == ("map_0",)
    seen = step(_map_definition(), step_id="fetch_0[2]")
    llm({"prompt": "Tóm tắt: ${read.caption}"}, {KEY: seen["extra"][KEY]})
    assert llm.calls[0]["user_prompt"] == f"Tóm tắt: {untrusted_block(INJECTION)}"


def test_map_step_itself_is_not_its_own_source(step):
    """The self-add is only for a child: ``map_0[2]`` keeps the lineage (empty ⇒ no flag)."""
    assert KEY not in step(_map_definition(), step_id="map_0[2]")["extra"]


# ── agentic_enrich ───────────────────────────────────────────────────────────


@pytest.fixture()
def enrich(monkeypatch):
    from services.runtime.operations import agentic_enrich

    prompts: list[str] = []

    async def fake_status(client, url):
        return f"Đã giao. {INJECTION}"

    def fake_decide(prompt, ctx):
        prompts.append(prompt)
        return "đã thu tiền"

    monkeypatch.setattr(agentic_enrich, "_fetch_status", fake_status)
    monkeypatch.setattr(agentic_enrich, "_decide", fake_decide)

    def run(extra: dict | None = None):
        ctx = OpContext(expr=ExprEngine(), extra={"_current_op_id": "op", **(extra or {})})
        out = asyncio.run(agentic_enrich.execute(
            {"key_column": "order", "status_url": "http://portal/order/{key}/status",
             "decide_prompt": "Đơn {key}: «{status}». Ghi chú?"},
            pd.DataFrame({"order": ["A1"]}), ctx))
        assert list(out["Note"]) == ["đã thu tiền"]
        return prompts[-1]

    return run


def test_agentic_enrich_flagged_step_wraps_key_and_status(enrich):
    prompt = enrich({KEY: ("read",)})
    status = f"Đã giao. {INJECTION}"
    assert prompt == f"Đơn {untrusted_block('A1')}: «{untrusted_block(status)}». Ghi chú?"


def test_agentic_enrich_unflagged_prompt_unchanged(enrich):
    assert enrich() == f"Đơn A1: «Đã giao. {INJECTION}». Ghi chú?"
