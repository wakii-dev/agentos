"""spec kb-chat-mobile-embed T-2 — the FRT Identity SSO token check (§5.2) and its
configuration (§4.2). JWKS is a locally generated RSA key served through the library's
own fetch hook (``_embed_sso_keys``); nothing here touches the network."""
from __future__ import annotations

import json
import logging
import time

import jwt
import pytest

from services.api import embed_sso
from services.api.embed_sso import EmbedSessionError, load_embed_config, verify_sso_token

from ._embed_sso_keys import (
    CLIENT_ID, KID, OTHER_KEY, TENANT_LC, TENANT_SHOP, mint, serve_jwks,
    set_embed_env,
)


@pytest.fixture
def cfg(monkeypatch):
    set_embed_env(monkeypatch)
    serve_jwks(monkeypatch)
    loaded = load_embed_config()
    assert loaded is not None
    return loaded


def _refused(token: str, cfg) -> EmbedSessionError:
    with pytest.raises(EmbedSessionError) as excinfo:
        verify_sso_token(token, cfg)
    return excinfo.value


# ── accepted ────────────────────────────────────────────────────────────────

def test_valid_token_is_accepted_and_tenant_picks_the_idp_alias(cfg):
    sso = verify_sso_token(mint(sub="sub-1", account_name="Ab.Cd"), cfg)
    assert sso.sub == "sub-1"
    assert sso.username == "ab.cd"  # the IdP username mapper lowercases
    assert sso.client_id == CLIENT_ID
    assert sso.tenant.idp_alias == "frt-identity-lc"
    assert sso.tenant.group == "/chains/long_chau"


def test_alias_follows_tenantid_not_client_id(cfg):
    """Both IdPs share the issuer AND the client: the tenant decides (§5.2 step 5)."""
    sso = verify_sso_token(mint(tenantid=TENANT_SHOP), cfg)
    assert sso.tenant.idp_alias == "frt-identity"
    assert sso.tenant.group == "/chains/fptshop"


def test_clock_skew_within_leeway_is_tolerated(cfg):
    now = int(time.time())
    assert verify_sso_token(mint(exp=now - 10, nbf=now + 10), cfg).sub


# ── 401 invalid_sso_token ───────────────────────────────────────────────────

@pytest.mark.parametrize("token", ["", "abc", "a.b", "a.b.c.d", "x" * 20000,
                                   "not-base64.not-base64.sig"])
def test_malformed_or_oversized_token_is_401(cfg, token):
    err = _refused(token, cfg)
    assert (err.status, err.code) == (401, "invalid_sso_token")


def test_token_over_16k_is_401_even_if_well_formed(cfg):
    token = mint(padding="p" * embed_sso.MAX_TOKEN_LEN)
    assert len(token) > embed_sso.MAX_TOKEN_LEN
    assert _refused(token, cfg).code == "invalid_sso_token"


def test_wrong_signature_is_401(cfg):
    assert _refused(mint(key=OTHER_KEY), cfg).code == "invalid_sso_token"


def test_alg_none_is_401(cfg):
    token = jwt.encode({"sub": "x"}, None, algorithm="none", headers={"kid": KID})
    assert _refused(token, cfg).code == "invalid_sso_token"


def test_hs256_signed_with_the_public_key_is_401(cfg):
    """Classic RS→HS confusion: the header is refused before any key is used."""
    secret = "a-shared-secret-of-sufficient-length-32b"
    token = jwt.encode({"sub": "x", "iss": "i"}, secret, algorithm="HS256",
                       headers={"kid": KID})
    assert _refused(token, cfg).code == "invalid_sso_token"


def test_missing_kid_is_401(cfg):
    assert _refused(mint(kid=None), cfg).code == "invalid_sso_token"


def test_unknown_kid_is_401_after_one_refresh(cfg, monkeypatch):
    fetches = serve_jwks(monkeypatch)
    assert _refused(mint(kid="kid-unknown"), cfg).code == "invalid_sso_token"
    assert len(fetches) >= 1


def test_other_issuer_is_401(cfg):
    assert _refused(mint(iss="https://evil.example.test"), cfg).code == "invalid_sso_token"


def test_expired_token_is_401(cfg):
    now = int(time.time())
    assert _refused(mint(exp=now - 120, nbf=now - 7200), cfg).code == "invalid_sso_token"


def test_not_yet_valid_token_is_401(cfg):
    now = int(time.time())
    assert _refused(mint(nbf=now + 600), cfg).code == "invalid_sso_token"


def test_missing_exp_is_401(cfg):
    assert _refused(mint(exp=None), cfg).code == "invalid_sso_token"


@pytest.mark.parametrize("claim", ["sub", "account_name"])
def test_missing_sub_or_account_name_is_401(cfg, claim):
    assert _refused(mint(**{claim: None}), cfg).code == "invalid_sso_token"


def test_blank_account_name_is_401(cfg):
    assert _refused(mint(account_name="  "), cfg).code == "invalid_sso_token"


# ── 403 allowlists ──────────────────────────────────────────────────────────

def test_client_outside_allowlist_is_403(cfg):
    err = _refused(mint(client_id="some-other-app"), cfg)
    assert (err.status, err.code) == (403, "client_not_allowed")


def test_missing_client_id_is_403(cfg):
    assert _refused(mint(client_id=None), cfg).code == "client_not_allowed"


def test_unknown_tenant_is_403(cfg):
    err = _refused(mint(tenantid="33333333-3333-4333-8333-333333333333"), cfg)
    assert (err.status, err.code) == (403, "tenant_not_allowed")


def test_refusal_log_carries_no_pii(cfg, caplog):
    caplog.set_level(logging.INFO, logger="agentos.api.embed_sso")
    token = mint(client_id="some-other-app", sub="sub-secret-value",
                 email="person@example.test", account_name="person.name")
    _refused(token, cfg)
    assert "some-other-app" in caplog.text  # client_id is allowed in logs
    for leaked in ("sub-secret-value", "person@example.test", "person.name", token):
        assert leaked not in caplog.text


# ── JWKS ────────────────────────────────────────────────────────────────────

def test_jwks_is_cached_between_requests(cfg, monkeypatch):
    fetches = serve_jwks(monkeypatch)
    for _ in range(3):
        verify_sso_token(mint(), cfg)
    assert len(fetches) == 1


def test_jwks_unreachable_is_503_not_401(cfg, monkeypatch):
    def _down(self):
        raise jwt.PyJWKClientConnectionError("connection refused")

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", _down)
    monkeypatch.setattr(embed_sso, "_jwks_clients", {})
    err = _refused(mint(), cfg)
    assert (err.status, err.code) == (503, "sso_unreachable")


def test_jwks_fetch_names_the_api_not_the_urllib_default(monkeypatch):
    """Cloudflare in front of FRT Identity answers 403 to ``Python-urllib/x``."""
    import urllib.request

    seen: list[str] = []

    class _Opener:
        def open(self, req, timeout=None):
            seen.append(req.get_header("User-agent") or "")  # naming-ignore: HTTP header name (urllib stores it as "User-agent"), not a v2 identifier
            raise urllib.error.URLError("stop here")

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: _Opener())
    monkeypatch.setattr(embed_sso, "_jwks_clients", {})
    with pytest.raises(jwt.PyJWKClientConnectionError):
        embed_sso._jwks_client("https://jwks.example.test/ua").fetch_data()
    assert seen and seen[0].startswith("agentos-api/")


def test_metered_client_records_the_fetch(monkeypatch):
    from services.infra.metrics import EXTERNAL_CALLS

    serve_jwks(monkeypatch)
    client = embed_sso._jwks_client("https://jwks.example.test/a")
    before = EXTERNAL_CALLS.labels("frt_identity", "jwks", "ok")._value.get()
    client.get_signing_key(KID)
    assert EXTERNAL_CALLS.labels("frt_identity", "jwks", "ok")._value.get() == before + 1


# ── configuration (§4.2) ────────────────────────────────────────────────────

@pytest.mark.parametrize("missing", [
    "AGENTOS_EMBED_SSO_ISSUER", "AGENTOS_EMBED_SSO_JWKS_URL", "AGENTOS_EMBED_SSO_CLIENT_IDS",
    "AGENTOS_EMBED_SSO_TENANTS", "AGENTOS_EMBED_KEYCLOAK_CLIENT_ID",
    "AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET",
])
def test_any_blank_setting_turns_the_feature_off(monkeypatch, missing):
    set_embed_env(monkeypatch)
    monkeypatch.delenv(missing)
    assert load_embed_config() is None


@pytest.mark.parametrize("name,value", [
    ("AGENTOS_EMBED_SSO_CLIENT_IDS", "not json"),
    ("AGENTOS_EMBED_SSO_CLIENT_IDS", '{"a": 1}'),
    ("AGENTOS_EMBED_SSO_CLIENT_IDS", '["ok", ""]'),
    ("AGENTOS_EMBED_SSO_TENANTS", "[{"),
    ("AGENTOS_EMBED_SSO_TENANTS", '[{"tenantid": "t", "idp_alias": "frt-identity"}]'),
    ("AGENTOS_EMBED_SSO_TENANTS",
     '[{"tenantid": "t", "idp_alias": "Bad Alias", "group": "/chains/x"}]'),
    ("AGENTOS_EMBED_SSO_TENANTS",
     '[{"tenantid": "t", "idp_alias": "frt-identity", "group": "/other/x"}]'),
    ("AGENTOS_EMBED_SSO_TENANTS",
     '[{"tenantid": "t", "idp_alias": "a", "group": "/chains/x"},'
     ' {"tenantid": "t", "idp_alias": "b", "group": "/chains/y"}]'),
    ("AGENTOS_EMBED_SSO_ISSUER", "http://identity.example.test"),
])
def test_malformed_setting_raises(monkeypatch, name, value):
    set_embed_env(monkeypatch, **{name: value})
    with pytest.raises(ValueError):
        load_embed_config()


def test_malformed_json_raises_even_when_the_feature_is_off(monkeypatch):
    set_embed_env(monkeypatch, AGENTOS_EMBED_SSO_TENANTS="[{")
    monkeypatch.delenv("AGENTOS_EMBED_SSO_ISSUER")
    with pytest.raises(ValueError):
        load_embed_config()


def test_tenant_groups_match_the_platform_chain_groups(monkeypatch):
    """§4.2: the tenant → group table must name the ``/chains/<tenant>`` groups the IdP
    mapper assigns and ``auth_claims`` derives a tenant from. (The realm IdP exports
    ``infra/keycloak/idp-prod/*.idp.json`` named by the spec are not in the repo; the
    check pins the shape + the two chains the CI values use.)"""
    set_embed_env(monkeypatch)
    loaded = load_embed_config()
    assert loaded is not None
    by_alias = {t.idp_alias: t.group for t in loaded.tenants.values()}
    assert by_alias == {"frt-identity-lc": "/chains/long_chau", "frt-identity": "/chains/fptshop"}
    assert loaded.tenants[TENANT_LC].idp_alias == "frt-identity-lc"


def test_client_secret_never_appears_in_config_repr(monkeypatch):
    set_embed_env(monkeypatch, AGENTOS_EMBED_SSO_CLIENT_IDS=json.dumps([CLIENT_ID, "b"]))
    loaded = load_embed_config()
    assert loaded is not None and loaded.client_ids == frozenset({CLIENT_ID, "b"})
    assert loaded.keycloak_client_secret == "test-only-not-a-secret"
    assert "test-only-not-a-secret" not in repr(loaded)
