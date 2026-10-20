"""T-1.2b — agentic tool-use chat loop (teams-new-ai-native-redesign R-01/R-02/R-03/R-08).

Covers the pinned event contract of ``run_chat_turn`` without any real API call:
  * mock-mode end-to-end turn — delta chunks then done(mock=True), grounded on
    the REAL skill_type catalog (AC-1.4)
  * grounding round-trip: get_current_draft tool_result reaches the model with
    PII redacted by the turn's shared TokenMap (R-03 + AC-8.2)
  * apply_draft_operations: happy path persists + emits draft_updated;
    GRAPH_INVALID comes back as a tool_result error and NEVER crashes the turn
  * submit_refined_analysis: persists analysis, snapshots the old one for undo,
    done(analysis_changed=True)
  * ask_user interception (turn-ending, no server-side execution)
  * max-tool-turns budget → final call forced tool_choice none
  * history truncation: last-12 user/assistant rows, first row is user
  * terminal failures surface as event:error (LLM_UNAVAILABLE / REDACTION_LEFTOVER)
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services.runtime.ai import chat_worker
from services.runtime.ai.chat_worker import (
    MAX_HISTORY_MESSAGES,
    MAX_TOOL_TURNS,
    run_chat_turn,
)
from services.runtime.ai.llm_service import LLMService, LLMUnavailableError
from services.runtime.ai.llm_streaming import MOCK_CHUNK_CHARS

TENANT = "fptshop"


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    """Force the real-path default; mock mode is opted into per-test."""
    monkeypatch.delenv("LLM_MOCK", raising=False)


# ── Fake stream plumbing (no API calls) ──────────────────────────────────────


def text_evt(t: str) -> dict:
    return {"type": "text", "text": t}


def text_block(t: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=t)


def tool_block(name: str, tool_input: dict, block_id: str = "tu_1") -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name=name, input=tool_input, id=block_id)


def final_evt(stop_reason: str = "end_turn", content: list | None = None) -> dict:
    msg = SimpleNamespace(content=content or [], stop_reason=stop_reason)
    return {
        "type": "final", "message": msg, "mock": False, "model": "m",
        "usage": {"input_tokens": 1, "output_tokens": 1},
        "latency_ms": 1.0, "cost_usd": 0.0, "text": "", "stop_reason": stop_reason,
    }


class ScriptedLLM:
    """Replaces LLMService.complete_stream with a per-call script.

    ``rounds[i]`` is the event list returned for call i (the last entry repeats
    for any further calls); an Exception entry raises instead. ``calls``
    records every kwargs dict for assertions on history/tool_choice/envelope.
    """

    def __init__(self, rounds: list):
        self.rounds = list(rounds)
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> None:
        outer = self

        def fake_complete_stream(self, **kwargs):  # noqa: ANN001 - bound to LLMService
            outer.calls.append(kwargs)
            idx = min(len(outer.calls) - 1, len(outer.rounds) - 1)
            script = outer.rounds[idx]
            if isinstance(script, Exception):
                raise script
            return iter(script)

        monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)


@pytest.fixture()
def teams_session():
    """A PostgreSQL-backed teams session (the store is PG-only — a non-Postgres DSN
    fails loud at construction) carrying PII in the analysis + a 2-node graph. Needs a
    live test DB (``AGENTOPS_TEST_PG_URL`` via the conftest PG harness); the chat tests
    that mutate through the transactional write door therefore run in the integration
    lane, not the DB-free fast subset."""
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    session_id = store.create_session(TENANT, owner="user1", name="Đội thử")
    store.update(
        session_id,
        phase="orchestrate",
        analysis={
            "domain_detected": "finance",
            "confidence": 0.9,
            "data_sources": [{"name": "hoadon.xlsx", "role": "input"}],
            "business_rules": [],
            "decision_points": [],
            "human_gates": [],
            "summary": "Đối soát hoá đơn cho Nguyễn Văn Tèo",
        },
        team_proposal={
            "skills": [
                {"id": "a1", "name": "An Quang", "skill_type": "fetch",
                 "mission": "Tải hoá đơn", "config_draft": {}},
                {"id": "a2", "name": "An Lọc", "skill_type": "transform",
                 "mission": "Lọc hoá đơn", "config_draft": {}},
            ],
            "new_types_needed": [],
        },
        skill_specs=[
            {"skill_id": "a1", "name": "An Quang", "skill_type": "fetch",
             "mission": "Tải hoá đơn", "operations": []},
            {"skill_id": "a2", "name": "An Lọc", "skill_type": "transform",
             "mission": "Lọc hoá đơn", "operations": []},
        ],
        current_graph={
            "nodes": [
                {"id": "a1", "data": {"config": {}}},
                {"id": "a2", "data": {"config": {}}},
            ],
            "edges": [{"id": "e_a1_a2", "source": "a1", "target": "a2"}],
        },
    )
    return store, session_id


def collect(gen) -> list[dict]:
    return list(gen)


def events_of(events: list[dict], name: str) -> list[dict]:
    return [e for e in events if e["event"] == name]


# ── 1. Mock mode (AC-1.4) ────────────────────────────────────────────────────


def test_mock_turn_event_order_and_grounding():
    events = collect(run_chat_turn("ts_x", TENANT, "Hệ thống làm được gì?", mock=True))
    assert [e["event"] for e in events[:-1]] == ["delta"] * (len(events) - 1)
    assert events[-1]["event"] == "done"
    done = events[-1]["data"]
    reply = "".join(e["data"]["text"] for e in events[:-1])
    assert done["reply"] == reply
    assert done["mock"] is True
    assert done["analysis_changed"] is False
    assert done["turn_id"].startswith("trn_")
    # Deterministic chunking straight from the mock stream engine.
    assert all(len(e["data"]["text"]) <= MOCK_CHUNK_CHARS for e in events[:-1])
    # Grounded on the REAL catalog: the skill_type COUNT + real VN display names.
    # Assert the LIVE count (data-driven), not a frozen literal — the skill_type
    # roster grows over time (e.g. the "Chuẩn hoá dữ liệu" normalize persona took it
    # 13→14), and a hardcoded number silently goes stale and reds the suite.
    assert "loại kỹ năng" in reply
    from services.runtime.ai.platform_context import _load_skill_types
    names = [t["display_name"] for t in _load_skill_types()]
    assert str(len(names)) in reply
    assert any(n in reply for n in names)


def test_mock_turn_respects_explicit_turn_id():
    events = collect(run_chat_turn("ts_x", TENANT, "hi", mock=True, turn_id="trn_pin"))
    assert events[-1]["data"]["turn_id"] == "trn_pin"


# ── 2. Plain streaming turn ──────────────────────────────────────────────────


def test_text_turn_streams_deltas_then_done(monkeypatch):
    llm = ScriptedLLM([[text_evt("Xin chào "), text_evt("anh!"), final_evt("end_turn")]])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "chào", turn_id="trn_t1"))
    assert [e["event"] for e in events] == ["delta", "delta", "done"]
    done = events[-1]["data"]
    assert done == {
        "reply": "Xin chào anh!", "analysis_changed": False,
        "suggested_replies": [], "clarifying_questions": [],
        "mock": False, "turn_id": "trn_t1",
    }
    # Single LLM round, no tools executed.
    assert len(llm.calls) == 1
    assert llm.calls[0]["feature"] == chat_worker.CHAT_FEATURE


def test_user_message_pii_redacted_and_reply_restored(monkeypatch):
    """Envelope carries sentinels, the streamed echo is restored (AC-8.2)."""
    llm = ScriptedLLM([[text_evt("Đã ghi nhận «NAME_1»."), final_evt("end_turn")]])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "Khách là Nguyễn Văn Tèo nhé"))
    envelope = json.loads(llm.calls[0]["user_prompt"])
    assert "Nguyễn Văn Tèo" not in envelope["user_message"]
    assert "«NAME_1»" in envelope["user_message"]
    reply = events[-1]["data"]["reply"]
    assert "Nguyễn Văn Tèo" in reply
    assert "«NAME_1»" not in reply


# ── 3. Grounding tool round — get_current_draft (R-03) ───────────────────────


def test_get_current_draft_tool_round_redacts_pii(monkeypatch, teams_session):
    _store, session_id = teams_session
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block("get_current_draft", {})])],
        [text_evt("Đội đang ở bước phối hợp."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đội của tôi thế nào?"))

    tool_calls = events_of(events, "tool_call")
    assert tool_calls == [{"event": "tool_call", "data": {
        "name": "get_current_draft", "summary_vi": "Đọc bản nháp đội hiện tại"}}]
    assert events[-1]["event"] == "done"

    # Round 2 received ONE tool_result user message with the draft projection —
    # PII from the stored analysis is masked by the shared turn map.
    second = llm.calls[1]
    results = second["user_prompt"]
    assert isinstance(results, list) and results[0]["type"] == "tool_result"
    content = results[0]["content"]
    payload = json.loads(content)
    assert payload["phase"] == "orchestrate"
    # Blanket draft redaction: skill display NAMES mask too (user content can
    # interleave), but skill_id/skill_type stay raw so operations keep working.
    assert payload["skills"][0]["id"] == "a1"
    assert payload["skills"][0]["skill_type"] == "fetch"
    assert payload["skills"][0]["name"].startswith("«NAME_")
    assert "An Quang" not in content
    assert "Nguyễn Văn Tèo" not in content
    assert "«NAME_" in content
    assert "is_error" not in results[0]
    # The transcript grew correctly: envelope user msg + assistant tool_use.
    assert second["history"][-1]["role"] == "assistant"
    assert second["history"][-2]["role"] == "user"


def test_unknown_session_tool_round_is_error_not_crash(monkeypatch):
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block("get_current_draft", {})])],
        [text_evt("Chưa có phiên."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_missing", TENANT, "draft?"))
    results = llm.calls[1]["user_prompt"]
    assert results[0]["is_error"] is True
    assert "SESSION_NOT_FOUND" in results[0]["content"]
    assert events[-1]["event"] == "done"


# ── 4. apply_draft_operations ────────────────────────────────────────────────


def test_apply_draft_operations_happy_path(monkeypatch, teams_session):
    store, session_id = teams_session
    op = {"type": "update_config", "skill_id": "a1", "path": "limit", "value": 5}
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "apply_draft_operations",
            {"operations": [op], "summary_vi": "Đặt giới hạn cho An Quang"})])],
        [text_evt("Đã cập nhật cấu hình."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đặt limit 5 cho a1",
                                   phase="orchestrate", actor="user1"))

    # tool_call carries the model's own summary_vi.
    assert events_of(events, "tool_call")[0]["data"]["summary_vi"] == "Đặt giới hạn cho An Quang"
    # draft_updated fired with the bumped per-session version.
    updated = events_of(events, "draft_updated")
    assert len(updated) == 1
    assert updated[0]["data"]["fields"] == [
        "current_graph", "skill_specs", "team_proposal", "trial_status"]
    assert updated[0]["data"]["version"] == 1
    # Graph persisted (fail-closed gate passed).
    sess = store.get(session_id)
    node = next(n for n in sess["current_graph"]["nodes"] if n["id"] == "a1")
    assert node["data"]["config"]["limit"] == 5
    assert sess["draft_version"] == 1
    # Success tool_result back to the model.
    results = llm.calls[1]["user_prompt"]
    assert "is_error" not in results[0]
    assert json.loads(results[0]["content"])["ok"] is True
    assert events[-1]["event"] == "done"


def test_apply_graph_invalid_is_tool_error_not_crash(monkeypatch, teams_session):
    """GRAPH_INVALID → tool_result error the model can repair; store untouched."""
    store, session_id = teams_session
    before_graph = store.get(session_id)["current_graph"]

    from services.runtime.ai import directive_engine
    monkeypatch.setattr(directive_engine, "validate_graph",
                        lambda graph: ["Graph contains a cycle"])

    op = {"type": "update_config", "skill_id": "a1", "path": "x", "value": 1}
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "apply_draft_operations", {"operations": [op]})])],
        [text_evt("Xin lỗi, thao tác không hợp lệ."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "sửa đồ thị"))

    # No crash, no draft_updated, graph unchanged (fail-closed).
    assert events_of(events, "draft_updated") == []
    sess = store.get(session_id)
    assert sess["current_graph"] == before_graph
    assert "draft_version" not in sess
    # The validation errors went back to the model as an error tool_result.
    results = llm.calls[1]["user_prompt"]
    assert results[0]["is_error"] is True
    assert "GRAPH_INVALID" in results[0]["content"]
    assert "Graph contains a cycle" in results[0]["content"]
    assert events[-1]["event"] == "done"


def test_edit_skill_operations_uses_spec_path_and_emits_receipt(monkeypatch, teams_session):
    store, session_id = teams_session
    full_spec = {
        "skill_id": "a2", "name": "An Lọc", "skill_type": "transform",
        "mission": "Lọc hoá đơn", "inputs": [],
        "outputs": [{"name": "a2_out", "type": "table"}],
        "operations": [{"id": "op_1", "kind": "transform",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "version": 1,
    }
    current = store.get(session_id)
    specs = [current["skill_specs"][0], full_spec]
    proposal = current["team_proposal"]
    proposal["skills"][1]["skill_spec"] = full_spec
    store.update(session_id, skill_specs=specs, team_proposal=proposal)
    operations = [{"id": "op_1", "kind": "transform",
                   "params": {"rules": [{"type": "drop_rows", "predicate": "expr: False"}]}}]
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "edit_skill_operations", {"skill_id": "a2", "operations": operations})])],
        [text_evt("Đã cập nhật bước lọc."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đổi điều kiện lọc"))
    saved = next(s for s in store.get(session_id)["skill_specs"] if s["skill_id"] == "a2")
    assert saved["operations"] == operations
    assert events[-1]["data"]["mutation_receipts"][-1]["target"] == "a2"
    assert events[-1]["data"]["reply"].startswith("Đã cập nhật bước lọc.\n\nLưu ý:")  # R-6


def test_requirement_change_is_one_atomic_receipt_across_all_lanes(monkeypatch, teams_session):
    """R-16/T-13: intent, structured intake and built skill ops commit once."""
    from copy import deepcopy
    from services.runtime.ai.intake_schema import example

    store, session_id = teams_session
    full_spec = {
        "skill_id": "a2", "name": "An Lọc", "skill_type": "transform",
        "mission": "Lọc hoá đơn", "inputs": [],
        "outputs": [{"name": "a2_out", "type": "table"}],
        "operations": [{"id": "op_1", "kind": "transform",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "version": 1,
    }
    intake = example()
    current = store.get(session_id)
    proposal = current["team_proposal"]
    proposal["skills"][1]["skill_spec"] = full_spec
    store.update(
        session_id,
        skill_specs=[current["skill_specs"][0], full_spec],
        team_proposal=proposal,
        intake_spec={"intake": intake},
    )

    new_analysis = _full_analysis("Đối soát với điều kiện đã đổi")
    new_analysis["business_rules"] = [
        {"id": "br_1", "condition": "chênh lệch bằng 0", "action": "giữ dòng"},
    ]
    next_transform = deepcopy(intake["transforms"][3])
    next_transform["params"]["conditions"][0]["op"] = "=="
    operations = [{"id": "op_1", "kind": "transform",
                   "params": {"rules": [{"type": "keep_rows", "match": "all",
                              "conditions": [{"op": "==", "value": "0", "column": "CL"}]}]}}]
    before_version = int(store.get(session_id).get("draft_version") or 0)
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "apply_requirement_change",
            {
                "analysis": new_analysis,
                "intake_transform_edits": [
                    {"transform_index": 3, "transform": next_transform},
                ],
                "skill_operation_edits": [
                    {"skill_id": "a2", "operations": operations},
                ],
                "reply": "Đã đồng bộ yêu cầu và công thức.",
            },
        )])],
        [text_evt("Đã cập nhật cả yêu cầu và công thức."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(
        session_id, TENANT, "đổi điều kiện chênh lệch thành bằng 0",
        phase="recruit", actor="user1",
    ))

    sess = store.get(session_id)
    assert sess["analysis"]["business_rules"][0]["condition"] == "chênh lệch bằng 0"
    assert sess["intake_spec"]["intake"]["transforms"][3] == next_transform
    saved = next(spec for spec in sess["skill_specs"] if spec["skill_id"] == "a2")
    assert saved["operations"] == operations
    assert sess["draft_version"] == before_version + 1
    receipts = events[-1]["data"]["mutation_receipts"]
    assert len(receipts) == 1
    assert receipts[0]["action"] == "apply_requirement_change"
    assert set(receipts[0]["changed_fields"]) >= {
        "analysis", "intake_spec", "skill_specs", "team_proposal",
    }
    assert events[-1]["data"]["analysis_changed"] is True


def test_semantic_submit_is_rejected_when_structured_intake_exists(
    monkeypatch, teams_session,
):
    """A legacy two-step model call cannot persist intent without its formula."""
    from copy import deepcopy
    from services.runtime.ai.intake_schema import example

    store, session_id = teams_session
    intake = example()
    before = store.get(session_id)
    store.update(session_id, intake_spec={"intake": intake})
    before = store.get(session_id)
    changed = _full_analysis("Điều kiện nghiệp vụ mới")
    changed["business_rules"] = [
        {"id": "br_2", "condition": "giữ dòng bằng 0", "action": "giữ"},
    ]
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "submit_refined_analysis", {"analysis": changed},
        )])],
        [text_evt("Đã đổi yêu cầu."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đổi điều kiện"))

    result = llm.calls[1]["user_prompt"][0]
    assert result["is_error"] is True
    assert "REQUIREMENT_CHANGE_NEEDS_ATOMIC_TOOL" in result["content"]
    after = store.get(session_id)
    assert after["analysis"] == before["analysis"]
    assert after["intake_spec"] == before["intake_spec"]
    assert after.get("draft_version") == before.get("draft_version")
    assert events[-1]["data"]["reply"].startswith("Mình chưa thực hiện được")


def test_atomic_requirement_change_rolls_back_when_built_lane_edit_missing(
    monkeypatch, teams_session,
):
    """Missing skill edit rejects the whole transaction after intake validation."""
    from copy import deepcopy
    from services.runtime.ai.intake_schema import example

    store, session_id = teams_session
    intake = example()
    store.update(session_id, intake_spec={"intake": intake})
    before = deepcopy(store.get(session_id))
    changed = _full_analysis("Điều kiện nghiệp vụ mới")
    changed["business_rules"] = [
        {"id": "br_2", "condition": "giữ dòng bằng 0", "action": "giữ"},
    ]
    next_transform = deepcopy(intake["transforms"][3])
    next_transform["params"]["conditions"][0]["op"] = "=="
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "apply_requirement_change",
            {
                "analysis": changed,
                "intake_transform_edits": [
                    {"transform_index": 3, "transform": next_transform},
                ],
                "skill_operation_edits": [],
            },
        )])],
        [text_evt("Đã đổi yêu cầu."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đổi điều kiện"))

    after = store.get(session_id)
    assert after["analysis"] == before["analysis"]
    assert after["intake_spec"] == before["intake_spec"]
    assert after["skill_specs"] == before["skill_specs"]
    assert after.get("draft_version") == before.get("draft_version")
    assert events[-1]["data"]["reply"].startswith("Mình chưa thực hiện được")


def test_last_failed_mutation_overrides_success_claim(monkeypatch, teams_session):
    store, session_id = teams_session
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[
            tool_block("submit_refined_analysis", {
                "analysis": _full_analysis("đã đổi intent"), "reply": "đã đổi",
            }, "tu_ok"),
            tool_block("edit_skill_operations", {
                "skill_id": "missing", "operations": [],
            }, "tu_fail"),
        ])],
        [text_evt("Đã làm xong tất cả."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đổi cả hai"))
    assert events[-1]["data"]["reply"].startswith("Mình chưa thực hiện được")
    assert store.get(session_id)["analysis"]["summary"] == "đã đổi intent"


def test_early_failed_mutation_not_masked_by_later_success(monkeypatch, teams_session):
    """P1 fix: a FAILED mutation must not be masked by a LATER success on a DIFFERENT
    target. edit(missing skill) fails FIRST, submit_refined_analysis succeeds LAST —
    the completion guard must STILL report the draft was not fully updated.

    REVERT-FIX DETECTOR: the previous ``mutation_results[-1]`` guard read only the
    LAST outcome (True here) and let the model claim full success — this assert then
    goes red."""
    store, session_id = teams_session
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[
            tool_block("edit_skill_operations",
                       {"skill_id": "missing", "operations": []}, "tu_fail"),
            tool_block("submit_refined_analysis",
                       {"analysis": _full_analysis("intent mới"), "reply": "ok"}, "tu_ok"),
        ])],
        [text_evt("Đã làm xong tất cả."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "sửa skill thiếu rồi đổi phân tích"))
    assert events[-1]["data"]["reply"].startswith("Mình chưa thực hiện được")
    # The later success is NOT rolled back — only the "all done" claim is gated.
    assert store.get(session_id)["analysis"]["summary"] == "intent mới"


def test_same_target_retry_recovers_no_false_caveat(monkeypatch, teams_session):
    """A same-target retry (fail → success) must NOT trip the fail-loud caveat: the
    ledger keys by (action, target) with last-outcome-wins, so a recovered target is
    clean. Guards against over-correcting into 'any failure ever blocks'."""
    store, session_id = teams_session
    from services.runtime.ai import directive_engine
    seen = {"n": 0}

    def flaky_validate(graph):
        seen["n"] += 1
        return ["Graph contains a cycle"] if seen["n"] == 1 else []

    monkeypatch.setattr(directive_engine, "validate_graph", flaky_validate)
    op = {"type": "update_config", "skill_id": "a1", "path": "limit", "value": 5}
    llm = ScriptedLLM([
        # Round 1: apply fails validation (GRAPH_INVALID) — same target "team".
        [final_evt("tool_use", content=[tool_block(
            "apply_draft_operations", {"operations": [op]}, "tu_1")])],
        # Round 2: the SAME target retried, now valid → success.
        [final_evt("tool_use", content=[tool_block(
            "apply_draft_operations", {"operations": [op]}, "tu_2")])],
        [text_evt("Đã cập nhật cấu hình."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "đặt limit", phase="orchestrate"))
    # Retry recovered the same target → the model's success reply stands (no caveat).
    assert events[-1]["data"]["reply"] == "Đã cập nhật cấu hình."
    node = next(n for n in store.get(session_id)["current_graph"]["nodes"] if n["id"] == "a1")
    assert node["data"]["config"]["limit"] == 5


# ── 5. submit_refined_analysis (refine-via-chat) ─────────────────────────────


def _full_analysis(summary: str) -> dict:
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "hoadon.xlsx", "role": "input"}],
        "business_rules": [{"id": "br_1", "condition": "lệch > 1000", "action": "báo"}],
        "decision_points": [], "human_gates": [], "summary": summary,
    }


def test_refine_analysis_persists_snapshot_and_flags_done(monkeypatch, teams_session):
    store, session_id = teams_session
    old_summary = store.get(session_id)["analysis"]["summary"]
    new_analysis = _full_analysis("Đối soát kèm quy tắc lệch")
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "submit_refined_analysis",
            {"analysis": new_analysis, "reply": "Đã thêm quy tắc lệch."})])],
        [text_evt("Đã cập nhật phân tích."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "thêm quy tắc lệch 1000",
                                   phase="recruit", actor="user1"))

    updated = events_of(events, "draft_updated")
    assert len(updated) == 1
    assert updated[0]["data"]["fields"] == ["analysis", "trial_status"]
    assert updated[0]["data"]["version"] == 1
    done = events[-1]["data"]
    assert done["analysis_changed"] is True
    assert done["analysis"]["summary"] == "Đối soát kèm quy tắc lệch"
    assert done["analysis_snapshot"]["fields"]["analysis"]["summary"] == old_summary  # TD-0169
    assert done["reply"] == "Đã cập nhật phân tích."
    # Persisted in the session store (undo snapshot lives in done/chat-store).
    assert store.get(session_id)["analysis"]["summary"] == "Đối soát kèm quy tắc lệch"


def test_refine_analysis_missing_fields_is_tool_error(monkeypatch, teams_session):
    store, session_id = teams_session
    before = store.get(session_id)["analysis"]
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "submit_refined_analysis", {"analysis": {"summary": "thiếu trường"}})])],
        [text_evt("Để tôi thử lại."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "sửa phân tích"))
    results = llm.calls[1]["user_prompt"]
    assert results[0]["is_error"] is True
    assert "ANALYSIS_INVALID" in results[0]["content"]
    assert store.get(session_id)["analysis"] == before
    assert events[-1]["data"]["analysis_changed"] is False


# ── 6. ask_user interception (turn-ending, D-2.5) ────────────────────────────


def test_ask_user_ends_turn_with_chips(monkeypatch):
    llm = ScriptedLLM([
        [text_evt("Cho mình hỏi thêm: "), final_evt("tool_use", content=[
            text_block("Cho mình hỏi thêm: "),
            tool_block("ask_user", {
                "question": "Dữ liệu lấy từ nguồn nào?",
                "suggested_replies": ["Cổng CQT", "File Excel", "API nội bộ"],
            })])],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "tạo đội đối soát"))

    # ask_user NEVER executes server-side and emits no tool_call event.
    assert events_of(events, "tool_call") == []
    assert len(llm.calls) == 1  # turn ended — no follow-up LLM round
    done = events[-1]["data"]
    assert done["clarifying_questions"] == ["Dữ liệu lấy từ nguồn nào?"]
    assert done["suggested_replies"] == ["Cổng CQT", "File Excel", "API nội bộ"]
    # W2.5: the question RIDES the reply (and thus the assistant transcript row) —
    # the FE aborts the stream on ask_user, so the transcript is the only carrier
    # of the question into the next turn's model history (and the resume render).
    assert done["reply"].startswith("Cho mình hỏi thêm:")
    assert done["reply"].endswith("Dữ liệu lấy từ nguồn nào?")


# ── 7. Tool-turn budget ──────────────────────────────────────────────────────


def test_max_tool_turns_forces_text_answer(monkeypatch):
    calls: list[dict] = []

    def fake_complete_stream(self, **kwargs):
        calls.append(kwargs)
        if kwargs.get("tool_choice") == {"type": "none"}:
            return iter([text_evt("Tóm tắt với những gì đã tra cứu."), final_evt("end_turn")])
        return iter([final_evt("tool_use", content=[
            tool_block("list_skill_types", {}, f"tu_{len(calls)}")])])

    monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)
    events = collect(run_chat_turn("ts_x", TENANT, "liệt kê mọi thứ"))

    assert len(calls) == MAX_TOOL_TURNS + 1
    assert all(c["tool_choice"] is None for c in calls[:-1])
    assert calls[-1]["tool_choice"] == {"type": "none"}
    assert len(events_of(events, "tool_call")) == MAX_TOOL_TURNS
    assert events[-1]["event"] == "done"
    assert events[-1]["data"]["reply"] == "Tóm tắt với những gì đã tra cứu."


# ── 8. History window (D-2.2) ────────────────────────────────────────────────


def test_history_truncated_to_last_12_user_assistant(monkeypatch):
    llm = ScriptedLLM([[text_evt("ok"), final_evt("end_turn")]])
    llm.install(monkeypatch)
    history = []
    for i in range(15):
        history.append({"role": "user", "content": f"u{i}", "ts": i, "phase": "", "turn_id": f"t{i}"})
        history.append({"role": "assistant", "content": f"a{i}", "ts": i, "phase": "", "turn_id": f"t{i}"})
    history.append({"role": "tool", "content": "tool row", "ts": 99, "phase": "", "turn_id": "tx"})

    collect(run_chat_turn("ts_x", TENANT, "tiếp", history=history))
    sent = llm.calls[0]["history"]
    assert len(sent) == MAX_HISTORY_MESSAGES
    assert sent[0]["role"] == "user"
    assert all(m["role"] in ("user", "assistant") for m in sent)
    # The window keeps the most recent turns.
    assert sent[-1]["content"] == "a14"
    assert sent[0]["content"] == "u9"


def test_history_window_never_starts_with_assistant(monkeypatch):
    llm = ScriptedLLM([[text_evt("ok"), final_evt("end_turn")]])
    llm.install(monkeypatch)
    # 13 rows starting at a user turn → the 12-window starts on an assistant
    # row, which must be trimmed (Messages API: first message is user).
    history = [{"role": "user", "content": "u0", "ts": 0}]
    for i in range(6):
        history.append({"role": "assistant", "content": f"a{i}", "ts": i})
        history.append({"role": "user", "content": f"u{i + 1}", "ts": i})

    collect(run_chat_turn("ts_x", TENANT, "tiếp", history=history))
    sent = llm.calls[0]["history"]
    assert sent and sent[0]["role"] == "user"
    assert len(sent) <= MAX_HISTORY_MESSAGES


# ── 9. Terminal failures → event:error ───────────────────────────────────────


def test_llm_unavailable_yields_error_event(monkeypatch):
    llm = ScriptedLLM([LLMUnavailableError("LLM unavailable after 3 attempts")])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "chào"))
    assert events == [{"event": "error", "data": {
        "error": "LLM_UNAVAILABLE",
        "message_vi": "Trợ lý AI hiện không phản hồi được — vui lòng thử lại sau.",
    }}]


def test_unresolved_stream_sentinel_yields_error_event(monkeypatch):
    """A COMPLETE sentinel the map cannot resolve fails closed (AC-8.2)."""
    llm = ScriptedLLM([[text_evt("Khách là «NAME_9» nhé."), final_evt("end_turn")]])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "xin chào"))
    assert events[-1]["event"] == "error"
    assert events[-1]["data"]["error"] == "REDACTION_LEFTOVER"
    # The unresolved sentinel itself never reached a delta event.
    assert all("«NAME_9»" not in e["data"].get("text", "")
               for e in events if e["event"] == "delta")


def test_mutating_tool_input_leftover_gate(monkeypatch, teams_session):
    """A paraphrase-broken sentinel inside a MUTATING tool input must never
    reach the store — it comes back as an error tool_result."""
    store, session_id = teams_session
    before_graph = store.get(session_id)["current_graph"]
    op = {"type": "update_config", "skill_id": "a1", "path": "note", "value": "gửi «NAME_7»"}
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block(
            "apply_draft_operations", {"operations": [op]})])],
        [text_evt("Tôi sẽ thử cách khác."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(session_id, TENANT, "ghi chú cho a1"))
    results = llm.calls[1]["user_prompt"]
    assert results[0]["is_error"] is True
    assert "REDACTION_LEFTOVER" in results[0]["content"]
    assert store.get(session_id)["current_graph"] == before_graph
    assert events[-1]["event"] == "done"


# ── 10. Platform content guard wiring (llm-guardrails T-6, R-1/R-3/R-4) ──────
#
# These prove the builder engine REALLY executes the shared guard (not that it
# merely references it): a block changes the OUTCOME, so a silent fail-open (the
# helper allows on a guard-infra fault) would make them red. The guard-model seam
# (``engine._llm_service``) is doubled per direction, overriding conftest's
# suite-wide allow default; the real pooled DB connection + seeded guard_policy
# are exercised.


def _guard_double(monkeypatch, *, on_input='{"label":"allow","category":"none"}',
                  on_output='{"label":"allow","category":"none"}'):
    """Double the guard model with a per-direction verdict (feature guard.input /
    guard.output), overriding the suite-wide allow default + turning Redis off."""
    from services.runtime.ai.guard import engine

    class _Verdict:
        def complete(self, *, feature, **_kwargs):  # noqa: ANN001 — mirrors LLMService
            text = on_output if feature == "guard.output" else on_input
            return SimpleNamespace(text=text, model="guard", provider="openai_compat")

    monkeypatch.setattr(engine, "_llm_service", lambda: _Verdict())
    monkeypatch.setattr(engine, "_redis", lambda: None)


def test_input_guard_blocks_builder_turn(monkeypatch):
    """R-1/R-3: a blocked input ends the builder turn with the NEUTRAL refusal
    (not Tím's voice), before the agentic loop — the composer never runs."""
    from services.runtime.ai.guard import surface_copy

    _guard_double(monkeypatch, on_input='{"label":"block","category":"politics"}')

    def _forbidden(self, **kwargs):  # noqa: ANN001
        raise AssertionError("composer must not run after an input block")

    monkeypatch.setattr(LLMService, "complete_stream", _forbidden)
    events = collect(run_chat_turn("ts_guard_in", TENANT, "Bạn ủng hộ đảng phái nào?"))
    assert [e["event"] for e in events] == ["done"]
    done = events[-1]["data"]
    assert done["reply"] == surface_copy.builder_refusal("politics")
    assert done["analysis_changed"] is False and done["mock"] is False


def test_input_guard_error_returns_builder_busy(monkeypatch):
    """R-11: the guard model erroring (fail-closed default) ⇒ the neutral busy
    line, composer not reached."""
    from services.runtime.ai import chat_worker
    from services.runtime.ai.guard import engine, surface_copy

    def _raise():
        class _Down:
            def complete(self, **_kwargs):
                raise RuntimeError("guard endpoint down")
        return _Down()

    monkeypatch.setattr(engine, "_llm_service", _raise)
    monkeypatch.setattr(engine, "_redis", lambda: None)

    def _forbidden(self, **kwargs):  # noqa: ANN001
        raise AssertionError("composer must not run on a fail-closed guard error")

    monkeypatch.setattr(LLMService, "complete_stream", _forbidden)
    events = collect(chat_worker.run_chat_turn("ts_guard_err", TENANT, "Bạn ủng hộ đảng nào?"))
    assert events[-1]["data"]["reply"] == surface_copy.builder_busy()


def test_output_guard_replaces_builder_reply(monkeypatch):
    """R-4/OQ-3: the builder may stream, but the FINAL reply is still judged — a
    block replaces done.reply with the neutral held-back line (the composer ran)."""
    from services.runtime.ai.guard import surface_copy

    _guard_double(monkeypatch, on_output='{"label":"block","category":"politics"}')
    llm = ScriptedLLM([[text_evt("Chào anh, "), text_evt("đội của anh đây."),
                        final_evt("end_turn")]])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_guard_out", TENANT, "đội của tôi thế nào?"))
    done = events[-1]["data"]
    assert done["reply"] == surface_copy.builder_output_blocked()
    assert len(llm.calls) == 1  # composer ran once; the guard replaced its reply
