#!/usr/bin/env python3
"""seed-local-users.py — LOCAL-ONLY demo users for an in-cluster realm ``agentos``.
Dev EKS has no in-cluster Keycloak (CI realm, dev-env-eks R-9): fails loud there — GitLab #1594.

TD-0424. The realm template ships ``users: []`` on purpose, so a fresh in-cluster realm
cannot log in; this CLONES v2's demo roster into the LOCAL sandbox (B 2026-10-15).
Rationale, account table and gotchas: ``infra/keycloak/README.md`` §(a-v3).

SOURCE OF TRUTH = ``infra/keycloak/realm-export.json`` (the v2 local export in this
repo): username / email / names / realm roles / groups / ``chain`` + ``departments``
come from there — nothing is invented. Role names and attribute keys pass through
``contracts/naming-map.json`` so a future v2→v3 rename is applied, not drifted.

HUMANS ONLY — ``worker_id`` (service-principal identity) is REFUSED on seeded users:
``auth_claims._principal_kind`` would reclassify such a human as ``service``.
TENANT (TD-0628): each user joins exactly one ``/chains/<chain>`` group (its ``chain``
attribute); human tokens get their tenant ONLY from that group (``_chain_groups.py``).

HARD GUARDS, fail-closed before any write (v2 is LIVE on this machine): context must
be allowlisted (``_sandbox_targets.py``: ``eks-agentos-dev``) and resolve to its cluster; no
context/namespace/realm may
contain ``agentops``; the Keycloak URL must be this script's OWN port-forward to
``svc/keycloak -n agentos-infra`` or an explicit ``--url`` on
``*.agentos-infra.svc.cluster.local`` / ``agentos.test`` (loopback is REFUSED). Admin
password from env ``KC_ADMIN_PASS`` or the ``keycloak`` Secret — never printed.

USAGE  python3 infra/keycloak/seed-local-users.py [--dry-run | --apply]
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from _chain_groups import (HUMAN_CLIENTS, chain_of, ensure_chain_groups,  # sibling module
                           ensure_groups_mapper, sync_user_chain, user_chain_paths)
import _sandbox_targets  # noqa: E402  sibling: the ONE context allowlist (spec dev-env-eks)
from _seed_passwords import load_password_file  # noqa: E402  sibling (spec dev-env-eks)

# ── Sandbox coordinates (must match infra/helm/bootstrap/install-all.sh) ─────
KUBE_CONTEXT = "eks-agentos-dev"
INFRA_NS = "agentos-infra"
KC_SERVICE = "svc/keycloak"
KC_SECRET = "keycloak"              # Secret holding `admin-password`
KC_ADMIN_USER_DEFAULT = "admin"
DEFAULT_REALM = "agentos"
DEFAULT_PASSWORD = "demo"           # LOCAL dev credential, same roster as v2
BANNED_TOKEN = "agentops"           # v2 — never touch it from here
#: Hosts an explicit --url may use. Loopback is deliberately absent: a tunnel we did
#: not open ourselves is unverifiable, so it is refused.
ALLOWED_URL_HOSTS = ("agentos.test",)
ALLOWED_URL_SUFFIX = "." + INFRA_NS + ".svc.cluster.local"
#: Attribute keys a HUMAN seed user may never carry (service-principal identity).
FORBIDDEN_USER_ATTRS = ("worker_id", "worker-id")
#: User-profile policy: `chain`/`departments` persist and admins edit them; users cannot
#: (TD-0628 — a self-editable attribute must never decide anything). See below.
UNMANAGED_POLICY = "ADMIN_EDIT"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE_DEFAULT = os.path.join(REPO_ROOT, "infra", "keycloak", "realm-export.json")
NAMING_MAP_DEFAULT = os.path.join(REPO_ROOT, "contracts", "naming-map.json")


def _env(name: str, default: str = "") -> str:
    # Ops CLI, operator-supplied input — same posture as provision_ain_realm.py.
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, not services config


def log(msg: str) -> None:
    print("[seed-local-users] " + msg)


def fail(msg: str) -> "None":
    print("[seed-local-users] \u2717 " + msg, file=sys.stderr)
    raise SystemExit(1)


# ── 1. Guards ───────────────────────────────────────────────────────────────
def assert_target_sandbox(context: str, namespace: str, realm: str) -> None:
    """Refuse to run anywhere but the AgentOS v3 sandbox (dev EKS, _sandbox_targets)."""
    for label, value in (("context", context), ("namespace", namespace), ("realm", realm)):
        if BANNED_TOKEN in value:
            fail("refusing: %s=%r contains %r (AgentOS v2 is live — never seed into it)"
                 % (label, value, BANNED_TOKEN))
    if realm in ("master", "ho-agentops"):
        fail("refusing: realm %r is not a v3 sandbox realm" % realm)
    reason = _sandbox_targets.context_error(context)
    if reason:
        fail("refusing: " + reason)
    log("guard OK — context=%s cluster=%s ns=%s realm=%s"
        % (context, _sandbox_targets.expected_cluster(context), namespace, realm))


def assert_url_in_sandbox(url: str) -> None:
    """An explicitly passed Keycloak URL must provably belong to this sandbox."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if BANNED_TOKEN in host:
        fail("refusing: --url host %r contains %r (v2)" % (host, BANNED_TOKEN))
    if host in ALLOWED_URL_HOSTS or host.endswith(ALLOWED_URL_SUFFIX):
        log("guard OK — Keycloak URL host=%s (in sandbox)" % host)
        return
    fail("refusing: --url host %r is not in the sandbox. Allowed: %s or *%s. "
         "Omit --url to use this script's own port-forward to %s -n %s."
         % (host, ", ".join(ALLOWED_URL_HOSTS), ALLOWED_URL_SUFFIX, KC_SERVICE, INFRA_NS))


# ── 2. Port-forward (default transport) ─────────────────────────────────────
class PortForward(object):
    """kubectl port-forward to svc/keycloak in agentos-infra, pinned to the context.

    The loopback URL is trustworthy BECAUSE we opened the tunnel ourselves against a
    context/cluster the guard already validated (an operator-supplied loopback URL is
    refused — see assert_url_in_sandbox)."""

    def __init__(self, context: str, namespace: str, port: int = 0):
        self.context, self.namespace, self.proc = context, namespace, None
        if not port:                      # ask the OS for a free local port
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()
        self.port = port

    @property
    def base(self) -> str:
        return "http://127.0.0.1:%d" % self.port

    def __enter__(self):
        self.proc = subprocess.Popen(
            ["kubectl", "--context", self.context, "port-forward",
             "-n", self.namespace, KC_SERVICE, "%d:80" % self.port],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        log("port-forward %s -n %s -> %s" % (KC_SERVICE, self.namespace, self.base))
        return self

    def wait_ready(self, realm: str, timeout: float = 60.0) -> None:
        deadline = time.time() + timeout
        last = ""
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                err = self.proc.stderr.read().decode("utf-8", "replace") if self.proc.stderr else ""
                fail("port-forward died: " + err.strip()[:300])
            try:
                with urllib.request.urlopen(self.base + "/realms/" + realm, timeout=5) as resp:
                    if resp.status == 200:
                        return
            except Exception as exc:                       # noqa: BLE001 - retry loop
                last = "%s: %s" % (type(exc).__name__, exc)
            time.sleep(1.0)
        fail("Keycloak realm %r not reachable through the port-forward after %.0fs (%s)"
             % (realm, timeout, last))

    def __exit__(self, *_exc):
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except Exception:                              # noqa: BLE001 - best effort
                self.proc.kill()
        return False


# ── 3. Keycloak Admin REST client ───────────────────────────────────────────
class KC(object):
    def __init__(self, base: str, token: str):
        self.base = base.rstrip("/")
        self._token = token

    def req(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={"Authorization": "Bearer " + self._token,
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:200].decode("utf-8", "replace")
            fail("%s %s -> HTTP %d %s" % (method, path, exc.code, detail))

    def get(self, path):
        return self.req("GET", path)


def admin_token(base: str, context: str, namespace: str) -> str:
    """admin-cli password grant. The password is read from env or the cluster Secret
    and is NEVER printed (only its presence is reported)."""
    user = _env("KC_ADMIN_USER", KC_ADMIN_USER_DEFAULT)
    password = _env("KC_ADMIN_PASS")
    source = "env KC_ADMIN_PASS"
    if not password:
        out = subprocess.run(
            ["kubectl", "--context", context, "get", "secret", KC_SECRET, "-n", namespace,
             "-o", "jsonpath={.data.admin-password}"], capture_output=True, text=True)
        if out.returncode != 0 or not out.stdout.strip():
            fail("admin password unavailable: set KC_ADMIN_PASS, or ensure Secret %r "
                 "exists in ns %s (kubectl said: %s)" % (KC_SECRET, namespace, out.stderr.strip()))
        import base64
        password = base64.b64decode(out.stdout.strip()).decode()
        source = "cluster Secret %s/%s" % (namespace, KC_SECRET)
    log("admin credential: user=%s, password from %s (value not printed)" % (user, source))
    payload = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli",
                                      "username": user, "password": password}).encode()
    url = base.rstrip("/") + "/realms/master/protocol/openid-connect/token"
    try:
        with urllib.request.urlopen(url, data=payload, timeout=20) as resp:
            token = json.load(resp).get("access_token", "")
    except urllib.error.HTTPError as exc:
        # Deliberately NOT echoing the response body on the credential path.
        fail("admin token request failed: HTTP %d (check KC_ADMIN_USER/KC_ADMIN_PASS)" % exc.code)
    if not token:
        fail("admin token response carried no access_token")
    return token


# ── 4. Source roster + naming map ───────────────────────────────────────────
def load_rename_map(path: str) -> dict:
    """v2→v3 renames that could touch a realm ROLE name or a user ATTRIBUTE key: the
    JWT-claim map plus whole-token snake identifiers. Resolves to nothing today (the
    map renames no role and no user attribute) — present so a later rename lands."""
    if not os.path.exists(path):
        log("naming-map not found at %s — proceeding with no renames (unverified)" % path)
        return {}
    doc = json.load(open(path))
    out = {}
    for old, new in (doc.get("jwt_claims") or {}).items():
        out[old] = new
    for row in doc.get("identifiers") or []:
        if row.get("match") == "snake" and row.get("scope") in ("all", "py"):
            out.setdefault(row.get("old"), row.get("new"))
    return {k: v for k, v in out.items() if k and v}


def rename(name: str, rmap: dict, applied: list) -> str:
    """Whole-name lookup (role names + attribute keys are whole identifiers)."""
    new = rmap.get(name) or name
    if new != name:
        applied.append("%s -> %s" % (name, new))
    return new


def load_source_users(path: str, rmap: dict, applied: list) -> list:
    """Humans from the v2 realm export. Service principals are skipped; the
    ``worker_id`` attribute is refused (humans are not service principals)."""
    doc = json.load(open(path))
    users = []
    for raw in doc.get("users") or []:
        username = (raw.get("username") or "").strip()
        if not username:
            continue
        if raw.get("serviceAccountClientId") or username.startswith("service-account-"):
            log("skip %s (service principal — Keycloak owns it)" % username)
            continue
        if not (raw.get("firstName") and raw.get("lastName")):
            # TD-0211: Keycloak's declarative user profile reports "Account is not
            # fully set up" and ROPC returns invalid_grant without both names.
            fail("source user %r has no firstName/lastName — it could not log in. "
                 "Fix %s instead of seeding a broken account." % (username, path))
        attrs = {}
        for key, value in (raw.get("attributes") or {}).items():
            key = rename(key, rmap, applied)
            if key in FORBIDDEN_USER_ATTRS:
                log("drop attribute %r from %s (service-principal identity, not a human's)"
                    % (key, username))
                continue
            attrs[key] = value if isinstance(value, list) else [value]
        roles = sorted({rename(r, rmap, applied) for r in (raw.get("realmRoles") or [])})
        groups = sorted({rename(g, rmap, applied) for g in (raw.get("groups") or [])})
        users.append({"username": username, "email": raw.get("email") or "",
                      "firstName": raw["firstName"], "lastName": raw["lastName"],
                      "enabled": bool(raw.get("enabled", True)),
                      "attributes": attrs, "realmRoles": roles, "groups": groups})
    if not users:
        fail("no human users found in %s" % path)
    return users


# ── 5. Upsert ───────────────────────────────────────────────────────────────
def ensure_unmanaged_attributes(kc: KC, realm: str, apply: bool) -> None:
    """PRECONDITION: the declarative user profile must allow UNMANAGED attributes, or
    Keycloak 26 SILENTLY DROPS ``chain``/``departments`` on write (measured on 26.3.3).
    The realm ATTRIBUTE ``kc.user.profile.config`` is not what 26 reads (it reads the
    ``declarative-user-profile`` component), so this reconciles ``GET``/``PUT
    /admin/realms/{realm}/users/profile`` (``UPConfig.unmanagedAttributePolicy``; Context7
    ``/keycloak/keycloak`` 26.x), keeping the managed definitions. ``ADMIN_EDIT``
    (TD-0628): admin REST writes, end-user contexts cannot; protocol mappers read the
    stored UserModel attribute regardless. Idempotent; fail-loud. PROD: TD-0425.
    """
    path = "/admin/realms/%s/users/profile" % realm
    config = kc.get(path) or {}
    current = config.get("unmanagedAttributePolicy")
    if current == UNMANAGED_POLICY:
        log("user-profile unmanagedAttributePolicy already %s" % UNMANAGED_POLICY)
        return
    if not apply:
        log("  dry/profile unmanagedAttributePolicy %r -> %s (else chain/departments are dropped)"
            % (current, UNMANAGED_POLICY))
        return
    config["unmanagedAttributePolicy"] = UNMANAGED_POLICY
    kc.req("PUT", path, config)
    after = (kc.get(path) or {}).get("unmanagedAttributePolicy")
    if after != UNMANAGED_POLICY:
        fail("unmanagedAttributePolicy is %r after PUT, expected %s — chain/departments "
             "would be silently dropped" % (after, UNMANAGED_POLICY))
    log("user-profile unmanagedAttributePolicy %r -> %s (chain/departments now persist)"
        % (current, UNMANAGED_POLICY))


def realm_catalog(kc: KC, realm: str) -> tuple:
    """The realm's roles and groups, keyed by name (one read each)."""
    roles = {r["name"]: r for r in (kc.get("/admin/realms/%s/roles?max=500" % realm) or [])}
    groups = {g["name"]: g for g in (kc.get("/admin/realms/%s/groups?max=500" % realm) or [])}
    return roles, groups


def find_user(kc: KC, realm: str, username: str):
    hits = kc.get("/admin/realms/%s/users?username=%s&exact=true"
                  % (realm, urllib.parse.quote(username))) or []
    return hits[0] if hits else None


def upsert_user(kc: KC, realm: str, spec: dict, roles: dict, groups: dict,
                password: str, apply: bool, chain_ids: dict) -> str:
    username = spec["username"]
    missing_roles = [r for r in spec["realmRoles"] if r not in roles]
    missing_groups = [g for g in spec["groups"] if g not in groups]
    if missing_roles or missing_groups:
        # Fail loud: silently dropping a role would seed an under-privileged account
        # that fails later, far from the cause.
        fail("realm %s is missing role(s) %s / group(s) %s needed by %s — provision the "
             "realm first (infra/helm/bootstrap/install-all.sh)"
             % (realm, missing_roles or "-", missing_groups or "-", username))
    existing = find_user(kc, realm, username)
    body = {"username": username, "enabled": spec["enabled"], "email": spec["email"],
            "firstName": spec["firstName"], "lastName": spec["lastName"],
            # No SMTP in kind: an unverified email would block login the moment the
            # realm turns VERIFY_EMAIL on. requiredActions=[] for the same reason
            # (TD-0211: a pending action makes ROPC return invalid_grant).
            "emailVerified": True, "requiredActions": [],
            "attributes": spec["attributes"]}
    action = "update" if existing else "create"
    if not apply:
        log("  dry/%-6s %-20s roles=%s groups=%s attrs=%s"
            % (action, username, ",".join(spec["realmRoles"]) or "-",
               ",".join(spec["groups"]) or "-", json.dumps(spec["attributes"], sort_keys=True)))
        return action
    if existing:
        kc.req("PUT", "/admin/realms/%s/users/%s" % (realm, existing["id"]), body)
        uid = existing["id"]
    else:
        kc.req("POST", "/admin/realms/%s/users" % realm, body)
        created = find_user(kc, realm, username)
        if not created:
            fail("created %s but it is not readable back" % username)
        uid = created["id"]
    # reset-password overwrites (idempotent); temporary=False so there is no forced
    # change on first login — automated E2E must be able to log in.
    kc.req("PUT", "/admin/realms/%s/users/%s/reset-password" % (realm, uid),
           {"type": "password", "value": password, "temporary": False})
    # Realm roles: diff first, POST only what is missing (re-POST is a no-op, but the
    # diff keeps the log honest about what actually changed).
    held = {r["name"] for r in (kc.get("/admin/realms/%s/users/%s/role-mappings/realm"
                                       % (realm, uid)) or [])}
    to_add = [{"id": roles[r]["id"], "name": r} for r in spec["realmRoles"] if r not in held]
    if to_add:
        kc.req("POST", "/admin/realms/%s/users/%s/role-mappings/realm" % (realm, uid), to_add)
    for gname in spec["groups"]:   # PUT join is a no-op when already a member
        kc.req("PUT", "/admin/realms/%s/users/%s/groups/%s" % (realm, uid, groups[gname]["id"]), {})
    sync_user_chain(kc, realm, uid, chain_of(spec, fail), chain_ids)   # TD-0628 tenant
    log("  %-6s %-20s roles=%s(+%d) groups=%s tenant=/chains/%s"
        % (action, username, ",".join(spec["realmRoles"]) or "-", len(to_add),
           ",".join(spec["groups"]) or "-", chain_of(spec, fail)))
    return action


def verify(kc: KC, realm: str, specs: list) -> None:
    problems = []
    for spec in specs:
        username = spec["username"]
        user = find_user(kc, realm, username)
        if not user:
            problems.append("%s: absent after seed" % username)
            continue
        uid = user["id"]
        if not user.get("enabled"):
            problems.append("%s: disabled" % username)
        if not (user.get("firstName") and user.get("lastName")):
            problems.append("%s: missing firstName/lastName (ROPC would 401)" % username)
        attrs = user.get("attributes") or {}
        for bad in FORBIDDEN_USER_ATTRS:
            if bad in attrs:
                problems.append("%s: carries forbidden attribute %r" % (username, bad))
        for key, want in spec["attributes"].items():
            if [str(v) for v in (attrs.get(key) or [])] != [str(v) for v in want]:
                problems.append("%s: attribute %s = %r, expected %r"
                                % (username, key, attrs.get(key), want))
        held = {r["name"] for r in (kc.get("/admin/realms/%s/users/%s/role-mappings/realm"
                                           % (realm, uid)) or [])}
        lost = [r for r in spec["realmRoles"] if r not in held]
        if lost:
            problems.append("%s: realm role(s) not mapped: %s" % (username, lost))
        joined = {g["name"] for g in (kc.get("/admin/realms/%s/users/%s/groups" % (realm, uid)) or [])}
        left = [g for g in spec["groups"] if g not in joined]
        if left:
            problems.append("%s: group(s) not joined: %s" % (username, left))
        tenant, want = user_chain_paths(kc, realm, uid), ["/chains/" + chain_of(spec, fail)]
        if tenant != want:
            problems.append("%s: chain groups %s, expected exactly %s" % (username, tenant, want))
    # SUPERSET (TD-1146): shared kind ⇒ other branches/ETL add users; reported, never failed/deleted.
    extra = max(len(kc.get("/admin/realms/%s/users?max=500" % realm) or []) - len(specs), 0)
    if problems:
        fail("verify FAILED:\n  - " + "\n  - ".join(problems))
    log("verify OK — %d seed users match the source (roles+groups+attributes, no %s "
        "attribute); %d other account(s) in the realm left untouched"
        % (len(specs), "/".join(FORBIDDEN_USER_ATTRS), extra))


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed LOCAL demo users into the in-cluster realm 'agentos'.")
    add = parser.add_argument
    add("--realm", default=_env("KC_REALM", DEFAULT_REALM))
    add("--context", default=_env("KUBE_CONTEXT", KUBE_CONTEXT))
    add("--namespace", default=_env("INFRA_NAMESPACE", INFRA_NS))
    add("--source", default=_env("SEED_SOURCE", SOURCE_DEFAULT),
        help="realm export JSON to clone users from (default: the v2 local export)")
    add("--naming-map", default=_env("NAMING_MAP", NAMING_MAP_DEFAULT))
    add("--url", default=_env("KC_URL"),
        help="in-sandbox Keycloak URL; omit to use this script's own port-forward")
    add("--port", type=int, default=int(_env("KC_FORWARD_PORT", "0") or 0))
    add("--password", default=_env("SEED_PASSWORD", DEFAULT_PASSWORD),
        help="LOCAL dev password for every seeded user (default: demo)")
    add("--password-file", default=_env("SEED_PASSWORD_FILE"),
        help="per-user passwords, JSON {username: password} (0600). Users missing from it "
             "get a NEW strong random password written back; overrides --password. Used "
             "for any env reachable beyond this machine (spec dev-env-eks).")
    add("--dry-run", action="store_true")
    add("--apply", action="store_true")
    args = parser.parse_args()
    if not (args.dry_run or args.apply):
        fail("use --dry-run or --apply")
    assert_target_sandbox(args.context, args.namespace, args.realm)
    if not os.path.exists(args.source):
        fail("source realm export not found: %s" % args.source)
    rmap, applied = load_rename_map(args.naming_map), []
    specs = load_source_users(args.source, rmap, applied)
    log("source %s -> %d human user(s); naming-map renames applied: %s"
        % (os.path.relpath(args.source, REPO_ROOT), len(specs),
           ", ".join(sorted(set(applied))) if applied else "none"))
    forward = None
    if args.url:
        assert_url_in_sandbox(args.url)
        base = args.url
    else:
        forward = PortForward(args.context, args.namespace, args.port)
    try:
        if forward is not None:   # inside the try: a failed wait must not leak kubectl
            forward.__enter__()
            forward.wait_ready(args.realm)
            base = forward.base
        kc = KC(base, admin_token(base, args.context, args.namespace))
        if not kc.get("/admin/realms/%s" % args.realm):
            fail("realm %r does not exist — run infra/helm/bootstrap/install-all.sh first" % args.realm)
        roles, groups = realm_catalog(kc, args.realm)
        log("realm %s: %d roles, %d groups" % (args.realm, len(roles), len(groups)))
        ensure_unmanaged_attributes(kc, args.realm, args.apply)
        chain_ids = ensure_chain_groups(kc, args.realm, {chain_of(s, fail) for s in specs},
                                        args.apply, log, fail)
        unmapped = ensure_groups_mapper(kc, args.realm, HUMAN_CLIENTS, args.apply, log)
        if unmapped and args.apply:
            fail("client(s) %s lack the full-path groups mapper -> 403 NO_TENANT" % unmapped)
        counts = {"create": 0, "update": 0}
        per_user = (load_password_file(args.password_file, [s["username"] for s in specs],
                                       args.apply) if args.password_file else {})
        for spec in specs:
            counts[upsert_user(kc, args.realm, spec, roles, groups,
                               per_user.get(spec["username"], args.password),
                               args.apply, chain_ids)] += 1
        if not args.apply:
            log("DRY-RUN — %d to create, %d to update. Nothing written."
                % (counts["create"], counts["update"]))
            return
        verify(kc, args.realm, specs)
        log("DONE — %d created, %d updated (re-run updates, never duplicates)."
            % (counts["create"], counts["update"]))
    finally:
        if forward is not None:
            forward.__exit__()


if __name__ == "__main__":
    main()
