"""Spec kb-doc-faq-lifecycle v2 R-40 / D-18 (T-15): the kill switch store + its routes.

Per-test PostgreSQL clone (the ``kb_chat_switch`` rows are the T-13 seed: one ``on`` row
per tenant). Each block is red when its rule is removed: 422 without reason /
confirmation / notice, 403 for anyone but ``kb.config``, 409 on a stale ``row_version``,
exactly ONE log row + ONE audit row per write (same transaction), the fail-closed read
of a tenant without a row, the seed of a tenant created later, and cursor paging of
the journal. The turn-time enforcement is pinned in ``test_kb_chat_switch_channels``.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import Principal, current_principal
from services.runtime.knowledge import kb_chat_switch as switch
from services.runtime.migrations.kb_lifecycle_v2 import DEFAULT_PAUSE_MESSAGE

TENANT = "fptshop"
BASE = "/kb/chat-switch"


def _client(*roles: str, user: str = "root", tenant: str = TENANT) -> TestClient:
    from services.api import routes_kb_chat

    app = FastAPI()
    app.include_router(routes_kb_chat.router)
    principal = Principal(username=user, email="t@local", name="T", roles=list(roles),
                          groups=list(roles), tenant_id=tenant)
    app.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def admin() -> TestClient:
    return _client("platform.admin", user="quan.tri")


def _rows(sql: str, *params) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _log() -> list[dict]:
    return _rows("SELECT action, actor, reason, note FROM kb_chat_switch_log "
                 "WHERE tenant_id = %s ORDER BY id", TENANT)


def _audits() -> list[dict]:
    return _rows("SELECT event_type, actor, payload_json FROM audit_events "
                 "WHERE event_type LIKE 'kb.chat_switch.%%' AND tenant_id = %s ORDER BY id",
                 TENANT)


def _error(res) -> str:
    return res.json()["detail"]["error"]


def _version(client: TestClient) -> int:
    return int(client.get(BASE).json()["row_version"])


# ── read ─────────────────────────────────────────────────────────────────────


def test_the_seeded_switch_is_on_with_the_default_notice(admin):
    body = admin.get(BASE).json()
    assert body["state"] == "on" and body["seeded"] is True
    assert body["message"] == DEFAULT_PAUSE_MESSAGE and body["row_version"] >= 1
    assert set(body) == {"state", "message", "contact", "reason",
                         "changed_by", "changed_at", "row_version", "seeded"}


def test_a_tenant_without_a_row_reads_off_fail_closed():
    with kb_connection() as conn:
        state = switch.read_state(conn, "tenant-without-row")
    assert state.state == "off" and not state.seeded and not state.answering
    assert state.row_version == 0 and state.message == DEFAULT_PAUSE_MESSAGE


# ── permission ───────────────────────────────────────────────────────────────


def test_reads_need_kb_admin_and_writes_need_kb_config():
    """Through the REAL app: kb.read reads only the notice; a kb.admin holder (Cấp 1 /
    Cấp 2, finance.lead) reads the state + log but every write is 403; the platform
    admin (kb.config) writes."""
    from services.api.app import app
    from services.api.auth import make_dev_token

    client = TestClient(app, raise_server_exceptions=False)

    def hdr(user: str) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    assert client.get(BASE).status_code == 401
    assert client.get(BASE, headers=hdr("finance.approver")).status_code == 403
    assert client.get(f"{BASE}/notice", headers=hdr("finance.approver")).status_code == 200
    assert client.get(BASE, headers=hdr("finance.lead")).status_code == 200
    assert client.get(f"{BASE}/log", headers=hdr("finance.lead")).status_code == 200
    for method, path, body in (
            ("post", "off", {"reason": "x", "confirm": True, "row_version": 1}),
            ("post", "on", {"row_version": 1}),
            ("put", "message", {"message": "m", "contact": "", "row_version": 1})):
        res = getattr(client, method)(f"{BASE}/{path}", headers=hdr("finance.lead"),
                                      json=body)
        assert res.status_code == 403, (path, res.text)


# ── turn off / on ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("body,field", [
    ({"confirm": True}, "reason"),
    ({"reason": "   ", "confirm": True}, "reason"),
    ({"reason": "Bảo trì"}, "confirm"),
    ({"reason": "Bảo trì", "confirm": False}, "confirm"),
])
def test_turning_off_needs_a_reason_and_a_confirmation(admin, body, field):
    res = admin.post(f"{BASE}/off", json={**body, "row_version": _version(admin)})
    assert res.status_code == 422, res.text
    assert _error(res) == "VALIDATION_ERROR" and field in res.json()["detail"]["fields"]
    assert admin.get(BASE).json()["state"] == "on"
    assert _log() == [] and _audits() == []


def test_a_missing_row_version_is_422_not_a_blind_overwrite(admin):
    res = admin.post(f"{BASE}/off", json={"reason": "Bảo trì", "confirm": True})
    assert res.status_code == 422 and "row_version" in res.json()["detail"]["fields"]


def test_off_then_on_each_write_one_log_and_one_audit_row(admin):
    res = admin.post(f"{BASE}/off", json={"reason": "Sự cố dữ liệu", "confirm": True,
                                          "row_version": _version(admin)})
    assert res.status_code == 200, res.text
    off = res.json()
    assert off["state"] == "off" and off["reason"] == "Sự cố dữ liệu"
    assert off["changed_by"] == "quan.tri"

    res = admin.post(f"{BASE}/on", json={"note": "Đã xử lý", "row_version": off["row_version"]})
    assert res.status_code == 200, res.text
    on = res.json()
    assert on["state"] == "on" and on["reason"] is None
    assert on["row_version"] == off["row_version"] + 1

    assert _log() == [
        {"action": "off", "actor": "quan.tri", "reason": "Sự cố dữ liệu", "note": None},
        {"action": "on", "actor": "quan.tri", "reason": None, "note": "Đã xử lý"}]
    audits = _audits()
    assert [a["event_type"] for a in audits] == ["kb.chat_switch.off", "kb.chat_switch.on"]
    assert all(a["actor"] == "quan.tri" for a in audits)


def test_a_stale_row_version_is_409_and_writes_nothing(admin):
    version = _version(admin)
    assert admin.post(f"{BASE}/off", json={"reason": "a", "confirm": True,
                                           "row_version": version}).status_code == 200
    res = admin.post(f"{BASE}/on", json={"row_version": version})
    assert res.status_code == 409 and _error(res) == "STALE_VERSION"
    assert res.json()["detail"]["current_row_version"] == version + 1
    assert res.json()["detail"]["edited_by"] == "quan.tri"
    assert len(_log()) == 1 and admin.get(BASE).json()["state"] == "off"


def test_turning_off_twice_or_on_twice_is_an_invalid_transition(admin):
    res = admin.post(f"{BASE}/on", json={"row_version": _version(admin)})
    assert res.status_code == 409 and _error(res) == "INVALID_TRANSITION"
    admin.post(f"{BASE}/off", json={"reason": "a", "confirm": True,
                                    "row_version": _version(admin)})
    res = admin.post(f"{BASE}/off", json={"reason": "b", "confirm": True,
                                          "row_version": _version(admin)})
    assert res.status_code == 409 and _error(res) == "INVALID_TRANSITION"
    assert [r["action"] for r in _log()] == ["off"]


# ── notice ───────────────────────────────────────────────────────────────────


def test_the_notice_and_contact_are_editable_and_logged(admin):
    res = admin.put(f"{BASE}/message", json={
        "message": "Chatbot bảo trì tới 17h.", "contact": "hr@frt.example",
        "row_version": _version(admin)})
    assert res.status_code == 200, res.text
    assert res.json()["state"] == "on"  # editing the notice never flips the switch
    assert res.json()["message"] == "Chatbot bảo trì tới 17h."
    assert _log() == [{"action": "message", "actor": "quan.tri", "reason": None,
                       "note": None}]
    assert _audits()[0]["payload_json"]["contact"] == "hr@frt.example"
    reader = _client("finance.approver", user="nv")
    assert reader.get(f"{BASE}/notice").json() == {
        "state": "on", "message": "Chatbot bảo trì tới 17h.", "contact": "hr@frt.example"}


def test_an_empty_notice_is_refused(admin):
    res = admin.put(f"{BASE}/message", json={"message": "  ", "contact": "x",
                                             "row_version": _version(admin)})
    assert res.status_code == 422 and "message" in res.json()["detail"]["fields"]
    assert _log() == []


# ── tenants created after boot ───────────────────────────────────────────────


def test_seed_tenant_creates_an_on_row_and_never_resets_one():
    with kb_connection() as conn:
        assert switch.seed_tenant(conn, "tenant-new") is True
        conn.commit()
        assert switch.read_state(conn, "tenant-new").answering
        switch.turn_off(conn, "tenant-new", actor="a", reason="r", confirm=True,
                        row_version=1)
        assert switch.seed_tenant(conn, "tenant-new") is False
        conn.commit()
        assert switch.read_state(conn, "tenant-new").state == "off"


def test_a_tenant_created_after_boot_gets_an_on_switch_row(monkeypatch):
    """The tenant registry seeds the switch in the insert transaction; without it a
    tenant created after boot would read as paused (fail-closed) until an admin acts."""
    from services.runtime.tenant_registry import _PgTenantStore

    store = _PgTenantStore("unused")
    monkeypatch.setattr(store, "_conn", kb_connection)
    store.insert({"slug": "tenant-later", "display_name": "Later", "sub_label": "",
                  "logo": "", "brand_color": "", "status": "active"})
    with kb_connection() as conn:
        state = switch.read_state(conn, "tenant-later")
    assert state.state == "on" and state.answering


def test_an_unseeded_tenant_is_turned_on_by_its_first_write():
    """Degrade-to-resolvable: no row = paused; an admin's manual ON (row_version 0)
    creates the row; editing the notice first is refused (it would stay paused)."""
    with kb_connection() as conn:
        with pytest.raises(switch.SwitchConflict):
            switch.update_message(conn, "tenant-late", actor="a", message="m", contact="",
                                  row_version=0)
        conn.rollback()
        out = switch.turn_on(conn, "tenant-late", actor="a", note=None, row_version=0)
        assert out["state"] == "on" and out["row_version"] == 1 and out["seeded"]


def test_a_lost_first_write_race_is_a_stale_version_not_a_500(monkeypatch):
    """S12 review: two first writes on an unseeded tenant both read ``row_version 0``
    (``FOR UPDATE`` locks no row); the loser's INSERT hit the primary key ⇒ 500. It is
    now 409 ``STALE_VERSION`` and writes nothing (no second log row)."""
    with kb_connection() as conn:
        switch.turn_on(conn, "tenant-race", actor="a", note=None, row_version=0)
        unseeded = switch._unseeded("tenant-race")   # what the loser read: no row yet
        real = switch.read_state
        monkeypatch.setattr(switch, "read_state", lambda c, t, for_update=False: (
            unseeded if for_update else real(c, t)))
        with pytest.raises(switch.StaleVersion):
            switch.turn_on(conn, "tenant-race", actor="b", note=None, row_version=0)
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_chat_switch_log WHERE tenant_id = %s",
                        ("tenant-race",))
            assert cur.fetchone()["n"] == 1


# ── journal paging ───────────────────────────────────────────────────────────


def test_the_log_is_cursor_paged_newest_first(admin):
    for i in range(3):
        version = _version(admin)
        admin.post(f"{BASE}/off", json={"reason": f"r{i}", "confirm": True,
                                        "row_version": version})
        admin.post(f"{BASE}/on", json={"row_version": version + 1})
    first = admin.get(f"{BASE}/log", params={"limit": 4}).json()
    assert len(first["entries"]) == 4 and first["has_more"] is True
    assert [e["action"] for e in first["entries"]] == ["on", "off", "on", "off"]
    rest = admin.get(f"{BASE}/log", params={"limit": 4, "cursor": first["next_cursor"]}).json()
    assert [e["reason"] for e in rest["entries"]] == [None, "r0"]
    assert rest["has_more"] is False and rest["next_cursor"] is None
    ids = [e["id"] for e in first["entries"] + rest["entries"]]
    assert ids == sorted(ids, reverse=True) and len(set(ids)) == 6
    assert set(first["entries"][0]) == {"id", "action", "actor", "created_at", "reason",
                                        "note"}


@pytest.mark.parametrize("params,code", [
    ({"cursor": "not-a-cursor"}, "INVALID_CURSOR"),
    ({"offset": "10"}, "OFFSET_PAGINATION_UNSUPPORTED")])
def test_the_log_refuses_foreign_paging(admin, params, code):
    res = admin.get(f"{BASE}/log", params=params)
    assert res.status_code == 400 and _error(res) == code
