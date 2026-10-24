"""stage-0c-wire item 1 — pack triggers are persisted, armed iff published, exactly once.

Real PostgreSQL; the Temporal client is the id-keyed double of ``_dwf_wire_support``
(the only stub: no Temporal in Stage 0). Exit gate: install a v2 pack with a ticket
trigger → published ⇒ armed once; re-install ⇒ no duplicate; unpublish / archive ⇒
disarmed; a ``tested`` workflow is never armed.
"""
from __future__ import annotations

import asyncio

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    OWNER, SCHEDULE, TENANT, TICKET, FakeTemporal, rows, store, temporal, wire_pack,
)

WF = "wf_dwf_wire"
TPOLL = f"tpoll:{TENANT}:{WF}#ticket0"


def _sched_id() -> str:
    from services.runtime.triggers.arming import schedule_row_id, temporal_schedule_id

    return temporal_schedule_id(schedule_row_id(WF, "schedule0"))


def _cursor(store):  # noqa: F811
    return rows(store, "SELECT trigger_key, status, server_key, tool_name, interval_s "
                       "FROM trigger_cursor WHERE workflow_id = %s", (WF,))


def _schedule_rows(store):  # noqa: F811
    return rows(store, "SELECT id, enabled, cron, timezone, created_by, temporal_schedule_id "
                       "FROM workflow_schedules WHERE workflow_id = %s", (WF,))


def test_triggers_live_in_the_versioned_definition(store, temporal):  # noqa: F811
    seed_worker_pack(store, wire_pack())
    wf = rows(store, "SELECT definition_json FROM workflows WHERE id = %s", (WF,))[0]
    ver = rows(store, "SELECT definition_json FROM workflow_versions WHERE workflow_id = %s",
               (WF,))[0]
    assert wf["definition_json"]["triggers"] == [TICKET, SCHEDULE]  # chat is not stored
    assert ver["definition_json"]["triggers"] == [TICKET, SCHEDULE]


def test_published_install_arms_each_trigger_exactly_once(store, temporal):  # noqa: F811
    summary = seed_worker_pack(store, wire_pack())
    assert summary["published"] == [WF]
    assert set(temporal.schedules) == {TPOLL, _sched_id()}
    assert _cursor(store) == [{"trigger_key": f"{WF}#ticket0", "status": "active",
                               "server_key": "jira-confluence", "tool_name": "jira_search",
                               "interval_s": 120}]
    sched = _schedule_rows(store)
    assert len(sched) == 1 and sched[0]["enabled"] is True
    # created_by = the worker owner: the runner/actor of every firing (R-18)
    assert (sched[0]["cron"], sched[0]["created_by"]) == ("0 8 * * 1-5", OWNER)
    # re-install: same ids, an update — never a second schedule or row
    seed_worker_pack(store, wire_pack())
    assert set(temporal.schedules) == {TPOLL, _sched_id()}
    assert [c for c in temporal.calls if c[0] == "create"].count(("create", TPOLL)) == 2
    assert ("update", TPOLL) in temporal.calls
    assert len(_cursor(store)) == 1 and len(_schedule_rows(store)) == 1


def test_a_tested_workflow_is_never_armed(store, temporal):  # noqa: F811
    seed_worker_pack(store, wire_pack(status="tested"))
    assert temporal.schedules == {} and _cursor(store) == [] and _schedule_rows(store) == []


def test_publishing_a_workflow_without_triggers_never_touches_temporal(store,  # noqa: F811
                                                                       temporal):
    seed_worker_pack(store, wire_pack(triggers=[]))
    assert temporal.calls == []


def test_leaving_published_disarms_and_publishing_again_rearms(store, temporal):  # noqa: F811
    from services.runtime.triggers.arming import sync_workflow_triggers
    from services.runtime.workflow_versions import refresh_published_examples, set_published

    seed_worker_pack(store, wire_pack())
    with store._conn() as conn:
        store._exec(conn, "UPDATE workflows SET status = 'deprecated' WHERE id = %s", (WF,))
    asyncio.run(sync_workflow_triggers(temporal, store, WF))
    assert temporal.schedules == {}
    assert _cursor(store)[0]["status"] == "disabled"
    assert _schedule_rows(store)[0]["enabled"] is False
    with store._conn() as conn:  # back through the ONE door → post-commit re-arm
        pub = set_published(conn.cursor(), WF, tenant_id=TENANT, source="test")
    refresh_published_examples(pub, store._conn)
    assert set(temporal.schedules) == {TPOLL, _sched_id()}
    assert _cursor(store)[0]["status"] == "active"


def test_archive_disarms_the_ticket_poll(store, temporal, monkeypatch):  # noqa: F811
    from unittest.mock import AsyncMock

    from services.api import _workflow_lifecycle, routes_workflows

    seed_worker_pack(store, wire_pack())
    monkeypatch.setattr(routes_workflows, "_get_store", lambda: store)
    monkeypatch.setattr(routes_workflows, "_get_temporal_client",
                        AsyncMock(return_value=temporal))
    asyncio.run(_workflow_lifecycle.archive_workflow(WF, tenant_id=TENANT))
    assert temporal.schedules == {}  # pack schedule via archive, ticket poll via arming
    assert _cursor(store)[0]["status"] == "disabled"


def test_a_removed_trigger_is_disarmed_on_the_next_version(store, temporal):  # noqa: F811
    seed_worker_pack(store, wire_pack())
    seed_worker_pack(store, wire_pack(triggers=[SCHEDULE], version="3.0.1"))
    assert set(temporal.schedules) == {_sched_id()}
    assert _cursor(store)[0]["status"] == "disabled"


def test_without_temporal_the_publish_stands_and_boot_reconcile_arms(store,  # noqa: F811
                                                                     monkeypatch):
    from services.runtime.triggers import arming

    async def no_client():
        return None

    monkeypatch.setattr(arming, "client_factory", no_client)
    assert seed_worker_pack(store, wire_pack())["published"] == [WF]
    assert _cursor(store) == []  # nothing materialised yet
    fake = FakeTemporal()
    out = asyncio.run(arming.reconcile_all_triggers(fake, store))
    assert [o["workflow_id"] for o in out] == [WF]
    assert set(fake.schedules) == {TPOLL, _sched_id()}


def test_a_bad_ticket_trigger_fails_at_load():
    import pytest

    from services.runtime.workforce_seed import PackValidationError
    from services.runtime.workforce_seed.loader import _validate_document

    for bad in ({**TICKET, "interval_s": 30}, {**TICKET, "query": ""},
                {**TICKET, "tool": "jira_add_comment"}, {**SCHEDULE, "cron": "daily"}):
        with pytest.raises(PackValidationError):
            _validate_document(wire_pack(triggers=[bad]), "<test>")
