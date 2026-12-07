"""GitLab #2725: live rerun outcomes, the API contract and the legacy PG backfill."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from services.api import routes_approval_failed_runs as routes
from services.api.auth import Principal
from services.runtime import auto_run_failure
from services.runtime.migrations import approvals_ticket_guard as migration
from services.runtime.triggers.failed_run_rerun import _claim, _point_at
from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

TENANT = "fptshop"
WF = "wf_rerun_outcome"
CHILD_WF = "wf_rerun_outcome_child"
KEY = "AMS-2725"
SOURCE = f"{WF}#ticket0"
REVIEW = "read_unconfirmed"
OUTPUTS = {"handoff": {"skipped": True}}


@pytest.fixture
def store(pg_store):
    step = {
        "id": "handoff", "guard": "decision == 'continue'",
        "degrade_when_skipped": {
            "reason": "Stopped", "cases": [
                {"when": "decision == 'review'", "reason": "Uncertain", "review": REVIEW},
                {"when": "decision == 'stop'", "reason": "No review required"},
            ],
        },
    }
    with pg_store._conn() as conn:
        for wf in (WF, CHILD_WF):
            pg_store._exec(
                conn, "INSERT INTO workflows (id, tenant_id, name, status, domain, "
                      "definition_json) VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
                (wf, TENANT, wf, "published", "ams", json.dumps({"steps": [step]})),
            )
    return pg_store


def _run(store, tmp_path, version, *, key=KEY, parent=None, decision="review"):
    origin, source, workflow = ("handoff", parent, CHILD_WF) if parent else ("ticket", SOURCE, WF)
    return mint_spawned_run(
        store, key=spawn_key(origin, source, key, version), tenant_id=TENANT,
        origin=origin, source_ref=source, item_key=key, item_version=version,
        workflow_id=workflow, inputs={"chain": TENANT, "decision": decision},
        initiator=origin, workspace=str(tmp_path), parent_run_id=parent,
    ).run_id


def _rows(store, key=KEY):
    with store._conn() as conn:
        return [dict(row) for row in store._fetchall(
            conn, "SELECT * FROM auto_run_failures WHERE item_key = %s ORDER BY id", (key,)
        )]


def _click(store, row, run_id, user):
    # Use the button's DB writes. Dispatch is outside this PG lifecycle test.
    assert _claim(store, row, user)
    _point_at(store, row, run_id)
    return next(r for r in _rows(store, row["item_key"]) if r["id"] == row["id"])


def _assert_rerun_failure(waiting, closed, opened, count):
    assert (closed["status"], closed["close_note"]) == (
        "superseded", "Chạy lại vẫn chưa qua",
    )
    assert (closed["closed_by"], closed["closed_at"]) == (
        waiting["closed_by"], waiting["closed_at"],
    )
    assert (opened["rerun_of_id"], opened["rerun_count"]) == (waiting["id"], count)


@pytest.mark.asyncio
async def test_consecutive_review_reruns_keep_click_metadata_and_expose_it(store, tmp_path,
                                                                         monkeypatch):
    monkeypatch.setattr(routes, "_get_store", lambda: store)
    admin = Principal("admin", "", "", ["platform.admin"], [], tenant_id=TENANT)
    original = _run(store, tmp_path, "scan")
    store.set_run_status(original, "degraded", outputs=OUTPUTS)
    [row] = _rows(store)
    baseline = auto_run_failure.AUTO_RUN_FAILURES.labels("rerun_still_failing")._value.get()

    for count in (1, 2):
        retry = _run(store, tmp_path, f"retry-{count}")
        waiting = _click(store, row, retry, f"operator-{count}")
        store.set_run_status(retry, "degraded", outputs=OUTPUTS)
        *_, closed, row = _rows(store)
        _assert_rerun_failure(waiting, closed, row, count)
        assert (row["status"], row["kind"], row["summary_code"]) == (
            "open", "needs_review", REVIEW,
        )
        [listed] = await routes.list_failed_runs(admin)
        detail = await routes.failed_run_detail(row["id"], admin)
        for public in (listed, detail):
            assert (public["rerun_count"], public["last_rerun_at"], public["last_rerun_by"]) == (
                count, waiting["closed_at"], waiting["closed_by"],
            )

    # Repeating the same terminal write preserves the link and does not count another failure.
    before = _rows(store)
    store.set_run_status(row["run_id"], "degraded", outputs=OUTPUTS)
    assert _rows(store) == before
    assert auto_run_failure.AUTO_RUN_FAILURES.labels("rerun_still_failing")._value.get() == (
        baseline + 2
    )

    store.set_run_status(_run(store, tmp_path, "next-scan"), "failed")
    [listed] = await routes.list_failed_runs(admin)
    assert (listed["rerun_count"], listed["last_rerun_at"], listed["last_rerun_by"]) == (
        0, None, None,
    )


@pytest.mark.parametrize("status", ["succeeded", "degraded"])
def test_direct_rerun_without_new_failure_resolves_waiting_row(store, tmp_path, status):
    store.set_run_status(_run(store, tmp_path, "scan"), "failed")
    [row] = _rows(store)
    retry = _run(store, tmp_path, "retry", decision="stop")
    _click(store, row, retry, "operator")
    store.set_run_status(retry, status, outputs=OUTPUTS)
    [closed] = _rows(store)
    assert (closed["status"], closed["close_note"]) == ("resolved_rerun", "Chạy lại thành công")


def test_handoff_child_failure_links_to_waiting_rerun(store, tmp_path):
    store.set_run_status(_run(store, tmp_path, "scan"), "failed")
    [row] = _rows(store)
    retry = _run(store, tmp_path, "retry")
    waiting = _click(store, row, retry, "operator")
    child = _run(store, tmp_path, "child", parent=retry)
    store.set_run_status(child, "failed")
    store.set_run_status(retry, "failed")
    closed, opened = _rows(store)
    _assert_rerun_failure(waiting, closed, opened, 1)
    assert (opened["run_id"], opened["status"]) == (child, "open")


def test_child_degraded_without_review_leaves_parent_waiting_for_its_own_outcome(store, tmp_path):
    store.set_run_status(_run(store, tmp_path, "scan"), "failed")
    [row] = _rows(store)
    retry = _run(store, tmp_path, "retry")
    waiting = _click(store, row, retry, "operator")
    child = _run(store, tmp_path, "child", parent=retry, decision="stop")
    store.set_run_status(child, "degraded", outputs=OUTPUTS)
    assert _rows(store) == [waiting]


def _legacy_failure(store, waiting, run_id, *, after, status, row_status="open"):
    with store._conn() as conn:
        store._exec(
            conn, "UPDATE runs SET status = %s, finished_at = %s WHERE run_id = %s",
            (status, after, run_id),
        )
        return dict(store._fetchone(
            conn, "INSERT INTO auto_run_failures (tenant_id, item_key, source_ref, run_id, "
                  "workflow_id, run_status, summary_code, created_at, status) "
                  "SELECT %s, %s, %s, run_id, workflow_id, status, %s, %s, %s "
                  "FROM runs WHERE run_id = %s RETURNING *",
            (TENANT, waiting["item_key"], SOURCE, "run_failed", after, row_status, run_id),
        ))


def test_backfill_links_earliest_descendant_and_counts_a_legacy_chain_once(store, tmp_path):
    store.set_run_status(_run(store, tmp_path, "scan"), "failed")
    [row] = _rows(store)
    retry = _run(store, tmp_path, "retry")
    child = _run(store, tmp_path, "child", parent=retry)
    waiting = _click(store, row, retry, "operator-1")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status = %s, finished_at = %s WHERE run_id = %s",
                    ("failed", waiting["closed_at"], retry))
    first = _legacy_failure(
        store, waiting, child, after=waiting["closed_at"] + timedelta(microseconds=1),
        status="failed",
    )
    next_retry = _run(store, tmp_path, "retry-2")
    next_waiting = _click(store, first, next_retry, "operator-2")
    later_child = _run(store, tmp_path, "later-child", parent=retry)
    _legacy_failure(
        store, waiting, later_child, after=first["created_at"] + timedelta(seconds=1),
        status="failed", row_status="superseded",
    )
    last = _legacy_failure(
        store, next_waiting, next_retry,
        after=next_waiting["closed_at"] + timedelta(microseconds=1), status="degraded",
    )

    with store._conn() as conn:
        store._exec(conn, "ALTER TABLE auto_run_failures DROP COLUMN rerun_of_id, "
                          "DROP COLUMN rerun_count")
        migration.apply_postgres(conn)
        closed, next_closed, other, opened = after = _rows(store)
        migration.apply_postgres(conn)
    _assert_rerun_failure(waiting, closed, next_closed, 1)
    _assert_rerun_failure(next_waiting, next_closed, opened, 2)
    assert (other["rerun_of_id"], other["rerun_count"]) == (None, 0)
    assert opened["id"] == last["id"]
    assert _rows(store) == after


@pytest.mark.parametrize("backfill", [False, True], ids=["runtime", "migration"])
@pytest.mark.parametrize("direct_match", [True, False], ids=["direct", "nearest-ancestor"])
def test_overlapping_waiters_choose_nearest_then_largest_id(store, tmp_path, backfill,
                                                          direct_match):
    parent = _run(store, tmp_path, "parent")
    child = _run(store, tmp_path, "child", parent=parent)
    ending = _run(store, tmp_path, "ending", parent=child)
    near, far = (ending, child) if direct_match else (child, parent)
    waiting = []
    # The highest id overall is farther away. Of the two nearest rows, the higher id wins.
    for index, target in enumerate((near, near, far)):
        scan = _run(store, tmp_path, f"scan-{index}")
        store.set_run_status(scan, "failed")
        waiting.append(_click(store, _rows(store)[-1], target, f"operator-{index}"))
    older_near, winner, farther = waiting

    if backfill:
        after_clicks = farther["closed_at"] + timedelta(seconds=1)
        with store._conn() as conn:
            store._exec(
                conn, "UPDATE runs SET status = %s, finished_at = %s WHERE run_id = ANY(%s)",
                ("failed", after_clicks, [near, far]),
            )
        _legacy_failure(store, winner, ending, after=after_clicks, status="failed")
        with store._conn() as conn:
            migration.apply_postgres(conn)
            after = _rows(store)
            migration.apply_postgres(conn)
        assert _rows(store) == after
    else:
        store.set_run_status(ending, "failed")

    unchanged_near, closed, unchanged_far, opened = _rows(store)
    assert (unchanged_near, unchanged_far) == (older_near, farther)
    _assert_rerun_failure(winner, closed, opened, 1)
    assert (opened["run_id"], opened["status"]) == (ending, "open")


@pytest.mark.parametrize(
    ("outcome", "expected", "note"),
    [
        ("succeeded", "resolved_rerun", "Chạy lại thành công"),
        ("degraded", "resolved_rerun", "Chạy lại thành công"),
        ("failed", "superseded", "Chạy lại vẫn chưa qua"),
        ("partially_failed", "superseded", "Chạy lại vẫn chưa qua"),
        ("cancelled", "superseded", "Chạy lại vẫn chưa qua"),
        ("running", "rerun_requested", "Đã yêu cầu chạy lại"),
    ],
)
def test_backfill_without_successor_closes_only_terminal_reruns(
    store, tmp_path, outcome, expected, note,
):
    store.set_run_status(_run(store, tmp_path, "scan"), "failed")
    [row] = _rows(store)
    retry = _run(store, tmp_path, "retry")
    waiting = _click(store, row, retry, "operator")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status = %s, finished_at = %s WHERE run_id = %s",
                    (outcome, None if outcome == "running" else store._now(), retry))
        migration.apply_postgres(conn)
        [closed] = _rows(store)
        migration.apply_postgres(conn)
    assert closed == {**waiting, "status": expected, "close_note": note}
    assert _rows(store) == [closed]
