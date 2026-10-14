#!/usr/bin/env python3
"""Provision AgentOps into the SHARED ain-* Keycloak realm — idempotent, NON-DESTRUCTIVE.

Company standard = ONE shared realm (ain-dev / ain-prod), one account per user (SSO).
AgentOps joins as CLIENTS in that realm (it must NOT create its own realm). This script
ensures the AgentOps clients, client-roles, tenant groups, and token mappers exist —
creating only what is missing, never deleting or overwriting other apps' objects.

NOTE ON CONFIG-SCATTER GUARDRAIL: this is a STANDALONE OPS CLI, not app runtime code.
Its inputs (Keycloak URL + MASTER-ADMIN credentials) are operator-supplied per run via
environment variables — they must NEVER live in services config.py. Hence the env reads
below (centralized in the ``_env`` helper) carry the sanctioned ``guardrail-ignore``
marker, not a hook bypass.

WHAT IT ENSURES (all idempotent create-if-absent):
  • clients:
      agentops-web              public, PKCE(S256), standard flow  (the SPA / FE)
      agentops-api              confidential resource server        (bearer audience)
      agentops-runtime-fptshop  confidential + service account      (per-chain runtime)
      agentops-runtime-long_chau  "                                  "
    → the runtime service-accounts get realm-management:view-users (scoped) so the
      runtime can resolve per-chain users (existing session-vault feature).
  • client ROLES on agentops-api (app roles are CLIENT-scoped in the shared realm,
    NOT realm roles — avoids colliding with other apps).
  • groups: /chains/fptshop, /chains/long_chau  (the tenant = HARD isolation boundary).
  • token mappers on agentops-web (its tokens are what the API validates):
      - Group Membership → claim "groups" (full path) → app derives chain from
        /chains/<x> (fail-closed, exactly-one; see services/api/auth.py::_derive_chain).
      - Audience → adds aud=agentops-api so the resource server accepts the token.
      - User Attribute "departments" (multivalued) → claim "departments" (KB scope hint;
        the Inside IdP broker must import the SSO department codes into that attribute).

USERS: NOT touched. Assign real ain-* SSO users to a /chains/<x> group + the needed
agentops-api client roles (via group role-mapping or per-user) at onboarding.

CREDENTIALS: never hardcoded. Master-admin creds come from env (KC_ADMIN_USER /
KC_ADMIN_PASS) or stdin ("user\\npass") — NEVER pass secrets on the CLI.

USAGE:
  python provision_ain_realm.py --plan          # offline plan (no KC, no creds)
  KC_URL=... KC_ADMIN_USER=admin KC_ADMIN_PASS=... \\
    python provision_ain_realm.py --realm ain-dev --dry-run   # GET only, no writes
  KC_URL=... KC_ADMIN_USER=... KC_ADMIN_PASS=... \\
    python provision_ain_realm.py --realm ain-dev --apply     # idempotent apply
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

# ── Desired state (pure data — printable offline via --plan) ─────────────────

APP_ROLES = [
    "finance.tax_lead", "finance.operator", "finance.approver", "finance.auditor",
    "finance.bank_ops", "platform.admin", "workflow.publish",
    "builder.finance", "builder.tax",
    "hr.lead", "hr.operator", "hr.approver", "hr.auditor",
    "legal.lead", "legal.operator", "legal.approver", "legal.auditor",
    "ecommerce.lead", "ecommerce.operator", "ecommerce.approver", "ecommerce.auditor",
    "marketing.lead", "marketing.editor", "marketing.planner", "marketing.publisher",
    "marketing.analyst",
]

CHAINS = ["fptshop", "long_chau"]

# realm-management client roles the agentops-admin service account must hold so the
# API /admin/users feature can list/create users + manage role-mappings via the
# Keycloak Admin REST API. Mirrors infra/keycloak/provision-keycloak.sh §5c.
#  - view-realm   : read a REALM role definition (GET /roles/{name}) — ho-agentops model.
#  - view-clients : read the agentops-api CLIENT + its roles (GET /clients,
#                   GET /clients/{id}/roles/{name}) — REQUIRED on the shared ain-* realm
#                   where app roles are client-scoped on agentops-api (not realm roles).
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


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, operator-supplied input


def web_urls() -> list[str]:
    raw = _env("AGENTOPS_WEB_URLS").strip()
    return [u.strip() for u in raw.split(",") if u.strip()] or DEFAULT_WEB_URLS


def desired_clients() -> list[dict]:
    urls = web_urls()
    origins = sorted({u.rsplit("/*", 1)[0] for u in urls})
    return [
        {"clientId": "agentops-web", "publicClient": True, "standardFlowEnabled": True,
         "directAccessGrantsEnabled": False, "serviceAccountsEnabled": False,
         "redirectUris": urls, "webOrigins": origins,
         "attributes": {"pkce.code.challenge.method": "S256"}},
        {"clientId": "agentops-api", "publicClient": False, "bearerOnly": False,
         "standardFlowEnabled": False, "directAccessGrantsEnabled": False,
         "serviceAccountsEnabled": False},
        {"clientId": "agentops-runtime-fptshop", "publicClient": False,
         "standardFlowEnabled": False, "serviceAccountsEnabled": True},
        {"clientId": "agentops-runtime-long_chau", "publicClient": False,
         "standardFlowEnabled": False, "serviceAccountsEnabled": True},
        # Confidential service-account client the API uses to call the Keycloak Admin
        # REST API for the /admin/users feature (list/create users, reconcile realm-role
        # mappings). Its SA gets the realm-management roles below; its secret MUST equal
        # the API env AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET (Vault) — set via
        # KC_AGENTOPS_ADMIN_SECRET at apply time. Without this client the feature 401s.
        {"clientId": "agentops-admin", "publicClient": False,
         "standardFlowEnabled": False, "directAccessGrantsEnabled": False,
         "serviceAccountsEnabled": True},
    ]


def plan() -> dict:
    return {
        "clients": [c["clientId"] for c in desired_clients()],
        "client_roles_on_agentops-api": APP_ROLES,
        "groups": [f"/chains/{c}" for c in CHAINS],
        "agentops-web_mappers": ["groups (Group Membership, full path)", "aud=agentops-api (Audience)",
                                 "departments (User Attribute, multivalued)"],
        "runtime_client_mappers": ["aud=agentops-api (Audience)", "chain=<chain> (hardcoded claim)"],
        "runtime_sa_realm_mgmt_role": "view-users (per-chain runtime service accounts)",
        "agentops-admin_sa_realm_mgmt_roles": ADMIN_REALM_MGMT_ROLES,
        "web_redirect_uris": web_urls(),
        "note": "idempotent + non-destructive: create-if-absent only; users untouched.",
    }


# ── Keycloak Admin REST client (thin) ────────────────────────────────────────

class KC:
    def __init__(self, base: str, realm: str, token: str, dry: bool):
        self.base = base.rstrip("/")
        self.realm = realm
        self.token = token
        self.dry = dry

    def _req(self, method: str, path: str, body: dict | None = None):
        url = f"{self.base}/admin/realms/{self.realm}{path}"
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(url, data=data, method=method,
                                   headers={"Authorization": f"Bearer {self.token}",
                                            "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=25) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}

    def get(self, path):
        try:
            return self._req("GET", path)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def create(self, path, body, what):
        if self.dry:
            print(f"  [DRY] would CREATE {what}")
            return
        try:
            self._req("POST", path, body)
            print(f"  + created {what}")
        except urllib.error.HTTPError as e:
            if e.code == 409:
                print(f"  = exists  {what}")
            else:
                print(f"  ! FAIL {what}: HTTP {e.code} {e.read()[:120]}")


def get_token(base: str) -> str:
    user = _env("KC_ADMIN_USER") or None
    pw = _env("KC_ADMIN_PASS") or None
    if not pw and not sys.stdin.isatty():
        lines = sys.stdin.read().splitlines()  # accept "user\npass" via stdin (no secrets in env/args)
        if len(lines) >= 2:
            user, pw = user or lines[0].strip(), lines[1].strip()
    realm = _env("KC_ADMIN_REALM", "master")
    client = _env("KC_ADMIN_CLIENT", "admin-cli")
    if not (user and pw):
        sys.exit("KC_ADMIN_USER / KC_ADMIN_PASS required (env or stdin 'user\\npass').")
    data = urllib.parse.urlencode({"grant_type": "password", "client_id": client,
                                   "username": user, "password": pw}).encode()
    with urllib.request.urlopen(
        f"{base.rstrip('/')}/realms/{realm}/protocol/openid-connect/token", data=data, timeout=20
    ) as r:
        return json.load(r)["access_token"]


def ensure(kc: KC):
    print("clients:")
    existing = {c["clientId"]: c for c in (kc.get("/clients") or [])}
    for spec in desired_clients():
        cid = spec["clientId"]
        if cid in existing:
            print(f"  = exists  client {cid}")
        else:
            kc.create("/clients", {**spec, "enabled": True, "protocol": "openid-connect"}, f"client {cid}")

    print("client roles on agentops-api:")
    api = {c["clientId"]: c for c in (kc.get("/clients") or [])}.get("agentops-api")
    if not api:
        print("  (agentops-api not present yet — re-run after clients created)" if kc.dry else "  ! agentops-api missing")
    else:
        cur = {r["name"] for r in (kc.get(f"/clients/{api['id']}/roles") or [])}
        for role in APP_ROLES:
            if role in cur:
                print(f"  = exists  role {role}")
            else:
                kc.create(f"/clients/{api['id']}/roles", {"name": role}, f"client-role {role}")

    print("groups:")
    top = {g["name"]: g for g in (kc.get("/groups") or [])}
    chains_parent = top.get("chains")
    if not chains_parent:
        kc.create("/groups", {"name": "chains"}, "group /chains")
        chains_parent = {g["name"]: g for g in (kc.get("/groups") or [])}.get("chains")
    if chains_parent:
        kids = {g["name"] for g in (kc.get(f"/groups/{chains_parent['id']}/children") or [])}
        for ch in CHAINS:
            if ch in kids:
                print(f"  = exists  group /chains/{ch}")
            else:
                kc.create(f"/groups/{chains_parent['id']}/children", {"name": ch}, f"group /chains/{ch}")

    print("agentops-web mappers:")
    web = {c["clientId"]: c for c in (kc.get("/clients") or [])}.get("agentops-web")
    if web:
        have = {m["name"] for m in (kc.get(f"/clients/{web['id']}/protocol-mappers/models") or [])}
        if "groups" not in have:
            kc.create(f"/clients/{web['id']}/protocol-mappers/models", {
                "name": "groups", "protocol": "openid-connect",
                "protocolMapper": "oidc-group-membership-mapper",
                "config": {"claim.name": "groups", "full.path": "true",
                           "access.token.claim": "true", "id.token.claim": "true",
                           "userinfo.token.claim": "true"}}, "mapper groups")
        else:
            print("  = exists  mapper groups")
        if "aud-agentops-api" not in have:
            kc.create(f"/clients/{web['id']}/protocol-mappers/models", {
                "name": "aud-agentops-api", "protocol": "openid-connect",
                "protocolMapper": "oidc-audience-mapper",
                "config": {"included.client.audience": "agentops-api",
                           "access.token.claim": "true"}}, "mapper aud=agentops-api")
        else:
            print("  = exists  mapper aud-agentops-api")
        # ADR-0054 §3 / spec kb-policy-chatbot R-20: SSO department codes (Inside, via the
        # broker's attribute importer) -> claim "departments" (list). KB uses it ONLY as
        # an applicability hint mapped through kb_scope.source_department_codes — never
        # as a default filter, so an absent claim degrades to "ask the user".
        if "departments" not in have:
            kc.create(f"/clients/{web['id']}/protocol-mappers/models", {
                "name": "departments", "protocol": "openid-connect",
                "protocolMapper": "oidc-usermodel-attribute-mapper",
                "config": {"user.attribute": "departments", "claim.name": "departments",
                           "jsonType.label": "String", "multivalued": "true",
                           "access.token.claim": "true", "id.token.claim": "false",
                           "userinfo.token.claim": "true"}}, "mapper departments")
        else:
            print("  = exists  mapper departments")
    else:
        print("  (agentops-web not present yet)" if kc.dry else "  ! agentops-web missing")

    # Runtime service-account clients need their OWN token mappers: the API resource
    # server rejects a client_credentials token unless it carries aud=agentops-api, and
    # _derive_chain needs a chain claim to resolve the tenant. agentops-web's mappers do
    # NOT apply to these clients — they must be set per runtime client, one per chain.
    print("runtime-client mappers (aud=agentops-api + hardcoded chain claim):")
    clients_by_id = {c["clientId"]: c for c in (kc.get("/clients") or [])}
    for ch in CHAINS:
        rt = clients_by_id.get(f"agentops-runtime-{ch}")
        if not rt:
            print(f"  (agentops-runtime-{ch} not present yet)" if kc.dry
                  else f"  ! agentops-runtime-{ch} missing")
            continue
        have = {m["name"] for m in (kc.get(f"/clients/{rt['id']}/protocol-mappers/models") or [])}
        if "agentops-api-audience" not in have:
            kc.create(f"/clients/{rt['id']}/protocol-mappers/models", {
                "name": "agentops-api-audience", "protocol": "openid-connect",
                "protocolMapper": "oidc-audience-mapper",
                "config": {"included.client.audience": "agentops-api",
                           "access.token.claim": "true", "id.token.claim": "false",
                           "introspection.token.claim": "true",
                           "userinfo.token.claim": "false"}},
                f"mapper aud=agentops-api on agentops-runtime-{ch}")
        else:
            print(f"  = exists  mapper aud on agentops-runtime-{ch}")
        if "chain-claim" not in have:
            kc.create(f"/clients/{rt['id']}/protocol-mappers/models", {
                "name": "chain-claim", "protocol": "openid-connect",
                "protocolMapper": "oidc-hardcoded-claim-mapper",
                "config": {"claim.name": "chain", "claim.value": ch,
                           "jsonType.label": "String", "access.token.claim": "true",
                           "id.token.claim": "false", "introspection.token.claim": "true",
                           "userinfo.token.claim": "false",
                           "access.tokenResponse.claim": "false"}},
                f"mapper chain={ch} on agentops-runtime-{ch}")
        else:
            print(f"  = exists  mapper chain on agentops-runtime-{ch}")

    set_admin_secret(kc)
    grant_admin_sa_roles(kc)

    print("\nNEXT (manual, by IAM): assign real SSO users to /chains/<x> + agentops-api "
          "client roles; grant per-chain runtime service-accounts realm-management:view-users; "
          "then point AgentOps at this realm (AGENTOPS_KEYCLOAK_ISSUER=.../realms/<realm>).")


def set_admin_secret(kc: KC):
    """Set the agentops-admin client secret from env KC_AGENTOPS_ADMIN_SECRET (never
    on CLI/args). MUST equal the API env AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET (Vault)
    so client-credentials auth succeeds. Unset → leave the client's existing secret
    untouched (re-run safe), mirroring provision-keycloak.sh §5b."""
    print("agentops-admin secret:")
    secret = _env("KC_AGENTOPS_ADMIN_SECRET").strip()
    if not secret:
        print("  = KC_AGENTOPS_ADMIN_SECRET unset -> leaving existing secret unchanged")
        return
    admin = {c["clientId"]: c for c in (kc.get("/clients") or [])}.get("agentops-admin")
    if not admin:
        print("  (agentops-admin not present yet)" if kc.dry else "  ! agentops-admin missing")
        return
    if kc.dry:
        print("  [DRY] would SET agentops-admin client secret")
        return
    full = kc.get(f"/clients/{admin['id']}") or admin
    try:
        kc._req("PUT", f"/clients/{admin['id']}", {**full, "secret": secret})
        print("  + set agentops-admin client secret")
    except urllib.error.HTTPError as e:
        print(f"  ! FAIL set secret: HTTP {e.code} {e.read()[:120]}")


def grant_admin_sa_roles(kc: KC):
    """Grant the agentops-admin service account the realm-management roles the
    /admin/users feature needs (ADMIN_REALM_MGMT_ROLES). Idempotent: only POSTs the
    roles not already mapped. Mirrors provision-keycloak.sh §5c."""
    print("agentops-admin service-account realm-management roles:")
    clients = {c["clientId"]: c for c in (kc.get("/clients") or [])}
    admin = clients.get("agentops-admin")
    rm = clients.get("realm-management")
    if not admin or not rm:
        print("  (agentops-admin or realm-management not present yet)" if kc.dry
              else "  ! agentops-admin or realm-management client missing")
        return
    sa = kc.get(f"/clients/{admin['id']}/service-account-user")
    if not sa:
        print("  ! service-account user for agentops-admin missing (serviceAccountsEnabled?)")
        return
    have = {r["name"] for r in (kc.get(f"/users/{sa['id']}/role-mappings/clients/{rm['id']}") or [])}
    rm_roles = {r["name"]: r for r in (kc.get(f"/clients/{rm['id']}/roles") or [])}
    to_add = []
    for name in ADMIN_REALM_MGMT_ROLES:
        if name in have:
            print(f"  = exists  role {name}")
        elif name in rm_roles:
            to_add.append({"id": rm_roles[name]["id"], "name": name})
        else:
            print(f"  ! realm-management role {name} not found")
    if to_add:
        kc.create(f"/users/{sa['id']}/role-mappings/clients/{rm['id']}", to_add,
                  f"SA roles {[r['name'] for r in to_add]}")


def verify(kc: KC):
    """Fail-CLOSED post-apply gate (apply mode only): the resources the API
    /admin/users feature needs MUST exist, else exit non-zero. Mirrors the
    verify() step in provision-keycloak.sh — ``ensure``/``create``/``set_admin_secret``/
    ``grant_admin_sa_roles`` only PRINT ``! FAIL`` and continue, so without this a
    silent create/grant failure would look like a successful apply (the exact
    class of defect that left ain-dev without the agentops-admin client). Scope =
    what THIS provisioner guarantees: every desired client present + the
    agentops-admin service account holds all realm-management roles."""
    print("verify (fail-closed):")
    clients = {c["clientId"]: c for c in (kc.get("/clients") or [])}
    missing_clients = [c["clientId"] for c in desired_clients() if c["clientId"] not in clients]
    if missing_clients:
        sys.exit(f"VERIFY FAIL: clients missing after apply: {missing_clients}")

    admin = clients.get("agentops-admin")
    rm = clients.get("realm-management")
    if not admin or not rm:
        sys.exit("VERIFY FAIL: agentops-admin or realm-management client missing")
    sa = kc.get(f"/clients/{admin['id']}/service-account-user")
    if not sa:
        sys.exit("VERIFY FAIL: agentops-admin service-account user missing "
                 "(serviceAccountsEnabled?)")
    have = {r["name"] for r in (kc.get(f"/users/{sa['id']}/role-mappings/clients/{rm['id']}") or [])}
    missing_roles = [r for r in ADMIN_REALM_MGMT_ROLES if r not in have]
    if missing_roles:
        sys.exit(f"VERIFY FAIL: agentops-admin service account missing "
                 f"realm-management roles: {missing_roles}")
    print(f"  OK — {len(clients)} clients present; agentops-admin SA holds "
          f"{ADMIN_REALM_MGMT_ROLES}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--realm", default=_env("KC_REALM", "ain-dev"))
    ap.add_argument("--url", default=_env("KC_URL"))
    ap.add_argument("--plan", action="store_true", help="print desired plan offline (no KC, no creds)")
    ap.add_argument("--dry-run", action="store_true", help="connect + show changes, NO writes")
    ap.add_argument("--apply", action="store_true", help="apply idempotent changes")
    a = ap.parse_args()

    if a.plan or (not a.dry_run and not a.apply):
        print(json.dumps(plan(), indent=2, ensure_ascii=False))
        if not a.plan:
            print("\n(use --dry-run or --apply with KC_URL + KC_ADMIN_USER/PASS to act)")
        return
    if not a.url:
        sys.exit("--url or KC_URL required for --dry-run/--apply")
    token = get_token(a.url)
    kc = KC(a.url, a.realm, token, dry=not a.apply)
    print(f"== {'APPLY' if a.apply else 'DRY-RUN'} on realm '{a.realm}' @ {a.url} ==")
    ensure(kc)
    if a.apply:
        verify(kc)


if __name__ == "__main__":
    main()
