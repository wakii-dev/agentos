"""Spec kb-chat-mobile-embed §3d / R-14 / AD-27 / AD-28 / T-15 (#2849) — the script that lets a
web host's existing Keycloak client call the AgentOS API from the iframe embed.

``infra/keycloak/provision-iframe-host-client.py`` against an in-memory Keycloak (the one
transport ``provision_ain_realm._http`` is replaced; no network). Red when reverted:
  * a missing client is created (AD-28: the web host owns it)   → ``test_missing_client_fails_*``
  * the mapper set drifts from the ``agentos-bff`` login set (no ``aud`` agentos-api / tenant
    ⇒ the host's token is refused by the API)                   → ``test_plan_lists_*``
  * a write in --plan, or more than the absent mappers in --apply → ``test_plan_*``,
    ``test_apply_posts_exactly_the_absent_mappers``
  * an identical mapper is re-posted                              → ``test_identical_*``
  * a conflicting mapper is overwritten, or --apply writes anything before refusing
                                                                  → ``test_conflicting_*``
  * the realm guard is dropped                                    → ``test_realm_guard``
  * credentials / the admin token reach stdout or stderr         → ``test_never_prints_*``
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infra" / "keycloak" / "provision-iframe-host-client.py"
BASE = "https://kc.example.com"
REALM = "ain-dev"
TOKEN = "admin-token-sentinel-0123456789"
PASS = "admin-pass-sentinel-9876543210"
HOST = "web-host-portal"
WANT_NAMES = ["chain-groups", "identity-provider", "agentos-api-audience", "departments"]


@pytest.fixture()
def mod():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("kc_iframe_host_client", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FakeKC:
    """Admin REST of one realm: clients + their protocol mappers; records every write."""

    def __init__(self, clients: dict[str, list[dict]]):
        self.clients = {cid: {"id": "uuid-%s" % cid, "clientId": cid} for cid in clients}
        self.mappers = {"uuid-%s" % cid: copy.deepcopy(ms) for cid, ms in clients.items()}
        self.writes: list[tuple[str, str, dict]] = []

    def __call__(self, method, url, token, body=None):
        assert token == TOKEN
        prefix = "%s/admin/realms/%s" % (BASE, REALM)
        assert url.startswith(prefix), url
        path = url[len(prefix):]
        if method != "GET":
            self.writes.append((method, path, copy.deepcopy(body)))
        if method == "GET" and path.startswith("/clients?clientId="):
            cid = path.split("=", 1)[1].split("&", 1)[0]
            return [self.clients[cid]] if cid in self.clients else []
        parts = path.strip("/").split("/")
        if parts[0] == "clients" and parts[2:] == ["protocol-mappers", "models"]:
            if parts[1] not in self.mappers:
                raise urllib.error.HTTPError(url, 404, "nf", None, None)
            if method == "GET":
                return copy.deepcopy(self.mappers[parts[1]])
            if method == "POST":
                self.mappers[parts[1]].append(dict(body, id="m-%d" % len(self.writes)))
                return {}
        raise AssertionError("unexpected %s %s" % (method, path))


def _run(mod, monkeypatch, fake, *args):
    monkeypatch.setattr(mod.ain, "_http", fake)
    monkeypatch.setattr(mod.ain, "get_token", lambda _base: TOKEN)
    monkeypatch.setattr(mod, "_install_user_agent", lambda: None)
    monkeypatch.setenv("KC_ADMIN_USER", "admin")
    monkeypatch.setenv("KC_ADMIN_PASS", PASS)
    code = 0
    try:
        mod.main(["--url", BASE, "--client", HOST, *args])
    except SystemExit as e:
        code = e.code
    return code


def _bff(mod) -> list[dict]:
    return [dict(m, id="have-%d" % i) for i, m in enumerate(mod.host_mappers())]


def test_mapper_set_is_the_bff_login_set(mod):
    got = mod.host_mappers()
    assert [m["name"] for m in got] == WANT_NAMES
    assert got == mod.desired_state.human_mappers()
    aud = next(m for m in got if m["name"] == "agentos-api-audience")
    assert aud["config"]["included.client.audience"] == "agentos-api"
    got[0]["config"]["poisoned"] = "x"                      # a copy, not the shared state
    assert "poisoned" not in mod.desired_state.human_mappers()[0]["config"]


def test_missing_client_fails_with_no_write(mod, monkeypatch, capsys):
    fake = FakeKC({})
    assert _run(mod, monkeypatch, fake, "--plan") == 1
    assert "not found" in capsys.readouterr().out
    code = _run(mod, monkeypatch, fake, "--apply")
    assert isinstance(code, str) and code.startswith("REFUSING --apply")
    assert fake.writes == [] and fake.clients == {}           # never creates a client


def test_plan_lists_every_absent_mapper_and_writes_nothing(mod, monkeypatch, capsys):
    fake = FakeKC({HOST: []})
    assert _run(mod, monkeypatch, fake, "--plan") == 0
    out = capsys.readouterr().out
    for name in WANT_NAMES:
        assert "+ create mapper %s on %s" % (name, HOST) in out
    assert "summary: 4 create, 0 update" in out
    assert fake.writes == []


def test_apply_posts_exactly_the_absent_mappers(mod, monkeypatch, capsys):
    present = [m for m in _bff(mod) if m["name"] == "chain-groups"]
    fake = FakeKC({HOST: present})
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    out = capsys.readouterr().out
    assert "verify OK" in out
    assert [w[0] for w in fake.writes] == ["POST"] * 3
    path = "/clients/uuid-%s/protocol-mappers/models" % HOST
    assert all(w[1] == path for w in fake.writes)
    want = {m["name"]: m for m in mod.host_mappers()}
    assert [w[2] for w in fake.writes] == [want[n] for n in WANT_NAMES[1:]]


def test_identical_existing_mappers_are_not_written(mod, monkeypatch, capsys):
    have = _bff(mod)
    have[0]["config"]["introspection.token.claim"] = "true"   # extra keys Keycloak adds
    fake = FakeKC({HOST: have})
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    assert fake.writes == []
    assert "verify OK" in capsys.readouterr().out


def test_equivalent_mapper_under_another_name_counts_as_present(mod, monkeypatch, capsys):
    have = _bff(mod)
    have[2]["name"] = "aud-agentos-api"                       # hand-made, same audience
    fake = FakeKC({HOST: have})
    assert _run(mod, monkeypatch, fake, "--plan") == 0
    assert "(as aud-agentos-api)" in capsys.readouterr().out
    assert fake.writes == []


def test_equivalent_name_but_audience_off_in_access_token_is_not_ok(mod, monkeypatch, capsys):
    """AD-29 must not be over-permissive: a hand-made audience mapper for ``agentos-api`` that
    does NOT put it in the access token would leave the host's token without ``aud`` ⇒ FAIL."""
    have = _bff(mod)
    have[2]["name"] = "aud-agentos-api"
    have[2]["config"]["access.token.claim"] = "false"
    fake = FakeKC({HOST: have})
    assert _run(mod, monkeypatch, fake, "--plan") == 1
    out = capsys.readouterr().out
    assert "FAIL   mapper agentos-api-audience on %s (as aud-agentos-api)" % HOST in out
    code = _run(mod, monkeypatch, fake, "--apply")
    assert isinstance(code, str) and code.startswith("REFUSING --apply (nothing written)")
    assert fake.writes == []


@pytest.mark.parametrize("mutate", [
    lambda m: m["config"].update({"full.path": "false"}),
    lambda m: m.update({"protocolMapper": "oidc-usermodel-attribute-mapper"}),
])
def test_conflicting_mapper_fails_and_is_never_overwritten(mod, monkeypatch, capsys, mutate):
    have = _bff(mod)[:1]                                      # chain-groups only, then broken
    mutate(have[0])
    fake = FakeKC({HOST: have})
    before = copy.deepcopy(fake.mappers)
    assert _run(mod, monkeypatch, fake, "--plan") == 1
    assert "FAIL   mapper chain-groups on %s" % HOST in capsys.readouterr().out
    code = _run(mod, monkeypatch, fake, "--apply")
    assert isinstance(code, str) and code.startswith("REFUSING --apply (nothing written)")
    assert fake.writes == [] and fake.mappers == before       # not even the absent three


def test_realm_guard(mod, monkeypatch):
    fake = FakeKC({HOST: []})
    code = _run(mod, monkeypatch, fake, "--plan", "--realm", "ain-prod")
    assert isinstance(code, str) and code.startswith("refusing realm 'ain-prod'")
    code = _run(mod, monkeypatch, fake, "--plan", "--realm", "ain-prod",
                "--allow-realm", "ain-dev")
    assert isinstance(code, str) and code.startswith("refusing realm")
    assert fake.writes == []


def test_client_flag_is_required(mod):
    with pytest.raises(SystemExit):
        mod.parse_args(["--plan"])
    assert mod.parse_args(["--client", "a", "--client", "b"]).client == ["a", "b"]


def test_offline_plan_needs_no_keycloak(mod, monkeypatch, capsys):
    monkeypatch.setattr(mod.ain, "_http", lambda *a, **k: pytest.fail("network"))
    mod.main(["--client", HOST])
    out = capsys.readouterr().out
    desired = json.loads(out.split("\n\n(use", 1)[0])
    assert desired["clients"][HOST]["mappers_added_if_absent"] == WANT_NAMES


def test_never_prints_credentials(mod, monkeypatch, capsys):
    fake = FakeKC({HOST: []})
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    _run(mod, monkeypatch, FakeKC({}), "--plan")
    out, err = capsys.readouterr()
    for secret in (TOKEN, PASS):
        assert secret not in out and secret not in err
