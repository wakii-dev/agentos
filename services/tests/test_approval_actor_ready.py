"""The person a per-item write acts as has no usable PAT ⇒ the approval stays «Chờ duyệt»
(#2156, spec ams-w1-02-aegis D-6, R-11…R-14).

Live symptom: a W1-02 card was approved while the ticket's Monitor had no PAT with the
unattended-write consent; the run then parked on ``awaiting_login`` AFTER the decision — the
card said «Đã duyệt», the ticket was never written and nobody on the approvals page knew.

Real PostgreSQL clone + real DDL + the in-memory vault double, through the real routes. The
only stubs: the Temporal signal delivery (recorded, so "no signal" is asserted) and, where
named, the directory / cross-tenant grant seams.

Red when reverted:
  * ``with_actor_readiness`` dropped from ``list_approvals``     → test_*_list_*
  * ``refuse_if_actor_not_ready`` dropped from ``decide``        → test_approve_*_is_409_*
  * ``status``/``amendments`` early return in the gate           → test_reject_*, test_amended_*
  * consent filter (TD-2089) in ``actor_can_comment``            → test_personal_consent_*
  * no ``actor_ref`` on the card row ⇒ nothing checked (AD-W2-15) → test_card_without_*
  * DirectoryUnavailableError skipped (AD-W2-13)                 → test_directory_down_*
  * HOME PAT read in ``actor_can_comment`` (OQ-9)                → test_home_pat_*
  * the gate in ``decide_refusal``                               → test_decide_refusal_*
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import Principal, make_dev_token
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_person_pat import AUTO_COMMENT_CONSENT_VERSION

from ._mcp_credentials_support import SERVER, TENANT, future, seed, vault  # noqa: F401

MONITOR = "giamsat.mau"
PAT = "pat-monitor-MMMM1111MMMM2222"  # synthetic, test-only
APPROVER = "finance.approver"


def _bearer(username: str = APPROVER) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def signals(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    async def _deliver(approval_id, appr, status, *args, **kwargs):
        sent.append({"approval_id": approval_id, "status": status})
        return {"approval_id": approval_id, "status": status, "terminal": True}

    monkeypatch.setattr(app_module, "_deliver_approval_signal", _deliver)
    return sent


@pytest.fixture
def store(monkeypatch, pg_store, pg_conn):
    from services.api import routes_runs

    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    seed(pg_conn, strategy="item_actor_pat")  # the per-item write's server, tenant fptshop
    return pg_store


def _row(actor_ref: str | None = MONITOR, *, actor: str = "item") -> dict:
    row = {"step_id": "s06b[0]", "server": SERVER, "tool": "search", "conditional": False,
           "arguments": {"issue_key": "TADS-1", "body": "Đã gắn Monitor."}, "actor": actor,
           "actor_name": actor_ref or "", "ticket": "TADS-1", "ticket_url": ""}
    if actor_ref is not None:
        row["actor_ref"] = actor_ref
    return row


def _card(store, rows: list[dict] | None = None) -> tuple[str, str]:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_actor_ready", "n", "published"))
    run_id = store.create_run("wf_actor_ready", "1", {"chain": TENANT},
                              workspace="/tmp/ws", initiator="finance.lead")
    store.set_run_status(run_id, "awaiting_approval")
    payload = {"title": "Gắn Monitor TADS-1",
               "planned_actions": [_row()] if rows is None else rows}
    return run_id, store.create_approval(run_id, "s05_approval", APPROVER, payload)


def _register(conn, vault, consent: str = AUTO_COMMENT_CONSENT_VERSION) -> None:
    mc.register_credential(conn, vault, tenant_id=TENANT, owner_sub=MONITOR, server_key=SERVER,
                           secret=PAT, expires_at=future(), consent_text_version=consent,
                           actor=MONITOR)
    conn.commit()


def _listed(client, approval_id: str) -> dict:
    r = client.get("/approvals?status=pending", headers=_bearer())
    assert r.status_code == 200, r.text
    return next(a for a in r.json() if a["approval_id"] == approval_id)


MISSING = [{"actor": MONITOR, "system": SERVER, "system_label": "Tracker"}]


def test_monitor_without_pat_shows_on_the_list_as_not_ready(client, store):
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"] == {"ready": False, "missing": MISSING}


def test_personal_consent_pat_is_not_ready(client, store, pg_conn, vault):
    _register(pg_conn, vault, consent=mc.PERSONAL_PAT_CONSENT_VERSION)  # TD-2089
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"]["ready"] is False


def test_approve_while_not_ready_is_409_and_writes_nothing(client, store, signals):
    run_id, appr = _card(store)
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer())
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "APPROVAL_ACTOR_NOT_READY"
    assert body["type"].endswith("/approval-actor-not-ready")
    assert body["reason"] == "actor_not_ready" and body["missing"] == MISSING
    assert MONITOR in body["detail"]
    row = store.get_approval(appr)
    assert row["status"] == "pending" and not row["decided_by"] and row["signatures"] == []
    assert store.get_run(run_id)["status"] == "awaiting_approval"
    assert signals == []  # no signal ⇒ no comment / field update / transition


def test_reject_is_always_allowed(client, store, signals):
    _, appr = _card(store)
    r = client.post(f"/approvals/{appr}/decide",
                    json={"status": "rejected", "reason_note": "Monitor sai người, từ chối."},
                    headers=_bearer())
    assert r.status_code == 200, r.text
    assert store.get_approval(appr)["status"] == "rejected"
    assert [s["status"] for s in signals] == ["rejected"]


def test_registering_the_pat_clears_the_card_and_approval_goes_through(
        client, store, pg_conn, vault, signals):
    _, appr = _card(store)
    assert _listed(client, appr)["actor_readiness"]["ready"] is False
    _register(pg_conn, vault)
    assert _listed(client, appr)["actor_readiness"] == {"ready": True, "missing": []}
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer())
    assert r.status_code == 200, r.text
    assert store.get_approval(appr)["status"] == "approved"
    assert [s["status"] for s in signals] == ["approved"]


@pytest.mark.parametrize("rows", [
    [_row(None)],                    # a card created before #2156: no actor_ref (AD-W2-15)
    [_row("")],                      # no Monitor named: the for_each fallback's business
    [_row(MONITOR, actor="owner")],  # not a per-item write
    [],
], ids=["legacy-row", "blank-actor", "owner-row", "no-rows"])
def test_card_without_a_pat_attributed_row_is_not_checked(client, store, signals, rows):
    _, appr = _card(store, rows)
    assert "actor_readiness" not in _listed(client, appr)
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer())
    assert r.status_code == 200, r.text


def test_amended_decision_is_not_gated(store):
    from services.api._approval_actor_ready import refuse_if_actor_not_ready

    _, appr = _card(store)
    row = store.get_approval(appr)
    refuse_if_actor_not_ready(store, row, appr, amendments={"monitor": "nguoi.khac"})  # AD-W2-14
    refuse_if_actor_not_ready(store, row, appr, status="rejected")


def test_two_rows_of_one_person_and_system_name_them_once(client, store):
    _, appr = _card(store, [_row(), {**_row(), "step_id": "s07c[0]", "tool": "transition"}])
    assert _listed(client, appr)["actor_readiness"]["missing"] == MISSING


def test_directory_down_is_not_missing(store, monkeypatch):
    from services.api._approval_actor_ready import actor_gaps
    from services.runtime import directory_subject as ds
    from services.runtime.keycloak_client import DirectoryUnavailableError

    def _down(_email):
        raise DirectoryUnavailableError("keycloak directory not reachable")

    monkeypatch.setattr(ds, "find_enabled_user_by_email", _down)
    _, appr = _card(store, [_row("GiamSat@fpt.com")])
    assert actor_gaps(store, store.get_approval(appr)) == []  # AD-W2-13: never blocks


def test_decide_refusal_names_the_missing_pat(store):
    from services.api.routes_approvals import decide_refusal

    _, appr = _card(store)
    approver = Principal(username=APPROVER, email="", name="", roles=[APPROVER], groups=[],
                         tenant_id=TENANT)
    assert "PAT" in (decide_refusal(store, appr, approver) or "")


# ── OQ-9: a HOME-tenant PAT under a live grant is what the call would use ────────────

def test_home_pat_under_a_grant_counts_as_ready(monkeypatch):
    from services.runtime.tools import mcp_person_pat as mpp
    from services.runtime.workers import cross_tenant_staff as xts

    asked: list[str] = []

    def _cred(conn, *, tenant_id, person, server_key, system, consent_text_version=None):
        asked.append(tenant_id)
        assert consent_text_version == AUTO_COMMENT_CONSENT_VERSION
        return {"id": "cred_home"} if tenant_id == "long_chau" else None

    monkeypatch.setattr(mpp, "person_credential", _cred)
    monkeypatch.setattr(mpp, "system_of", lambda conn, **kw: SERVER)
    state = {"access": xts.Access("active", SimpleNamespace(tenant_id="long_chau"))}
    monkeypatch.setattr(xts, "access", lambda conn, **kw: state["access"])

    def ready() -> bool:
        return mpp.actor_can_comment(None, tenant_id=TENANT, person=MONITOR, server_key=SERVER)

    assert ready() is True and asked == [TENANT, "long_chau"]  # run tenant first (AD-1)
    state["access"] = xts.Access("none")
    assert ready() is False
    state["access"] = xts.Access("revoked", SimpleNamespace(tenant_id="long_chau"))
    assert ready() is False  # the call would refuse finally — not ready, nothing raised
