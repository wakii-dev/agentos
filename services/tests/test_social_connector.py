"""W6 T-6.1 — marketing social-connector unit tests.

Covers the lane contract:
  * flag ``social_publish_live`` OFF → the factory returns the MOCK adapter.
  * the MOCK adapter publishes to a sandbox page + returns a deterministic fake
    ``post_id`` with the EXACT contract columns + ``status="sandboxed"``.
  * a page TOKEN round-trips through the SessionVault (Fernet at rest) — put then
    load returns the original token, and a direct ``_enc``/``_dec`` proves the
    stored blob is Fernet-encrypted (not plaintext).
  * with the flag ON but NO token stored, the LIVE adapter raises a clear
    ``SocialNotConfiguredError`` (OQ-2: FRT owns the real app/token).
  * an unsupported platform is rejected (non-retryable ``UnsupportedPlatformError``).

No network, no real DB: the vault is the in-memory ``TestSessionVault`` (conftest
monkey-patches ``SessionVault``); the live adapter's HTTP seam is never reached
(the token-load failure fires first).
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.session_vault import SessionVault  # patched to TestSessionVault
from services.runtime.social_connector import (
    POST_RESULT_COLUMNS,
    SANDBOX_PAGE,
    SUPPORTED_PLATFORMS,
    MockSocialConnector,
    PostResult,
    SocialNotConfiguredError,
    SocialPost,
    UnsupportedPlatformError,
    get_social_connector,
    load_token,
    put_token,
    token_key,
)
from services.runtime.social_connector.live_adapter import LiveSocialConnector


def _run(coro):
    return asyncio.run(coro)


# ── Factory: flag OFF → mock (the default cutover) ───────────────────────────
def test_factory_flag_off_returns_mock(monkeypatch):
    monkeypatch.delenv("AGENTOS_SOCIAL_PUBLISH_LIVE", raising=False)
    conn = get_social_connector(tenant_id="fptshop")
    assert isinstance(conn, MockSocialConnector)
    assert conn.adapter_name == "mock"


def test_factory_flag_off_explicit_false_returns_mock(monkeypatch):
    monkeypatch.setenv("AGENTOS_SOCIAL_PUBLISH_LIVE", "false")
    conn = get_social_connector(tenant_id="fptshop")
    assert isinstance(conn, MockSocialConnector)


def test_factory_flag_on_returns_live(monkeypatch):
    monkeypatch.setenv("AGENTOS_SOCIAL_PUBLISH_LIVE", "true")
    conn = get_social_connector(tenant_id="fptshop", vault=SessionVault())
    assert isinstance(conn, LiveSocialConnector)
    assert conn.adapter_name == "live"


# ── Mock adapter: sandbox post_id, contract columns, determinism ─────────────
def test_mock_publish_returns_sandbox_post_id():
    conn = MockSocialConnector()
    post = SocialPost(platform="facebook", page="my-page", content="Xin chào FPT Shop")
    result = _run(conn.publish_post(post))
    assert isinstance(result, PostResult)
    assert result.post_id.startswith("sbx_")
    assert result.status == "sandboxed"          # never "published"
    assert result.platform == "facebook"
    assert result.page == "my-page"
    assert "sandbox.local" in result.permalink


def test_mock_publish_uses_sandbox_page_when_none():
    conn = MockSocialConnector()
    result = _run(conn.publish_post(SocialPost(platform="zalo", page="", content="hi")))
    assert result.page == SANDBOX_PAGE


def test_mock_publish_result_has_exact_contract_columns():
    conn = MockSocialConnector()
    result = _run(conn.publish_post(SocialPost(platform="zalo", page="oa1", content="hi")))
    assert tuple(result.to_dict().keys()) == POST_RESULT_COLUMNS


def test_mock_publish_is_deterministic():
    conn = MockSocialConnector(published_at="2026-06-12T00:00:00+00:00")
    post = SocialPost(platform="facebook", page="p", content="same body", idempotency_key="run-1")
    r1 = _run(conn.publish_post(post))
    r2 = _run(MockSocialConnector(published_at="2026-06-12T00:00:00+00:00").publish_post(post))
    assert r1.to_dict() == r2.to_dict()
    # Different content ⇒ different post_id (downstream tracker has signal).
    other = SocialPost(platform="facebook", page="p", content="different", idempotency_key="run-1")
    assert _run(conn.publish_post(other)).post_id != r1.post_id


def test_mock_accepts_dict_request():
    conn = MockSocialConnector()
    result = _run(conn.publish_post({"platform": "Facebook", "page": "pg", "message": "via dict"}))
    assert result.platform == "facebook"   # coerced + lowercased
    assert result.post_id.startswith("sbx_")


def test_mock_rejects_unsupported_platform():
    conn = MockSocialConnector()
    with pytest.raises(UnsupportedPlatformError):
        _run(conn.publish_post(SocialPost(platform="tiktok", page="p", content="x")))


# ── Vault token round-trip (Fernet at rest) ──────────────────────────────────
def test_token_key_is_tenant_platform_page_scoped():
    assert token_key("fptshop", "Facebook", "page-1") == "social_token:fptshop:facebook:page-1"
    # distinct tenants never collide on the same page id
    assert token_key("long_chau", "facebook", "page-1") != token_key("fptshop", "facebook", "page-1")


def test_vault_token_round_trips_via_fernet():
    vault = SessionVault()
    secret = "EAAB-fake-fb-page-token-1234567890"
    key = put_token(vault, tenant_id="fptshop", platform="facebook",
                    page="page-1", token=secret, actor="anh.minh")
    assert key == token_key("fptshop", "facebook", "page-1")

    # Stored blob is Fernet-encrypted, NOT plaintext.
    stored = vault._store[key]["encrypted"]
    assert secret.encode() not in stored
    assert vault._dec(stored) == secret.encode()   # decrypts back through the cipher

    # The publish worker (service caller, bound to the token) loads it back intact.
    vault.bind_worker(key, "an_dang_bai")
    loaded = load_token(vault, tenant_id="fptshop", platform="facebook",
                        page="page-1", caller_kind="service", caller_worker_id="an_dang_bai")
    assert loaded == secret


def test_vault_token_round_trips_for_bound_service_worker():
    vault = SessionVault()
    secret = "zalo-oa-token-abcdef"
    key = put_token(vault, tenant_id="fptshop", platform="zalo",
                    page="oa-1", token=secret, actor="anh.minh")
    # Bind the publish worker so the SERVICE read (the runtime path) is authorised.
    vault.bind_worker(key, "an_dang_bai")
    loaded = load_token(vault, tenant_id="fptshop", platform="zalo", page="oa-1",
                        caller_kind="service", caller_worker_id="an_dang_bai")
    assert loaded == secret


def test_load_token_missing_returns_none():
    vault = SessionVault()
    # Service caller (the runtime publish path), tenant-scoped: a missing row
    # returns None before any binding check.
    loaded = load_token(vault, tenant_id="fptshop", platform="facebook",
                        page="never-stored", caller_kind="service",
                        caller_worker_id="an_dang_bai")
    assert loaded is None


def test_put_empty_token_rejected():
    vault = SessionVault()
    with pytest.raises(ValueError):
        put_token(vault, tenant_id="fptshop", platform="facebook", page="p", token="")


# ── Live adapter: flag ON but no token → clear not-configured error (OQ-2) ───
def test_live_adapter_raises_not_configured_without_token():
    vault = SessionVault()  # empty — no token stored
    conn = LiveSocialConnector(tenant_id="fptshop", vault=vault, actor="anh.minh",
                               caller_worker_id="an_dang_bai")
    with pytest.raises(SocialNotConfiguredError) as ei:
        _run(conn.publish_post(SocialPost(platform="facebook", page="page-1", content="hi")))
    assert "no facebook page token configured" in str(ei.value).lower()


def test_live_adapter_rejects_unsupported_platform_before_token():
    vault = SessionVault()
    conn = LiveSocialConnector(tenant_id="fptshop", vault=vault)
    with pytest.raises(UnsupportedPlatformError):
        _run(conn.publish_post(SocialPost(platform="instagram", page="p", content="x")))


def test_live_adapter_call_seam_not_implemented_oq2():
    # Even WITH a token, the real Graph/Zalo call is an explicit OQ-2 stub.
    vault = SessionVault()
    put_token(vault, tenant_id="fptshop", platform="facebook", page="page-1",
              token="EAAB-token", actor="anh.minh")
    vault.bind_worker(token_key("fptshop", "facebook", "page-1"), "an_dang_bai")
    conn = LiveSocialConnector(tenant_id="fptshop", vault=vault,
                               caller_worker_id="an_dang_bai")
    with pytest.raises(NotImplementedError):
        _run(conn.publish_post(SocialPost(platform="facebook", page="page-1", content="hi")))


# ── Supported-platform contract ──────────────────────────────────────────────
def test_supported_platforms_are_fb_and_zalo():
    assert set(SUPPORTED_PLATFORMS) == {"facebook", "zalo"}
