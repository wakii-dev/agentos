"""teams-unified-flow (R-11 / R-13) — persistent chat assistant + funnel telemetry (BE).

Spec: docs/specs/teams-unified-flow.html. Supersedes the W2.5 conversational-vs-wizard
entry-mode fork (teams-new-ai-native-redesign Nấc 3), which is REMOVED:
  * R-11: chat is a PERSISTENT ASSISTANT at every step — it ALWAYS exposes the
    ask_user interview + build_team (compose + orchestrate) tools, not gated by an
    entry mode. The agent can interview via ask_user (turn-ending + a dedicated
    ``ask_user`` SSE event {question, options?, turn_id}) THEN drive
    submit_refined_analysis + build_team, emitting ``draft_updated`` so the canvas
    shows the proposed team live.
  * R-13: POST /v1/teams/{sid}/telemetry records an audit row + increments the
    teams_phase_transitions_total counter (+ time-to-value histogram), tagged by the
    step-1 ``input_type`` (text/upload/both) — NOT the retired entry_mode.

All deterministic — agentic tests drive a scripted LLM (no API/network); route
tests run under LLM_MOCK=1.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.runtime.ai.chat_agent import run_chat_turn
from services.runtime.ai.chat_agent_tools import BUILD_TEAM_TOOL
from services.runtime.ai.llm_service import LLMService
from services.runtime.ai.platform_context import CHAT_TOOLS

TENANT = "fptshop"  # finance.lead's chain claim (SEED_USERS)
OWNER = "finance.lead"


# ════════════════════════════════════════════════════════════════════════════
#  Part A — agentic loop (scripted LLM, no network)
# ════════════════════════════════════════════════════════════════════════════


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    """Force the real (scripted) path; mock-mode is opted into per-test."""
    monkeypatch.delenv("LLM_MOCK", raising=False)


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
    """Replaces LLMService.complete_stream with a per-call script (mirrors the
    harness in test_chat_agent.py)."""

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


def _full_analysis(summary: str) -> dict:
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "hoadon.xlsx", "role": "input"}],
        "business_rules": [], "decision_points": [], "human_gates": [],
        "summary": summary,
    }


@pytest.fixture()
def chat_session():
    """In-memory session (the unified flow — no entry mode), no proposal yet."""
    from services.api.teams_session_store import get_teams_session_store, reset_store
    reset_store()
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner=OWNER, name="Đội tạo bằng trợ lý")
    yield store, sid
    reset_store()


def collect(gen) -> list[dict]:
    return list(gen)


def events_of(events: list[dict], name: str) -> list[dict]:
    return [e for e in events if e["event"] == name]


def test_create_session_has_no_entry_mode():
    """teams-unified-flow R-01: the entry-mode fork is gone — create_session takes no
    mode and the session blob carries no entry_mode field."""
    import inspect

    from services.api.teams_session_store import get_teams_session_store, reset_store
    reset_store()
    store = get_teams_session_store()
    sig = inspect.signature(store.create_session)
    assert "entry_mode" not in sig.parameters
    sid = store.create_session(TENANT, owner=OWNER, name="w")
    assert "entry_mode" not in store.get(sid)
    reset_store()


def test_ask_user_tool_registered_in_toolbox():
    """ask_user is part of the shared chat toolbox (CHAT_TOOLS)."""
    names = {t["name"] for t in CHAT_TOOLS}
    assert "ask_user" in names
    ask = next(t for t in CHAT_TOOLS if t["name"] == "ask_user")
    assert "question" in ask["input_schema"]["properties"]


def test_build_team_tool_always_exposed(monkeypatch):
    """teams-unified-flow R-11: the persistent assistant ALWAYS exposes build_team
    (compose + orchestrate) — no entry-mode gate — alongside the base tools."""
    seen: dict[str, list[str]] = {}

    def fake_complete_stream(self, **kwargs):  # noqa: ANN001
        seen["tool_names"] = [t["name"] for t in kwargs.get("tools", [])]
        return iter([text_evt("ok"), final_evt("end_turn")])

    monkeypatch.setattr(LLMService, "complete_stream", fake_complete_stream)

    collect(run_chat_turn("ts_x", TENANT, "chào"))
    assert "build_team" in seen["tool_names"]
    assert seen["tool_names"][0] != "build_team"  # base tools still present first


def test_ask_user_emits_event_and_ends_turn(monkeypatch):
    """R-11 contract: ask_user → a dedicated SSE event {question, options?,
    turn_id} AND the turn ends (no further LLM round, no server-side execution)."""
    llm = ScriptedLLM([
        [text_evt("Để mình hỏi thêm: "), final_evt("tool_use", content=[
            text_block("Để mình hỏi thêm: "),
            tool_block("ask_user", {
                "question": "Bạn cần đối soát theo nguồn dữ liệu nào?",
                "suggested_replies": ["Cổng CQT", "File Excel"],
            })])],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "tạo đội đối soát",
                                   turn_id="trn_ask"))

    asks = events_of(events, "ask_user")
    assert len(asks) == 1
    data = asks[0]["data"]
    assert data["question"] == "Bạn cần đối soát theo nguồn dữ liệu nào?"
    assert data["options"] == ["Cổng CQT", "File Excel"]
    assert data["turn_id"] == "trn_ask"
    # Turn ended: only ONE LLM round, no tool_call event, ask_user before done.
    assert len(llm.calls) == 1
    assert events_of(events, "tool_call") == []
    assert events[-1]["event"] == "done"
    assert [e["event"] for e in events].index("ask_user") < len(events) - 1
    # chips also ride the done envelope (legacy consumers).
    done = events[-1]["data"]
    assert done["clarifying_questions"] == ["Bạn cần đối soát theo nguồn dữ liệu nào?"]
    assert done["suggested_replies"] == ["Cổng CQT", "File Excel"]
    # The question text MUST survive into done.reply: the assistant transcript
    # row is built from it, and the NEXT turn's model history needs the question
    # (the FE aborts the stream on ask_user, so the reply is the only carrier).
    assert "Bạn cần đối soát theo nguồn dữ liệu nào?" in done["reply"]


def test_ask_user_drains_to_done_after_client_abort(monkeypatch):
    """The FE aborts the stream as soon as ask_user arrives — the route must keep
    draining the engine (silently) so the `done` persistence (assistant transcript
    row + audit) still lands. Drives _chat_event_stream with a request that reports
    disconnected right after the ask_user frame."""
    import asyncio

    from services.api.routes_teams_chat import _chat_event_stream

    def engine_events():
        yield {"event": "ask_user", "data": {"question": "Nguồn nào?", "turn_id": "trn_d"}}
        yield {"event": "done", "data": {
            "reply": "Nguồn nào?", "analysis_changed": False,
            "suggested_replies": [], "clarifying_questions": ["Nguồn nào?"],
            "mock": False, "turn_id": "trn_d",
        }}

    class FakeRequest:
        def __init__(self):
            self.calls = 0

        async def is_disconnected(self):
            self.calls += 1
            return self.calls > 1  # connected for the first frame, gone after

    persisted: list[dict] = []
    import services.api.routes_teams_chat as rtc_mod
    monkeypatch.setattr(
        rtc_mod, "_persist_assistant_turn",
        lambda *a, **kw: persisted.append({"args": a, "kwargs": kw}),
    )

    async def drive():
        frames = []
        agen = _chat_event_stream(
            engine_events(), FakeRequest(),
            session_id="ts_x", tenant_id=TENANT,
            p=SimpleNamespace(username=OWNER), phase="recruit",
            turn_id="trn_d", mock=False,
        )
        async for frame in agen:
            frames.append(frame)
        return frames

    frames = asyncio.run(drive())
    # The ask_user frame went out; the done frame did NOT (client gone) …
    assert any("event: ask_user" in f for f in frames)
    assert not any("event: done" in f for f in frames)
    # … but the assistant row + audit were still persisted.
    assert len(persisted) == 1


def test_ask_user_accepts_options_alias(monkeypatch):
    """The model may emit `options` instead of `suggested_replies` — both map to
    the SSE `options` field."""
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block("ask_user", {
            "question": "Chạy theo lịch nào?",
            "options": ["Hàng ngày", "Hàng tuần"],
        })])],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn("ts_x", TENANT, "lịch chạy"))
    assert events_of(events, "ask_user")[0]["data"]["options"] == ["Hàng ngày", "Hàng tuần"]


def test_assistant_orchestration_reaches_propose(monkeypatch, chat_session):
    """R-11 end-to-end (scripted): interview → submit_refined_analysis →
    build_team composes + orchestrates the team and emits draft_updated; the
    proposed team lands on the session (canvas SoT)."""
    store, sid = chat_session
    analysis = _full_analysis("Đối soát hoá đơn theo tuần")

    # Stub the heavy composition functions so the test is deterministic + fast,
    # while still exercising the REAL build_team executor wiring (persist + event).
    import services.runtime.ai.chat_agent_tools as cat
    # teams-wizard-coherence P2b: the REAL propose_team returns op-derived agents that
    # EMBED their agent_spec (deterministic composer). _exec_build_team extracts that flat
    # agent_specs SoT and fail-loud (COMPOSE_FAILED) when it is empty — so the stub MUST
    # embed a spec to faithfully mirror the contract (an agent_spec-less proposal is a shape
    # the real composer never emits).
    proposal = {"agents": [{"id": "a1", "name": "An Quang", "archetype": "fetch",
                            "mission": "Tải hoá đơn",
                            "agent_spec": {"agent_id": "a1", "name": "An Quang",
                                           "archetype": "fetch", "mission": "Tải hoá đơn",
                                           "inputs": [], "outputs": [{"name": "a1_out", "type": "table"}],
                                           "operations": [{"id": "op_a1", "kind": "fetch",
                                                           "params": {"source": "upload"}}],
                                           "acceptance_criteria": [],
                                           "code_gen": {"escape_hatch": False, "custom_python": None},
                                           "version": 1}}],
                "new_types_needed": [],
                "orchestration": {"edges": [], "parallel_groups": []}}
    monkeypatch.setattr(cat, "_exec_build_team", cat._exec_build_team)  # keep real
    import services.runtime.ai.team_composer as tc
    import services.runtime.ai.orchestration_designer as od
    monkeypatch.setattr(tc, "propose_team",
                        lambda a, **kw: {"ok": True, "data": proposal})
    # Designer labels nodes by TASK text (its real behaviour) — build_team must
    # relabel with the persona name via the shared helper (parity with /propose).
    monkeypatch.setattr(od, "design_orchestration",
                        lambda tp, a, **kw: {"ok": True, "data": {"graph": {
                            "nodes": [{"id": "a1", "data": {"label": "Tải hoá đơn từ cổng"}}],
                            "edges": [], "parallel_groups": []}}})

    llm = ScriptedLLM([
        # Round 1: record the analysis.
        [final_evt("tool_use", content=[tool_block(
            "submit_refined_analysis",
            {"analysis": analysis, "reply": "Đã ghi nhận phân tích."}, "tu_a")])],
        # Round 2: build the team.
        [final_evt("tool_use", content=[tool_block(
            "build_team", {"reply": "Đã dựng đội gồm 1 agent."}, "tu_b")])],
        # Round 3: closing summary.
        [text_evt("Đội của bạn đã sẵn sàng."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)

    events = collect(run_chat_turn(sid, TENANT, "tạo đội đối soát hoá đơn",
                                   phase="recruit", actor=OWNER))

    # build_team executed and emitted a draft_updated for team_proposal + graph.
    tool_names = [e["data"]["name"] for e in events_of(events, "tool_call")]
    assert "submit_refined_analysis" in tool_names
    assert "build_team" in tool_names
    drafts = events_of(events, "draft_updated")
    assert any("team_proposal" in d["data"]["fields"] for d in drafts)
    # The proposed team + graph persisted on the session (canvas SoT).
    sess = store.get(sid)
    assert sess["team_proposal"]["agents"][0]["id"] == "a1"
    assert sess["current_graph"]["nodes"][0]["id"] == "a1"
    # Persona relabel (shared with /propose): node shows "An Quang", task → desc.
    node_data = sess["current_graph"]["nodes"][0]["data"]
    assert node_data["label"] == "An Quang"
    assert node_data["desc"] == "Tải hoá đơn từ cổng"
    # Propose-idempotency hash stamped → the wizard's next POST /propose
    # short-circuits to THIS chat-built team instead of recomposing a new one.
    from services.api.routes_teams import _analysis_input_hash
    assert sess["proposal_input_hash"] == _analysis_input_hash(sess["analysis"])
    assert events[-1]["event"] == "done"


def test_build_team_without_analysis_is_tool_error(monkeypatch, chat_session):
    """build_team before an analysis exists comes back as an error tool_result
    (the model fixes its order) and never crashes the turn."""
    store, sid = chat_session  # fresh session: analysis is None
    llm = ScriptedLLM([
        [final_evt("tool_use", content=[tool_block("build_team", {}, "tu_b")])],
        [text_evt("Xin lỗi, cần phân tích trước."), final_evt("end_turn")],
    ])
    llm.install(monkeypatch)
    events = collect(run_chat_turn(sid, TENANT, "dựng đội đi", actor=OWNER))
    results = llm.calls[1]["user_prompt"]
    assert results[0]["is_error"] is True
    assert "NO_ANALYSIS" in results[0]["content"]
    assert store.get(sid)["team_proposal"] is None
    assert events[-1]["event"] == "done"


def test_build_team_tool_schema_shape():
    """build_team is a well-formed Anthropic tool definition."""
    assert BUILD_TEAM_TOOL["name"] == "build_team"
    assert "description" in BUILD_TEAM_TOOL
    assert BUILD_TEAM_TOOL["input_schema"]["type"] == "object"


# ════════════════════════════════════════════════════════════════════════════
#  Part B — telemetry endpoint + input_type HTTP surface (TestClient, LLM_MOCK)
# ════════════════════════════════════════════════════════════════════════════


@pytest.fixture(autouse=True)
def _http_env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits
    from services.api.teams_chat_store import reset_store as reset_chat_store
    from services.api.teams_session_store import reset_store as reset_session_store

    reset_session_store()
    reset_chat_store()
    _reset_rate_limits()

    import services.api.app as app_mod
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c

    reset_session_store()
    reset_chat_store()
    _reset_rate_limits()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def auth_headers_other_tenant(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def session_id() -> str:
    from services.api.teams_session_store import get_teams_session_store
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner=OWNER, name="Đội telemetry")
    store.update(sid, analysis={"summary": "x"}, phase="recruit")
    return sid


def _counter_value(input_type: str, phase: str, event: str) -> float:
    from services.api.teams_telemetry import TEAMS_PHASE_TRANSITIONS
    v = TEAMS_PHASE_TRANSITIONS.labels(
        input_type=input_type, phase=phase, event=event)._value.get()
    return float(v)


class TestCreateFormHasNoEntryMode:
    def test_create_form_ignores_legacy_entry_mode(self, client, auth_headers, monkeypatch):
        """teams-unified-flow R-01: POST /from-requirement no longer accepts an
        entry_mode field; a stray one is harmlessly ignored and the created draft
        carries no entry_mode. The unified flow has no door to persist."""
        monkeypatch.setenv("LLM_MOCK", "1")
        resp = client.post(
            "/v1/teams/from-requirement",
            data={"description": "Đối soát ví điện tử", "name": "Đội form",
                  "entry_mode": "conversational"},  # legacy field — must be ignored
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        sid = resp.json()["data"]["session_id"]
        data = client.get(f"/v1/teams/{sid}", headers=auth_headers).json()["data"]
        assert "entry_mode" not in data

    def test_patch_drops_legacy_entry_mode_field(self, client, auth_headers, session_id):
        """The draft PATCH body no longer declares entry_mode; a legacy client key is
        ignored (never persisted) and the session never gains an entry_mode field —
        the fork is gone, not merely hidden."""
        resp = client.patch(f"/v1/teams/{session_id}",
                            json={"entry_mode": "wizard", "name": "Đổi tên"},
                            headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert data["name"] == "Đổi tên"  # the recognised field applied …
        assert "entry_mode" not in data   # … the legacy field never persisted


class TestTelemetryEndpoint:
    def test_records_audit_and_increments_counter(self, client, auth_headers,
                                                   session_id, monkeypatch):
        before = _counter_value("both", "propose", "complete")
        # Spy on the audit writer (the underlying DB-backed audit store is not
        # available in the unit harness; the write is best-effort, never raising).
        import services.api.routes_teams_chat as rtc_mod
        captured: list[dict] = []
        orig = rtc_mod._record_audit

        def _spy(tenant_id, sid, p, action, phase, *, before_state=None, after_state=None):
            captured.append({"tenant_id": tenant_id, "session_id": sid,
                             "action": action, "phase": phase, "after_state": after_state})
            return orig(tenant_id, sid, p, action, phase,
                        before_state=before_state, after_state=after_state)
        monkeypatch.setattr(rtc_mod, "_record_audit", _spy)

        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "both", "phase": "propose",
                  "event": "complete", "elapsed_seconds": 12.5},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["ok"] is True
        # Counter incremented.
        assert _counter_value("both", "propose", "complete") == before + 1
        # Audit row attempted with the funnel payload.
        tele = [c for c in captured if c["action"] == "teams_telemetry"]
        assert tele, "telemetry must write an audit row"
        after = tele[-1]["after_state"] or {}
        assert after["input_type"] == "both"
        assert after["event"] == "complete"
        assert after["elapsed_seconds"] == 12.5
        assert tele[-1]["session_id"] == session_id
        assert tele[-1]["phase"] == "propose"

    def test_time_to_value_histogram_observed(self, client, auth_headers, session_id):
        from services.api.teams_telemetry import TEAMS_TIME_TO_VALUE
        sample = TEAMS_TIME_TO_VALUE.labels(
            input_type="upload", phase="activate", event="complete")
        before = sample._sum.get()
        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "upload", "phase": "activate",
                  "event": "complete", "elapsed_seconds": 42.0},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert sample._sum.get() == before + 42.0

    def test_invalid_input_type_rejected(self, client, auth_headers, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "telepathy", "phase": "propose", "event": "enter"},
            headers=auth_headers,
        )
        assert resp.status_code == 422
        assert resp.json()["detail"]["fields"]["input_type"] == "invalid"

    def test_invalid_event_rejected(self, client, auth_headers, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "text", "phase": "propose", "event": "boom"},
            headers=auth_headers,
        )
        assert resp.status_code == 422
        assert resp.json()["detail"]["fields"]["event"] == "invalid"

    def test_invalid_phase_rejected(self, client, auth_headers, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "text", "phase": "nope", "event": "enter"},
            headers=auth_headers,
        )
        assert resp.status_code == 422
        assert resp.json()["detail"]["fields"]["phase"] == "invalid"

    def test_requires_auth(self, client, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "text", "phase": "recruit", "event": "enter"},
        )
        assert resp.status_code in (401, 403)

    def test_cross_tenant_denied(self, client, auth_headers_other_tenant, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "text", "phase": "recruit", "event": "enter"},
            headers=auth_headers_other_tenant,
        )
        assert resp.status_code == 403

    def test_unknown_session_404(self, client, auth_headers):
        resp = client.post(
            "/v1/teams/ts_missing/telemetry",
            json={"input_type": "text", "phase": "recruit", "event": "enter"},
            headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_metrics_endpoint_exposes_counter(self, client, auth_headers, session_id):
        """The funnel counter rides the existing shared /metrics registry."""
        client.post(
            f"/v1/teams/{session_id}/telemetry",
            json={"input_type": "text", "phase": "recruit", "event": "enter"},
            headers=auth_headers,
        )
        body = client.get("/metrics").text
        assert "teams_phase_transitions_total" in body
