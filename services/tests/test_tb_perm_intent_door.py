"""The two chat doors of O-3: the candidate label set, and starting a confirmed plan.

* ``intent/context.allowed_labels`` — "Cowork không gợi ý nhãn đó": a workflow owned
  by a worker the user is not assigned to must not even be OFFERED, otherwise the
  assistant proposes work the user will then be refused.
* ``intent/dispatch.start_run`` — chat confirm is a SECOND door onto the same effect
  as ``POST /runs``; without the same gate it is the weak one.

Each assertion is RED when its gate is removed (the predicate leaving
``_workflow_sql``, or the ``_assert_assigned`` call leaving ``start_run``).
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.intent import context as intent_context
from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.intent.schema_ddl import apply_to
from services.runtime.migrations.worker_members import apply_postgres
from services.runtime.workers import membership_store as ms

TENANT = "fptshop"
ME = "finance.lead"
OTHER = "someone.else"


class P:
    def __init__(self, sub=ME, *, departments=(), roles=("finance.operator",),
                 is_admin=False, tenant_id=TENANT):
        self.username = sub
        self.departments = tuple(departments)
        self.roles = tuple(roles)
        self.is_admin = is_admin
        self.tenant_id = tenant_id


@pytest.fixture
def db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    apply_postgres(pg_conn)
    return pg_conn


def _seed(conn, wid, *, worker_id=None, worker_visibility="personal",
          wf_visibility="tenant", owner=ME, members=()):
    with conn.cursor() as cur:
        if worker_id:
            cur.execute(
                "INSERT INTO workers (worker_id, tenant_id, display_name, "
                "visibility) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (worker_id, TENANT, f"An {worker_id}", worker_visibility))
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, "
            "worker_id, visibility, status) "
            "VALUES (%s, %s, %s, '', %s, %s, %s, 'published')",
            (wid, TENANT, wid, owner, worker_id, wf_visibility))
    conn.commit()
    for kind, ref, role in members:
        ms.add_member(conn, worker_id=worker_id, member_kind=kind, member_ref=ref,
                      role=role, granted_by="boss", tenant_id=TENANT)


def _labels(conn, principal):
    return intent_context.allowed_labels(conn, principal, tenant_id=TENANT,
                                         include_tools=False).labels


# ── S1 candidate labels ──────────────────────────────────────────────────────

def test_a_workflow_of_a_worker_i_am_not_assigned_to_is_not_offered(db):
    """RED when the assignment predicate leaves ``_workflow_sql``."""
    _seed(db, "wf_private", worker_id="wk_private",
          members=(("user", OTHER, "user"),))
    assert "workflow:wf_private" not in _labels(db, P(ME))
    assert "workflow:wf_private" in _labels(db, P(OTHER))


def test_a_workflow_of_a_worker_i_am_assigned_to_is_offered(db):
    _seed(db, "wf_mine", worker_id="wk_mine",
          members=(("user", ME, "user"), ("user", OTHER, "approver")))
    assert "workflow:wf_mine" in _labels(db, P(ME))


def test_an_assigned_org_unit_is_offered_to_its_members(db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO org_units (id, tenant_id, slug, name) "
                    "VALUES ('ou_fin', %s, 'finance', 'Tài chính')", (TENANT,))
    db.commit()
    _seed(db, "wf_unit", worker_id="wk_unit",
          members=(("org_unit", "ou_fin", "user"),))
    assert "workflow:wf_unit" in _labels(db, P(ME, departments=("finance",)))
    assert "workflow:wf_unit" not in _labels(db, P(OTHER, departments=("legal",)))


def test_a_workflow_with_no_owning_worker_is_still_offered(db):
    """Existing data: ``worker_id IS NULL`` keeps the pre-O-3 behaviour."""
    _seed(db, "wf_legacy", worker_id=None)
    assert "workflow:wf_legacy" in _labels(db, P(OTHER))


def test_a_worker_with_no_members_still_offers_its_workflows(db):
    _seed(db, "wf_unassigned", worker_id="wk_unassigned")
    assert "workflow:wf_unassigned" in _labels(db, P(OTHER))


def test_a_shared_worker_with_a_roster_is_not_offered_to_outsiders(db):
    """O-3: Cowork must not suggest a workflow the person cannot run, even when the
    worker is tenant-visible (the default). RED when a visibility carve-out returns."""
    _seed(db, "wf_open", worker_id="wk_open", worker_visibility="tenant",
          members=(("user", ME, "user"),))
    assert "workflow:wf_open" not in _labels(db, P(OTHER))
    assert "workflow:wf_open" in _labels(db, P(ME))


def test_platform_admin_sees_every_workflow(db):
    _seed(db, "wf_admin", worker_id="wk_admin", members=(("user", ME, "user"),))
    assert "workflow:wf_admin" in _labels(db, P(OTHER, roles=("platform.admin",),
                                                is_admin=True))


def test_the_non_workflow_label_families_are_untouched(db):
    """The filter must narrow ONLY the workflow family — a KB question is not a
    run and must stay routable."""
    _seed(db, "wf_private2", worker_id="wk_private2",
          members=(("user", OTHER, "user"),))
    labels = _labels(db, P(ME, departments=("finance",)))
    assert "kb:default" in labels
    assert "kb:finance" in labels
    assert "teach" in labels


# ── S6 dispatch: starting a confirmed plan ───────────────────────────────────

class _Store:
    """Store double exposing exactly what ``_assert_assigned`` + ``start_run`` use.

    Wraps the REAL test connection, so the authorisation SQL runs against the real
    schema; only ``create_run`` is a spy (asserting "no run was created" is the
    point of the test).
    """

    def __init__(self, conn):
        self._raw = conn
        self.created: list[dict] = []

    def _conn(self):
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            yield self._raw

        return _ctx()

    def _exec(self, con, sql, params=()):
        cur = con.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur

    def _fetchone(self, con, sql, params=()):
        return self._exec(con, sql, params).fetchone()

    def create_run(self, **kwargs):
        self.created.append(kwargs)
        return "run_spy_1"

    def set_run_status(self, *_a, **_k):
        return None


class _Client:
    def __init__(self):
        self.started: list[tuple] = []

    async def start_workflow(self, *args, **kwargs):
        self.started.append((args, kwargs))


class _Plan:
    kind = "run_workflow"
    params: dict = {}
    plan_hash = "sha256:test"

    def to_dict(self):
        return {"kind": self.kind}


def _start(store, client, principal, workflow_id):
    return asyncio.run(intent_dispatch.start_run(
        _Plan(), principal=principal, store=store, client=client,
        workflow_id=workflow_id))


def test_chat_confirm_refuses_a_workflow_i_am_not_assigned_to(db):
    """RED when ``_assert_assigned`` leaves ``start_run``: chat would become a way
    around ``POST /runs``."""
    _seed(db, "wf_chat_private", worker_id="wk_chat_private",
          members=(("user", OTHER, "user"),))
    store, client = _Store(db), _Client()

    with pytest.raises(PermissionError) as excinfo:
        _start(store, client, P(ME), "wf_chat_private")
    assert "wk_chat_private" in str(excinfo.value)
    # Fail BEFORE any side effect: no run row, no workflow started.
    assert store.created == []
    assert client.started == []


def test_chat_confirm_starts_the_run_for_an_assigned_member(db):
    _seed(db, "wf_chat_mine", worker_id="wk_chat_mine",
          members=(("user", ME, "user"),))
    store, client = _Store(db), _Client()

    run_id = _start(store, client, P(ME), "wf_chat_mine")
    assert run_id == "run_spy_1"
    assert len(store.created) == 1
    assert len(client.started) == 1


def test_chat_confirm_still_starts_a_workflow_with_no_owning_worker(db):
    _seed(db, "wf_chat_legacy", worker_id=None)
    store, client = _Store(db), _Client()
    assert _start(store, client, P(OTHER), "wf_chat_legacy") == "run_spy_1"


def test_chat_confirm_refuses_a_workflow_that_cannot_be_authorised(db):
    """A confirm whose target vanished must fail loud, not start a run that the FK
    would reject later and less legibly."""
    store, client = _Store(db), _Client()
    with pytest.raises(intent_dispatch.DispatchError):
        _start(store, client, P(ME), "wf_does_not_exist")
    assert store.created == []


def test_chat_confirm_refuses_a_workflow_outside_the_callers_tenant(db):
    """Tenant is the hard isolation boundary at BOTH doors.

    ``_run_start_service.resolve_workflow_for_run`` scopes its lookup with a bare
    ``tenant_id = %s`` and documents that legacy NULL-tenant rows are "likewise not
    runnable". The chat door must not be laxer, or confirming a plan becomes a way to
    run a row ``POST /runs`` refuses. RED when ``_assert_assigned``'s predicate grows
    an ``OR tenant_id IS NULL`` (or drops the tenant clause): both rows below would
    then authorise and a run would be created.
    """
    with db.cursor() as cur:
        # A legacy row with NO tenant, and one belonging to the OTHER chain.
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, "
            "visibility, status) VALUES "
            "('wf_chat_no_tenant', NULL, 'wf_chat_no_tenant', '', %s, "
            " 'tenant', 'published'), "
            "('wf_chat_other_tenant', 'long_chau', 'wf_chat_other_tenant', '', %s, "
            " 'tenant', 'published')",
            (ME, ME))
    db.commit()
    store, client = _Store(db), _Client()

    for wf_id in ("wf_chat_no_tenant", "wf_chat_other_tenant"):
        with pytest.raises(intent_dispatch.DispatchError):
            _start(store, client, P(ME), wf_id)
    assert store.created == []
    assert client.started == []


def test_my_own_taught_personal_workflow_is_offered_by_its_created_by(db):
    """RED when the workflow query ignores the legacy owner ``created_by``: teach
    activation writes ``created_by`` + a ``personal`` row with an empty ``owner_sub``,
    so the person who taught it could never route to it from chat."""
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, created_by,"
            " visibility, status) VALUES ('wf_taught', %s, 'wf_taught', '', '', %s,"
            " 'personal', 'published')", (TENANT, ME))
    db.commit()
    assert "workflow:wf_taught" in _labels(db, P(ME))
    assert "workflow:wf_taught" not in _labels(db, P(OTHER))


# ── spec kb-chat-intent-access (#2965): role members + "Ẩn" ──────────────────

def test_a_role_member_offers_the_workflow_only_to_holders_of_that_role(db):
    """R-1/R-2: a worker given to an app role (``member_kind='role'``) is offered to
    holders of the role and hidden from everybody else. RED when ``role_member``
    leaves ``assignment_predicate``."""
    _seed(db, "wf_hr_only", worker_id="wk_hr_only",
          members=(("role", "hr.operator", "user"), ("role", "hr.lead", "user")))
    assert "workflow:wf_hr_only" in _labels(db, P(OTHER, roles=("hr.operator",)))
    assert "workflow:wf_hr_only" in _labels(db, P(OTHER, roles=("hr.lead",)))
    assert "workflow:wf_hr_only" not in _labels(db, P(OTHER, roles=("finance.operator",)))


def test_without_runs_trigger_no_workflow_is_even_suggested(db):
    """R-3 ("Ẩn", B 2026-12-09): a person who cannot run a workflow does not SEE it —
    neither the run label nor its status twin. RED when ``allowed_labels`` offers
    workflow labels without the ``runs.trigger`` check."""
    _seed(db, "wf_open_all", worker_id=None)
    labels = _labels(db, P(ME, roles=("finance.auditor",)))
    assert "workflow:wf_open_all" not in labels
    assert "status:wf_open_all" not in labels
    assert "kb:default" in labels and "status" in labels
    assert "workflow:wf_open_all" in _labels(db, P(ME))


def test_the_capped_admit_path_also_needs_runs_trigger(db):
    """The #2201 cap fallback re-runs the workflow query; it must not re-open R-3."""
    _seed(db, "wf_capped", worker_id=None)
    capped = intent_context.AllowedLabels(labels=(), capped=("workflow",))
    assert intent_context.admits(db, P(ME), capped, "workflow:wf_capped", tenant_id=TENANT)
    assert not intent_context.admits(db, P(ME, roles=("finance.auditor",)), capped,
                                     "workflow:wf_capped", tenant_id=TENANT)
