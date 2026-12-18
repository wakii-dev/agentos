"""Offline tests for the shared-realm (``ain-*``) Keycloak provisioner.

Two layers, both without any Keycloak:

1. CONTRACT (fix: agentos-admin client) — the declared desired state matches what the API
   consumer ``services.runtime.keycloak_client.KeycloakAdminClient`` depends on. The
   consumer-side suite uses an in-memory FakeAdminClient and cannot catch a provisioning
   gap, so these are the detector.
2. DESIRED STATE v3 (spec v3-identity-access-layer R-2 / D-5, TD-0634) — the CLI runs
   against ``FakeKeycloak`` (an in-memory Admin REST that records every call) seeded from a
   fixture realm JSON: ``--plan`` prints ``+ create`` / ``~ update`` / ``= ok`` per item and
   writes nothing; ``--apply`` twice ⇒ the second run is all ``= ok``; a foreign realm is
   refused without ``--allow-realm``; no DELETE is ever sent; no secret reaches stdout;
   the ``agentos-api`` role list is ``VALID_ROLES − IMPLICIT_ROLES``.
"""
from __future__ import annotations

import copy
import importlib.util
import itertools
import json
import re
import sys
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

_KC_DIR = Path(__file__).resolve().parents[2] / "infra" / "keycloak"
_MODULE_PATH = _KC_DIR / "provision_ain_realm.py"

# The realm-management roles the /admin/users feature requires — the CONTRACT,
# independent of the module under test. Users: view/manage/query-users; GET /roles/{name}:
# view-realm; on the shared realm app roles are CLIENT roles on agentos-api, which
# keycloak_client.get_client_uuid / list_client_roles read via GET /clients[?clientId=]
# and /clients/{id}/roles ⇒ view-clients + query-clients (keycloak_client.py:306-330).
_CONTRACT_ADMIN_ROLES = {"view-users", "manage-users", "query-users", "view-realm",
                         "view-clients", "query-clients"}

_ORIGIN = "https://portal.example.test"
_BFF_SECRET = "bff-client-SECRET-0123456789abcdef"
_ADMIN_SECRET = "admin-client-SECRET-fedcba9876543210"
_ADMIN_PASS = "master-admin-PASSWORD-55aa55aa"
_TOKEN = "admin-ACCESS-TOKEN-zzzz9999"


def _load_provisioner():
    """Import the standalone ops CLI by file path (its siblings need the script dir)."""
    if str(_KC_DIR) not in sys.path:
        sys.path.insert(0, str(_KC_DIR))
    spec = importlib.util.spec_from_file_location("provision_ain_realm", _MODULE_PATH)
    assert spec and spec.loader, f"cannot load module spec from {_MODULE_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def prov():
    return _load_provisioner()


# ── 1. Contract ──────────────────────────────────────────────────────────────

def _admin_client_spec(prov) -> dict:
    return next((c for c in prov.desired_clients() if c["clientId"] == "agentos-admin"), None)


def test_admin_client_is_declared(prov):
    spec = _admin_client_spec(prov)
    assert spec is not None, "agentos-admin missing from desired_clients() — the fix is reverted"
    assert spec["publicClient"] is False
    assert spec["serviceAccountsEnabled"] is True
    assert spec.get("standardFlowEnabled", False) is False
    assert spec.get("directAccessGrantsEnabled", False) is False


def test_admin_sa_roles_match_contract(prov):
    assert set(prov.ADMIN_REALM_MGMT_ROLES) == _CONTRACT_ADMIN_ROLES


def test_plan_surfaces_admin_client_and_roles(prov):
    p = prov.plan(_ORIGIN)
    assert "agentos-admin" in p["clients"]
    assert set(p["agentos-admin_sa_realm_mgmt_roles"]) == _CONTRACT_ADMIN_ROLES


def test_client_id_matches_consumer(prov):
    from services.runtime.keycloak_client import KeycloakAdminClient

    ids = {c["clientId"] for c in prov.desired_clients()}
    assert KeycloakAdminClient._CLIENT_ID in ids


def test_role_list_is_valid_roles_minus_implicit(prov):
    from services.api.auth import IMPLICIT_ROLES, VALID_ROLES

    roles = prov.desired_state.app_roles()
    assert roles == sorted(VALID_ROLES - IMPLICIT_ROLES)
    assert "tenant.member" in VALID_ROLES and "tenant.member" not in roles
    assert not hasattr(prov, "APP_ROLES"), "hand-copied role list is back"
    assert prov.plan(_ORIGIN)["client_roles_on_agentos-api"] == roles


# ── 2. Fake Keycloak Admin REST ──────────────────────────────────────────────

class FakeKeycloak:
    """In-memory Admin REST for one realm. Unknown route ⇒ AssertionError (fail loud)."""

    def __init__(self, realm: str, state: dict):
        self.realm = realm
        self.s = copy.deepcopy(state)
        self.calls: list[tuple[str, str]] = []
        self.client_puts: list[tuple[str, dict]] = []
        self._ids = itertools.count(1)

    def _new_id(self) -> str:
        return "id-%04d" % next(self._ids)

    def _client(self, cid_uuid: str) -> dict:
        return next(c for c in self.s["clients"] if c["id"] == cid_uuid)

    def __call__(self, method, url, token, body=None):
        assert token == _TOKEN
        parts = urllib.parse.urlsplit(url)
        prefix = "/admin/realms/%s" % self.realm
        assert parts.path.startswith(prefix), url
        path, query = parts.path[len(prefix):], urllib.parse.parse_qs(parts.query)
        self.calls.append((method, path))
        body = copy.deepcopy(body)
        s = self.s
        m = re.fullmatch
        if (method, path) == ("GET", "/clients"):
            want = (query.get("clientId") or [None])[0]
            return [copy.deepcopy(c) for c in s["clients"] if want in (None, c["clientId"])]
        if (method, path) == ("POST", "/clients"):
            assert all(c["clientId"] != body["clientId"] for c in s["clients"])
            s["clients"].append(dict(body, id=self._new_id(), protocolMappers=[],
                                     roles=[], defaultScopes=[], optionalScopes=[]))
            return {}
        if g := m(r"/clients/([^/]+)", path):
            c = self._client(g[1])
            if method == "GET":
                return copy.deepcopy(c)
            assert method == "PUT"
            # Like Keycloak: mappers/scopes/roles are sub-resources (a client PUT ignores
            # them) and an absent ``secret`` keeps the stored one.
            keep = {k: c[k] for k in ("id", "protocolMappers", "roles", "defaultScopes",
                                      "optionalScopes") if k in c}
            if "secret" not in body and "secret" in c:
                keep["secret"] = c["secret"]
            self.client_puts.append((c["clientId"], body))
            c.clear()
            c.update(body, **keep)
            return {}
        if g := m(r"/clients/([^/]+)/client-secret", path):
            return {"type": "secret", "value": self._client(g[1]).get("secret")}
        if g := m(r"/clients/([^/]+)/roles", path):
            c = self._client(g[1])
            if method == "GET":
                return [dict(r) for r in c["roles"]]
            c["roles"].append(dict(body, id=self._new_id()))
            return {}
        if g := m(r"/clients/([^/]+)/protocol-mappers/models(?:/([^/]+))?", path):
            c = self._client(g[1])
            if method == "GET":
                return copy.deepcopy(c["protocolMappers"])
            if method == "POST":
                assert all(x["name"] != body["name"] for x in c["protocolMappers"])
                c["protocolMappers"].append(dict(body, id=self._new_id()))
                return {}
            i = next(i for i, x in enumerate(c["protocolMappers"]) if x["id"] == g[2])
            c["protocolMappers"][i] = body
            return {}
        if g := m(r"/clients/([^/]+)/(default|optional)-client-scopes(?:/([^/]+))?", path):
            key = g[2] + "Scopes"
            c = self._client(g[1])
            if method == "GET":
                return [x for x in s["clientScopes"] if x["name"] in c[key]]
            name = next(x["name"] for x in s["clientScopes"] if x["id"] == g[3])
            c[key].append(name)
            return {}
        if (method, path) == ("GET", "/client-scopes"):
            return copy.deepcopy(s["clientScopes"])
        if g := m(r"/clients/([^/]+)/service-account-user", path):
            return {"id": "sa-" + g[1]} if self._client(g[1]).get("serviceAccountsEnabled") else None
        if g := m(r"/users/([^/]+)/role-mappings/clients/([^/]+)", path):
            have = s["saRoles"].setdefault(g[1], [])
            if method == "GET":
                return [{"name": n} for n in have]
            have.extend(r["name"] for r in body)
            return {}
        if (method, path) == ("GET", "/groups"):
            return [{"id": g["id"], "name": g["name"], "path": "/" + g["name"]}
                    for g in s["groups"]]
        if (method, path) == ("POST", "/groups"):
            s["groups"].append({"id": self._new_id(), "name": body["name"], "children": []})
            return {}
        if g := m(r"/groups/([^/]+)/children", path):
            grp = next(x for x in s["groups"] if x["id"] == g[1])
            if method == "GET":
                return [dict(x) for x in grp["children"]]
            grp["children"].append({"id": self._new_id(), "name": body["name"]})
            return {}
        raise AssertionError(f"unexpected {method} {path}")


def _human_mappers_v2_style() -> list[dict]:
    """What a hand-configured v2-era client typically carries: groups mapper under the
    v2 name, an audience mapper, no identity_provider session note."""
    return [
        {"id": "m-groups", "name": "groups", "protocol": "openid-connect",
         "protocolMapper": "oidc-group-membership-mapper",
         "config": {"claim.name": "groups", "full.path": "true", "access.token.claim": "true",
                    "id.token.claim": "true", "userinfo.token.claim": "true"}},
        {"id": "m-aud", "name": "aud", "protocol": "openid-connect",
         "protocolMapper": "oidc-audience-mapper",
         "config": {"included.client.audience": "agentos-api", "access.token.claim": "true",
                    "id.token.claim": "false"}},
    ]


def _fixture_realm(prov) -> dict:
    """An ``ain-dev``-like realm: v2 leftovers present, v3 clients partly configured."""
    roles = prov.desired_state.app_roles()

    def client(cid, **kw):
        return dict({"id": "c-" + cid, "clientId": cid, "enabled": True,
                     "protocolMappers": [], "roles": [], "defaultScopes": [],
                     "optionalScopes": []}, **kw)

    return {
        "clients": [
            client("agentos-web", publicClient=True,
                   protocolMappers=_human_mappers_v2_style()),
            client("agentos-api", roles=[{"id": "r-%d" % i, "name": r}
                                         for i, r in enumerate(roles[1:])]),
            client("agentos-runtime-fptshop", serviceAccountsEnabled=True),
            client("agentos-runtime-long_chau", serviceAccountsEnabled=True),
            client("agentos-admin", serviceAccountsEnabled=True, secret="old-admin-secret"),
            client("realm-management", roles=[{"id": "rm-" + n, "name": n}
                                              for n in _CONTRACT_ADMIN_ROLES]),
            client("agentos-bff", publicClient=False, clientAuthenticatorType="client-secret",
                   standardFlowEnabled=True, directAccessGrantsEnabled=False,
                   implicitFlowEnabled=False, serviceAccountsEnabled=False,
                   fullScopeAllowed=True, secret=_BFF_SECRET,
                   redirectUris=[_ORIGIN + "/bff/auth/callback"], webOrigins=[],
                   attributes={"pkce.code.challenge.method": "S256",
                               "post.logout.redirect.uris": _ORIGIN + "/"},
                   protocolMappers=_human_mappers_v2_style(),
                   defaultScopes=["basic", "profile", "email"]),
        ],
        "clientScopes": [{"id": "s-" + n, "name": n}
                         for n in ("basic", "profile", "email", "roles", "offline_access",
                                   "web-origins")],
        "groups": [{"id": "g-chains", "name": "chains",
                    "children": [{"id": "g-fptshop", "name": "fptshop"}]}],
        "saRoles": {"sa-c-agentos-admin": ["view-users", "manage-users", "query-users"]},
    }


@pytest.fixture
def realm(prov, monkeypatch):
    """Install a FakeKeycloak as the provisioner transport; creds via env only."""
    def install(state=None, name="ain-dev"):
        fake = FakeKeycloak(name, state if state is not None else _fixture_realm(prov))
        monkeypatch.setattr(prov, "_http", fake)
        monkeypatch.setattr(prov, "get_token", lambda base: _TOKEN)
        return fake

    monkeypatch.setenv("KC_ADMIN_USER", "admin")
    monkeypatch.setenv("KC_ADMIN_PASS", _ADMIN_PASS)
    monkeypatch.setenv("KC_AGENTOS_ADMIN_SECRET", _ADMIN_SECRET)
    monkeypatch.delenv("KC_REALM", raising=False)
    monkeypatch.delenv("WEB_ORIGIN", raising=False)
    return install


def _run(prov, capsys, *args) -> tuple[str, list[str]]:
    prov.main(["--url", "http://127.0.0.1:18080", "--web-origin", _ORIGIN, *args])
    out = capsys.readouterr().out
    return out, [ln for ln in out.splitlines() if re.match(r"^[+~=] ", ln)]


def _line(lines, sym, what) -> bool:
    return any(re.fullmatch(r"%s \w+\s+%s(\s.*)?" % (re.escape(sym), re.escape(what)), ln)
               for ln in lines)


def test_plan_prints_expected_diff_and_writes_nothing(prov, realm, capsys):
    fake = realm()
    roles = prov.desired_state.app_roles()
    _out, lines = _run(prov, capsys, "--plan")

    assert {m for m, _ in fake.calls} == {"GET"}, "plan must not write"
    # agentos-bff: drifted flag + list attribute ⇒ ONE update line, mappers matched by shape.
    assert _line(lines, "~", "client agentos-bff")
    upd = next(ln for ln in lines if ln.startswith("~ update client agentos-bff"))
    assert "directAccessGrantsEnabled" in upd and "post.logout.redirect.uris" in upd
    assert _line(lines, "=", "mapper chain-groups on agentos-bff")      # matched v2 "groups"
    assert _line(lines, "=", "mapper agentos-api-audience on agentos-bff")
    assert _line(lines, "+", "mapper identity-provider on agentos-bff")
    assert _line(lines, "+", "mapper departments on agentos-bff")
    assert _line(lines, "+", "default scope roles on agentos-bff")
    assert _line(lines, "=", "default scope basic on agentos-bff")
    # rai-cowork absent ⇒ client + every mapper + scope planned as create.
    assert _line(lines, "+", "client rai-cowork")
    assert _line(lines, "+", "mapper identity-provider on rai-cowork")
    assert _line(lines, "+", "optional scope offline_access on rai-cowork")
    # roles / groups / admin SA
    assert _line(lines, "+", f"role {roles[0]} on agentos-api")
    assert _line(lines, "=", f"role {roles[1]} on agentos-api")
    assert _line(lines, "=", "group /chains/fptshop")
    assert _line(lines, "+", "group /chains/long_chau")
    assert _line(lines, "+", "agentos-admin SA role realm-management:view-clients")
    assert _line(lines, "~", "secret of agentos-admin (value not printed)")
    assert not any("tenant.member" in ln for ln in lines)


def test_apply_twice_second_run_is_all_ok(prov, realm, capsys):
    fake = realm()
    _run(prov, capsys, "--apply")
    out2, lines2 = _run(prov, capsys, "--apply")
    assert lines2 and all(ln.startswith("= ") for ln in lines2), [
        ln for ln in lines2 if not ln.startswith("= ")]
    assert "verify OK" in out2
    # The writes produced the v3 shape.
    bff = next(c for c in fake.s["clients"] if c["clientId"] == "agentos-bff")
    assert bff["directAccessGrantsEnabled"] is True and bff["fullScopeAllowed"] is True
    assert bff["secret"] == _BFF_SECRET
    assert all("secret" not in b for cid, b in fake.client_puts if cid == "agentos-bff"), \
        "a client PUT must never carry (or overwrite) the bff secret"
    assert set(bff["attributes"]["post.logout.redirect.uris"].split("##")) == {
        _ORIGIN + "/", _ORIGIN + "/login"}, "post-logout URIs are additive"
    assert {m["name"] for m in bff["protocolMappers"]} == {
        "groups", "aud", "identity-provider", "departments"}, "no duplicate mappers"
    cow = next(c for c in fake.s["clients"] if c["clientId"] == "rai-cowork")
    assert cow["publicClient"] is True and cow["attributes"]["pkce.code.challenge.method"] == "S256"
    # The app waits for the browser back from the logout before ending its own session (#3374).
    assert cow["attributes"]["post.logout.redirect.uris"] == "http://127.0.0.1/signed-out"
    api = next(c for c in fake.s["clients"] if c["clientId"] == "agentos-api")
    assert sorted(r["name"] for r in api["roles"]) == prov.desired_state.app_roles()
    assert sorted(fake.s["saRoles"]["sa-c-agentos-admin"]) == sorted(_CONTRACT_ADMIN_ROLES)


def test_admin_token_expiring_mid_run_is_renewed(prov, realm, monkeypatch, capsys):
    """master ``admin-cli`` tokens live 60 s; plan → apply → verify on a remote realm can
    outlive one. A 401 renews the token ONCE and retries (credentials read once)."""
    fake = realm()
    issued = iter(["tok-a", "tok-b", "tok-c", "tok-d", "tok-e", "tok-f", "tok-g", "tok-h"])
    state = {"current": "", "used": 0, "minted": 0}

    def mint(_base):
        state.update(current=next(issued), used=0, minted=state["minted"] + 1)
        return state["current"]

    def expiring(method, url, token, body=None):
        if token != state["current"] or state["used"] >= 40:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
        state["used"] += 1
        return fake(method, url, _TOKEN, body)

    monkeypatch.setattr(prov, "get_token", mint)
    monkeypatch.setattr(prov, "_http", expiring)
    out, _ = _run(prov, capsys, "--apply")
    assert "verify OK" in out
    assert state["minted"] > 1
    assert "tok-" not in out


def test_kind_shaped_bff_is_already_ok(prov, realm, capsys):
    """The desired agentos-bff equals what kind runs (template-rendered client + its
    mappers + realm default scopes) ⇒ plan reports it all ``= ok``."""
    state = _fixture_realm(prov)
    tpl = prov.desired_state._template_client("agentos-bff", _ORIGIN)
    kind_bff = dict(tpl, id="c-agentos-bff", roles=[], optionalScopes=[],
                    defaultScopes=["basic", "profile", "email", "roles", "web-origins"],
                    protocolMappers=[dict(m, id="k-%d" % i)
                                     for i, m in enumerate(tpl["protocolMappers"])])
    state["clients"] = [c for c in state["clients"] if c["clientId"] != "agentos-bff"]
    state["clients"].append(kind_bff)
    realm(state)
    _out, lines = _run(prov, capsys, "--plan")
    bff_lines = [ln for ln in lines if ln.endswith("agentos-bff") or "on agentos-bff" in ln]
    assert bff_lines and all(ln.startswith("= ") for ln in bff_lines), bff_lines


def test_foreign_realm_refused_without_allow(prov, realm, capsys):
    fake = realm(name="foo")
    with pytest.raises(SystemExit) as exc:
        _run(prov, capsys, "--plan", "--realm", "foo")
    assert exc.value.code not in (0, None)
    with pytest.raises(SystemExit) as exc:
        _run(prov, capsys, "--plan", "--realm", "foo", "--allow-realm", "bar")
    assert exc.value.code not in (0, None)
    assert fake.calls == [], "refusal must happen before any HTTP call"
    _out, lines = _run(prov, capsys, "--plan", "--realm", "foo", "--allow-realm", "foo")
    assert lines and fake.calls


def test_no_delete_ever(prov, realm, capsys):
    fake = realm()
    _run(prov, capsys, "--apply")
    _run(prov, capsys, "--apply")
    assert fake.calls and {m for m, _ in fake.calls} <= {"GET", "POST", "PUT"}
    kc = prov.KC("http://127.0.0.1:1", "ain-dev", _TOKEN, dry=False)
    with pytest.raises(RuntimeError):
        kc.req("DELETE", "/clients/x")
    with pytest.raises(RuntimeError):
        prov.KC("http://127.0.0.1:1", "ain-dev", _TOKEN, dry=True).req("PUT", "/clients/x", {})


def test_output_contains_no_secret(prov, realm, capsys):
    realm()
    outs = [_run(prov, capsys, mode)[0] for mode in ("--plan", "--apply", "--apply")]
    outs.append(json.dumps(prov.plan(_ORIGIN)))
    for out in outs:
        for secret in (_BFF_SECRET, _ADMIN_SECRET, _ADMIN_PASS, _TOKEN, "old-admin-secret"):
            assert secret not in out


def test_web_origin_required_and_validated(prov, realm, capsys):
    realm()
    with pytest.raises(SystemExit) as exc:
        prov.main(["--url", "http://127.0.0.1:18080", "--plan"])
    assert exc.value.code not in (0, None)
    with pytest.raises(SystemExit):
        prov.main(["--url", "http://127.0.0.1:18080", "--plan",
                   "--web-origin", _ORIGIN + "/bff/auth/callback"])


# ── 3. agentos-web is no longer managed (spec prod-readiness R-10) ───────────

def test_plan_has_no_agentos_web(prov):
    assert "agentos-web" not in {c["clientId"] for c in prov.desired_clients()}
    assert "agentos-web" not in json.dumps(prov.plan(_ORIGIN))


def test_existing_agentos_web_is_left_untouched(prov, realm, capsys):
    """Removed from the desired state = stop managing, NOT delete: a live realm that still
    has it (ain-dev) sees no line and no write for it; the client survives."""
    fake = realm()
    out, _ = _run(prov, capsys, "--apply")
    assert "agentos-web" not in out
    assert not [p for m, p in fake.calls if "c-agentos-web" in p], "agentos-web was touched"
    assert any(c["clientId"] == "agentos-web" for c in fake.s["clients"])


def test_realm_without_agentos_web_never_gets_one(prov, realm, capsys):
    """A prod realm has no agentos-web: apply converges without creating it."""
    state = _fixture_realm(prov)
    state["clients"] = [c for c in state["clients"] if c["clientId"] != "agentos-web"]
    fake = realm(state)
    out, _ = _run(prov, capsys, "--apply")
    assert "verify OK" in out and "agentos-web" not in out
    assert all(c["clientId"] != "agentos-web" for c in fake.s["clients"])
