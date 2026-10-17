#!/usr/bin/env python3
"""provision-realm-settings.py — realm-level settings of the LIVE kind realm.

Closes **OQ-2** (B decision 2026-10-17): Keycloak must be reachable from the browser
at ``https://agentos.test:8443/auth`` AND every token must carry the SAME issuer on
every path — Cowork's PKCE login, the core's ROPC ``/api/auth/login``, the BFF.

WHY A RECONCILER AND NOT A RE-IMPORT
``--import-realm`` only runs when the realm does NOT exist yet, so editing
``agentos-realm.template.json`` alone changes nothing on a cluster whose realm is
already up (ours has seeded users and a provisioned ``rai-cowork`` client).
Deleting the realm to re-import it would drop those users and re-roll the three
confidential client secrets that the api/worker ``secret.yaml`` files already match.
So this script reconciles the few realm-level fields that matter, idempotently, and
the template stays the source of truth: import-time and reconcile-time read the SAME
desired state, so there is no second definition to drift.

WHAT IT RECONCILES (nothing else — it is not a realm importer)
* ``attributes.frontendUrl`` — the lever that decides the ``iss`` claim. Verified on
  this cluster: the realm served ``issuer = http://keycloak.agentos-infra.svc.cluster
  .local/realms/agentos`` purely because of this attribute (``KC_HOSTNAME`` was unset).
  Pointing it at the public base makes the issuer
  ``https://agentos.test:8443/auth/realms/agentos`` for backchannel callers too, which
  is exactly what the api needs: it verifies ``issuer=settings.keycloak_issuer``
  (``services/api/auth.py:275``) while fetching keys from the IN-CLUSTER
  ``AGENTOS_KEYCLOAK_JWKS_URL`` (``:261``). Mismatch = ``401 Invalid issuer`` on every
  endpoint — that is TD-0426, already paid for once.
* session/token lifespans — ``accessTokenLifespan`` (short) plus
  ``ssoSession*``/``offlineSession*`` (long enough to work a full day). This matters
  because RAI Cowork asks for ``scope=openid profile email``
  (``apps/cowork/src-tauri/src/auth.rs:208``) and NOT ``offline_access``, so its
  refresh token is an ordinary one bound to the SSO session: at Keycloak's default
  30-minute ``ssoSessionIdleTimeout`` a coffee break logs the user out.

USAGE  python3 infra/keycloak/provision-realm-settings.py [--dry-run | --apply]
       (install-all.sh runs it with --apply after the Keycloak install)

HARD GUARDS, fail-closed before any write — cloned from
``infra/keycloak/seed-local-users.py`` (same sandbox, same failure modes; read its
header for the rationale): kube context must be exactly ``kind-agentos`` on cluster
``kind-agentos``; no target name may contain ``agentops`` (v2 is LIVE on this
machine); the Keycloak URL must provably belong to this sandbox — this script's OWN
port-forward, or an explicit ``--url`` on ``*.agentos-infra.svc.cluster.local`` /
``agentos.test``. The admin password comes from ``KC_ADMIN_PASS`` or the cluster
Secret and is never printed, never passed on a command line, never written to a file.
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

# ── Sandbox coordinates (must match infra/helm/bootstrap/install-all.sh) ─────
KUBE_CONTEXT = "kind-agentos"
KUBE_CLUSTER = "kind-agentos"
INFRA_NS = "agentos-infra"
KC_SERVICE = "svc/keycloak"
KC_SECRET = "keycloak"              # Secret holding `admin-password`
KC_ADMIN_USER_DEFAULT = "admin"
DEFAULT_REALM = "agentos"
BANNED_TOKEN = "agentops"           # v2 — never touch it from here
#: Hosts an explicit --url may use. Loopback is deliberately absent: a tunnel we did
#: not open ourselves is unverifiable, so it is refused.
ALLOWED_URL_HOSTS = ("agentos.test", "agentos.localhost")
ALLOWED_URL_SUFFIX = "." + INFRA_NS + ".svc.cluster.local"

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATE_DEFAULT = os.path.join(REPO_ROOT, "infra", "keycloak", "agentos-realm.template.json")
RENDERED_DEFAULT = os.path.join(REPO_ROOT, "tmp", "agentos-realm.rendered.json")

#: Realm fields this script owns. Everything else in the realm is left untouched —
#: adding a field here is a deliberate act, so a template edit can never quietly
#: start rewriting unrelated realm settings on a live cluster.
MANAGED_FIELDS = (
    "accessTokenLifespan",
    "ssoSessionIdleTimeout",
    "ssoSessionMaxLifespan",
    "offlineSessionIdleTimeout",
    "offlineSessionMaxLifespanEnabled",
)
#: Realm ATTRIBUTES this script owns (merged into the live attribute map, never
#: replacing it — `kc.user.profile.config` and friends must survive).
MANAGED_ATTRS = ("frontendUrl",)


def _env(name: str, default: str = "") -> str:
    # Ops CLI, operator-supplied input — same posture as seed-local-users.py.
    return os.environ.get(name, default)  # guardrail-ignore: ops CLI, not services config


def log(msg: str) -> None:
    print("[provision-realm-settings] " + msg)


def fail(msg: str) -> "None":
    print("[provision-realm-settings] \u2717 " + msg, file=sys.stderr)
    raise SystemExit(1)


# ── 1. Guards ───────────────────────────────────────────────────────────────
def assert_target_sandbox(context: str, namespace: str, realm: str) -> None:
    """Refuse to run anywhere but the AgentOS v3 kind sandbox."""
    for label, value in (("context", context), ("namespace", namespace), ("realm", realm)):
        if BANNED_TOKEN in value:
            fail("refusing: %s=%r contains %r (AgentOps v2 is live — never write into it)"
                 % (label, value, BANNED_TOKEN))
    if context != KUBE_CONTEXT:
        fail("refusing: kube context must be %r, got %r" % (KUBE_CONTEXT, context))
    if realm in ("master", "ho-agentops"):
        fail("refusing: realm %r is not a v3 sandbox realm" % realm)
    cluster = subprocess.run(
        ["kubectl", "config", "view", "-o",
         'jsonpath={.contexts[?(@.name=="%s")].context.cluster}' % context],
        capture_output=True, text=True)
    if cluster.returncode != 0:
        fail("kubectl config view failed: " + cluster.stderr.strip())
    if not cluster.stdout.strip():
        fail("kube context %r does not exist on this machine" % context)
    if cluster.stdout.strip() != KUBE_CLUSTER:
        fail("context %s points at cluster %r, expected %r"
             % (context, cluster.stdout.strip(), KUBE_CLUSTER))
    log("guard OK — context=%s cluster=%s ns=%s realm=%s" % (context, KUBE_CLUSTER, namespace, realm))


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


# ── 4. Desired state = the realm template (rendered) ────────────────────────
def load_desired(rendered: str, template: str) -> dict:
    """Read the desired realm from the rendered template, rendering it if needed.

    ``install-all.sh`` already renders the template through ``envsubst`` into
    ``tmp/agentos-realm.rendered.json``; prefer that file so the realm ConfigMap and
    this reconciler can never disagree. Standalone runs render it here with the same
    tool and the same environment. Either way the TEMPLATE is the single definition —
    this script holds no copy of the values.
    """
    if os.path.exists(rendered):
        log("desired state from %s" % os.path.relpath(rendered, REPO_ROOT))
        return json.load(open(rendered))
    if not os.path.exists(template):
        fail("neither the rendered realm (%s) nor the template (%s) exists" % (rendered, template))
    out = subprocess.run(["envsubst"], stdin=open(template), capture_output=True, text=True)
    if out.returncode != 0:
        fail("envsubst failed on %s: %s" % (template, out.stderr.strip()))
    try:
        doc = json.loads(out.stdout)
    except ValueError as exc:
        fail("rendered template is not valid JSON (%s) — are KC_* env vars exported?" % exc)
    log("desired state rendered from %s (no %s present)"
        % (os.path.relpath(template, REPO_ROOT), os.path.relpath(rendered, REPO_ROOT)))
    return doc


def check_public_base(desired: dict) -> str:
    """The frontendUrl must be a browser-reachable https base, fail-loud otherwise.

    An unresolved ``${KC_FRONTEND_URL}`` placeholder or a leftover in-cluster URL would
    "work" (Keycloak accepts any string) and then break every login with a 401 that
    names the issuer, not the cause. Catch it here instead."""
    url = ((desired.get("attributes") or {}).get("frontendUrl") or "").strip()
    if not url:
        fail("desired realm has no attributes.frontendUrl — nothing would fix the issuer")
    if "${" in url:
        fail("attributes.frontendUrl is still a placeholder (%r): export KC_FRONTEND_URL "
             "or run infra/helm/bootstrap/install-all.sh, which renders it" % url)
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host.endswith(".svc.cluster.local") or host in ("localhost", "127.0.0.1"):
        fail("attributes.frontendUrl=%r is not reachable from a browser on the host; "
             "Cowork's PKCE login refuses it (apps/cowork/src-tauri/src/auth.rs:117). "
             "Expected the public ingress base, e.g. https://agentos.test:8443/auth/" % url)
    if not url.startswith("https://"):
        fail("attributes.frontendUrl=%r must be https:// — the Cowork host rejects a "
             "non-https issuer (auth.rs:124)" % url)
    return url


# ── 5. Reconcile ────────────────────────────────────────────────────────────
def plan(live: dict, desired: dict) -> list:
    """Field-by-field diff of the managed subset. Returns [(path, old, new)]."""
    changes = []
    for key in MANAGED_FIELDS:
        if key not in desired:
            continue
        if live.get(key) != desired[key]:
            changes.append((key, live.get(key), desired[key]))
    live_attrs = live.get("attributes") or {}
    desired_attrs = desired.get("attributes") or {}
    for key in MANAGED_ATTRS:
        if key not in desired_attrs:
            continue
        if live_attrs.get(key) != desired_attrs[key]:
            changes.append(("attributes." + key, live_attrs.get(key), desired_attrs[key]))
    return changes


def apply_changes(kc: KC, realm: str, live: dict, desired: dict, changes: list) -> None:
    """PUT the managed subset on top of the LIVE realm representation.

    Keycloak's realm PUT is a merge over the full representation, so the live doc is
    the base and only the managed keys are overwritten — anything provisioned outside
    this script (clients, user profile, brute-force counters) is preserved."""
    body = dict(live)
    for key in MANAGED_FIELDS:
        if key in desired:
            body[key] = desired[key]
    attrs = dict(live.get("attributes") or {})
    desired_attrs = desired.get("attributes") or {}
    for key in MANAGED_ATTRS:
        if key in desired_attrs:
            attrs[key] = desired_attrs[key]
    body["attributes"] = attrs
    kc.req("PUT", "/admin/realms/%s" % realm, body)
    log("PUT /admin/realms/%s — %d field(s) reconciled" % (realm, len(changes)))


def verify(kc: KC, realm: str, desired: dict, public_base: str) -> None:
    """Prove the realm now SERVES the expected issuer — not just that the PUT returned.

    Reads the realm back AND the realm's own discovery document: the issuer is what
    every verifier compares against, so that is the thing worth asserting."""
    live = kc.get("/admin/realms/%s" % realm) or {}
    leftover = plan(live, desired)
    if leftover:
        fail("realm still differs after PUT: " + "; ".join(
            "%s=%r (wanted %r)" % (k, old, new) for k, old, new in leftover))
    expected_issuer = public_base.rstrip("/") + "/realms/" + realm
    url = kc.base + "/realms/" + realm + "/.well-known/openid-configuration"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            doc = json.load(resp)
    except Exception as exc:                               # noqa: BLE001 - reported below
        fail("could not read the realm's discovery document (%s): %s" % (url, exc))
    issuer = doc.get("issuer", "")
    if issuer != expected_issuer:
        fail("realm serves issuer %r, expected %r — every token would be rejected with "
             "401 Invalid issuer (TD-0426)" % (issuer, expected_issuer))
    log("verified: issuer=%s" % issuer)
    log("verified: authorization_endpoint=%s" % doc.get("authorization_endpoint", "?"))
    for key in MANAGED_FIELDS:
        if key in desired:
            log("verified: %s=%s" % (key, live.get(key)))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconcile realm-level settings (frontendUrl + session lifespans) of "
                    "the LIVE kind realm 'agentos' with the realm template.")
    add = parser.add_argument
    add("--realm", default=_env("KC_REALM", DEFAULT_REALM))
    add("--context", default=_env("KUBE_CONTEXT", KUBE_CONTEXT))
    add("--namespace", default=_env("INFRA_NAMESPACE", INFRA_NS))
    add("--rendered-realm", default=_env("KC_RENDERED_REALM", RENDERED_DEFAULT),
        help="rendered realm JSON (default: tmp/agentos-realm.rendered.json, written by install-all.sh)")
    add("--template", default=_env("KC_REALM_TEMPLATE", TEMPLATE_DEFAULT),
        help="realm template, rendered with envsubst when the rendered file is absent")
    add("--url", default=_env("KC_URL"),
        help="in-sandbox Keycloak URL; omit to use this script's own port-forward")
    add("--port", type=int, default=int(_env("KC_FORWARD_PORT", "0") or 0))
    add("--dry-run", action="store_true")
    add("--apply", action="store_true")
    args = parser.parse_args()
    if not (args.dry_run or args.apply):
        fail("use --dry-run or --apply")
    assert_target_sandbox(args.context, args.namespace, args.realm)
    desired = load_desired(args.rendered_realm, args.template)
    if desired.get("realm") not in (args.realm, None):
        fail("desired realm is %r but --realm is %r — refusing to cross-write"
             % (desired.get("realm"), args.realm))
    public_base = check_public_base(desired)
    log("public base (frontendUrl) = %s" % public_base)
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
        live = kc.get("/admin/realms/%s" % args.realm)
        if not live:
            fail("realm %r does not exist — run infra/helm/bootstrap/install-all.sh first"
                 % args.realm)
        changes = plan(live, desired)
        if not changes:
            log("realm %s already matches the template (%d managed field(s)) — nothing to do"
                % (args.realm, len(MANAGED_FIELDS) + len(MANAGED_ATTRS)))
        for key, old, new in changes:
            log("  %s %s: %r -> %r" % ("dry/" if not args.apply else "set", key, old, new))
        if not args.apply:
            log("DRY-RUN — %d change(s) pending. Nothing written." % len(changes))
            return
        if changes:
            apply_changes(kc, args.realm, live, desired, changes)
        verify(kc, args.realm, desired, public_base)
        log("DONE — realm %s reconciled (re-run is a no-op)." % args.realm)
    finally:
        if forward is not None:
            forward.__exit__()


if __name__ == "__main__":
    main()
