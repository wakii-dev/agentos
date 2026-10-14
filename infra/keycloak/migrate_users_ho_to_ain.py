#!/usr/bin/env python3
"""Migrate users ho-agentops → shared ain-* realm — idempotent, NON-DESTRUCTIVE.

Recreates every ho-agentops user in the target realm (default ain-dev) mapped to the
SHARED-realm model that provision_ain_realm.py established:
  • realm-role assignments  → agentops-api CLIENT-role assignments (only known app
    roles; ``default-roles-*`` and dev-only roles are skipped).
  • ``chain`` user-attribute → membership of the ``/chains/<chain>`` group.
  • profile (email / names / enabled / emailVerified) + other attributes copied.

PASSWORDS — READ THIS. The Keycloak admin REST API CANNOT read a user's password
hash, so passwords cannot be copied 1:1 via REST. This tool therefore sets a
TEMPORARY password (from env MIGRATE_TEMP_PASSWORD) and adds the UPDATE_PASSWORD
required action so each user sets their own on first login. Seed/role service
accounts (``--seed-users`` csv) can be given the shared dev password WITHOUT a forced
reset so automated tests keep working. To preserve original hashes instead, do a
realm export/import (kc.sh export --users) — out of scope here.

PREREQUISITE: run provision_ain_realm.py --apply FIRST (clients + agentops-api
client-roles + /chains/* groups must exist in the target realm).

CREDENTIALS: master-admin via env (KC_ADMIN_USER / KC_ADMIN_PASS) or stdin
("user\\npass"); temp password via env MIGRATE_TEMP_PASSWORD. Never on the CLI.

USAGE:
  KC_URL=... KC_ADMIN_USER=admin KC_ADMIN_PASS=... MIGRATE_TEMP_PASSWORD=... \\
    python migrate_users_ho_to_ain.py --source ho-agentops --target ain-dev --dry-run
  ... --apply
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

# App client-roles that exist on agentops-api (mirror provision_ain_realm.APP_ROLES).
APP_ROLES = {
    "finance.tax_lead", "finance.operator", "finance.approver", "finance.auditor",
    "finance.bank_ops", "platform.admin", "workflow.publish",
    "builder.finance", "builder.tax",
    "hr.lead", "hr.operator", "hr.approver", "hr.auditor",
    "legal.lead", "legal.operator", "legal.approver", "legal.auditor",
    "ecommerce.lead", "ecommerce.operator", "ecommerce.approver", "ecommerce.auditor",
    "marketing.lead", "marketing.editor", "marketing.planner", "marketing.publisher",
    "marketing.analyst",
}
API_CLIENT = "agentops-api"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, operator-supplied input


class KC:
    def __init__(self, base, token):
        self.base = base.rstrip("/")
        self.token = token

    def _req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method,
                                   headers={"Authorization": "Bearer " + self.token,
                                            "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}

    def get(self, path):
        try:
            return self._req("GET", path)
        except urllib.error.HTTPError as e:
            return None if e.code == 404 else (_ for _ in ()).throw(e)


def token(base):
    user = _env("KC_ADMIN_USER") or None
    pw = _env("KC_ADMIN_PASS") or None
    if not pw and not sys.stdin.isatty():
        lines = sys.stdin.read().splitlines()
        if len(lines) >= 2:
            user, pw = user or lines[0].strip(), lines[1].strip()
    realm = _env("KC_ADMIN_REALM", "master")
    if not (user and pw):
        sys.exit("KC_ADMIN_USER / KC_ADMIN_PASS required (env or stdin).")
    d = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli",
                                "username": user, "password": pw}).encode()
    with urllib.request.urlopen(f"{base.rstrip('/')}/realms/{realm}/protocol/openid-connect/token",
                                data=d, timeout=20) as r:
        return json.load(r)["access_token"]


def _load_creds(paths):
    """username → [CredentialRepresentation] from Keycloak realm/user export JSON(s).
    Passes credentials through AS-IS: plaintext (``value``, repo seed export) OR hashed
    (``secretData``/``credentialData``, from ``kc.sh export --users``). Both are accepted
    by ``POST /users`` → the user keeps their ORIGINAL password, no reset."""
    cmap = {}
    for path in paths:
        if not path or not os.path.exists(path):
            continue
        try:
            data = json.load(open(path))
        except Exception:
            continue
        users = data.get("users") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        for u in users or []:
            creds = [c for c in (u.get("credentials") or []) if c.get("type") == "password"]
            if u.get("username") and creds:
                # temporary=False so it is NOT a forced-reset credential
                cmap[u["username"]] = [{**c, "temporary": False} for c in creds]
    return cmap


def migrate(kc, source, target, temp_pw, creds_map, apply):
    tag = "APPLY" if apply else "DRY-RUN"
    src_users = kc.get(f"/admin/realms/{source}/users?max=1000") or []
    print(f"== {tag}: migrate {len(src_users)} users  {source} → {target} ==")

    api = next((c for c in (kc.get(f"/admin/realms/{target}/clients?clientId={API_CLIENT}") or [])
                if c["clientId"] == API_CLIENT), None)
    api_roles = {}
    if api:
        api_roles = {r["name"]: r for r in (kc.get(f"/admin/realms/{target}/clients/{api['id']}/roles") or [])}
    else:
        print(f"  ! target client {API_CLIENT} missing — run provision_ain_realm.py --apply first")
    chains_parent = next((g for g in (kc.get(f"/admin/realms/{target}/groups?search=chains") or [])
                          if g["name"] == "chains"), None)
    chain_gid = {}
    if chains_parent:
        for g in (kc.get(f"/admin/realms/{target}/groups/{chains_parent['id']}/children") or []):
            chain_gid[g["name"]] = g["id"]
    else:
        print("  ! target group /chains missing — run provision_ain_realm.py --apply first")

    created = skipped = reset = kept = 0
    report = []  # (username, password, chain, roles, must_reset)
    for su in src_users:
        uname = su.get("username")
        attrs = su.get("attributes") or {}
        chain = (attrs.get("chain") or ["-"])[0]
        src_roles = {r["name"] for r in (kc.get(f"/admin/realms/{source}/users/{su['id']}/role-mappings/realm") or [])}
        app_roles = sorted(src_roles & APP_ROLES)
        has_creds = uname in creds_map

        exists = kc.get(f"/admin/realms/{target}/users?username={urllib.parse.quote(uname)}&exact=true") or []
        if exists:
            print(f"  = exists  {uname} (skip — already in {target})"); skipped += 1; continue

        # seed accounts with a known credential keep it (no reset); everyone else gets a
        # fresh per-user temporary password + forced reset on first login.
        if has_creds:
            pw = next((c.get("value") for c in creds_map[uname] if c.get("value")), "(existing password)")
            reset_req = False; kept += 1
        else:
            pw = secrets.token_urlsafe(9); reset_req = True; reset += 1
        print(f"  + {uname:22s} chain={chain:9s} roles={app_roles or '-'}  [{'keep pw' if has_creds else 'temp pw + reset'}]")
        report.append((uname, pw, chain, ",".join(app_roles) or "-", "yes" if reset_req else "no"))
        if not apply:
            created += 1; continue

        body = {"username": uname, "enabled": su.get("enabled", True),
                "email": su.get("email"), "firstName": su.get("firstName"),
                "lastName": su.get("lastName"), "emailVerified": su.get("emailVerified", False),
                "attributes": {k: v for k, v in attrs.items()},
                "requiredActions": [] if has_creds else ["UPDATE_PASSWORD"]}
        if has_creds:
            body["credentials"] = creds_map[uname]
        try:
            kc._req("POST", f"/admin/realms/{target}/users", {k: v for k, v in body.items() if v is not None})
        except urllib.error.HTTPError as e:
            print(f"    ! create failed: {e.code} {e.read()[:100]}"); continue
        nu = (kc.get(f"/admin/realms/{target}/users?username={urllib.parse.quote(uname)}&exact=true") or [])
        if not nu:
            print("    ! created but not found; skip role/group"); continue
        uid = nu[0]["id"]
        if not has_creds:
            kc._req("PUT", f"/admin/realms/{target}/users/{uid}/reset-password",
                    {"type": "password", "value": pw, "temporary": True})
        if chain in chain_gid:
            kc._req("PUT", f"/admin/realms/{target}/users/{uid}/groups/{chain_gid[chain]}", {})
        elif chain != "-":
            print(f"    ! chain group /chains/{chain} missing (skip group)")
        to_add = [api_roles[r] for r in app_roles if r in api_roles]
        if to_add and api:
            kc._req("POST", f"/admin/realms/{target}/users/{uid}/role-mappings/clients/{api['id']}",
                    [{"id": r["id"], "name": r["name"]} for r in to_add])
        created += 1

    print(f"\n{tag} summary: {created} to-create ({kept} keep-password, {reset} temp+reset), "
          f"{skipped} already-exist.")
    print("\n===== CREDENTIAL LIST — username | password | chain | roles | must_reset =====")
    for (un, pw, ch, rl, rr) in report:
        print(f"{un}\t{pw}\t{ch}\t{rl}\t{rr}")
    print("===== END LIST =====")
    if reset:
        print(f"\nNote: {reset} users have a one-time TEMP password (must_reset=yes) — they change it on "
              "first login. To skip that, migrate them via a kc.sh export (hashed creds) via --creds-export.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=_env("KC_SOURCE_REALM", "ho-agentops"))
    ap.add_argument("--target", default=_env("KC_REALM", "ain-dev"))
    ap.add_argument("--url", default=_env("KC_URL"))
    ap.add_argument("--creds-export", default=_env("MIGRATE_CREDS_EXPORT",
                    "infra/keycloak/realm-export.json"),
                    help="csv of KC export JSON(s) carrying credentials (plaintext seed / kc.sh "
                         "hashes) → those users migrate with NO reset. Default = repo seed export.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    if not (a.dry_run or a.apply):
        sys.exit("use --dry-run or --apply")
    if not a.url:
        sys.exit("--url or KC_URL required")
    creds_map = _load_creds([p.strip() for p in a.creds_export.split(",") if p.strip()])
    kc = KC(a.url, token(a.url))
    migrate(kc, a.source, a.target, "", creds_map, a.apply)


if __name__ == "__main__":
    main()
