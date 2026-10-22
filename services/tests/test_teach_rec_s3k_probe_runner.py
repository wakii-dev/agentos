"""Lane-found (T-11, ``teach_recorded``): a schedule made by the teach activation is probed.

R-13 / AD-S1D-2: the person whose machine is checked before a firing is the schedule's
creator, ELSE the workflow owner, in the workflow's tenant. ``session_scheduled_gate``
skipped every schedule row without ``created_by`` — and the activation door
(``activate_flow``) writes neither a creator nor a tenant — so a schedule taught in Dạy việc was never probed: no notice before
the firing, no sign-in page opened, the run just parked at the firing.
"""
from __future__ import annotations

from datetime import timedelta

from services.runtime import session_scheduled_gate as gate
from services.tests._de_support import OWNER, TENANT, seed_device
from services.tests._teach_rec_device_support import sent  # noqa: F401 — fixture
from services.tests.test_teach_rec_probe import WF, _workflow


def _schedule_without_creator(pg_store, cron: str = "0 8 3 * *"):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from croniter import croniter

    with pg_store._conn() as c:
        # a schedule row with no creator (tenant: the workflow's — '' is never a tenant)
        pg_store._exec(c, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, "
                       "timezone, created_by) VALUES (?,?,?,?,?,'')",
                       ("sch_probe_nocreator", TENANT, WF, cron, "Asia/Ho_Chi_Minh"))
    return croniter(cron, datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))).get_next(datetime)


def test_a_schedule_without_creator_is_checked_on_the_owner_machine(pg_store, sent):  # noqa: F811
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER)
    firing = _schedule_without_creator(pg_store)

    [row] = gate._schedule_rows(pg_store, workflow_id=WF)
    assert (row["tenant_id"], row["created_by"]) == (TENANT, OWNER)  # the workflow's
    assert gate.probe_upcoming_firings(pg_store, now=firing - timedelta(minutes=10)) == 1
    with pg_store._conn() as c:
        probes = pg_store._fetchall(c, "SELECT firing_at FROM device_session_probes")
    assert probes and {dict(p)["firing_at"] for p in probes} == {firing}
