"""A person's hand takes over the pending card of an automatic chain (trace TADS-68504 /
TADS-68531, 2026-12-09; ``activities.handoff_takeover``).

The ticket poll handed INC-19.1 first, before the ticket had a Monitor: its W1-02 card waited
for a human. The person then ran the ticket from the chat and W1-01 reused that hand — the
person's approval never reached the old card and the ticket got no comment.

PG-backed (``pg_store``). Red when reverted:
  * drop the ``takeover`` call in ``start_handoff`` → ``test_a_person_hand_*``;
  * take over a person's card / without reading both roots → ``test_a_card_a_person_*`` /
    ``test_an_automatic_hand_*``;
  * read only the hand's own run, not its chain → ``test_a_card_further_down_the_chain_*``.
"""
from __future__ import annotations

import json

import pytest

TENANT = "fptshop"
PERSON = "sub-person-to"
WORKER = "wk_to_ho"
ITEM = "TADS-68504"
TARGET_DEF = {"inputs": [{"name": "ticket", "type": "string", "required": True}],
              "steps": [{"id": "s1", "type": "noop"}]}


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'',%s)", (WORKER, TENANT, PERSON))
        for wf in ("wf_to_w1", "wf_to_uc", "wf_to_w102"):
            pg_store._exec(
                conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                      "created_by, definition_json) VALUES (%s,%s,%s,'published',%s,%s,%s::jsonb)",
                (wf, TENANT, wf, WORKER, PERSON, json.dumps(TARGET_DEF)))
    return pg_store


def _root(store, tmp_path, initiator: str) -> str:
    return store.create_run(workflow_id="wf_to_w1", workflow_version="",
                            inputs={"chain": TENANT, "_on_behalf_of": PERSON},
                            workspace=str(tmp_path), initiator=initiator)


def _hand(store, parent: str, step: str = "s07c") -> dict:
    from services.runtime.activities.handoff import start_handoff

    return start_handoff(store, {"parent_run_id": parent, "step_id": step,
                                 "target_workflow": "wf_to_uc",
                                 "inputs": {"ticket": ITEM}, "item_key": ITEM})


def _child_card(store, tmp_path, parent_run: str) -> str:
    """The use case run handed on to W1-02, whose run waits at a card: ``(card run id)``."""
    run_id = store.create_run(workflow_id="wf_to_w102", workflow_version="",
                              inputs={"chain": TENANT}, workspace=str(tmp_path),
                              initiator="handoff")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET parent_run_id=%s WHERE run_id=%s",
                    (parent_run, run_id))
    store.set_run_status(run_id, "awaiting_approval")
    store.create_approval(run_id, "s05_approval", "ams.approver", {})
    return run_id


def _succeed(store, run_id: str) -> None:
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status='succeeded', finished_at=NOW() "
                          "WHERE run_id=%s", (run_id,))


def _pending(store, run_id: str) -> int:
    return len(store.list_approvals(status="pending", run_id=run_id))


def _audits(store, event: str) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT payload_json::text AS j FROM audit_events "
                                     "WHERE event_type=%s ORDER BY id", (event,))
    return [json.loads(r["j"]) for r in rows or []]


def _auto_hand_with_card(store, tmp_path) -> tuple[dict, str]:
    first = _hand(store, _root(store, tmp_path, "ticket_poll"))
    _succeed(store, first["run_id"])
    return first, _child_card(store, tmp_path, first["run_id"])


def test_a_person_hand_takes_over_the_card_of_an_automatic_chain(store, tmp_path):
    first, card_run = _auto_hand_with_card(store, tmp_path)
    person_parent = _root(store, tmp_path, PERSON)

    again = _hand(store, person_parent)

    assert again["run_id"] != first["run_id"] and again["reused"] is False
    assert again["reuse_reason"] == "person_takes_over_auto_card"
    assert again["superseded_run_ids"] == [card_run]
    assert _pending(store, card_run) == 0
    assert store.get_run(card_run)["status"] == "cancelled"
    [audit] = _audits(store, "run.handoff.superseded")
    assert audit["reason"] == "person_takes_over_auto_card"
    assert audit["superseded_run_id"] == first["run_id"]
    assert audit["card_run_ids"] == [card_run]
    [minted] = [a for a in _audits(store, "run.handoff") if a["child_run_id"] == again["run_id"]]
    assert minted["supersedes_run_id"] == first["run_id"]


def test_a_card_further_down_the_chain_is_found(store, tmp_path):
    first, card_run = _auto_hand_with_card(store, tmp_path)
    store.set_run_status(card_run, "succeeded")              # the card sits one level lower
    deeper = _child_card(store, tmp_path, card_run)

    again = _hand(store, _root(store, tmp_path, PERSON))

    assert again["superseded_run_ids"] == [deeper] and _pending(store, deeper) == 0


def test_a_card_a_person_started_is_never_taken_over(store, tmp_path):
    first = _hand(store, _root(store, tmp_path, "someone-else"))
    _succeed(store, first["run_id"])
    card_run = _child_card(store, tmp_path, first["run_id"])

    again = _hand(store, _root(store, tmp_path, PERSON))

    assert again["run_id"] == first["run_id"] and again["reused"] is True
    assert _pending(store, card_run) == 1 and _audits(store, "run.handoff.superseded") == []


def test_an_automatic_hand_never_takes_over(store, tmp_path):
    first, card_run = _auto_hand_with_card(store, tmp_path)

    again = _hand(store, _root(store, tmp_path, "ticket_poll"))

    assert again["run_id"] == first["run_id"] and _pending(store, card_run) == 1


def test_a_chain_without_a_pending_card_is_reused(store, tmp_path):
    first = _hand(store, _root(store, tmp_path, "ticket_poll"))

    again = _hand(store, _root(store, tmp_path, PERSON))

    assert again["run_id"] == first["run_id"] and again["reused"] is True


def test_a_card_decided_first_keeps_the_old_hand(store, tmp_path, monkeypatch):
    from services.runtime.activities import handoff_single_card

    first, card_run = _auto_hand_with_card(store, tmp_path)
    monkeypatch.setattr(handoff_single_card, "supersede", lambda *a, **k: [])

    again = _hand(store, _root(store, tmp_path, PERSON))

    assert again["run_id"] == first["run_id"] and _audits(store, "run.handoff.superseded") == []


def test_an_unknown_root_never_takes_over(store, tmp_path, monkeypatch):
    from services.runtime.activities import handoff_takeover

    first, card_run = _auto_hand_with_card(store, tmp_path)
    monkeypatch.setattr(handoff_takeover, "_roots", lambda *a: (None, None))

    again = _hand(store, _root(store, tmp_path, PERSON))

    assert again["run_id"] == first["run_id"] and _pending(store, card_run) == 1
