"""Lane-found (T-11, ``teach_recorded``): activation records the owner's FPT Chat address.

R-15: the notify step goes to the person who taught/runs the process by default. The
worker resolves that address from the ``owner`` row of ``notify_recipients`` (the email
claim of the owner), else a Keycloak directory lookup. Only ``GET …/notify-recipients``
(no Portal caller, debt D-S2L-8) and an extras save wrote the owner row, so a workflow
activated WITHOUT extra recipients had no owner address: on a cluster whose worker has
no Keycloak admin credential every run failed ``NOTIFY_NO_RECIPIENT``. The ONE activation
door now records the activator's claim address for every notify step, extras or not.
"""
from __future__ import annotations

from services.tests.test_teach_rec_s2l_activation import (  # noqa: F401 — fixtures
    MAP_ID, NOTIFY, OWNER, _activate, _env, _patch, _session, _store, activation, client,
    headers,
)
from services.tests.test_teach_rec_map_param_sets import ROWS


def test_activation_without_extras_records_the_owner_address(client, headers, activation):
    from services.api.auth import SEED_USERS

    _seen, worker = activation
    sid = _session()
    assert _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}}}).status_code == 200
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 200, resp.text
    wf_id = resp.json()["data"]["workflow_id"]
    store = _store()
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT step_id, email, role, added_by FROM notify_recipients "
                                  "WHERE workflow_id=%s AND status='active'", (wf_id,))
    assert [dict(r) for r in rows] == [{"step_id": NOTIFY, "role": "owner", "added_by": OWNER,
                                        "email": SEED_USERS[OWNER]["email"].lower()}]
