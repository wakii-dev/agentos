#!/usr/bin/env python3
"""Backfill: put every user that has a ``chain`` attribute into its ``/chains/<chain>``
group (spec v3-sso-login R-1 follow-up, TD-0628).

After R-1 a HUMAN token's tenant comes only from exactly one ``/chains/<tenant>`` group,
so users created before the admin-users writer joined that group (e.g. ``e2e-api-*``)
403 ``NO_TENANT``. This runs the SAME code path as ``POST /admin/users``
(``services.api._admin_users_chain.sync_chain_group``) over the realm. Idempotent.
Missing tenant groups are reported and exit non-zero — never auto-created (realm
provisioning owns them: ``infra/keycloak/``).

Uses ``KeycloakAdminClient`` (service-account ``agentos-admin``) configured through the
normal settings env: ``AGENTOS_KEYCLOAK_INTERNAL_URL`` (realm base) and
``AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET``. Dev EKS has no in-cluster Keycloak (its realm is the
CI realm ``ain-dev``, spec dev-env-eks R-9), so point it at that realm::

    AGENTOS_KEYCLOAK_INTERNAL_URL=<CI realm base, e.g. $DEV_EKS_OIDC_ISSUER> \\
    AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET=<the env's admin client secret, never on argv> \\
      .venv/bin/python scripts/backfill_chain_groups.py            # dry-run
      .venv/bin/python scripts/backfill_chain_groups.py --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.api._admin_users_chain import backfill_chain_groups  # noqa: E402
from services.api.config import get_keycloak_internal_url  # noqa: E402
from services.runtime.keycloak_client import get_keycloak_admin_client  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true", help="write (default: dry-run)")
    args = ap.parse_args()

    realm_url = get_keycloak_internal_url()
    if not realm_url:
        print("AGENTOS_KEYCLOAK_INTERNAL_URL is not set", file=sys.stderr)
        return 2
    # Sandbox guard: AgentOps v2 runs on the same machine and must never be a target.
    if "agentops" in realm_url.lower():
        print(f"refusing to run against an agentops (v2) realm: {realm_url}", file=sys.stderr)
        return 2

    print(f"realm {realm_url} — {'APPLY' if args.apply else 'dry-run'}")
    rep = backfill_chain_groups(get_keycloak_admin_client(), apply=args.apply, log=print)
    print(f"fixed={len(rep.fixed)} ok={len(rep.ok)} skipped(no chain)={len(rep.skipped)} "
          f"failed={len(rep.failed)}")
    return 1 if rep.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
