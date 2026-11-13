#!/usr/bin/env python3
"""provision-admin-client.py — make `GET /admin/users` work on the kind realm `agentos`.

Realm import cannot do two things the API's Keycloak admin client needs, so on a fresh
cluster `/admin/users` answered 503 (spec v3-v2-parity P-7, measured):

1. client `agentos-admin` has no secret in the template ⇒ Keycloak generated a random
   one ⇒ the API's client-credentials grant got `401 unauthorized_client`;
2. its service account had no `realm-management` roles ⇒ even a valid token got 403.

This script aligns the client secret with the value the API ALREADY reads (Secret
`agentos-api-secret`, key `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET`, ns `agentos`) and grants
the four roles — the same two operations as provision-keycloak.sh::set_admin_secret +
grant_admin_realm_management_roles. Idempotent; secrets are never printed.

    python3 infra/keycloak/provision-admin-client.py --apply
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
import pathlib
import subprocess

_HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
_kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_kc)  # reuse the guard, port-forward and admin-token code (one copy)

CLIENT = "agentos-admin"
ROLES = ("view-users", "manage-users", "query-users", "view-realm")
APP_NS, SECRET_NAME, SECRET_KEY = "agentos", "agentos-api-secret", "AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET"


def _api_secret(context: str) -> str:
    out = subprocess.run(["kubectl", "--context", context, "get", "secret", "-n", APP_NS, SECRET_NAME,
                          "-o", "jsonpath={.data.%s}" % SECRET_KEY], capture_output=True, text=True, check=False)
    if out.returncode != 0 or not out.stdout.strip():
        _kc.fail("Secret %s/%s has no %s — the API cannot authenticate either" % (APP_NS, SECRET_NAME, SECRET_KEY))
    return base64.b64decode(out.stdout.strip()).decode()


def _uuid(kc, realm: str, client_id: str) -> str:
    hits = kc.get("/admin/realms/%s/clients?clientId=%s" % (realm, client_id)) or []
    if not hits:
        _kc.fail("client %r not found in realm %r" % (client_id, realm))
    return hits[0]["id"]


def provision(kc, realm: str, secret: str, apply: bool) -> None:
    admin = _uuid(kc, realm, CLIENT)
    current = kc.get("/admin/realms/%s/clients/%s/client-secret" % (realm, admin)).get("value")
    if current != secret:
        _kc.log("  %s client secret → align with the API Secret" % ("set" if apply else "dry/set"))
        if apply:
            kc.req("PUT", "/admin/realms/%s/clients/%s" % (realm, admin),
                   dict(kc.get("/admin/realms/%s/clients/%s" % (realm, admin)), secret=secret))
    else:
        _kc.log("  keep client secret (already matches the API Secret)")
    sa = kc.get("/admin/realms/%s/clients/%s/service-account-user" % (realm, admin))["id"]
    rm = _uuid(kc, realm, "realm-management")
    have = {r["name"] for r in kc.get("/admin/realms/%s/users/%s/role-mappings/clients/%s" % (realm, sa, rm)) or []}
    missing = [r for r in ROLES if r not in have]
    if missing:
        _kc.log("  %s realm-management roles: %s" % ("grant" if apply else "dry/grant", ", ".join(missing)))
        if apply:
            reps = [kc.get("/admin/realms/%s/clients/%s/roles/%s" % (realm, rm, r)) for r in missing]
            kc.req("POST", "/admin/realms/%s/users/%s/role-mappings/clients/%s" % (realm, sa, rm), reps)
    else:
        _kc.log("  keep roles (all %d present)" % len(ROLES))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--realm", default=_kc.DEFAULT_REALM)
    ap.add_argument("--context", default=_kc.KUBE_CONTEXT)
    ap.add_argument("--namespace", default=_kc.INFRA_NS)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    _kc.assert_target_sandbox(args.context, args.namespace, args.realm)
    secret = _api_secret(args.context)
    forward = _kc.PortForward(args.context, args.namespace, 0)
    try:
        forward.__enter__()
        forward.wait_ready(args.realm)
        kc = _kc.KC(forward.base, _kc.admin_token(forward.base, args.context, args.namespace))
        provision(kc, args.realm, secret, args.apply)
        _kc.log("DONE" if args.apply else "DRY-RUN — nothing written.")
    finally:
        forward.__exit__()


if __name__ == "__main__":
    main()
