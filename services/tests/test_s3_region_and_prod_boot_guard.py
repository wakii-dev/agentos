"""prod-readiness R-1 + R-2 (spec docs/specs/prod-readiness.html, T-1).

R-1: ``AGENTOS_S3_REGION`` / ``AGENTOS_S3_ADDRESSING_STYLE`` reach EVERY client the
gateway builds (internal + presign), defaults stay today's behaviour, and the KB FAQ
golden tool builds its client through ``get_s3_client_for``.
R-2: a production api/worker boot refuses the dev S3 fallbacks, naming the key only.

Pure: boto3 client construction is offline; no network, no database.
"""
from __future__ import annotations

import pytest

pytest.importorskip("boto3")

from services.api import config_fallback  # noqa: E402
from services.api.config import settings  # noqa: E402
from services.api.config_infra import assert_no_dev_s3_fallback  # noqa: E402
from services.infra import s3_client  # noqa: E402
from services.runtime import store_boot  # noqa: E402

_REAL_ENDPOINT = "https://s3.prod-store.example"
_REAL_KEY = "prod-access-key-id"


@pytest.fixture(autouse=True)
def _s3_settings(monkeypatch):
    for name in ("AGENTOS_S3_REGION", "AGENTOS_S3_ADDRESSING_STYLE", "AGENTOS_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "s3_endpoint", "http://minio.internal:9000", raising=False)
    monkeypatch.setattr(settings, "s3_external_url", "", raising=False)
    monkeypatch.setattr(settings, "s3_access_key", "AK", raising=False)
    monkeypatch.setattr(settings, "s3_secret_key", "SK", raising=False)


def _addressing(client) -> str | None:
    return (client.meta.config.s3 or {}).get("addressing_style")


# ── R-1: region + addressing style ───────────────────────────────────────────


def test_defaults_keep_todays_behaviour_for_both_clients():
    internal = s3_client.get_s3_client()
    presign = s3_client.get_s3_presign_client()
    assert internal.meta.region_name == presign.meta.region_name == "us-east-1"
    assert _addressing(internal) is None  # internal never set one
    assert _addressing(presign) == "path"
    assert presign.meta.config.signature_version == "s3v4"
    assert isinstance(presign, s3_client._MeteredS3Client)


def test_region_and_addressing_reach_internal_and_presign_clients(monkeypatch):
    monkeypatch.setenv("AGENTOS_S3_REGION", "hn-1")
    monkeypatch.setenv("AGENTOS_S3_ADDRESSING_STYLE", "virtual")
    for client in (s3_client.get_s3_client(), s3_client.get_s3_presign_client()):
        assert client.meta.region_name == "hn-1"
        assert _addressing(client) == "virtual"
        assert client.meta.config.request_checksum_calculation == "when_required"


def test_unknown_addressing_style_fails_loud(monkeypatch):
    monkeypatch.setenv("AGENTOS_S3_ADDRESSING_STYLE", "vhost")
    with pytest.raises(ValueError, match="AGENTOS_S3_ADDRESSING_STYLE"):
        s3_client.get_s3_client()


def test_kb_faq_golden_client_goes_through_the_gateway(monkeypatch):
    from services.runtime.ai.eval import kb_faq_golden_source as src

    seen: dict = {}
    real = s3_client.get_s3_client_for

    def _spy(*args, **kwargs):
        seen.update(args=args, kwargs=kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr("services.infra.s3_client.get_s3_client_for", _spy)
    monkeypatch.setenv("AGENTOS_S3_REGION", "hn-1")
    client = src.s3_client("http://eval.example:9000", "AK", "SK")
    assert seen["args"] == ("http://eval.example:9000", "AK", "SK")
    assert isinstance(client, s3_client._MeteredS3Client)
    # behaviour kept: path addressing, bounded retries + timeouts; region from settings.
    assert client.meta.region_name == "hn-1"
    assert _addressing(client) == "path"
    assert client.meta.config.retries == {"total_max_attempts": 5, "mode": "standard"}
    assert (client.meta.config.connect_timeout, client.meta.config.read_timeout) == (15, 120)


# ── R-2: production refuses the dev fallbacks ────────────────────────────────


def test_settings_defaults_are_the_guarded_dev_fallbacks():
    """The guard compares against config_fallback's constants; Settings repeats the
    literals, so drift between them would silently disarm the guard."""
    from services.api.config import Settings

    fields = getattr(Settings, "model_fields", None)
    if fields is None:
        pytest.skip("pydantic-settings absent — Settings is the _Fallback")
    assert fields["s3_endpoint"].default == config_fallback.DEV_S3_ENDPOINT
    assert fields["s3_access_key"].default == config_fallback.DEV_S3_ACCESS_KEY
    assert fields["s3_secret_key"].default == config_fallback.DEV_S3_SECRET_KEY


@pytest.mark.parametrize("endpoint,key,secret,named", [
    (config_fallback.DEV_S3_ENDPOINT, _REAL_KEY, _REAL_KEY, "AGENTOS_S3_ENDPOINT"),
    (_REAL_ENDPOINT, config_fallback.DEV_S3_ACCESS_KEY, _REAL_KEY, "AGENTOS_S3_ACCESS_KEY"),
    (_REAL_ENDPOINT, "", _REAL_KEY, "AGENTOS_S3_ACCESS_KEY"),
    (_REAL_ENDPOINT, _REAL_KEY, config_fallback.DEV_S3_SECRET_KEY, "AGENTOS_S3_SECRET_KEY"),
])
def test_production_refuses_dev_fallbacks_naming_the_key_only(endpoint, key, secret, named):
    with pytest.raises(RuntimeError) as exc:
        assert_no_dev_s3_fallback("production", endpoint=endpoint, access_key=key,
                                  secret_key=secret)
    assert named in str(exc.value)
    for value in (endpoint, key, secret):
        if value:
            assert value not in str(exc.value)


@pytest.mark.parametrize("environment,endpoint,key", [
    ("production", _REAL_ENDPOINT, _REAL_KEY),
    ("prod", _REAL_ENDPOINT, _REAL_KEY),
    ("development", config_fallback.DEV_S3_ENDPOINT, config_fallback.DEV_S3_ACCESS_KEY),
    ("ci", config_fallback.DEV_S3_ENDPOINT, config_fallback.DEV_S3_ACCESS_KEY),
])
def test_guard_passes_real_values_and_non_production_tiers(environment, endpoint, key):
    assert_no_dev_s3_fallback(environment, endpoint=endpoint, access_key=key,
                              secret_key=key)


def test_boot_refuses_before_the_store_connects_in_production(monkeypatch):
    """The shared api/worker boot step runs the guard first: no Store is built."""
    monkeypatch.setenv("AGENTOS_ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "s3_endpoint", config_fallback.DEV_S3_ENDPOINT,
                        raising=False)
    calls: list = []
    with pytest.raises(RuntimeError, match="AGENTOS_S3_ENDPOINT"):
        store_boot.store_with_retry("postgresql://x", store_factory=calls.append,
                                    sleep=lambda _s: None)
    assert calls == []


def test_boot_proceeds_in_production_with_real_values(monkeypatch):
    monkeypatch.setenv("AGENTOS_ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "s3_endpoint", _REAL_ENDPOINT, raising=False)
    monkeypatch.setattr(settings, "s3_access_key", _REAL_KEY, raising=False)
    monkeypatch.setattr(settings, "s3_secret_key", _REAL_KEY, raising=False)
    sentinel = object()
    assert store_boot.store_with_retry(store_factory=lambda: sentinel) is sentinel
