"""Tests for T-1.3b — POST /v1/teams/{sid}/chat (SSE) + /chat/undo + chat_history.

Spec: docs/specs/teams-new-ai-native-redesign.html — R-01 (mock stream on the
SAME envelope, AC-1.4), R-02 (transcript persists + hydrates GET, AC-2.1;
chat_turn audit AC-2.3), R-08 (AC-8.3 rate limit; AC-8.1 tokens on the HTTP
response). Runs under LLM_MOCK=1 (deterministic — no API key, no network).
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

TENANT = "fptshop"  # finance.lead's chain claim (SEED_USERS)
OWNER = "finance.lead"


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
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
    """admin.platform is in chain long_chau — cross-tenant for fptshop sessions."""
    resp = client.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def session_id() -> str:
    """A draft session owned by finance.lead with a minimal analysis blob."""
    from services.api.teams_session_store import get_teams_session_store
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner=OWNER, name="Đội thử chat")
    store.update(sid, analysis={"summary": "Đối soát ví điện tử"}, phase="recruit")
    return sid


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    """Parse an SSE body into ordered (event, data) pairs."""
    events: list[tuple[str, dict]] = []
    for block in text.strip().split("\n\n"):
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        if ev is not None:
            events.append((ev, data or {}))
    return events


def _post_chat(client, headers, sid, message="Hệ thống làm được gì?"):
    return client.post(f"/v1/teams/{sid}/chat", json={"message": message}, headers=headers)


# ── Mock-mode stream contract (AC-1.4 / AC-8.1) ──────────────────────────────


class TestChatStream:
    def test_mock_stream_delta_then_done(self, client, auth_headers, session_id):
        resp = _post_chat(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("text/event-stream")

        events = _parse_sse(resp.text)
        kinds = [e for e, _ in events]
        assert kinds.count("done") == 1
        assert kinds[-1] == "done"
        deltas = [d["text"] for e, d in events if e == "delta"]
        assert deltas, "mock stream must emit at least one delta"

        done = events[-1][1]
        # Exactly the pinned contract fields — internal keys are stripped.
        assert set(done.keys()) == {
            "reply", "analysis_changed", "suggested_replies",
            "clarifying_questions", "mock", "turn_id",
        }
        assert done["mock"] is True
        assert done["analysis_changed"] is False
        assert done["turn_id"].startswith("trn_")
        assert done["reply"] == "".join(deltas)

    def test_transcript_persisted_and_hydrates_get_draft(self, client, auth_headers, session_id):
        msg = "Đội này cần thêm agent kiểm tra số liệu"
        resp = _post_chat(client, auth_headers, session_id, message=msg)
        assert resp.status_code == 200
        done = dict(_parse_sse(resp.text))["done"]

        get_resp = client.get(f"/v1/teams/{session_id}", headers=auth_headers)
        assert get_resp.status_code == 200
        history = get_resp.json()["data"]["chat_history"]
        assert len(history) == 2
        user_row, assistant_row = history
        # Contract projection — exactly {role, content, ts, phase, turn_id}.
        for row in history:
            assert set(row.keys()) == {"role", "content", "ts", "phase", "turn_id"}
        assert user_row["role"] == "user"
        assert user_row["content"] == msg
        assert assistant_row["role"] == "assistant"
        assert assistant_row["content"] == done["reply"]
        assert user_row["turn_id"] == assistant_row["turn_id"] == done["turn_id"]
        assert user_row["phase"] == "recruit"

    def test_second_turn_sees_prior_history_window(self, client, auth_headers, session_id):
        assert _post_chat(client, auth_headers, session_id, "câu một").status_code == 200
        assert _post_chat(client, auth_headers, session_id, "câu hai").status_code == 200
        history = client.get(
            f"/v1/teams/{session_id}", headers=auth_headers,
        ).json()["data"]["chat_history"]
        assert [r["role"] for r in history] == ["user", "assistant", "user", "assistant"]
        assert history[2]["content"] == "câu hai"


# ── Auth / tenant / validation gates ─────────────────────────────────────────


class TestChatGates:
    def test_requires_auth(self, client, session_id):
        resp = client.post(f"/v1/teams/{session_id}/chat", json={"message": "hi"})
        assert resp.status_code in (401, 403)

    def test_cross_tenant_denied(self, client, auth_headers_other_tenant, session_id):
        resp = _post_chat(client, auth_headers_other_tenant, session_id)
        assert resp.status_code == 403

    def test_unknown_session_404(self, client, auth_headers):
        resp = _post_chat(client, auth_headers, "ts_does_not_exist")
        assert resp.status_code == 404

    def test_empty_message_422(self, client, auth_headers, session_id):
        resp = _post_chat(client, auth_headers, session_id, message="   ")
        assert resp.status_code == 422

    def test_rate_limit_per_session_429(self, client, auth_headers, session_id, monkeypatch):
        from services.api.config import settings
        monkeypatch.setattr(settings, "teams_chat_session_limit_per_hour", 2, raising=False)
        assert _post_chat(client, auth_headers, session_id).status_code == 200
        assert _post_chat(client, auth_headers, session_id).status_code == 200
        resp = _post_chat(client, auth_headers, session_id)
        assert resp.status_code == 429
        # The blocked turn must NOT leave a transcript row.
        history = client.get(
            f"/v1/teams/{session_id}", headers=auth_headers,
        ).json()["data"]["chat_history"]
        assert len(history) == 4


# ── Internal-key stripping + draft_updated fan-out (faked analysis turn) ─────


class TestAnalysisChangingTurn:
    @pytest.fixture
    def fake_turn(self, monkeypatch):
        """run_chat_turn double: a turn that refined the analysis (the mock LLM
        path never mutates, so the route plumbing is exercised via a fake)."""
        new_analysis = {"summary": "đã chỉnh", "required_sessions": []}
        old_analysis = {"summary": "Đối soát ví điện tử"}

        def _fake(session_id, tenant_id, user_message, history=None,
                  current_analysis=None, phase="", locale="vi", *,
                  actor="", turn_id=None, mock=None):
            yield {"event": "delta", "data": {"text": "Đã cập nhật phân tích."}}
            yield {"event": "tool_call",
                   "data": {"name": "submit_refined_analysis",
                            "summary_vi": "Cập nhật phân tích nghiệp vụ"}}
            yield {"event": "draft_updated", "data": {"fields": ["analysis"], "version": 7}}
            yield {"event": "done", "data": {
                "reply": "Đã cập nhật phân tích.", "analysis_changed": True,
                "suggested_replies": [], "clarifying_questions": [],
                "mock": False, "turn_id": turn_id,
                # Internal keys the route must strip from the SSE frame:
                "analysis": new_analysis, "analysis_snapshot": old_analysis,
            }}

        import services.runtime.ai.chat_agent as chat_agent_mod
        monkeypatch.setattr(chat_agent_mod, "run_chat_turn", _fake)
        return {"new": new_analysis, "old": old_analysis}

    def test_done_strips_internal_keys_and_forwards_draft_updated(
        self, client, auth_headers, session_id, fake_turn,
    ):
        resp = _post_chat(client, auth_headers, session_id, "đổi phân tích")
        assert resp.status_code == 200
        events = _parse_sse(resp.text)
        kinds = [e for e, _ in events]
        assert kinds == ["delta", "tool_call", "draft_updated", "done"]
        done = events[-1][1]
        assert "analysis" not in done and "analysis_snapshot" not in done
        assert done["analysis_changed"] is True

    def test_snapshot_persists_then_undo_restores(self, client, auth_headers, session_id, fake_turn):
        resp = _post_chat(client, auth_headers, session_id, "đổi phân tích")
        assert resp.status_code == 200
        turn_id = dict(_parse_sse(resp.text))["done"]["turn_id"]

        # Simulate the executor's persistence (the fake bypasses chat_agent_tools).
        from services.api.teams_session_store import get_teams_session_store
        store = get_teams_session_store()
        store.update(session_id, analysis=fake_turn["new"], draft_version=7)

        undo = client.post(
            f"/v1/teams/{session_id}/chat/undo",
            json={"turn_id": turn_id}, headers=auth_headers,
        )
        assert undo.status_code == 200, undo.text
        payload = undo.json()
        assert payload["ok"] is True
        assert payload["analysis"] == fake_turn["old"]

        sess = store.get(session_id)
        assert sess["analysis"] == fake_turn["old"]
        assert sess["draft_version"] == 8  # monotonic bump past the fake's 7


# ── Error-turn plumbing ──────────────────────────────────────────────────────


class TestErrorTurn:
    def test_error_event_terminates_stream_user_row_kept(
        self, client, auth_headers, session_id, monkeypatch,
    ):
        def _fail(*args, **kwargs):
            yield {"event": "delta", "data": {"text": "một phần "}}
            yield {"event": "error", "data": {
                "error": "LLM_UNAVAILABLE", "message_vi": "Trợ lý AI hiện không phản hồi được.",
            }}

        import services.runtime.ai.chat_agent as chat_agent_mod
        monkeypatch.setattr(chat_agent_mod, "run_chat_turn", _fail)

        resp = _post_chat(client, auth_headers, session_id, "hỏi gì đó")
        assert resp.status_code == 200  # stream already started — error rides SSE
        events = _parse_sse(resp.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["error"] == "LLM_UNAVAILABLE"
        assert "message_vi" in events[-1][1]

        history = client.get(
            f"/v1/teams/{session_id}", headers=auth_headers,
        ).json()["data"]["chat_history"]
        assert [r["role"] for r in history] == ["user"]  # no assistant row on error

    def test_midstream_exception_maps_to_error_event(
        self, client, auth_headers, session_id, monkeypatch,
    ):
        def _boom(*args, **kwargs):
            yield {"event": "delta", "data": {"text": "tok"}}
            raise RuntimeError("provider blew up after first token")

        import services.runtime.ai.chat_agent as chat_agent_mod
        monkeypatch.setattr(chat_agent_mod, "run_chat_turn", _boom)

        resp = _post_chat(client, auth_headers, session_id)
        assert resp.status_code == 200
        events = _parse_sse(resp.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["error"] == "STREAM_FAILED"
        assert "message_vi" in events[-1][1]


# ── Undo gates ───────────────────────────────────────────────────────────────


class TestChatUndo:
    def test_unknown_turn_404(self, client, auth_headers, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/chat/undo",
            json={"turn_id": "trn_nope"}, headers=auth_headers,
        )
        assert resp.status_code == 404
        assert resp.json()["detail"]["error"] == "SNAPSHOT_NOT_FOUND"

    def test_blank_turn_id_422(self, client, auth_headers, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/chat/undo",
            json={"turn_id": "  "}, headers=auth_headers,
        )
        assert resp.status_code == 422

    def test_cross_tenant_denied(self, client, auth_headers, auth_headers_other_tenant, session_id):
        from services.api.teams_chat_store import get_teams_chat_store
        get_teams_chat_store().append_message(
            session_id, TENANT, "assistant", "ok", "recruit", "trn_snap",
            analysis_snapshot={"summary": "cũ"},
        )
        resp = client.post(
            f"/v1/teams/{session_id}/chat/undo",
            json={"turn_id": "trn_snap"}, headers=auth_headers_other_tenant,
        )
        assert resp.status_code == 403

    def test_undo_from_real_store_row(self, client, auth_headers, session_id):
        """Undo straight off a store-seeded snapshot (no chat round-trip)."""
        from services.api.teams_chat_store import get_teams_chat_store
        from services.api.teams_session_store import get_teams_session_store
        get_teams_chat_store().append_message(
            session_id, TENANT, "assistant", "đã chỉnh", "recruit", "trn_real",
            analysis_snapshot={"summary": "bản gốc"},
        )
        get_teams_session_store().update(session_id, analysis={"summary": "bản mới"})

        resp = client.post(
            f"/v1/teams/{session_id}/chat/undo",
            json={"turn_id": "trn_real"}, headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["analysis"] == {"summary": "bản gốc"}
        assert get_teams_session_store().get(session_id)["analysis"] == {"summary": "bản gốc"}


# ── Backward compat: /refine untouched ───────────────────────────────────────


class TestRefineBackwardCompat:
    def test_refine_still_works(self, client, auth_headers, session_id):
        resp = client.post(
            f"/v1/teams/{session_id}/refine",
            json={"message": "Thêm nguồn dữ liệu từ báo cáo BI"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "analysis" in data and "reply" in data
