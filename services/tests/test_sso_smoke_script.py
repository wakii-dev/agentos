"""``scripts/sso-smoke.sh`` — read-only SSO redirect-chain smoke (spec v3-identity-access-layer R-6b).

The script walks ``/bff/auth/oidc/start?idp=…`` → Keycloak auth → broker → company IdP login,
one hop at a time, and must name the broken hop. These tests run it against a canned chain
served by ``http.server`` on 127.0.0.1 — no network, no Keycloak, no credential.
"""
from __future__ import annotations

import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "sso-smoke.sh"

pytestmark = pytest.mark.skipif(shutil.which("curl") is None, reason="curl is not installed")

LOGIN_PAGE = b"<html><body><form id='kc-form-login'>Sign in</form></body></html>"
KC_ERROR_PAGE = (
    b"<html><body><div id='kc-error-message'><p>We are sorry...</p>"
    b"<p>Invalid parameter: redirect_uri</p></div></body></html>"
)
#: query-string secrets the chain carries; none may ever reach the output
SECRETS = ("STATE-SECRET-1", "NONCE-SECRET-2", "PKCE-SECRET-3", "SESSION-CODE-4")


def _routes(base: str, scenario: str, idp: str) -> dict[str, tuple[int, str | None, bytes]]:
    """path → (status, Location, body). Mixes absolute and relative Locations.

    Only the ``frt-identity`` broker endpoint exists, so any other alias 404s at its broker.
    """
    kc_auth = (
        "/realms/agentos/protocol/openid-connect/auth"
        f"?client_id=agentos-bff&state={SECRETS[0]}&nonce={SECRETS[1]}"
        f"&code_challenge={SECRETS[2]}&kc_idp_hint={idp}"
    )
    broker = f"/realms/agentos/broker/{idp}/login?session_code={SECRETS[3]}"
    idp_auth = f"/realms/idp-sim/protocol/openid-connect/auth?state={SECRETS[0]}"
    routes: dict[str, tuple[int, str | None, bytes]] = {
        "/bff/auth/oidc/start": (302, base + kc_auth, b""),
        "/realms/agentos/protocol/openid-connect/auth": (302, broker, b""),  # relative
        "/realms/agentos/broker/frt-identity/login": (303, base + idp_auth, b""),
        "/realms/idp-sim/protocol/openid-connect/auth": (200, None, LOGIN_PAGE),
    }
    if scenario == "broker_500":
        routes["/realms/agentos/broker/frt-identity/login"] = (500, None, b"boom")
    elif scenario == "kc_error_page":
        routes["/realms/agentos/protocol/openid-connect/auth"] = (200, None, KC_ERROR_PAGE)
    elif scenario == "kc_form":  # hint ignored → Keycloak's own form, chain never reaches IdP
        routes["/realms/agentos/protocol/openid-connect/auth"] = (200, None, LOGIN_PAGE)
    elif scenario == "no_location":
        routes["/bff/auth/oidc/start"] = (302, None, b"")
    return routes


@pytest.fixture()
def fake_chain():
    state: dict[str, object] = {"scenario": "happy", "cookies_seen": []}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — http.server API
            base = f"http://127.0.0.1:{self.server.server_port}"
            state["cookies_seen"].append(self.headers.get("Cookie"))
            idp = parse_qs(urlsplit(self.path).query).get("idp", [state.get("idp", "")])[0]
            state["idp"] = idp or state.get("idp", "")
            routes = _routes(base, str(state["scenario"]), str(state["idp"]))
            status, location, body = routes.get(urlsplit(self.path).path, (404, None, b"nf"))
            self.send_response(status)
            if location is not None:
                self.send_header("Location", location)
            self.send_header("Set-Cookie", "KC_RESTART=COOKIE-SECRET-5; Path=/; HttpOnly")
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep pytest output clean
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state["base"] = f"http://127.0.0.1:{server.server_port}"
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=60, check=False
    )


def test_happy_chain_exits_zero_with_hop_table(fake_chain):
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    assert res.returncode == 0, res.stdout + res.stderr
    rows = [line.split() for line in res.stdout.splitlines() if line.startswith("frt-identity ")]
    assert [r[1] for r in rows] == ["bff-start", "keycloak-auth", "broker", "idp-login"]
    assert [r[3] for r in rows] == ["302", "302", "303", "200"]
    assert rows[0][2] == "127.0.0.1:{}/bff/auth/oidc/start".format(
        str(fake_chain["base"]).rsplit(":", 1)[1]
    )
    assert rows[2][2].endswith("/realms/agentos/broker/frt-identity/login")
    assert rows[0][4].startswith("127.0.0.1:")  # Location host, not the full URL
    assert rows[3][4] == "-"
    assert "all chains OK" in res.stdout


def test_no_query_string_or_cookie_value_in_output(fake_chain):
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    for secret in (*SECRETS, "COOKIE-SECRET-5", "client_id", "kc_idp_hint"):
        assert secret not in out
    assert "?" not in out


def test_transient_jar_only_no_user_cookie_on_first_hop(fake_chain):
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    assert res.returncode == 0, res.stdout + res.stderr
    seen = fake_chain["cookies_seen"]
    assert seen[0] is None  # nothing sent before the chain set anything
    assert all(c in (None, "KC_RESTART=COOKIE-SECRET-5") for c in seen)


def test_broker_500_fails_naming_broker(fake_chain):
    fake_chain["scenario"] = "broker_500"
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    assert res.returncode != 0
    assert "FAIL [frt-identity] broker: HTTP 500" in res.stderr


def test_keycloak_error_page_fails(fake_chain):
    fake_chain["scenario"] = "kc_error_page"
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    assert res.returncode != 0
    assert "keycloak-auth: Keycloak error page" in res.stderr


def test_chain_ending_before_idp_login_fails(fake_chain):
    fake_chain["scenario"] = "kc_form"
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    assert res.returncode != 0
    assert "keycloak-auth: chain ended (HTTP 200) before the IdP login page" in res.stderr


def test_redirect_without_location_fails(fake_chain):
    fake_chain["scenario"] = "no_location"
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity")
    assert res.returncode != 0
    assert "bff-start: HTTP 302 redirect without Location" in res.stderr


def test_one_broken_idp_fails_the_run(fake_chain):
    # the fake only serves the frt-identity broker → frt-identity-lc 404s at its broker
    res = _run(str(fake_chain["base"]), "--idp", "frt-identity", "--idp", "frt-identity-lc")
    assert res.returncode != 0
    assert "OK   [frt-identity]" in res.stdout
    assert "BROKEN chain(s): frt-identity-lc" in res.stderr


@pytest.mark.parametrize(
    "args, message",
    [
        (["http://ci-agentos.example.com"], "plain http is allowed only for localhost"),
        (["https://ci-agentos.example.com", "--insecure"], "--insecure refused"),
        (["https://agentos.test:8443", "--idp", "bad alias"], "invalid idp alias"),
        ([], "missing <base-url>"),
    ],
)
def test_usage_guards_refuse_before_any_request(args, message):
    res = _run(*args)
    assert res.returncode == 2
    assert message in res.stderr


def test_help():
    res = _run("--help")
    assert res.returncode == 0
    assert "--insecure" in res.stdout and "frt-identity-lc" in res.stdout
