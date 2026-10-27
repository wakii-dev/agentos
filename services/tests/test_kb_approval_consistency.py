"""T-7 (spec kb-harness-wave-3): R-12 / D-A2 — the chain and the RBAC matrix are ONE SoT.

Runs on the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``), so the stages seeded by ``migrations.kb_quality_wave2``, the RBAC
matrix rows, the invariant module and the HTTP surface all see ONE real database.

What is pinned here (each maps to the spec's red-when-removed table):

* **the invariant holds on the shipped configuration** — every active stage's role is
  granted ``kb.faq.edit`` from the SOURCE, so both gauges read 0 on a fresh database
  (R-12's CI acceptance). This is the test that fails the day somebody narrows
  ``permissions._KB_HR_GROUP``.
* **a broken stage is COUNTED, with the frozen queue measured** — revoking one role
  makes ``count_unactionable_stages`` report exactly 1 stage ROW and
  ``agentos_kb_approval_stage_pending_blocked`` the number of FAQ waiting there. Both
  go red if D-A2 is removed.
* **the admin does not mask it** — the metric measures the step's OWN role, and since
  spec kb-doc-faq-lifecycle D-15 ``platform.admin`` is no stage override at all.
* **OQ-1(b): RBAC is the only grant path** — a role that is not a real role identity
  can never be granted the permission, so such a stage is unfixable-by-grant and
  reported; the migration refuses to store that value in the first place.
* **a watched RBAC write answers 422 and is STILL APPLIED** — R-12 asks for a loud
  warning, not a hard block (an admin must be able to fix a wrong configuration in
  either order).
* **the migration is idempotent** — applies twice with no error, probe holds.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import make_dev_token
from services.runtime import rbac_permissions_store as rbac_store
from services.runtime.knowledge import approval_consistency as consistency
from services.runtime.knowledge import faq_approval, faq_store
from services.runtime.migrations import kb_governance_wave3 as migration

TENANT = "fptshop"
OPERATOR, LEAD, APPROVER = "hr.operator", "hr.lead", "hr.approver"
#: The roles of the shared 2-level chain (spec kb-doc-faq-lifecycle D-3).
AUTHOR, LEAD_ROLE = "kb.author", "kb.lead"
#: platform.admin only — the admin user the RBAC routes are gated to.
ADMIN_USER = "admin.platform"
PERMISSION = consistency.FAQ_EDIT_PERMISSION


# ── fixtures / helpers ───────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean_matrix():
    """Reset the RBAC store + its cache around every test — ``get_roles`` is cached
    per PROCESS, so a revoke that leaked into the next test would silently change
    which stages it finds broken."""
    rbac_store.reset_store()
    yield
    rbac_store.reset_store()


def _client() -> TestClient:
    from services.api.app import app

    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str = ADMIN_USER) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _grant(*roles: str) -> dict:
    """Set ``kb.faq.edit``'s role set through the canonical store writer (validates,
    versions, audits, busts the cache) — never by raw SQL, which would leave the
    cached resolver disagreeing with the row."""
    return rbac_store.set_roles(PERMISSION, list(roles), updated_by="test")


def _default_roles() -> tuple[str, ...]:
    from services.api.permissions import default_roles

    return tuple(default_roles(PERMISSION))


def _without(role: str) -> list[str]:
    return [r for r in _default_roles() if r != role]


def _pending_faq(count: int = 3, *, tenant: str = TENANT) -> list[int]:
    """``count`` FAQ waiting at the chain's FIRST stage, created through the engine's
    own entry rule (:func:`faq_approval.entry_state`) rather than a hand-written
    status, so "waiting" means what it means in production."""
    ids: list[int] = []
    with kb_connection() as conn:
        status, stage_id = faq_approval.entry_state(conn, tenant)
        assert stage_id is not None, "the shared chain must be seeded by the migration"
        for n in range(count):
            ids.append(faq_store.insert_faq(
                conn, tenant, question=f"Nghỉ phép năm được bao nhiêu ngày {n}?",
                answer="12 ngày.", answer_spans=["12 ngày."], status=status,
                approval_stage_id=stage_id))
        conn.commit()
    return ids


def _add_stage(*, role: str, stage_key: str, ord_: int = 90,
               tenant: str | None = TENANT) -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_approval_stage (tenant_id, stage_key, label, role, "
            "granularity, can_edit, ord, status) "
            "VALUES (%s, %s, %s, %s, 'per_question', TRUE, %s, 'active') RETURNING id",
            (tenant, stage_key, "Bước thử", role, ord_))
        stage_id = int(cur.fetchone()["id"])
        conn.commit()
    return stage_id


def _gauge(metric, tenant: str) -> float:
    for sample in metric.collect()[0].samples:
        if sample.labels.get("tenant") == tenant:
            return float(sample.value)
    return -1.0


def _unactionable_gauge(tenant: str = TENANT) -> float:
    return _gauge(consistency.APPROVAL_STAGE_UNACTIONABLE, tenant)


def _blocked_gauge(tenant: str = TENANT) -> float:
    return _gauge(consistency.APPROVAL_STAGE_PENDING_BLOCKED, tenant)


# ── the invariant on the shipped configuration ───────────────────────────────


def test_every_seeded_stage_role_holds_the_faq_permission():
    """OQ-1(b) + R-12's CI acceptance: the grant comes from the SOURCE, so a fresh
    database is already consistent — no migration, no hand-edited row.

    Red the day ``permissions._KB_HR_GROUP`` is narrowed: that is exactly the change
    that would freeze an HR queue in production with no error anywhere.
    """
    granted = set(consistency.granted_roles())
    assert {OPERATOR, LEAD, APPROVER} <= granted
    with kb_connection() as conn:
        chain = faq_approval.load_chain(conn, TENANT)
        assert chain, "the shared chain must be seeded"
        assert consistency.unactionable_stages(conn, TENANT) == ()
        assert consistency.count_unactionable_stages(conn) == {}
        assert consistency.pending_blocked(conn) == {}
        assert consistency.warnings(conn) == []


def test_the_gauges_read_zero_when_the_invariant_holds():
    """``= 0`` must be PUBLISHED, not merely absent: a gauge only set when something
    is found is indistinguishable from a gauge nobody updates."""
    with kb_connection() as conn:
        totals = consistency.refresh_gauges(conn)
    assert totals == {"unactionable": 0, "pending_blocked": 0}
    for tenant in consistency._tenants():
        assert _unactionable_gauge(tenant) == 0.0
        assert _blocked_gauge(tenant) == 0.0


# ── a broken stage is counted, and the frozen queue measured ─────────────────


def test_a_stage_whose_role_lost_the_permission_is_counted_once():
    """R-12 red-when-removed: revoke ``kb.author`` and stage 1 has a queue and
    nobody who can decide it. ONE stage row ⇒ count 1 (not one per tenant: the row is
    shared, the fan-out is the gauge's job)."""
    _pending_faq(2)
    _grant(*_without(AUTHOR))
    with kb_connection() as conn:
        broken = consistency.unactionable_stages(conn, TENANT)
        assert [s.stage_key for s in broken] == ["author-review"]
        assert [s.role for s in broken] == [AUTHOR]
        assert consistency.count_unactionable_stages(conn) == {
            consistency.SHARED_TENANT_KEY: 1}


def test_the_blocked_gauge_is_the_number_of_frozen_faq():
    """The stage count says the configuration is wrong; THIS says how much content is
    frozen — the number that justifies paging someone. Compared against the real row
    count, not a constant."""
    faq_ids = _pending_faq(4)
    _grant(*_without(AUTHOR))
    with kb_connection() as conn:
        assert consistency.pending_blocked(conn) == {TENANT: len(faq_ids)}
        totals = consistency.refresh_gauges(conn)
    assert totals == {"unactionable": 1, "pending_blocked": len(faq_ids)}
    assert _blocked_gauge(TENANT) == float(len(faq_ids))
    assert _unactionable_gauge(TENANT) == 1.0
    # The shared stage blocks the OTHER tenant's chain too, but no FAQ of theirs is
    # waiting — the two gauges answer different questions and must not be conflated.
    assert _unactionable_gauge("long_chau") == 1.0
    assert _blocked_gauge("long_chau") == 0.0


def test_a_warning_names_the_stage_the_role_and_the_frozen_count():
    """"422 kèm cảnh báo tường minh": a warning an admin cannot act on is noise, so it
    carries the stage, the role, the queue depth and a machine code."""
    _pending_faq(2)
    _grant(*_without(LEAD_ROLE))
    with kb_connection() as conn:
        found = consistency.warnings(conn, TENANT)
    assert len(found) == 1
    warning = found[0]
    assert warning["code"] == consistency.WARN_STAGE_UNACTIONABLE
    assert warning["stage_key"] == "lead-review"
    assert warning["role"] == LEAD_ROLE
    assert warning["pending"] == 0           # the queue sits at stage 1, not here
    assert LEAD_ROLE in warning["message_vi"] and PERMISSION in warning["message_vi"]


def test_the_admin_does_not_mask_a_broken_stage():
    """What is measured is the step's OWN role. ``platform.admin`` holds the permission
    but is no longer a stage override at all (spec kb-doc-faq-lifecycle D-15: admins
    read and configure, they give no verdict) — so a broken step really has nobody."""
    _grant(*_without(AUTHOR))
    assert faq_approval.ADMIN_ROLE in consistency.granted_roles()
    with kb_connection() as conn:
        broken = consistency.unactionable_stages(conn, TENANT)
        assert [s.role for s in broken] == [AUTHOR]
        assert faq_approval.may_act(broken[0], [faq_approval.ADMIN_ROLE]) is False


def test_a_repaired_grant_sends_the_gauges_back_to_zero():
    """A GAUGE, not a counter: the operator's question is "is it broken right now",
    and the answer has to be able to go back DOWN."""
    _pending_faq(2)
    _grant(*_without(AUTHOR))
    with kb_connection() as conn:
        assert consistency.refresh_gauges(conn)["unactionable"] == 1
        _grant(*_default_roles())
        assert consistency.refresh_gauges(conn) == {"unactionable": 0,
                                                    "pending_blocked": 0}
    assert _unactionable_gauge(TENANT) == 0.0
    assert _blocked_gauge(TENANT) == 0.0


def test_a_tenant_override_stage_is_attributed_to_that_tenant():
    """A broken TENANT row is that tenant's defect, not the shared chain's — the key
    tells an operator which chain to go fix."""
    _add_stage(role="finance.auditor", stage_key="audit-review", tenant=TENANT)
    with kb_connection() as conn:
        assert consistency.count_unactionable_stages(conn) == {TENANT: 1}
        assert [s.stage_key for s in consistency.unactionable_stages(conn, TENANT)] == [
            "audit-review"]
        assert consistency.unactionable_stages(conn, "long_chau") == ()


# ── OQ-1(b): RBAC is the only grant path ────────────────────────────────────


def test_a_stage_role_that_is_not_a_real_role_can_never_be_granted():
    """The unfixable-by-grant case: the matrix validates writes against
    ``VALID_ROLES``, so a typo'd stage role can never be granted the permission. D-A2
    must report it rather than wait for an admin edit that cannot exist."""
    _add_stage(role="hr.oprator", stage_key="typo-review")
    with kb_connection() as conn:
        assert [s.role for s in consistency.unactionable_stages(conn, TENANT)] == [
            "hr.oprator"]
    with pytest.raises(rbac_store.RbacValidationError):
        _grant(*_default_roles(), "hr.oprator")


def test_orphan_editors_names_roles_that_own_no_active_stage():
    """The mirror defect: the authoring group holds ``kb.faq.edit`` but owns no stage —
    they may write FAQ and no step will take their verdict. Report-only (no gauge):
    for them this is the intended design, which is why it must not look like an
    incident."""
    with kb_connection() as conn:
        counts = consistency.count_orphan_editors(conn)
        active = {s.role for s in faq_approval.load_chain(conn, TENANT)}
    expected = [r for r in consistency.granted_roles()
                if r != faq_approval.ADMIN_ROLE and r not in active]
    assert counts[TENANT] == len(expected)
    assert "finance.operator" in expected
    assert AUTHOR not in expected and LEAD_ROLE not in expected


# ── boot hook contract ──────────────────────────────────────────────────────


def test_startup_check_never_raises_and_never_blocks_boot():
    """The caller is the API bootstrap: an unreachable table must not stop the service
    from starting (same contract as ``faq_unservable.startup_check``)."""
    class Exploding:
        def cursor(self, *args, **kwargs):
            raise RuntimeError("kb_approval_stage is locked")

    out = consistency.startup_check(Exploding())
    assert out == {"unactionable": 0, "pending_blocked": 0, "warnings": []}


def test_startup_check_reports_the_broken_stage_without_repairing_it():
    """It does NOT self-heal, unlike the lifecycle sweep it is modelled on: both halves
    of the disagreement are deliberate human edits, so guessing which one was the
    mistake could re-grant a right somebody revoked on purpose."""
    _pending_faq(1)
    _grant(*_without(AUTHOR))
    with kb_connection() as conn:
        out = consistency.startup_check(conn)
    assert out["unactionable"] == 1 and out["pending_blocked"] == 1
    assert [w["role"] for w in out["warnings"]] == [AUTHOR]
    # the grant is untouched — reporting is the whole job
    assert AUTHOR not in consistency.granted_roles()


# ── call site 2: after PUT /admin/rbac-permissions/{key} ────────────────────


def test_a_watched_rbac_write_that_breaks_the_chain_answers_422_but_is_applied():
    """R-12: "422 kèm cảnh báo tường minh (không chặn cứng)". The write STANDS — a hard
    refusal would deadlock an admin who must fix the stage first — and the body says
    so, so a client that only renders the error text does not imply nothing happened.
    """
    _pending_faq(3)
    response = _client().put(f"/admin/rbac-permissions/{PERMISSION}",
                             json={"roles": _without(AUTHOR)}, headers=_hdr())
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["applied"] is True
    assert [w["stage_key"] for w in body["warnings"]] == ["author-review"]
    assert body["warnings"][0]["pending"] == 3
    assert "Đã LƯU" in body["detail"]
    # …and the matrix really changed: the warning is not a rollback in disguise.
    assert AUTHOR not in consistency.granted_roles()
    assert AUTHOR not in rbac_store.get_roles(PERMISSION)


def test_a_watched_rbac_write_that_keeps_every_stage_role_answers_200():
    """The check must not punish a legitimate edit: dropping a role no stage names is
    exactly what the matrix is for."""
    response = _client().put(f"/admin/rbac-permissions/{PERMISSION}",
                             json={"roles": _without("finance.operator")},
                             headers=_hdr())
    assert response.status_code == 200, response.text
    assert "finance.operator" not in response.json()["roles"]


def test_a_write_to_an_unwatched_permission_skips_the_check():
    """Scoped to :data:`WATCHED_PERMISSIONS`: no other key can change who gives a
    verdict, and sweeping the chain for all ~90 keys would be waste."""
    _pending_faq(1)
    _grant(*_without(AUTHOR))              # the chain IS broken right now
    assert "metrics.read" not in consistency.WATCHED_PERMISSIONS
    response = _client().put("/admin/rbac-permissions/metrics.read",
                             json={"roles": ["platform.admin"]}, headers=_hdr())
    assert response.status_code == 200, response.text


def test_the_rbac_routes_stay_admin_only():
    """Auth default-DENY is unchanged by this wave — the invariant check is additive."""
    response = _client().put(f"/admin/rbac-permissions/{PERMISSION}",
                             json={"roles": _without(OPERATOR)},
                             headers=_hdr("finance.approver"))
    assert response.status_code == 403


# ── migration (T-7 owns the governance migration) ───────────────────────────


def test_the_migration_applies_twice_without_error():
    with kb_connection() as conn:
        migration.apply_postgres(conn)
        assert migration.schema_complete(conn) is True
        migration.apply_postgres(conn)          # idempotent: safe on every boot
        assert migration.schema_complete(conn) is True


def test_the_role_id_check_refuses_a_label_where_a_role_belongs():
    """R-12 producer side: a display label in ``role`` creates a step nobody can ever
    decide and no RBAC edit can repair, so the write is refused at the boundary."""
    import psycopg

    with kb_connection() as conn:
        migration.apply_postgres(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        _add_stage(role="Trưởng phòng HR", stage_key="label-review")


def test_the_migration_keeps_every_shipped_stage_role_legal():
    """The CHECK validates existing rows on ADD CONSTRAINT — a seeded role it refused
    would make the migration raise on every boot."""
    with kb_connection() as conn:
        assert migration._offending_roles(conn) == []
        migration.apply_postgres(conn)
        chain = faq_approval.load_chain(conn, TENANT)
    assert [s.role for s in chain] == [AUTHOR, LEAD_ROLE]
