"""Reviewer actions of the capability review screen (R1-UI: T-4b screen, T-19b, R-3).

* Editing a card stores the edit as the NEXT draft through the one card writer
  (``cards.upsert_draft``); EN text stamps ``en.reviewed_by``; slots/source are not
  editable; approval stays a separate step.
* ``events.confirm`` only SUGGESTS a tenant-wide example: the curation queue lists
  confirmed turns; approving writes ``origin='curated'`` with ``owner_sub IS NULL``
  (audited); rejecting keeps the same (label, text) out of the queue for good.
"""
from __future__ import annotations

import contextlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_capabilities
from services.runtime.capabilities import cards, review
from services.runtime.intent import events
from services.tests._capability_support import (
    TENANT, WF_SHARED, Caller, fake_embed, seed_registry,
)

ADMIN = Caller(username="cap.reviewer", roles=("platform.admin",))


@pytest.fixture
def client(pg_conn, monkeypatch):
    seed_registry(pg_conn)
    monkeypatch.setattr(routes_capabilities, "_connection",
                        lambda: lambda: contextlib.nullcontext(pg_conn))
    monkeypatch.setattr("services.runtime.intent.router.embed", fake_embed)
    app = FastAPI()
    app.include_router(routes_capabilities.router)
    for route in routes_capabilities.router.routes:
        for dep in route.dependant.dependencies:
            app.dependency_overrides[dep.call] = lambda: ADMIN
    with TestClient(app) as c:
        c.conn = pg_conn
        yield c


def _draft_id(client) -> str:
    client.post("/capabilities/cards/generate", json={"workflow_ids": [WF_SHARED]})
    items = client.get("/capabilities/cards", params={
        "status": "draft", "label": f"workflow:{WF_SHARED}"}).json()["items"]
    return items[-1]["id"]


def _audit(conn, event: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT actor, payload_json FROM audit_events WHERE event_type=%s "
                    "AND tenant_id=%s ORDER BY id", (event, TENANT))
        return list(cur.fetchall())


def test_an_edit_becomes_the_next_draft_and_stamps_the_en_review(client):
    first = _draft_id(client)
    resp = client.put(f"/capabilities/cards/{first}", json={
        "vi": {"purpose": "  Tổng hợp   số dư cuối kỳ. "},
        "en": {"name": "Shared balance report", "purpose": "Summarise closing balances.",
               "examples": ["run the balance report", "run the balance report", ""]},
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["created"] is True and body["from_card"] == first
    assert body["card_id"] != first
    new = cards.get_card(client.conn, tenant_id=TENANT, card_id=body["card_id"])
    old = cards.get_card(client.conn, tenant_id=TENANT, card_id=first)
    assert new["status"] == "draft" and old["status"] == "retired"
    assert new["body"]["vi"]["purpose"] == "Tổng hợp số dư cuối kỳ."
    assert new["body"]["en"]["examples"] == ["run the balance report"]
    assert new["body"]["en"]["reviewed_by"] == ADMIN.username
    assert new["body"]["slots"] == old["body"]["slots"]
    assert new["body"]["source"] == old["body"]["source"]
    assert [r["payload_json"]["from_card"] for r in
            _audit(client.conn, review.EVENT_REVISED)] == [first]
    # the same edit again is a no-op (same hash), approval is separate and still works
    again = client.put(f"/capabilities/cards/{body['card_id']}", json={
        "en": {"name": "Shared balance report"}})
    assert again.json()["created"] is False
    assert client.post(f"/capabilities/cards/{body['card_id']}/approve").status_code == 200


def test_edit_refusals(client):
    first = _draft_id(client)
    assert client.put(f"/capabilities/cards/{first}",
                      json={"vi": {"name": "   "}}).status_code == 422
    assert client.put(f"/capabilities/cards/{first}",
                      json={"slots": []}).status_code == 422          # not editable
    assert client.put(f"/capabilities/cards/{first}",
                      json={"vi": {"examples": ["a", "b", "c", "d"]}}).status_code == 422
    assert client.put("/capabilities/cards/nope", json={"vi": {}}).status_code == 404
    client.post(f"/capabilities/cards/{first}/retire", json={"reason": "rejected"})
    assert client.put(f"/capabilities/cards/{first}",
                      json={"vi": {"name": "x"}}).status_code == 409


def _confirmed_turn(conn, turn: str, text: str, *, routed: str, chosen: str | None = None):
    events.write_intent_event(conn, tenant_id=TENANT, principal_sub="cap.caller",
                              surface="chat", turn_id=turn, text_redacted=text,
                              decision="route", target=routed)
    events.confirm(conn, tenant_id=TENANT, turn_id=turn, confirmed_by="cap.caller",
                   chosen_label=chosen, embed=fake_embed)


def _curated(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT label, text, owner_sub, source_ref, confirmed_by FROM "
                    "intent_example WHERE tenant_id=%s AND origin='curated'", (TENANT,))
        return list(cur.fetchall())


def test_confirmed_turns_are_suggested_then_curated_tenant_wide(client):
    label = f"workflow:{WF_SHARED}"
    _confirmed_turn(client.conn, "t1", "làm báo cáo số dư giúp mình", routed=label)
    _confirmed_turn(client.conn, "t2", "hỏi quy định nghỉ phép", routed=label,
                    chosen="kb:default")
    events.write_intent_event(client.conn, tenant_id=TENANT, principal_sub="cap.caller",
                              surface="chat", turn_id="t3", text_redacted="chưa xác nhận",
                              decision="route", target=label)       # not confirmed
    assert _curated(client.conn) == []          # confirm alone never writes tenant-wide
    queue = client.get("/capabilities/curation").json()
    assert [(i["text"], i["label"], i["verdict"]) for i in queue["items"]] == [
        ("hỏi quy định nghỉ phép", "kb:default", "corrected"),
        ("làm báo cáo số dư giúp mình", label, "confirmed")]
    page = client.get("/capabilities/curation", params={"limit": 1}).json()
    assert page["has_more"] is True
    rest = client.get("/capabilities/curation",
                      params={"cursor": page["next_cursor"]}).json()["items"]
    assert [i["text"] for i in rest] == ["làm báo cáo số dư giúp mình"]

    ok = client.post(f"/capabilities/curation/{queue['items'][1]['event_id']}/approve")
    assert ok.status_code == 200 and ok.json()["status"] == "curated"
    assert _curated(client.conn) == [{
        "label": label, "text": "làm báo cáo số dư giúp mình", "owner_sub": None,
        "source_ref": f"event:{queue['items'][1]['event_id']}",
        "confirmed_by": ADMIN.username}]
    assert len(_audit(client.conn, review.EVENT_CURATED)) == 1

    bad = queue["items"][0]["event_id"]
    assert client.post(f"/capabilities/curation/{bad}/reject",
                       json={"reason": "x"}).status_code == 422
    assert client.post(f"/capabilities/curation/{bad}/reject",
                       json={"reason": "câu hỏi quy định"}).status_code == 200
    assert client.get("/capabilities/curation").json()["items"] == []
    # decided items are not pending any more; the same text confirmed again stays out
    assert client.post(f"/capabilities/curation/{bad}/approve").status_code == 404
    _confirmed_turn(client.conn, "t4", "hỏi quy định nghỉ phép", routed=label,
                    chosen="kb:default")
    assert client.get("/capabilities/curation").json()["items"] == []


def test_a_suggestion_for_an_unpublished_workflow_is_refused(client):
    _confirmed_turn(client.conn, "t9", "chạy quy trình đã gỡ", routed="workflow:wf_gone")
    item = client.get("/capabilities/curation").json()["items"][0]
    resp = client.post(f"/capabilities/curation/{item['event_id']}/approve")
    assert resp.status_code == 409 and _curated(client.conn) == []
