"""Lane-found (T-11, ``teach_recorded``): "Tôi đã đăng nhập" reaches the OTHER door at once.

R-16: a run is watched live from the Portal and from Cowork; pressing "Tôi đã đăng nhập"
in one must close the sign-in box in the other within 2 s. The run stream carries every
job transition as ``edge.job.updated`` (``_devices_internal._publish_job_event``, on a
machine report) — except the one the person makes: ``POST /devices/jobs/{id}/retry``
put the job back in the outbox silently, so the other door kept showing the box until the
step's next Temporal attempt (~60 s on the lane).
"""
from __future__ import annotations

from services.api import sse_bus as sse_module
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import OWNER, TENANT, device_client, seed_device, seed_run
from services.tests.test_de_dispatch_byot import _lease, _queue_job


def test_the_retry_door_publishes_the_job_transition_on_the_run_stream(pg_store, monkeypatch):
    seed_run(pg_store, run_id="run_s3k_retry", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_s3k_retry", user_scope=OWNER)
    _lease(pg_store, device_id, lease="l_s3k")
    with pg_store._conn() as c:
        jobs_module.report(pg_store, c, job_id=job["job_id"], device_id=device_id,
                           status="degraded", degrade_reason=jobs_module.DEGRADE_LOGIN_REQUIRED)
    sent: list = []
    monkeypatch.setattr(sse_module.sse_bus, "publish_sync",
                        lambda topic, event, data, **kw: sent.append((topic, event, data)))

    for client, headers in device_client(pg_store):
        resp = client.post(f"/devices/jobs/{job['job_id']}/retry", headers=headers[OWNER])
        assert resp.status_code == 200, resp.text

    assert [(e, d["job_id"], d["step_id"], d["status"]) for _t, e, d in sent] == [
        ("edge.job.updated", job["job_id"], job["step_id"], "queued")]
    assert sent[0][0] == sse_module.topic_run_events("run_s3k_retry")
    _ = TENANT
