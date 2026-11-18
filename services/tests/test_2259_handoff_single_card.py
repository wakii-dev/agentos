"""#2259 T-1 + T-2 — ``single_card``: one open card per (tenant, target, item_key)
(spec ams-w1-02-single-card R-1..R-4, D-1, D-2 and its decision table).

PG-backed (``pg_store``): every row of the decision table, the decide/cancel race both ways,
the lock, the durable cancel, the ``surfaced_at`` migration + inbox order. The step-compile
and option checks are pure.

Red when reverted (each on its own):
  * run ``live_handoff`` instead of ``decide`` for a ``single_card`` step →
    ``test_*supersede*`` / ``test_a_pending_card_with_the_same_business_keys_is_kept*``;
  * cancel the card without the ``WHERE status='pending'`` claim, or end the run when it
    returns 0 rows → ``test_a_card_decided_first_is_left_alone_*`` (both variants);
  * drop ``surfaced_at`` from the ``ORDER BY`` → ``test_surfaced_at_orders_the_inbox``;
  * compare every input instead of ``business_keys`` → ``test_only_the_business_keys_decide``;
  * reuse a finished hand without ``same_business`` / ``reuse_reason``, or reuse a hand that
    did not succeed → ``test_a_succeeded_hand_*`` / ``test_a_not_succeeded_hand_*`` /
    ``test_decide_never_reuses_*``;
  * mint a new hand when a racing decision leaves the run running (P2-1)
    → ``test_a_card_decided_first_is_left_alone_and_its_running_run_is_reused``;
  * drop the superseded ids on an own retry (P2-2) → ``test_a_retry_of_the_step_*``;
  * key the lock by the raw target / without the tenant → ``test_the_lock_is_keyed_*``;
  * accept ``business_keys: []`` anywhere (P3) → ``test_business_keys_follow_one_rule_*``.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

TENANT = "fptshop"
ACTOR = "sub-actor-sc"
WORKER = "wk_sc_ho"
ITEM = "TADS-1:conclusion"
OLD, OLDER = "2020-01-02T03:04:05+00:00", "2020-01-01T03:04:05+00:00"   # before any chain end
KEYS = ["ticket", "lane"]
TARGET_DEF = {"inputs": [{"name": "ticket", "type": "object", "required": True},
                         {"name": "note", "type": "string"},
                         {"name": "lane", "type": "enum", "values": ["a", "b"]}],
              "steps": [{"id": "s1", "type": "noop"}]}
BASE = {"ticket": {"key": "TADS-1"}, "lane": "a", "note": "lần 1"}


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                             " VALUES (%s,%s,'',%s)", (WORKER, TENANT, ACTOR))
        for wf in ("wf_sc_a", "wf_sc_b"):
            pg_store._exec(
                conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                      "created_by, definition_json) VALUES (%s,%s,%s,'published',%s,%s,%s::jsonb)",
                (wf, TENANT, wf, WORKER, ACTOR, json.dumps(TARGET_DEF)))
    return pg_store


def _parent(store, tmp_path) -> str:
    return store.create_run(workflow_id="wf_sc_a", workflow_version="",
                            inputs={"chain": TENANT, "_on_behalf_of": ACTOR},
                            workspace=str(tmp_path), initiator=ACTOR)


def _hand(store, tmp_path, *, parent: str | None = None, step: str = "s07e",
          item_key: str = ITEM, version: str | None = None, **inputs) -> dict:
    from services.runtime.activities.handoff import start_handoff

    extra = {} if version is None else {"item_version": version}
    return start_handoff(store, {
        "parent_run_id": parent or _parent(store, tmp_path), "step_id": step,
        "target_workflow": "wf_sc_b", "inputs": {**BASE, **inputs}, "item_key": item_key,
        "single_card": True, "business_keys": KEYS, **extra})


def _card(store, run_id: str) -> str:
    """The hand got to its approval step: run ``awaiting_approval`` + one pending card."""
    store.set_run_status(run_id, "awaiting_approval")
    return store.create_approval(run_id, "s05_approval", "ams.approver", {})


def _end(store, run_id: str, status: str = "succeeded", outcome: str | None = None) -> None:
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status=%s, outcome=%s, finished_at=NOW() "
                          "WHERE run_id=%s", (status, outcome, run_id))


def _pending(store) -> list[str]:
    """Run ids of the pending cards of the target — R-1: never more than one per item."""
    with store._conn() as conn:
        rows = store._fetchall(
            conn, "SELECT a.run_id FROM approvals a JOIN runs r ON r.run_id = a.run_id "
                  "WHERE r.workflow_id = 'wf_sc_b' AND a.status = 'pending' "
                  "ORDER BY a.created_at", ())
    return [r["run_id"] for r in rows]


def _runs(store) -> int:
    with store._conn() as conn:
        return store._fetchone(conn, "SELECT COUNT(*) AS n FROM runs WHERE workflow_id = "
                                     "'wf_sc_b'", ())["n"]


def _audits(store, event: str) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT payload_json::text AS j FROM audit_events "
                                     "WHERE event_type=%s ORDER BY id", (event,))
    return [json.loads(r["j"]) for r in rows or []]


# ── decision table: no hand / running / finished ───────────────────────────────────────────

def test_no_old_hand_mints_a_card_run(store, tmp_path):
    out = _hand(store, tmp_path)
    assert out["reused"] is False and "superseded_run_ids" not in out
    assert _runs(store) == 1


def test_a_running_hand_without_a_card_is_reused_even_when_the_data_changed(store, tmp_path):
    """Not at the card yet, or writing after it: never cut a run off (autonomous decision)."""
    first = _hand(store, tmp_path)
    again = _hand(store, tmp_path, lane="b", note="khác")
    assert again["run_id"] == first["run_id"] and again["reused"] is True
    assert again["reuse_reason"] == "single_card_running"
    assert store.get_run(first["run_id"])["status"] == "running"
    assert _runs(store) == 1


def test_a_card_decided_and_now_writing_is_reused(store, tmp_path):
    first = _hand(store, tmp_path)
    appr = _card(store, first["run_id"])
    store.decide_approval(appr, "approved", decided_by="ams.approver")
    store.set_run_status(first["run_id"], "running")           # W1-02 writes to Jira
    again = _hand(store, tmp_path, lane="b")
    assert again["run_id"] == first["run_id"]
    assert again["reuse_reason"] == "single_card_running"


@pytest.mark.parametrize(("status", "outcome"), [
    ("succeeded", None), ("succeeded", "rejected")])
def test_a_succeeded_hand_of_the_same_data_and_an_old_version_is_reused(
        store, tmp_path, status, outcome):
    """A re-run of the source (a second manual INC-xx run) on a ticket that did not change
    since the chain ended must not cut a second card: reused, the audit names why."""
    first = _hand(store, tmp_path, version=OLD)
    _end(store, first["run_id"], status, outcome)
    again = _hand(store, tmp_path, version=OLDER)             # not after the chain's end
    assert again["run_id"] == first["run_id"] and again["reused"] is True
    assert again["reuse_reason"] == "single_card_done:not_newer"
    assert _runs(store) == 1
    (audit,) = _audits(store, "run.handoff.reused")
    assert audit["reuse_reason"] == "single_card_done:not_newer"
    assert audit["child_run_id"] == first["run_id"] and audit["item_version"] == OLDER


def test_a_succeeded_hand_without_an_item_version_is_reused_when_the_data_agree(
        store, tmp_path):
    first = _hand(store, tmp_path)
    _end(store, first["run_id"])
    again = _hand(store, tmp_path)
    assert again["run_id"] == first["run_id"] and again["reused"] is True
    assert again["reuse_reason"] == "single_card_done:no_version"
    assert _runs(store) == 1


def test_a_succeeded_hand_of_the_same_data_is_made_again_when_the_ticket_was_updated_after(
        store, tmp_path):
    """The user removed the Monitor after the chain ended: the ticket moved on ⇒ new card."""
    first = _hand(store, tmp_path, version=OLD)
    _end(store, first["run_id"])
    updated = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    again = _hand(store, tmp_path, version=updated)
    assert again["run_id"] != first["run_id"] and again["reused"] is False
    assert _runs(store) == 2
    assert _audits(store, "run.handoff.reused") == []
    assert _audits(store, "run.handoff")[-1]["supersedes_run_id"] == first["run_id"]


@pytest.mark.parametrize("version", [None, OLDER], ids=["no-version", "old-version"])
def test_a_succeeded_hand_of_other_business_data_is_made_again(store, tmp_path, version):
    first = _hand(store, tmp_path, version=OLD)
    _end(store, first["run_id"])
    again = _hand(store, tmp_path, version=version, lane="b")
    assert again["run_id"] != first["run_id"] and again["reused"] is False
    assert _runs(store) == 2


@pytest.mark.parametrize("status", ["failed", "degraded", "cancelled", "partially_failed"])
def test_a_not_succeeded_hand_is_made_again_even_for_the_same_data(store, tmp_path, status):
    first = _hand(store, tmp_path, version=OLD)
    _end(store, first["run_id"], status)
    again = _hand(store, tmp_path, version=OLDER)
    assert again["run_id"] != first["run_id"] and again["reused"] is False
    assert _runs(store) == 2


def test_decide_never_reuses_a_finished_hand_that_did_not_succeed(store):
    """``latest_hand`` filters the retryable statuses today; ``decide`` must not depend on
    that — a failed hand handed to it directly is still never reused."""
    from services.runtime.activities.handoff_single_card import decide

    found = {"spawn_key": "other", "run_id": "run_x", "status": "failed", "item_version": OLD}
    verdict = decide(store, found=found, old_inputs=BASE, new_inputs=BASE, business_keys=KEYS,
                     own_key="mine", tenant_id=TENANT, target_id="wf_sc_b", item_key=ITEM,
                     parent_run_id="run_p", step_id="s07e", actor=ACTOR, item_version=OLDER)
    assert verdict.existing is None and verdict.superseded_run_ids == ()


# ── decision table: pending card ───────────────────────────────────────────────────────────

def test_a_pending_card_with_the_same_business_keys_is_kept_and_pushed_up(store, tmp_path):
    """R-2: no new run; the card moves to the top of the inbox; ``surfaced_at`` written."""
    first = _hand(store, tmp_path)
    kept = _card(store, first["run_id"])
    other = _hand(store, tmp_path, item_key="TADS-2:conclusion", ticket={"key": "TADS-2"})
    newer = _card(store, other["run_id"])
    assert [r["approval_id"] for r in store.list_approvals(status="pending")] == [newer, kept]

    again = _hand(store, tmp_path, note="lần 2")          # ``note`` is not a business key
    assert again["run_id"] == first["run_id"] and again["reused"] is True
    assert again["reuse_reason"] == "single_card_bumped"
    assert _runs(store) == 2 and _pending(store) == [first["run_id"], other["run_id"]]
    top = store.list_approvals(status="pending")
    assert [r["approval_id"] for r in top] == [kept, newer]
    assert top[0]["surfaced_at"] is not None and top[1]["surfaced_at"] is None
    assert [e["child_run_id"] for e in _audits(store, "run.handoff.bumped")] == [
        first["run_id"]]
    assert _audits(store, "run.handoff.superseded") == []
    assert store.get_run(first["run_id"])["status"] == "awaiting_approval"


def test_a_pending_card_with_changed_business_keys_is_superseded(store, tmp_path):
    """R-1 + R-3: old card ``cancelled``, old run ``cancelled``, exactly one pending card
    after the new hand reaches its own card."""
    first = _hand(store, tmp_path)
    old_card = _card(store, first["run_id"])
    out = _hand(store, tmp_path, lane="b")
    assert out["run_id"] != first["run_id"] and out["reused"] is False
    assert out["superseded_run_ids"] == [first["run_id"]]
    card = store.get_approval(old_card)
    assert card["status"] == "cancelled" and card["decided_by"] == "system:superseded"
    old_run = store.get_run(first["run_id"])
    assert old_run["status"] == "cancelled" and "Superseded" in old_run["error"]
    assert _pending(store) == []
    _card(store, out["run_id"])
    assert _pending(store) == [out["run_id"]]
    (audit,) = _audits(store, "run.handoff.superseded")
    assert audit["superseded_run_id"] == first["run_id"]
    assert audit["approval_ids"] == [old_card] and audit["item_key"] == ITEM
    assert any(e["approval_id"] == old_card and e["reason"] == "superseded"
               for e in _audits(store, "approval.cancelled"))
    started = _audits(store, "run.handoff")[-1]
    assert started["supersedes_run_id"] == first["run_id"]
    # the new hand is the live one: a re-scan with its data keeps it
    again = _hand(store, tmp_path, lane="b")
    assert again["run_id"] == out["run_id"] and again["reuse_reason"] == "single_card_bumped"


def test_only_the_business_keys_decide(store, tmp_path):
    first = _hand(store, tmp_path)
    _card(store, first["run_id"])
    assert _hand(store, tmp_path, note="đổi")["run_id"] == first["run_id"]   # not a key
    assert _hand(store, tmp_path, ticket={"key": "TADS-1", "x": 1})["run_id"] != first["run_id"]


def test_item_keys_of_two_stages_never_replace_each_other(store, tmp_path):
    """``TADS-1`` (field card) and ``TADS-1:conclusion`` are different items (R-1)."""
    field = _hand(store, tmp_path, item_key="TADS-1")
    _card(store, field["run_id"])
    conclusion = _hand(store, tmp_path)
    _card(store, conclusion["run_id"])
    assert conclusion["run_id"] != field["run_id"]
    assert sorted(_pending(store)) == sorted([field["run_id"], conclusion["run_id"]])
    assert _hand(store, tmp_path, item_key="TADS-1", lane="b")["superseded_run_ids"] == [
        field["run_id"]]
    assert store.get_run(conclusion["run_id"])["status"] == "awaiting_approval"


def test_a_system_retry_of_the_same_step_gets_its_own_run_untouched(store, tmp_path):
    parent = _parent(store, tmp_path)
    first = _hand(store, tmp_path, parent=parent)
    card = _card(store, first["run_id"])
    retry = _hand(store, tmp_path, parent=parent)
    assert retry["run_id"] == first["run_id"] and retry["reused"] is False
    assert store.get_approval(card)["surfaced_at"] is None            # not even pushed up
    assert store.get_approval(card)["status"] == "pending"


# ── the decide / cancel race (R-3) ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("lane", ["b", "a"], ids=["changed-data", "same-data"])
def test_a_card_decided_first_is_left_alone_and_its_running_run_is_reused(
        store, tmp_path, monkeypatch, lane):
    """The approver decides between our read of the pending card and our write (the cancel,
    or the push of an unchanged card): the claim matches 0 rows ⇒ the card is NOT cancelled,
    the run is NOT ended, and — the run still going on with that decision — it is reused
    (``single_card_running``), never a second card next to it (R-1/R-3)."""
    first = _hand(store, tmp_path)
    card = _card(store, first["run_id"])
    real = store.list_approvals

    def racing(*args, **kwargs):
        rows = real(*args, **kwargs)
        if store.get_approval(card)["status"] == "pending":
            store.decide_approval(card, "approved", decided_by="ams.approver")
        return rows

    monkeypatch.setattr(store, "list_approvals", racing)
    out = _hand(store, tmp_path, lane=lane)
    assert out["run_id"] == first["run_id"] and out["reused"] is True
    assert out["reuse_reason"] == "single_card_running"
    assert "superseded_run_ids" not in out and _runs(store) == 1
    assert store.get_approval(card)["status"] == "approved"
    assert store.get_run(first["run_id"])["status"] == "awaiting_approval"
    assert _audits(store, "run.handoff.superseded") == []
    assert _audits(store, "run.handoff.bumped") == []


@pytest.mark.parametrize("lane", ["b", "a"], ids=["changed-data", "same-data"])
def test_a_card_decided_first_whose_run_already_failed_makes_a_new_hand(
        store, tmp_path, monkeypatch, lane):
    """Same race, but the run had ended (failed) by the time we look again: a new hand."""
    first = _hand(store, tmp_path)
    card = _card(store, first["run_id"])
    real = store.list_approvals

    def racing(*args, **kwargs):
        rows = real(*args, **kwargs)
        if store.get_approval(card)["status"] == "pending":
            store.decide_approval(card, "approved", decided_by="ams.approver")
            _end(store, first["run_id"], "failed")
        return rows

    monkeypatch.setattr(store, "list_approvals", racing)
    out = _hand(store, tmp_path, lane=lane)
    assert out["run_id"] != first["run_id"] and out["reused"] is False
    assert "superseded_run_ids" not in out and _runs(store) == 2
    assert store.get_approval(card)["status"] == "approved"
    assert store.get_run(first["run_id"])["status"] == "failed"
    assert _audits(store, "run.handoff.superseded") == []


def test_a_decision_arriving_after_the_cancel_cannot_reopen_the_card(store, tmp_path):
    first = _hand(store, tmp_path)
    card = _card(store, first["run_id"])
    _hand(store, tmp_path, lane="b")
    late = store.decide_approval(card, "approved", decided_by="ams.approver")
    assert late["terminal"] is False and late["status"] == "cancelled"


# ── not declared ⇒ the old behaviour, byte for byte ────────────────────────────────────────

def test_a_step_without_single_card_keeps_the_pre_2259_reuse(store, tmp_path):
    from services.runtime.activities.handoff import start_handoff

    def hand(**inputs):
        return start_handoff(store, {
            "parent_run_id": _parent(store, tmp_path), "step_id": "s07e",
            "target_workflow": "wf_sc_b", "inputs": {**BASE, **inputs}, "item_key": ITEM})

    first = hand()
    _card(store, first["run_id"])
    again = hand(lane="b")                                # changed data: still the old hand
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "no_version"
    assert len(_pending(store)) == 1
    assert _audits(store, "run.handoff.bumped") == [] and _audits(
        store, "run.handoff.superseded") == []
    assert store.list_approvals(run_id=first["run_id"])[0]["surfaced_at"] is None


# ── normalisation of the business keys (pure) ──────────────────────────────────────────────

@pytest.mark.parametrize(("old", "new", "same"), [
    ({"a": " x "}, {"a": "x"}, True),                                  # strings trimmed
    ({"a": ["b", "a"]}, {"a": ["a", "b"]}, True),                      # lists sorted
    ({"a": [" b", "a "]}, {"a": ["a", "b"]}, True),
    ({"a": {"k": [2, 1]}}, {"a": {"k": [1, 2]}}, True),                # nested
    ({"a": "x"}, {"a": "y"}, False),
    ({"a": ["a"]}, {"a": ["a", "b"]}, False),
    ({"a": ""}, {}, False),                                            # a blank is a value
    ({}, {"a": None}, True),                                           # absent == None
    ({"a": 1}, {"a": "1"}, False),                                     # no type coercion
])
def test_same_business_after_normalising(old, new, same):
    from services.runtime.activities.handoff_single_card import same_business

    assert same_business(old, new, ["a"]) is same


def test_no_business_keys_compares_every_business_input():
    from services.runtime.activities.handoff_single_card import same_business

    assert same_business({"a": " 1", "b": [2, 1]}, {"a": "1", "b": [1, 2]}, []) is True
    assert same_business({"a": "1"}, {"a": "1", "b": "new"}, []) is False
    assert same_business({"a": "1", "b": "old"}, {"a": "1", "b": "new"}, ["a"]) is True


@pytest.mark.parametrize(("extra", "code"), [
    ({"single_card": "true"}, "HandoffInputInvalid"),
    ({"single_card": True, "business_keys": "ticket"}, "HandoffInputInvalid"),
    ({"single_card": True, "business_keys": ["ticket", ""]}, "HandoffInputInvalid"),
    ({"single_card": True, "business_keys": []}, "HandoffInputInvalid"),   # P3: one rule
    ({"business_keys": []}, "HandoffInputInvalid"),
    ({"business_keys": ["ticket"]}, "HandoffInputInvalid"),             # without single_card
    ({"single_card": False, "business_keys": ["ticket"]}, "HandoffInputInvalid"),
    ({"single_card": True, "item_key": ""}, "HandoffInputInvalid"),     # no key, no card
])
def test_a_malformed_single_card_declaration_fails_loud(extra, code):
    from services.runtime.activities.handoff_single_card import options
    from services.runtime.triggers.targets import SpawnRefused

    payload = {"item_key": "K", **extra}
    with pytest.raises(SpawnRefused) as exc:
        options(payload, str(payload["item_key"]))
    assert exc.value.code == code


def test_options_of_a_plain_step_and_of_a_declared_one():
    from services.runtime.activities.handoff_single_card import options

    assert options({}, "K") == (False, [])
    assert options({"single_card": False}, "") == (False, [])
    assert options({"single_card": True, "business_keys": [" b", "a", "b"]}, "K") == (
        True, ["a", "b"])
    assert options({"single_card": True}, "K") == (True, [])


# ── the step compiles with the two new params, or not at all ───────────────────────────────

def _step(**inputs) -> dict:
    return {"id": "h", "type": "handoff",
            "inputs": {"target_workflow": "wf_b", "item_key": "${issue_key}:conclusion",
                       **inputs}}


def test_the_compiled_step_carries_single_card_and_business_keys_only_when_named():
    from services.runtime.activities.handoff_compile import compile_handoff_step

    plain = compile_handoff_step(_step())["inputs"]
    assert "single_card" not in plain and "business_keys" not in plain
    declared = compile_handoff_step(_step(single_card=True,
                                          business_keys=[" ticket", "lane"]))["inputs"]
    assert declared["single_card"] is True and declared["business_keys"] == ["ticket", "lane"]
    assert compile_handoff_step(_step(single_card=False))["inputs"]["single_card"] is False


def test_the_workflow_call_op_compiles_single_card_too():
    from services.runtime.activities.handoff_compile import compile_handoff_step

    op = {"id": "h", "kind": "workflow_call",
          "params": {"target_workflow": "wf_b", "inputs": {}, "item_key": "${k}",
                     "single_card": True, "business_keys": ["a"]}}
    step = compile_handoff_step({"id": "h", "type": "ai_generated", "config": {"skill_spec": {
        "skill_id": "sk", "skill_type": "action", "operations": [op]}}})
    assert step["inputs"]["single_card"] is True and step["inputs"]["business_keys"] == ["a"]


@pytest.mark.parametrize("bad", [
    {"single_card": "yes"}, {"single_card": 1},
    {"single_card": True, "business_keys": []},
    {"single_card": True, "business_keys": "a"},
    {"single_card": True, "business_keys": ["a", 2]},
    {"business_keys": ["a"]},
    {"single_card": False, "business_keys": ["a"]},
    {"single_card": True, "item_key": ""},
])
def test_a_bad_declaration_does_not_compile(bad):
    from services.runtime.activities.handoff_compile import (HandoffStepError,
                                                             compile_handoff_step)

    step = _step()
    step["inputs"].update(bad)
    with pytest.raises(HandoffStepError):
        compile_handoff_step(step)


def _schema_business_keys() -> dict:
    """The ``business_keys`` property of the ``workflow_call`` params in the op schema."""
    from pathlib import Path

    import services.runtime as runtime

    path = Path(runtime.__file__).parent / "specs" / "schemas" / "operation_kinds.schema.json"
    found: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            props = node.get("properties")
            if isinstance(props, dict) and "single_card" in props and "business_keys" in props:
                found.append(props["business_keys"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(path.read_text(encoding="utf-8")))
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize(("keys", "ok"), [
    (["a"], True), (["a", "b"], True), ([], False), (["a", ""], False), (["  "], False),
    (["a", 2], False), ("a", False)])
def test_business_keys_follow_one_rule_in_schema_compile_and_run_time(keys, ok):
    """P3 (#2259 review): declared ``business_keys`` ⇒ at least one non-blank name — the
    schema (``minItems: 1``), ``handoff_compile`` and ``options()`` agree on every value."""
    from jsonschema import Draft202012Validator

    from services.runtime.activities.handoff_compile import business_keys_problem
    from services.runtime.activities.handoff_single_card import options
    from services.runtime.triggers.targets import SpawnRefused

    schema = _schema_business_keys()
    assert schema["minItems"] == 1
    assert Draft202012Validator(schema).is_valid(keys) is ok
    assert (business_keys_problem(keys) is None) is ok
    if ok:
        assert options({"single_card": True, "business_keys": keys}, "K")[0] is True
    else:
        with pytest.raises(SpawnRefused):
            options({"single_card": True, "business_keys": keys}, "K")


# ── the lock: decide-and-mint of one item is serialised ────────────────────────────────────

def _advisory_locks(store) -> int:
    with store._conn() as conn:
        return store._fetchone(
            conn, "SELECT COUNT(*) AS n FROM pg_locks WHERE locktype = 'advisory' AND granted "
                  "AND database = (SELECT oid FROM pg_database WHERE datname = "
                  "current_database())", ())["n"]


def test_a_single_card_step_runs_under_the_items_advisory_lock(store):
    from services.runtime.activities.handoff_single_card import lock

    key = {"tenant_id": TENANT, "target_id": "wf_sc_b", "item_key": ITEM}
    before = _advisory_locks(store)
    with lock(store, single_card=True, **key):
        assert _advisory_locks(store) == before + 1
    assert _advisory_locks(store) == before
    with lock(store, single_card=False, **key):                # a plain step takes none
        assert _advisory_locks(store) == before
    with lock(store, single_card=True, **{**key, "item_key": ""}):
        assert _advisory_locks(store) == before


def test_the_lock_is_keyed_by_tenant_resolved_target_and_item(store, tmp_path, monkeypatch):
    """Taken AFTER ``tenant_instance``: the key names the run's tenant and the target the
    hand lands on, so two tenants never wait on each other for one item key."""
    seen: list[str] = []
    real = store.invocation_singleflight

    def spy(key):
        seen.append(key)
        return real(key)

    monkeypatch.setattr(store, "invocation_singleflight", spy)
    _hand(store, tmp_path)
    assert seen == [f"handoff_single_card:{TENANT}:wf_sc_b:{ITEM}"]


# ── the durable workflow of a superseded run is cancelled by the activity ──────────────────

class _Client:
    """A Temporal client double: records the workflow ids whose ``cancel`` was awaited."""

    def __init__(self, fail: bool = False):
        self.cancelled: list[str] = []
        self.fail = fail

    def get_workflow_handle(self, run_id: str):
        client = self

        class _Handle:
            async def cancel(self_inner):
                if client.fail:
                    raise RuntimeError("temporal down")
                client.cancelled.append(run_id)
        return _Handle()


def _activity(store, monkeypatch, client, tmp_path, *, parent: str | None = None,
              **inputs) -> dict:
    from services.runtime import store as store_mod
    from services.runtime.activities import handoff
    from services.runtime.triggers import arming

    async def factory():
        if isinstance(client, Exception):
            raise client
        return client

    monkeypatch.setattr(store_mod, "Store", lambda: store)
    monkeypatch.setattr(arming, "client_factory", factory)
    return asyncio.run(handoff.start_handoff_run({
        "parent_run_id": parent or _parent(store, tmp_path), "step_id": "s07e",
        "target_workflow": "wf_sc_b", "inputs": {**BASE, **inputs}, "item_key": ITEM,
        "single_card": True, "business_keys": KEYS}))


def test_the_activity_cancels_the_durable_workflow_of_the_superseded_run(
        store, tmp_path, monkeypatch):
    """The same two calls as ``routes_runs.cancel_run``: the status write (DB) + the
    workflow cancel. The step result is the new hand, without the internal run-id list."""
    first = _hand(store, tmp_path)
    _card(store, first["run_id"])
    client = _Client()
    out = _activity(store, monkeypatch, client, tmp_path, lane="b")
    assert client.cancelled == [first["run_id"]]
    assert out["run_id"] != first["run_id"] and "superseded_run_ids" not in out
    assert store.get_run(first["run_id"])["status"] == "cancelled"


@pytest.mark.parametrize("client", [_Client(fail=True), None, RuntimeError("no connect")],
                         ids=["cancel-fails", "no-client", "connect-fails"])
def test_a_workflow_cancel_that_cannot_be_made_never_loses_the_new_card(
        store, tmp_path, monkeypatch, client):
    """The DB side is already ``cancelled`` (never rolled back, like ``cancel_run``); the
    failure is logged loud and the new hand is still returned."""
    first = _hand(store, tmp_path)
    _card(store, first["run_id"])
    out = _activity(store, monkeypatch, client, tmp_path, lane="b")
    assert out["run_id"] != first["run_id"]
    assert store.get_run(first["run_id"])["status"] == "cancelled"
    assert _runs(store) == 2


def test_the_activity_without_a_superseded_run_touches_no_workflow(
        store, tmp_path, monkeypatch):
    client = _Client()
    out = _activity(store, monkeypatch, client, tmp_path)
    assert client.cancelled == [] and out["reused"] is False


def test_a_retry_of_the_step_that_superseded_cancels_the_old_workflow_again(
        store, tmp_path, monkeypatch):
    """P2-2: attempt 1 cancelled the old card + run in the DB and minted the new hand, then
    died before (or failed at) the workflow cancel. The retry finds its own hand
    (``own_retry``) and hands the superseded run ids back from the ``run.handoff.superseded``
    audit, so the durable workflow is cancelled again — idempotent, nothing else changes."""
    first = _hand(store, tmp_path)
    _card(store, first["run_id"])
    parent = _parent(store, tmp_path)
    attempt1 = _activity(store, monkeypatch, _Client(fail=True), tmp_path, parent=parent,
                         lane="b")
    client = _Client()
    retry = _activity(store, monkeypatch, client, tmp_path, parent=parent, lane="b")
    assert retry["run_id"] == attempt1["run_id"] and retry["reused"] is False
    assert client.cancelled == [first["run_id"]]
    assert "superseded_run_ids" not in retry
    again = _activity(store, monkeypatch, client, tmp_path, parent=parent, lane="b")
    assert again["run_id"] == attempt1["run_id"]
    assert client.cancelled == [first["run_id"], first["run_id"]]     # idempotent re-cancel
    assert _runs(store) == 2 and len(_audits(store, "run.handoff.superseded")) == 1


def test_an_own_retry_without_a_supersede_returns_no_run_ids(store, tmp_path):
    parent = _parent(store, tmp_path)
    _hand(store, tmp_path, parent=parent)
    assert "superseded_run_ids" not in _hand(store, tmp_path, parent=parent)
    other_step = _hand(store, tmp_path, parent=parent, step="s07f", item_key="TADS-9")
    assert "superseded_run_ids" not in other_step


# ── D-2: ``approvals.surfaced_at`` migration + inbox order ─────────────────────────────────

def test_the_surfaced_at_migration_is_idempotent_and_registered(store):
    from services.runtime.migrations import _apply_approvals_run_ended_postgres
    from services.runtime.migrations.approvals_surfaced_at import apply_postgres

    with store._conn() as conn:
        apply_postgres(conn)
        apply_postgres(conn)
        _apply_approvals_run_ended_postgres(conn)              # the registered step, twice
        _apply_approvals_run_ended_postgres(conn)
        col = store._fetchone(
            conn, "SELECT data_type, is_nullable, column_default FROM "
                  "information_schema.columns WHERE table_name = 'approvals' AND "
                  "column_name = 'surfaced_at'", ())
    assert (col["data_type"], col["is_nullable"], col["column_default"]) == (
        "timestamp with time zone", "YES", None)


def test_surfaced_at_orders_the_inbox(store, tmp_path):
    from services.runtime.activities.handoff_single_card import bump

    runs = [_hand(store, tmp_path, item_key=f"TADS-{i}:conclusion")["run_id"]
            for i in range(3)]
    cards = [_card(store, r) for r in runs]
    def ids() -> list[str]:
        return [a["approval_id"] for a in store.list_approvals(status="pending")]

    assert ids() == cards[::-1]                              # no push: newest created first
    assert bump(store, runs[0]) == 1
    assert ids() == [cards[0], cards[2], cards[1]]
    assert bump(store, runs[1]) == 1
    assert ids() == [cards[1], cards[0], cards[2]]
    assert store.get_approval(cards[2])["surfaced_at"] is None
    assert store.get_approval(cards[2])["created_at"]        # the audit fact is untouched
    store.decide_approval(cards[1], "approved", decided_by="ams.approver")
    assert bump(store, runs[1]) == 0                         # nothing pending: nothing pushed
