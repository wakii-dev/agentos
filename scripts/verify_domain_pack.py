#!/usr/bin/env python3
"""Verify a domain pack is fully applied — READ-ONLY (no DB writes).

Usage::

    python -m scripts.verify_domain_pack <slug>              # full check
    python -m scripts.verify_domain_pack <slug> --code-only  # image gate only
    python -m scripts.verify_domain_pack <slug> --dir infra/domain_packs

Runs inside the API image (kubectl exec) or locally with DB env set. Used by
``scripts/bootstrap_domain_pack.sh`` as (a) the pre-apply gate — is the pack
shipped in this image and is its code half (VALID_ROLES) present? — and (b) the
fail-closed post-apply verification of the DB SoT half.

Exit codes: 0 = all checks pass; 1 = gaps (report printed); 2 = pack not found;
3 = DB not configured (full mode needs a Postgres ``AGENTOPS_DB_URL`` — without
it the stores would silently fall back to in-code seed and every DB check would
read as "missing", masking the real misconfiguration).
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any


class DbNotConfiguredError(RuntimeError):
    """Full verification requested but no Postgres DSN is configured."""


def _check(checks: list[dict[str, Any]], name: str, ok: bool, detail: str = "") -> None:
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


def _require_db_backend() -> None:
    """Fail loud (exit 3) instead of letting the stores' fail-safe seed fallback
    masquerade as a genuinely-unapplied pack when AGENTOPS_DB_URL is unset."""
    from services.api.config import get_db_url, is_test_mode
    from services.runtime._store_base import is_postgres_dsn

    if is_postgres_dsn(get_db_url()) or is_test_mode():
        return
    raise DbNotConfiguredError(
        "full verification reads the DB SoT — set AGENTOPS_DB_URL to a "
        "postgresql:// URL (or run with --code-only for the image gate)")


def _code_checks(pack, checks: list[dict[str, Any]]) -> None:
    """Code half: every pack role must be in auth.VALID_ROLES (image gate)."""
    from services.api.auth import VALID_ROLES

    missing = [r for r in pack.roles if r not in VALID_ROLES]
    _check(checks, "roles_in_valid_roles", not missing,
           f"missing from VALID_ROLES: {missing}" if missing else
           f"all {len(pack.roles)} pack roles present")


def _db_checks(pack, checks: list[dict[str, Any]]) -> None:
    """DB SoT half: domain / NIST / redaction / department / tenants / grants."""
    from services.runtime import (
        departments_store,
        domain_redaction_store,
        domain_registry_store,
        nist_store,
        rbac_permissions_store,
        tenant_domains_store,
    )

    dom = domain_registry_store.get_domain(pack.slug)
    _check(checks, "domain_row", dom is not None,
           f"vertical={dom['vertical']}" if dom else "domains row missing")
    if dom is not None:
        _check(checks, "domain_vertical", dom.get("vertical") == pack.vertical,
               f"expected {pack.vertical!r}, got {dom.get('vertical')!r}")

    if pack.nist:
        prof = nist_store.get_profile_row(pack.vertical)
        _check(checks, "nist_profile", prof is not None,
               f"delegation_max={prof['delegation_max']}" if prof
               else f"nist profile for vertical {pack.vertical!r} missing")

    for policy in pack.redaction:
        feature = policy["feature"]
        pol = domain_redaction_store.get_policy(pack.slug, feature)
        _check(checks, f"redaction:{feature}", pol is not None,
               "" if pol else "policy row missing")

    if pack.department:
        dept_slug = str(pack.department.get("slug") or "").strip().lower()
        dept = departments_store.get_department(dept_slug)
        _check(checks, "department_row", dept is not None,
               "" if dept else f"departments row {dept_slug!r} missing")

    for tenant in pack.tenants:
        bound = {r["domain_id"] for r in tenant_domains_store.list_for_tenant(tenant)}
        _check(checks, f"tenant_binding:{tenant}", pack.slug in bound,
               "" if pack.slug in bound else "tenant_domains binding missing")

    from services.api.auth import VALID_ROLES

    for perm_key, pack_roles in pack.permission_grants.items():
        # Roles without their code half are dropped by the loader by design —
        # only roles present in VALID_ROLES are expected in the matrix.
        expected = [r for r in pack_roles if r in VALID_ROLES]
        current = set(rbac_permissions_store.get_roles(perm_key))
        missing = [r for r in expected if r not in current]
        _check(checks, f"grant:{perm_key}", not missing,
               f"missing roles: {missing}" if missing else "")


def verify(slug: str, dir: str | None = None, code_only: bool = False) -> dict[str, Any]:
    """Run the checks and return the report dict. Raises ``KeyError`` when the
    pack is not found (caller maps it to exit code 2)."""
    from services.runtime.domain_packs.registry import load_all_packs

    pack = next((p for p in load_all_packs(external_dir=dir) if p.slug == slug), None)
    if pack is None:
        raise KeyError(slug)

    checks: list[dict[str, Any]] = []
    _check(checks, "pack_loads", True, f"{len(pack.roles)} roles, "
           f"{len(pack.permission_grants)} grants")
    _code_checks(pack, checks)
    if not code_only:
        _require_db_backend()
        _db_checks(pack, checks)

    return {
        "slug": slug,
        "mode": "code-only" if code_only else "full",
        "checks": checks,
        "ok": all(c["ok"] for c in checks),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_domain_pack",
        description="Read-only verification that a domain pack is fully applied.")
    parser.add_argument("slug", help="pack slug (built-in or in --dir)")
    parser.add_argument("--dir", default=None,
                        help="optional external pack dir (built-ins always searched)")
    parser.add_argument("--code-only", action="store_true",
                        help="image gate only: pack ships in image + roles in code")
    args = parser.parse_args(argv)

    try:
        report = verify(args.slug, args.dir, code_only=args.code_only)
    except KeyError:
        print(f"ERROR: domain pack {args.slug!r} not found — is it shipped in "
              "this image / present in --dir?", file=sys.stderr)
        return 2
    except DbNotConfiguredError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
