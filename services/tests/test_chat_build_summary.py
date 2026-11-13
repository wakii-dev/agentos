"""teach-unpivot-honest-build R-3 — the reply of a chat build turn is written by the server
from the PERSISTED team, never the model's belief of what it built.

The incident: the model wrote "đội gồm 3 bước" (incl. a reshape step) while the composer
had stored 2 steps. These tests pin: the summary helper; the v1 loop replacing the model's
post-build prose with the summary (and the ``build_team`` tool_result carrying the real
steps); the v2 door doing the same from the re-read session. Scripted LLM, no network.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import chat_build_summary as cbs
from services.runtime.ai.chat_worker import run_chat_turn
from services.runtime.ai.chat_worker_contract import TurnState
from services.runtime.ai.llm_service import LLMService

TENANT = "fptshop"
OWNER = "finance.lead"
QUESTION = "Bước “gộp ca” chưa dựng được — anh chị cho biết cột mã ca nhé."


def _spec(sid: str, name: str, skill_type: str, mission: str) -> dict:
    return {"skill_id": sid, "name": name, "skill_type": skill_type, "mission": mission,
            "inputs": [], "outputs": [{"name": f"{sid}_out", "type": "table"}],
            "operations": [{"id": f"op_{sid}", "kind": "fetch", "params": {"source": "upload"}}],
            "acceptance_criteria": [],
            "code_gen": {"escape_hatch": False, "custom_python": None}, "version": 1}


def _card(sid: str, name: str, skill_type: str, mission: str) -> dict:
    return {"id": sid, "name": name, "skill_type": skill_type, "mission": mission,
            "skill_spec": _spec(sid, name, skill_type, mission)}


PROPOSAL = {
    "skills": [_card("s1", "An Giang", "form_upload", "Nhận tệp lịch làm việc."),
               _card("s2", "An Long", "report", "Xuất file kết quả.")],
    "new_types_needed": [],
    "rule_questions": [
        {"op_index": 1, "kind": "transform", "question": QUESTION, "rule": "gộp ca"},
        {"op_index": 2, "kind": "transform", "question": "chỉ là ghi chú", "blocking": False},
        {"op_index": 3, "kind": "transform", "question": "danh sách", "map_step_id": "m1"},
    ],
}


# ── helper ───────────────────────────────────────────────────────────────────


def test_team_steps_follow_proposal_order_with_vietnamese_kind_labels():
    steps = cbs.team_steps({"skills": [
        {"name": " An  Giang ", "mission": "Nhận tệp", "skill_type": "form_upload"},
        {"name": "An Long", "mission": "", "skill_type": "something_new"},
        "not a card"]})
    assert steps == [{"name": "An Giang", "mission": "Nhận tệp", "kind_label": "Nhận file"},
                     {"name": "An Long", "mission": "", "kind_label": "Việc khác"}]
    assert cbs.team_steps(None) == []


def test_open_questions_use_the_activation_gate_rule():
    """Only the blocking cards (no note, no map list question) — plus pending nodes."""
    graph = {"nodes": [{"id": "p1", "type": "pending", "question": "Nút chờ hỏi gì?"}]}
    assert cbs.open_questions(PROPOSAL) == [QUESTION]
    assert cbs.open_questions(PROPOSAL, graph) == [QUESTION, "Nút chờ hỏi gì?"]


def test_summary_states_the_real_count_names_and_open_steps():
    steps = cbs.team_steps(PROPOSAL)
    text = cbs.build_summary_vi(steps, [QUESTION])
    assert text.startswith("Mình đã dựng đội gồm 2 bước:")
    assert "1. An Giang (Nhận file) — Nhận tệp lịch làm việc." in text
    assert "2. An Long (Lập báo cáo) — Xuất file kết quả." in text
    assert "Còn 1 bước chưa dựng được" in text and QUESTION in text
    assert "chưa dựng được" not in cbs.build_summary_vi(steps, [])


def test_no_stored_team_sets_no_summary():
    """A v2 clarify answer may patch the process without a team: nothing to describe."""
    state = TurnState()
    assert cbs.record_build(state, None) == {"steps": [], "open_questions": []}
    assert state.build_summary == ""


# ── v1 agentic loop (scripted LLM) ───────────────────────────────────────────


def text_evt(t: str) -> dict:
    return {"type": "text", "text": t}


def tool_block(name: str, tool_input: dict, block_id: str) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name=name, input=tool_input, id=block_id)


def final_evt(stop_reason: str = "end_turn", content: list | None = None) -> dict:
    msg = SimpleNamespace(content=content or [], stop_reason=stop_reason)
    return {"type": "final", "message": msg, "mock": False, "model": "m",
            "usage": {"input_tokens": 1, "output_tokens": 1}, "latency_ms": 1.0,
            "cost_usd": 0.0, "text": "", "stop_reason": stop_reason}


class ScriptedLLM:
    def __init__(self, rounds: list):
        self.rounds = list(rounds)
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> None:
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 - bound to LLMService
            outer.calls.append(kwargs)
            return iter(outer.rounds[min(len(outer.calls) - 1, len(outer.rounds) - 1)])

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture()
def chat_session():
    from services.api.teams_session_store import get_teams_session_store, reset_store
    reset_store()
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner=OWNER, name="Sắp ca")
    yield store, sid
    reset_store()


def _stub_composer(monkeypatch) -> None:
    import services.runtime.ai.orchestration_designer as od
    import services.runtime.ai.team_composer as tc

    monkeypatch.setattr(tc, "propose_team", lambda a, **kw: {"ok": True, "data": PROPOSAL})
    monkeypatch.setattr(od, "design_orchestration", lambda tp, a, **kw: {"ok": True, "data": {
        "graph": {"nodes": [{"id": "s1", "data": {}}, {"id": "s2", "data": {}}],
                  "edges": [{"source": "s1", "target": "s2"}], "parallel_groups": []}}})


ANALYSIS = {"domain_detected": "ops", "confidence": 0.9,
            "data_sources": [{"name": "lich.xlsx", "role": "input"}],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "summary": "Chuyển lịch ngang sang dọc"}


def test_build_turn_reply_is_the_persisted_team_not_the_models_claim(monkeypatch,
                                                                     chat_session):
    store, sid = chat_session
    _stub_composer(monkeypatch)
    llm = ScriptedLLM([
        [text_evt("Mình đã hiểu yêu cầu."), final_evt("tool_use", content=[tool_block(
            "submit_refined_analysis", {"analysis": ANALYSIS, "reply": "Ghi nhận."}, "tu_a")])],
        [text_evt("Mình dựng 3 bước nhé."), final_evt("tool_use", content=[tool_block(
            "build_team", {"reply": "Đội gồm 3 bước: An Đọc File, An Chuyển Đổi, An Báo Cáo."},
            "tu_b")])],
        [text_evt("Mình đã dựng xong đội 3 bước: An Đọc File, An Chuyển Đổi, An Báo Cáo."),
         final_evt("end_turn")],
    ])
    llm.install(monkeypatch)

    events = list(run_chat_turn(sid, TENANT, "đúng rồi", phase="recruit", actor=OWNER))

    done = events[-1]
    assert done["event"] == "done"
    reply = done["data"]["reply"]
    assert reply.startswith("Mình đã hiểu yêu cầu.")          # text before the build round
    assert "gồm 2 bước" in reply and "An Giang" in reply and "An Long" in reply
    assert QUESTION in reply
    assert "3 bước" not in reply and "An Chuyển Đổi" not in reply
    # The model READS the stored team in the build_team tool_result (not just a count).
    result = json.loads(llm.calls[2]["user_prompt"][0]["content"])
    assert [s["name"] for s in result["steps"]] == ["An Giang", "An Long"]
    assert result["open_questions"] == [QUESTION]
    assert result["skill_count"] == 2


def test_turn_without_build_keeps_the_models_prose(monkeypatch, chat_session):
    _store, sid = chat_session
    ScriptedLLM([[text_evt("Chào anh chị."), final_evt("end_turn")]]).install(monkeypatch)
    events = list(run_chat_turn(sid, TENANT, "xin chào", actor=OWNER))
    assert events[-1]["data"]["reply"] == "Chào anh chị."


# ── v2 door ──────────────────────────────────────────────────────────────────


class _Store:
    def __init__(self, session: dict):
        self.session, self.version = session, 1

    def draft_version(self, _sid: str) -> int:
        return self.version

    def get(self, _sid: str) -> dict:
        return self.session


def test_v2_build_reads_the_team_from_the_persisted_session(monkeypatch):
    from services.runtime.ai import chat_worker_tools, chat_worker_v2

    sess = {"session_id": "ts_1", "tenant_id": TENANT, "compose_version": "v2"}
    store = _Store(sess)

    def fake_propose(session, *, tenant_id, locale):
        # The composer persists the team; its RESPONSE shape is not the stored row.
        store.session = {**sess, "team_proposal": PROPOSAL, "current_graph": {"nodes": []}}
        store.version = 2
        return {"skills": [{"name": "response-only"}]}

    monkeypatch.setattr(chat_worker_v2, "session_compose_version", lambda _s: "v2")
    monkeypatch.setattr(chat_worker_v2, "v2_propose_for", lambda _s: fake_propose)
    monkeypatch.setattr(chat_worker_tools, "_audit_mutation", lambda *a, **k: None)
    state = TurnState(actor=OWNER)

    out, is_error = chat_worker_v2.exec_build_team_v2(
        {"reply": "Đội gồm 3 bước."}, sess, store=store, state=state)

    assert is_error is False
    assert [s["name"] for s in out["steps"]] == ["An Giang", "An Long"]
    assert out["open_questions"] == [QUESTION]
    assert "gồm 2 bước" in state.build_summary
    assert state.tool_reply == ""   # the model's pre-written reply is no longer used
