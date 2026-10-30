"""TD-2083 — the external gateway's audience scope on ANY realm (ain-dev, ain-prod, kind).

``infra/keycloak/provision-mcp-external-scope.py`` against an in-memory Admin REST (no
Keycloak): ``--plan`` writes nothing and lists ``+ create`` items; ``--apply`` creates the
scope + audience mapper, attaches it OPTIONAL to both runtime clients, re-plans to all
``= ok`` and verifies Keycloak's example token (aud with the scope, not without); a second
plan is all ``= ok``; a DEFAULT attachment fails loud and is never DELETEd; a foreign realm
needs ``--allow-realm``.
"""
from __future__ import annotations

import copy
import importlib.util
import itertools
import re
import sys
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infra" / "keycloak" / "provision-mcp-external-scope.py"
URL = "https://kc.example.test"
TOKEN = "SAMPLE-ADMIN-TOKEN"
CLIENTS = ("agentos-runtime-fptshop", "agentos-runtime-long_chau")


def _load():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("kc_ext_scope_any_realm", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeRealm:
    """Admin REST of one realm; unknown route ⇒ AssertionError (fail loud)."""

    def __init__(self, realm: str, default_attached: bool = False):
        self.realm = realm
        self.ids = itertools.count(1)
        self.scopes: list[dict] = [{"id": "s-roles", "name": "roles"}]
        self.mappers: dict[str, list[dict]] = {}
        self.clients = {c: {"id": f"c-{c}", "clientId": c, "default": ["roles"],
                            "optional": []} for c in CLIENTS}
        self.calls: list[tuple[str, str]] = []
        self.default_attached = default_attached

    def _scope_names(self, ids_or_names):
        return [s for s in self.scopes if s["name"] in ids_or_names]

    def __call__(self, method, url, token, body=None):
        assert token == TOKEN
        parts = urllib.parse.urlsplit(url)
        prefix = f"/admin/realms/{self.realm}"
        assert parts.path.startswith(prefix), url
        path, q = parts.path[len(prefix):], urllib.parse.parse_qs(parts.query)
        self.calls.append((method, path))
        m = re.fullmatch
        if (method, path) == ("GET", "/client-scopes"):
            return copy.deepcopy(self.scopes)
        if (method, path) == ("POST", "/client-scopes"):
            assert all(s["name"] != body["name"] for s in self.scopes)
            sid = f"s-{next(self.ids)}"
            self.scopes.append(dict(body, id=sid))
            if self.default_attached:
                self.clients[CLIENTS[0]]["default"].append(body["name"])
            return {}
        if g := m(r"/client-scopes/([^/]+)", path):
            assert method == "PUT"
            i = next(i for i, s in enumerate(self.scopes) if s["id"] == g[1])
            self.scopes[i] = dict(body)
            return {}
        if g := m(r"/client-scopes/([^/]+)/protocol-mappers/models(?:/([^/]+))?", path):
            have = self.mappers.setdefault(g[1], [])
            if method == "GET":
                return copy.deepcopy(have)
            if method == "POST":
                have.append(dict(body, id=f"m-{next(self.ids)}"))
                return {}
            i = next(i for i, x in enumerate(have) if x["id"] == g[2])
            have[i] = dict(body)
            return {}
        if (method, path) == ("GET", "/clients"):
            want = q["clientId"][0]
            return [{"id": c["id"], "clientId": c["clientId"]}
                    for c in self.clients.values() if c["clientId"] == want]
        if g := m(r"/clients/c-([^/]+)/(default|optional)-client-scopes(?:/([^/]+))?", path):
            c = self.clients[g[1]]
            if method == "GET":
                return self._scope_names(c[g[2]])
            assert method == "PUT" and g[2] == "optional", (method, path)
            c["optional"].append(next(s["name"] for s in self.scopes if s["id"] == g[3]))
            return {}
        if g := m(r"/clients/c-([^/]+)/service-account-user", path):
            return {"id": "sa-" + g[1]}
        if g := m(r"/clients/c-([^/]+)/evaluate-scopes/generate-example-access-token", path):
            c, asked = self.clients[g[1]], set(q["scope"][0].split())
            aud, scope = ["account", "agentos-api"], sorted(asked & {"openid"})
            for s in self.scopes:
                on = s["name"] in c["default"] or (s["name"] in c["optional"]
                                                    and s["name"] in asked)
                if on and (s.get("attributes") or {}).get("include.in.token.scope") == "true":
                    scope.append(s["name"])         # Keycloak: names land in the scope claim
                for mp in self.mappers.get(s["id"], []) if on else []:
                    if mp["config"].get("access.token.claim") == "true":
                        aud.append(mp["config"]["included.client.audience"])
            return {"aud": aud, "scope": " ".join(scope)}
        raise AssertionError(f"unexpected {method} {path}")


@pytest.fixture()
def mod(monkeypatch):
    m = _load()
    monkeypatch.setattr(m.ain, "get_token", lambda url: TOKEN)
    return m


def _run(mod, monkeypatch, fake, *args) -> int:
    monkeypatch.setattr(mod.ain, "_http", fake)
    return mod.main(["--url", URL, *args])


def test_plan_writes_nothing_and_lists_every_missing_item(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev")
    assert _run(mod, monkeypatch, fake, "--plan") == 0
    out = capsys.readouterr().out
    assert {m for m, _ in fake.calls} == {"GET"}
    assert "+ create client scope agentos-mcp-external-gateway" in out
    assert "mapper agentos-mcp-external-gateway-audience" in out
    for c in CLIENTS:
        assert f"optional scope agentos-mcp-external-gateway on {c}" in out
    assert "summary: 4 create, 0 update" in out


def test_apply_then_plan_is_all_ok_and_the_audience_is_opt_in(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev")
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    out = capsys.readouterr().out
    assert "verify OK" in out and out.count("verified agentos-runtime-") == 2
    scope = next(s for s in fake.scopes if s["name"] == mod.SCOPE)
    assert scope["attributes"] == {"include.in.token.scope": "true",
                                   "display.on.consent.screen": "false"}
    (mapper,) = fake.mappers[scope["id"]]
    assert mapper["config"] == {"included.client.audience": mod.AUDIENCE,
                                "access.token.claim": "true", "id.token.claim": "false",
                                "introspection.token.claim": "true"}
    for c in CLIENTS:
        assert mod.SCOPE in fake.clients[c]["optional"]
        assert mod.SCOPE not in fake.clients[c]["default"]
    assert not [c for c in fake.calls if c[0] == "DELETE"]
    fake.calls.clear()
    assert _run(mod, monkeypatch, fake, "--plan") == 0
    out = capsys.readouterr().out
    assert "summary: 0 create, 0 update, 4 ok, 0 failed" in out
    assert {m for m, _ in fake.calls} == {"GET"}


def test_mapper_drift_is_updated_not_duplicated(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev")
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    scope = next(s for s in fake.scopes if s["name"] == mod.SCOPE)
    fake.mappers[scope["id"]][0]["config"]["id.token.claim"] = "true"
    capsys.readouterr()
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    assert "~ update mapper agentos-mcp-external-gateway-audience" in capsys.readouterr().out
    assert len(fake.mappers[scope["id"]]) == 1
    assert fake.mappers[scope["id"]][0]["config"]["id.token.claim"] == "false"


def test_a_default_attachment_fails_loud_and_is_never_removed(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev", default_attached=True)
    assert _run(mod, monkeypatch, fake, "--apply") == 1
    out = capsys.readouterr().out
    assert "attached as DEFAULT" in out and CLIENTS[0] in out
    assert mod.SCOPE in fake.clients[CLIENTS[0]]["default"]
    assert not [c for c in fake.calls if c[0] == "DELETE"]


def test_a_foreign_realm_needs_allow_realm(mod, monkeypatch):
    with pytest.raises(SystemExit, match="allow-realm ain-prod"):
        _run(mod, monkeypatch, FakeRealm("ain-prod"), "--realm", "ain-prod", "--plan")
    fake = FakeRealm("ain-prod")
    assert _run(mod, monkeypatch, fake, "--realm", "ain-prod", "--allow-realm", "ain-prod",
                "--plan") == 0
    for banned in ("master", "ho-agentops"):  # naming-ignore: the v2 realm must be refused
        with pytest.raises(SystemExit, match="refusing realm"):
            _run(mod, monkeypatch, FakeRealm(banned), "--realm", banned, "--allow-realm",
                 banned, "--plan")


def test_no_credential_reaches_stdout(mod, monkeypatch, capsys):
    _run(mod, monkeypatch, FakeRealm("ain-dev"), "--apply")
    assert TOKEN not in capsys.readouterr().out
