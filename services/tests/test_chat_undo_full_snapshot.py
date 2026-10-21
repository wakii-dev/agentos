"""TD-0169 — chat undo restores the WHOLE coherent draft slice, not just the analysis.

``apply_requirement_change`` commits ``analysis`` + ``intake_spec`` + ``skill_specs`` +
``team_proposal`` atomically. The undo snapshot used to hold only the analysis, so undoing
that turn put the old intent back next to the NEW formulas — silently. These tests drive
the real executor (scripted LLM), then undo through the real ``mutate_draft`` door and the
real ``POST /teach/{sid}/chat/undo`` route, and require every changed field to come back.
PG-backed (the teams session store is PG-only).
"""
from __future__ import annotations

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from services.runtime.ai.chat_worker import run_chat_turn
from services.runtime.ai.chat_worker_undo import (
    restore_undo_snapshot,
    undo_patch,
    undo_snapshot,
)
from services.tests.test_chat_worker import (  # noqa: F401 — fixtures + stream fakes
    ScriptedLLM,
    _full_analysis,
    final_evt,
    teams_session,
    text_evt,
    tool_block,
)

TENANT = "fptshop"
COHERENT_FIELDS = ("analysis", "intake_spec", "skill_specs", "team_proposal")


@pytest.fixture(autouse=True)
def _real_path(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


def _seed_built_draft(store, session_id: str) -> None:
    """Same built-draft shape as the atomic requirement-change test in test_chat_worker."""
    from services.runtime.ai.intake_schema import example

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
    proposal = current["team_proposal"]
    proposal["skills"][1]["skill_spec"] = full_spec
    store.update(
        session_id,
        skill_specs=[current["skill_specs"][0], full_spec],
        team_proposal=proposal,
        intake_spec={"intake": example()},
    )


def _run_requirement_change(monkeypatch, store, session_id: str) -> dict:
    intake = store.get(session_id)["intake_spec"]["intake"]
    new_analysis = _full_analysis("Đối soát với điều kiện đã đổi")
    next_transform = deepcopy(intake["transforms"][3])
    next_transform["params"]["conditions"][0]["op"] = "=="
    operations = [{"id": "op_1", "kind": "transform",
                   "params": {"rules": [{"type": "keep_rows", "match": "all",
                              "conditions": [{"op": "==", "value": "0", "column": "CL"}]}]}}]
    ScriptedLLM([
        [final_evt("tool_use", content=[tool_block("apply_requirement_change", {
            "analysis": new_analysis,
            "intake_transform_edits": [{"transform_index": 3, "transform": next_transform}],
            "skill_operation_edits": [{"skill_id": "a2", "operations": operations}],
            "reply": "Đã đồng bộ yêu cầu và công thức.",
        })])],
        [text_evt("Đã cập nhật."), final_evt("end_turn")],
    ]).install(monkeypatch)
    events = list(run_chat_turn(session_id, TENANT, "đổi điều kiện chênh lệch",
                                phase="recruit", actor="user1"))
    return events[-1]["data"]


def test_undo_after_atomic_requirement_change_restores_formulas(monkeypatch, teams_session):
    store, session_id = teams_session
    _seed_built_draft(store, session_id)
    before = {f: deepcopy(store.get(session_id).get(f)) for f in COHERENT_FIELDS}

    done = _run_requirement_change(monkeypatch, store, session_id)
    changed = store.get(session_id)
    for field in COHERENT_FIELDS:  # precondition: the turn really changed every lane
        assert changed[field] != before[field], field

    receipt, _ = restore_undo_snapshot(store, session_id, TENANT, done["analysis_snapshot"])
    restored = store.get(session_id)
    for field in COHERENT_FIELDS:
        assert restored[field] == before[field], f"{field} not restored by undo"
    assert set(receipt.changed_fields) >= set(COHERENT_FIELDS)
    assert "trial_status" in receipt.changed_fields  # trial reset by the write door
    assert restored["draft_version"] == changed["draft_version"] + 1


def test_snapshot_records_only_fields_the_turn_changed():
    before = {"analysis": {"summary": "cũ"}, "intake_spec": {"x": 1}, "skill_specs": [1]}
    snap = undo_snapshot(before, ("analysis", "trial_status"))
    assert undo_patch(snap) == {"analysis": {"summary": "cũ"}}
    assert undo_snapshot({"analysis": None}, ("analysis",)) is None  # nothing to go back to


def test_legacy_bare_analysis_row_still_restores_analysis_only():
    assert undo_patch({"summary": "bản gốc"}) == {"analysis": {"summary": "bản gốc"}}


@pytest.mark.parametrize("bad", [
    {"__undo__": "draft_fields_v9", "fields": {"analysis": {}}},
    {"__undo__": "draft_fields_v1", "fields": {}},
    {"__undo__": "draft_fields_v1", "fields": {"draft_version": 3}},
])
def test_malformed_envelope_fails_loud(bad):
    with pytest.raises(ValueError):
        undo_patch(bad)


# ── Route: POST /teach/{sid}/chat/undo ───────────────────────────────────────


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    from services.api.routes_teams import _reset_rate_limits
    from services.api.teams_chat_store import reset_store as reset_chat_store
    from services.api.teams_session_store import reset_store as reset_session_store

    reset_session_store()
    reset_chat_store()
    _reset_rate_limits()
    import services.api.app as app_mod

    client = TestClient(app_mod.app, raise_server_exceptions=False)
    login = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert login.status_code == 200, login.text
    yield client, {"Authorization": f"Bearer {login.json()['access_token']}"}
    reset_session_store()
    reset_chat_store()
    _reset_rate_limits()


def test_route_undo_restores_every_snapshotted_field_and_is_idempotent(api):
    from services.api.teams_chat_store import get_teams_chat_store
    from services.api.teams_session_store import get_teams_session_store

    client, headers = api
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner="finance.lead", name="Đội undo")
    old = {"analysis": {"summary": "cũ"}, "intake_spec": {"intake": {"transforms": ["t-cũ"]}},
           "skill_specs": [{"skill_id": "a1", "operations": ["op-cũ"]}]}
    store.update(sid, phase="recruit", **old)
    snap = undo_snapshot(store.get(sid), ("analysis", "intake_spec", "skill_specs"))
    store.update(sid, analysis={"summary": "mới"},
                 intake_spec={"intake": {"transforms": ["t-mới"]}},
                 skill_specs=[{"skill_id": "a1", "operations": ["op-mới"]}])
    get_teams_chat_store().append_message(
        sid, TENANT, "assistant", "đã đổi", "recruit", "trn_atomic", analysis_snapshot=snap,
    )

    resp = client.post(f"/teach/{sid}/chat/undo", json={"turn_id": "trn_atomic"}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["analysis"] == old["analysis"]
    assert set(body["changed_fields"]) >= {"analysis", "intake_spec", "skill_specs"}
    sess = store.get(sid)
    for field, value in old.items():
        assert sess[field] == value, field

    again = client.post(f"/teach/{sid}/chat/undo", json={"turn_id": "trn_atomic"}, headers=headers)
    assert again.status_code == 200, again.text
    assert again.json()["changed_fields"] == []
    assert store.get(sid)["draft_version"] == sess["draft_version"]
