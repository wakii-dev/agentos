#!/usr/bin/env python3
"""verify-pkce-login.py — prove the `rai-cowork` PKCE login really works.

OQ-2 exit gate. Runs the FULL Authorization Code + PKCE (S256) flow that RAI Cowork
runs, against the live kind cluster, THROUGH THE INGRESS — no port-forward, no
TestClient, no mock (rules.md §5.8: anything that bypasses the ingress rewrite, the
real Keycloak and the real auth is a false pass).

WHAT IT ASSERTS, in order (each line prints PASS/FAIL; exit != 0 on any FAIL)
  1  discovery   GET  /auth/realms/<realm>/.well-known/openid-configuration -> 200
                 and `issuer` == the expected PUBLIC issuer, and every advertised
                 endpoint sits under the same public base (an in-cluster URL leaking
                 into `authorization_endpoint` is what broke Cowork before OQ-2).
  2  authorize   GET  authorization_endpoint?... (PKCE S256, loopback redirect) -> the
                 real HTML login page, from which the form action is read.
  3  login       POST that form action with username/password + the KC cookies ->
                 302 to http://127.0.0.1:<port>/callback?code=…&state=… with the SAME
                 `state` (a mismatch means the flow was crossed/forged).
  4  token       POST token_endpoint (code + code_verifier, PUBLIC client, no secret)
                 -> 200 with access_token whose `iss` == the expected issuer and
                 `aud` carries `agentos-api` (without that audience mapper every API
                 call is 401 — provision-rai-cowork.py §2).
  5  api         GET  /api/auth/me with that Bearer -> 200. This is the whole point:
                 a token minted through the BROWSER path is accepted by the core,
                 which verifies the issuer string while fetching JWKS in-cluster.
  6  refresh     POST token_endpoint grant_type=refresh_token -> 200 (a working day
                 without re-typing a password), and reports the session envelope.

NO TOKEN, CODE, VERIFIER OR PASSWORD IS EVER PRINTED — only lengths and claim names.

USAGE
  python3 infra/keycloak/verify-pkce-login.py                       # finance.lead/demo
  python3 infra/keycloak/verify-pkce-login.py --username hr.lead --password demo
  (TLS verification is off for the self-signed sandbox host ONLY — the --host guard
   below refuses anything that is not this sandbox.)
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.cookies
import json
import os
import re
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

HOST_DEFAULT = "agentos.localhost:8443"
RESOLVE_IP = "127.0.0.1"            # the kind hostPort; `agentos.test` is not in /etc/hosts
REALM_DEFAULT = "agentos"
CLIENT_ID = "rai-cowork"            # apps/cowork/src-tauri/src/auth.rs:33
API_AUDIENCE = "agentos-api"        # services/api/config.py:40
SCOPE = "openid profile email"      # apps/cowork/src-tauri/src/auth.rs:208 — verbatim
LOOPBACK_PORT = 51789               # any port: realm registers http://127.0.0.1/callback (KC ignores the loopback port)
BANNED_TOKEN = "agentops"           # v2 is LIVE on this machine — never aim here
ALLOWED_HOSTS = ("agentos.test", "agentos.localhost")

_FAILURES = []


def ok(tag: str, msg: str) -> None:
    print("[%s] PASS %s" % (tag, msg))


def bad(tag: str, msg: str) -> None:
    _FAILURES.append(tag)
    print("[%s] FAIL %s" % (tag, msg))


def die(msg: str) -> "None":
    print("verify-pkce-login: \u2717 " + msg, file=sys.stderr)
    raise SystemExit(2)


def assert_sandbox(host: str) -> None:
    hostname = host.split(":")[0].lower()
    if BANNED_TOKEN in host:
        die("refusing: host %r contains %r (AgentOps v2)" % (host, BANNED_TOKEN))
    if hostname not in ALLOWED_HOSTS:
        die("refusing: host %r is not the AgentOS sandbox (allowed: %s)"
            % (hostname, ", ".join(ALLOWED_HOSTS)))


class Session(object):
    """Minimal cookie-aware HTTP client pinned to the sandbox ingress.

    `agentos.test` is deliberately NOT in /etc/hosts (the bootstrap needs no sudo), so
    the TCP connection goes to 127.0.0.1 while the Host header and the TLS SNI stay
    `agentos.test` — the curl `--resolve` trick, in Python. Redirects are NEVER
    followed automatically: step 3 has to read the 302 to the loopback callback, and
    an auto-follow would turn that into a connection error to a port nobody is
    listening on."""

    def __init__(self, host: str):
        self.host = host
        self.hostname = host.split(":")[0]
        self.port = int(host.split(":")[1]) if ":" in host else 443
        self.cookies = {}
        # Self-signed sandbox certificate. Scoped by assert_sandbox() above, and the
        # same posture the repo's own curl commands use (`curl -sk --resolve …`).
        self.ctx = ssl._create_unverified_context()  # noqa: S323 - local self-signed host only

    def request(self, method, url, body=None, headers=None, extra_cookies=True):
        parts = urllib.parse.urlsplit(url)
        # Dial the IP, keep the name for Host + SNI.
        dial = urllib.parse.urlunsplit(
            (parts.scheme, "%s:%d" % (RESOLVE_IP, self.port), parts.path, parts.query, ""))
        hdrs = {"Host": self.host, "Accept": "*/*"}
        if extra_cookies and self.cookies:
            hdrs["Cookie"] = "; ".join("%s=%s" % kv for kv in self.cookies.items())
        if headers:
            hdrs.update(headers)
        data = body.encode() if isinstance(body, str) else body
        req = urllib.request.Request(dial, data=data, method=method, headers=hdrs)
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=self.ctx), _NoRedirect())
        try:
            resp = opener.open(req, timeout=30)
            status, raw, info = resp.status, resp.read(), resp.info()
        except urllib.error.HTTPError as exc:
            status, raw, info = exc.code, exc.read(), exc.headers
        self._absorb(info)
        return status, raw.decode("utf-8", "replace"), info

    def _absorb(self, info) -> None:
        for value in info.get_all("Set-Cookie") or []:
            jar = http.cookies.SimpleCookie()
            jar.load(value)
            for name, morsel in jar.items():
                self.cookies[name] = morsel.value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the real rai-cowork PKCE login through the ingress.")
    add = parser.add_argument
    add("--host", default=os.environ.get("AGENTOS_HOST", HOST_DEFAULT))  # guardrail-ignore: ops CLI
    add("--realm", default=os.environ.get("KC_REALM", REALM_DEFAULT))    # guardrail-ignore: ops CLI
    add("--username", default="finance.lead")
    add("--password", default="demo", help="LOCAL dev password of the seeded roster")
    args = parser.parse_args()
    assert_sandbox(args.host)

    base = "https://%s" % args.host
    public_issuer = "%s/auth/realms/%s" % (base, args.realm)
    sess = Session(args.host)

    # ── 1. discovery ─────────────────────────────────────────────────────────
    status, body, _ = sess.request("GET", public_issuer + "/.well-known/openid-configuration")
    if status != 200:
        bad("1-discovery", "HTTP %d from %s/.well-known/openid-configuration" % (status, public_issuer))
        return finish()
    doc = json.loads(body)
    if doc.get("issuer") != public_issuer:
        bad("1-discovery", "issuer=%r, expected %r" % (doc.get("issuer"), public_issuer))
    else:
        ok("1-discovery", "issuer=%s" % doc["issuer"])
    leaked = [k for k in ("authorization_endpoint", "token_endpoint", "jwks_uri", "end_session_endpoint")
              if not str(doc.get(k, "")).startswith(public_issuer)]
    if leaked:
        bad("1-endpoints", "endpoint(s) not under the public base: %s" % ", ".join(
            "%s=%s" % (k, doc.get(k)) for k in leaked))
    else:
        ok("1-endpoints", "authorization/token/jwks/end_session all under %s" % public_issuer)
    if "S256" not in (doc.get("code_challenge_methods_supported") or []):
        bad("1-pkce", "realm does not advertise S256: %r" % doc.get("code_challenge_methods_supported"))
    else:
        ok("1-pkce", "code_challenge_methods_supported includes S256")

    # ── 2. authorize → login page ────────────────────────────────────────────
    verifier = b64url(secrets.token_bytes(32))
    challenge = b64url(hashlib.sha256(verifier.encode()).digest())
    state = b64url(secrets.token_bytes(16))
    redirect_uri = "http://%s:%d/callback" % (RESOLVE_IP, LOOPBACK_PORT)
    query = urllib.parse.urlencode({
        "response_type": "code", "client_id": CLIENT_ID, "state": state,
        "scope": SCOPE, "redirect_uri": redirect_uri,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    status, page, _ = sess.request("GET", "%s?%s" % (doc["authorization_endpoint"], query))
    if status != 200:
        bad("2-authorize", "HTTP %d from authorization_endpoint" % status)
        return finish()
    match = re.search(r'action="([^"]+)"', page)
    if not match:
        bad("2-authorize", "login page carried no form action (%d bytes)" % len(page))
        return finish()
    action = match.group(1).replace("&amp;", "&")
    if not action.startswith(base + "/auth/"):
        bad("2-authorize", "form action is not on the public base: %s" % action[:120])
    else:
        ok("2-authorize", "login page rendered, form action under %s/auth/ (%d bytes, %d cookie(s))"
           % (base, len(page), len(sess.cookies)))
    missing_assets = []
    for asset in sorted(set(re.findall(r'(?:href|src)="(/auth/resources/[^"]+)"', page)))[:4]:
        st, _, _ = sess.request("GET", base + asset.replace("&amp;", "&"))
        if st != 200:
            missing_assets.append("%s -> %d" % (asset, st))
    if missing_assets:
        bad("2-assets", "login theme asset(s) not served: %s" % "; ".join(missing_assets))
    else:
        ok("2-assets", "login theme assets served through /auth/resources/*")

    # ── 3. post credentials → 302 to the loopback callback ───────────────────
    status, _, info = sess.request(
        "POST", action,
        body=urllib.parse.urlencode({"username": args.username, "password": args.password,
                                     "credentialId": ""}),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    location = info.get("Location") or ""
    if status not in (302, 303) or not location:
        bad("3-login", "expected a 302 to the callback, got HTTP %d (location=%r)" % (status, location[:120]))
        return finish()
    returned = urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)
    if not location.startswith(redirect_uri):
        bad("3-login", "redirect went to %s, expected %s" % (location.split("?")[0], redirect_uri))
        return finish()
    if returned.get("state", [""])[0] != state:
        bad("3-login", "state mismatch — the callback does not belong to this flow")
        return finish()
    code = returned.get("code", [""])[0]
    if not code:
        bad("3-login", "callback carried no code (error=%r)" % returned.get("error"))
        return finish()
    ok("3-login", "%s authenticated -> 302 %s?code=<%d chars>&state=<match>"
       % (args.username, redirect_uri, len(code)))

    # ── 4. code + verifier → tokens ──────────────────────────────────────────
    status, body, _ = sess.request(
        "POST", doc["token_endpoint"],
        body=urllib.parse.urlencode({
            "grant_type": "authorization_code", "client_id": CLIENT_ID,
            "code": code, "redirect_uri": redirect_uri, "code_verifier": verifier}),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    if status != 200:
        bad("4-token", "HTTP %d from token_endpoint" % status)
        return finish()
    tokens = json.loads(body)
    access, refresh = tokens.get("access_token", ""), tokens.get("refresh_token", "")
    if not access or not refresh:
        bad("4-token", "response missing access_token/refresh_token (keys: %s)" % sorted(tokens))
        return finish()
    claims = json.loads(base64.urlsafe_b64decode(
        access.split(".")[1] + "=" * (-len(access.split(".")[1]) % 4)))
    if claims.get("iss") != public_issuer:
        bad("4-token", "token iss=%r, expected %r" % (claims.get("iss"), public_issuer))
    else:
        ok("4-token", "access_token minted via PKCE: iss=%s, expires_in=%s"
           % (claims["iss"], tokens.get("expires_in")))
    # The host signs the device-enrolment proof with the token's `sub`; Keycloak >= 25
    # only emits it through the `basic` client scope (provision-rai-cowork.py).
    if not claims.get("sub"):
        bad("4-sub", "access_token has no `sub` claim — client is missing the `basic` "
            "scope; device linking fails with not_authenticated")
    else:
        ok("4-sub", "access_token carries `sub` (device enrolment can sign its proof)")
    aud = claims.get("aud")
    aud_list = aud if isinstance(aud, list) else [aud]
    if API_AUDIENCE not in aud_list:
        bad("4-audience", "aud=%r lacks %r — every API call would be 401" % (aud, API_AUDIENCE))
    else:
        ok("4-audience", "aud includes %s; chain=%r" % (API_AUDIENCE, claims.get("chain")))

    # ── 5. the core accepts a browser-minted token ───────────────────────────
    status, body, _ = Session("agentos.test:8443").request("GET", "https://agentos.test:8443/api/auth/me",
                                   headers={"Authorization": "Bearer " + access})
    if status != 200:
        bad("5-api", "GET /api/auth/me -> HTTP %d  %s" % (status, body[:160]))
    else:
        me = json.loads(body)
        ok("5-api", "/api/auth/me 200 — username=%s, roles=%d, capabilities=%d"
           % (me.get("username"), len(me.get("roles") or []), len(me.get("capabilities") or [])))

    # ── 6. refresh (work all day without re-typing the password) ─────────────
    status, body, _ = sess.request(
        "POST", doc["token_endpoint"],
        body=urllib.parse.urlencode({"grant_type": "refresh_token", "client_id": CLIENT_ID,
                                     "refresh_token": refresh}),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    if status != 200:
        bad("6-refresh", "HTTP %d from refresh_token grant  %s" % (status, body[:160]))
    else:
        fresh = json.loads(body)
        if not fresh.get("access_token"):
            bad("6-refresh", "refresh response carried no access_token")
        else:
            ok("6-refresh", "refresh_token grant 200 — new access_token expires_in=%s, "
                            "refresh_expires_in=%s" % (fresh.get("expires_in"),
                                                       fresh.get("refresh_expires_in")))
    finish()


def finish() -> None:
    if _FAILURES:
        print("\nFAILED: %s" % ", ".join(_FAILURES))
        raise SystemExit(1)
    print("\nALL PASS — rai-cowork can log in with PKCE through %s" % HOST_DEFAULT)


if __name__ == "__main__":
    main()
