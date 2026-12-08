"""Spec embed-company-identity-claim (#2727) — the desired state of the embed exchange client.

``infra/keycloak/provision-embed-client.py``, pure functions only (no Keycloak). Red when reverted:
  * the embed client reads the browser note again (an exchanged token then has no
    ``identity_provider`` and every company-system call of an embed session is refused)
                                              → ``test_identity_provider_reads_the_exchange_note``
  * the change leaks into the shared login mappers of ``agentos-bff`` / Cowork
                                              → ``test_shared_login_mappers_are_untouched``
  * a second mapper for the same claim is added (``reconcile_mappers`` matches by type + claim,
    so the two would overwrite each other)    → ``test_one_mapper_per_claim_same_names_as_login``
  * the client gains a flow of its own        → ``test_client_only_exchanges_tokens``
  * the script goes back to a separate embed IdP, or grants on another IdP by default (#2772:
    each tenant exchanges through its portal IdP, so the session reuses the portal link)
                                              → ``test_grants_on_the_portal_idps_only``
  * a portal IdP with Store Tokens off passes silently (the aegis gateway could no longer
    read the company token of a session)      → ``test_store_tokens_off_is_reported``
Boundary: the claim name is what ``services/api/auth.py`` and
``mcp_requester_identity.token_signed_in_via_sso`` read.
"""
from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infra" / "keycloak" / "provision-embed-client.py"
CLAIM = "identity_provider"


@pytest.fixture()
def mod():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("kc_embed_client", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _by_name(mappers: list) -> dict:
    return {m["name"]: m for m in mappers}


def test_identity_provider_reads_the_exchange_note(mod):
    mapper = _by_name(mod.client_mappers())[mod.IDENTITY_PROVIDER_MAPPER]
    cfg = mapper["config"]
    assert mapper["protocolMapper"] == "oidc-usersessionmodel-note-mapper"
    assert cfg["user.session.note"] == mod.EXCHANGE_IDP_SESSION_NOTE == "EXTERNAL_IDENTITY_PROVIDER"
    assert cfg["claim.name"] == CLAIM
    assert cfg["access.token.claim"] == "true"
    assert mod.client_spec("agentos-embed-dev-eks")["mappers"] == mod.client_mappers()


def test_shared_login_mappers_are_untouched(mod, monkeypatch):
    shared = mod.desired_state.human_mappers()
    before = copy.deepcopy(shared)
    # one fixed list, as if the shared set were cached: an in-place edit would show in it
    monkeypatch.setattr(mod.desired_state, "human_mappers", lambda: shared)
    embed = mod.client_mappers()
    embed[0]["config"]["poisoned"] = "x"   # nor may a caller editing the copy reach it
    assert shared == before
    note = _by_name(shared)[mod.IDENTITY_PROVIDER_MAPPER]["config"]["user.session.note"]
    assert note == CLAIM   # the browser-login note, as before


def test_one_mapper_per_claim_same_names_as_login(mod):
    shared, embed = mod.desired_state.human_mappers(), mod.client_mappers()
    assert [m["name"] for m in embed] == [m["name"] for m in shared]
    assert [m["config"].get("claim.name") for m in embed].count(CLAIM) == 1
    for want, got in zip(shared, embed):
        diff = {k for k in set(want["config"]) | set(got["config"])
                if want["config"].get(k) != got["config"].get(k)}
        expected = ({"user.session.note"} if want["name"] == mod.IDENTITY_PROVIDER_MAPPER
                    else set())
        assert diff == expected, want["name"]
        assert {k: v for k, v in got.items() if k != "config"} == \
            {k: v for k, v in want.items() if k != "config"}
    assert mod.plan("dev-eks", mod.DEFAULT_IDPS)["mappers"] == [m["name"] for m in embed]


def test_client_only_exchanges_tokens(mod):
    client = mod.desired_client("agentos-embed-dev-eks")
    assert client["publicClient"] is False
    for flow in ("standardFlowEnabled", "implicitFlowEnabled", "directAccessGrantsEnabled",
                 "serviceAccountsEnabled"):
        assert client[flow] is False, flow


def test_grants_on_the_portal_idps_only(mod):
    assert mod.DEFAULT_IDPS == ("frt-identity-lc", "frt-identity")
    plan = mod.plan("dev-eks", mod.DEFAULT_IDPS)
    assert list(plan["identity_providers"]) == list(mod.DEFAULT_IDPS)
    assert "embed_identity_provider" not in plan
    assert mod.parse_args([]).idp is None
    for gone in ("embed_idp", "source_idp"):
        assert not hasattr(mod.parse_args([]), gone)
    for gone in ("ensure_embed_idp", "desired_embed_idp", "desired_embed_mappers"):
        assert not hasattr(mod, gone)              # the script creates no identity provider


def test_store_tokens_off_is_reported(mod):
    assert mod.idp_problems({"enabled": True, "storeToken": True}) == []
    off = mod.idp_problems({"enabled": True, "storeToken": False})
    assert len(off) == 1 and "Store Tokens" in off[0]
    assert mod.idp_problems({"enabled": True}) == off      # absent = off
    assert len(mod.idp_problems({"enabled": False, "storeToken": True})) == 1


class _FakeKC:
    """GET-only stand-in for ``ain.KC``: records failures and writes."""

    realm, dry = "ain-dev", False

    def __init__(self, idps: dict):
        self.idps, self.failures, self.writes = idps, [], []

    def get(self, path):
        if path.endswith("/management/permissions"):
            return {"enabled": True, "scopePermissions": {"token-exchange": "perm-1"}}
        return self.idps.get(path.rsplit("/", 1)[-1])

    def fail(self, what, why):
        self.failures.append((what, why))

    def report(self, *_a):
        pass

    def update(self, path, *_a):
        self.writes.append(path)


def test_apply_refuses_before_any_write_on_a_bad_idp(mod):
    kc = _FakeKC({"frt-identity-lc": {"enabled": True, "storeToken": False}})
    problems = mod.preflight_idps(kc, mod.DEFAULT_IDPS)
    assert len(problems) == 2                       # Store Tokens off + the missing IdP
    assert "Store Tokens" in problems[0] and "not found" in problems[1]
    assert kc.writes == []
    ok = _FakeKC({a: {"enabled": True, "storeToken": True} for a in mod.DEFAULT_IDPS})
    assert mod.preflight_idps(ok, mod.DEFAULT_IDPS) == []


def test_plan_reports_a_bad_idp_as_failed(mod):
    kc = _FakeKC({"frt-identity-lc": {"enabled": True, "storeToken": False}})
    assert mod.ensure_idp_permissions(kc, "frt-identity-lc") == "perm-1"
    assert len(kc.failures) == 1 and "Store Tokens" in kc.failures[0][1]
    assert mod.ensure_idp_permissions(kc, "frt-identity") is None      # missing IdP
    assert len(kc.failures) == 2


def test_no_idp_flag_means_the_portal_idps(mod, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["provision-embed-client.py"])
    mod.main()                                      # offline: prints the desired state
    out = capsys.readouterr().out
    assert all(alias in out for alias in mod.DEFAULT_IDPS)
