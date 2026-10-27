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

Why not in ``agentos-realm.template.json``: a realm import that lists ``clientScopes``
replaces Keycloak's built-in scopes (``roles`` ⇒ no ``realm_access.roles`` ⇒ every RBAC rule
breaks), so this idempotent Admin-REST upsert is the ONE source.

Two targets, one reconcile (the ``provision_ain_realm.KC`` reporter: ``+ create`` /
``~ update`` / ``= ok``, GET/POST/PUT only):

* **remote realm** (``--url`` / ``KC_URL``; ain-dev, ain-prod): master-admin credentials from
  env ``KC_ADMIN_USER``/``KC_ADMIN_PASS`` or stdin ``user\\npass`` — never on the CLI, never
  printed. Realm defaults to ain-dev; any other realm also needs ``--allow-realm <same>``.
* **kind** (no URL): port-forward into ``kind-agentos`` and the cluster's admin Secret, as
  before (``install-all.sh`` step 10f); refuses anything but the v3 sandbox.

    KC_URL=https://<keycloak> python3 provision-mcp-external-scope.py --plan  < creds
    KC_URL=https://<keycloak> python3 provision-mcp-external-scope.py --apply < creds
    python3 provision-mcp-external-scope.py --apply              # kind, realm agentos

``--apply`` writes, re-plans (must be all ``= ok``) and verifies the audience. Exit 1 on any
failure.
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import sys
import urllib.parse

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))  # sibling modules of the ops CLIs

import _ain_realm_desired as desired_state  # noqa: E402
import provision_ain_realm as ain  # noqa: E402

SCOPE = "agentos-mcp-external-gateway"
AUDIENCE = "agentos-mcp-external-gateway"
MAPPER = "agentos-mcp-external-gateway-audience"
RUNTIME_CLIENTS = tuple(f"agentos-runtime-{c}" for c in ain.CHAINS)
KIND_REALM = "agentos"
BANNED = ("agentops", "master")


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


def _find_scope(kc) -> dict | None:
    return next((s for s in (kc.get("/client-scopes") or []) if s.get("name") == SCOPE), None)


def reconcile_scope(kc) -> str | None:
    """The scope + its audience mapper; returns the scope id (``None`` while only planned)."""
    what = "client scope %s" % SCOPE
    scope = _find_scope(kc)
    want = desired_scope()
    if scope is None:
        kc.create("/client-scopes", want, what)
        scope = None if kc.dry else _find_scope(kc)
        if scope is None and not kc.dry:
            kc.fail(what, "not readable after create")
    else:
        attrs = scope.get("attributes") or {}
        drift = sorted(k for k, v in want["attributes"].items() if attrs.get(k) != v)
        if scope.get("protocol") != want["protocol"]:
            drift.insert(0, "protocol")
        if drift:
            kc.update("/client-scopes/%s" % scope["id"],
                      dict(scope, protocol=want["protocol"],
                           attributes={**attrs, **want["attributes"]}),
                      what, ", ".join(drift))
        else:
            kc.report("=", what)
    sid = scope["id"] if scope else None
    desired_state.reconcile_mappers(kc, sid, what, [desired_mapper()], owner="/client-scopes")
    return sid


def reconcile_clients(kc, sid: str | None) -> None:
    """OPTIONAL on every runtime client; DEFAULT is refused (never auto-removed)."""
    for client_id in RUNTIME_CLIENTS:
        what = "optional scope %s on %s" % (SCOPE, client_id)
        client = kc.find_client(client_id)
        if client is None:
            kc.fail(what, "client %s missing — run provision_ain_realm.py first" % client_id)
            continue
        base = "/clients/%s" % client["id"]
        default = {s.get("name") for s in (kc.get(base + "/default-client-scopes") or [])}
        if SCOPE in default:
            kc.fail(what, "attached as DEFAULT — every token would carry the audience; "
                          "detach it from Default by hand (this provisioner never removes)")
            continue
        optional = {s.get("name") for s in (kc.get(base + "/optional-client-scopes") or [])}
        if SCOPE in optional:
            kc.report("=", what)
        elif sid is None:
            kc.report("+", what)              # the scope itself is only planned
        else:
            kc.attach("%s/optional-client-scopes/%s" % (base, sid), what)


def reconcile(kc) -> None:
    reconcile_clients(kc, reconcile_scope(kc))


def _example_aud(kc, uuid: str, user_id: str, scope: str) -> set:
    token = kc.get("/clients/%s/evaluate-scopes/generate-example-access-token?scope=%s"
                   "&userId=%s" % (uuid, urllib.parse.quote(scope), user_id)) or {}
    aud = token.get("aud") or []
    return {aud} if isinstance(aud, str) else set(aud)


def verify_audience(kc) -> None:
    """Keycloak's own example token: audience WITH the scope, absent WITHOUT it."""
    for client_id in RUNTIME_CLIENTS:
        what = "audience %s of %s" % (AUDIENCE, client_id)
        client = kc.find_client(client_id)
        user = client and kc.get("/clients/%s/service-account-user" % client["id"])
        if not (client and user):
            kc.fail(what, "client or its service account missing")
            continue
        with_scope = _example_aud(kc, client["id"], user["id"], "openid " + SCOPE)
        without = _example_aud(kc, client["id"], user["id"], "openid")
        if AUDIENCE not in with_scope:
            kc.fail(what, "not added by scope %s (aud %s)" % (SCOPE, sorted(with_scope)))
        elif AUDIENCE in without:
            kc.fail(what, "a DEFAULT token carries it — must be opt-in only")
        else:
            print("  verified %s: aud with scope %s, default %s"
                  % (client_id, sorted(with_scope), sorted(without)))


def run(kc, apply: bool) -> int:
    """Plan or apply; on apply re-plan (all ``= ok``) + verify. Returns the exit code."""
    print("== %s %s on realm '%s' ==" % ("APPLY" if apply else "PLAN", SCOPE, kc.realm))
    reconcile(kc)
    c = kc.counts
    print("summary: %d create, %d update, %d ok, %d failed"
          % (c["+"], c["~"], c["="], len(kc.failures)))
    if kc.failures:
        return 1
    if not apply:
        if c["+"] + c["~"] == 0:
            verify_audience(kc)               # read-only evidence once nothing is pending
        return 1 if kc.failures else 0
    check = ain.KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=kc.renew)
    reconcile(check)
    pending = check.counts["+"] + check.counts["~"]
    if pending or check.failures:
        print("VERIFY FAIL: %d item(s) still differ after apply; failures=%s"
              % (pending, check.failures))
        return 1
    verify_audience(check)
    if check.failures:
        for line in check.failures:
            print("! FAIL   " + line)
        return 1
    print("verify OK — all %d item(s) = ok" % check.counts["="])
    return 0


def _guard_realm(realm: str, allow: str, remote: bool) -> None:
    if any(b in realm.lower() for b in BANNED):
        sys.exit("refusing realm %r" % realm)
    if remote and realm != ain.DEFAULT_REALM and allow != realm:
        sys.exit("refusing realm %r: only %r by default — pass --allow-realm %s to target it "
                 "explicitly" % (realm, ain.DEFAULT_REALM, realm))


def _kind_module():
    spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # the sandbox guard, port-forward and admin token (one copy)
    return mod


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=ain._env("KC_URL"),
                    help="Keycloak base URL (env KC_URL); omit for the kind sandbox")
    ap.add_argument("--realm", default="", help="default: ain-dev (remote) / agentos (kind)")
    ap.add_argument("--allow-realm", default="",
                    help="required (same value) for a remote realm other than ain-dev")
    ap.add_argument("--context", default="kind-agentos", help="kind only")
    ap.add_argument("--namespace", default="agentos-infra", help="kind only")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--dry-run", dest="plan", action="store_true",
                      help="GET only (the default)")
    mode.add_argument("--apply", action="store_true", help="write, re-plan, verify")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    remote = bool(a.url)
    realm = a.realm or (ain.DEFAULT_REALM if remote else KIND_REALM)
    _guard_realm(realm, a.allow_realm, remote)
    if remote:
        kc = ain.KC(a.url, realm, ain.get_token(a.url), dry=not a.apply,
                    renew=lambda: ain.get_token(a.url))
        return run(kc, a.apply)
    kind = _kind_module()
    kind.assert_target_sandbox(a.context, a.namespace, realm)
    forward = kind.PortForward(a.context, a.namespace, 0)
    try:
        forward.__enter__()
        forward.wait_ready(realm)

        def token() -> str:
            return kind.admin_token(forward.base, a.context, a.namespace)
        kc = ain.KC(forward.base, realm, token(), dry=not a.apply, renew=token)
        return run(kc, a.apply)
    finally:
        forward.__exit__()


if __name__ == "__main__":
    sys.exit(main())
