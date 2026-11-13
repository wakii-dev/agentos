#!/usr/bin/env python3
"""Provision AgentOS into the SHARED ain-* Keycloak realm — desired state, NON-DESTRUCTIVE.

Company standard = ONE shared realm (ain-dev / ain-prod), one account per user (SSO).
AgentOS joins as CLIENTS in that realm (it must NOT create its own realm). This script
reconciles the AgentOS clients, client roles, tenant groups and token mappers towards the
desired state below (spec v3-identity-access-layer R-2 / D-5, TD-0634). It only sends
GET / POST / PUT — never DELETE — and never shrinks a list someone else extended.

NOTE ON CONFIG-SCATTER GUARDRAIL: this is a STANDALONE OPS CLI, not app runtime code.
Its inputs (Keycloak URL + MASTER-ADMIN credentials) are operator-supplied per run via
environment variables — they must NEVER live in services config.py. Hence the env reads
below (centralized in the ``_env`` helper) carry the sanctioned ``guardrail-ignore``
marker, not a hook bypass.

DESIRED STATE:
  • legacy clients (create-if-absent; an existing one is not re-shaped):
      agentos-web, agentos-api, agentos-runtime-<chain>, agentos-admin
  • v3 login clients (fully reconciled — ``_ain_realm_desired.py``):
      agentos-bff   confidential, standard flow + direct access grants, redirect
                    <web-origin>/bff/auth/callback, post-logout <web-origin>/login
      rai-cowork    public + PKCE S256 (loopback redirect)
      both: mappers groups (full path) · identity_provider session note · aud=agentos-api
            · departments; full scope allowed; default client scopes (basic … roles).
  • CLIENT roles on agentos-api = services.api.auth.VALID_ROLES − IMPLICIT_ROLES (the
    implicit ``tenant.member`` is server-derived and never a Keycloak role).
  • groups /chains/<chain>; mappers on agentos-web + runtime clients; agentos-admin
    service account realm-management roles (+ optional secret from env).

USERS: NOT touched.

CREDENTIALS: never hardcoded, never printed. Master-admin creds come from env
(KC_ADMIN_USER / KC_ADMIN_PASS) or stdin ("user\\npass") — NEVER pass secrets on the CLI.

USAGE:
  python provision_ain_realm.py                       # offline desired state (no KC, no creds)
  KC_URL=... python provision_ain_realm.py --plan --web-origin https://<portal>
        # GET only; one line per item: "+ create" / "~ update" / "= ok"  (--dry-run = alias)
  KC_URL=... python provision_ain_realm.py --apply --web-origin https://<portal>
        # write; then re-plans and fails unless everything is "= ok"
  Realm defaults to ain-dev; any other --realm X also needs --allow-realm X.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import _ain_realm_desired as desired_state

DEFAULT_REALM = "ain-dev"
CHAINS = ["fptshop", "long_chau"]

# realm-management client roles the agentos-admin service account must hold so the
# API /admin/users feature can list/create users + manage role-mappings via the
# Keycloak Admin REST API. Mirrors infra/keycloak/provision-keycloak.sh §5c.
#  - view-realm   : read a REALM role definition (GET /roles/{name}) — ho-agentops model.
#  - view-clients : read the agentos-api CLIENT + its roles (GET /clients,
#                   GET /clients/{id}/roles/{name}) — REQUIRED on the shared ain-* realm
#                   where app roles are client-scoped on agentos-api (not realm roles).
#  - query-clients: list/search clients (GET /clients?clientId=…).
ADMIN_REALM_MGMT_ROLES = [
    "view-users", "manage-users", "query-users",
    "view-realm", "view-clients", "query-clients",
]

DEFAULT_WEB_URLS = [
    "https://ci-agent.frt.vn/*",
    "https://agentops.test/*",
    "http://localhost:5173/*",
]
_AUD = {"included.client.audience": "agentos-api", "access.token.claim": "true"}
#: agentos-web mappers (v2 names kept; an equivalent mapper under another name counts).
WEB_MAPPERS = [
    {"name": "groups", "protocol": "openid-connect",
     "protocolMapper": "oidc-group-membership-mapper",
     "config": {"claim.name": "groups", "full.path": "true", "access.token.claim": "true",
                "id.token.claim": "true", "userinfo.token.claim": "true"}},
    {"name": "aud-agentos-api", "protocol": "openid-connect",
     "protocolMapper": "oidc-audience-mapper", "config": dict(_AUD)},
    # ADR-0054 §3 / spec kb-policy-chatbot R-20: SSO department codes -> claim
    # "departments" (KB applicability hint only; absent claim degrades to "ask the user").
    {"name": "departments", "protocol": "openid-connect",
     "protocolMapper": "oidc-usermodel-attribute-mapper",
     "config": {"user.attribute": "departments", "claim.name": "departments",
                "jsonType.label": "String", "multivalued": "true",
                "access.token.claim": "true", "id.token.claim": "false",
                "userinfo.token.claim": "true"}},
]


def runtime_mappers(chain: str) -> list[dict]:
    """Runtime service-account tokens need their OWN aud + chain claim (agentos-web's
    mappers do not apply to them; ``_derive_chain`` needs the chain for services)."""
    return [
        {"name": "agentos-api-audience", "protocol": "openid-connect",
         "protocolMapper": "oidc-audience-mapper",
         "config": dict(_AUD, **{"id.token.claim": "false",
                                 "introspection.token.claim": "true",
                                 "userinfo.token.claim": "false"})},
        {"name": "chain-claim", "protocol": "openid-connect",
         "protocolMapper": "oidc-hardcoded-claim-mapper",
         "config": {"claim.name": "chain", "claim.value": chain, "jsonType.label": "String",
                    "access.token.claim": "true", "id.token.claim": "false",
                    "introspection.token.claim": "true", "userinfo.token.claim": "false",
                    "access.tokenResponse.claim": "false"}},
    ]


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, operator-supplied input


def web_urls() -> list[str]:
    raw = _env("AGENTOS_WEB_URLS").strip()
    return [u.strip() for u in raw.split(",") if u.strip()] or DEFAULT_WEB_URLS


def desired_clients() -> list[dict]:
    """Legacy clients — created when absent, never re-shaped (see module doc)."""
    urls = web_urls()
    origins = sorted({u.rsplit("/*", 1)[0] for u in urls})
    return [
        {"clientId": "agentos-web", "publicClient": True, "standardFlowEnabled": True,
         "directAccessGrantsEnabled": False, "serviceAccountsEnabled": False,
         "redirectUris": urls, "webOrigins": origins,
         "attributes": {"pkce.code.challenge.method": "S256"}},
        {"clientId": "agentos-api", "publicClient": False, "bearerOnly": False,
         "standardFlowEnabled": False, "directAccessGrantsEnabled": False,
         "serviceAccountsEnabled": False},
        {"clientId": "agentos-runtime-fptshop", "publicClient": False,
         "standardFlowEnabled": False, "serviceAccountsEnabled": True},
        {"clientId": "agentos-runtime-long_chau", "publicClient": False,
         "standardFlowEnabled": False, "serviceAccountsEnabled": True},
        # Confidential service-account client the API uses to call the Keycloak Admin
        # REST API for the /admin/users feature. Its SA gets ADMIN_REALM_MGMT_ROLES; its
        # secret MUST equal the API env AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET (Vault) —
        # set via KC_AGENTOS_ADMIN_SECRET at apply time.
        {"clientId": "agentos-admin", "publicClient": False,
         "standardFlowEnabled": False, "directAccessGrantsEnabled": False,
         "serviceAccountsEnabled": True},
    ]


def plan(origin: str = "") -> dict:
    """Offline desired state (no Keycloak, no creds)."""
    v3 = desired_state.v3_clients(origin or "<--web-origin>")
    return {
        "clients": [c["clientId"] for c in desired_clients()]
        + [s["client"]["clientId"] for s in v3],
        "client_roles_on_agentos-api": desired_state.app_roles(),
        "groups": [f"/chains/{c}" for c in CHAINS],
        "agentos-web_mappers": [m["name"] for m in WEB_MAPPERS],
        "runtime_client_mappers": [m["name"] for m in runtime_mappers("<chain>")],
        "v3_clients": {s["client"]["clientId"]: {
            "redirectUris": s["client"]["redirectUris"],
            "attributes": s["client"].get("attributes", {}),
            "fullScopeAllowed": s["client"]["fullScopeAllowed"],
            "mappers": [m["name"] for m in s["mappers"]],
            "scopes": {k: list(v) for k, v in s["scopes"].items()}} for s in v3},
        "agentos-admin_sa_realm_mgmt_roles": ADMIN_REALM_MGMT_ROLES,
        "web_redirect_uris": web_urls(),
        "note": "GET/POST/PUT only; additive; users untouched.",
    }


# ── Keycloak Admin REST client + reporter ────────────────────────────────────

_ALLOWED_METHODS = frozenset({"GET", "POST", "PUT"})


def _http(method: str, url: str, token: str, body=None):
    """The one transport (tests replace it with an in-memory fake)."""
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Authorization": f"Bearer {token}",
                                        "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=25) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


class KC:
    """Admin REST for ONE realm + the ``+ create`` / ``~ update`` / ``= ok`` reporter.
    ``dry`` ⇒ GET only. Paths are realm-relative unless they start with /admin/realms/."""

    def __init__(self, base: str, realm: str, token: str, dry: bool, quiet: bool = False,
                 renew=None):
        self.base = base.rstrip("/")
        self.realm = realm
        self.token = token
        self.dry = dry
        self.quiet = quiet
        self.renew = renew   # mints a fresh admin token (master admin-cli lives 60 s)
        self.counts = {"+": 0, "~": 0, "=": 0}
        self.failures: list[str] = []

    def req(self, method: str, path: str, body=None):
        if method not in _ALLOWED_METHODS:
            raise RuntimeError(f"refusing HTTP {method}: this provisioner never removes")
        if self.dry and method != "GET":
            raise RuntimeError(f"refusing HTTP {method} in plan/dry-run mode")
        prefix = "" if path.startswith("/admin/realms/") else f"/admin/realms/{self.realm}"
        url = f"{self.base}{prefix}{path}"
        try:
            return _http(method, url, self.token, body)
        except urllib.error.HTTPError as e:
            # Expired admin token mid-run (plan + apply + verify outlive 60 s on a remote
            # realm): renew ONCE and retry; a second 401 propagates (fail loud).
            if e.code != 401 or self.renew is None:
                raise
            self.token = self.renew()
            return _http(method, url, self.token, body)

    def get(self, path):
        try:
            return self.req("GET", path)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def find_client(self, client_id: str) -> dict | None:
        hits = self.get("/clients?clientId=%s&search=false"
                        % urllib.parse.quote(client_id)) or []
        return next((c for c in hits if c.get("clientId") == client_id), None)

    def _print(self, line: str) -> None:
        if not self.quiet:
            print(line)

    def report(self, sym: str, what: str, detail: str = "") -> None:
        self.counts[sym] += 1
        verb = {"+": "create", "~": "update", "=": "ok"}[sym]
        self._print(f"{sym} {verb:<6} {what}" + (f"  [{detail}]" if detail else ""))

    def note(self, msg: str) -> None:
        self._print(f"  note: {msg}")

    def note_quiet(self, _msg: str) -> None:
        return None

    def fail(self, what: str, why: str) -> None:
        self.failures.append(f"{what}: {why}")
        self._print(f"! FAIL   {what}: {why}")

    def _write(self, method: str, path: str, body, what: str) -> None:
        try:
            self.req(method, path, body)
        except urllib.error.HTTPError as e:
            if e.code == 409 and method == "POST":
                return
            self.fail(what, f"HTTP {e.code}")   # body not echoed: may carry representation

    def create(self, path: str, body, what: str) -> None:
        self.report("+", what)
        if not self.dry:
            self._write("POST", path, body, what)

    def update(self, path: str, body, what: str, detail: str) -> None:
        self.report("~", what, detail)
        if not self.dry:
            self._write("PUT", path, body, what)

    def attach(self, path: str, what: str) -> None:
        """A body-less PUT that links a sub-resource (e.g. a client's optional scope)."""
        self.report("+", what)
        if not self.dry:
            self._write("PUT", path, None, what)


@functools.lru_cache(maxsize=1)
def _credentials() -> tuple[str, str]:
    """Read ONCE: stdin cannot be re-read when the token is renewed mid-run."""
    user = _env("KC_ADMIN_USER") or None
    pw = _env("KC_ADMIN_PASS") or None
    if not pw and not sys.stdin.isatty():
        lines = sys.stdin.read().splitlines()  # accept "user\npass" via stdin (no secrets in env/args)
        if len(lines) >= 2:
            user, pw = user or lines[0].strip(), lines[1].strip()
    if not (user and pw):
        sys.exit("KC_ADMIN_USER / KC_ADMIN_PASS required (env or stdin 'user\\npass').")
    return user, pw


def get_token(base: str) -> str:
    user, pw = _credentials()
    realm = _env("KC_ADMIN_REALM", "master")
    client = _env("KC_ADMIN_CLIENT", "admin-cli")
    data = urllib.parse.urlencode({"grant_type": "password", "client_id": client,
                                   "username": user, "password": pw}).encode()
    with urllib.request.urlopen(
        f"{base.rstrip('/')}/realms/{realm}/protocol/openid-connect/token", data=data, timeout=20
    ) as r:
        return json.load(r)["access_token"]


# ── Reconcile ────────────────────────────────────────────────────────────────

def ensure(kc: KC, origin: str) -> None:
    clients = {}
    for spec in desired_clients():
        cid = spec["clientId"]
        clients[cid] = kc.find_client(cid)
        if clients[cid]:
            kc.report("=", f"client {cid}")
        else:
            kc.create("/clients", {**spec, "enabled": True, "protocol": "openid-connect"},
                      f"client {cid}")
            clients[cid] = None if kc.dry else kc.find_client(cid)

    api = clients.get("agentos-api")
    cur = {r["name"] for r in (kc.get(f"/clients/{api['id']}/roles") or [])} if api else set()
    for role in desired_state.app_roles():
        if role in cur:
            kc.report("=", f"role {role} on agentos-api")
        elif api:
            kc.create(f"/clients/{api['id']}/roles", {"name": role}, f"role {role} on agentos-api")
        else:
            kc.report("+", f"role {role} on agentos-api")

    ensure_groups(kc)
    web = clients.get("agentos-web")
    desired_state.reconcile_mappers(kc, web and web["id"], "agentos-web", WEB_MAPPERS)
    for ch in CHAINS:
        rt = clients.get(f"agentos-runtime-{ch}")
        desired_state.reconcile_mappers(kc, rt and rt["id"], f"agentos-runtime-{ch}",
                                        runtime_mappers(ch))
    for spec in desired_state.v3_clients(origin):
        desired_state.reconcile_client(kc, spec)
    set_admin_secret(kc, clients.get("agentos-admin"))
    grant_admin_sa_roles(kc, clients.get("agentos-admin"))


def _chains_parent(kc: KC) -> dict | None:
    # Searched + paged explicitly: a shared realm has many groups and Keycloak pages
    # /groups and /children by default (same query as _chain_groups.ensure_chain_groups).
    return next((g for g in (kc.get("/groups?search=chains&max=500") or [])
                 if g.get("name") == "chains" and g.get("path") == "/chains"), None)


def ensure_groups(kc: KC) -> None:
    parent = _chains_parent(kc)
    if parent:
        kc.report("=", "group /chains")
    else:
        kc.create("/groups", {"name": "chains"}, "group /chains")
        parent = None if kc.dry else _chains_parent(kc)
    kids = ({g["name"] for g in (kc.get(f"/groups/{parent['id']}/children?max=500") or [])}
            if parent else set())
    for ch in CHAINS:
        what = f"group /chains/{ch}"
        if ch in kids:
            kc.report("=", what)
        elif parent:
            kc.create(f"/groups/{parent['id']}/children", {"name": ch}, what)
        else:
            kc.report("+", what)


def set_admin_secret(kc: KC, admin: dict | None) -> None:
    """Align the agentos-admin secret with env KC_AGENTOS_ADMIN_SECRET (never on CLI,
    never printed). Unset → leave the existing secret untouched (re-run safe)."""
    secret = _env("KC_AGENTOS_ADMIN_SECRET").strip()
    if not secret:
        kc.note("KC_AGENTOS_ADMIN_SECRET unset -> agentos-admin secret left unchanged")
        return
    what = "secret of agentos-admin (value not printed)"
    if not admin:
        kc.report("+", what)
        return
    current = (kc.get(f"/clients/{admin['id']}/client-secret") or {}).get("value")
    if current == secret:
        kc.report("=", what)
        return
    full = {k: v for k, v in (kc.get(f"/clients/{admin['id']}") or admin).items()
            if k != "protocolMappers"}
    kc.update(f"/clients/{admin['id']}", {**full, "secret": secret}, what, "aligned with env")


def grant_admin_sa_roles(kc: KC, admin: dict | None) -> None:
    """Grant the agentos-admin service account ADMIN_REALM_MGMT_ROLES (additive)."""
    rm = kc.find_client("realm-management")
    sa = kc.get(f"/clients/{admin['id']}/service-account-user") if admin else None
    if not (admin and rm and sa):
        for name in ADMIN_REALM_MGMT_ROLES:
            kc.report("+", f"agentos-admin SA role realm-management:{name}")
        if admin and rm and not sa and not kc.dry:
            kc.fail("agentos-admin service account", "missing (serviceAccountsEnabled?)")
        return
    path = f"/users/{sa['id']}/role-mappings/clients/{rm['id']}"
    have = {r["name"] for r in (kc.get(path) or [])}
    rm_roles = {r["name"]: r for r in (kc.get(f"/clients/{rm['id']}/roles") or [])}
    for name in ADMIN_REALM_MGMT_ROLES:
        what = f"agentos-admin SA role realm-management:{name}"
        if name in have:
            kc.report("=", what)
        elif name in rm_roles:
            kc.create(path, [{"id": rm_roles[name]["id"], "name": name}], what)
        else:
            kc.fail(what, "role not found on realm-management")


def verify(kc: KC, origin: str) -> None:
    """Fail-CLOSED post-apply gate: a fresh GET-only pass must find nothing to do."""
    check = KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=kc.renew)
    ensure(check, origin)
    pending = check.counts["+"] + check.counts["~"]
    if pending or check.failures:
        sys.exit(f"VERIFY FAIL: {pending} item(s) still differ after apply; "
                 f"failures={check.failures} — re-run --plan to see them")
    print(f"verify OK — all {check.counts['=']} item(s) = ok")


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--realm", default=_env("KC_REALM", DEFAULT_REALM))
    ap.add_argument("--allow-realm", default="",
                    help=f"required (same value) for any realm other than {DEFAULT_REALM}")
    ap.add_argument("--url", default=_env("KC_URL"))
    ap.add_argument("--web-origin", default=_env("WEB_ORIGIN"),
                    help="Portal origin for agentos-bff redirects (env WEB_ORIGIN)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--dry-run", dest="plan", action="store_true",
                      help="connect, GET only, print + create / ~ update / = ok per item")
    mode.add_argument("--apply", action="store_true", help="write, then verify")
    return ap.parse_args(argv)


def main(argv=None) -> None:
    a = parse_args(argv)
    if a.realm != DEFAULT_REALM and a.allow_realm != a.realm:
        sys.exit(f"refusing realm {a.realm!r}: only {DEFAULT_REALM!r} by default — "
                 f"pass --allow-realm {a.realm} to target it explicitly")
    if not (a.plan or a.apply):
        print(json.dumps(plan(a.web_origin), indent=2, ensure_ascii=False))
        print("\n(use --plan or --apply with --url/KC_URL + --web-origin to act)")
        return
    if not a.url:
        sys.exit("--url or KC_URL required for --plan/--apply")
    try:
        origin = desired_state.normalize_origin(a.web_origin)
    except ValueError as exc:
        sys.exit(f"--web-origin / WEB_ORIGIN: {exc}")
    kc = KC(a.url, a.realm, get_token(a.url), dry=not a.apply,
            renew=lambda: get_token(a.url))
    print(f"== {'APPLY' if a.apply else 'PLAN'} on realm '{a.realm}' @ {a.url} ==")
    ensure(kc, origin)
    c = kc.counts
    print(f"summary: {c['+']} create, {c['~']} update, {c['=']} ok, "
          f"{len(kc.failures)} failed")
    if kc.failures:
        sys.exit(1)
    if a.apply:
        verify(kc, origin)


if __name__ == "__main__":
    main()
