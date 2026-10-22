#!/usr/bin/env python3
"""provision-idp-sim.py — a SIMULATED company IdP on the LOCAL kind Keycloak (dev infra).

Spec ``docs/specs/v3-sso-login.html`` T-7 (kind part). On CI the realm ``ain-dev`` brokers
the company SSO through two OIDC identity providers, ``frt-identity`` (FPTShop) and
``frt-identity-lc`` (Long Châu), that IT configured by hand (v2
``frt-aix-bo/infra/keycloak/README.md`` "Đăng nhập SSO qua FRT Identity" §1–§4). A laptop
has no FRT Identity, so this script stands one in, inside the SAME local Keycloak:

* realm ``idp-sim`` (the "company IdP") with a confidential client ``agentos-broker``, a
  ``tenantid`` claim mapper, and four test users — one per tenant, one with NO
  ``tenantid`` (the "Tài khoản chưa được gán đơn vị" path), and ``sim.newhire``: a tenant
  (fptshop) and nothing else, which ``--apply`` keeps BRAND-NEW on the v3 side (below);
* in the v3 realm ``agentos``: the two OIDC identity providers under the CI aliases, each
  with the IT mappers ``tenantid`` → ``/chains/<tenant>`` (Advanced Claim to Group, sync
  FORCE) and a username mapper, Store tokens ON, trust email ON, and the first-broker-login
  flow ``first broker login auto-link`` (Create User If Unique | Automatically set existing
  user — no Review Profile), exactly the shape of v2 README §3;
* client ``agentos-web`` (the BFF's PKCE client locally): the ``post.logout.redirect.uris``
  attribute + the ``identity_provider`` session-note mapper, copied from
  ``agentos-realm.template.json`` (the source of truth for a fresh import) onto the LIVE
  realm, so SSO logout and ``/auth/me.identity_provider`` work without a re-import.

Endpoints: the BROWSER reaches Keycloak at the realm ``frontendUrl``
(``https://agentos.localhost:8443/auth``); Keycloak calls ITSELF for the token/userinfo/
JWKS legs on ``http://localhost:8080`` (its own pod). ``idp-sim`` gets the same
``frontendUrl`` so its ``iss`` is stable whichever leg minted the token.

HARD GUARDS (v2 is LIVE on this machine, and ``ci-keycloak`` must never be touched): the
guard / port-forward / admin-token code of ``provision-rai-cowork.py`` (one copy) — context
exactly ``kind-agentos`` on cluster ``kind-agentos``, nothing named ``agentops``, the URL is
our own port-forward or an in-sandbox host — PLUS the ``agentos`` realm's ``frontendUrl``
must be a local dev host (``agentos.localhost`` / ``agentos.test``), else refuse.
Idempotent; the broker client secret is read from Keycloak and never printed.

FRESH USERS (spec v3-identity-access-layer R-6a): a user in ``FRESH_USERS`` must reach the
v3 realm through first-broker-login on EVERY lane run — the path a real new hire takes
(no seeded twin to auto-link onto, no role). So ``--apply`` removes the v3 realm's
brokered copy of it (only when that copy is linked to one of OUR sim aliases, i.e. it was
minted by this lane), then verifies that no v3 user carries its username or e-mail — else
``idp-auto-link`` would attach it to an existing account. Its roles come only from the
platform baseline (``tenant.member`` derived from the ``/chains/<tenant>`` group).

USAGE  python3 infra/keycloak/provision-idp-sim.py [--dry-run | --apply]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys
import urllib.parse

_HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
_kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_kc)  # reuse the guard, port-forward and admin-token code (one copy)

V3_REALM = "agentos"
SIM_REALM = "idp-sim"
BROKER_CLIENT = "agentos-broker"
WEB_CLIENT = "agentos-web"
#: CI aliases (spec R-2) → display name in the Keycloak chooser (the Portal label is the
#: platform allow-list, R-8 — set through the admin API, not here).
IDP_ALIASES = {"frt-identity": "FRT ID - FPTShop", "frt-identity-lc": "FRT ID - Long Châu"}
#: Synthetic FRT-Identity-style tenant ids → the v3 tenant group (``/chains/<tenant>``).
SIM_TENANT_IDS = {
    "fptshop": "51a0c0de-0000-4000-8000-00000000f501",
    "long_chau": "51a0c0de-0000-4000-8000-00000000c501",
}
#: (username, tenant or None). LOCAL dev credential below, same as seed-local-users.py.
SIM_USERS = (("sim.fptshop", "fptshop"), ("sim.longchau", "long_chau"), ("sim.nounit", None),
             ("sim.newhire", "fptshop"))
#: Users that must land as a NEW v3 user on every run (see FRESH USERS above).
FRESH_USERS = ("sim.newhire",)
SIM_PASSWORD = "demo"
AUTO_LINK_FLOW = "first broker login auto-link"
AUTO_LINK_STEPS = ("idp-create-user-if-unique", "idp-auto-link")
IN_POD_BASE = "http://localhost:8080"   # Keycloak → itself (its own container port)
LOCAL_PUBLIC_HOSTS = ("agentos.localhost", "agentos.test")
WEB_ORIGIN_DEFAULT = "https://agentos.test:8443"
TEMPLATE = _HERE / "agentos-realm.template.json"


def log(msg: str) -> None:
    print("[provision-idp-sim] " + msg)


def fail(msg: str) -> "None":
    print("[provision-idp-sim] ✗ " + msg, file=sys.stderr)
    raise SystemExit(1)


# ── guards + coordinates ─────────────────────────────────────────────────────
def public_base(kc, realm: str) -> str:
    """The realm's browser-facing base — and the last guard: it must be a LOCAL dev host."""
    front = ((kc.get("/admin/realms/%s" % realm) or {}).get("attributes") or {}).get("frontendUrl")
    if not front:
        fail("realm %r has no frontendUrl — run infra/helm/bootstrap/install-all.sh" % realm)
    host = (urllib.parse.urlsplit(front).hostname or "").lower()
    if host not in LOCAL_PUBLIC_HOSTS or _kc.BANNED_TOKEN in front:
        fail("refusing: realm %r frontendUrl host %r is not a local dev host %s"
             % (realm, host, LOCAL_PUBLIC_HOSTS))
    return front.rstrip("/")


def _one(items, key, value):
    return next((i for i in items or [] if i.get(key) == value), None)


# ── realm idp-sim (the "company IdP") ────────────────────────────────────────
def ensure_sim_realm(kc, public: str, apply: bool) -> None:
    realms = kc.get("/admin/realms") or []
    want = {"frontendUrl": public + "/"}
    if _one(realms, "realm", SIM_REALM) is None:
        log("  %s realm %s" % ("add   " if apply else "dry/add", SIM_REALM))
        if apply:
            kc.req("POST", "/admin/realms", {"realm": SIM_REALM, "enabled": True,
                                             "sslRequired": "external", "attributes": want})
    else:
        rep = kc.get("/admin/realms/%s" % SIM_REALM)
        if (rep.get("attributes") or {}).get("frontendUrl") != want["frontendUrl"]:
            log("  %s realm %s frontendUrl" % ("set   " if apply else "dry/set", SIM_REALM))
            if apply:
                kc.req("PUT", "/admin/realms/%s" % SIM_REALM,
                       {"attributes": dict(rep.get("attributes") or {}, **want)})
        else:
            log("  keep   realm %s" % SIM_REALM)
    if not apply:
        return
    # `tenantid` is an unmanaged attribute: ADMIN_EDIT keeps it (admin REST writes,
    # end users cannot) — same policy as the v3 realm (TD-0628).
    path = "/admin/realms/%s/users/profile" % SIM_REALM
    profile = kc.get(path) or {}
    if profile.get("unmanagedAttributePolicy") != "ADMIN_EDIT":
        profile["unmanagedAttributePolicy"] = "ADMIN_EDIT"
        kc.req("PUT", path, profile)
        log("  set    %s user-profile unmanagedAttributePolicy=ADMIN_EDIT" % SIM_REALM)


def desired_broker_client(public: str) -> dict:
    endpoint = public + "/realms/%s/broker/%%s/endpoint" % V3_REALM
    return {
        "clientId": BROKER_CLIENT, "enabled": True, "publicClient": False,
        "standardFlowEnabled": True, "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False, "clientAuthenticatorType": "client-secret",
        "redirectUris": sorted(endpoint % a for a in IDP_ALIASES),
        "attributes": {
            "pkce.code.challenge.method": "S256",
            "post.logout.redirect.uris": "##".join(
                sorted(endpoint % a + "/logout_response" for a in IDP_ALIASES)),
        },
        "protocolMappers": [{
            "name": "tenantid", "protocol": "openid-connect",
            "protocolMapper": "oidc-usermodel-attribute-mapper",
            "config": {"user.attribute": "tenantid", "claim.name": "tenantid",
                       "jsonType.label": "String", "access.token.claim": "true",
                       "id.token.claim": "true", "userinfo.token.claim": "true"},
        }],
    }


def ensure_broker_client(kc, public: str, apply: bool) -> str:
    """Returns the client secret (never printed); ``""`` on a dry run before create."""
    base = "/admin/realms/%s/clients" % SIM_REALM
    want = desired_broker_client(public)
    have = _one(kc.get(base + "?clientId=" + BROKER_CLIENT), "clientId", BROKER_CLIENT)
    if have is None:
        log("  %s client %s/%s" % ("add   " if apply else "dry/add", SIM_REALM, BROKER_CLIENT))
        if not apply:
            return ""
        kc.req("POST", base, want)
        have = _one(kc.get(base + "?clientId=" + BROKER_CLIENT), "clientId", BROKER_CLIENT)
    else:
        drift = [k for k in ("redirectUris", "standardFlowEnabled", "publicClient")
                 if have.get(k) != want[k]]
        drift += ["attributes.%s" % k for k, v in want["attributes"].items()
                  if (have.get("attributes") or {}).get(k) != v]
        if not _one(have.get("protocolMappers"), "name", "tenantid"):
            drift.append("mapper tenantid")
        if drift:
            log("  %s client %s (%s)" % ("update" if apply else "dry/upd", BROKER_CLIENT,
                                         ", ".join(drift)))
            if apply:
                merged = dict(have, **{k: v for k, v in want.items() if k != "protocolMappers"})
                merged["attributes"] = dict(have.get("attributes") or {}, **want["attributes"])
                kc.req("PUT", "%s/%s" % (base, have["id"]), merged)
                if not _one(have.get("protocolMappers"), "name", "tenantid"):
                    kc.req("POST", "%s/%s/protocol-mappers/models" % (base, have["id"]),
                           want["protocolMappers"][0])
        else:
            log("  keep   client %s" % BROKER_CLIENT)
    if have is None:
        return ""
    secret = (kc.get("%s/%s/client-secret" % (base, have["id"])) or {}).get("value") or ""
    if apply and not secret:
        fail("client %s/%s has no secret" % (SIM_REALM, BROKER_CLIENT))
    return secret


def sim_email(username: str) -> str:
    return username + "@idp-sim.test"


def ensure_sim_users(kc, apply: bool) -> None:
    base = "/admin/realms/%s/users" % SIM_REALM
    for username, tenant in SIM_USERS:
        attrs = {"tenantid": [SIM_TENANT_IDS[tenant]]} if tenant else {}
        user = _one(kc.get(base + "?exact=true&username=" + username), "username", username)
        want = {"username": username, "enabled": True, "emailVerified": True,
                "email": sim_email(username), "firstName": "Sim",
                "lastName": username.split(".", 1)[1], "attributes": attrs}
        if user is None:
            log("  %s user %s (tenantid=%s)" % ("add   " if apply else "dry/add", username,
                                                 attrs.get("tenantid", ["-"])[0]))
            if not apply:
                continue
            kc.req("POST", base, want)
            user = _one(kc.get(base + "?exact=true&username=" + username), "username", username)
        elif apply:
            kc.req("PUT", "%s/%s" % (base, user["id"]), dict(user, **want))
            log("  sync   user %s (tenantid=%s)" % (username, attrs.get("tenantid", ["-"])[0]))
        if apply:
            kc.req("PUT", "%s/%s/reset-password" % (base, user["id"]),
                   {"type": "password", "value": SIM_PASSWORD, "temporary": False})


# ── realm agentos (the v3 realm, broker side) ────────────────────────────────
def ensure_auto_link_flow(kc, apply: bool) -> None:
    flows = "/admin/realms/%s/authentication/flows" % V3_REALM
    if _one(kc.get(flows), "alias", AUTO_LINK_FLOW) is None:
        log("  %s flow %r" % ("add   " if apply else "dry/add", AUTO_LINK_FLOW))
        if not apply:
            return
        kc.req("POST", flows, {"alias": AUTO_LINK_FLOW, "providerId": "basic-flow",
                               "topLevel": True, "builtIn": False,
                               "description": "v2 README §3: create if unique, else auto-link"})
    path = "%s/%s/executions" % (flows, urllib.parse.quote(AUTO_LINK_FLOW))
    for step in AUTO_LINK_STEPS:
        if not _one(kc.get(path), "providerId", step) and apply:
            kc.req("POST", path + "/execution", {"provider": step})
    for execution in kc.get(path) or []:
        if execution.get("providerId") in AUTO_LINK_STEPS and execution.get("requirement") != "ALTERNATIVE":
            if apply:
                kc.req("PUT", path, dict(execution, requirement="ALTERNATIVE"))
            log("  %s %s ALTERNATIVE" % ("set   " if apply else "dry/set", execution["providerId"]))


def desired_idp(alias: str, public: str, secret: str) -> dict:
    oidc = "/realms/%s/protocol/openid-connect" % SIM_REALM
    return {
        "alias": alias, "displayName": IDP_ALIASES[alias], "providerId": "oidc",
        "enabled": True, "trustEmail": True, "storeToken": True, "addReadTokenRoleOnCreate": False,
        "firstBrokerLoginFlowAlias": AUTO_LINK_FLOW,
        "config": {
            "clientId": BROKER_CLIENT, "clientSecret": secret,
            "clientAuthMethod": "client_secret_post",
            "issuer": public + "/realms/" + SIM_REALM,
            "authorizationUrl": public + oidc + "/auth",
            "logoutUrl": public + oidc + "/logout",
            "tokenUrl": IN_POD_BASE + oidc + "/token",
            "userInfoUrl": IN_POD_BASE + oidc + "/userinfo",
            "jwksUrl": IN_POD_BASE + oidc + "/certs",
            "useJwksUrl": "true", "validateSignature": "true",
            "pkceEnabled": "true", "pkceMethod": "S256",
            "defaultScope": "openid profile email", "syncMode": "IMPORT",
            "backchannelSupported": "false", "sendIdTokenOnLogout": "true",
            "sendClientIdOnLogout": "true",
        },
    }


def desired_idp_mappers(alias: str) -> list:
    out = [{"name": "username", "identityProviderAlias": alias,
            "identityProviderMapper": "oidc-username-idp-mapper",
            "config": {"template": "${CLAIM.preferred_username}", "syncMode": "IMPORT"}}]
    for tenant, tenant_id in sorted(SIM_TENANT_IDS.items()):
        out.append({
            "name": "chain-" + tenant.replace("_", "-"), "identityProviderAlias": alias,
            "identityProviderMapper": "oidc-advanced-group-idp-mapper",
            "config": {"claims": json.dumps([{"key": "tenantid", "value": tenant_id}]),
                       "are.claim.values.regex": "false",
                       "group": "/chains/" + tenant, "syncMode": "FORCE"}})
    return out


def ensure_idps(kc, public: str, secret: str, apply: bool) -> None:
    base = "/admin/realms/%s/identity-provider/instances" % V3_REALM
    for alias in sorted(IDP_ALIASES):
        want = desired_idp(alias, public, secret)
        have = _one(kc.get(base), "alias", alias)
        if have is None:
            log("  %s idp %s" % ("add   " if apply else "dry/add", alias))
            if apply:
                kc.req("POST", base, want)
        elif apply:     # always PUT: the secret is masked on read, so drift is unknowable
            kc.req("PUT", "%s/%s" % (base, alias), dict(have, **want))
            log("  sync   idp %s" % alias)
        else:
            log("  dry/sync idp %s" % alias)
        if not apply:
            continue
        mappers = kc.get("%s/%s/mappers" % (base, alias)) or []
        for mapper in desired_idp_mappers(alias):
            current = _one(mappers, "name", mapper["name"])
            if current is None:
                kc.req("POST", "%s/%s/mappers" % (base, alias), mapper)
                log("  add    idp mapper %s/%s" % (alias, mapper["name"]))
            elif current.get("config") != mapper["config"]:
                kc.req("PUT", "%s/%s/mappers/%s" % (base, alias, current["id"]),
                       dict(current, **mapper))
                log("  update idp mapper %s/%s" % (alias, mapper["name"]))


def ensure_web_client(kc, apply: bool) -> None:
    """Template → live for the two SSO bits of ``agentos-web`` (logout target + IdP note)."""
    template = json.loads(TEMPLATE.read_text())
    tpl = _one(template["clients"], "clientId", WEB_CLIENT)
    mapper = _one(tpl["protocolMappers"], "name", "identity-provider")
    base = "/admin/realms/%s/clients" % V3_REALM
    live = _one(kc.get(base + "?clientId=" + WEB_CLIENT), "clientId", WEB_CLIENT)
    if live is None or mapper is None:
        fail("client %s (live) or its template identity-provider mapper is missing" % WEB_CLIENT)
    origin = next((u[:-2] for u in live.get("redirectUris") or [] if u.endswith("/*")),
                  WEB_ORIGIN_DEFAULT)
    logout = tpl["attributes"]["post.logout.redirect.uris"].replace("${WEB_ORIGIN}", origin)
    if (live.get("attributes") or {}).get("post.logout.redirect.uris") != logout:
        log("  %s %s post.logout.redirect.uris=%s" % ("set   " if apply else "dry/set",
                                                      WEB_CLIENT, logout))
        if apply:
            kc.req("PUT", "%s/%s" % (base, live["id"]),
                   dict(live, attributes=dict(live.get("attributes") or {},
                                              **{"post.logout.redirect.uris": logout})))
    if not _one(live.get("protocolMappers"), "name", mapper["name"]):
        log("  %s %s mapper %s" % ("add   " if apply else "dry/add", WEB_CLIENT, mapper["name"]))
        if apply:
            kc.req("POST", "%s/%s/protocol-mappers/models" % (base, live["id"]), mapper)


def _v3_twins(kc, username: str) -> list:
    """v3 users that first-broker-login could match for ``username`` (username or e-mail)."""
    base = "/admin/realms/%s/users?exact=true&" % V3_REALM
    found = {}
    for query in ("username=" + username, "email=" + urllib.parse.quote(sim_email(username))):
        for user in kc.get(base + query) or []:
            found[user["id"]] = user
    return list(found.values())


def reset_fresh_users(kc, apply: bool) -> None:
    """Drop the v3 realm's BROKERED copy of each fresh user so the next SSO creates it anew."""
    for username in FRESH_USERS:
        for user in _v3_twins(kc, username):
            links = kc.get("/admin/realms/%s/users/%s/federated-identity" % (V3_REALM, user["id"]))
            aliases = {link.get("identityProvider") for link in links or []}
            if user.get("username") != username or not aliases or not aliases <= set(IDP_ALIASES):
                fail("refusing: v3 user %r (id %s) matches fresh sim user %r but is not this "
                     "lane's brokered copy (links %s) — first-broker-login would auto-link onto it"
                     % (user.get("username"), user["id"], username, sorted(aliases)))
            log("  %s v3 user %s (brokered copy via %s — fresh on next SSO)"
                % ("reset " if apply else "dry/rst", username, ",".join(sorted(aliases))))
            if apply:
                kc.req("DELETE", "/admin/realms/%s/users/%s" % (V3_REALM, user["id"]))


def verify(kc) -> None:
    problems = []
    for tenant in SIM_TENANT_IDS:   # 404 ⇒ KC.req fails loud (run seed-local-users.py)
        group = kc.get("/admin/realms/%s/group-by-path/chains/%s" % (V3_REALM, tenant)) or {}
        if group.get("path") != "/chains/" + tenant:
            problems.append("group /chains/%s missing in %s (run seed-local-users.py)" % (tenant, V3_REALM))
    base = "/admin/realms/%s/identity-provider/instances" % V3_REALM
    for alias in IDP_ALIASES:
        idp = _one(kc.get(base), "alias", alias)
        if not idp or not idp.get("enabled") or idp.get("firstBrokerLoginFlowAlias") != AUTO_LINK_FLOW:
            problems.append("idp %s missing/disabled/wrong first-broker-login flow" % alias)
            continue
        names = {m.get("name") for m in kc.get("%s/%s/mappers" % (base, alias)) or []}
        missing = {m["name"] for m in desired_idp_mappers(alias)} - names
        if missing:
            problems.append("idp %s mappers missing: %s" % (alias, sorted(missing)))
    users = {u.get("username") for u in kc.get("/admin/realms/%s/users?max=100" % SIM_REALM) or []}
    if not {u for u, _ in SIM_USERS} <= users:
        problems.append("sim users missing in %s" % SIM_REALM)
    for username in FRESH_USERS:
        if _v3_twins(kc, username):
            problems.append("fresh user %s still has a v3 twin in %s" % (username, V3_REALM))
    if problems:
        fail("verify FAILED:\n  - " + "\n  - ".join(problems))
    log("verify OK — %d idp(s), %d sim user(s), flow %r" % (len(IDP_ALIASES), len(SIM_USERS),
                                                            AUTO_LINK_FLOW))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--context", default=_kc.KUBE_CONTEXT)
    ap.add_argument("--namespace", default=_kc.INFRA_NS)
    ap.add_argument("--url", default="", help="in-sandbox Keycloak URL; omit = own port-forward")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.dry_run == args.apply:
        fail("use exactly one of --dry-run / --apply")
    for realm in (V3_REALM, SIM_REALM):
        _kc.assert_target_sandbox(args.context, args.namespace, realm)
    forward = None
    try:
        if args.url:
            _kc.assert_url_in_sandbox(args.url)
            base = args.url
        else:
            forward = _kc.PortForward(args.context, args.namespace, 0)
            forward.__enter__()
            forward.wait_ready(V3_REALM)
            base = forward.base
        kc = _kc.KC(base, _kc.admin_token(base, args.context, args.namespace))
        public = public_base(kc, V3_REALM)
        log("public Keycloak base %s (local) · broker legs via %s" % (public, IN_POD_BASE))
        ensure_sim_realm(kc, public, args.apply)
        secret = ensure_broker_client(kc, public, args.apply) if args.apply or \
            _one(kc.get("/admin/realms") or [], "realm", SIM_REALM) else ""
        if args.apply:
            ensure_sim_users(kc, args.apply)
        reset_fresh_users(kc, args.apply)
        ensure_auto_link_flow(kc, args.apply)
        ensure_idps(kc, public, secret, args.apply)
        ensure_web_client(kc, args.apply)
        if not args.apply:
            log("DRY-RUN — nothing written.")
            return
        verify(kc)
        log("DONE — re-run updates, never duplicates.")
    finally:
        if forward is not None:
            forward.__exit__()


if __name__ == "__main__":
    main()
