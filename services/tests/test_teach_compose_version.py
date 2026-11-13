"""teach-compose-v2 R-14 / D-13 / D-20 (T-10): session compose version + ``teach.compose_v2``.

* the flag is registered (admin UI + audited PUT) and DEFAULT OFF; a read error is OFF;
* ``compose_version`` is stamped ONCE at session creation on BOTH creation doors
  (``POST /teach/from-requirement`` and the Portal chat teach opener); unstamped = v1;
* a v2 (or unknown-version) session never reaches ``team_compose.compose_team_from_analysis``
  through ANY door: ``POST /propose``, the chat ``build_team`` tool, the analysis re-ground;
* the v2 branch calls the D-20 entry points by name (propose; chat ``build_team`` →
  propose or the clarify answer); an unknown version, or an image without the v2 module,
  refuses with ``COMPOSE_VERSION_UNSUPPORTED`` (never falls back to v1);
* kill switch: turning the flag off sends NEW sessions to v1; an open v2 draft keeps v2.
"""
from __future__ import annotations

from typing import Any

import pytest

import services.runtime.ai.team_compose as team_compose
from services.runtime.ai.process_ir import version as cv
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _auth_headers_admin,
    _env_setup,
    auth_headers,
    client,
)

_FLAG = "teach.compose_v2"
_TENANT = "fptshop"  # finance.lead's chain


# ── helpers ──────────────────────────────────────────────────────────────────


def _set_flag(client, enabled: bool) -> None:
    resp = client.put(
        "/admin/tenant-flags",
        json={"tenant_id": _TENANT, "flag_key": _FLAG, "enabled": enabled},
        headers=_auth_headers_admin(client),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is enabled


@pytest.fixture
def flag_reset(client):
    """Leave the tenant flag OFF after the test (the PUT invalidates the flag cache)."""
    yield
    _set_flag(client, False)


def _new_session(client, headers, *, session_id: str = "") -> str:
    data = {"description": "Đối soát ví điện tử hằng ngày theo mã giao dịch",
            "name": "Phiên phiên bản"}
    if session_id:
        data["session_id"] = session_id
    resp = client.post("/teach/from-requirement", data=data, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


def _store():
    from services.api.teams_session_store import get_teams_session_store

    return get_teams_session_store()


class _ComposeSpy:
    """Stands in for ``compose_team_from_analysis``: records every call, then raises (or
    delegates to the real composer when ``real`` is given)."""

    def __init__(self, real=None) -> None:
        self.calls = 0
        self._real = real

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        if self._real is not None:
            return self._real(*args, **kwargs)
        raise AssertionError("a v2 session reached the v1 composer")


@pytest.fixture
def v1_trap(monkeypatch) -> _ComposeSpy:
    spy = _ComposeSpy()
    monkeypatch.setattr(team_compose, "compose_team_from_analysis", spy)
    return spy


def _v2_absent(monkeypatch) -> None:
    """Simulate an image without the D-20 module (independent of T-8 landing it)."""
    real_import = cv.importlib.import_module

    def _import(name, *a, **kw):
        if name == cv.V2_COMPOSE_MODULE:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return real_import(name, *a, **kw)

    monkeypatch.setattr(cv.importlib, "import_module", _import)


# ── the version contract (pure) ──────────────────────────────────────────────


@pytest.mark.parametrize("blob,expected", [
    ({}, "v1"), ({"compose_version": None}, "v1"), (None, "v1"),
    ({"compose_version": "v1"}, "v1"), ({"compose_version": "v2"}, "v2"),
    ({"compose_version": "v3"}, "v3"),
])
def test_unstamped_is_v1_and_known_versions_round_trip(blob, expected):
    assert cv.session_compose_version(blob) == expected
    assert cv.is_v1(blob) is (expected == "v1")


@pytest.mark.parametrize("raw", ["v4", "V3", "", 2, ["v2"]])
def test_unknown_version_is_refused_by_name_never_guessed(raw):
    with pytest.raises(cv.ComposeVersionUnsupported) as exc:
        cv.session_compose_version({"compose_version": raw})
    assert exc.value.code == "COMPOSE_VERSION_UNSUPPORTED"
    assert cv.is_v1({"compose_version": raw}) is False


@pytest.mark.parametrize("override,expected", [(None, "v1"), (False, "v1"), (True, "v3")])
def test_new_session_version_follows_the_flag_default_off(override, expected):
    got = cv.compose_version_for_new_session("t", read_override=lambda key, tid: override)
    assert got == expected


def test_flag_read_error_is_off():
    def _boom(key, tid):
        raise RuntimeError("tenant_config unreachable")

    assert cv.compose_version_for_new_session("t", read_override=_boom) == "v1"


def test_flag_is_registered_default_off_and_tenant_sourced():
    from services.runtime.admin_flags import get_flag

    flag = get_flag(_FLAG)
    assert flag is not None
    assert flag.default_resolver() is False
    assert flag.default_source_resolver() == "default"
    assert flag.risk is None


def test_v2_entry_missing_module_is_unsupported(monkeypatch):
    _v2_absent(monkeypatch)
    with pytest.raises(cv.ComposeVersionUnsupported):
        cv.propose_v2_entry()


def test_v2_entry_real_import_bug_is_not_disguised(monkeypatch):
    def _import(name, *a, **kw):
        raise ModuleNotFoundError("No module named 'some_dep'", name="some_dep")

    monkeypatch.setattr(cv.importlib, "import_module", _import)
    with pytest.raises(ModuleNotFoundError):
        cv.propose_v2_entry()


def test_v2_entry_without_propose_v2_is_unsupported(monkeypatch):
    import types

    monkeypatch.setattr(cv.importlib, "import_module", lambda name, *a, **kw: types.ModuleType(name))
    with pytest.raises(cv.ComposeVersionUnsupported):
        cv.propose_v2_entry()


def test_v2_propose_for_refuses_a_v1_session():
    with pytest.raises(cv.ComposeVersionUnsupported):
        cv.v2_propose_for({})


def test_a_v3_lesson_plans_with_propose_v2_and_only_v3_is_a_lesson(monkeypatch):
    """D-30: the plan phase of a v3 lesson IS ``propose_v2``; only v3 takes the lesson doors."""
    sentinel = object()
    monkeypatch.setattr(cv, "propose_v2_entry", lambda: sentinel)
    assert cv.v2_propose_for({"compose_version": "v3"}) is sentinel
    assert [cv.is_lesson({"compose_version": v}) for v in (None, "v1", "v2", "v3", "v9")] == [
        False, False, False, True, False]


# ── stamping on both creation doors ──────────────────────────────────────────


def test_wizard_door_stamps_v1_when_flag_off(client, auth_headers):
    sid = _new_session(client, auth_headers)
    assert _store().get(sid)["compose_version"] == "v1"


def test_wizard_door_stamps_v3_when_flag_on_and_switch_is_per_new_session(
        client, auth_headers, flag_reset):
    _set_flag(client, True)
    v3_sid = _new_session(client, auth_headers)
    assert _store().get(v3_sid)["compose_version"] == "v3"  # D-30: the teaching loop

    _set_flag(client, False)  # kill switch
    v1_sid = _new_session(client, auth_headers)
    assert _store().get(v1_sid)["compose_version"] == "v1"
    # The open v3 lesson keeps its version (D-13): the stamp is never re-read from the flag.
    assert _store().get(v3_sid)["compose_version"] == "v3"


def test_reanalyze_in_place_does_not_restamp(client, auth_headers, flag_reset):
    sid = _new_session(client, auth_headers)
    _set_flag(client, True)
    assert _new_session(client, auth_headers, session_id=sid) == sid
    assert _store().get(sid)["compose_version"] == "v1"


def test_chat_teach_opener_stamps_the_session(client, monkeypatch):
    from services.api import config_flags
    from services.api._intent_chat import teach_opener
    from services.api.auth import Principal

    monkeypatch.setattr(config_flags, "_tenant_flag_override",
                        lambda key, tid: True if key == _FLAG else None)
    who = Principal(username="finance.lead", email="", name="", roles=[], groups=[])
    sid = teach_opener(who, _TENANT)("Đối soát ví điện tử với sao kê ngân hàng")
    assert _store().get(sid)["compose_version"] == "v3"


# ── no v2 session reaches the v1 composer (every door) ───────────────────────


def _v2_session_with_team(client, headers, version: str = "v2") -> str:
    """A session that WOULD be composed by v1 (analysis + built specs) but is stamped
    ``version`` — so the only thing keeping v1 out is the version guard."""
    sid = _new_session(client, headers)
    _store().update(sid, compose_version=version, analysis={"summary": "đối soát"},
                    skill_specs=[{"skill_id": "op_0_fetch", "operations": []}])
    return sid


@pytest.mark.parametrize("version", ["v2", "v9"])
def test_propose_door_refuses_when_v2_composer_absent(client, auth_headers, v1_trap,
                                                      monkeypatch, version):
    sid = _v2_session_with_team(client, auth_headers, version)
    _v2_absent(monkeypatch)
    resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "CONFIGURATION_REQUIRED"
    assert [e["code"] for e in body["errors"]] == ["COMPOSE_VERSION_UNSUPPORTED"]
    assert body["compose_version"] == version
    assert v1_trap.calls == 0


@pytest.mark.parametrize("version", ["v2", "v3"])  # v3: the plan phase IS propose_v2 (D-30)
def test_propose_door_routes_v2_to_the_d20_entry_point(client, auth_headers, v1_trap,
                                                       monkeypatch, version):
    sid = _v2_session_with_team(client, auth_headers, version)
    seen: dict[str, Any] = {}

    def fake_propose_v2(session, *, tenant_id, locale):
        seen.update(session_id=session["session_id"], tenant_id=tenant_id, locale=locale)
        return {"skills": [], "new_types_needed": [], "orchestration": {"edges": []}}

    monkeypatch.setattr(cv, "propose_v2_entry", lambda: fake_propose_v2)
    resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True, "data": {
        "skills": [], "new_types_needed": [], "orchestration": {"edges": []}}}
    assert seen == {"session_id": sid, "tenant_id": _TENANT, "locale": "vi"}
    assert v1_trap.calls == 0


def test_unstamped_session_still_composes_with_v1(client, auth_headers, monkeypatch):
    spy = _ComposeSpy(real=team_compose.compose_team_from_analysis)
    monkeypatch.setattr(team_compose, "compose_team_from_analysis", spy)
    sid = _new_session(client, auth_headers)
    with _store()._conn() as conn, conn.cursor() as cur:  # a pre-T-10 session: no stamp
        cur.execute("UPDATE team_sessions SET data = data - 'compose_version' WHERE id = %s",
                    (sid,))
        conn.commit()
    assert "compose_version" not in _store().get(sid)

    client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert spy.calls == 1


def test_chat_build_team_door_refuses_an_unknown_version(client, auth_headers, v1_trap):
    from services.runtime.ai.chat_worker_contract import TurnState
    from services.runtime.ai.chat_worker_tools import _exec_build_team

    sid = _v2_session_with_team(client, auth_headers, "v9")
    result, is_error = _exec_build_team({}, session_id=sid, tenant_id=_TENANT,
                                        state=TurnState())
    assert is_error is True
    assert result["error"] == "COMPOSE_VERSION_UNSUPPORTED"
    assert v1_trap.calls == 0


@pytest.mark.parametrize("version", ["v2", "v3"])  # v3: its plan phase chats the same door
@pytest.mark.parametrize("tool_input,door", [({}, "propose"),
                                             ({"element_id": "stp_x"}, "answer")])
def test_chat_build_team_door_routes_a_v2_session_to_the_v2_composer(
        client, auth_headers, v1_trap, monkeypatch, tool_input, door, version):
    """A v2 session's chat ``build_team`` reaches the D-20 v2 entry points (propose, or the
    clarify answer when the model names the question's ``element_id``) — never the v1
    composer."""
    from services.runtime.ai import chat_worker_v2
    from services.runtime.ai.chat_worker_contract import TurnState
    from services.runtime.ai.chat_worker_tools import _exec_build_team

    sid = _v2_session_with_team(client, auth_headers, version)
    seen: list[tuple[str, Any]] = []

    def fake_propose(session, *, tenant_id, locale):
        seen.append(("propose", session["session_id"]))
        return {"skills": []}

    def fake_answer(session, *, element_id, text, **_kw):
        seen.append(("answer", (session["session_id"], element_id, text)))
        return {"skills": []}

    monkeypatch.setattr(chat_worker_v2, "v2_propose_for", lambda _sess: fake_propose)
    monkeypatch.setattr(chat_worker_v2, "answer_v2", fake_answer)
    state = TurnState()
    state.user_message = "Cột Trạng thái có giá trị Đã hủy"
    _exec_build_team(tool_input, session_id=sid, tenant_id=_TENANT, state=state)
    expected = sid if door == "propose" else (sid, "stp_x", state.user_message)
    assert seen == [(door, expected)]
    assert v1_trap.calls == 0


@pytest.mark.parametrize("version", ["v2", "v3", "v9"])
def test_reground_door_never_composes_a_v2_draft(v1_trap, version):
    from services.runtime.ai._reground_ops import reground_analysis_change

    before = {"compose_version": version, "tenant_id": _TENANT,
              "analysis": {"summary": "cũ"},
              "skill_specs": [{"skill_id": "op_0_fetch", "operations": []}]}
    patch = {"analysis": {"summary": "mới", "business_rules": []}}
    out, fields = reground_analysis_change(before, patch, ["analysis"])
    assert (out, fields) == (patch, ["analysis"])
    assert v1_trap.calls == 0


def test_reground_door_still_runs_for_a_v1_draft(v1_trap):
    """The guard is version-scoped, not a blanket skip: a v1 draft reaches the composer
    (the trap raises; reground_draft degrades to no-op by design)."""
    from services.runtime.ai._reground_ops import reground_analysis_change

    before = {"tenant_id": _TENANT, "analysis": {"summary": "cũ"},
              "skill_specs": [{"skill_id": "op_0_fetch", "operations": []}]}
    reground_analysis_change(before, {"analysis": {"summary": "mới"}}, ["analysis"])
    assert v1_trap.calls >= 1


def test_v1_chat_offers_the_unchanged_build_team_tool_v2_gets_element_id(monkeypatch):
    """MR !25 default-safety: the chat of a v1 (or unstamped) session offers ``build_team``
    exactly as before the v2 composer existed; only a v2/v3 session adds ``element_id``."""
    from services.runtime.ai import chat_worker_tools
    from services.runtime.ai.chat_worker_contract import BUILD_TEAM_TOOL, BUILD_TEAM_TOOL_V2
    from services.runtime.ai.chat_worker_v2 import build_team_tool

    assert set(BUILD_TEAM_TOOL["input_schema"]["properties"]) == {"reply"}
    assert "open_questions" not in BUILD_TEAM_TOOL["description"]
    assert "element_id" in BUILD_TEAM_TOOL_V2["input_schema"]["properties"]
    sessions: dict[str, Any] = {"a": {}, "b": {"compose_version": "v1"},
                                "c": {"compose_version": "v3"}, "d": None}
    monkeypatch.setattr(chat_worker_tools, "_get_session", lambda sid, _t: (None, sessions[sid]))
    assert [build_team_tool(s, _TENANT) is BUILD_TEAM_TOOL for s in "abcd"] == [
        True, True, False, True]
