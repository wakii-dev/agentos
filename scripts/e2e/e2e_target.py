#!/usr/bin/env python3
"""e2e_target — the ONE place the Python E2E lanes resolve WHERE they run and WHO logs in
(spec dev-env-eks T-5).

Set by ``scripts/e2e-local.sh`` through ``scripts/lib/e2e-target.sh`` (its shell twin);
every default below is today's kind sandbox, so a kind run is byte-identical:

==================  =====================  ==============================================
env                 kind default           dev EKS (``--target eks``)
==================  =====================  ==============================================
E2E_TARGET          ``kind``               ``eks``
E2E_HOST            ``agentos.test``       DEV_EKS_HOST (``dev-agentos.frt.vn``)
E2E_PORT            ``8443``               ``443`` (public URLs carry no port)
E2E_DIAL_PORT       = E2E_PORT             ``9443`` (ingress port-forward on 127.0.0.1)
E2E_S3_DIAL_PORT    ``8080``               ``9080`` (same port-forward, ingress :80)
E2E_PASSWORD_FILE   unset ⇒ ``demo``       accounts file (REQUIRED, see :func:`account`)
E2E_OIDC_ISSUER     —                      DEV_EKS_OIDC_ISSUER (the CI realm)
E2E_OIDC_CLIENT_FILE —                     the env's BFF client file (token minting)
==================  =====================  ==============================================

The socket always goes to ``127.0.0.1:<dial port>`` while URLs and the ``Host`` header keep
the public name — the ``curl --connect-to`` equivalent, so the real ingress routes exactly
as it would for a browser.

``E2E_PASSWORD_FILE`` (JSON, owner-only) accepts two shapes:

* flat ``{"finance.lead": "<password>", …}`` — the login name IS the demo name;
* mapped ``{"users": {"finance.lead": {"username": "e2e.finance.lead", "password": "…"}}}``
  — lanes keep naming the demo persona; the realm account behind it may differ.

CLI (for the shell lanes; prints to stdout, never to a log, never takes a secret on argv)::

    e2e_target.py login-body <demo-name>   # {"username","password"} JSON for curl --data @-
    e2e_target.py token <demo-name>        # an access token for that persona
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
_RESERVED_LOCAL_PORTS = {80, 443, 8080, 8443}   # v2 (80/443) and the v3 kind sandbox

TARGET = _ENV.get("E2E_TARGET", "kind")
if TARGET not in ("kind", "eks"):
    raise SystemExit(f"E2E_TARGET must be kind or eks, got {TARGET!r}")
_KIND = TARGET == "kind"

HOST = _ENV.get("E2E_HOST") or ("agentos.test" if _KIND else "")
PORT = int(_ENV.get("E2E_PORT") or (8443 if _KIND else 443))
DIAL_PORT = int(_ENV.get("E2E_DIAL_PORT") or (PORT if _KIND else 9443))
S3_DIAL_PORT = int(_ENV.get("E2E_S3_DIAL_PORT") or (8080 if _KIND else 9080))
#: The ONE kube context of the target (kubectl reads KUBECONFIG from the env on EKS).
KCTX = _ENV.get("E2E_KCTX") or ("kind-agentos" if _KIND else "eks-agentos-dev")
if KCTX not in ("kind-agentos", "eks-agentos-dev"):
    raise SystemExit(f"E2E_KCTX {KCTX!r} is not a v3 sandbox context")
#: ``sh -c`` body that runs "$@" with PGPASSWORD read INSIDE the Postgres pod from the chart's
#: own secret file (kind: the dev pair; EKS: generated) — never on argv, never in this process.
PG_IN_POD = ('PGPASSWORD="$(cat "${POSTGRES_PASSWORD_FILE:-/dev/null}" 2>/dev/null)"; '
             'PGPASSWORD="${PGPASSWORD:-${POSTGRES_PASSWORD:-}}"; export PGPASSWORD; exec "$@"')


def pg_exec(*cmd: str) -> list[str]:
    """argv that runs ``cmd`` (psql / pg_dump as the app role) in the target's PG pod."""
    return ["kubectl", "--context", KCTX, "exec", "-n", "agentos-infra",
            "postgres-postgresql-0", "--", "sh", "-c", PG_IN_POD, "sh", *cmd]


#: The public origin (what a browser would type): no ``:443``.
ORIGIN = f"https://{HOST}" + ("" if PORT == 443 else f":{PORT}")
#: Where the socket goes.
DIAL = f"https://127.0.0.1:{DIAL_PORT}"


class Account(NamedTuple):
    username: str
    password: str


def assert_sandbox() -> None:
    """Fail loud on a target that is not a v3 sandbox (v2 by name, a bare host, or a local
    port that belongs to v2 / the kind sandbox when the target is EKS)."""
    if not HOST:
        raise SystemExit("E2E_HOST is required for E2E_TARGET=eks (run via scripts/e2e-local.sh)")
    if _FORBIDDEN in HOST or _FORBIDDEN in ORIGIN:
        raise SystemExit(f"refusing a target that names v2: {ORIGIN}")
    if _KIND and HOST not in {"agentos.test", "localhost", "127.0.0.1"}:
        raise SystemExit(f"refusing a non-sandbox host on kind: {HOST}")
    if not _KIND and ({DIAL_PORT, S3_DIAL_PORT} & _RESERVED_LOCAL_PORTS):
        raise SystemExit(f"refusing local ports {DIAL_PORT}/{S3_DIAL_PORT} for EKS: "
                         f"{sorted(_RESERVED_LOCAL_PORTS)} belong to v2 / the kind sandbox")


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
def _accounts() -> dict[str, Account] | None:
    raw = _ENV.get("E2E_PASSWORD_FILE", "").strip()
    if not raw:
        if not _KIND:
            raise SystemExit("E2E_PASSWORD_FILE is required for E2E_TARGET=eks "
                             "(scripts/e2e-local.sh --target eks sets it)")
        return None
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
    (so a lane may hold the resolved username and still log in with it). No file (kind) ⇒
    ``name`` / ``demo``, the seeded local roster. With a file, an unknown name fails loud."""
    accounts = _accounts()
    if accounts is None:
        return Account(name, "demo")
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


def insecure_tls() -> ssl.SSLContext:
    """The sandbox ingress serves a non-public certificate (kind: local CA; EKS: a
    self-signed leaf until the Cloudflare edge) — verification off for THIS dial only."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def token_request(name: str) -> tuple[str, dict[str, str], dict[str, str], bool]:
    """``(url, form, headers, verify_tls)`` of the password grant for persona ``name``.

    kind: the local realm through the ingress, public client ``agentos-web`` (unchanged).
    eks: the CI realm's own token endpoint (a real, publicly trusted certificate ⇒ verified)
    with this env's BFF client — the only client of the env on that realm."""
    acct = account(name)
    form = {"grant_type": "password", "username": acct.username,
            "password": acct.password, "scope": "openid"}
    if _KIND:
        form["client_id"] = "agentos-web"
        return (f"{DIAL}/auth/realms/agentos/protocol/openid-connect/token", form,
                {"Host": HOST}, False)
    issuer = _ENV.get("E2E_OIDC_ISSUER", "").rstrip("/")
    if not issuer.startswith("https://"):
        raise SystemExit("E2E_OIDC_ISSUER (https realm URL) is required for E2E_TARGET=eks")
    client = _owner_only_json(Path(_ENV.get("E2E_OIDC_CLIENT_FILE", "")), "E2E_OIDC_CLIENT_FILE")
    if not (isinstance(client, dict) and client.get("client_id") and client.get("client_secret")):
        raise SystemExit("E2E_OIDC_CLIENT_FILE needs client_id and client_secret")
    form["client_id"] = str(client["client_id"])
    form["client_secret"] = str(client["client_secret"])
    return f"{issuer}/protocol/openid-connect/token", form, {}, True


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


def _main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("login-body", "token"):
        print("usage: e2e_target.py login-body|token <demo-name>", file=sys.stderr)
        return 2
    assert_sandbox()
    if argv[0] == "login-body":
        acct = account(argv[1])
        print(json.dumps({"username": acct.username, "password": acct.password}))
    else:
        print(mint_token(argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
