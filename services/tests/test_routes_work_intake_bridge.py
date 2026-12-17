"""Spec work-intake T-21 — the teach bridge routes (``teach-brief``, ``teach-link``).

Same local app and fakes as ``test_routes_work_intake`` (its ``api`` fixture); the teach
session store is the in-memory test double (``_teams_session_double``), owner + tenant as
``routes_teams`` writes them. Pinned, each red when removed: the read rule first
(stranger / other tenant ⇒ 404), then the bridge rule (PIC ⇒ 403; a manager of another
tenant ⇒ 409 ``WORK_INTAKE_TENANT_MISMATCH``); only ``approved`` + lane ``teach`` (409);
lineage: the session must be the CALLER's, in the caller's tenant (else 404); the move
``approved → in_build`` with ONE ``teach_linked`` event; idempotent for the same session
on ``in_build``, 409 for a different one; an ``approved`` row links again (D40).
"""
from __future__ import annotations

import pytest

from services.tests._teams_session_double import InMemoryTeamsSessionStore
from services.tests.test_routes_work_intake import (  # noqa: F401 — the shared fixture
    ADMIN, CROSS, OTHER, OWNER, Api, api, submitted,
)

PIC = "builder.tax"          # fptshop
LEAD = "finance.lead"        # fptshop, given work_intake.manage below


@pytest.fixture(autouse=True)
def _bridge_open(monkeypatch):
    """The bridge is closed by default (D43); these tests exercise it, so open it."""
    monkeypatch.setenv("AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED", "1")


@pytest.fixture
def sessions(api: Api) -> InMemoryTeamsSessionStore:
    double = InMemoryTeamsSessionStore()
    api.mp.setattr("services.api.teams_session_store.get_teams_session_store", lambda: double)
    return double


def approved(api: Api) -> str:
    iid = submitted(api)["intake_id"]
    api.call("PATCH", f"/{iid}", ADMIN, 200,
             json={"status": "approved", "lane": "teach", "teacher_sub": OTHER,
                   "pic_sub": PIC})
    return iid


def _events(api: Api, iid: str, kind: str) -> list[dict]:
    return api.rows("SELECT * FROM work_intake_events WHERE intake_id = %s AND kind = %s",
                    (iid, kind))


def test_brief_only_for_an_approved_teach_ticket(api):
    iid = submitted(api)["intake_id"]
    resp = api.call("GET", f"/{iid}/teach-brief", OWNER, 409)
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_ILLEGAL_TRANSITION"


def test_brief_callers(api):
    iid = approved(api)
    code = api.call("GET", f"/{iid}", OWNER, 200).json()["intake"]["code"]
    brief = api.call("GET", f"/{iid}/teach-brief", OWNER, 200).json()
    assert set(brief) == {"name", "description", "samples"}
    assert brief["name"].startswith(f"{code} · ")
    assert [s["file_name"] for s in brief["samples"]] == ["mau.csv"]
    api.call("GET", f"/{iid}/teach-brief", OTHER, 200)  # the teacher, same tenant
    api.grant(LEAD, "work_intake.manage")
    api.call("GET", f"/{iid}/teach-brief", LEAD, 200)  # a manager of the ticket's tenant
    api.call("GET", f"/{iid}/teach-brief", PIC, 403)  # reads the ticket, cannot bridge
    api.call("GET", f"/{iid}/teach-brief", CROSS, 404)
    resp = api.call("GET", f"/{iid}/teach-brief", ADMIN, 409)  # manager, other tenant
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_TENANT_MISMATCH"


def test_link_lineage_owner_and_tenant(api, sessions):
    iid = approved(api)
    foreign_owner = sessions.create_session("fptshop", owner=OTHER)
    foreign_tenant = sessions.create_session("long_chau", owner=OWNER)
    for sid in (foreign_owner, foreign_tenant, "ts_missing"):
        resp = api.call("POST", f"/{iid}/teach-link", OWNER, 404, json={"session_id": sid})
        assert resp.json()["detail"]["error"] == "WORK_INTAKE_NOT_FOUND"
    mine = sessions.create_session("fptshop", owner=OWNER)
    api.call("POST", f"/{iid}/teach-link", CROSS, 404, json={"session_id": mine})
    api.call("POST", f"/{iid}/teach-link", PIC, 403, json={"session_id": mine})
    api.call("POST", f"/{iid}/teach-link", ADMIN, 409, json={"session_id": mine})
    row = api.call("GET", f"/{iid}", OWNER, 200).json()["intake"]
    assert row["status"] == "approved" and row["teach_session_id"] is None


def test_link_moves_to_in_build_once_and_is_idempotent(api, sessions):
    iid = approved(api)
    sid = sessions.create_session("fptshop", owner=OTHER)
    first = api.call("POST", f"/{iid}/teach-link", OTHER, 200, json={"session_id": sid}).json()
    assert first["status"] == "in_build" and first["teach_session_id"] == sid
    again = api.call("POST", f"/{iid}/teach-link", OTHER, 200, json={"session_id": sid}).json()
    assert again == first  # unchanged: same revision, same updated_at
    assert len(_events(api, iid, "teach_linked")) == 1
    moves = [e for e in _events(api, iid, "status_changed") if e["to_status"] == "in_build"]
    assert len(moves) == 1
    other = sessions.create_session("fptshop", owner=OTHER)
    resp = api.call("POST", f"/{iid}/teach-link", OTHER, 409, json={"session_id": other})
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_ILLEGAL_TRANSITION"
    audit = api.rows("SELECT 1 FROM audit_events WHERE event_type = %s",
                     ("work_intake.teach_linked",))
    assert len(audit) == 1


def test_an_approved_row_moved_back_from_in_build_links_again(api, sessions):
    # D40 (review-s3 B-2): idempotent only on in_build + same session; an `approved` row
    # (moved back by the team) links again through the same door, with any session.
    iid = approved(api)
    sid = sessions.create_session("fptshop", owner=OTHER)
    api.call("POST", f"/{iid}/teach-link", OTHER, 200, json={"session_id": sid})
    back = api.call("PATCH", f"/{iid}", ADMIN, 200, json={"status": "approved", "lane": "teach"}).json()
    assert back["status"] == "approved" and back["teach_session_id"] == sid
    again = api.call("POST", f"/{iid}/teach-link", OTHER, 200, json={"session_id": sid}).json()
    assert again["status"] == "in_build" and again["revision"] > back["revision"]
    api.call("PATCH", f"/{iid}", ADMIN, 200, json={"status": "approved", "lane": "teach"})
    new = sessions.create_session("fptshop", owner=OTHER)
    moved = api.call("POST", f"/{iid}/teach-link", OTHER, 200, json={"session_id": new}).json()
    assert moved["status"] == "in_build" and moved["teach_session_id"] == new
    assert len(_events(api, iid, "teach_linked")) == 3


def test_link_needs_an_approved_teach_ticket(api, sessions):
    iid = submitted(api)["intake_id"]
    sid = sessions.create_session("fptshop", owner=OWNER)
    api.call("POST", f"/{iid}/teach-link", OWNER, 409, json={"session_id": sid})
    api.call("POST", f"/{iid}/teach-link", OWNER, 422, json={"session_id": "  "})


def test_bridge_closed_by_default_d43(api, sessions, monkeypatch):
    # D43 (T-33): flag off (the default) ⇒ settings say so and both routes 409 with the
    # existing conflict code, checked after the read rule (a stranger still gets 404).
    iid = approved(api)
    mine = sessions.create_session("fptshop", owner=OWNER)
    monkeypatch.delenv("AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED", raising=False)
    assert api.call("GET", "/settings", OWNER, 200).json()["teach_bridge_enabled"] is False
    resp = api.call("GET", f"/{iid}/teach-brief", OWNER, 409)
    assert resp.json()["detail"]["error"] == "WORK_INTAKE_ILLEGAL_TRANSITION"
    assert "tạm đóng" in resp.json()["detail"]["detail"]
    api.call("POST", f"/{iid}/teach-link", OWNER, 409, json={"session_id": mine})
    api.call("GET", f"/{iid}/teach-brief", CROSS, 404)  # read rule first: no oracle change
    row = api.call("GET", f"/{iid}", OWNER, 200).json()["intake"]
    assert row["status"] == "approved" and row["teach_session_id"] is None
    monkeypatch.setenv("AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED", "true")
    assert api.call("GET", "/settings", OWNER, 200).json()["teach_bridge_enabled"] is True
    api.call("GET", f"/{iid}/teach-brief", OWNER, 200)
