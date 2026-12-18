#!/usr/bin/env python3
"""provision-rai-cowork.py — the ``rai-cowork`` OIDC client in an in-cluster realm ``agentos``.

dev EKS (the only sandbox, rule G13) runs NO in-cluster Keycloak — its auth is the CI
realm ``ain-dev`` (spec dev-env-eks R-9) — so the default port-forward fails loud there;
what this local-realm tool becomes is tracked in GitLab #1594.

T-5 (plan ``docs/_handoff/v3-golden2-leave.md`` §2.9, ADR-0059 §1). RAI Cowork is a
PUBLIC native client: it logs in with Authorization Code + PKCE (S256) in the
SYSTEM browser and keeps the refresh token in the OS keychain, so there is no
client secret to hold — and this script therefore never has one to print.

STRUCTURE AND GUARDS ARE CLONED FROM ``infra/keycloak/seed-local-users.py`` on
purpose (same sandbox, same failure modes); read its header for the rationale.

HARD GUARDS, fail-closed before any write (AgentOps v2 is LIVE on this machine):
(1) kube context must be allowlisted (``_sandbox_targets.py``: ``eks-agentos-dev``) and
resolve to its cluster; (2) no target name (context / namespace / realm) may contain the
token ``agentops`` (v2); (3) the Keycloak URL must provably belong to this sandbox
— this script's OWN port-forward to ``svc/keycloak -n agentos-infra`` (default) or
an explicit ``--url`` on ``*.agentos-infra.svc.cluster.local`` / ``agentos.test``.
Admin password from env ``KC_ADMIN_PASS`` or the ``keycloak`` Secret in
``agentos-infra`` — never printed, never on a command line, never written to a file.

MAPPERS THE CLIENT CANNOT WORK WITHOUT (verified against the API, not assumed):
* ``agentos-api`` AUDIENCE — ``services/api/auth.py:241,274`` decodes with
  ``audience=KEYCLOAK_AUDIENCE, options={"verify_aud": True}`` and
  ``KEYCLOAK_AUDIENCE`` defaults to ``agentos-api`` (``services/api/config.py:40``).
  Without the mapper EVERY call from Cowork is 401.
* TENANT — ``auth_claims._derive_chain`` (TD-0628): a HUMAN token's tenant comes ONLY
  from exactly one ``/chains/<x>`` group ⇒ the full-path ``groups`` mapper
  (``_chain_groups.CHAIN_GROUPS_MAPPER``); else 403 ``NO_TENANT``. ``chain`` and
  ``departments`` stay mapped like on ``agentos-web`` (template = shape SoT).

USAGE  python3 infra/keycloak/provision-rai-cowork.py [--dry-run | --apply]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from _chain_groups import CHAIN_GROUPS_MAPPER  # sibling modules (script dir on sys.path)
from _client_scopes import resolve_scopes, sync_client_scopes

import _sandbox_targets  # noqa: E402  sibling: the ONE context allowlist (spec dev-env-eks)

# ── Sandbox coordinates (must match infra/helm/bootstrap/install-all.sh) ─────
KUBE_CONTEXT = "eks-agentos-dev"
INFRA_NS = "agentos-infra"
KC_SERVICE = "svc/keycloak"
KC_SECRET = "keycloak"
KC_ADMIN_USER_DEFAULT = "admin"
DEFAULT_REALM = "agentos"
BANNED_TOKEN = "agentops"            # v2 — never touch it from here
ALLOWED_URL_HOSTS = ("agentos.test",)
ALLOWED_URL_SUFFIX = "." + INFRA_NS + ".svc.cluster.local"

CLIENT_ID = "rai-cowork"
#: Audience the API verifies (services/api/config.py::keycloak_audience).
API_AUDIENCE = "agentos-api"
#: Client scopes on top of realm defaults, filtered against the realm (`openid` is
#: an OIDC protocol scope, NOT a Keycloak client scope — it would be rejected).
# `basic` carries the `sub` claim since Keycloak 25: without it the access token has
# no subject and the desktop host cannot sign the enrolment proof (`not_authenticated`
# on "Liên kết máy này"). verify-pkce-login.py step 4 asserts `sub` is present.
WANTED_DEFAULT_SCOPES = ("basic", "profile", "email", "roles")
WANTED_OPTIONAL_SCOPES = ("offline_access",)


def _env(name: str, default: str = "") -> str:
    # Ops CLI, operator-supplied input — same posture as seed-local-users.py.
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, not services config


def log(msg: str) -> None:
    print("[provision-rai-cowork] " + msg)


def fail(msg: str) -> "None":
    print("[provision-rai-cowork] \u2717 " + msg, file=sys.stderr)
    raise SystemExit(1)


# ── 1. Guards ───────────────────────────────────────────────────────────────
def assert_target_sandbox(context: str, namespace: str, realm: str) -> None:
    """Refuse to run anywhere but the AgentOS v3 sandbox (dev EKS, _sandbox_targets)."""
    for label, value in (("context", context), ("namespace", namespace), ("realm", realm)):
        if BANNED_TOKEN in value:
            fail("refusing: %s=%r contains %r (AgentOps v2 is live — never write to it)"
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
    """kubectl port-forward to svc/keycloak in agentos-infra, pinned to the context."""

    def __init__(self, context: str, namespace: str, port: int = 0):
        self.context, self.namespace, self.proc = context, namespace, None
        if not port:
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
            except Exception as exc:                        # noqa: BLE001 - retry loop
                last = "%s: %s" % (type(exc).__name__, exc)
            time.sleep(1.0)
        fail("Keycloak realm %r not reachable through the port-forward after %.0fs (%s)"
             % (realm, timeout, last))

    def __exit__(self, *_exc):
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except Exception:                               # noqa: BLE001 - best effort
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
    """admin-cli password grant. The password is NEVER printed (only its source)."""
    user = _env("KC_ADMIN_USER", KC_ADMIN_USER_DEFAULT)
    password = _env("KC_ADMIN_PASS")
    source = "env KC_ADMIN_PASS"
    if not password:
        out = subprocess.run(
            ["kubectl", "--context", context, "get", "secret", KC_SECRET, "-n", namespace,
             "-o", "jsonpath={.data.admin-password}"], capture_output=True, text=True)
        if out.returncode != 0 or not out.stdout.strip():
            fail("admin password unavailable: set KC_ADMIN_PASS, or ensure Secret %r "
                 "exists in ns %s (kubectl said: %s)"
                 % (KC_SECRET, namespace, out.stderr.strip()))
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


# ── 4. Desired state ────────────────────────────────────────────────────────
def desired_client() -> dict:
    """The client representation of plan §2.9.

    ``directAccessGrantsEnabled`` is FALSE on purpose: a public client with the
    password grant turns every leaked password into a token with no browser in
    the loop. Cowork uses PKCE; the dev password path belongs to ``agentos-web``.
    """
    return {
        "clientId": CLIENT_ID,
        "name": "RAI Cowork (desktop/mobile native client)",
        "description": "Public native client — Authorization Code + PKCE (S256) in the "
                       "system browser; refresh token in the OS keychain (ADR-0059 §1).",
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": True,
        "standardFlowEnabled": True,
        "directAccessGrantsEnabled": False,
        "implicitFlowEnabled": False,
        "serviceAccountsEnabled": False,
        "frontchannelLogout": True,
        "attributes": {
            # Mandatory: without it Keycloak accepts a code with no verifier —
            # the attack PKCE exists to stop for a public client.
            "pkce.code.challenge.method": "S256",
            "oauth2.device.authorization.grant.enabled": "true",
            # Where the realm's logout page sends the browser back once the logout, the
            # company IdP's leg included, is over; the app ends its own session only then
            # (#3374). Loopback, any port, like the login redirect below.
            "post.logout.redirect.uris": "http://127.0.0.1/signed-out",
        },
        # Loopback, ANY port (RFC 8252 §7.3): no port here — Keycloak ignores the
        # loopback port when matching. NOT `127.0.0.1:*/callback`: a mid-URI `*` is
        # a literal ⇒ `invalid_redirect_uri` (verified on the live realm 2026-10-17).
        "redirectUris": ["http://127.0.0.1/callback", "rai-cowork://callback"],
        # No web origin: no browser page calls this client, so CORS must stay shut.
        "webOrigins": [],
    }


def desired_mappers() -> list:
    """Protocol mappers, shaped exactly like the ones on ``agentos-web``."""
    return [
        {
            "name": "agentos-api-audience",
            "protocol": "openid-connect",
            "protocolMapper": "oidc-audience-mapper",
            "config": {
                "included.client.audience": API_AUDIENCE,
                "access.token.claim": "true",
                "id.token.claim": "false",
            },
        },
        {
            "name": "chain-tenant",
            "protocol": "openid-connect",
            "protocolMapper": "oidc-usermodel-attribute-mapper",
            "config": {
                "user.attribute": "chain",
                "claim.name": "chain",
                "jsonType.label": "String",
                "access.token.claim": "true",
                "id.token.claim": "true",
                "userinfo.token.claim": "true",
            },
        },
        {
            "name": "departments",
            "protocol": "openid-connect",
            "protocolMapper": "oidc-usermodel-attribute-mapper",
            "config": {
                "user.attribute": "departments",
                "claim.name": "departments",
                "jsonType.label": "String",
                "multivalued": "true",
                "access.token.claim": "true",
                "id.token.claim": "false",
                "userinfo.token.claim": "true",
            },
        },
        CHAIN_GROUPS_MAPPER,   # TD-0628: human tenant = the /chains/<x> group path
    ]


# ── 5. Upsert ───────────────────────────────────────────────────────────────
def find_client(kc: KC, realm: str) -> dict | None:
    hits = kc.get("/admin/realms/%s/clients?clientId=%s&search=false"
                  % (realm, urllib.parse.quote(CLIENT_ID))) or []
    for hit in hits:
        if hit.get("clientId") == CLIENT_ID:
            return hit
    return None


def diff_of(existing: dict, desired: dict) -> list:
    """Top-level members that would change, for the dry-run report."""
    changes = []
    for key, want in desired.items():
        if key == "clientId":
            continue
        have = existing.get(key)
        if key == "attributes" and isinstance(have, dict):
            for attr, value in want.items():
                if str(have.get(attr)) != str(value):
                    changes.append("attributes.%s: %r -> %r" % (attr, have.get(attr), value))
            continue
        if have != want:
            changes.append("%s: %r -> %r" % (key, have, want))
    return changes


def upsert_mappers(kc: KC, realm: str, uuid: str, apply: bool) -> None:
    """Creates missing mappers and rewrites ones whose config drifted."""
    path = "/admin/realms/%s/clients/%s/protocol-mappers/models" % (realm, uuid)
    existing = {m.get("name"): m for m in (kc.get(path) or [])}
    for mapper in desired_mappers():
        have = existing.get(mapper["name"])
        if have is None:
            if apply:
                kc.req("POST", path, mapper)
            log("  %s mapper %s" % ("add" if apply else "dry/add", mapper["name"]))
            continue
        drift = {k: v for k, v in mapper["config"].items()
                 if str((have.get("config") or {}).get(k)) != str(v)}
        if not drift:
            log("  keep   mapper %s" % mapper["name"])
            continue
        if apply:
            merged = dict(have)
            merged["config"] = {**(have.get("config") or {}), **mapper["config"]}
            kc.req("PUT", path + "/" + have["id"], merged)
        log("  %s mapper %s (%s)"
            % ("update" if apply else "dry/update", mapper["name"], ", ".join(sorted(drift))))


def upsert_client(kc: KC, realm: str, apply: bool) -> str:
    desired = desired_client()
    desired["defaultClientScopes"] = resolve_scopes(kc, realm, WANTED_DEFAULT_SCOPES, log)
    desired["optionalClientScopes"] = resolve_scopes(kc, realm, WANTED_OPTIONAL_SCOPES, log)
    existing = find_client(kc, realm)

    if existing is None:
        log("  %s client %s" % ("create" if apply else "dry/create", CLIENT_ID))
        if not apply:
            for key in sorted(desired):
                log("    %s = %s" % (key, json.dumps(desired[key], ensure_ascii=False)))
            # No client uuid yet: report the mappers apply would add — hiding the
            # audience/chain mappers would hide what is most likely to be wrong.
            for mapper in desired_mappers():
                log("  dry/add mapper %s (%s)" % (mapper["name"], mapper["protocolMapper"]))
            return ""
        kc.req("POST", "/admin/realms/%s/clients" % realm, desired)
        created = find_client(kc, realm)
        if not created:
            fail("created %s but it is not readable back" % CLIENT_ID)
        uuid = created["id"]
    else:
        uuid = existing["id"]
        changes = diff_of(existing, desired)
        if not changes:
            log("  keep   client %s (no change)" % CLIENT_ID)
        else:
            log("  %s client %s" % ("update" if apply else "dry/update", CLIENT_ID))
            for change in changes:
                log("    %s" % change)
            if apply:
                # Merge so members this script does not own (ids, timestamps) survive.
                kc.req("PUT", "/admin/realms/%s/clients/%s" % (realm, uuid),
                       {**existing, **desired})

    # Keycloak drops scope lists on a client PUT — attach through the sub-resources.
    for kind in ("default", "optional"):
        sync_client_scopes(kc, realm, uuid, kind, desired["%sClientScopes" % kind], apply, log)
    upsert_mappers(kc, realm, uuid, apply)
    return uuid


def verify(kc: KC, realm: str) -> None:
    """Re-reads the client and fails loud on anything that would break login."""
    client = find_client(kc, realm)
    if not client:
        fail("client %s absent after apply" % CLIENT_ID)
    problems = []
    attributes = client.get("attributes") or {}
    if not client.get("publicClient"):
        problems.append("publicClient is false (Cowork holds no secret)")
    if not client.get("standardFlowEnabled"):
        problems.append("standardFlowEnabled is false (no authorization code flow)")
    if client.get("directAccessGrantsEnabled"):
        problems.append("directAccessGrantsEnabled is true on a public client")
    if attributes.get("pkce.code.challenge.method") != "S256":
        problems.append("pkce.code.challenge.method is %r, expected S256"
                        % attributes.get("pkce.code.challenge.method"))
    if client.get("webOrigins"):
        problems.append("webOrigins is non-empty: %r" % client.get("webOrigins"))
    redirects = set(client.get("redirectUris") or [])
    for required in desired_client()["redirectUris"]:
        if required not in redirects:
            problems.append("redirectUri %r missing" % required)
    for extra in redirects - set(desired_client()["redirectUris"]):
        # A stray redirect URI on a public client is an open redirect for codes.
        problems.append("unexpected redirectUri %r" % extra)

    mappers = {m.get("name"): (m.get("config") or {})
               for m in (kc.get("/admin/realms/%s/clients/%s/protocol-mappers/models"
                                % (realm, client["id"])) or [])}
    audience = mappers.get("agentos-api-audience") or {}
    if audience.get("included.client.audience") != API_AUDIENCE:
        problems.append("audience mapper missing/wrong — every API call would be 401 "
                        "(auth.py verify_aud=True)")
    if (mappers.get("chain-tenant") or {}).get("claim.name") != "chain":
        problems.append("chain mapper missing — every tenant-scoped call would be 403 NO_TENANT")
    if (mappers.get("chain-groups") or {}).get("full.path") != "true":
        problems.append("full-path groups mapper missing — human tenant unresolved (403)")

    for kind, wanted in (("default", WANTED_DEFAULT_SCOPES), ("optional", WANTED_OPTIONAL_SCOPES)):
        missing = sync_client_scopes(kc, realm, client["id"], kind,
                                     resolve_scopes(kc, realm, wanted, log), False, log)
        if missing:
            problems.append("%s client scope(s) %s not attached" % (kind, ", ".join(missing)))

    if problems:
        fail("verify FAILED:\n  - " + "\n  - ".join(problems))
    log("verify OK — %s is a public PKCE-S256 client, no password grant, no web origin, "
        "audience=%s, chain mapped" % (CLIENT_ID, API_AUDIENCE))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Provision the rai-cowork OIDC client in the in-cluster realm 'agentos'.")
    add = parser.add_argument
    add("--realm", default=_env("KC_REALM", DEFAULT_REALM))
    add("--context", default=_env("KUBE_CONTEXT", KUBE_CONTEXT))
    add("--namespace", default=_env("INFRA_NAMESPACE", INFRA_NS))
    add("--url", default=_env("KC_URL"),
        help="in-sandbox Keycloak URL; omit to use this script's own port-forward")
    add("--port", type=int, default=int(_env("KC_FORWARD_PORT", "0") or 0))
    add("--dry-run", action="store_true")
    add("--apply", action="store_true")
    args = parser.parse_args()
    if not (args.dry_run or args.apply):
        fail("use --dry-run or --apply")
    assert_target_sandbox(args.context, args.namespace, args.realm)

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
            fail("realm %r does not exist — run infra/helm/bootstrap/install-all.sh first"
                 % args.realm)
        upsert_client(kc, args.realm, args.apply)
        if not args.apply:
            log("DRY-RUN — nothing written.")
            return
        verify(kc, args.realm)
        log("DONE — re-run updates, never duplicates.")
    finally:
        if forward is not None:
            forward.__exit__()


if __name__ == "__main__":
    main()
