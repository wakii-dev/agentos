#!/usr/bin/env python3
"""ONE-SHOT: copy v2 client-role assignments ``agentops-api`` → v3 ``agentos-api``.

Spec ``docs/specs/v3-identity-access-layer.html`` R-3 / D-5 (identity half of the
ADR-0069 §4 ETL). In the SHARED realm (default ``ain-dev``) both apps are clients; this
tool reads every client-role assignment of client ``agentops-api`` — per USER and per
GROUP (incl. subgroups) — and assigns the same-named role on client ``agentos-api``.

ONE-SHOT (OQ-2, decided by B): v2 is being closed, so IT runs this once at cutover.
It is still IDEMPOTENT (a second ``--apply`` reports ``to_assign = 0``) and dry-run first.

Rules:
  • Valid target roles = ``services.api.auth.VALID_ROLES - IMPLICIT_ROLES`` (one source,
    no copied list). A v2 role outside that set ⇒ ``UNKNOWN`` line, never assigned;
    the run exits 2 when ``unknown > 0``.
  • ``platform.admin`` is per-user only (OQ-4): a GROUP assignment of it is NOT copied —
    it is reported as a ``WARNING`` line for B to review separately (counted ``skipped``).
  • A valid role missing on ``agentos-api`` ⇒ ``skipped`` (run provision_ain_realm.py
    --apply first); the run exits 3.
  • NEVER removes anything: the HTTP layer only allows GET and POST (role-mappings add).
  • Realm guard: only ``ain-dev`` unless ``--allow-realm <realm>`` is given.
  • Keycloak URL must be explicit (``--url`` / env ``KC_URL``) — no default.
  • Credentials: master-admin via env (KC_ADMIN_USER / KC_ADMIN_PASS) or stdin
    ("user\\npass"). Never on the CLI, never printed.

USAGE (IT, ain-dev):
  KC_URL=https://<keycloak> KC_ADMIN_USER=... KC_ADMIN_PASS=... \\
    python infra/keycloak/migrate_client_roles_v2_to_v3.py --realm ain-dev --dry-run
  ... --realm ain-dev --apply
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SOURCE_CLIENT = "agentops-api"
TARGET_CLIENT = "agentos-api"
DEFAULT_REALM = "ain-dev"
PER_USER_ONLY_ROLES = frozenset({"platform.admin"})  # OQ-4: never copied from a group
PAGE = 100
_ALLOWED_METHODS = frozenset({"GET", "POST"})  # never DELETE/PUT — tool is add-only

EXIT_UNKNOWN = 2
EXIT_TARGET_MISSING = 3


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, operator-supplied input


def valid_target_roles() -> frozenset[str]:
    """``VALID_ROLES - IMPLICIT_ROLES`` from the API — the single role inventory."""
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)
    from services.api import auth  # noqa: PLC0415 — repo-root import for a standalone CLI

    return frozenset(auth.VALID_ROLES - auth.IMPLICIT_ROLES)


# ── HTTP layer (add-only) ────────────────────────────────────────────────────

class UrllibTransport:
    """Real transport. ``send`` returns the raw response body."""

    def send(self, method: str, url: str, data: bytes | None, headers: dict) -> bytes:
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()


class KC:
    """Thin Keycloak admin REST client for ONE realm; refuses any method but GET/POST.

    ``renew`` (optional) mints a fresh admin token: the master-realm ``admin-cli``
    access token lives 60 s by default, and this tool walks EVERY user of a shared
    realm, so a long run outlives it. A 401 renews ONCE and retries the same call;
    a second 401 propagates (fail loud — wrong credentials / revoked admin)."""

    def __init__(self, base: str, realm: str, transport, token: str, renew=None):
        self.base = base.rstrip("/")
        self.realm = realm
        self.transport = transport
        self.token = token
        self._renew = renew

    def _send(self, method: str, url: str, data):
        return self.transport.send(method, url, data, {
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})

    def _req(self, method: str, path: str, body=None):
        if method not in _ALLOWED_METHODS:
            raise RuntimeError(f"refused HTTP {method}: this tool never removes or overwrites")
        url = f"{self.base}/admin/realms/{urllib.parse.quote(self.realm)}{path}"
        data = json.dumps(body).encode() if body is not None else None
        try:
            raw = self._send(method, url, data)
        except urllib.error.HTTPError as exc:
            if exc.code != 401 or self._renew is None:
                raise
            self.token = self._renew()
            raw = self._send(method, url, data)
        return json.loads(raw) if raw else None

    def get(self, path: str):
        return self._req("GET", path)

    def post(self, path: str, body):
        return self._req("POST", path, body)

    def paged(self, path: str) -> list:
        sep = "&" if "?" in path else "?"
        out: list = []
        first = 0
        while True:
            page = self.get(f"{path}{sep}first={first}&max={PAGE}") or []
            out.extend(page)
            if len(page) < PAGE:
                return out
            first += PAGE


def read_credentials() -> tuple[str, str]:
    """Master-admin credentials from env or stdin — read ONCE (stdin cannot be re-read
    when the token is renewed mid-run). Never from the CLI, never printed."""
    user = _env("KC_ADMIN_USER") or None
    pw = _env("KC_ADMIN_PASS") or None
    if not pw and not sys.stdin.isatty():
        lines = sys.stdin.read().splitlines()
        if len(lines) >= 2:
            user, pw = user or lines[0].strip(), lines[1].strip()
    if not (user and pw):
        sys.exit("KC_ADMIN_USER / KC_ADMIN_PASS required (env or stdin 'user\\npass').")
    return user, pw


def get_token(base: str, transport, creds: tuple[str, str]) -> str:
    user, pw = creds
    realm = _env("KC_ADMIN_REALM", "master")
    data = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli",
                                   "username": user, "password": pw}).encode()
    raw = transport.send("POST", f"{base.rstrip('/')}/realms/{realm}/protocol/openid-connect/token",
                         data, {"Content-Type": "application/x-www-form-urlencoded"})
    return json.loads(raw)["access_token"]


# ── Migration ────────────────────────────────────────────────────────────────

def _client_id(kc: KC, client_id: str) -> str:
    found = [c for c in (kc.get(f"/clients?clientId={urllib.parse.quote(client_id)}") or [])
             if c.get("clientId") == client_id]
    if not found:
        sys.exit(f"client {client_id!r} not found in realm {kc.realm!r}")
    return found[0]["id"]


def _all_groups(kc: KC) -> list[dict]:
    """Every group incl. nested subgroups (paginated at each level)."""
    out: list[dict] = []
    stack = list(kc.paged("/groups?briefRepresentation=true"))
    while stack:
        g = stack.pop(0)
        out.append(g)
        stack.extend(kc.paged(f"/groups/{g['id']}/children?briefRepresentation=true"))
    return out


def _principals(kc: KC):
    for u in kc.paged("/users?briefRepresentation=true"):
        yield "user", u["id"], u.get("username") or u["id"]
    for g in _all_groups(kc):
        yield "group", g["id"], g.get("path") or g.get("name") or g["id"]


def migrate(kc: KC, valid_roles: frozenset[str], apply: bool) -> int:
    src_id = _client_id(kc, SOURCE_CLIENT)
    tgt_id = _client_id(kc, TARGET_CLIENT)
    tgt_roles = {r["name"]: r for r in kc.paged(f"/clients/{tgt_id}/roles?briefRepresentation=true")}
    tag = "APPLY" if apply else "DRY-RUN"
    print(f"== {tag} (one-shot): {SOURCE_CLIENT} → {TARGET_CLIENT} in realm {kc.realm} ==")
    print(f"{'TYPE':6} {'NAME':40} {'ROLE':24} ACTION")
    totals = {"to_assign": 0, "already": 0, "unknown": 0, "skipped": 0}
    target_missing = 0
    warnings: list[str] = []
    for ptype, pid, pname in _principals(kc):
        base = f"/{ptype}s/{pid}/role-mappings/clients"
        src = {r["name"] for r in (kc.get(f"{base}/{src_id}") or [])}
        if not src:
            continue
        have = {r["name"] for r in (kc.get(f"{base}/{tgt_id}") or [])}
        to_add = []
        for role in sorted(src):
            if role not in valid_roles:
                action, key = "UNKNOWN", "unknown"
            elif ptype == "group" and role in PER_USER_ONLY_ROLES:
                action, key = "skipped (per-user only, OQ-4)", "skipped"
                warnings.append(f"WARNING group {pname} holds {role} on {SOURCE_CLIENT} — "
                                "NOT copied (per-user only); B to review separately")
            elif role in have:
                action, key = "already", "already"
            elif role not in tgt_roles:
                action, key = f"skipped (missing on {TARGET_CLIENT})", "skipped"
                target_missing += 1
            else:
                action, key = "assign", "to_assign"
                to_add.append(tgt_roles[role])
            totals[key] += 1
            print(f"{ptype:6} {pname:40} {role:24} {action}")
        if apply and to_add:
            kc.post(f"{base}/{tgt_id}", [{"id": r["id"], "name": r["name"]} for r in to_add])
    for w in warnings:
        print(w)
    print(f"\n{tag} totals: " + " ".join(f"{k}={v}" for k, v in totals.items()))
    if apply and totals["to_assign"]:
        print(f"assigned {totals['to_assign']} role(s); a re-run must report to_assign=0")
    if totals["unknown"]:
        print(f"UNKNOWN: {totals['unknown']} assignment(s) name a role outside VALID_ROLES "
              "— never assigned; review with B.")
        return EXIT_UNKNOWN
    if target_missing:
        print(f"{target_missing} role(s) missing on {TARGET_CLIENT} — run "
              "provision_ain_realm.py --apply first, then re-run.")
        return EXIT_TARGET_MISSING
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=f"ONE-SHOT (OQ-2) copy of {SOURCE_CLIENT} client-role assignments "
                    f"(users + groups) to {TARGET_CLIENT}. Idempotent, add-only, never removes.",
        epilog="One-shot tool for the v2→v3 cutover (v2 is being closed). Credentials only "
               "via env KC_ADMIN_USER/KC_ADMIN_PASS or stdin 'user\\npass'. Exit 2 = UNKNOWN "
               "roles, 3 = role missing on target client.")
    ap.add_argument("--realm", default=_env("KC_REALM", DEFAULT_REALM))
    ap.add_argument("--allow-realm", action="append", default=[],
                    help=f"permit a realm other than {DEFAULT_REALM} (repeatable)")
    ap.add_argument("--url", default=_env("KC_URL"), help="Keycloak base URL (or env KC_URL)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="report only (default)")
    mode.add_argument("--apply", action="store_true", help="assign the to_assign roles")
    return ap


def main(argv: list[str] | None = None, transport=None) -> int:
    a = build_parser().parse_args(argv)
    if a.realm not in {DEFAULT_REALM, *a.allow_realm}:
        sys.exit(f"realm {a.realm!r} not allowed — pass --allow-realm {a.realm} to confirm")
    if not a.url:
        sys.exit("--url or KC_URL required (no default Keycloak)")
    transport = transport or UrllibTransport()
    valid = valid_target_roles()
    creds = read_credentials()
    kc = KC(a.url, a.realm, transport, get_token(a.url, transport, creds),
            renew=lambda: get_token(a.url, transport, creds))
    return migrate(kc, valid, apply=bool(a.apply))


if __name__ == "__main__":
    sys.exit(main())
