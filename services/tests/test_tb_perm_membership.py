"""The ONE run-authorisation rule — ``runtime/workers/membership`` (spec O-3).

Every assertion here is RED when the corresponding branch leaves ``may_run`` /
``assignment_predicate``. The last test is the anti-drift guard: the per-row check
and the SQL predicate are two shapes of one rule, so they are compared over the
whole truth table rather than trusted to stay in step.

PG-only (rules §5.1): the rule is SQL (``EXISTS``, ``ANY(...::text[])``, a recursive
CTE over the org tree), so a double would be measuring a different thing.
"""
from __future__ import annotations

import pytest

from services.runtime.migrations.worker_members import apply_postgres
from services.runtime.workers import membership as mb
from services.runtime.workers import membership_store as ms

TENANT = "fptshop"
ME = "finance.lead"
OTHER = "someone.else"
# ``finance.operator`` is in the code default of ``runs.trigger``; the permission
# half is therefore satisfied and these tests isolate the ASSIGNMENT half.
RUNNER_ROLES = ("finance.operator",)


class P:
    """Principal stand-in (same attribute names ``membership`` reads)."""

    def __init__(self, sub=ME, *, departments=(), roles=RUNNER_ROLES,
                 is_admin=False, tenant_id=TENANT):
        self.username = sub
        self.departments = tuple(departments)
        self.roles = tuple(roles)
        self.is_admin = is_admin
        self.tenant_id = tenant_id


@pytest.fixture
def db(pg_conn):
    apply_postgres(pg_conn)
    return pg_conn


def _worker(conn, worker_id, *, visibility="personal", owner=None, tenant=TENANT):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workers (worker_id, tenant_id, display_name, visibility, "
            "owner_sub) VALUES (%s, %s, %s, %s, %s)",
            (worker_id, tenant, f"An {worker_id}", visibility, owner))
    conn.commit()
    return worker_id


def _workflow(conn, wid, *, worker_id=None, visibility="personal", owner=ME,
              tenant=TENANT, status="published"):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, owner_sub, worker_id, "
            "visibility, status) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (wid, tenant, wid, owner, worker_id, visibility, status))
    conn.commit()
    return {"id": wid, "tenant_id": tenant, "worker_id": worker_id or "",
            "visibility": visibility}


def _unit(conn, unit_id, slug, *, parent=None, head=None, tenant=TENANT,
          hrm_code=None):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO org_units (id, tenant_id, slug, name, parent_id, "
            "head_sub, hrm_code) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (unit_id, tenant, slug, slug.upper(), parent, head, hrm_code))
    conn.commit()
    return unit_id


def _grant(conn, worker_id, kind, ref, role="user"):
    return ms.add_member(conn, worker_id=worker_id, member_kind=kind,
                         member_ref=ref, role=role, granted_by="boss",
                         tenant_id=TENANT)


# ── the two "keep existing data working" branches ────────────────────────────

def test_workflow_without_an_owning_worker_keeps_the_old_behaviour(db):
    """RED when the ``legacy_no_worker`` branch is removed: every pre-TB-5 row
    (``workflows.worker_id IS NULL``) would start returning 403."""
    row = _workflow(db, "wf_no_worker", worker_id=None)
    decision = mb.may_run(db, P(), row)
    assert decision.allowed
    assert decision.via == "legacy_no_worker"


def test_worker_with_no_members_yet_keeps_the_old_behaviour(db):
    """RED when the ``legacy_no_roster`` branch is removed."""
    worker = _worker(db, "wk_unassigned")
    row = _workflow(db, "wf_unassigned", worker_id=worker)
    decision = mb.may_run(db, P(), row)
    assert decision.allowed
    assert decision.via == "legacy_no_roster"


def test_one_member_closes_the_gate_for_everybody_else(db):
    """The gate arms itself from DATA, not a flag: granting the FIRST member is
    what makes the worker private. RED when ``not_assigned`` stops denying."""
    worker = _worker(db, "wk_armed")
    row = _workflow(db, "wf_armed", worker_id=worker)
    _grant(db, worker, "user", ME)

    assert mb.may_run(db, P(ME), row).allowed
    denied = mb.may_run(db, P(OTHER), row)
    assert not denied.allowed
    assert denied.via == "not_assigned"
    assert denied.worker_id == worker


# ── the three allow branches ─────────────────────────────────────────────────

def test_an_assigned_person_may_run(db):
    worker = _worker(db, "wk_person")
    row = _workflow(db, "wf_person", worker_id=worker)
    _grant(db, worker, "user", ME)
    _grant(db, worker, "user", "third.party")
    assert mb.may_run(db, P(ME), row).via == "member_user"


@pytest.mark.parametrize("role", ["owner", "user", "approver"])
def test_any_assignment_role_counts_as_assigned_for_running(db, role):
    """owner / user / approver are all "assigned people"; only the APPROVAL gate
    narrows to ``approver``."""
    worker = _worker(db, f"wk_role_{role}")
    row = _workflow(db, f"wf_role_{role}", worker_id=worker)
    _grant(db, worker, "user", ME, role=role)
    assert mb.may_run(db, P(ME), row).allowed


def test_an_assigned_org_unit_covers_its_members(db):
    worker = _worker(db, "wk_unit")
    row = _workflow(db, "wf_unit", worker_id=worker)
    _unit(db, "ou_fin", "finance")
    _grant(db, worker, "org_unit", "ou_fin")

    assert mb.may_run(db, P(ME, departments=("finance",)), row).via == "member_org_unit"
    assert not mb.may_run(db, P(OTHER, departments=("legal",)), row).allowed


def test_assigning_a_division_covers_the_units_inside_it(db):
    """RED when the recursive ancestor walk leaves ``principal_unit_refs``: giving
    a worker to a whole block must reach the people in its sub-units."""
    worker = _worker(db, "wk_division")
    row = _workflow(db, "wf_division", worker_id=worker)
    _unit(db, "ou_block", "finance-block")
    _unit(db, "ou_team", "tax-team", parent="ou_block")
    _grant(db, worker, "org_unit", "ou_block")

    inside = P(ME, departments=("tax-team",))
    assert mb.may_run(db, inside, row).via == "member_org_unit"
    assert not mb.may_run(db, P(OTHER, departments=("retail",)), row).allowed


def test_an_org_unit_may_be_assigned_by_slug_or_by_id(db):
    """Both spellings exist in the wild (UI knows slugs, ETL knows ids)."""
    worker = _worker(db, "wk_slug")
    row = _workflow(db, "wf_slug", worker_id=worker)
    _unit(db, "ou_slug", "accounting")
    _grant(db, worker, "org_unit", "accounting")
    assert mb.may_run(db, P(ME, departments=("accounting",)), row).allowed


def test_heading_a_unit_counts_even_without_a_department_claim(db):
    worker = _worker(db, "wk_head")
    row = _workflow(db, "wf_head", worker_id=worker)
    _unit(db, "ou_head", "ops", head=ME)
    _grant(db, worker, "org_unit", "ou_head")
    assert mb.may_run(db, P(ME, departments=()), row).allowed


def test_a_tenant_visible_workflow_of_a_shared_worker_is_closed_once_it_has_a_roster(db):
    """O-3 proof: a roster closes the worker even when worker + workflow are
    tenant-visible (workers default to shared). RED when a visibility carve-out
    comes back."""
    worker = _worker(db, "wk_shared", visibility="tenant")
    row = _workflow(db, "wf_shared", worker_id=worker, visibility="tenant")
    _grant(db, worker, "user", "only.insider")
    decision = mb.may_run(db, P(OTHER), row)
    assert not decision.allowed and decision.via == "not_assigned"


def test_a_tenant_visible_workflow_of_a_PRIVATE_worker_is_not_open(db):
    """Workflow visibility alone must not override the roster: the owning worker
    has to be shared too, else 'tenant' would be a hole in O-3."""
    worker = _worker(db, "wk_private", visibility="personal")
    row = _workflow(db, "wf_private_tenant", worker_id=worker, visibility="tenant")
    _grant(db, worker, "user", "only.insider")
    assert not mb.may_run(db, P(OTHER), row).allowed


def test_the_ancestor_walk_never_leaves_the_tenant(db):
    """RED when the recursive step of ``_UNITS_SQL`` loses its tenant filter.

    ``org_units.parent_id`` carries no tenant check in the schema, so a mis-stitched
    tree (an ETL pass that parents one chain's unit under another's) would otherwise
    hand the principal a FOREIGN org-unit id, and an assignment recorded against that
    id would then match — tenant is the hard isolation boundary and no org-tree shape
    may soften it. The seed unit is in this tenant, its parent is not: the walk must
    stop at the border, so the grant on the foreign parent must NOT authorise.
    """
    worker = _worker(db, "wk_cross_tenant")
    row = _workflow(db, "wf_cross_tenant", worker_id=worker)
    _unit(db, "ou_other_root", "other-root", tenant="long_chau")
    _unit(db, "ou_local_leaf", "local-leaf", parent="ou_other_root")
    _grant(db, worker, "org_unit", "ou_other_root")

    me = P(ME, departments=("local-leaf",))
    assert "ou_local_leaf" in mb.principal_unit_refs(db, me, tenant_id=TENANT)
    assert "ou_other_root" not in mb.principal_unit_refs(db, me, tenant_id=TENANT)
    decision = mb.may_run(db, me, row)
    assert not decision.allowed and decision.via == "not_assigned"


def test_a_personal_workflow_of_a_shared_worker_stays_assigned_only(db):
    worker = _worker(db, "wk_shared2", visibility="tenant")
    row = _workflow(db, "wf_personal", worker_id=worker, visibility="personal")
    _grant(db, worker, "user", "only.insider")
    assert not mb.may_run(db, P(OTHER), row).allowed


# ── the permission half + admin ──────────────────────────────────────────────

@pytest.mark.parametrize("member_role", ["owner", "user"])
def test_without_runs_trigger_an_explicit_runner_row_runs(db, member_role):
    """R-9 (spec kb-chat-intent-access, B 2026-12-10): an explicit roster row
    (role owner|user) carries the right to start that worker's workflows by itself.
    RED when ``may_run`` stops delegating to ``membership_access.may_trigger``."""
    worker = _worker(db, f"wk_perm_{member_role}")
    row = _workflow(db, f"wf_perm_{member_role}", worker_id=worker)
    _grant(db, worker, "user", ME, role=member_role)
    decision = mb.may_run(db, P(ME, roles=("finance.auditor",)), row)
    assert decision.allowed and decision.via == "explicit_user"


def test_without_runs_trigger_only_an_explicit_runner_row_opens_the_door(db):
    """RED when membership becomes a way AROUND RBAC beyond R-9: approver-only
    (AD-8), a worker with no roster, a workflow with no worker and an ephemeral plan
    all stay closed without ``runs.trigger``."""
    me = P(ME, roles=("finance.auditor",))
    approver_worker = _worker(db, "wk_perm_appr")
    approver_row = _workflow(db, "wf_perm_appr", worker_id=approver_worker)
    _grant(db, approver_worker, "user", ME, role="approver")
    bare_worker = _worker(db, "wk_perm_bare")
    bare_row = _workflow(db, "wf_perm_bare", worker_id=bare_worker)
    no_worker_row = _workflow(db, "wf_perm_none")
    runner_worker = _worker(db, "wk_perm_eph")   # ME IS a runner here: only ephemeral denies
    _grant(db, runner_worker, "user", ME)
    ephemeral_row = {**_workflow(db, "wf_perm_eph", worker_id=runner_worker),
                     "ephemeral": True}
    for row in (approver_row, bare_row, no_worker_row, ephemeral_row):
        decision = mb.may_run(db, me, row)
        assert not decision.allowed, row
        assert decision.via == "no_permission", row


def test_platform_admin_bypasses_the_roster(db):
    worker = _worker(db, "wk_admin")
    row = _workflow(db, "wf_admin", worker_id=worker)
    _grant(db, worker, "user", "nobody.else")
    assert mb.may_run(db, P(OTHER, roles=("platform.admin",)), row).via == "admin"


def test_revoking_a_member_closes_the_door_again(db):
    """Soft-delete must actually revoke: RED if a read forgets
    ``revoked_at IS NULL``."""
    worker = _worker(db, "wk_revoke")
    row = _workflow(db, "wf_revoke", worker_id=worker)
    granted = _grant(db, worker, "user", ME)
    _grant(db, worker, "user", "keeper")  # keeps the roster non-empty
    assert mb.may_run(db, P(ME), row).allowed

    ms.revoke_member(db, worker_id=worker, member_id=granted["id"])
    denied = mb.may_run(db, P(ME), row)
    assert not denied.allowed
    assert denied.via == "not_assigned"


# ── scheduled firing (handoff IR-5) ──────────────────────────────────────────

def test_a_schedule_runs_with_the_rights_of_whoever_scheduled_it(db):
    worker = _worker(db, "wk_sched")
    _workflow(db, "wf_sched", worker_id=worker)
    _grant(db, worker, "user", ME)

    allowed = mb.may_run_as_subject(db, subject_sub=ME,
                                    subject_roles=("finance.operator",),
                                    workflow_id="wf_sched")
    denied = mb.may_run_as_subject(db, subject_sub=OTHER,
                                   subject_roles=("finance.operator",),
                                   workflow_id="wf_sched")
    assert allowed.allowed and allowed.via == "member_user"
    assert not denied.allowed


def test_a_legacy_schedule_with_no_author_keeps_firing(db):
    worker = _worker(db, "wk_sched_legacy")
    _workflow(db, "wf_sched_legacy", worker_id=worker)
    _grant(db, worker, "user", ME)
    decision = mb.may_run_as_subject(db, subject_sub="", workflow_id="wf_sched_legacy")
    assert decision.allowed and decision.via == "legacy_no_subject"


def test_a_schedule_whose_workflow_vanished_is_refused(db):
    decision = mb.may_run_as_subject(db, subject_sub=ME, workflow_id="wf_gone")
    assert not decision.allowed
    assert decision.via == "workflow_not_found"


# ── the migration itself ─────────────────────────────────────────────────────

def test_the_migration_is_idempotent_and_the_vocabulary_is_enforced(pg_conn):
    """Applying twice is a no-op (the migrate-twice gate, rules §5.14), and the
    CHECK constraints reject a value outside the vocabulary — so a typo is a write
    error, not a row nobody ever matches."""
    import psycopg

    apply_postgres(pg_conn)
    apply_postgres(pg_conn)  # second pass must not raise

    with pg_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM worker_members")
        assert dict(cur.fetchone())["n"] == 0

    _worker(pg_conn, "wk_vocab")
    for kind, ref, role in (("group", "x", "user"), ("user", "x", "root"),
                            ("user", "", "user")):
        with pytest.raises(psycopg.errors.CheckViolation):
            with pg_conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO worker_members (id, worker_id, member_kind, "
                    "member_ref, role) VALUES (%s, %s, %s, %s, %s)",
                    ("wm_bad", "wk_vocab", kind, ref, role))
        pg_conn.rollback()


def test_a_revoked_grant_can_be_granted_again(db):
    """RED if uniqueness is not PARTIAL: grant → revoke → grant must work, and the
    history row must survive next to the new live one."""
    worker = _worker(db, "wk_regrant")
    first = _grant(db, worker, "user", ME)
    ms.revoke_member(db, worker_id=worker, member_id=first["id"])
    second = _grant(db, worker, "user", ME)

    assert second["id"] != first["id"] and second["created"] is True
    assert len(ms.list_members(db, worker, include_revoked=True)) == 2
    assert len(ms.list_members(db, worker)) == 1


# ── anti-drift: the row check and the SQL predicate are ONE rule ─────────────

def _predicate_says(conn, principal, workflow_id) -> bool:
    sql = ("SELECT " + mb.assignment_predicate("w") +
           " AS ok FROM workflows w WHERE w.id = %(wf)s")
    params = {"wf": workflow_id,
              **mb.assignment_params(conn, principal, tenant_id=TENANT)}
    return bool(mb.fetch_one(conn, sql, params).get("ok"))


def test_sql_predicate_and_row_check_agree_on_the_whole_truth_table(db):
    """The label set (SQL) and the run door (Python) must never disagree — a label
    the user can see but not run, or the reverse, is the drift this pins."""
    _unit(db, "ou_x", "unit-x")
    cases = []
    for idx, (wk_vis, wf_vis, grant) in enumerate([
            ("personal", "personal", None),
            ("personal", "personal", ("user", ME)),
            ("personal", "personal", ("user", OTHER)),
            ("personal", "tenant", ("user", OTHER)),
            ("tenant", "tenant", ("user", OTHER)),
            ("tenant", "personal", ("user", OTHER)),
            ("ho", "tenant", ("user", OTHER)),
            ("personal", "personal", ("org_unit", "ou_x")),
            ("personal", "tenant", ("org_unit", "ou_x")),
    ]):
        worker = _worker(db, f"wk_m{idx}", visibility=wk_vis)
        row = _workflow(db, f"wf_m{idx}", worker_id=worker, visibility=wf_vis)
        if grant:
            _grant(db, worker, grant[0], grant[1])
        cases.append((f"wf_m{idx}", row))

    for departments in ((), ("unit-x",)):
        principal = P(ME, departments=departments)
        for workflow_id, row in cases:
            assert _predicate_says(db, principal, workflow_id) is \
                mb.may_run(db, principal, row).allowed, (
                    f"predicate/row disagreement on {workflow_id} "
                    f"(departments={departments})")


# ── spec kb-chat-intent-access (#2965) R-1: member_kind 'role' ───────────────

def test_a_role_member_runs_for_every_holder_of_the_role(db):
    """RED when the ``role_member`` atom leaves ``_fragments`` / ``_probe``."""
    worker = _worker(db, "wk_by_role")
    row = _workflow(db, "wf_by_role", worker_id=worker)
    _grant(db, worker, "role", "hr.operator")
    decision = mb.may_run(db, P(OTHER, roles=("hr.operator",)), row)
    assert decision.allowed and decision.via == "member_role"
    denied = mb.may_run(db, P(OTHER, roles=("finance.operator",)), row)
    assert not denied.allowed and denied.via == "not_assigned"


def test_a_role_approver_decides_for_the_worker(db):
    worker = _worker(db, "wk_role_approver")
    _grant(db, worker, "role", "hr.lead", role="approver")
    assert mb.may_decide(db, P(OTHER, roles=("hr.lead",)), worker_id=worker).allowed
    assert not mb.may_decide(db, P(OTHER, roles=("hr.operator",)), worker_id=worker).allowed


def test_an_unknown_role_is_refused_at_write(db):
    """Fail-loud: a role nobody can hold would arm the roster and match no one."""
    worker = _worker(db, "wk_bad_role")
    with pytest.raises(ms.MemberValidationError):
        _grant(db, worker, "role", "hr.operatorr")
    assert ms.list_members(db, worker) == ()


def test_the_migration_relaxes_an_old_kind_check_in_place(pg_conn):
    """A table created before ``role`` existed keeps the old named CHECK: the DO block
    must replace it (and stay idempotent). RED when the relax statement is removed."""
    apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE worker_members DROP CONSTRAINT chk_worker_members_kind")
        cur.execute("ALTER TABLE worker_members ADD CONSTRAINT chk_worker_members_kind "
                    "CHECK (member_kind IN ('user', 'org_unit'))")
    pg_conn.commit()
    apply_postgres(pg_conn)
    apply_postgres(pg_conn)
    _worker(pg_conn, "wk_relaxed")
    row = _grant(pg_conn, "wk_relaxed", "role", "hr.operator")
    assert row["member_kind"] == "role"


def test_role_members_keep_predicate_and_row_check_in_agreement(db):
    """The truth-table guard extended with the role atom (both shapes, one rule)."""
    cases = []
    for idx, grant in enumerate([("role", "hr.operator"), ("role", "hr.lead"),
                                 ("user", OTHER)]):
        worker = _worker(db, f"wk_r{idx}", visibility="tenant")
        row = _workflow(db, f"wf_r{idx}", worker_id=worker, visibility="tenant")
        _grant(db, worker, *grant)
        cases.append((f"wf_r{idx}", row))
    for roles in (("finance.operator",), ("hr.operator",), ("hr.lead", "hr.operator")):
        principal = P(ME, roles=roles)
        for workflow_id, row in cases:
            assert _predicate_says(db, principal, workflow_id) is \
                mb.may_run(db, principal, row).allowed, (workflow_id, roles)
