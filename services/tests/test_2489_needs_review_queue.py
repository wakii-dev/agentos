"""GitLab #2489 (spec ams-needs-review-queue) — the "AI chưa chắc" rows of the «Cần xử lý» tab.

* D-1 (pure): ``degrade_when_skipped`` / ``cases[]`` ``review`` → ``run_terminal.review_codes``;
  the seed gate (``pack_checks.check_degrade_declaration``) refuses a malformed code.
* D-2 (PG-only, run via ``scripts/test-eks.sh``): a ticket-started run that ends ``degraded``
  because of a review case opens ONE row ``kind = needs_review`` whose ``summary_code`` is the
  case's code; a degraded run without one opens nothing (today's behaviour); a system fault still
  wins (``kind = system``); a later clean pass closes the row (same lifecycle as before).

Red when reverted:
  * drop the ``degraded`` arm of ``auto_run_failure._apply`` → every ``test_a_degraded_*_opens``;
  * ``review_codes`` ignoring ``cases[].review`` → ``test_review_codes_*``;
  * ``kind`` not written by ``_open`` → ``test_a_degraded_run_with_a_review_case_opens_*``.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.specs.run_terminal import degrade_causes, review_codes
from services.runtime.workforce_seed.pack_checks import check_degrade_declaration

STEP = {
    "id": "s06j_handoff",
    "guard": "decision == 'needs_requester'",
    "degrade_when_skipped": {
        "reason": "Chưa có kết luận.",
        "cases": [
            {"when": "decision == 'read_unconfirmed'", "reason": "Chưa đọc chắc ảnh.",
             "review": "read_unconfirmed"},
            {"when": "decision == 'no_monitor'", "reason": "Ticket chưa có Monitor."},
        ],
    },
}
SKIPPED = {"s06j_handoff": {"skipped": True}}


# ── D-1: the review code is DATA on the degrade declaration ──────────────────

def test_review_codes_come_from_the_case_that_degraded_the_run():
    vars_ = {"decision": "read_unconfirmed", **SKIPPED}
    assert review_codes([STEP], SKIPPED, vars_=vars_) == ["read_unconfirmed"]
    # the sentence is unchanged: review is an extra fact, not a new wording
    assert degrade_causes([STEP], SKIPPED, vars_=vars_) == [("Chưa đọc chắc ảnh.", False)]


def test_review_codes_are_empty_for_a_case_without_a_code_and_for_a_step_that_ran():
    assert review_codes([STEP], SKIPPED, vars_={"decision": "no_monitor", **SKIPPED}) == []
    ran = {"s06j_handoff": {"ok": True}}
    assert review_codes([STEP], ran, vars_={"decision": "read_unconfirmed", **ran}) == []


def test_review_codes_read_the_plain_declaration_too():
    step = {"id": "a", "guard": "x == 1",
            "degrade_when_skipped": {"reason": "Dừng.", "review": "stop_plain"}}
    out = {"a": {"skipped": True}}
    assert review_codes([step], out, vars_={"x": 0, **out}) == ["stop_plain"]


@pytest.mark.parametrize("bad", ["Read-Unconfirmed", "", 3, "có dấu"])
def test_the_seed_gate_refuses_a_malformed_review_code(bad):
    case = {"when": "x == 1", "reason": "r", "review": bad}
    with pytest.raises(ValueError, match="review"):
        check_degrade_declaration({"id": "a", "guard": "x == 2",
                                   "degrade_when_skipped": {"reason": "r", "cases": [case]}})


def test_the_seed_gate_accepts_a_review_code():
    check_degrade_declaration(STEP)


# ── D-2: auto_run_failure opens a needs_review row (PG) ──────────────────────

TENANT = "fptshop"
TRIGGER = "wf_nrq_inc#ticket0"
KEY = "TADS-67626"
WF = "wf_nrq_inc"


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status, domain, "
                          "definition_json) VALUES (%s,%s,%s,'published','ams',%s::jsonb)",
                       (WF, TENANT, WF, json.dumps({"domain": "ams", "steps": [STEP]})))
    return pg_store


def _root(store, tmp_path, version="v1") -> str:
    from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

    return mint_spawned_run(
        store, key=spawn_key("ticket", TRIGGER, KEY, version), tenant_id=TENANT,
        origin="ticket", source_ref=TRIGGER, item_key=KEY, item_version=version,
        workflow_id=WF, inputs={"chain": TENANT, "decision": "read_unconfirmed"},
        initiator="ticket", workspace=str(tmp_path)).run_id


def _rows(store) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT * FROM auto_run_failures ORDER BY id")]


def test_a_degraded_run_with_a_review_case_opens_a_needs_review_row(store, tmp_path):
    run = _root(store, tmp_path)
    store.set_run_status(run, "degraded", outputs=SKIPPED, error="Chưa đọc chắc ảnh.")
    [row] = _rows(store)
    assert (row["kind"], row["summary_code"], row["status"], row["run_status"]) == (
        "needs_review", "read_unconfirmed", "open", "degraded")
    assert (row["item_key"], row["workflow_id"], row["faults"]) == (KEY, WF, [])


def test_a_degraded_run_without_a_review_case_opens_nothing(store, tmp_path):
    from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

    run = mint_spawned_run(
        store, key=spawn_key("ticket", TRIGGER, KEY, "v2"), tenant_id=TENANT, origin="ticket",
        source_ref=TRIGGER, item_key=KEY, item_version="v2", workflow_id=WF,
        inputs={"chain": TENANT, "decision": "no_monitor"}, initiator="ticket",
        workspace=str(tmp_path)).run_id
    store.set_run_status(run, "degraded", outputs=SKIPPED, error="Ticket chưa có Monitor.")
    assert _rows(store) == []


def test_a_system_fault_still_makes_a_system_row(store, tmp_path):
    import uuid

    run = _root(store, tmp_path)
    with store._conn() as c:
        store._exec(
            c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
               "server_key, tool_name, status, error_reason, request_redacted, finished_at) "
               "VALUES (?,?,?,'s03a','lc-rsa-order-read','getOrderHistory','failed','http',?,"
               "NOW())", (f"k-{uuid.uuid4().hex}", TENANT, run, store._json({})))
    store.set_run_status(run, "degraded", outputs=SKIPPED)
    [row] = _rows(store)
    assert (row["kind"], row["summary_code"]) == ("system", "http")


def test_a_later_clean_pass_closes_the_needs_review_row(store, tmp_path):
    run = _root(store, tmp_path)
    store.set_run_status(run, "degraded", outputs=SKIPPED)
    again = _root(store, tmp_path, version="v2")
    store.set_run_status(again, "succeeded", outputs={})
    [row] = _rows(store)
    assert (row["kind"], row["status"]) == ("needs_review", "resolved_rerun")
