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
  * a group mapper comes back on the embed IdP (it removes the tenant group on every exchange:
    ``POST /embed/session`` 503, CI 2026-12-04) → ``test_embed_idp_takes_no_group_mapper``
  * Store Tokens goes off on the embed IdP (the next ``--apply`` would turn it off on the realm
    and the aegis gateway could no longer read the company token of an embed session)
                                              → ``test_embed_idp_keeps_store_tokens_on``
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
    assert mod.plan("dev-eks", (mod.EMBED_IDP,))["mappers"] == [m["name"] for m in embed]


def test_client_only_exchanges_tokens(mod):
    client = mod.desired_client("agentos-embed-dev-eks")
    assert client["publicClient"] is False
    for flow in ("standardFlowEnabled", "implicitFlowEnabled", "directAccessGrantsEnabled",
                 "serviceAccountsEnabled"):
        assert client[flow] is False, flow


def test_embed_idp_takes_no_group_mapper(mod):
    source = [
        {"name": "username", "identityProviderMapper": "oidc-username-idp-mapper",
         "config": {"template": "${CLAIM.account_name}"}},
        {"name": "chain-long-chau", "identityProviderMapper": "oidc-advanced-group-idp-mapper",
         "config": {"syncMode": "FORCE", "group": "/chains/long_chau"}},
        {"name": "hard-group", "identityProviderMapper": "oidc-hardcoded-group-idp-mapper",
         "config": {"group": "/chains/fptshop"}},
    ]
    wanted = mod.desired_embed_mappers(mod.EMBED_IDP, source)
    assert [m["name"] for m in wanted] == ["username"]
    assert wanted[0]["identityProviderAlias"] == mod.EMBED_IDP
    assert all(mod.is_group_mapper(m) for m in source[1:])


def test_embed_idp_keeps_store_tokens_on(mod):
    idp = mod.desired_embed_idp(mod.EMBED_IDP, {"config": {}})
    assert idp["storeToken"] is True
    assert "storeToken" in mod._IDP_TOP_KEYS   # drift on it is reported and reconciled
