#!/usr/bin/env python3
"""provision-embed-client.py — the token-exchange client of the KB chat embed (ain-* realm).

Spec ``docs/specs/kb-chat-mobile-embed.md`` §4.3 / §5.3, task T-1 (IaC half). The API swaps a
company-SSO token for a Keycloak token through ONE confidential client (``agentos-embed-<env>``)
by an *external → internal* token exchange. This script reconciles, idempotently and
NON-DESTRUCTIVELY (GET / POST / PUT only, same transport + reporter as
``provision_ain_realm.py``):

1. client ``agentos-embed-<env>``: confidential (client authentication on), standard flow,
   implicit flow, direct access grants and service accounts OFF, full scope allowed;
   mappers = the human login mappers of ``agentos-bff`` (``_ain_realm_desired.human_mappers``:
   ``chain-groups`` tenant, ``identity-provider``, ``agentos-api-audience`` = ``aud`` the API
   verifies, ``departments``) + the BFF default scopes. One difference on this client only:
   ``identity-provider`` reads the session note an exchange sets (``client_mappers``, #2727).
   Spec R-3: an exchanged token must carry
   the SAME identity (tenant group, client roles) as a portal SSO login, and Keycloak mints it
   with the CALLING client's mappers (Securing Apps 24.0.5 §7.4.2) — so the audience mapper
   alone (spec §4.3.2) would yield a token without tenant. Recorded in the stage handoff.
2. the embed IdP ``frt-identity-embed`` (#2605): the SAME FRT Identity issuer / JWKS / userinfo
   as the source IdP (default ``frt-identity-lc``), hidden on the login page, NO claim filter
   and NO group mapper — only the source's username + attribute mappers. Keycloak V1 checks
   an ``access_token`` subject through the IdP userinfo endpoint, and FRT Identity's userinfo
   has no ``tenantid``: the source IdPs' ``chain-*`` group mappers (syncMode FORCE) would then
   REMOVE the tenant group on every exchange. The API gives the group itself, from the
   ``tenantid`` of the SSO token it verified (``embed_sso_link.ensure_tenant_group``). A group
   mapper found on this IdP is a FAIL. The IdP keeps no client secret (an exchange never calls
   its token endpoint); Store Tokens is on (aegis#496). Portal logins keep using the source IdPs, untouched;
3. for each IdP granted (default: the embed IdP only): Permissions enabled, which
   makes Keycloak create the ``token-exchange.permission.idp.<internalId>`` scope permission on
   the ``realm-management`` resource server;
4. one client policy ``<client>-token-exchange`` (realm-management authz) naming the client;
5. that policy attached to each IdP's ``token-exchange`` permission. A permission that already
   holds OTHER policies under a non-AFFIRMATIVE decision strategy is NOT changed: adding a
   second client policy under UNANIMOUS would deny both clients — reported as a FAIL for a
   human to resolve.

FEATURES (server-side, DevOps): token exchange and fine-grained admin permissions are preview
features, off by default ("--features=token-exchange,admin-fine-grained-authz"). They are read
from ``GET /admin/serverinfo`` → ``profileInfo.disabledFeatures``; either one disabled ⇒
``--apply`` refuses before ANY write, ``--plan`` reports it and exits 1.

THE CLIENT SECRET IS NEVER PRINTED. Keycloak generates it on create; read it from the Admin
console (Clients → <client> → Credentials) or ``GET /admin/realms/<realm>/clients/<uuid>/
client-secret`` with an admin token, and put it in the API Secret key
``AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET`` (chart Secret / env.ci / Vault). The script prints the
client uuid and that path only.

CREDENTIALS: master admin from env ``KC_ADMIN_USER`` / ``KC_ADMIN_PASS`` or stdin
("user\\npass") — ``provision_ain_realm.get_token`` (never on the CLI, never printed).

API REFERENCES (Keycloak 24.0.5 — the CI server version):
* Securing Applications and Services Guide 24.0.5, §7 "Using token exchange" (preview, needs
  ``admin-fine-grained-authz`` for anything but internal→internal), §7.3.1 "Granting permission
  for the exchange" (IdP Permissions tab → token-exchange permission → client policy), §7.4
  "External token to internal token exchange" (§7.4.1 same grant; §7.4.2 request form).
  https://www.keycloak.org/docs/24.0.5/securing_apps/#_token-exchange
* Admin REST API 24.0.5: ``GET|PUT /admin/realms/{realm}/identity-provider/instances/{alias}/
  management/permissions`` (body/response ``ManagementPermissionReference`` = enabled,
  resource, scopePermissions{scope→permission id}).
  https://www.keycloak.org/docs-api/24.0.5/rest-api/index.html
* Authorization admin endpoints (absent from the generated REST index; read from the 24.0.5
  source ``services/.../authorization/admin/{ResourceServerService,PolicyService,
  PolicyResourceService}.java``): ``.../clients/{id}/authz/resource-server/policy/search?name=``
  (200 rep | 204 none), ``POST .../policy/client``, ``GET|PUT .../policy/client/{id}``,
  ``GET|PUT .../permission/scope/{id}``, ``GET .../policy/{id}/{associatedPolicies,resources,
  scopes}``. A typed PUT re-sets resources/scopes/policies from the body, so all three are sent.
* ``GET /admin/serverinfo`` → ``profileInfo.disabledFeatures`` (``ProfileInfoRepresentation``).

USAGE:
  python3 infra/keycloak/provision-embed-client.py                   # offline desired state
  KC_URL=https://<keycloak> python3 infra/keycloak/provision-embed-client.py --plan
  KC_URL=https://<keycloak> python3 infra/keycloak/provision-embed-client.py --apply
  # prod (T-8): --realm ain-prod --allow-realm ain-prod --env prod
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

import _ain_realm_desired as desired_state
import provision_ain_realm as ain

DEFAULT_ENV = "dev-eks"
#: The IdP the API exchanges through (``AGENTOS_EMBED_SSO_TENANTS[].idp_alias``), and the
#: portal IdP it is cloned from (same issuer for every tenant: tenant ≠ IdP here).
EMBED_IDP = "frt-identity-embed"
SOURCE_IDP = "frt-identity-lc"
DEFAULT_IDPS = (EMBED_IDP,)
#: What the exchange needs from the source IdP: where the SSO token is verified (issuer,
#: JWKS) and validated (userinfo), plus the login endpoints Keycloak's form requires.
_IDP_COPY_KEYS = ("issuer", "jwksUrl", "useJwksUrl", "validateSignature", "userInfoUrl",
                  "tokenUrl", "authorizationUrl", "logoutUrl", "metadataDescriptorUrl",
                  "clientId", "clientAuthMethod", "defaultScope", "pkceEnabled", "pkceMethod")
_IDP_TOP_KEYS = ("enabled", "trustEmail", "storeToken", "linkOnly", "firstBrokerLoginFlowAlias")
#: Keycloak feature ids (``Profile.Feature`` names as ``profileInfo`` lists them).
REQUIRED_FEATURES = ("TOKEN_EXCHANGE", "ADMIN_FINE_GRAINED_AUTHZ")
EXCHANGE_SCOPE = "token-exchange"
#: The mapper of the shared login set that emits the ``identity_provider`` claim.
IDENTITY_PROVIDER_MAPPER = "identity-provider"
#: The user-session note an external → internal exchange sets to the alias of the IdP it went
#: through (Keycloak 24.0.5 ``DefaultTokenExchangeProvider.exchangeExternalToken``:
#: ``userSession.setNote(IdentityProvider.EXTERNAL_IDENTITY_PROVIDER, alias)``). A browser
#: login sets ``identity_provider`` instead, which the shared mapper reads — so an exchanged
#: token carried no ``identity_provider`` claim and the requester-identity gate
#: (``mcp_requester_identity``) refused every company-system call of an embed session (#2727).
EXCHANGE_IDP_SESSION_NOTE = "EXTERNAL_IDENTITY_PROVIDER"
_ENV_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_AUTHZ = "/clients/%s/authz/resource-server"
#: The company Keycloak sits behind Cloudflare, which answers 403 "error code: 1010" to the
#: default ``Python-urllib/x`` User-Agent (measured 2026-11-28 on the CI host). Every request of
#: this run (``ain._http`` / ``ain.get_token`` call ``urlopen``) goes through this opener.
USER_AGENT = "agentos-keycloak-provisioner/1.0"


def _install_user_agent() -> None:
    opener = urllib.request.build_opener()
    opener.addheaders = [("User-Agent", USER_AGENT)]
    urllib.request.install_opener(opener)


def client_id_for(env: str) -> str:
    if not _ENV_RE.match(env or ""):
        raise ValueError("--env must be lowercase kebab-case [a-z0-9-], got %r" % env)
    return "agentos-embed-%s" % env


def policy_name(client_id: str) -> str:
    return "%s-token-exchange" % client_id


def desired_client(client_id: str) -> dict:
    """Confidential, no interactive flow, no service account: it only exchanges tokens."""
    return {
        "clientId": client_id,
        "name": "AgentOS KB chat embed (token exchange)",
        "description": "Exchanges a company-SSO token for an AgentOS token "
                       "(spec kb-chat-mobile-embed). No login flow of its own.",
        "protocol": "openid-connect",
        "enabled": True,
        "publicClient": False,
        "bearerOnly": False,
        "clientAuthenticatorType": "client-secret",
        "standardFlowEnabled": False,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False,
        "fullScopeAllowed": True,
    }


def client_mappers() -> list[dict]:
    """The login mappers of ``agentos-bff``, with ONE difference on this client: its
    ``identity-provider`` mapper reads the note an exchange sets
    (:data:`EXCHANGE_IDP_SESSION_NOTE`), so an exchanged token names the company IdP it came
    through as a portal SSO token does (spec embed-company-identity-claim). This client has no
    login flow, so the browser note is never there to read. Copies: the shared desired state
    (``_ain_realm_desired.human_mappers``) is not modified. One mapper, not a second one beside
    it: ``reconcile_mappers`` matches by (type, claim), so two would overwrite each other."""
    mappers = [dict(m, config=dict(m.get("config") or {})) for m in desired_state.human_mappers()]
    target = [m for m in mappers if m["name"] == IDENTITY_PROVIDER_MAPPER]
    if len(target) != 1:
        raise ValueError("expected exactly one %r login mapper, got %d"
                         % (IDENTITY_PROVIDER_MAPPER, len(target)))
    target[0]["config"]["user.session.note"] = EXCHANGE_IDP_SESSION_NOTE
    return mappers


def client_spec(client_id: str) -> dict:
    return {"client": desired_client(client_id), "mappers": client_mappers(),
            "scopes": {"default": desired_state.BFF_DEFAULT_SCOPES}}


def is_group_mapper(mapper: dict) -> bool:
    """Any IdP mapper that sets a group (advanced / claim / hardcoded group mappers)."""
    return "group" in (mapper.get("config") or {}) or \
        str(mapper.get("identityProviderMapper", "")).endswith("group-idp-mapper")


def desired_embed_idp(alias: str, source: dict) -> dict:
    """The embed IdP: the source's trust settings, tenant-neutral, hidden, no secret."""
    src = source.get("config") or {}
    config = {k: src[k] for k in _IDP_COPY_KEYS if k in src}
    if "authorizationUrl" in config:   # the source's is tenant-locked (?TenantId=…)
        config["authorizationUrl"] = config["authorizationUrl"].split("?", 1)[0]
    config.update({"hideOnLoginPage": "true", "filteredByClaim": "false",
                   "disableUserInfo": "false", "syncMode": "IMPORT"})
    return {"alias": alias, "providerId": "oidc",
            "displayName": "FRT ID - AgentOS embed (token exchange)",
            "enabled": True, "trustEmail": bool(source.get("trustEmail", True)),
            # On since aegis#496: the aegis gateway reads the company token of an embed
            # session through the broker of this IdP, as it does for the portal IdPs.
            "storeToken": True, "linkOnly": False,
            "firstBrokerLoginFlowAlias": source.get("firstBrokerLoginFlowAlias")
            or "first broker login", "config": config}


def desired_embed_mappers(alias: str, source_mappers: list) -> list[dict]:
    """The source's mappers minus every group mapper, re-homed on ``alias``."""
    return [{"name": m["name"], "identityProviderAlias": alias,
             "identityProviderMapper": m["identityProviderMapper"],
             "config": dict(m.get("config") or {})}
            for m in source_mappers if not is_group_mapper(m)]


def plan(env: str, idps: tuple, embed_idp: str = EMBED_IDP,
         source_idp: str = SOURCE_IDP) -> dict:
    """Offline desired state (no Keycloak, no creds)."""
    cid = client_id_for(env)
    return {
        "embed_identity_provider": {"alias": embed_idp, "cloned_from": source_idp,
                                    "hide_on_login": True, "claim_filter": False,
                                    "group_mappers": "none (the API sets the tenant group)"},
        "client": desired_client(cid),
        "mappers": [m["name"] for m in client_mappers()],
        "default_scopes": list(desired_state.BFF_DEFAULT_SCOPES),
        "identity_providers": {a: {"permissions_enabled": True,
                                   "token-exchange_policies": [policy_name(cid)]}
                               for a in idps},
        "realm_management_client_policy": {"name": policy_name(cid), "clients": [cid]},
        "server_features_required": list(REQUIRED_FEATURES),
        "secret": "generated by Keycloak, never printed — read it from the Credentials tab",
    }


# ── Keycloak calls ───────────────────────────────────────────────────────────

def disabled_features(kc: ain.KC) -> list[str]:
    """Required features the server reports disabled. ``/admin/serverinfo`` is not
    realm-scoped, so it bypasses ``KC.req``'s realm prefix (same transport + one renew)."""
    url = kc.base + "/admin/serverinfo"
    try:
        info = ain._http("GET", url, kc.token)
    except urllib.error.HTTPError as e:
        if e.code != 401 or kc.renew is None:
            raise
        kc.token = kc.renew()
        info = ain._http("GET", url, kc.token)
    off = {str(f).upper().replace("-", "_")
           for f in ((info.get("profileInfo") or {}).get("disabledFeatures") or [])}
    return [f for f in REQUIRED_FEATURES if f in off]


def _search_policy(kc: ain.KC, rm: str, name: str) -> dict | None:
    hit = kc.get((_AUTHZ % rm) + "/policy/search?name=" + urllib.parse.quote(name))
    return hit if hit and hit.get("id") else None   # 204 ⇒ {} ⇒ none


def ensure_policy(kc: ain.KC, rm: str | None, cid: str, client_uuid: str | None) -> str | None:
    """Client policy on realm-management naming ``cid``; returns its id (None if planned)."""
    name = policy_name(cid)
    what = "client policy %s (realm-management)" % name
    found = _search_policy(kc, rm, name) if rm else None
    if found is None:
        if not (rm and client_uuid):   # client or realm-management only planned / missing
            kc.report("+", what)
            return None
        kc.create((_AUTHZ % rm) + "/policy/client",
                  {"name": name, "description": "Clients allowed to exchange SSO tokens "
                   "(spec kb-chat-mobile-embed)", "logic": "POSITIVE",
                   "decisionStrategy": "UNANIMOUS", "clients": [client_uuid]}, what)
        if kc.dry:
            return None
        found = _search_policy(kc, rm, name)
        if found is None:
            kc.fail(what, "not readable after create")
            return None
        return found["id"]
    typed = kc.get((_AUTHZ % rm) + "/policy/client/" + found["id"]) or {}
    have = list(typed.get("clients") or [])
    if client_uuid and client_uuid not in have:
        kc.update((_AUTHZ % rm) + "/policy/client/" + found["id"],
                  dict(typed, clients=have + [client_uuid]), what, "clients += " + cid)
    else:
        kc.report("=", what)
    return found["id"]


def _idp_path(alias: str) -> str:
    return "/identity-provider/instances/" + urllib.parse.quote(alias)


def _ensure_embed_mappers(kc: ain.KC, alias: str, want: list, existing: list) -> None:
    for m in existing:
        if is_group_mapper(m):
            kc.fail("mapper %s on IdP %s" % (m.get("name"), alias),
                    "a group mapper would remove the tenant group on every exchange — "
                    "delete it by hand (this provisioner never removes)")
    by_name = {m.get("name"): m for m in existing}
    for m in want:
        what = "mapper %s on IdP %s" % (m["name"], alias)
        have = by_name.get(m["name"])
        if have is None:
            kc.create(_idp_path(alias) + "/mappers", m, what)
        elif (have.get("identityProviderMapper") != m["identityProviderMapper"]
              or (have.get("config") or {}) != m["config"]):
            kc.update(_idp_path(alias) + "/mappers/" + have["id"], dict(m, id=have["id"]),
                      what, "type/config differ")
        else:
            kc.report("=", what)


def ensure_embed_idp(kc: ain.KC, alias: str, source_alias: str) -> bool:
    """Reconcile the embed IdP + its mappers from ``source_alias``. Returns whether it
    exists now (False when only planned, or the source is missing)."""
    what = "identity provider %s (cloned from %s)" % (alias, source_alias)
    source = kc.get(_idp_path(source_alias))
    if source is None:
        kc.fail(what, "source identity provider %r not found in realm %s"
                % (source_alias, kc.realm))
        return False
    want = desired_embed_idp(alias, source)
    mappers = desired_embed_mappers(alias, kc.get(_idp_path(source_alias) + "/mappers") or [])
    have = kc.get(_idp_path(alias))
    if have is None:
        kc.create("/identity-provider/instances", want, what)
        if kc.dry:
            for m in mappers:
                kc.report("+", "mapper %s on IdP %s" % (m["name"], alias))
            return False
        have = kc.get(_idp_path(alias))
        if have is None:
            kc.fail(what, "not readable after create")
            return False
    else:
        drift = [k for k in _IDP_TOP_KEYS + ("displayName",) if have.get(k) != want.get(k)]
        drift += ["config." + k for k, v in want["config"].items()
                  if (have.get("config") or {}).get(k) != v]
        if drift:
            body = dict(have, **{k: want[k] for k in want if k != "config"})
            body["config"] = dict(have.get("config") or {}, **want["config"])
            kc.update(_idp_path(alias), body, what, ", ".join(drift))
        else:
            kc.report("=", what)
    _ensure_embed_mappers(kc, alias, mappers, kc.get(_idp_path(alias) + "/mappers") or [])
    return True


def ensure_idp_permissions(kc: ain.KC, alias: str, planned: bool = False) -> str | None:
    """IdP Permissions on; returns the id of its ``token-exchange`` scope permission.
    ``planned`` = the IdP is created by this run (plan mode): report, don't fail."""
    what = "permissions enabled on IdP %s" % alias
    if planned:
        kc.report("+", what)
        return None
    if kc.get(_idp_path(alias)) is None:
        kc.fail(what, "identity provider %r not found in realm %s" % (alias, kc.realm))
        return None
    path = "/identity-provider/instances/%s/management/permissions" % urllib.parse.quote(alias)
    ref = kc.get(path) or {}
    if ref.get("enabled"):
        kc.report("=", what)
    else:
        kc.update(path, {"enabled": True}, what, "enabled: False -> True")
        ref = {} if kc.dry else (kc.get(path) or {})
    perm = (ref.get("scopePermissions") or {}).get(EXCHANGE_SCOPE)
    if not perm and not kc.dry:
        kc.fail(what, "no %s permission after enabling" % EXCHANGE_SCOPE)
    return perm


def attach_policy(kc: ain.KC, rm: str | None, alias: str, perm: str | None,
                  pol: str | None, cid: str) -> None:
    what = "policy %s on %s permission of IdP %s" % (policy_name(cid), EXCHANGE_SCOPE, alias)
    if not (rm and perm and pol):
        kc.report("+", what)
        return
    base = _AUTHZ % rm
    linked = [p["id"] for p in (kc.get("%s/policy/%s/associatedPolicies" % (base, perm)) or [])]
    if pol in linked:
        kc.report("=", what)
        return
    rep = kc.get("%s/permission/scope/%s" % (base, perm)) or {}
    if linked and rep.get("decisionStrategy", "UNANIMOUS") != "AFFIRMATIVE":
        kc.fail(what, "permission already holds %d other policy(ies) under decisionStrategy %s; "
                "adding one would deny every client — set it to AFFIRMATIVE by hand first"
                % (len(linked), rep.get("decisionStrategy", "UNANIMOUS")))
        return
    body = {"id": perm, "name": rep.get("name"), "type": "scope",
            "logic": rep.get("logic", "POSITIVE"),
            "decisionStrategy": rep.get("decisionStrategy", "UNANIMOUS"),
            "resources": [r["_id"] for r in (kc.get("%s/policy/%s/resources" % (base, perm))
                                             or [])],
            "scopes": [s["id"] for s in (kc.get("%s/policy/%s/scopes" % (base, perm)) or [])],
            "policies": linked + [pol]}
    kc.update("%s/permission/scope/%s" % (base, perm), body, what, "policies += " + pol)


def ensure(kc: ain.KC, cid: str, idps: tuple, embed_idp: str = EMBED_IDP,
           source_idp: str = SOURCE_IDP) -> str | None:
    """Reconcile everything; returns the client uuid (None when only planned)."""
    embed_exists = ensure_embed_idp(kc, embed_idp, source_idp)
    desired_state.reconcile_client(kc, client_spec(cid))
    client = kc.find_client(cid)
    uuid = client["id"] if client else None
    rm_client = kc.find_client("realm-management")
    if rm_client is None:
        kc.fail("realm-management client", "not found in realm %s" % kc.realm)
    rm = rm_client["id"] if rm_client else None
    perms = {alias: ensure_idp_permissions(
        kc, alias, planned=kc.dry and alias == embed_idp and not embed_exists) for alias in idps}
    pol = ensure_policy(kc, rm, cid, uuid)
    for alias in idps:
        attach_policy(kc, rm, alias, perms[alias], pol, cid)
    return uuid


def verify(kc: ain.KC, cid: str, idps: tuple, embed_idp: str, source_idp: str) -> None:
    """Fail-CLOSED post-apply gate: a fresh GET-only pass must find nothing to do."""
    check = ain.KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=kc.renew)
    ensure(check, cid, idps, embed_idp, source_idp)
    pending = check.counts["+"] + check.counts["~"]
    if pending or check.failures:
        sys.exit("VERIFY FAIL: %d item(s) still differ after apply; failures=%s — re-run --plan"
                 % (pending, check.failures))
    print("verify OK — all %d item(s) = ok" % check.counts["="])


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--realm", default=ain._env("KC_REALM", ain.DEFAULT_REALM))
    ap.add_argument("--allow-realm", default="",
                    help="required (same value) for any realm other than %s" % ain.DEFAULT_REALM)
    ap.add_argument("--url", default=ain._env("KC_URL"), help="Keycloak base URL (env KC_URL)")
    ap.add_argument("--env", default=DEFAULT_ENV,
                    help="environment slug ⇒ client agentos-embed-<env> (default %s)" % DEFAULT_ENV)
    ap.add_argument("--embed-idp", default=EMBED_IDP,
                    help="alias of the embed IdP to create/reconcile (default %s)" % EMBED_IDP)
    ap.add_argument("--source-idp", default=SOURCE_IDP,
                    help="portal IdP the embed IdP copies its trust settings + non-group "
                         "mappers from (default %s)" % SOURCE_IDP)
    ap.add_argument("--idp", action="append", default=None, metavar="ALIAS",
                    help="IdP alias to grant on (repeatable; default: the embed IdP)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--check", "--dry-run", dest="plan", action="store_true",
                      help="connect, GET only, print + create / ~ update / = ok per item")
    mode.add_argument("--apply", action="store_true", help="write, then verify")
    return ap.parse_args(argv)


def main(argv=None) -> None:
    a = parse_args(argv)
    idps = tuple(a.idp or (a.embed_idp,))
    try:
        cid = client_id_for(a.env)
    except ValueError as exc:
        sys.exit(str(exc))
    if a.realm != ain.DEFAULT_REALM and a.allow_realm != a.realm:
        sys.exit("refusing realm %r: only %r by default — pass --allow-realm %s to target it"
                 % (a.realm, ain.DEFAULT_REALM, a.realm))
    if not (a.plan or a.apply):
        print(json.dumps(plan(a.env, idps, a.embed_idp, a.source_idp), indent=2,
                         ensure_ascii=False))
        print("\n(use --plan or --apply with --url/KC_URL to act)")
        return
    if not a.url:
        sys.exit("--url or KC_URL required for --plan/--apply")
    _install_user_agent()
    kc = ain.KC(a.url, a.realm, ain.get_token(a.url), dry=not a.apply,
                renew=lambda: ain.get_token(a.url))
    print("== %s %s on realm '%s' @ %s ==" % ("APPLY" if a.apply else "PLAN", cid, a.realm, a.url))
    off = disabled_features(kc)
    if off:
        msg = ("Keycloak feature(s) %s DISABLED on this server — token exchange cannot be granted. "
               "DevOps must start Keycloak with --features=token-exchange,admin-fine-grained-authz "
               "(preview) first; see docs/_handoff/kb-chat-mobile-embed-stage-1-infra.md"
               % ", ".join(off))
        if a.apply:
            sys.exit("REFUSING --apply (nothing written): " + msg)
        kc.fail("server features", msg)
    else:
        kc.report("=", "server features %s" % ", ".join(REQUIRED_FEATURES))
    uuid = ensure(kc, cid, idps, a.embed_idp, a.source_idp)
    c = kc.counts
    print("summary: %d create, %d update, %d ok, %d failed"
          % (c["+"], c["~"], c["="], len(kc.failures)))
    if kc.failures:
        sys.exit(1)
    if a.apply:
        verify(kc, cid, idps, a.embed_idp, a.source_idp)
    if uuid:
        print("client secret: NOT printed. Read it from Admin console > Clients > %s > "
              "Credentials, or GET %s/admin/realms/%s/clients/%s/client-secret (admin token); "
              "store it as AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET of agentos-api."
              % (cid, kc.base, a.realm, uuid))


if __name__ == "__main__":
    main()
