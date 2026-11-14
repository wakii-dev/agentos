"""Backfill: self-ticked group PATs → cross-tenant staff grants (spec cross-tenant-staff R-13,
D-12, ADR-0106 decision 10).

Before this spec, "X works in tenant T" was proven by X registering a PAT and ticking T
(``mcp_credentials_group.register_group``: one ``mcp_credentials`` row per ticked tenant,
one shared ``group_id``). The grant table is now the ONE source (R-9), so every live grouped
PAT is converted ONCE into a grant ``source='migration'`` that the home lead sees and can
revoke on "Nhân sự của phòng".

Why not a schema migration: ``mcp_credentials`` stores no home tenant (only the audit trail
does, and audit may be pruned). The home tenant comes from THE user directory
(``cross_tenant_staff.home_identity``) — and a directory fault must never block the boot.

Rules: one write path (``cross_tenant_staff.grant``, idempotent via the live unique index;
re-running creates nothing new). Never silent: every person/group skipped is in the report
with its reason (no PAT value is ever read or printed). Directory unreachable ⇒ raise (the
CLI exits non-zero); what was granted stays, a re-run continues. No FPT Chat message
(AD-10). Default is a DRY RUN — ``--apply`` writes.

OQ-11 (B 2026-11-14): a converted row of a person holding no ``<dept>.*`` role of ANY lead
department is visible / revocable only by ``platform.admin`` — the report lists those people
under ``admin_only`` so the admin can review them.

    python -m services.runtime.workers.cross_tenant_staff_backfill [--apply]
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable

from ..tools.mcp_credentials_ddl import TABLE_CREDENTIALS

logger = logging.getLogger(__name__)

#: The OLD "works in" reading (spec cross-tenant-person-pat R-8, #1973): a live PAT
#: registered by ticking tenants. Lives only here now — nothing else reads it (R-9).
_WORKS_IN_SQL = (f"SELECT DISTINCT owner_sub, tenant_id, group_id FROM {TABLE_CREDENTIALS} "
                 "WHERE credential_kind = 'pat' AND status = 'active' AND expires_at > NOW() "
                 "AND group_id IS NOT NULL")

Directory = Callable[[str], "tuple[set[str], str] | None"]


def _groups(conn) -> dict[str, dict[str, set[str]]]:
    """``{person: {group_id: {tenant, …}}}`` of every live grouped PAT."""
    out: dict[str, dict[str, set[str]]] = {}
    with conn.cursor() as cur:
        cur.execute(_WORKS_IN_SQL + " ORDER BY owner_sub, group_id, tenant_id")
        for r in cur.fetchall():
            out.setdefault(str(r["owner_sub"]), {}).setdefault(
                str(r["group_id"]), set()).add(str(r["tenant_id"]))
    return out


def _no_lead_sees(roles: set[str]) -> bool:
    """OQ-11: no lead department covers any of ``roles`` (only ``platform.admin`` will)."""
    from services.api._people_permissions import LEAD_ROLES

    from .cross_tenant_staff import in_scope

    return not in_scope(LEAD_ROLES, False, roles)


def plan(conn, directory: Directory) -> dict[str, Any]:
    """What a run would do: ``{"grants": [(person, home, target)], "skipped": {reason:
    [person or person:group]}, "admin_only": [person]}``. Raises
    ``DirectoryUnavailableError`` unchanged."""
    from .ho_access import HO_TENANT

    grants: list[tuple[str, str, str]] = []
    skipped: dict[str, list[str]] = {}
    admin_only: list[str] = []
    for person, groups in sorted(_groups(conn).items()):
        identity = directory(person)
        if identity is None:
            skipped.setdefault("not_in_directory", []).append(person)
            continue
        home = str(identity[1] or "")
        if not home:
            skipped.setdefault("no_home_tenant", []).append(person)
            continue
        for group_id, tenants in sorted(groups.items()):
            if home not in tenants:
                skipped.setdefault("home_not_in_group", []).append(f"{person}:{group_id}")
                continue
            for target in sorted(tenants - {home, HO_TENANT}):
                if (person, home, target) not in grants:
                    grants.append((person, home, target))
        if any(g[0] == person for g in grants) and _no_lead_sees(set(identity[0] or ())):
            admin_only.append(person)
    return {"grants": grants, "skipped": skipped, "admin_only": admin_only}


def backfill(conn, directory: Directory, *, apply: bool = False) -> dict[str, Any]:
    """Plan, then (``apply``) grant each pair through the ONE writer. Returns the report:
    ``{"apply", "planned", "created", "existing", "refused", "skipped", "admin_only",
    "pairs"}``."""
    from .cross_tenant_staff import MIGRATION_ACTOR, GrantRefused, grant

    planned = plan(conn, directory)
    report: dict[str, Any] = {"apply": apply, "planned": len(planned["grants"]),
                              "created": 0, "existing": 0, "refused": {},
                              "skipped": planned["skipped"],
                              "admin_only": planned["admin_only"],
                              "pairs": [list(p) for p in planned["grants"]]}
    if not apply:
        return report
    for person, home, target in planned["grants"]:
        try:
            _row, created = grant(conn, home_tenant=home, person_sub=person,
                                  target_tenant=target, actor=MIGRATION_ACTOR, source="migration")
        except GrantRefused as exc:  # e.g. a ticked tenant that is no longer active
            conn.rollback()
            report["refused"].setdefault(exc.code, []).append(f"{person}:{target}")
            continue
        report["created" if created else "existing"] += 1
    return report


def main(argv: list[str] | None = None) -> int:
    """CLI: print the report as JSON; exit 1 when the directory could not answer."""
    import argparse

    from ..keycloak_client import DirectoryUnavailableError
    from ..knowledge.kb_reingest import connection
    from .cross_tenant_staff import home_identity

    parser = argparse.ArgumentParser(
        description="Convert self-ticked group PATs into cross-tenant staff grants (R-13).")
    parser.add_argument("--apply", action="store_true", help="write (default: dry run)")
    args = parser.parse_args(argv)
    try:
        with connection() as conn:
            report = backfill(conn, home_identity, apply=args.apply)
    except DirectoryUnavailableError as exc:
        logger.error("cross_tenant_staff_backfill stopped: directory unavailable (%s)", exc)
        print(json.dumps({"error": "directory_unavailable", "detail": str(exc)}))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    if report["admin_only"]:  # OQ-11: said plainly, not only inside the JSON
        print(f"OQ-11: {len(report['admin_only'])} người chỉ platform.admin thấy/gỡ được "
              f"(không có vai trò <phòng>.* của lead nào): {', '.join(report['admin_only'])}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())


__all__ = ["backfill", "main", "plan"]
