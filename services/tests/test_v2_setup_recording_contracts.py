"""Portal-v2 recording facade contracts and provisional delegation gates."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace


def test_v2_recording_start_exact_contract_and_provisional_gate(monkeypatch):
    from services.api import routes_recording, routes_v2_setup
    from services.api._recording_shared import RecordingStartBody

    seen = {}

    async def fake(key, body, principal, *, allow_provisional=False):
        seen.update(key=key, body=body, allow=allow_provisional)
        return {
            "recording_id": "rec_1",
            "source_key": "src1",
            "session_id": "internal-session",
            "ws_url": "/skills/src1/recordings/rec_1/stream",
        }

    monkeypatch.setattr(routes_recording, "recording_start", fake)
    body = RecordingStartBody(
        target_url="https://portal.example/export",
        team_session_id="team_1",
        source_key="src1",
    )
    result = asyncio.run(routes_v2_setup.v2_recording_start("src1", body, SimpleNamespace()))

    assert seen["allow"] is True
    assert result == {"ok": True, "data": {
        "recording_id": "rec_1",
        "source_key": "src1",
        "ws_url": "/v2/setup/skills/src1/recordings/rec_1/stream",
    }}


def test_v2_columns_and_params_exact_envelopes(monkeypatch):
    from services.api import routes_recording_columns, routes_recording_params
    from services.api import routes_v2_setup_recordings as facade
    from services.api.routes_recording_params import RecordingParamsBody

    async def fake_columns(sid, rid, principal):
        return {"files": [{"filename": "report.xlsx", "columns": ["amount"]}]}

    async def fake_get(sid, rid, principal):
        return {"params": [{"key": "day", "mode": "relative", "relative": "d-1"}]}

    async def fake_set(sid, rid, body, principal):
        return {"params": body.params}

    monkeypatch.setattr(routes_recording_columns, "recording_columns", fake_columns)
    monkeypatch.setattr(routes_recording_params, "get_recording_params", fake_get)
    monkeypatch.setattr(routes_recording_params, "set_recording_params", fake_set)
    principal = SimpleNamespace()

    # Call the route the way FastAPI does: by keyword. ``source_key`` (portal-as-sample,
    # spec portal-v2-setup-from-data) sits before ``p`` — blank ⇒ no slot materialize.
    columns = asyncio.run(facade.v2_recording_columns("team_1", "rec_1", p=principal))
    params = asyncio.run(facade.v2_get_recording_params("team_1", "rec_1", principal))
    saved = asyncio.run(facade.v2_set_recording_params(
        "team_1", "rec_1",
        RecordingParamsBody(params=[{"key": "from", "mode": "runtime"}]),
        principal,
    ))

    assert columns == {"ok": True, "data": {"files": [
        {"filename": "report.xlsx", "columns": ["amount"]}
    ]}}
    assert params == {"ok": True, "data": {"params": [
        {"key": "day", "mode": "relative", "relative": "d-1"}
    ]}}
    assert saved == {"ok": True, "data": {"params": [
        {"key": "from", "mode": "runtime"}
    ]}}
