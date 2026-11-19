#!/usr/bin/env python3
"""e2e_target — the ONE place the Python E2E lanes resolve WHERE they run, HOW they reach it
and WHO logs in (spec dev-env-eks T-5, spec e2e-public-dial).

Set by ``scripts/e2e-local.sh`` through ``scripts/lib/e2e-target.sh`` (its shell twin). The
default target is the dev EKS env (rule G13); the kind sandbox was removed (GitLab #1579 / #1588)
and ``E2E_TARGET=kind`` is refused. ``E2E_TARGET=preprod`` (GitLab #2292) is the prod cluster
before go-live: explicit only (``E2E_CONFIRM_TARGET`` must equal ``E2E_HOST``), public dial
only, and NO kube context from the runner — :func:`require_kube` / :func:`pg_exec` refuse.

====================  ==========================================================
env                   dev EKS (the default and only target)
====================  ==========================================================
E2E_TARGET            ``eks``
E2E_DIAL              ``public`` (default) | ``nginx`` — see below
E2E_HOST              DEV_EKS_HOST (``ci-agentos.frt.vn``) — REQUIRED
E2E_PORT              ``443`` (public URLs carry no port)
E2E_DIAL_PORT         ``9443`` (local ingress port-forward on 127.0.0.1, ``nginx`` only)
E2E_S3_DIAL_PORT      ``9080`` (same port-forward, ingress :80, ``nginx`` only)
E2E_KCTX              ``eks-agentos-dev``
E2E_PASSWORD_FILE     accounts file (REQUIRED, see :func:`account`)
E2E_OIDC_ISSUER       DEV_EKS_OIDC_ISSUER (the CI realm)
E2E_OIDC_CLIENT_FILE  the env's BFF client file (token minting)
====================  ==========================================================

``E2E_DIAL=public``: the socket goes where real DNS sends the public name (the Cloudflare edge,
as a user's browser does) and TLS is verified — :data:`DIAL` is :data:`ORIGIN`.
``E2E_DIAL=nginx`` (rollback window until ingress-nginx is removed, spec prod-istio-routing
T-9): the socket goes to ``127.0.0.1:<dial port>`` while URLs and the ``Host`` header keep the
public name — the ``curl --connect-to`` equivalent — and TLS is not verified.
Clients connect to ``(DIAL_HOST, dial_port(scheme))`` and use :func:`dial_tls`.

``E2E_PASSWORD_FILE`` (JSON, owner-only) accepts two shapes:

* flat ``{"finance.lead": "<password>", …}`` — the login name IS the demo name;
* mapped ``{"users": {"finance.lead": {"username": "e2e.finance.lead", "password": "…"}}}``
  — lanes keep naming the demo persona; the realm account behind it may differ.

CLI (for the shell lanes; prints to stdout, never to a log, never takes a secret on argv)::

    e2e_target.py login-body <demo-name>   # {"username","password"} JSON for curl --data @-
    e2e_target.py token <demo-name>        # an access token for that persona
    e2e_target.py ttl <demo-name>          # that token's lifetime in seconds (exp - iat)
"""
from __future__ import annotations

import json
import os
import ssl
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

_ENV = os.environ  # guardrail-ignore: standalone E2E CLI, runs outside the app (no Settings import) — TD-0366
_FORBIDDEN = "agentops"            # AgentOps v2 is LIVE on this machine
#: Cloudflare in front of the CI realm refuses urllib's default UA (403 "error code: 1010", #2248).
E2E_USER_AGENT = "agentos-e2e/1.0"
_RESERVED_LOCAL_PORTS = {80, 443, 8080, 8443}   # v2 (80/443) + other local tools (8080/8443)
#: The ONE sandbox context (scripts/lib/sandbox-targets.sh); kubectl reads KUBECONFIG from env.
SANDBOX_KCTX = "eks-agentos-dev"

TARGET = _ENV.get("E2E_TARGET", "eks")
#: ``preprod`` = the prod cluster before go-live (GitLab #2292): explicit only, never a default.
TARGETS = ("eks", "preprod")
if TARGET not in TARGETS:
    raise SystemExit(f"E2E_TARGET must be eks or preprod (the kind target was removed, "
                     f"GitLab #1579), got {TARGET!r}")
PREPROD = TARGET == "preprod"
#: How the socket reaches the target (scripts/lib/e2e-target.sh exports it).
DIAL_MODES = ("public", "nginx")
DIAL_MODE = _ENV.get("E2E_DIAL") or "public"
if DIAL_MODE not in DIAL_MODES:
    raise SystemExit(f"E2E_DIAL must be public or nginx, got {DIAL_MODE!r}")

HOST = _ENV.get("E2E_HOST", "")
if PREPROD:
    if not HOST or _ENV.get("E2E_CONFIRM_TARGET", "") != HOST:
        raise SystemExit("E2E_TARGET=preprod is the prod cluster: E2E_HOST and "
                         "E2E_CONFIRM_TARGET must name the same host")
    if DIAL_MODE != "public":
        raise SystemExit(f"E2E_TARGET=preprod dials public only, got E2E_DIAL={DIAL_MODE!r}")
PORT = int(_ENV.get("E2E_PORT") or 443)
#: The LOCAL forward ports (``nginx``). Kept in both modes, and still checked against the ports
#: reserved on this machine: a client that hard-codes 127.0.0.1 then fails loud (connection
#: refused) on ``public`` instead of reaching another local service.
DIAL_PORT = int(_ENV.get("E2E_DIAL_PORT") or 9443)
S3_DIAL_PORT = int(_ENV.get("E2E_S3_DIAL_PORT") or 9080)
#: Context name of a target the runner has no kube access to (preprod: prod's API is private,
#: read-only checks run on the jump). It names no context in any kubeconfig, so a lane that
#: still builds ``kubectl --context <KCTX>`` fails with "context … does not exist" — never the
#: silent current-context fallback an empty ``--context ""`` would take.
NO_KUBE_KCTX = "preprod-no-kube-context"
#: The ONE kube context of the target (kubectl reads KUBECONFIG from env).
if PREPROD:
    if _ENV.get("E2E_KCTX", NO_KUBE_KCTX) not in ("", NO_KUBE_KCTX):
        raise SystemExit("E2E_TARGET=preprod has no kube context from the runner; unset E2E_KCTX")
    KCTX = NO_KUBE_KCTX
    _ENV["KUBECONFIG"] = "/dev/null"   # a bare `kubectl` in a child process has no cluster either
else:
    KCTX = _ENV.get("E2E_KCTX") or SANDBOX_KCTX
    if KCTX != SANDBOX_KCTX:
        raise SystemExit(f"E2E_KCTX {KCTX!r} is not the v3 sandbox context {SANDBOX_KCTX!r}")
#: ``sh -c`` body that runs "$@" with PGPASSWORD read INSIDE the Postgres pod from the chart's
#: own secret file (generated by install-all) — never on argv, never in this process.
PG_IN_POD = ('PGPASSWORD="$(cat "${POSTGRES_PASSWORD_FILE:-/dev/null}" 2>/dev/null)"; '
             'PGPASSWORD="${PGPASSWORD:-${POSTGRES_PASSWORD:-}}"; export PGPASSWORD; exec "$@"')


def require_kube(what: str) -> str:
    """The target's kube context, or a loud refusal on a target the runner cannot reach by
    kubectl (preprod): a lane step that needs the cluster never passes by skipping it."""
    if PREPROD:
        raise SystemExit(f"{what} needs kubectl on the target; E2E_TARGET={TARGET} has no kube "
                         "context from the runner (run that check on the jump)")
    return KCTX


def pg_exec(*cmd: str) -> list[str]:
    """argv that runs ``cmd`` (psql / pg_dump as the app role) in the target's PG pod."""
    return ["kubectl", "--context", require_kube("psql in the Postgres pod"), "exec", "-n",
            "agentos-infra", "postgres-postgresql-0", "--", "sh", "-c", PG_IN_POD, "sh", *cmd]


#: The public origin (what a browser would type): no ``:443``.
ORIGIN = f"https://{HOST}" + ("" if PORT == 443 else f":{PORT}")
_LOOPBACK = "127.0.0.1"
#: The host the socket connects to: the public name (``public``) or loopback (``nginx``).
DIAL_HOST = HOST if DIAL_MODE == "public" else _LOOPBACK


def dial_port(scheme: str) -> int:
    """Port the socket connects to for a ``https``/``http`` URL of the target (or of
    ``s3.<host>``): the URL's own port on ``public``, the local forward on ``nginx``."""
    if scheme not in ("https", "http"):
        raise ValueError(f"dial_port: scheme must be https or http, got {scheme!r}")
    if DIAL_MODE == "public":
        return PORT if scheme == "https" else 80
    return DIAL_PORT if scheme == "https" else S3_DIAL_PORT


#: Base URL the socket goes to; ``Host``/SNI stay :data:`HOST` (equal to it on ``public``).
DIAL = ORIGIN if DIAL_MODE == "public" else f"https://{_LOOPBACK}:{DIAL_PORT}"


def dial_url(url: str) -> str:
    """Where to send a request for ``url`` (an API or presigned object URL of the target).

    ``public``: ``url`` itself (real DNS, the edge). ``nginx``: the same path + query at
    ``127.0.0.1:<dial_port(scheme)>`` — the caller keeps ``Host: <netloc of url>`` (SigV4 signs
    it, the ingress routes on it). A host that is not the target's (``HOST`` / ``s3.HOST``)
    fails loud on ``nginx`` instead of being silently sent to the local forward."""
    parts = urllib.parse.urlsplit(url)
    port = dial_port(parts.scheme)            # validates the scheme in both modes
    if DIAL_MODE == "public":
        return url
    if parts.hostname not in (HOST, f"s3.{HOST}"):
        raise ValueError(f"dial_url: {parts.hostname!r} is not the target host {HOST!r}")
    return urllib.parse.urlunsplit((parts.scheme, f"{_LOOPBACK}:{port}", parts.path,
                                    parts.query, ""))


class Account(NamedTuple):
    username: str
    password: str


def assert_sandbox() -> None:
    """Fail loud on a target that is not the v3 sandbox (v2 by name, no host, or a local dial
    port reserved on this machine)."""
    if not HOST:
        raise SystemExit("E2E_HOST is required (run via scripts/e2e-local.sh)")
    if _FORBIDDEN in HOST or _FORBIDDEN in ORIGIN:
        raise SystemExit(f"refusing a target that names v2: {ORIGIN}")
    if {DIAL_PORT, S3_DIAL_PORT} & _RESERVED_LOCAL_PORTS:
        raise SystemExit(f"refusing local ports {DIAL_PORT}/{S3_DIAL_PORT}: "
                         f"{sorted(_RESERVED_LOCAL_PORTS)} are reserved on this machine")


def _owner_only_json(path: Path, what: str) -> object:
    if not path.is_file():
        raise SystemExit(f"{what} not found: {path}")
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise SystemExit(f"{what} {path} is readable by group/other — chmod 600 it")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SystemExit(f"{what} {path} is not valid JSON ({type(exc).__name__})") from None


@lru_cache(maxsize=1)
def _accounts() -> dict[str, Account]:
    raw = _ENV.get("E2E_PASSWORD_FILE", "").strip()
    if not raw:
        raise SystemExit("E2E_PASSWORD_FILE is required (scripts/e2e-local.sh sets it)")
    return parse_accounts(_owner_only_json(Path(raw), "E2E_PASSWORD_FILE"))


def parse_accounts(data: object) -> dict[str, Account]:
    """Both documented shapes → ``{demo name: Account}``. Anything else fails loud."""
    if isinstance(data, dict) and isinstance(data.get("users"), dict):
        out: dict[str, Account] = {}
        for name, entry in data["users"].items():
            if not (isinstance(entry, dict) and isinstance(entry.get("password"), str)
                    and entry["password"]):
                raise SystemExit(f"E2E_PASSWORD_FILE users[{name!r}] needs a non-empty password")
            user = entry.get("username", name)
            if not (isinstance(user, str) and user.strip()):
                raise SystemExit(f"E2E_PASSWORD_FILE users[{name!r}].username must be a string")
            out[name] = Account(user.strip(), entry["password"])
        return out
    if isinstance(data, dict) and data and all(isinstance(v, str) and v for v in data.values()):
        return {name: Account(name, pw) for name, pw in data.items()}
    raise SystemExit('E2E_PASSWORD_FILE: expected {"<user>": "<password>"} or '
                     '{"users": {"<demo name>": {"username": "...", "password": "..."}}}')


def account(name: str) -> Account:
    """The realm account behind ``name`` — a demo persona, or the realm login name it maps to
    (so a lane may hold the resolved username and still log in with it). An unknown name
    fails loud; so does a missing accounts file (there is no default password)."""
    accounts = _accounts()
    if name in accounts:
        return accounts[name]
    for acct in accounts.values():
        if acct.username == name:
            return acct
    raise SystemExit(f"E2E_PASSWORD_FILE has no account for {name!r} "
                     f"(personas: {', '.join(sorted(accounts))})")


def username(name: str) -> str:
    """Login name of persona ``name`` — what a lane asserts on (``preferred_username``)."""
    return account(name).username


def dial_tls() -> ssl.SSLContext:
    """TLS context for the target's dial: verified on ``public`` (the Cloudflare edge serves
    a publicly trusted certificate); off on ``nginx`` (the forwarded ingress is not the edge)
    — for THIS dial only."""
    ctx = ssl.create_default_context()
    if DIAL_MODE == "nginx":
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


#: Former name, still imported by lanes outside spec e2e-public-dial (device_e2e_lib): it
#: follows the dial mode too, so those lanes verify TLS on ``public``.
insecure_tls = dial_tls


def token_request(name: str) -> tuple[str, dict[str, str], dict[str, str], bool]:
    """``(url, form, headers, verify_tls)`` of the password grant for persona ``name``.

    The CI realm's own token endpoint (a real, publicly trusted certificate ⇒ verified) with
    this env's BFF client — the only client of the env on that realm."""
    acct = account(name)
    form = {"grant_type": "password", "username": acct.username,
            "password": acct.password, "scope": "openid"}
    issuer = _ENV.get("E2E_OIDC_ISSUER", "").rstrip("/")
    if not issuer.startswith("https://"):
        raise SystemExit("E2E_OIDC_ISSUER (https realm URL) is required")
    client = _owner_only_json(Path(_ENV.get("E2E_OIDC_CLIENT_FILE", "")), "E2E_OIDC_CLIENT_FILE")
    if not (isinstance(client, dict) and client.get("client_id") and client.get("client_secret")):
        raise SystemExit("E2E_OIDC_CLIENT_FILE needs client_id and client_secret")
    form["client_id"] = str(client["client_id"])
    form["client_secret"] = str(client["client_secret"])
    return (f"{issuer}/protocol/openid-connect/token", form,
            {"User-Agent": E2E_USER_AGENT}, True)


def mint_token(name: str, timeout: float = 30.0) -> str:
    """A real access token for persona ``name`` (no dev auth anywhere)."""
    url, form, headers, verify = token_request(name)
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(),
                                 headers={**headers, "Content-Type":
                                          "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=None if verify else insecure_tls()) as resp:
            return str(json.load(resp)["access_token"])
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"login refused for {name} ({account(name).username}): "
                         f"HTTP {exc.code} {exc.read()[:200]!r}") from None


def token_ttl(token: str) -> int:
    """``exp - iat`` of an access token: the realm's access-token lifespan, read from what
    it actually issued (a lane that must outlive one token waits on THIS, not a constant)."""
    import base64

    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return int(claims["exp"]) - int(claims["iat"])
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"access token has no readable exp/iat ({type(exc).__name__})") from None


def _main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("login-body", "token", "ttl"):
        print("usage: e2e_target.py login-body|token|ttl <demo-name>", file=sys.stderr)
        return 2
    assert_sandbox()
    if argv[0] == "login-body":
        acct = account(argv[1])
        print(json.dumps({"username": acct.username, "password": acct.password}))
    elif argv[0] == "ttl":
        print(token_ttl(mint_token(argv[1])))
    else:
        print(mint_token(argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
