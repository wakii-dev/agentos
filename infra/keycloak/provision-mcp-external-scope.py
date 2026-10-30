#!/usr/bin/env python3
"""provision-mcp-external-scope.py — the external MCP gateway's audience, on any realm.

Spec mcp-external-gateway R-4 / T-10; TD-2083 (was kind-only). The external gateway (ns
``agentos-external``) runs ``jwtAuth: strict`` with audience ``agentos-mcp-external-gateway``
— never ``agentos-api``. The worker reaches it with the tenant's runtime service identity
(``agentos-runtime-<chain>``) minted with ``scope=agentos-mcp-external-gateway``
(``services/runtime/tools/mcp_external_identity.py``; no other client mints that token).
Desired state:

1. client scope ``agentos-mcp-external-gateway`` (openid-connect, in token scope, not on the
   consent screen) with ONE ``oidc-audience-mapper`` adding that audience to the ACCESS
   token (+ introspection), never the ID token;
2. that scope as an OPTIONAL client scope of every runtime client — a DEFAULT runtime token
   (internal gateway, agentos-api) never carries the external audience. A scope found among
   a client's DEFAULT scopes is a FAIL to fix by hand: like ``provision_ain_realm.py`` this
   provisioner never removes anything;
3. verify with Keycloak's own example-token evaluation of each runtime client's service
   account: the audience is present WITH the scope and absent WITHOUT it (fail-loud).

The reconcile itself is ``_optional_scope.py`` (shared with ``provision-kb-replay-scope.py``);
this file only declares the scope + mapper.

Why not in ``agentos-realm.template.json``: a realm import that lists ``clientScopes``
replaces Keycloak's built-in scopes (``roles`` ⇒ no ``realm_access.roles`` ⇒ every RBAC rule
breaks), so this idempotent Admin-REST upsert is the ONE source.

Two targets, one reconcile (the ``provision_ain_realm.KC`` reporter: ``+ create`` /
``~ update`` / ``= ok``, GET/POST/PUT only):

* **remote realm** (``--url`` / ``KC_URL``; ain-dev, ain-prod): master-admin credentials from
  env ``KC_ADMIN_USER``/``KC_ADMIN_PASS`` or stdin ``user\\npass`` — never on the CLI, never
  printed. Realm defaults to ain-dev; any other realm also needs ``--allow-realm <same>``.
* **in-cluster Keycloak** (no URL): port-forward into the allowlisted sandbox context and the
  cluster's admin Secret; refuses anything but the v3 sandbox (``eks-agentos-dev``, which runs
  no Keycloak today — use the remote mode with the CI realm there).

    KC_URL=https://<keycloak> python3 provision-mcp-external-scope.py --plan  < creds
    KC_URL=https://<keycloak> python3 provision-mcp-external-scope.py --apply < creds
    python3 provision-mcp-external-scope.py --apply              # in-cluster, realm agentos

``--apply`` writes, re-plans (must be all ``= ok``) and verifies the audience. Exit 1 on any
failure.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # sibling modules

import _optional_scope as optional  # noqa: E402
import provision_ain_realm as ain  # noqa: E402,F401 - re-exported for the ops tests

SCOPE = "agentos-mcp-external-gateway"
AUDIENCE = "agentos-mcp-external-gateway"
MAPPER = "agentos-mcp-external-gateway-audience"
RUNTIME_CLIENTS = optional.RUNTIME_CLIENTS


def desired_mapper() -> dict:
    return {"name": MAPPER, "protocol": "openid-connect",
            "protocolMapper": "oidc-audience-mapper",
            "config": {"included.client.audience": AUDIENCE, "access.token.claim": "true",
                       "id.token.claim": "false", "introspection.token.claim": "true"}}


SPEC = optional.OptionalScope(
    name=SCOPE,
    description="Audience of the external MCP gateway (spec mcp-external-gateway R-4). "
                "OPTIONAL scope of the runtime clients only.",
    mappers=(desired_mapper(),),
    present=lambda token: AUDIENCE in optional.token_audiences(token),
    evidence="audience %s" % AUDIENCE,
    observed=lambda token: sorted(optional.token_audiences(token)),
)


def desired_scope() -> dict:
    return SPEC.desired_scope()


def main(argv=None) -> int:
    return optional.main(SPEC, __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
