#!/usr/bin/env python3
"""provision-bff-client.py — the confidential ``agentos-bff`` client in the kind realm.

Why (fix/v3-login-single-client, TD-0800): CI realm ``ain-dev`` has ONE web client for
the Portal, the confidential ``agentos-bff``. The BFF runs SSO (Authorization Code +
PKCE), the password form (password grant) and token refresh through it. Kind used the
public ``agentos-web`` instead, so the lane never exercised client authentication or
the "Direct access grants" switch — the exact two things that broke login on CI.

What it does (idempotent; LOCAL ONLY — guards cloned from provision-rai-cowork.py):

1. Upserts client ``agentos-bff`` from the realm TEMPLATE (``agentos-realm.template.json``
   is the shape SoT: same flags, redirect URIs and protocol mappers on import and here).
2. Local-only override: ``access.token.lifespan`` = ``LOCAL_ACCESS_TOKEN_LIFESPAN_S``
   (90 s instead of the realm's 300 s) so the ``sso`` E2E lane can prove a session
   survives the access-token TTL (refresh through this client) in ~100 s. NOT in the
   template, so a realm imported from it keeps the realm default.
3. Client secret: the value the BFF reads (Secret ``agentos-bff-secret``, key
   ``AGENTOS_BFF_OIDC_CLIENT_SECRET``). Missing ⇒ generated here, written to that
   Secret through stdin (never argv, never printed) and the BFF is restarted. Keycloak's
   secret is then aligned to it. ``templates/secret.yaml`` keeps live keys across
   ``helm upgrade``.
4. Verifies, fail-loud: the BFF Deployment is configured for ``agentos-bff``, and a real
   password grant (seeded dev user) with the BFF's secret returns a token whose
   ``expires_in`` equals the local lifespan. Only ``expires_in`` is printed.

    python3 infra/keycloak/provision-bff-client.py --apply
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import pathlib
import secrets
import subprocess
import urllib.error
import urllib.parse
import urllib.request

_HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
_kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_kc)  # reuse the guard, port-forward and admin-token code (one copy)

CLIENT = "agentos-bff"
TEMPLATE = _HERE / "agentos-realm.template.json"
#: Local access-token TTL for this client (seconds). The BFF refreshes 60 s before
#: expiry (services/bff/src/refresh.ts REFRESH_SKEW_SECONDS), so 90 s ⇒ a refresh
#: every ~30 s of activity and a hard expiry the E2E lane can wait out.
LOCAL_ACCESS_TOKEN_LIFESPAN_S = 90
APP_NS, BFF_DEPLOY = "agentos", "agentos-bff"
SECRET_NAME, SECRET_KEY = "agentos-bff-secret", "AGENTOS_BFF_OIDC_CLIENT_SECRET"
#: Seeded LOCAL dev user (seed-local-users.py, password `demo`) for the live grant check.
CHECK_USER, CHECK_PASSWORD = "finance.lead", "demo"
#: An env seeded with per-user passwords (seed-local-users.py --password-file) points
#: here via SEED_PASSWORD_FILE; the check user's password is then read from that file.
CHECK_PASSWORD_FILE_ENV = "SEED_PASSWORD_FILE"


def _kubectl(context: str, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["kubectl", "--context", context, *args], input=stdin,
                          capture_output=True, text=True, check=False)


def desired_client(web_origin: str) -> dict:
    """The template's client with ``${WEB_ORIGIN}`` rendered + the local TTL override."""
    raw = TEMPLATE.read_text(encoding="utf-8").replace("${WEB_ORIGIN}", web_origin)
    hits = [c for c in json.loads(raw)["clients"] if c.get("clientId") == CLIENT]
    if len(hits) != 1:
        _kc.fail("template %s must define exactly one %s client" % (TEMPLATE.name, CLIENT))
    client = hits[0]
    client["attributes"] = dict(client.get("attributes") or {},
                                **{"access.token.lifespan": str(LOCAL_ACCESS_TOKEN_LIFESPAN_S)})
    return client


def bff_secret(context: str, apply: bool) -> tuple[str, bool]:
    """(secret, created). Creates + stores one when the BFF Secret has none."""
    out = _kubectl(context, "get", "secret", "-n", APP_NS, SECRET_NAME, "-o", "json")
    if out.returncode != 0:
        _kc.fail("Secret %s/%s unreadable — deploy the bff chart first (%s)"
                 % (APP_NS, SECRET_NAME, out.stderr.strip()[:200]))
    value = (json.loads(out.stdout).get("data") or {}).get(SECRET_KEY)
    if value:
        _kc.log("  keep %s in %s (value not printed)" % (SECRET_KEY, SECRET_NAME))
        return base64.b64decode(value).decode(), False
    generated = secrets.token_urlsafe(32)
    _kc.log("  %s %s in %s (generated, value not printed)"
            % ("add" if apply else "dry/add", SECRET_KEY, SECRET_NAME))
    if apply:
        patch = json.dumps({"stringData": {SECRET_KEY: generated}})
        res = _kubectl(context, "patch", "secret", "-n", APP_NS, SECRET_NAME,
                       "--type", "merge", "--patch-file", "/dev/stdin", stdin=patch)
        if res.returncode != 0:
            _kc.fail("could not write %s: %s" % (SECRET_KEY, res.stderr.strip()[:200]))
    return generated, True


def _find(kc, realm: str) -> dict | None:
    hits = kc.get("/admin/realms/%s/clients?clientId=%s&search=false" % (realm, CLIENT)) or []
    return next((h for h in hits if h.get("clientId") == CLIENT), None)


def upsert_client(kc, realm: str, desired: dict, secret: str, apply: bool) -> str:
    mappers = desired.pop("protocolMappers", [])
    existing = _find(kc, realm)
    if existing is None:
        _kc.log("  %s client %s" % ("create" if apply else "dry/create", CLIENT))
        if not apply:
            return ""
        kc.req("POST", "/admin/realms/%s/clients" % realm,
               dict(desired, secret=secret, protocolMappers=mappers))
        existing = _find(kc, realm) or _kc.fail("created %s but cannot read it back" % CLIENT)
        return existing["id"]
    uuid = existing["id"]
    changes = _kc.diff_of(existing, desired)
    current = kc.get("/admin/realms/%s/clients/%s/client-secret" % (realm, uuid)).get("value")
    if current != secret:
        changes.append("secret: aligned with %s/%s (value not printed)" % (APP_NS, SECRET_NAME))
    for change in changes:
        _kc.log("  %s %s" % ("update" if apply else "dry/update", change))
    if not changes:
        _kc.log("  keep   client %s (no change)" % CLIENT)
    elif apply:
        merged = dict(existing, **desired, secret=secret)
        merged["attributes"] = dict(existing.get("attributes") or {}, **desired["attributes"])
        kc.req("PUT", "/admin/realms/%s/clients/%s" % (realm, uuid), merged)
    path = "/admin/realms/%s/clients/%s/protocol-mappers/models" % (realm, uuid)
    have = {m.get("name"): m for m in (kc.get(path) or [])}
    for mapper in mappers:
        old = have.get(mapper["name"])
        if old is None:
            _kc.log("  %s mapper %s" % ("add" if apply else "dry/add", mapper["name"]))
            if apply:
                kc.req("POST", path, mapper)
        elif any(str((old.get("config") or {}).get(k)) != str(v) for k, v in mapper["config"].items()):
            _kc.log("  %s mapper %s" % ("update" if apply else "dry/update", mapper["name"]))
            if apply:
                kc.req("PUT", path + "/" + old["id"],
                       dict(old, config={**(old.get("config") or {}), **mapper["config"]}))
    return uuid


def _check_password() -> str:
    """The check user's password: the per-env file when the env has one, else the dev default."""
    path = _kc._env(CHECK_PASSWORD_FILE_ENV)
    if not path:
        return CHECK_PASSWORD
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.load(fh).get(CHECK_USER)
    except (OSError, ValueError, AttributeError) as exc:
        _kc.fail("%s=%s unreadable (%s)" % (CHECK_PASSWORD_FILE_ENV, path, type(exc).__name__))
    if not value:
        _kc.fail("%s has no password for %s — run seed-local-users.py first" % (path, CHECK_USER))
    return value


def verify(base: str, realm: str, context: str, secret: str) -> None:
    """Fail loud unless the BFF is wired to this client and the grant really works."""
    out = _kubectl(context, "get", "deploy", "-n", APP_NS, BFF_DEPLOY, "-o", "json")
    if out.returncode != 0:
        _kc.fail("deployment %s/%s unreadable: %s" % (APP_NS, BFF_DEPLOY, out.stderr.strip()[:200]))
    env = {e["name"]: e.get("value") for c in json.loads(out.stdout)["spec"]["template"]["spec"]
           ["containers"] for e in (c.get("env") or [])}
    if env.get("AGENTOS_BFF_OIDC_CLIENT_ID") != CLIENT:
        _kc.fail("BFF AGENTOS_BFF_OIDC_CLIENT_ID=%r, expected %r — redeploy with "
                 "`./scripts/deploy-fast.sh --helm bff`" % (env.get("AGENTOS_BFF_OIDC_CLIENT_ID"), CLIENT))
    form = urllib.parse.urlencode({"grant_type": "password", "client_id": CLIENT,
                                   "client_secret": secret, "username": CHECK_USER,
                                   "password": _check_password(), "scope": "openid"}).encode()
    url = "%s/realms/%s/protocol/openid-connect/token" % (base.rstrip("/"), realm)
    try:
        with urllib.request.urlopen(url, data=form, timeout=20) as resp:
            expires_in = json.load(resp).get("expires_in")
    except urllib.error.HTTPError as exc:
        # The OAuth error code is safe to show; the body is not echoed beyond it.
        try:
            code = json.loads(exc.read() or b"{}").get("error", "?")
        except (ValueError, AttributeError):   # non-JSON / non-object body (proxy page)
            code = "?"
        _kc.fail("password grant on %s failed: HTTP %d %s" % (CLIENT, exc.code, code))
    if expires_in != LOCAL_ACCESS_TOKEN_LIFESPAN_S:
        _kc.fail("expires_in=%r, expected %d" % (expires_in, LOCAL_ACCESS_TOKEN_LIFESPAN_S))
    _kc.log("verify OK — BFF uses %s; password grant works; expires_in=%ds"
            % (CLIENT, expires_in))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--realm", default=_kc.DEFAULT_REALM)
    ap.add_argument("--context", default=_kc.KUBE_CONTEXT)
    ap.add_argument("--namespace", default=_kc.INFRA_NS)
    ap.add_argument("--web-origin", default=_kc._env("WEB_ORIGIN", "https://agentos.test:8443"))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    _kc.assert_target_sandbox(args.context, args.namespace, args.realm)
    secret, created = bff_secret(args.context, args.apply)
    forward = _kc.PortForward(args.context, args.namespace, 0)
    try:
        forward.__enter__()
        forward.wait_ready(args.realm)
        kc = _kc.KC(forward.base, _kc.admin_token(forward.base, args.context, args.namespace))
        upsert_client(kc, args.realm, desired_client(args.web_origin), secret, args.apply)
        if not args.apply:
            _kc.log("DRY-RUN — nothing written.")
            return
        if created:   # the BFF reads its Secret at boot only
            _kc.log("  restart deployment/%s (new client secret)" % BFF_DEPLOY)
            for cmd in (("rollout", "restart"), ("rollout", "status", "--timeout=180s")):
                res = _kubectl(args.context, *cmd, "-n", APP_NS, "deployment/" + BFF_DEPLOY)
                if res.returncode != 0:
                    _kc.fail("kubectl %s failed: %s" % (" ".join(cmd), res.stderr.strip()[:200]))
        verify(forward.base, args.realm, args.context, secret)
        _kc.log("DONE — re-run updates, never duplicates.")
    finally:
        forward.__exit__()


if __name__ == "__main__":
    main()
