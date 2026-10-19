#!/usr/bin/env python3
"""Revoke legacy / mis-tenant'd login sessions from the vault.

Background
----------
Before Stage 3H (`auth.tenant_of`, ~2026-05-28) the session vault fell back to
using the *username* as the `tenant_id` when an identity carried no `chain`
claim. That produced rows bucketed under a username (e.g. ``finance.lead``,
``admin.platform``) instead of a real chain (``fptshop`` / ``long_chau``), plus
an early ``__legacy__`` fallback bucket and a synthetic ``t1`` test tenant.
Those rows pre-date the fix and pollute the tenant boundary.

This script soft-deletes every *active* (``revoked = false``) session whose
``tenant_id`` is NOT one of the recognised real chains. It reuses
``SessionVault.revoke`` so each row goes through the canonical soft-delete:
``revoked = TRUE``, ``status = 'revoked'`` and the encrypted token blob zeroed
(``encrypted = ''``) — secrets are scrubbed, audit history (key/actor/time) is
kept.

Safety
------
* Dry-run by default. Nothing is mutated unless ``--apply`` is passed.
* Allowlist driven: only tenants in ``--valid-tenants`` are preserved, so the
  current ``fptshop`` sessions (incl. today's captures) and any ``long_chau``
  sessions are never touched.
* Idempotent: already-revoked rows are skipped, so re-running is a no-op.

Run inside the cluster (the API pod already has ``AGENTOS_DB_URL`` + the code)::

    # preview
    kubectl exec -n ho-agentos deploy/agentos-api -- \
        python scripts/revoke_legacy_sessions.py
    # execute
    kubectl exec -n ho-agentos deploy/agentos-api -- \
        python scripts/revoke_legacy_sessions.py --apply
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

# The real chains are the only valid tenant boundary (see auth.SEED_USERS /
# Keycloak `chain` claim). Everything else is legacy/test and gets revoked.
DEFAULT_VALID_TENANTS = ("fptshop", "long_chau")


def _import_vault():
    """Import SessionVault, tolerating either repo-root or services/ on sys.path."""
    try:
        from services.runtime.session_vault import SessionVault  # type: ignore
        return SessionVault
    except ModuleNotFoundError:
        here = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.dirname(here)
        for cand in (repo_root, os.path.join(repo_root, "services")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
        try:
            from services.runtime.session_vault import SessionVault  # type: ignore
            return SessionVault
        except ModuleNotFoundError:
            from runtime.session_vault import SessionVault  # type: ignore
            return SessionVault


def _fmt_ts(epoch: float | None) -> str:
    if not epoch:
        return "-"
    # extract(epoch ...) comes back as a Decimal from psycopg; coerce to float.
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).strftime("%Y-%m-%d %H:%M")


def _find_targets(vault, valid_tenants: set[str]) -> list[dict]:
    """Active sessions whose tenant_id is outside the valid-chain allowlist."""
    con = vault._conn()
    try:
        rows = con.execute(
            "SELECT key, tenant_id, actor, source_system, entity, name, status, "
            "extract(epoch from created_at) AS created_at, "
            "length(encrypted) AS tok_len "
            "FROM sessions "
            "WHERE revoked = FALSE AND tenant_id <> ALL(%s) "
            "ORDER BY tenant_id, created_at",
            (list(valid_tenants),),
        ).fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def _print_table(targets: list[dict]) -> None:
    if not targets:
        print("  (none)")
        return
    hdr = f"  {'tenant_id':<16} {'actor':<16} {'source':<14} {'entity':<6} {'created':<16} {'tok'}"
    print(hdr)
    print("  " + "-" * (len(hdr) - 2))
    for t in targets:
        print(
            f"  {str(t['tenant_id']):<16} {str(t.get('actor') or '-'):<16} "
            f"{str(t.get('source_system') or '-'):<14} {str(t.get('entity') or '-'):<6} "
            f"{_fmt_ts(t.get('created_at')):<16} {t.get('tok_len', 0)}"
        )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="Actually revoke. Without this flag the script only previews (dry-run).")
    ap.add_argument("--valid-tenants", default=",".join(DEFAULT_VALID_TENANTS),
                    help=f"Comma-separated allowlist of tenants to PRESERVE "
                         f"(default: {','.join(DEFAULT_VALID_TENANTS)}).")
    args = ap.parse_args()

    if not os.environ.get("AGENTOS_DB_URL"):  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366
        print("ERROR: AGENTOS_DB_URL is not set. Run inside the API pod / a context "
              "that has the DB connection string.", file=sys.stderr)
        return 2

    valid_tenants = {t.strip() for t in args.valid_tenants.split(",") if t.strip()}
    if not valid_tenants:
        print("ERROR: --valid-tenants resolved to an empty set; refusing to revoke "
              "every session.", file=sys.stderr)
        return 2

    SessionVault = _import_vault()
    vault = SessionVault()

    targets = _find_targets(vault, valid_tenants)

    print(f"Valid (preserved) tenants : {', '.join(sorted(valid_tenants))}")
    print(f"Active sessions to revoke : {len(targets)}")
    # Per-tenant breakdown so the operator can sanity-check the blast radius.
    by_tenant: dict[str, int] = {}
    for t in targets:
        by_tenant[t["tenant_id"]] = by_tenant.get(t["tenant_id"], 0) + 1
    if by_tenant:
        print("  by tenant_id: " + ", ".join(f"{k}={v}" for k, v in sorted(by_tenant.items())))
    print()
    _print_table(targets)
    print()

    if not targets:
        print("Nothing to do. ✓")
        return 0

    if not args.apply:
        print("DRY-RUN — no changes made. Re-run with --apply to revoke the rows above.")
        return 0

    revoked = 0
    for t in targets:
        # tenant_id=None → revoke by key without the tenant-match guard, since we
        # are intentionally operating across (invalid) tenants here.
        vault.revoke(t["key"])
        revoked += 1
    print(f"Revoked {revoked} session(s). Token blobs scrubbed, audit rows retained. ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
