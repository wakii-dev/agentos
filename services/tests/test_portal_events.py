"""item #68 — webhook portal → Wakii: validator payload + fire-and-forget
fail im lặng + wiring ticket_created/pilot_done/gate_waiting."""

from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from services.api import harness, harness_watch, portal_events
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung


def test_validate_event_dung_schema() -> None:
    assert portal_events.validate_event("ticket_created", {
        "ticketId": "tk_1", "orgId": "o1", "route": "quickfix", "botId": "b1"})
    assert portal_events.validate_event("gate_waiting", {
        "ticketId": "", "gateKind": "plan", "waitingMinutes": 130})
    assert portal_events.validate_event("pilot_done", {
        "ticketId": "tk_2", "metricsPath": "v5-pilot-dashboard.html"})


def test_validate_event_sai_schema_tu_choi() -> None:
    assert not portal_events.validate_event("kind_la", {"x": 1})          # kind lạ
    assert not portal_events.validate_event("ticket_created", {"ticketId": "tk_1"})  # thiếu field
    assert not portal_events.validate_event("pilot_done", {               # thừa field
        "ticketId": "tk_2", "metricsPath": "m", "extra": 1})
    assert not portal_events.validate_event("ticket_created", "không phải dict")


def test_post_event_khong_cau_hinh_trả_false_im_lang(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(portal_events, "get_wakii_event_webhook", lambda: "")
    assert portal_events.post_event("ticket_created", {
        "ticketId": "tk_1", "orgId": "o", "route": "quickfix", "botId": "b"}) is False


def test_post_event_webhook_chet_khong_vang(monkeypatch: pytest.MonkeyPatch) -> None:
    """Webhook chết (raise/5xx) → False, KHÔNG văng — luồng chính không phá."""
    monkeypatch.setattr(portal_events, "get_wakii_event_webhook", lambda: "http://127.0.0.1:1/hook")

    def boom(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(portal_events.httpx, "post", boom)
    assert portal_events.post_event("ticket_created", {
        "ticketId": "tk_1", "orgId": "o", "route": "quickfix", "botId": "b"}) is False

    class R:
        status_code = 500
    monkeypatch.setattr(portal_events.httpx, "post", lambda *a, **k: R())
    assert portal_events.post_event("pilot_done", {
        "ticketId": "tk_2", "metricsPath": "m"}) is False

    class Rok:
        status_code = 200
    captured: dict = {}
    def ok_post(url, json=None, timeout=None):  # noqa: A002 —GIỐNG signature httpx
        captured.update({"url": url, "json": json, "timeout": timeout})
        return Rok()
    monkeypatch.setattr(portal_events.httpx, "post", ok_post)
    assert portal_events.post_event("ticket_created", {
        "ticketId": "tk_3", "orgId": "o", "route": "fullflow", "botId": "b"}) is True
    assert captured["json"]["kind"] == "ticket_created"
    assert captured["timeout"] <= 2.5  # fire-and-forget timeout ngắn


def test_create_ticket_ban_ticket_created(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    fired: list[tuple[str, dict]] = []
    monkeypatch.setattr(harness, "post_event", lambda k, p: fired.append((k, p)))
    counter: list = []
    from services.tests.harness_mocks import _mock_expander
    _mock_expander(monkeypatch, counter)
    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "T", "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r.status_code == 200, r.text
    kinds = [k for k, _ in fired]
    assert kinds == ["ticket_created"]
    assert fired[0][1]["ticketId"] == r.json()["ticketId"]
    assert fired[0][1]["orgId"] == org_setup


def test_gate_cho_quua_nua_sla_ban_mot_lan(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import anyio
    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE gates (id TEXT PRIMARY KEY, kind TEXT, status TEXT, created_at INTEGER)")
    old = int(time.time() * 1000) - 130 * 60_000  # 130ph > nửa SLA plan 120ph
    con.execute("INSERT INTO gates VALUES ('pg_old','plan','pending',?)", (old,))
    con.execute("INSERT INTO gates VALUES ('pg_new','plan','pending',?)",
                (int(time.time() * 1000),))
    con.commit()
    con.close()
    monkeypatch.setattr(harness_watch, "_team_chat_db", lambda: db)
    from services.api import harness_staffing  # noqa: PLC0415 — INV7 staffing module
    monkeypatch.setattr(harness_staffing, "_team_chat_db", lambda: db)
    fired: list[tuple[str, dict]] = []
    monkeypatch.setattr(harness_watch, "post_event", lambda k, p: fired.append((k, p)))

    findings = harness_watch.watchdog_findings()

    gate_events = [p for k, p in fired if k == "gate_waiting"]
    assert len(gate_events) == 1  # chỉ gate cũ, fire đúng 1 lần
    assert gate_events[0]["gateKind"] == "plan"
    assert gate_events[0]["waitingMinutes"] >= 120
    # tick 2: không fire lại
    harness_watch.watchdog_findings()
    assert len([p for k, p in fired if k == "gate_waiting"]) == 1
    assert not [f for f in findings if f["kind"] == "captain_missing"]
