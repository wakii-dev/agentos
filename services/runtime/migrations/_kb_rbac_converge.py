"""R-20 (kb-quality-wave-2): lift never-edited ``kb.*`` RBAC rows to the code default.

Split out of ``kb_quality_wave2`` for the 500-LOC budget (spec ``kb-v2-port`` T-2);
the bodies are the v2 ones (``frt-aix-bo`` @ ``a51e47ba``) unchanged. Role IDENTITIES
stay in ``services.api.auth.VALID_ROLES`` and the code default in
``services.api.permissions.PERMISSIONS`` — this module only converges seeded rows to
them; an admin edit (``updated_by <> 'seed'``) always wins.
"""
from __future__ import annotations

from typing import Any

#: R-20 / E-27: KB rights the 3 HR roles must carry in the SOURCE.
HR_KB_ROLES = ("hr.operator", "hr.lead", "hr.approver")
HR_KB_PERMISSIONS = ("kb.admin", "kb.faq.edit")


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _hr_target_roles(permission_key: str) -> list[str]:
    """Role set a seeded ``kb.`` row should carry: the CODE default UNIONED with
    :data:`HR_KB_ROLES` for the two rights R-20 names. Fails loud on an unknown role —
    ``auth.VALID_ROLES`` stays the single source of role IDENTITIES."""
    from services.api.auth import VALID_ROLES
    from services.api.permissions import PERMISSIONS

    unknown = [r for r in HR_KB_ROLES if r not in VALID_ROLES]
    if unknown:
        raise RuntimeError(
            f"kb_quality_wave2: HR_KB_ROLES not in auth.VALID_ROLES: {unknown}")
    roles = set(PERMISSIONS[permission_key].default_roles)
    if permission_key in HR_KB_PERMISSIONS:
        roles |= set(HR_KB_ROLES)
    return sorted(roles)


def _stale_kb_permissions(conn: Any) -> list[dict]:
    """Never-edited ``kb.`` rows whose roles differ from :func:`_hr_target_roles`."""
    with _cursor(conn) as cur:
        cur.execute("SELECT permission_key, roles, label, updated_by "
                    "FROM rbac_permissions WHERE permission_key LIKE 'kb.%%' "
                    "AND updated_by = 'seed' ORDER BY permission_key")
        rows = [dict(r) for r in cur.fetchall()]
    stale: list[dict] = []
    for row in rows:
        current = [str(r) for r in (row["roles"] or [])] if isinstance(
            row["roles"], list) else []
        try:
            target = _hr_target_roles(str(row["permission_key"]))
        except KeyError:      # a key no longer in the code registry
            continue
        if sorted(current) != target:
            stale.append({**row, "roles": current, "target": target})
    return stale


def _converge_kb_permissions(conn: Any) -> int:
    """Lift NEVER-EDITED ``kb.`` permission rows to the current code default (R-20).

    Closes the generic gap behind E-27: CI carries ``hr.lead`` for ``kb.admin`` +
    ``kb.faq.edit`` only as a hand-edited ``rbac_permissions`` ROW while the code
    default has no ``hr.*``, and ``rbac_permissions._seed`` inserts ``ON CONFLICT DO
    NOTHING`` — so a widened default never reaches a seeded database and a FRESH
    cluster loses the right. Only ``updated_by = 'seed'`` rows are touched: an admin
    edit WINS and is left alone, which is what makes a re-run unable to undo a
    deliberate revocation. The prior row is appended to ``rbac_permissions_history``
    with ``rbac_permissions_store.set``'s version arithmetic."""
    from psycopg.types.json import Json

    changed = 0
    for row in _stale_kb_permissions(conn):
        key = str(row["permission_key"])
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO rbac_permissions_history "
                "(permission_key, roles, label, version, updated_by) SELECT %s, %s, "
                "%s, count(*) + 1, %s FROM rbac_permissions_history "
                "WHERE permission_key = %s",
                (key, Json(row["roles"]), row["label"], str(row["updated_by"]), key))
            cur.execute(
                "UPDATE rbac_permissions SET roles = %s, updated_by = 'seed', "
                "updated_at = NOW() WHERE permission_key = %s",
                (Json(row["target"]), key))
            changed += int(cur.rowcount or 0)
    conn.commit()
    return changed


__all__ = ["HR_KB_PERMISSIONS", "HR_KB_ROLES", "_converge_kb_permissions",
           "_stale_kb_permissions"]
