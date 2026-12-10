"""#3044 (FADS-53554) — a mail reply roots a fresh hand-off chain.

The mail result run is minted by the reply scan hours after the send. Counted as the next
step of the send, W1-01 → UC → mail send → mail result already used ``MAX_DEPTH``, so the
result's hand to W1-02 / W1-04 was refused (``HandoffDepthExceeded``). A ticket that first
went through W1-02 to get its Monitor had also used its one re-entry. ``event_root`` (set only
by platform code, ``start_handoff(event_root=True)``) starts depth and re-entry again below
the result run while ``parent_run_id`` stays. Helpers and the PG ``store`` fixture come from
``test_dwf_handoff``.
"""
from __future__ import annotations

import pytest

from services.tests.test_dwf_handoff import _handoff, _hop, _refused, _run, _wf, store  # noqa: F401

_INPUTS = {"ticket": {"key": "AMS-1"}}


def _event_hop(store, parent: str, target: str) -> str:
    from services.runtime.activities.handoff import start_handoff

    return start_handoff(store, {"parent_run_id": parent, "step_id": "mail_reply_result",
                                 "target_workflow": target, "inputs": _INPUTS},
                         event_root=True)["run_id"]


def _flows(store):
    return (_wf(store, w) for w in ("wf_ev_w01", "wf_ev_w02", "wf_ev_uc", "wf_ev_send",
                                    "wf_ev_result", "wf_ev_w04"))


def _to_result(store, tmp_path, *, monitor_first: bool, event_root: bool = True) -> str:
    """The FADS-53554 chain up to the mail result run (``monitor_first``: the ticket had no
    Monitor, so W1-02 set it and handed back to W1-01 with ``allow_reentry``)."""
    w01, w02, uc, send, result, _ = _flows(store)
    r = _run(store, w01, tmp_path)
    if monitor_first:
        r = _hop(store, r, w02, tmp_path)
        r = _hop(store, r, w01, tmp_path, allow_reentry=True)
    r = _hop(store, r, uc, tmp_path)
    r = _hop(store, r, send, tmp_path)
    return _event_hop(store, r, result) if event_root else _hop(store, r, result, tmp_path)


@pytest.mark.parametrize("monitor_first", [True, False])
def test_mail_result_hands_to_w1_02_and_w1_04(store, tmp_path, monitor_first):
    result = _to_result(store, tmp_path, monitor_first=monitor_first)
    assert _hop(store, result, "wf_ev_w02", tmp_path)          # agree ⇒ W1-02
    assert _hop(store, result, "wf_ev_w04", tmp_path, item_key="reject")  # reject ⇒ W1-04


def test_without_the_event_root_the_hand_is_refused(store, tmp_path):
    """Red path (the FADS-53554 failure)."""
    result = _to_result(store, tmp_path, monitor_first=True, event_root=False)
    _refused(lambda: _handoff(store, result, "wf_ev_w02"), "HandoffDepthExceeded")


def test_a_step_cannot_declare_the_event_root(store, tmp_path):
    """The marker is a ``start_handoff`` argument; the same key in a step payload is
    ignored, so a pack can not lift the depth limit."""
    result = _to_result(store, tmp_path, monitor_first=True, event_root=False)
    _refused(lambda: _handoff(store, result, "wf_ev_w02", event_root=True),
             "HandoffDepthExceeded")


def test_the_new_root_still_checks_loops(store, tmp_path):
    result = _to_result(store, tmp_path, monitor_first=False)
    w02 = _hop(store, result, "wf_ev_w02", tmp_path)
    _refused(lambda: _handoff(store, w02, "wf_ev_result"), "HandoffLoop")


def test_the_new_root_has_its_own_reentry(store, tmp_path):
    """W1-02 after the reply may continue back to W1-01 although the ticket's first W1-02
    already used the chain's one re-entry. Red when reverted: ``HandoffLoop``."""
    result = _to_result(store, tmp_path, monitor_first=True)
    w02 = _hop(store, result, "wf_ev_w02", tmp_path)
    assert _hop(store, w02, "wf_ev_w01", tmp_path, allow_reentry=True)


def test_the_ticket_root_is_found_across_the_reply(store, tmp_path):
    """The longest real chain (no Monitor first): W1-01 → W1-02 → W1-01 → UC → send →
    result (event root) → W1-02 = 7 runs. ``root_run`` must still reach the W1-01 at the top,
    or a card of the last W1-02 loses its ticket (scan block, «Chạy lỗi»). Red when reverted."""
    from services.runtime.run_lineage import root_run
    from services.tests.test_dwf_handoff import TENANT

    result = _to_result(store, tmp_path, monitor_first=True)
    last = _hop(store, result, "wf_ev_w02", tmp_path)
    with store._conn() as conn:
        top = root_run(store, conn, last, TENANT)
        first = store._fetchone(conn, "SELECT run_id FROM runs WHERE workflow_id = %s "
                                      "AND parent_run_id IS NULL", ("wf_ev_w01",))
    assert top is not None and top["run_id"] == first["run_id"]


@pytest.mark.asyncio
async def test_mail_reply_delivery_roots_a_fresh_chain(monkeypatch):
    from services.runtime.activities import mail_flows

    seen = {}

    def fake_start(store, payload, **kw):
        seen.update(payload=payload, kw=kw)
        return {"dispatched": True}
    monkeypatch.setattr(mail_flows, "start_handoff", fake_start)
    row = {"run_id": "run_send", "request_id": "req-1", "result_target": "wf_r",
           "result": {"status": "replied"}}
    await mail_flows._deliver(object(), row, ["wf_r"])
    assert seen["kw"] == {"event_root": True}
    assert seen["payload"]["parent_run_id"] == "run_send"   # parentage kept
