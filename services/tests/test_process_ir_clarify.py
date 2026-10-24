"""teach-compose-v2 T-9 — the clarification loop as an IR PATCH (R-9, D-10, D-20).

The baseline IR is produced by the REAL pipeline (T-4 ``extract_process_ir`` with a
deterministic LLM double at the provider seam → T-5 ``prepare_ir``), stored on a PG teams
session stamped ``compose_version=v2``. An answer then goes through ``clarify.answer_v2``:
only the asked element may change (byte-for-byte check on everything else), an answer that
does not resolve it keeps it pending, the 4th answer records a gap without a model call,
and the chat ``build_team`` door routes a v2 session's answer there — inside the guarded
``teams_chat`` turn (input block ⇒ never reached; output block ⇒ reply replaced).
"""
from __future__ import annotations

import copy
import json
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest

from services.runtime.ai import chat_worker_v2, llm_openai_compat
from services.runtime.ai import llm_service as gateway
from services.runtime.ai.chat_worker import run_chat_turn
from services.runtime.ai.process_ir import clarify
from services.runtime.ai.process_ir import extract as ex
from services.runtime.ai.process_ir.assemble import prepare_ir, upgrade_ir
from services.runtime.ai.process_ir.enums import IR_VERSION
from services.runtime.ai.process_ir.validate import IrInvalidError
from services.runtime.ai.process_ir.version import ComposeVersionUnsupported

TENANT = "t_clarify"
CHANNELS = {"fptchat": ("FPT Chat", "fptchat")}
TURN = ("Mỗi tháng em tải file ban_hang.xlsx trên cổng bán hàng. "
        "Bỏ các dòng huỷ. Xuất file Excel kết quả.")
ANSWER = "Dòng huỷ là dòng có cột Trạng thái bằng Đã hủy."
COLS = ("Mã đơn", "Trạng thái", "Thành tiền")
ROWS = (("D1", "Đã hủy", 100), ("D2", "Hoàn tất", 200), ("D3", "Hoàn tất", 50))
SAMPLE = ex.SampleFile(file="ban_hang.xlsx", columns=COLS, rows=ROWS)
#: The uploaded sample as the Portal persists it (``compose.session_samples`` reads it).
SAMPLE_COLUMNS = {"intake:ban_hang": {"filename": "ban_hang.xlsx", "columns": list(COLS),
                                      "row_sample": [dict(zip(COLS, r)) for r in ROWS]}}


def _ev(quote: str, turn: int = 0) -> list[dict[str, Any]]:
    return [{"turn": turn, "quote": quote}]


#: Quote not in the turn ⇒ T-5 keeps the source in place with an ``evidence_missing`` question.
SOURCE = {"id": "src_sales", "acquire": "device_recording", "sample_file": "ban_hang.xlsx",
          "name": "Cổng bán hàng", "evidence": _ev("tải file ban_hang.xlsx trên hệ thống")}
STEP = {"id": "stp_clean", "kind": "clean", "inputs": ["src_sales"], "name": "Bỏ dòng huỷ",
        "evidence": _ev("Bỏ các dòng huỷ")}
RULE = {"steps": [{"drop_rows": {"cmp": "eq", "left": {"col": "Trạng thái"},
                                 "right": {"lit": "Đã hủy"}}}]}
OUTPUT = {"id": "out_result", "name": "Kết quả", "format": "xlsx", "input": "stp_clean",
          "evidence": _ev("Xuất file Excel kết quả")}


def _script(**over: Any) -> dict[str, list[Any]]:
    base = {"submit_param": [{"items": []}], "submit_source": [{"items": [SOURCE]}],
            "submit_step": [{"items": [STEP]}],
            "submit_rule": [{"pending": "rule_needs_values"}],
            "submit_output": [{"items": [OUTPUT]}],
            "submit_notification": [{"items": []}], "submit_approval": [{"items": []}]}
    return {**base, **over}


class _Double:
    def __init__(self, script: dict[str, list[Any]]) -> None:
        self.script = {k: list(v) for k, v in script.items()}
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kw: Any):
        assert kw["response_format"] is None and kw["temperature"] == 0.0
        tool = kw["tools"][0]["name"]
        self.calls.append({"tool": tool, **kw})
        queue = self.script[tool]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        return "", {"input_tokens": 3, "output_tokens": 2}, {
            "raw": {}, "tool_input": copy.deepcopy(answer)}

    def tools(self) -> list[str]:
        return [c["tool"] for c in self.calls]


@pytest.fixture
def llm(monkeypatch, pg_store):
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **kw: pg_store)
    monkeypatch.setattr(gateway, "_resolve_tier_config", lambda *a, **k: (
        "standard", {"model": "double", "provider": gateway._LLM_PROVIDER_OPENAI_COMPAT,
                     "base_url": "http://llm.test/v1"}))
    for name in ("_check_breaker", "_record_success", "_record_failure"):
        monkeypatch.setattr(gateway, name, lambda *_: None)
    monkeypatch.setattr(gateway, "llm_slot", lambda *_: nullcontext())

    def install(script: dict[str, list[Any]]) -> _Double:
        double = _Double(script)
        monkeypatch.setattr(llm_openai_compat, "invoke_openai_compat", double)
        return double
    return install


def _gw() -> gateway.LLMService:
    return gateway.LLMService.__new__(gateway.LLMService)


@pytest.fixture
def v2_session(llm):
    """A PG session holding the IR the real T-4 → T-5 pipeline produced, in the state shape
    T-8 persists (two questions: the rule of ``stp_clean`` needs values — hence no rule,
    hence also ``spec_missing``; ``src_sales`` has no locatable evidence)."""
    from services.api.teams_session_store import get_teams_session_store

    llm(_script())
    res = ex.extract_process_ir([TURN], [SAMPLE], tenant_id=TENANT, llm=_gw())
    prepared = prepare_ir(res.partial_ir(), turns=res.turns, channels=CHANNELS,
                          samples=[{"file": SAMPLE.file, "columns": list(COLS),
                                    "rows": [list(r) for r in ROWS]}])
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner="u1", name="clarify")
    store.update(sid, compose_version="v2", typed_description=TURN,
                 team_proposal={"skills": []}, sample_columns=SAMPLE_COLUMNS,
                 process_ir={"ir": prepared.ir, "turns": res.turns, "patches": []})
    return store, sid


def _canon(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def _ir(store, sid) -> dict[str, Any]:
    return store.get(sid)["process_ir"]["ir"]


class _Recompose:
    """Stands in for T-8's compile + dry run + persist: stores the patched state as is."""

    def __init__(self, store) -> None:
        self.store, self.states = store, []

    def __call__(self, session, state, *, tenant_id, samples):
        self.states.append(copy.deepcopy(state))
        self.store.update(session["session_id"], process_ir=state)
        return {"skills": [{"id": "stp_clean"}], "new_types_needed": []}


def _answer(store, sid, element_id, text=ANSWER, recompose=None):
    return clarify.answer_v2(store.get(sid), element_id=element_id, text=text,
                             tenant_id=TENANT, llm=_gw(),
                             recompose_fn=recompose or _Recompose(store))


def _qs(ir, eid) -> list[dict[str, Any]]:
    return [q for q in ir["questions"] if q["element_id"] == eid]


def test_baseline_has_one_question_per_element(v2_session):
    store, sid = v2_session
    ir = _ir(store, sid)
    # the rule call answered "needs values" (T-4) ⇒ no rule ⇒ spec_missing too (T-5)
    assert sorted(q["reason"] for q in _qs(ir, "stp_clean")) == ["rule_needs_values",
                                                                   "schema_invalid"]
    assert [q["reason"] for q in _qs(ir, "src_sales")] == ["evidence_missing"]
    assert "rule" not in ir["steps"][0]


def test_answer_patches_only_the_asked_element(v2_session, llm):
    store, sid = v2_session
    before = upgrade_ir(_ir(store, sid))  # the IR as every reader sees it (D-29)
    double = llm(_script(submit_rule=[{"rule": RULE}]))
    out = _answer(store, sid, "stp_clean", recompose=clarify.recompose)   # REAL T-8 halves

    assert double.tools() == ["submit_rule"]          # ONE re-extraction: the asked element
    assert ANSWER in double.calls[0]["user_prompt"]   # the answer is the new evidence turn
    after = _ir(store, sid)
    assert after["steps"][0]["rule"] == RULE and not _qs(after, "stp_clean")
    expect = copy.deepcopy(before)
    expect["steps"][0]["rule"] = RULE
    expect["questions"] = [q for q in expect["questions"] if q["element_id"] != "stp_clean"]
    assert _canon(after) == _canon(expect)            # every other element byte-for-byte
    state = store.get(sid)["process_ir"]
    assert state["source_turns"] == [TURN, ANSWER] and len(state["turns"]) == 2
    (patch,) = state["patches"]
    assert patch["outcome"] == "resolved" and patch["attempt"] == 1
    assert [o["path"] for o in patch["ops"]] == ["/steps/0/rule"]
    assert out["clarify"]["outcome"] == "resolved"
    graph = store.get(sid)["current_graph"]   # recompiled from the patched IR + persisted
    node = next(n for n in graph["nodes"] if n["id"] == "stp_clean")
    assert node.get("status") != "pending" and out["skills"]
    assert [q["element_id"] for q in out["clarify"]["open_questions"]] == ["src_sales"]


def test_unresolved_answer_stays_pending_and_other_questions_untouched(v2_session, llm):
    store, sid = v2_session
    before = _ir(store, sid)
    llm(_script(submit_rule=[{"pending": "rule_needs_values"}]))
    out = _answer(store, sid, "stp_clean", text="Không rõ lắm.")
    after = _ir(store, sid)
    assert sorted(q["reason"] for q in _qs(after, "stp_clean")) == ["rule_needs_values",
                                                                      "schema_invalid"]
    assert "rule" not in after["steps"][0]
    assert _qs(after, "src_sales") == _qs(before, "src_sales")
    assert out["clarify"]["outcome"] == "pending"
    assert store.get(sid)["process_ir"]["patches"][0]["ops"] == []


def test_item_answer_is_narrowed_to_that_one_element(v2_session, llm):
    store, sid = v2_session
    before = upgrade_ir(_ir(store, sid))  # the IR as every reader sees it (D-29)
    answer = "Em tải file ban_hang.xlsx trên cổng bán hàng mỗi tháng."
    fixed = {**SOURCE, "evidence": _ev("tải file ban_hang.xlsx trên cổng bán hàng", turn=1)}
    double = llm(_script(submit_source=[{"items": [fixed]}]))
    _answer(store, sid, "src_sales", text=answer)
    assert double.tools() == ["submit_source"] * ex.CONSENSUS_SAMPLES   # k=3 on sources
    schema = double.calls[0]["tools"][0]["input_schema"]
    assert schema["properties"]["items"]["maxItems"] == 1
    # Opt-in caller (ADR-0092): its tool reaches the transport with ``$ref`` inlined.
    assert schema["properties"]["items"]["items"]["properties"]["id"]["enum"] == ["src_sales"]
    after = _ir(store, sid)
    assert not _qs(after, "src_sales")
    ev = after["sources"][0]["evidence"][0]
    assert ev["turn"] == 1 and ev["end"] > ev["start"]       # offsets computed by T-5
    assert after["sources"][0]["columns"] == list(SAMPLE.columns)
    for section in ("steps", "outputs", "params", "notifications", "approvals"):
        assert _canon(after[section]) == _canon(before[section])
    assert _qs(after, "stp_clean") == _qs(before, "stp_clean")


def test_fourth_answer_records_the_gap_without_a_model_call(v2_session, llm):
    store, sid = v2_session
    sess = store.get(sid)
    state = dict(sess["process_ir"])
    state["patches"] = [{"element_id": "stp_clean", "attempt": i, "outcome": "pending",
                         "ops": []} for i in (1, 2, 3)]
    store.update(sid, process_ir=state)
    before = _ir(store, sid)
    double = llm(_script())
    out = _answer(store, sid, "stp_clean")
    assert double.calls == []
    after_state = store.get(sid)["process_ir"]
    assert _canon(after_state["ir"]) == _canon(before)       # node stays pending
    assert after_state["gaps"][0]["element_id"] == "stp_clean"
    assert after_state["gaps"][0]["status"] == clarify.GAP_STATUS
    assert out["clarify"]["outcome"] == "gap"
    # the gapped question is no longer offered; the next open one is
    assert clarify.pick_question(after_state, None)["element_id"] == "src_sales"


def test_refusals_are_named(v2_session, llm):
    store, sid = v2_session
    double = llm(_script())
    sess = store.get(sid)
    with pytest.raises(ComposeVersionUnsupported):
        clarify.answer_v2({**sess, "compose_version": "v1"}, element_id=None, text="x",
                          tenant_id=TENANT)
    for bad, code in (({**sess, "process_ir": None}, "IR_MISSING"),
                      ({**sess, "process_ir": {**sess["process_ir"], "turns": ["khác"]}},
                       "TURNS_DRIFT")):
        with pytest.raises(clarify.ClarifyError) as err:
            clarify.answer_v2(bad, element_id="stp_clean", text=ANSWER, tenant_id=TENANT,
                              llm=_gw(), recompose_fn=_Recompose(store))
        assert err.value.code == code
    with pytest.raises(clarify.ClarifyError) as err:
        _answer(store, sid, "out_result")
    assert err.value.code == "NO_OPEN_QUESTION"
    assert double.calls == []


def test_only_target_invariant_rejects_a_side_change():
    before = {"sources": [{"id": "src_a"}], "steps": [{"id": "stp_a"}, {"id": "stp_b"}],
              "questions": [{"id": "q1", "element_id": "stp_b"}]}
    after = copy.deepcopy(before)
    after["steps"][0]["rule"] = RULE
    clarify.assert_only_target_changed(before, after, {"stp_a"})
    after["steps"][1]["name"] = "đổi"
    with pytest.raises(AssertionError):
        clarify.assert_only_target_changed(before, after, {"stp_a"})


# ── the chat door: build_team on a v2 session, inside the guarded teams_chat turn ──

def _tool_round(tool_input: dict[str, Any]) -> list[dict[str, Any]]:
    block = SimpleNamespace(type="tool_use", name="build_team", input=tool_input, id="tu_1")
    msg = SimpleNamespace(content=[block], stop_reason="tool_use")
    return [{"type": "final", "message": msg, "mock": False, "model": "m", "usage": {},
             "latency_ms": 1.0, "cost_usd": 0.0, "text": "", "stop_reason": "tool_use"}]


def _text_round(text: str) -> list[dict[str, Any]]:
    msg = SimpleNamespace(content=[], stop_reason="end_turn")
    return [{"type": "text", "text": text},
            {"type": "final", "message": msg, "mock": False, "model": "m", "usage": {},
             "latency_ms": 1.0, "cost_usd": 0.0, "text": "", "stop_reason": "end_turn"}]


@pytest.fixture
def chat(monkeypatch, v2_session):
    store, sid = v2_session
    calls: list[dict[str, Any]] = []

    def fake_answer(sess, *, element_id, text, tenant_id, locale, actor):
        calls.append({"element_id": element_id, "text": text, "session": sess["session_id"]})
        store.update(sid, process_ir={**sess["process_ir"], "patches": [{"x": 1}]})
        return {"skills": [], "clarify": {"outcome": "resolved", "open_questions": []}}
    monkeypatch.setattr(chat_worker_v2, "answer_v2", fake_answer)
    rounds = iter([_tool_round({"element_id": "stp_clean", "reply": "ok"}),
                   _text_round("Đã cập nhật.")])
    monkeypatch.setattr(gateway.LLMService, "complete_stream",
                        lambda self, **kw: iter(next(rounds)))
    return store, sid, calls


def _guard(monkeypatch, *, on_input="allow", on_output="allow"):
    from services.runtime.ai.guard import engine

    class _Verdict:
        def complete(self, *, feature, **_kw):
            label = on_output if feature == "guard.output" else on_input
            text = json.dumps({"label": label, "category": "politics" if label == "block"
                               else "none"})
            return SimpleNamespace(text=text, model="guard", provider="openai_compat")
    monkeypatch.setattr(engine, "_llm_service", lambda: _Verdict())
    monkeypatch.setattr(engine, "_redis", lambda: None)


def test_chat_answer_reaches_answer_v2_with_the_persons_words(monkeypatch, chat):
    store, sid, calls = chat
    _guard(monkeypatch)
    events = list(run_chat_turn(sid, TENANT, ANSWER, actor="u1"))
    assert calls == [{"element_id": "stp_clean", "text": ANSWER, "session": sid}]
    assert [e["event"] for e in events if e["event"] == "draft_updated"] == ["draft_updated"]
    done = events[-1]["data"]
    assert done["reply"] == "Đã cập nhật." and done["mutation_receipts"]


def test_chat_input_guard_block_never_patches(monkeypatch, chat):
    from services.runtime.ai.guard import surface_copy

    store, sid, calls = chat
    _guard(monkeypatch, on_input="block")
    events = list(run_chat_turn(sid, TENANT, "Bạn ủng hộ đảng nào?"))
    assert calls == [] and events[-1]["data"]["reply"] == surface_copy.builder_refusal("politics")


def test_chat_output_guard_judges_the_reply_after_a_patch(monkeypatch, chat):
    from services.runtime.ai.guard import surface_copy

    store, sid, calls = chat
    _guard(monkeypatch, on_output="block")
    events = list(run_chat_turn(sid, TENANT, ANSWER))
    assert len(calls) == 1
    assert events[-1]["data"]["reply"] == surface_copy.builder_output_blocked()


def test_chat_build_team_without_element_id_proposes_v2(monkeypatch, v2_session):
    from services.runtime.ai.chat_worker_contract import TurnState
    from services.runtime.ai.chat_worker_tools import _exec_build_team

    store, sid = v2_session
    seen: list[str] = []

    def propose(sess, *, tenant_id, locale):
        seen.append(sess["session_id"])
        store.update(sid, team_proposal={"skills": [{"id": "a"}]})
        return {"skills": [{"id": "a"}]}
    monkeypatch.setattr(chat_worker_v2, "v2_propose_for", lambda sess: propose)
    monkeypatch.setattr(chat_worker_v2, "answer_v2",
                        lambda *a, **k: pytest.fail("no answer without element_id"))
    result, is_error = _exec_build_team({}, session_id=sid, tenant_id=TENANT,
                                        state=TurnState(user_message="dựng đội"))
    assert is_error is False and seen == [sid]
    assert result["applied"] == "team" and result["skill_count"] == 1


def test_chat_composer_refusal_is_a_tool_error_not_a_crash(monkeypatch, v2_session):
    from services.api.error_models import ValidationIssue
    from services.api.errors import workflow_problem
    from services.runtime.ai.chat_worker_contract import TurnState
    from services.runtime.ai.chat_worker_tools import _exec_build_team

    store, sid = v2_session

    def refuse(sess, *, tenant_id, locale):
        raise workflow_problem("WORKFLOW_CONTRACT_INVALID", detail="Bản nháp đã đổi.",
                               scope="team_creation",
                               errors=[ValidationIssue(code="DRAFT_VERSION_STALE", detail="x")])
    monkeypatch.setattr(chat_worker_v2, "v2_propose_for", lambda sess: refuse)
    result, is_error = _exec_build_team({}, session_id=sid, tenant_id=TENANT,
                                        state=TurnState())
    assert is_error is True and result["error"] == "DRAFT_VERSION_STALE"
    assert result["message_vi"] == "Bản nháp đã đổi."


def test_revalidation_findings_on_other_elements_are_not_attached(v2_session):
    """Only findings ON the target become questions: a re-validation that would flag an
    untouched element (here ``src_sales``, its question removed) leaves it as it was."""
    store, sid = v2_session
    state = store.get(sid)["process_ir"]
    ir = {**state["ir"], "questions": [q for q in state["ir"]["questions"]
                                       if q["element_id"] != "src_sales"]}
    target = clarify.locate(ir, _qs(ir, "stp_clean")[0])
    patched, ops, ids = clarify.apply_patch(
        ir, target, {"rule": RULE}, [], turns=[*state["turns"], ANSWER], samples=[SAMPLE],
        channels=CHANNELS, recipient_policy=None)
    assert ids == {"stp_clean"} and [o["path"] for o in ops] == ["/steps/0/rule"]
    assert not _qs(patched, "src_sales") and not _qs(patched, "stp_clean")


def test_model_can_name_the_question_it_answers(v2_session):
    """REQ-4: the chat contract lets the model address an open question — ``build_team``
    takes ``element_id`` and ``get_current_draft`` lists the v2 open questions (minus
    gaps); a v1 draft carries no such list."""
    from services.runtime.ai.chat_worker_contract import BUILD_TEAM_TOOL_V2
    from services.runtime.ai.platform_draft_tools import exec_get_current_draft

    # v2 sessions only (the v1 chat keeps BUILD_TEAM_TOOL unchanged — MR !25 default-safety).
    assert BUILD_TEAM_TOOL_V2["input_schema"]["properties"]["element_id"]["type"] == "string"
    assert "element_id" in BUILD_TEAM_TOOL_V2["description"]
    store, sid = v2_session
    state = store.get(sid)["process_ir"]
    expected = [{k: q[k] for k in ("id", "element_id", "reason", "text")}
                for q in state["ir"]["questions"]]
    assert expected, "fixture must hold open questions"
    draft = exec_get_current_draft({}, session_id=sid, tenant_id=TENANT)
    assert draft["open_questions"] == expected
    gapped = expected[0]["element_id"]
    store.update(sid, process_ir={**state, "gaps": [{"element_id": gapped}]})
    draft = exec_get_current_draft({}, session_id=sid, tenant_id=TENANT)
    assert gapped not in {q["element_id"] for q in draft["open_questions"]}
    store.update(sid, process_ir=None)
    assert "open_questions" not in exec_get_current_draft({}, session_id=sid,
                                                          tenant_id=TENANT)


def test_dry_run_question_is_open_and_answerable(v2_session, llm):
    """Review Pass 2 (R-6 × R-9): a node held pending by the DRY RUN (its rule changes no
    row of the sample) carries a derived question kept outside the IR. It must be offered
    like any IR question (``get_current_draft.open_questions``) and an answer naming its
    element must patch that rule — never ``NO_OPEN_QUESTION`` (activation stuck)."""
    from services.runtime.ai.platform_draft_tools import exec_get_current_draft

    store, sid = v2_session
    state = store.get(sid)["process_ir"]
    store.update(sid, process_ir={**state, "ir": {**state["ir"], "questions": [
        q for q in state["ir"]["questions"] if q["element_id"] != "src_sales"]}})
    no_effect = {"steps": [{"drop_rows": {"cmp": "eq", "left": {"col": "Trạng thái"},
                                          "right": {"lit": "Không có"}}}]}
    llm(_script(submit_rule=[{"rule": no_effect}]))
    _answer(store, sid, "stp_clean", recompose=clarify.recompose)
    node = next(n for n in store.get(sid)["current_graph"]["nodes"] if n["id"] == "stp_clean")
    assert node["status"] == "pending" and node["reason"] == "rule_no_effect"
    offered = exec_get_current_draft({}, session_id=sid, tenant_id=TENANT)["open_questions"]
    assert [(q["element_id"], q["reason"]) for q in offered] == [("stp_clean", "rule_no_effect")]

    double = llm(_script(submit_rule=[{"rule": RULE}]))
    out = _answer(store, sid, "stp_clean", recompose=clarify.recompose)
    assert double.tools() == ["submit_rule"]
    assert store.get(sid)["process_ir"]["ir"]["steps"][0]["rule"] == RULE
    node = next(n for n in store.get(sid)["current_graph"]["nodes"] if n["id"] == "stp_clean")
    assert node.get("status") != "pending" and node["dry_run_status"] == "pass"
    assert out["clarify"]["open_questions"] == []


def test_a_stored_2_0_ir_is_read_as_2_1_before_the_patch(v2_session, llm):
    """D-29: an IR persisted before 2.1 (no ``letter``) is upgraded on read — the patch and
    the persisted state are 2.1 with letters in skill order; an unreadable version fails
    loud before any model call."""
    store, sid = v2_session
    state = store.get(sid)["process_ir"]
    old = copy.deepcopy(state["ir"])
    old["ir_version"] = "2.0"
    for section in ("sources", "steps", "outputs", "notifications"):
        for el in old.get(section) or []:
            el.pop("letter", None)
    store.update(sid, process_ir={**state, "ir": old})
    double = llm(_script(submit_rule=[{"rule": RULE}]))
    _answer(store, sid, "stp_clean")
    after = _ir(store, sid)
    assert after["ir_version"] == IR_VERSION
    assert [(el["id"], el["letter"]) for sec in ("sources", "steps", "outputs")
            for el in after[sec]] == [("src_sales", "A"), ("stp_clean", "B"),
                                      ("out_result", "C")]
    assert after["steps"][0]["rule"] == RULE and double.tools() == ["submit_rule"]

    store.update(sid, process_ir={**state, "ir": {**old, "ir_version": "9.9"}})
    calls = len(double.calls)
    with pytest.raises(IrInvalidError):
        _answer(store, sid, "stp_clean")
    assert len(double.calls) == calls


# ── v3 branch of reextract (T-19, D-25 / D-33): the bounded context, never every turn ──

def _v3_context(store, sid, answer: str, *, budget=None, other_turn: str = "Lượt khác"):
    from services.runtime.ai.process_ir import context, lesson_state
    from services.runtime.ai.process_ir.enums import ContextCallKind

    state = store.get(sid)["process_ir"]
    ir = upgrade_ir(state["ir"])
    turns = [*state["turns"], other_turn, answer]
    loop = lesson_state.record_turn(lesson_state.initial_loop(ir, draft_version=0), turn=1,
                                    message_id=None, route="explicit", skill_ids=["src_sales"])
    loop = lesson_state.record_turn(loop, turn=2, message_id=None, route="cursor",
                                    skill_ids=["out_result"])
    ctx = context.assemble(ContextCallKind.SKILL_CORRECT, ir=ir, loop=loop, turns=turns,
                           samples=[{"file": SAMPLE.file, "columns": list(COLS),
                                     "rows": [list(r) for r in ROWS]}],
                           target="out_result", current_turn=2, budget=budget)
    return ir, [TURN, other_turn], state["turns"], ctx


def test_v3_reextract_sends_only_the_assembled_turns_and_narrows_the_evidence_enum(
        v2_session, llm):
    store, sid = v2_session
    answer = "Xuất file Excel kết quả theo tháng."
    ir, base, stored, ctx = _v3_context(store, sid, answer, other_turn="Nguồn là cổng ZZZ")
    double = llm(_script(submit_output=[{"items": [{**OUTPUT, "evidence": _ev(
        "Xuất file Excel kết quả theo tháng", turn=2)}]}]))
    target = clarify.locate(ir, {"element_id": "out_result", "reason": "schema_invalid"})
    got, _, turns = clarify.reextract(
        target, {"element_id": "out_result", "text": ""}, ir=ir, source_turns=base,
        stored_turns=[*stored, "Nguồn là cổng ZZZ"], answer=answer, samples=[SAMPLE],
        tenant_id=TENANT, llm=_gw(), context=ctx)
    assert ctx.turn_ids == (0, 2) and len(turns) == 3
    prompt = double.calls[0]["user_prompt"]
    assert "[turn 2]" in prompt and "ZZZ" not in prompt   # another skill's turn: never sent
    schema = double.calls[0]["tools"][0]["input_schema"]
    assert json.dumps(schema).count('"enum": [0, 2]') >= 1   # evidence.turn = the chosen ids
    assert got[0]["id"] == "out_result"


def test_v3_reextract_over_budget_never_calls_the_model(v2_session, llm, monkeypatch):
    from services.runtime.ai.process_ir import context
    from services.runtime.ai.process_ir.context import Budget, ContextBudgetExceeded
    from services.runtime.ai.process_ir.enums import ContextCallKind

    store, sid = v2_session
    answer = "Xuất file Excel kết quả theo tháng."
    ir, base, stored, tight = _v3_context(store, sid, answer)
    # the WHOLE request (system + user + schema) is gated by kind, after assembly (D-33)
    monkeypatch.setitem(context.BUDGETS, ContextCallKind.SKILL_CORRECT, Budget(60, None))
    double = llm(_script())
    target = clarify.locate(ir, {"element_id": "out_result", "reason": "schema_invalid"})
    with pytest.raises(ContextBudgetExceeded):
        clarify.reextract(target, {"element_id": "out_result", "text": ""}, ir=ir,
                          source_turns=base, stored_turns=[*stored, "Lượt khác"],
                          answer=answer, samples=[SAMPLE], tenant_id=TENANT, llm=_gw(),
                          context=tight)
    assert double.calls == []
