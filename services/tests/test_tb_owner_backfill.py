"""O-7 — every published process gets an owning digital worker, generically.

Spec: ``docs/specs/v3-teach-byot.html`` O-7, proof *"workflows.worker_id IS NULL = 0
cho quy trình published"*. Asserts both halves of
``migrations/workflow_owner_backfill``:

* the BACKFILL converges existing rows (including the ``created_by='seed'`` ones the
  seed path keeps writing) and says WHICH generic rule fired;
* ``missing_owner_reason`` is the fail-loud gate so NEW publishes cannot be ownerless.

Red when reverted:
  * drop the org-unit rule → ``test_prefers_a_worker_in_the_same_org_unit`` fails;
  * drop the domain rule (or join a non-existent ``workers.domain``) →
    ``test_falls_back_to_a_worker_in_the_same_domain`` fails;
  * drop the placeholder → ``test_unmatched_lands_in_the_tenant_placeholder`` fails;
  * scope the placeholder name globally instead of per tenant →
    ``test_two_tenants_get_two_placeholders`` fails on the CI-unique index;
  * widen the scope to drafts / already-owned rows →
    ``test_leaves_drafts_and_owned_rows_alone`` fails;
  * make the gate advisory → ``test_missing_owner_reason_is_the_publish_gate`` fails.
"""
from __future__ import annotations

import pytest

from services.runtime.migrations import workflow_owner_backfill as backfill_mod

_T1 = "fptshop"
_T2 = "longchau"


def _exec(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)


def _one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


def _unit(conn, unit_id, tenant, domain, slug=None):
    _exec(conn, "INSERT INTO org_units (id, tenant_id, slug, name, kind, domain) "
                "VALUES (%s,%s,%s,%s,'unit',%s) ON CONFLICT (id) DO NOTHING",
          (unit_id, tenant, slug or unit_id, unit_id, domain))


def _worker(conn, worker_id, tenant, unit=None, status="active", name=None):
    _exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, org_unit_id, "
                "status) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (worker_id) DO NOTHING",
          (worker_id, tenant, name or f"An {worker_id}", unit, status))


def _workflow(conn, wf_id, tenant, *, domain="", unit=None, status="published",
              worker_id=None):
    _exec(conn, "INSERT INTO workflows (id, tenant_id, name, domain, org_unit_id, "
                "status, worker_id, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,'seed') "
                "ON CONFLICT (id) DO NOTHING",
          (wf_id, tenant, wf_id, domain, unit, status, worker_id))


def _owner_of(conn, wf_id):
    return (_one(conn, "SELECT worker_id FROM workflows WHERE id=%s", (wf_id,)) or {}
            ).get("worker_id")


@pytest.fixture
def converged(pg_conn):
    """Run the backfill once so the SEEDED rows in the template DB are already
    converged — every later assertion is then about the rows the test itself adds.
    Also the spec proof: after one pass there is no published, ownerless process."""
    backfill_mod.backfill(pg_conn)
    assert _one(pg_conn, "SELECT COUNT(*) AS n FROM workflows "
                         "WHERE status='published' AND worker_id IS NULL")["n"] == 0
    return pg_conn


# ── the generic mapping, strongest signal first ────────────────────────────

def test_prefers_a_worker_in_the_same_org_unit(converged):
    """Rule 1: the workflow names the unit that does this work → that unit's worker
    owns it, even when another worker shares the domain."""
    conn = converged
    _unit(conn, "ou_tax", _T1, "tax")
    _unit(conn, "ou_other", _T1, "tax")
    _worker(conn, "wk_unit", _T1, unit="ou_tax")
    _worker(conn, "wk_domain_only", _T1, unit="ou_other")
    _workflow(conn, "wf_unit", _T1, domain="tax", unit="ou_tax")

    summary = backfill_mod.backfill(conn)
    assert summary["org_unit"] == 1 and summary["total"] == 1
    assert _owner_of(conn, "wf_unit") == "wk_unit"


def test_falls_back_to_a_worker_in_the_same_domain(converged):
    """Rule 2: no unit on the workflow (or no worker in it) → a worker whose ORG
    UNIT carries the workflow's domain. ``workers`` has no domain column, so this
    join is the only honest reading of "cùng domain"."""
    conn = converged
    _unit(conn, "ou_fin", _T1, "finance")
    _worker(conn, "wk_fin", _T1, unit="ou_fin")
    _workflow(conn, "wf_dom", _T1, domain="finance", unit=None)

    summary = backfill_mod.backfill(conn)
    assert summary["domain"] == 1 and summary["total"] == 1
    assert _owner_of(conn, "wf_dom") == "wk_fin"


def test_domain_match_ignores_other_tenants_and_inactive_workers(converged):
    """Tenant isolation + only ``active`` candidates: a matching worker in ANOTHER
    tenant (or an archived one here) must never become the owner."""
    conn = converged
    _unit(conn, "ou_hr_t2", _T2, "hr")
    _worker(conn, "wk_other_tenant", _T2, unit="ou_hr_t2")
    _unit(conn, "ou_hr_t1", _T1, "hr")
    _worker(conn, "wk_archived", _T1, unit="ou_hr_t1", status="archived")
    _workflow(conn, "wf_hr", _T1, domain="hr")

    summary = backfill_mod.backfill(conn)
    assert summary["unassigned"] == 1
    owner = _owner_of(conn, "wf_hr")
    assert owner == backfill_mod.unassigned_worker_id(_T1)
    assert owner not in ("wk_other_tenant", "wk_archived")


def test_tie_break_prefers_the_worker_that_already_owns_more(converged):
    """Deterministic ordering: among equals, the worker already carrying that area's
    processes wins — so two runs on the same data pick the same owner."""
    conn = converged
    _unit(conn, "ou_ops", _T1, "ops")
    _worker(conn, "wk_busy", _T1, unit="ou_ops")
    _worker(conn, "wk_idle", _T1, unit="ou_ops")
    _workflow(conn, "wf_owned_1", _T1, domain="ops", worker_id="wk_busy")
    _workflow(conn, "wf_owned_2", _T1, domain="ops", worker_id="wk_busy")
    _workflow(conn, "wf_tie", _T1, domain="ops")

    backfill_mod.backfill(conn)
    assert _owner_of(conn, "wf_tie") == "wk_busy"


# ── the placeholder ────────────────────────────────────────────────────────

def test_unmatched_lands_in_the_tenant_placeholder(converged):
    """Rule 3: nothing matches → an explicit, VISIBLE placeholder owner, created on
    demand. Better than NULL (invisible to every consumer) and better than guessing
    an unrelated worker (an audit would read that as a real assignment)."""
    conn = converged
    _workflow(conn, "wf_orphan", _T1, domain="nothing-matches-this")

    summary = backfill_mod.backfill(conn)
    assert summary["unassigned"] == 1
    placeholder = _one(conn, "SELECT worker_id, display_name, status, visibility "
                             "FROM workers WHERE worker_id=%s",
                       (backfill_mod.unassigned_worker_id(_T1),))
    assert placeholder is not None
    assert placeholder["display_name"] == backfill_mod.unassigned_worker_name(_T1)
    assert placeholder["display_name"].startswith(backfill_mod.UNASSIGNED_NAME_PREFIX)
    assert placeholder["status"] == "active"      # must be able to own + be re-assigned
    assert _owner_of(conn, "wf_orphan") == placeholder["worker_id"]


def test_two_tenants_get_two_placeholders(converged):
    """``uq_workers_display_name_ci`` is GLOBAL, so a bare "Chưa phân công" would
    collide on the second tenant — the name must be tenant-scoped."""
    conn = converged
    _workflow(conn, "wf_t1", _T1, domain="x-none")
    _workflow(conn, "wf_t2", _T2, domain="x-none")

    backfill_mod.backfill(conn)
    first, second = _owner_of(conn, "wf_t1"), _owner_of(conn, "wf_t2")
    assert first and second and first != second
    names = {_one(conn, "SELECT display_name FROM workers WHERE worker_id=%s",
                  (w,))["display_name"] for w in (first, second)}
    assert len(names) == 2


def test_placeholder_creation_is_idempotent(converged):
    """Called twice (two boots, two ownerless processes) → ONE placeholder row."""
    conn = converged
    with conn.cursor() as cur:
        first = backfill_mod.ensure_unassigned_worker(cur, _T1)
        second = backfill_mod.ensure_unassigned_worker(cur, _T1)
    assert first == second
    count = _one(conn, "SELECT COUNT(*) AS n FROM workers WHERE worker_id=%s",
                 (first,))["n"]
    assert count == 1


# ── scope + idempotency ────────────────────────────────────────────────────

def test_leaves_drafts_and_owned_rows_alone(converged):
    """Only PUBLISHED + ownerless rows are touched: a draft keeps its NULL (it is not
    live yet) and an owned process keeps ITS owner (never re-assigned)."""
    conn = converged
    _unit(conn, "ou_keep", _T1, "keep")
    _worker(conn, "wk_keep", _T1, unit="ou_keep")
    _worker(conn, "wk_real_owner", _T1, unit="ou_keep")
    _workflow(conn, "wf_draft", _T1, domain="keep", status="draft")
    _workflow(conn, "wf_owned", _T1, domain="keep", worker_id="wk_real_owner")

    backfill_mod.backfill(conn)
    assert _owner_of(conn, "wf_draft") is None
    assert _owner_of(conn, "wf_owned") == "wk_real_owner"


def test_second_pass_is_a_no_op(converged):
    """Idempotent: once converged, another pass assigns nothing and changes nothing —
    which is what lets this stay a registered migration that runs on every boot."""
    conn = converged
    _workflow(conn, "wf_once", _T1, domain="x-none")
    first = backfill_mod.backfill(conn)
    assert first["total"] == 1
    owner = _owner_of(conn, "wf_once")

    second = backfill_mod.backfill(conn)
    assert second == {"org_unit": 0, "domain": 0, "unassigned": 0, "total": 0}
    assert _owner_of(conn, "wf_once") == owner


def test_spec_proof_no_published_workflow_is_ownerless(converged):
    """The O-7 exit criterion itself, measured on a database that includes the seeded
    teams: ``workflows.worker_id IS NULL = 0`` for published processes."""
    conn = converged
    _workflow(conn, "wf_proof_a", _T1, domain="x-none")
    _workflow(conn, "wf_proof_b", _T2, domain="x-none")
    backfill_mod.backfill(conn)
    assert _one(conn, "SELECT COUNT(*) AS n FROM workflows "
                      "WHERE status='published' AND worker_id IS NULL")["n"] == 0


# ── the fail-loud publish gate ─────────────────────────────────────────────

def test_missing_owner_reason_is_the_publish_gate():
    """A publish/activate with no owner is REFUSED with a reason the user can act on;
    one with an owner passes. Pure function, so both publish routes and this test call
    it the same way."""
    assert backfill_mod.missing_owner_reason({"worker_id": "wk_1"}) is None
    for ownerless in ({}, {"worker_id": None}, {"worker_id": ""}, {"worker_id": "   "}):
        reason = backfill_mod.missing_owner_reason(ownerless)
        assert reason and "nhân viên số" in reason
        assert "kích hoạt" in reason  # says what to do, not just that it failed


def test_placeholder_owner_name_passes_the_persona_naming_rule():
    """RED when the placeholder name breaks the registry rule — the registry would
    then silently SKIP the row and every backfilled workflow loses its owner."""
    from services.runtime.workers.registry import _validate_display_name

    for tenant in ("fptshop", "long_chau", ""):
        name = backfill_mod.unassigned_worker_name(tenant)
        assert _validate_display_name(name) == name
    assert backfill_mod.unassigned_worker_name("fptshop") != \
        backfill_mod.unassigned_worker_name("long_chau")


def test_backfill_reads_tuple_rows_from_the_migrate_connection(converged):
    """``migrate.py`` passes a plain psycopg connection (tuple rows); the backfill
    once did ``dict(row)`` on those and crashed every deploy as soon as one published
    ownerless workflow existed (2026-10-25, api init container ``migrate-db``)."""
    from psycopg.rows import dict_row, tuple_row

    conn = converged
    _workflow(conn, "wf_tuple_rows", _T1, domain="", unit=None)
    conn.row_factory = tuple_row
    try:
        summary = backfill_mod.backfill(conn)
    finally:
        conn.row_factory = dict_row
    assert summary["total"] == 1
    assert _owner_of(conn, "wf_tuple_rows")
