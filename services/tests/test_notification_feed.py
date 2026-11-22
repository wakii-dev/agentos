"""Portal notification feed — spec portal-notifications R-1, R-2, R-3, R-5, R-8 (+ R-4/R-6
backend halves: read state, ``in_app``).

On the real schema (``pg_store``), through the real route (``GET /me/notifications`` /
``POST /me/notifications/read``) with the principal injected. Each filter has a case that
goes red when the rule is removed:

* R-1 approvals: the assignee sees the card; a non-assignee, an R-21 view-only role, a
  user without ``approvals.decide`` and the run's own initiator (SoD) do not;
* R-2 runs: an automatic run (``scheduler`` / NULL initiator) of MY workflow shows, a run
  I started by hand does not, someone else's workflow does not;
* R-8 tenancy: my workflow's run in another tenant does not show; no tenant ⇒ empty;
* R-5 dedupe; R-3 toast/severity per kind; read by key / all; cursor; migration twice.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import Principal, current_principal
from services.runtime import notification_feed as feed

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
OWNER = "owner.a"
APPROVER = "approver.x"
NOT_ASSIGNED = "approver.y"
DECIDE_ROLE = "finance.approver"  # holds approvals.decide by the code default


def _principal(username, *, tenant=TENANT, roles=(DECIDE_ROLE,)):
    return Principal(username=username, email="", name=username, roles=list(roles),
                     groups=[], tenant_id=tenant)


@pytest.fixture
def env(pg_store, monkeypatch):
    from services.api import routes_approvals, routes_me

    monkeypatch.setattr(routes_me, "_get_store", lambda: pg_store)
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: pg_store)
    client = TestClient(app, raise_server_exceptions=False)

    def as_user(p):
        app.dependency_overrides[current_principal] = lambda: p
        return client

    yield pg_store, as_user, client
    app.dependency_overrides.pop(current_principal, None)


def _workflow(store, wf_id, *, owner, tenant=TENANT, name=None):
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, tenant_id, name, owner_sub, status) "
                       "VALUES (%s, %s, %s, %s, 'published')",
                    (wf_id, tenant, name or f"WF {wf_id}", owner))


def _run(store, wf_id, initiator, tenant=TENANT):
    return store.create_run(wf_id, "1", {"chain": tenant}, "default", initiator=initiator)


def _feed(as_user, p, **params):
    resp = as_user(p).get("/me/notifications", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _keys(body, kind=None):
    return [i["key"] for i in body["items"] if kind is None or i["kind"] == kind]


# ── R-2 / R-8: runs of the workflows I own ─────────────────────────────────────

def test_automatic_runs_of_my_workflow_show_hand_started_and_others_do_not(env):
    store, as_user, _ = env
    _workflow(store, "wf_mine", owner=OWNER, name="Báo cáo thuế")
    _workflow(store, "wf_theirs", owner="someone.else")
    _workflow(store, "wf_mine_lc", owner=OWNER, tenant=OTHER_TENANT)
    sched = _run(store, "wf_mine", "scheduler")
    store.set_run_status(sched, "failed", error="boom")
    nul = _run(store, "wf_mine", None)              # NULL initiator = not a person
    poll = _run(store, "wf_mine", "ticket_poll")
    by_hand = _run(store, "wf_mine", OWNER)         # I started it: no notification
    theirs = _run(store, "wf_theirs", "scheduler")  # someone else's workflow
    other_tenant = _run(store, "wf_mine_lc", "scheduler", tenant=OTHER_TENANT)

    body = _feed(as_user, _principal(OWNER, roles=()))
    runs = {i["href"].rsplit("/", 1)[1] for i in body["items"]}
    assert {sched, nul, poll} <= runs
    assert not {by_hand, theirs, other_tenant} & runs

    failed = next(i for i in body["items"] if i["kind"] == "run_failed")
    assert failed["key"].startswith(f"run:{sched}:run.failed:")
    assert failed["href"] == f"/runs/{sched}"
    assert failed["params"] == {"workflow_name": "Báo cáo thuế", "step": ""}
    assert failed["title_key"] == "notifications.run_failed"
    assert (failed["toast"], failed["severity"]) == (True, "error")
    started = next(i for i in body["items"] if i["kind"] == "run_started")
    assert (started["toast"], started["severity"]) == (False, "info")
    assert body["unread"] == len(body["items"]) == 4  # 3 × run.created + 1 × run.failed
    assert body["in_app"] is True and body["cursor"]


def test_owner_falls_back_to_created_by_like_run_owner(env):
    store, as_user, _ = env
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, tenant_id, name, created_by, status) "
                       "VALUES ('wf_legacy', %s, 'legacy', %s, 'published')", (TENANT, OWNER))
    run_id = _run(store, "wf_legacy", "scheduler")
    assert any(i["href"] == f"/runs/{run_id}"
               for i in _feed(as_user, _principal(OWNER, roles=()))["items"])


# ── R-1: approvals go to whoever may DECIDE them ───────────────────────────────

def test_assignee_sees_the_approval_others_do_not(env):
    store, as_user, _ = env
    _workflow(store, "wf_ap", owner="someone.else", name="Đối soát ví")
    run_id = _run(store, "wf_ap", "scheduler")
    appr = store.create_approval(run_id, "s04_review", None, {}, assigned_sub=APPROVER)

    body = _feed(as_user, _principal(APPROVER))
    item = next(i for i in body["items"] if i["kind"] == "approval_new")
    assert item["key"] == f"approval:{appr}"
    assert item["href"] == f"/approvals?id={appr}"
    assert item["params"] == {"workflow_name": "Đối soát ví", "step": "s04_review"}
    assert (item["toast"], item["severity"], item["read"]) == (True, "warn", False)
    assert "approval_new" not in {i["kind"] for i in
                                  _feed(as_user, _principal(NOT_ASSIGNED))["items"]}


def test_a_user_without_the_decide_permission_is_not_notified(env):
    store, as_user, _ = env
    _workflow(store, "wf_rb", owner="someone.else")
    run_id = _run(store, "wf_rb", "scheduler")
    appr = store.create_approval(run_id, "s01", None, {})  # role-based (no assignee)
    assert f"approval:{appr}" in _keys(_feed(as_user, _principal(APPROVER)))
    assert f"approval:{appr}" not in _keys(
        _feed(as_user, _principal("viewer.z", roles=("finance.auditor",))))


def test_the_runs_own_initiator_is_not_notified(env):
    store, as_user, _ = env
    _workflow(store, "wf_sod", owner="someone.else")
    run_id = _run(store, "wf_sod", APPROVER)  # APPROVER started it by hand
    appr = store.create_approval(run_id, "s01", None, {})
    assert f"approval:{appr}" not in _keys(_feed(as_user, _principal(APPROVER)))
    assert f"approval:{appr}" in _keys(_feed(as_user, _principal(NOT_ASSIGNED)))


def test_r21_view_only_role_is_not_notified(env, monkeypatch):
    from services.api import _approval_visibility as vis

    store, as_user, _ = env
    _workflow(store, "wf_r21", owner="someone.else")
    run_id = _run(store, "wf_r21", "scheduler")
    appr = store.create_approval(run_id, "s07", None, {}, assigned_sub=APPROVER)
    definition = {"steps": [{"id": "s07", "type": "approval",
                             "visible_to_roles": ["ams.lead"]}]}
    monkeypatch.setattr(vis, "_definition_for", lambda _store, _run_id: definition)
    lead = _principal("lead.l", roles=(DECIDE_ROLE, "ams.lead"))
    # /approvals shows the card to the lead read-only (R-21) …
    from services.api.routes_approvals import _visible_rows
    shown = [r for r in _visible_rows(store, lead, "pending") if r["approval_id"] == appr]
    assert shown and shown[0]["can_decide"] is False
    # … but the bell does not announce a card the lead cannot decide.
    assert f"approval:{appr}" not in _keys(_feed(as_user, lead))


# ── R-5: one item when my run waits for the approval I decide ──────────────────

def test_waiting_for_my_own_approval_is_one_item(env):
    store, as_user, _ = env
    _workflow(store, "wf_wait", owner=OWNER)
    run_id = _run(store, "wf_wait", "scheduler")
    store.set_run_status(run_id, "awaiting_approval")
    waiting = [i for i in _feed(as_user, _principal(OWNER))["items"]
               if i["kind"] == "run_waiting"]
    assert len(waiting) == 1 and (waiting[0]["toast"], waiting[0]["severity"]) == (True, "warn")

    appr = store.create_approval(run_id, "s02", None, {}, assigned_sub=OWNER)
    body = _feed(as_user, _principal(OWNER))
    assert f"approval:{appr}" in _keys(body)
    assert _keys(body, "run_waiting") == []  # red if the R-5 dedupe is removed
    # someone who does not decide it keeps the "waiting" item (no card to replace it)
    other = _principal(OWNER, roles=())  # no approvals.decide ⇒ no card
    assert len(_keys(_feed(as_user, other), "run_waiting")) == 1


def test_a_repeated_status_write_is_one_item(env):
    store, as_user, _ = env
    _workflow(store, "wf_rep", owner=OWNER)
    run_id = _run(store, "wf_rep", "scheduler")
    for _ in range(3):  # set_run_status audits an unchanged status too
        store.set_run_status(run_id, "awaiting_login")
    body = _feed(as_user, _principal(OWNER, roles=()))
    assert len(_keys(body, "run_waiting")) == 1  # red if the repeat collapse is removed
    store.set_run_status(run_id, "running")
    store.set_run_status(run_id, "awaiting_login")  # a NEW wait after a resume
    assert len(_keys(_feed(as_user, _principal(OWNER, roles=())), "run_waiting")) == 2


def test_a_streak_keeps_its_first_key_when_the_cap_cuts_it(env):
    """The streak's FIRST event is the item, even when the newest-N cap no longer reaches
    it — a key that moved to a later repeat would re-announce an old wait as new."""
    from datetime import datetime, timedelta, timezone

    store, as_user, _ = env
    _workflow(store, "wf_cap", owner=OWNER)
    run_id = _run(store, "wf_cap", "scheduler")
    store.set_run_status(run_id, "awaiting_login")
    first = _keys(_feed(as_user, _principal(OWNER, roles=())), "run_waiting")
    for _ in range(3):
        store.set_run_status(run_id, "awaiting_login")
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    capped = feed.build_feed(store, tenant_id=TENANT, username=OWNER, approvals=[],
                             approval_meta={}, cutoff=cutoff, since=None, limit=30,
                             run_event_cap=1, overlap_seconds=60, in_app=True)
    assert _keys(capped, "run_waiting") == first  # red if repeats are collapsed after LIMIT


def test_run_items_drop_the_wait_an_approval_card_covers():
    from datetime import datetime, timezone

    ts = datetime(2026, 11, 17, tzinfo=timezone.utc)
    ev = [{"id": i, "run_id": "r1", "event_type": t, "created_at": ts, "workflow_name": "w"}
          for i, t in enumerate(["run.created", "run.awaiting_approval"], start=1)]
    assert [i["key"] for i in feed.run_items(ev, {"r1"})] == ["run:r1:run.created:1"]
    assert len(feed.run_items(ev, set())) == 2


def test_an_approval_needing_a_role_i_lack_is_not_notified(env):
    store, as_user, _ = env
    _workflow(store, "wf_role", owner="someone.else")
    run_id = _run(store, "wf_role", "scheduler")
    appr = store.create_approval(run_id, "s01", "hr.approver", {})
    assert f"approval:{appr}" not in _keys(_feed(as_user, _principal(APPROVER)))
    holder = _principal(NOT_ASSIGNED, roles=(DECIDE_ROLE, "hr.approver"))
    assert f"approval:{appr}" in _keys(_feed(as_user, holder))


def test_an_approval_of_an_ended_run_is_not_notified(env):
    store, as_user, _ = env
    _workflow(store, "wf_end", owner="someone.else")
    run_id = _run(store, "wf_end", "scheduler")
    appr = store.create_approval(run_id, "s01", None, {})
    assert f"approval:{appr}" in _keys(_feed(as_user, _principal(APPROVER)))
    with store._conn() as c:  # a pending row the closing write never reached (#2111)
        store._exec(c, "UPDATE runs SET status = 'failed' WHERE run_id = %s", (run_id,))
    assert f"approval:{appr}" not in _keys(_feed(as_user, _principal(APPROVER)))


def test_approvals_stay_in_their_tenant_admin_included(env):
    store, as_user, _ = env
    _workflow(store, "wf_home", owner="someone.else")
    _workflow(store, "wf_away", owner="someone.else", tenant=OTHER_TENANT)
    home = store.create_approval(_run(store, "wf_home", "scheduler"), "s01", None, {})
    away = store.create_approval(_run(store, "wf_away", "scheduler", tenant=OTHER_TENANT),
                                 "s01", None, {})
    for p in (_principal(APPROVER), _principal("admin.a", roles=("platform.admin",))):
        keys = _keys(_feed(as_user, p))
        assert f"approval:{home}" in keys, p.username
        assert f"approval:{away}" not in keys, p.username  # red without the home filter


# ── R-4 backend: read state ────────────────────────────────────────────────────

def test_mark_read_by_key_then_all(env):
    store, as_user, _ = env
    _workflow(store, "wf_rd", owner=OWNER)
    for _ in range(3):
        _run(store, "wf_rd", "scheduler")
    p = _principal(OWNER, roles=())
    body = _feed(as_user, p)
    assert body["unread"] == 3
    first = body["items"][0]["key"]
    resp = as_user(p).post("/me/notifications/read", json={"keys": [first]})
    assert resp.status_code == 204, resp.text
    body = _feed(as_user, p)
    assert body["unread"] == 2
    assert next(i for i in body["items"] if i["key"] == first)["read"] is True

    assert as_user(p).post("/me/notifications/read", json={"all": True}).status_code == 204
    assert _feed(as_user, p)["unread"] == 0
    _run(store, "wf_rd", "scheduler")  # newer than the "all" mark ⇒ unread again
    assert _feed(as_user, p)["unread"] == 1
    # read state is per user: someone else's marks do not leak
    assert as_user(_principal("x", roles=())).post(
        "/me/notifications/read", json={"all": True}).status_code == 204
    assert _feed(as_user, p)["unread"] == 1


def test_mark_read_rejects_an_empty_body(env):
    _store, as_user, _ = env
    for bad in ({}, {"keys": []}, {"keys": [1]}, {"all": "yes"}):
        assert as_user(_principal(OWNER)).post(
            "/me/notifications/read", json=bad).status_code == 422, bad


def test_mark_read_prunes_old_marks(env):
    from datetime import datetime, timedelta, timezone

    store, _as_user, _ = env
    old = datetime.now(timezone.utc) - timedelta(days=20)
    feed.mark_read(store, tenant_id=TENANT, username=OWNER, keys=["run:old:x:1"], now=old,
                   prune_days=14)
    feed.mark_read(store, tenant_id=TENANT, username=OWNER, keys=["run:new:x:2"],
                   prune_days=14)
    keys, _mark = feed.read_state(store, tenant_id=TENANT, username=OWNER)
    assert keys == {"run:new:x:2"}


# ── cursor, in_app, tenancy, auth ──────────────────────────────────────────────

def test_since_cursor_returns_only_newer_items(env):
    store, as_user, _ = env
    _workflow(store, "wf_cur", owner=OWNER)
    _run(store, "wf_cur", "scheduler")
    p = _principal(OWNER, roles=())
    first = _feed(as_user, p)
    # the route re-sends a 60 s overlap (FE dedupes by key) …
    assert _keys(_feed(as_user, p, since=first["cursor"])) == _keys(first)
    # … the builder itself drops everything not newer than cursor − overlap
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    again = feed.build_feed(store, tenant_id=TENANT, username=OWNER, approvals=[],
                            approval_meta={}, cutoff=cutoff,
                            since=feed.parse_cursor(first["cursor"]), limit=30,
                            run_event_cap=50, overlap_seconds=0, in_app=True)
    assert again["items"] == [] and again["unread"] == first["unread"]
    assert as_user(p).get("/me/notifications", params={"since": "nope"}).status_code == 422


def test_limit_is_bounded(env):
    _store, as_user, _ = env
    p = _principal(OWNER)
    assert as_user(p).get("/me/notifications", params={"limit": 51}).status_code == 422
    assert as_user(p).get("/me/notifications", params={"limit": 0}).status_code == 422


def test_in_app_flag_is_reported(env):
    from services.runtime import user_notification_prefs_store as prefs

    store, as_user, _ = env
    prefs.set_prefs(store, OWNER, {"in_app": False})
    assert _feed(as_user, _principal(OWNER))["in_app"] is False


def test_no_tenant_is_an_empty_feed_and_writes_nothing(env):
    store, as_user, _ = env
    _workflow(store, "wf_nt", owner=OWNER)
    _run(store, "wf_nt", "scheduler")
    p = _principal(OWNER, tenant=None)
    assert _feed(as_user, p) == {"items": [], "unread": 0, "cursor": "", "in_app": True}
    assert as_user(p).post("/me/notifications/read", json={"all": True}).status_code == 204
    with store._conn() as c:
        n = store._fetchone(c, "SELECT count(*) AS n FROM user_notification_cursor "
                               "WHERE username = %s", (OWNER,))["n"]
    assert n == 0


def test_routes_require_auth(env):
    _store, _as_user, client = env
    app.dependency_overrides.pop(current_principal, None)
    assert client.get("/me/notifications").status_code == 401
    assert client.post("/me/notifications/read", json={"all": True}).status_code == 401


# ── the mapping is data; the migration is idempotent ───────────────────────────

def test_event_mapping_matches_the_spec():
    expected = {
        "run.created": ("run_started", False, "info"),
        "run.succeeded": ("run_succeeded", False, "info"),
        "run.awaiting_approval": ("run_waiting", True, "warn"),
        "run.awaiting_login": ("run_waiting", True, "warn"),
        **{f"run.{s}": ("run_failed", True, "error")
           for s in ("failed", "cancelled", "partially_failed", "degraded")},
    }
    assert feed.RUN_EVENT_KINDS == expected
    assert feed.APPROVAL_KIND == ("approval_new", True, "warn")


def test_migration_runs_twice(pg_store):
    from services.runtime.migrations.user_notification_reads import apply_postgres

    with pg_store._conn() as c:
        apply_postgres(c)
        apply_postgres(c)
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT table_name FROM information_schema.tables WHERE table_name = ANY(%s)",
            (["user_notification_reads", "user_notification_cursor"],))
    assert {r["table_name"] for r in rows} == {"user_notification_reads",
                                              "user_notification_cursor"}


def test_the_card_title_never_reaches_the_notification_item():
    """R-7: the feed's text is the stable ``title_key`` + ``params`` only; two approvals of
    one run/step with different ``payload.title`` / ``ticket_view`` give identical items."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    base = {"run_id": "run_1", "step_id": "s_ok", "status": "pending", "created_at": now}
    a = {**base, "approval_id": "ap_a", "payload": {
        "title": "Cấp quyền A", "ticket_view": {"issue_key": "AMS-1", "title": "A"}}}
    b = {**base, "approval_id": "ap_b", "payload": {
        "title": "Cấp quyền B", "ticket_view": {"issue_key": "AMS-2", "title": "B"}}}
    meta = {"run_1": {"workflow_name": "Cấp quyền Jira"}}
    ia, ib = (feed.approval_items([r], meta, now - timedelta(hours=1))[0] for r in (a, b))
    assert ia["title_key"] == ib["title_key"] == "notifications.approval_new"
    assert ia["params"] == ib["params"] == {"workflow_name": "Cấp quyền Jira", "step": "s_ok"}
    assert "Cấp quyền A" not in repr(ia) and "AMS-2" not in repr(ib)
