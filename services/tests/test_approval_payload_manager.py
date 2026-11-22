"""The approval payload says WHO the manager is — or honestly says nothing.

Routing is by role; attribution is by person. Golden 2 b12 reads
``payload_json.manager.source`` to prove the platform can say where "sếp" came
from (``keycloak`` | ``hrm`` | ``user_override``) instead of implying it knows.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager

import pytest

from services.runtime.directory import approval_payload as mod
from services.runtime.directory.manager_lookup import ManagerNotFound, ManagerRef

TENANT = "fptshop"
USER = "finance.lead"


class FakeStore:
    def __init__(self, run: dict | None):
        self._run = run

    def get_run(self, run_id):
        return self._run

    @contextmanager
    def _conn(self):
        yield object()


def _run_row():
    return {"run_id": "run_1", "tenant_id": TENANT, "initiator": USER,
            "inputs_json": {"chain": TENANT, "initiator": USER}}


def _manager():
    return ManagerRef(username="finance.approver", email="a@example.test",
                      display_name="Trưởng phòng", source="user_override",
                      resolved_at="2026-10-16T00:00:00Z")


def _call(store, payload=None, summary="Đơn xin nghỉ phép"):
    return asyncio.run(mod.approval_payload(store, "run_1", payload, summary=summary))


def test_the_manager_is_attached_with_its_source(monkeypatch):
    async def _resolve(conn, *, tenant_id, username, **kw):
        assert (tenant_id, username) == (TENANT, USER)
        return _manager()

    monkeypatch.setattr(
        "services.runtime.directory.manager_lookup.resolve_manager", _resolve)
    out = _call(FakeStore(_run_row()))
    assert out["manager"]["username"] == "finance.approver"
    assert out["manager"]["source"] == "user_override"
    assert out["summary"] == "Đơn xin nghỉ phép"


def test_an_unknown_manager_leaves_the_payload_without_one(monkeypatch):
    """Fail SOFT: the request still has to exist and route by role."""
    async def _resolve(conn, **kw):
        raise ManagerNotFound("không tra được")

    monkeypatch.setattr(
        "services.runtime.directory.manager_lookup.resolve_manager", _resolve)
    out = _call(FakeStore(_run_row()))
    assert "manager" not in out and out["summary"]


def test_a_directory_crash_cannot_block_the_approval(monkeypatch):
    async def _resolve(conn, **kw):
        raise RuntimeError("directory down")

    monkeypatch.setattr(
        "services.runtime.directory.manager_lookup.resolve_manager", _resolve)
    out = _call(FakeStore(_run_row()))
    assert "manager" not in out and out["summary"]


def test_a_caller_supplied_manager_is_never_overwritten(monkeypatch):
    async def _resolve(conn, **kw):  # pragma: no cover - must not be called
        raise AssertionError("resolve_manager must not run")

    monkeypatch.setattr(
        "services.runtime.directory.manager_lookup.resolve_manager", _resolve)
    given = {"manager": {"username": "someone.else", "source": "keycloak"}}
    out = _call(FakeStore(_run_row()), payload=given)
    assert out["manager"]["username"] == "someone.else"


@pytest.mark.parametrize("run", [None, {}, {"tenant_id": "", "initiator": ""}])
def test_a_run_without_identity_is_not_guessed(run):
    out = _call(FakeStore(run))
    assert "manager" not in out
    assert out["summary"] == "Đơn xin nghỉ phép"


def test_the_ticket_card_is_added_after_the_manager_and_keeps_it(monkeypatch):
    """Ticket enrichment (``approval_ticket``) sits next to ``manager``: both survive."""
    seen = {}

    async def _enrich(store, run_id, payload, *, step=None, step_id=None, **kw):
        seen.update(step_id=step_id, had_manager="manager" in payload)
        return {**payload, "title": "Cấp quyền"}

    monkeypatch.setattr("services.runtime.approval_ticket.enrich_card", _enrich)
    given = {"manager": {"username": "someone.else", "source": "keycloak"}}
    out = asyncio.run(mod.approval_payload(
        FakeStore(_run_row()), "run_1", given, summary="s", step_id="s_ok"))
    assert seen == {"step_id": "s_ok", "had_manager": True}
    assert out["title"] == "Cấp quyền" and out["manager"]["username"] == "someone.else"
