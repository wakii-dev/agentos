"""P-7 / TD-0375 — the recording lane must not attach a recording to ANOTHER
tenant's skill row.

CONTEXT. ``skill_recordings.skill_id`` is a FK → ``skills(id)`` in v3 (v2 pointed at
the roster row), and no production writer creates ``skills`` yet — the real factory
is the proposal/compose path (T-2/T-31). So the carried v1 teach-a-recording lane
materialises the parent itself via ``_recording_shared.ensure_skill_row``, from a
CALLER-supplied id.

THE BUG these tests pin: ``skills.id`` is a GLOBAL primary key while ``tenant_id`` is
a separate column, so ``INSERT … ON CONFLICT (id) DO NOTHING`` was silent exactly
when it mattered — the id already existed under a different tenant. The insert
no-op'd, the lane carried on, and the recording FK-attached to another tenant's
skill (its own row keeps its own ``tenant_id``, so nothing looks wrong locally):
a cross-tenant parent created silently. The guard makes that a loud 409.

Red-when-reverted: drop the ``SELECT tenant_id … / raise HTTPException`` tail of
``ensure_skill_row`` and ``test_foreign_tenant_id_is_rejected`` /
``test_rejected_before_any_recording_can_attach`` fail — the call returns normally
and the foreign-owned parent is accepted.

PG-only (rules.md §5): the guard is about a real PK conflict + a real FK, so it is
exercised against a cloned migrated Postgres, never a double.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.api._recording_shared import ensure_skill_row

_TENANT_A = "fptshop"
_TENANT_B = "long_chau"


def _skill_row(store, skill_id: str) -> dict | None:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT id, tenant_id, skill_type, name FROM skills WHERE id=%s",
            (skill_id,))
    return dict(row) if row else None


def test_creates_the_parent_for_its_own_tenant(pg_store):
    with pg_store._conn() as c:
        ensure_skill_row(pg_store, c, skill_id="p7_skill_own", tenant_id=_TENANT_A)
        c.connection.commit()
    row = _skill_row(pg_store, "p7_skill_own")
    assert row is not None
    assert row["tenant_id"] == _TENANT_A
    assert row["skill_type"] == "fetch"          # lane default
    assert row["name"] == "P7 Skill Own"         # id → title-cased display name


def test_same_tenant_twice_is_idempotent(pg_store):
    """The lane re-runs (retry / resume); a second ensure must be a silent no-op."""
    with pg_store._conn() as c:
        ensure_skill_row(pg_store, c, skill_id="p7_skill_idem", tenant_id=_TENANT_A,
                         name="Lần Đầu")
        ensure_skill_row(pg_store, c, skill_id="p7_skill_idem", tenant_id=_TENANT_A,
                         name="Lần Hai")
        c.connection.commit()
    row = _skill_row(pg_store, "p7_skill_idem")
    # Still ONE row, still the first name (DO NOTHING, not an overwrite).
    assert row["tenant_id"] == _TENANT_A
    assert row["name"] == "Lần Đầu"
    with pg_store._conn() as c:
        n = dict(pg_store._fetchall(
            c, "SELECT COUNT(*) AS n FROM skills WHERE id=%s",
            ("p7_skill_idem",))[0])["n"]
    assert n == 1


def test_foreign_tenant_id_is_rejected(pg_store):
    """Tenant A owns the id; tenant B's lane must fail loud, not inherit the parent."""
    with pg_store._conn() as c:
        ensure_skill_row(pg_store, c, skill_id="p7_skill_shared", tenant_id=_TENANT_A)
        c.connection.commit()

    with pg_store._conn() as c:
        with pytest.raises(HTTPException) as caught:
            ensure_skill_row(pg_store, c, skill_id="p7_skill_shared",
                             tenant_id=_TENANT_B)

    assert caught.value.status_code == 409
    assert caught.value.detail["error"] == "SKILL_TENANT_MISMATCH"
    # The owning tenant is NEVER disclosed to the other tenant (no cross-tenant leak).
    assert _TENANT_A not in caught.value.detail["message"]
    # And the row still belongs to A — the rejected call changed nothing.
    assert _skill_row(pg_store, "p7_skill_shared")["tenant_id"] == _TENANT_A


def test_rejected_before_any_recording_can_attach(pg_store):
    """The raise happens BEFORE the caller writes its recording, so the foreign
    parent can never acquire a child row from the wrong tenant."""
    with pg_store._conn() as c:
        ensure_skill_row(pg_store, c, skill_id="p7_skill_guarded", tenant_id=_TENANT_A)
        c.connection.commit()

    with pg_store._conn() as c:
        try:
            ensure_skill_row(pg_store, c, skill_id="p7_skill_guarded",
                             tenant_id=_TENANT_B)
            attached = True   # guard gone: the lane would proceed to insert
        except HTTPException:
            attached = False
        c.connection.rollback()

    assert attached is False
    with pg_store._conn() as c:
        kids = pg_store._fetchall(
            c, "SELECT tenant_id FROM skill_recordings WHERE skill_id=%s",
            ("p7_skill_guarded",))
    assert [dict(r)["tenant_id"] for r in kids] == []


def test_untagged_platform_tenant_is_not_a_wildcard(pg_store):
    """'' (the repo's "no tenant" marker) must not silently match a real tenant —
    otherwise an untagged row would become every tenant's parent."""
    with pg_store._conn() as c:
        ensure_skill_row(pg_store, c, skill_id="p7_skill_untagged", tenant_id="")
        c.connection.commit()

    with pg_store._conn() as c:
        with pytest.raises(HTTPException) as caught:
            ensure_skill_row(pg_store, c, skill_id="p7_skill_untagged",
                             tenant_id=_TENANT_A)
    assert caught.value.detail["error"] == "SKILL_TENANT_MISMATCH"
