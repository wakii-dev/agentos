"""kb-learning-loop R-3 — the regression-replay identity scope on ANY realm (ain-dev, kind).

``infra/keycloak/provision-kb-replay-scope.py`` against the in-memory Admin REST of
``test_ext_scope_provision`` (no Keycloak). Red when reverted:
  * name drifts from the API/worker constant        → ``test_scope_name_matches_both_sides``
  * scope not in the ``scope`` claim / carries a mapper → ``test_apply_then_plan_…``
  * attached DEFAULT (every runtime token = replay)  → ``test_a_default_attachment_fails_loud…``
  * verify accepts a default token carrying it        → ``test_verify_fails_when_a_default…``
Boundary: the API admits ``REPLAY_SCOPE in Principal.scopes`` where ``scopes`` is the split
``scope`` claim (``services/api/auth.py``) — exactly what the example token is checked for.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from services.runtime.knowledge.kb_regression_identity import REPLAY_SCOPE

from .test_ext_scope_provision import CLIENTS, TOKEN, URL, FakeRealm

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infra" / "keycloak" / "provision-kb-replay-scope.py"


@pytest.fixture()
def mod(monkeypatch):
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("kc_kb_replay_scope", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m.ain, "get_token", lambda url: TOKEN)
    return m


def _run(mod, monkeypatch, fake, *args) -> int:
    monkeypatch.setattr(mod.ain, "_http", fake)
    return mod.main(["--url", URL, *args])


def test_scope_name_matches_both_sides(mod):
    from services.api import _kb_replay_principal  # noqa: F401 - the API side imports it

    assert mod.SCOPE == REPLAY_SCOPE == "kb-regression-replay"
    assert mod.RUNTIME_CLIENTS == CLIENTS
    realm = json.loads((ROOT / "infra/keycloak/agentos-realm.template.json").read_text("utf-8"))
    assert "clientScopes" not in realm   # would drop Keycloak's built-in `roles` scope


def test_plan_writes_nothing_and_lists_every_missing_item(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev")
    assert _run(mod, monkeypatch, fake, "--plan") == 0
    out = capsys.readouterr().out
    assert {m for m, _ in fake.calls} == {"GET"}
    assert "+ create client scope kb-regression-replay" in out
    for c in CLIENTS:
        assert f"optional scope kb-regression-replay on {c}" in out
    assert "mapper" not in out
    assert "summary: 3 create, 0 update" in out


def test_apply_then_plan_is_all_ok_and_the_scope_claim_is_opt_in(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev")
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    out = capsys.readouterr().out
    assert "verify OK" in out and out.count("verified agentos-runtime-") == 2
    scope = next(s for s in fake.scopes if s["name"] == REPLAY_SCOPE)
    assert scope["attributes"] == {"include.in.token.scope": "true",
                                   "display.on.consent.screen": "false"}
    assert fake.mappers.get(scope["id"], []) == []   # no audience, no claim — name only
    for c in CLIENTS:
        assert REPLAY_SCOPE in fake.clients[c]["optional"]
        assert REPLAY_SCOPE not in fake.clients[c]["default"]
    assert not [c for c in fake.calls if c[0] == "DELETE"]
    fake.calls.clear()
    assert _run(mod, monkeypatch, fake, "--plan") == 0
    out = capsys.readouterr().out
    assert "summary: 0 create, 0 update, 3 ok, 0 failed" in out
    assert {m for m, _ in fake.calls} == {"GET"}


def test_a_default_attachment_fails_loud_and_is_never_removed(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev", default_attached=True)
    assert _run(mod, monkeypatch, fake, "--apply") == 1
    out = capsys.readouterr().out
    assert "attached as DEFAULT" in out and CLIENTS[0] in out
    assert REPLAY_SCOPE in fake.clients[CLIENTS[0]]["default"]
    assert not [c for c in fake.calls if c[0] == "DELETE"]


def test_verify_fails_when_a_default_token_carries_the_scope(mod, monkeypatch, capsys):
    fake = FakeRealm("ain-dev")
    assert _run(mod, monkeypatch, fake, "--apply") == 0
    # someone moved it to Default by hand after the apply: plan must refuse, not verify
    fake.clients[CLIENTS[1]]["default"].append(REPLAY_SCOPE)
    capsys.readouterr()
    assert _run(mod, monkeypatch, fake, "--plan") == 1
    assert "attached as DEFAULT" in capsys.readouterr().out
    # and the token check alone rejects a default token carrying the name
    present = mod.SPEC.present
    assert present({"scope": "openid kb-regression-replay"})
    assert not present({"scope": "openid profile"}) and not present({})


def test_a_foreign_realm_needs_allow_realm(mod, monkeypatch):
    with pytest.raises(SystemExit, match="allow-realm ain-prod"):
        _run(mod, monkeypatch, FakeRealm("ain-prod"), "--realm", "ain-prod", "--plan")
    with pytest.raises(SystemExit, match="refusing realm"):
        _run(mod, monkeypatch, FakeRealm("master"), "--realm", "master",
             "--allow-realm", "master", "--plan")


def test_no_credential_reaches_stdout(mod, monkeypatch, capsys):
    _run(mod, monkeypatch, FakeRealm("ain-dev"), "--apply")
    assert TOKEN not in capsys.readouterr().out
