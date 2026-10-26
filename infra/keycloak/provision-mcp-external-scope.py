#!/usr/bin/env python3
"""provision-mcp-external-scope.py — the external MCP gateway's audience on the kind realm.

Spec mcp-external-gateway R-4 / T-10. The external gateway (ns ``agentos-external``) runs
``jwtAuth: strict`` with audience ``agentos-mcp-external-gateway`` — never ``agentos-api``.
The worker reaches it with the tenant's runtime service identity
(``agentos-runtime-<chain>``) minted with ``scope=agentos-mcp-external-gateway``
(``services/runtime/tools/mcp_external_identity.py``). This script makes that work:

1. client scope ``agentos-mcp-external-gateway`` (openid-connect) with ONE
   ``oidc-audience-mapper`` adding that audience to the ACCESS token only;
2. that scope as an OPTIONAL client scope of every runtime client — so a DEFAULT runtime
   token (internal gateway, agentos-api) never carries the external audience and cannot
   be replayed at the external zone;
3. verify, with Keycloak's own example-token evaluation of the service-account user: the
   audience is present WITH the scope and absent WITHOUT it (fail-loud).

Why not in ``agentos-realm.template.json``: a realm import that lists ``clientScopes``
replaces Keycloak's built-in scopes (``roles`` ⇒ no ``realm_access.roles`` ⇒ every RBAC
rule breaks). The template ships none, so this idempotent upsert is the ONE source and
``install-all.sh`` runs it on every bootstrap (the realm import runs on first boot only).
Production: the same three Admin REST calls for the company realm (DevOps request in the
T-10 handoff). kind-agentos only; refuses anything named ``agentops``. No secret printed.

    python3 infra/keycloak/provision-mcp-external-scope.py --apply
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import urllib.parse

_HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
_kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_kc)  # reuse the guard, port-forward and admin-token code (one copy)

SCOPE = "agentos-mcp-external-gateway"
AUDIENCE = "agentos-mcp-external-gateway"
MAPPER = "agentos-mcp-external-gateway-audience"
RUNTIME_CLIENTS = ("agentos-runtime-fptshop", "agentos-runtime-long_chau")


def desired_scope() -> dict:
    return {"name": SCOPE, "protocol": "openid-connect",
            "description": "Audience of the external MCP gateway (spec mcp-external-gateway "
                           "R-4). OPTIONAL scope of the runtime clients only.",
            "attributes": {"include.in.token.scope": "true",
                           "display.on.consent.screen": "false"}}


def desired_mapper() -> dict:
    return {"name": MAPPER, "protocol": "openid-connect",
            "protocolMapper": "oidc-audience-mapper",
            "config": {"included.client.audience": AUDIENCE, "access.token.claim": "true",
                       "id.token.claim": "false", "introspection.token.claim": "true"}}


def _client(kc, realm: str, client_id: str) -> dict:
    hits = kc.get("/admin/realms/%s/clients?clientId=%s"
                  % (realm, urllib.parse.quote(client_id))) or []
    if not hits:
        _kc.fail("client %r not found in realm %r" % (client_id, realm))
    return hits[0]


def upsert_scope(kc, realm: str, apply: bool) -> str | None:
    """The scope id (``None`` in a dry run that would create it)."""
    scopes = {s["name"]: s for s in kc.get("/admin/realms/%s/client-scopes" % realm) or []}
    scope = scopes.get(SCOPE)
    if scope is None:
        _kc.log("  %s client scope %s" % ("create" if apply else "dry/create", SCOPE))
        if not apply:
            return None
        kc.req("POST", "/admin/realms/%s/client-scopes" % realm, desired_scope())
        scopes = {s["name"]: s for s in kc.get("/admin/realms/%s/client-scopes" % realm)}
        scope = scopes[SCOPE]
    else:
        _kc.log("  keep client scope %s" % SCOPE)
    sid = scope["id"]
    have = {m["name"]: m for m in kc.get("/admin/realms/%s/client-scopes/%s/protocol-mappers/"
                                        "models" % (realm, sid)) or []}
    want = desired_mapper()
    cur = have.get(MAPPER)
    if cur is None:
        _kc.log("  %s audience mapper" % ("add" if apply else "dry/add"))
        if apply:
            kc.req("POST", "/admin/realms/%s/client-scopes/%s/protocol-mappers/models"
                   % (realm, sid), want)
    elif {k: cur.get("config", {}).get(k) for k in want["config"]} != want["config"]:
        _kc.log("  %s audience mapper config" % ("update" if apply else "dry/update"))
        if apply:
            kc.req("PUT", "/admin/realms/%s/client-scopes/%s/protocol-mappers/models/%s"
                   % (realm, sid, cur["id"]), dict(cur, config=want["config"]))
    else:
        _kc.log("  keep audience mapper")
    return sid


def attach_optional(kc, realm: str, sid: str | None, apply: bool) -> None:
    for client_id in RUNTIME_CLIENTS:
        uuid = _client(kc, realm, client_id)["id"]
        default = {s["name"] for s in kc.get("/admin/realms/%s/clients/%s/default-client-scopes"
                                             % (realm, uuid)) or []}
        if SCOPE in default:  # a DEFAULT scope would put the audience on every token
            _kc.log("  %s %s: remove from DEFAULT scopes" % ("fix" if apply else "dry/fix",
                                                            client_id))
            if apply:
                kc.req("DELETE", "/admin/realms/%s/clients/%s/default-client-scopes/%s"
                       % (realm, uuid, sid))
        optional = {s["name"] for s in kc.get("/admin/realms/%s/clients/%s/optional-client-"
                                              "scopes" % (realm, uuid)) or []}
        if SCOPE in optional:
            _kc.log("  keep %s optional scope" % client_id)
            continue
        _kc.log("  %s %s optional scope" % ("attach" if apply else "dry/attach", client_id))
        if apply:
            kc.req("PUT", "/admin/realms/%s/clients/%s/optional-client-scopes/%s"
                   % (realm, uuid, sid))


def _example_aud(kc, realm: str, uuid: str, user_id: str, scope: str) -> set:
    token = kc.get("/admin/realms/%s/clients/%s/evaluate-scopes/generate-example-access-token"
                   "?scope=%s&userId=%s" % (realm, uuid, urllib.parse.quote(scope), user_id))
    aud = token.get("aud") or []
    return {aud} if isinstance(aud, str) else set(aud)


def verify(kc, realm: str) -> None:
    for client_id in RUNTIME_CLIENTS:
        uuid = _client(kc, realm, client_id)["id"]
        user = kc.get("/admin/realms/%s/clients/%s/service-account-user" % (realm, uuid))["id"]
        with_scope = _example_aud(kc, realm, uuid, user, "openid " + SCOPE)
        without = _example_aud(kc, realm, uuid, user, "openid")
        if AUDIENCE not in with_scope:
            _kc.fail("%s: scope %s does not add audience %s (got %s)"
                     % (client_id, SCOPE, AUDIENCE, sorted(with_scope)))
        if AUDIENCE in without:
            _kc.fail("%s: a DEFAULT token carries %s — must be opt-in only"
                     % (client_id, AUDIENCE))
        _kc.log("  verified %s: aud with scope %s, default %s"
                % (client_id, sorted(with_scope), sorted(without)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--realm", default=_kc.DEFAULT_REALM)
    ap.add_argument("--context", default=_kc.KUBE_CONTEXT)
    ap.add_argument("--namespace", default=_kc.INFRA_NS)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    _kc.assert_target_sandbox(args.context, args.namespace, args.realm)
    forward = _kc.PortForward(args.context, args.namespace, 0)
    try:
        forward.__enter__()
        forward.wait_ready(args.realm)
        kc = _kc.KC(forward.base, _kc.admin_token(forward.base, args.context, args.namespace))
        sid = upsert_scope(kc, args.realm, args.apply)
        if not args.apply:
            if sid:
                attach_optional(kc, args.realm, sid, apply=False)
            _kc.log("DRY-RUN — nothing written.")
            return
        attach_optional(kc, args.realm, sid, apply=True)
        verify(kc, args.realm)
        _kc.log("DONE — re-run updates, never duplicates.")
    finally:
        forward.__exit__()


if __name__ == "__main__":
    main()
