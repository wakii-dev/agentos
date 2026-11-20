"""#2374 — a handoff child reads its person's live bearer from the ancestor's slot, and the
chat card names the real cause of an ``awaiting_login`` wait (session vs connection).

Evidence run_5c3ffb60fbb3464e (2026-11-20): handoff child, empty own slot ⇒ PersonSessionExpired
⇒ parked ``mcp-session`` ⇒ chat said "register a PAT" although the PAT was fine.
"""
from __future__ import annotations

import asyncio
import base64
import json
import time

import pytest

from services.runtime.activities import handoff
from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_stream as stream
from services.runtime.tools import mcp_user_token as ut

TENANT, PERSON = "fptshop", "ngannn10"


def _jwt(exp_in: int) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + exp_in}).encode()).decode()
    return f"h.{body.rstrip('=')}.s"


class FakeVault:
    def __init__(self):
        self.items: dict[str, bytes] = {}
        self.reads: list[dict] = []

    def put(self, key, blob, *, actor=None, source_system=None, tenant_id=None, ttl_seconds=None):
        self.items[key] = blob

    def bind_worker(self, key, worker_id, *, bound_by=None):
        pass

    def get(self, key, *, tenant_id=None, **access):
        self.reads.append(access)
        return self.items.get(key)


def _runs(monkeypatch, **rows):
    monkeypatch.setattr(handoff, "_run_row", lambda _store, rid: rows.get(rid))


def _run(rid, parent=None, *, tenant=TENANT, person=PERSON, worker=None):
    inputs = {"_on_behalf_of": person} if person else {}
    if worker:
        inputs["worker_id"] = worker
    return {"run_id": rid, "workflow_id": "wf", "tenant_id": tenant, "parent_run_id": parent,
            "initiator": "handoff" if parent else person, "inputs_json": inputs}


def _load(vault):
    return ut.load_user_token(vault, tenant_id=TENANT, run_id="child", store=object(),
                              actor=PERSON)


def _parent_slot(vault, token, worker="wk_a"):
    ut.store_user_token(vault, tenant_id=TENANT, run_id="parent", token=token,
                        actor=PERSON, worker_id=worker)


def test_child_with_empty_slot_reads_the_parents_live_bearer(monkeypatch):
    vault, live = FakeVault(), _jwt(600)
    _parent_slot(vault, live)
    _runs(monkeypatch, child=_run("child", "parent"), parent=_run("parent", worker="wk_a"))
    assert _load(vault) == live
    assert vault.reads[-1]["caller_worker_id"] == "wk_a"  # read as the ancestor's worker


def test_own_slot_wins_and_nothing_is_copied(monkeypatch):
    vault, own = FakeVault(), _jwt(900)
    _parent_slot(vault, _jwt(600))
    ut.store_user_token(vault, tenant_id=TENANT, run_id="child", token=own)
    before = set(vault.items)
    _runs(monkeypatch, child=_run("child", "parent"), parent=_run("parent"))
    assert _load(vault) == own and set(vault.items) == before


@pytest.mark.parametrize("parent", [
    _run("parent", tenant="other"),            # another tenant
    _run("parent", person="someone.else"),     # another person
])
def test_other_tenant_or_person_keeps_the_old_park(monkeypatch, parent):
    vault = FakeVault()
    _parent_slot(vault, _jwt(600))
    _runs(monkeypatch, child=_run("child", "parent"), parent=parent)
    assert _load(vault) is None


def test_expired_parent_bearer_keeps_the_old_park(monkeypatch):
    vault = FakeVault()
    _parent_slot(vault, _jwt(-60))
    _runs(monkeypatch, child=_run("child", "parent"), parent=_run("parent"))
    assert _load(vault) is None


def test_no_actor_or_no_store_never_looks_up(monkeypatch):
    vault = FakeVault()
    _parent_slot(vault, _jwt(600))
    _runs(monkeypatch, child=_run("child", "parent"), parent=_run("parent"))
    assert ut.load_user_token(vault, tenant_id=TENANT, run_id="child") is None
    assert ut.load_user_token(vault, tenant_id=TENANT, run_id="child", store=object()) is None


def test_depth_is_bounded_by_the_whole_chain_depth(monkeypatch):
    vault, rows = FakeVault(), {"child": _run("child", "a1")}
    for i in range(1, handoff.MAX_CHAIN_DEPTH + 3):
        rows[f"a{i}"] = _run(f"a{i}", f"a{i + 1}")
    rows["root"] = _run("root")
    last = f"a{handoff.MAX_CHAIN_DEPTH + 2}"
    rows[last] = _run(last, "root")
    ut.store_user_token(vault, tenant_id=TENANT, run_id="root", token=_jwt(600))
    _runs(monkeypatch, **rows)
    assert _load(vault) is None  # root is beyond MAX_CHAIN_DEPTH + 1 hops


def test_the_last_run_of_a_reentered_chain_still_finds_the_root_slot(monkeypatch):
    # #2373: W1-01 → W1-02 → W1-01' → UC → W1-02' → W1-04 — the root is MAX_CHAIN_DEPTH - 1
    # ancestors above the last run (more than the per-segment MAX_DEPTH).
    vault, rows = FakeVault(), {"child": _run("child", "a1")}
    n = handoff.MAX_CHAIN_DEPTH - 1
    for i in range(1, n):
        rows[f"a{i}"] = _run(f"a{i}", f"a{i + 1}")
    rows[f"a{n}"] = _run(f"a{n}")
    assert n > handoff.MAX_DEPTH + 1
    ut.store_user_token(vault, tenant_id=TENANT, run_id=f"a{n}", token=_jwt(600))
    _runs(monkeypatch, **rows)
    assert _load(vault)


# ── the card names the cause ─────────────────────────────────────────────────

def test_session_wait_card_has_session_text_and_kind():
    card = cards.run_status(run_id="r", workflow_id="w", phase="awaiting_login",
                            wait_kind="session")
    assert card["wait_kind"] == "session" and card["status_text"] == cards.SESSION_WAIT_TEXT


def test_connection_or_unknown_wait_keeps_the_old_text():
    for kind in ("connection", None):
        card = cards.run_status(run_id="r", workflow_id="w", phase="awaiting_login",
                                wait_kind=kind)
        assert card["status_text"] == cards._PHASE_TEXT["awaiting_login"]
    # kind never leaks onto another phase
    assert "wait_kind" not in cards.run_status(run_id="r", workflow_id="w", phase="running",
                                               wait_kind="session")


def test_relay_passes_the_wait_kind_of_the_parked_run():
    async def go():
        out = []
        async for c in stream.relay_run_status(
                run_id="r", workflow_id="w", steps_total=1,
                read_run=lambda: {"status": "awaiting_login"},
                read_wait_kind=lambda: "session"):
            out.append(c)
        return out
    (card,) = asyncio.run(go())
    assert card["wait_kind"] == "session"
