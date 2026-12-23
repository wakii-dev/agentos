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
#: spec ``kb-doc-faq-lifecycle`` D-3: the two department-agnostic approval levels carry
#: exactly the KB rights ``hr.operator`` / ``hr.lead`` carry (``kb.read`` comes from the
#: baseline group). WHICH department they act for comes from the identity token (ADR-0097),
#: enforced in ``knowledge.department_access`` (T-2) — not by a narrower right here.
KB_LEVEL_ROLES = ("kb.author", "kb.lead")
#: Roles whose KB rights this module converges (HR roles + the two levels).
KB_RIGHTS_ROLES = (*HR_KB_ROLES, *KB_LEVEL_ROLES)


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _hr_target_roles(permission_key: str) -> list[str]:
    """Role set a seeded ``kb.`` row should carry: the CODE default UNIONED with
    :data:`KB_RIGHTS_ROLES` for the two rights R-20 names. Fails loud on an unknown role —
    ``auth.VALID_ROLES`` stays the single source of role IDENTITIES."""
    from services.api.auth import VALID_ROLES
    from services.api.auth.permissions import PERMISSIONS

    unknown = [r for r in KB_RIGHTS_ROLES if r not in VALID_ROLES]
    if unknown:
        raise RuntimeError(
            f"kb_quality_wave2: KB_RIGHTS_ROLES not in auth.VALID_ROLES: {unknown}")
    roles = set(PERMISSIONS[permission_key].default_roles)
    if permission_key in HR_KB_PERMISSIONS:
        roles |= set(KB_RIGHTS_ROLES)
    return sorted(roles)


def _kb_targets(conn: Any) -> dict[str, list[str]]:
    """``kb.*`` key → roles the code default (+ R-20 HR roles) grants, for every
    never-edited seeded ``kb.`` row whose key is still in the code registry."""
    with _cursor(conn) as cur:
        cur.execute("SELECT permission_key FROM rbac_permissions "
                    "WHERE permission_key LIKE 'kb.%%' AND updated_by = 'seed'")
        keys = [str(r["permission_key"]) for r in cur.fetchall()]
    targets: dict[str, list[str]] = {}
    for key in keys:
        try:
            targets[key] = _hr_target_roles(key)
        except KeyError:      # a key no longer in the code registry
            continue
    return targets


def _stale_kb_permissions(conn: Any) -> list[dict]:
    """Never-edited ``kb.`` rows MISSING a role :func:`_hr_target_roles` grants."""
    from .rbac_implicit_converge import stale_seed_rows

    return stale_seed_rows(conn, _kb_targets(conn))


def _converge_kb_permissions(conn: Any) -> int:
    """Lift NEVER-EDITED ``kb.`` permission rows to include the code default (R-20).

    Closes the generic gap behind E-27: a widened default never reached a seeded
    database because ``rbac_permissions._seed`` inserts ``ON CONFLICT DO NOTHING``.
    Only ``updated_by = 'seed'`` rows are touched, so an admin edit wins.

    ADDITIVE ONLY (TD-1211): it used to SET the row to exactly the code default, which
    also REMOVED roles the default did not name. During a rolling deploy an older pod
    image then stripped ``tenant.member`` (added by a newer migration) from
    ``kb.read`` on v3 CI 2026-10-22, and every baseline-only user got 403 on kb-chat.
    Both converges now share :func:`rbac_implicit_converge.converge_additively`."""
    from .rbac_implicit_converge import converge_additively

    return converge_additively(conn, _kb_targets(conn))


__all__ = ["HR_KB_PERMISSIONS", "HR_KB_ROLES", "KB_LEVEL_ROLES", "KB_RIGHTS_ROLES",
           "_converge_kb_permissions",
           "_stale_kb_permissions"]
