"""TD-1207 on the teach-recorded tables: a run-scoped row is never tenant ''.

The ci merge brought ``tenant_stamp`` (explicit → parent row → head office). The three
run-scoped writers of this spec — the durable run stream, the run summary and the
notify idempotency ledger — derive their tenant through it, so a frame / summary / claim
for a run whose caller passed no tenant takes the run's tenant (or the head office when
the run itself is untagged) instead of minting ''. Each test is red with the writer
reverted to its old ``tenant or ""`` binding.
"""
from __future__ import annotations

from services.runtime.tenant_stamp import HO_TENANT
from services.tests.test_teach_rec_summary import TENANT, _seed


def _tenant_of(store, table: str, run_id: str) -> list[str]:
    with store._conn() as c:
        rows = store._fetchall(c, f"SELECT tenant_id FROM {table} WHERE run_id=%s", (run_id,))
    return [dict(r)["tenant_id"] for r in rows]


def _untag(store, run_id: str) -> None:
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET tenant_id='' WHERE run_id=%s", (run_id,))


def test_a_stream_frame_without_a_tenant_takes_its_runs(pg_store):
    from services.runtime import run_stream_events

    run_id = _seed(pg_store, run_id="run_m3_stream")
    run_stream_events.append(pg_store.dsn, run_id=run_id, envelope={"event": "map_item"})
    assert _tenant_of(pg_store, "run_stream_events", run_id) == [TENANT]


def test_a_stream_frame_of_an_untagged_run_goes_to_the_head_office(pg_store):
    from services.runtime import run_stream_events

    run_id = _seed(pg_store, run_id="run_m3_stream_ho")
    _untag(pg_store, run_id)
    run_stream_events.append(pg_store.dsn, run_id=run_id, envelope={"event": "map_item"})
    assert _tenant_of(pg_store, "run_stream_events", run_id) == [HO_TENANT]


def test_a_summary_of_an_untagged_run_is_never_tenant_blank(pg_store):
    from services.runtime.run_summary import finalize

    run_id = _seed(pg_store, run_id="run_m3_summary")
    _untag(pg_store, run_id)
    assert finalize(run_id, store=pg_store, narrate=False) is not None
    assert _tenant_of(pg_store, "run_summaries", run_id) == [HO_TENANT]


def test_a_notify_claim_without_a_tenant_takes_its_runs(pg_store):
    from services.runtime.activities.notify_send import _claim

    run_id = _seed(pg_store, run_id="run_m3_notify")
    assert _claim(pg_store, run_id=run_id, step_id="notify_0", tenant_id="",
                  channel="fptchat") is None
    assert _tenant_of(pg_store, "notify_sends", run_id) == [TENANT]
