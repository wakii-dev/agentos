"""prod-istio-routing T-3 — ``/auth/login`` audit IP follows the trusted-hop rule.

Pure tests (no DB, no app): ``client_ip_from_forwarded`` is the one place the api turns
``X-Forwarded-For`` + socket peer into a client IP, and must agree with the BFF's Fastify
``trustProxy`` hop function. An Envoy edge APPENDS to a client-supplied XFF, so the
leftmost entry is attacker-controlled once ``AGENTOS_TRUST_PROXY_HOPS`` is set.
"""
from __future__ import annotations

import pytest

from services.api.config_infra import get_trust_proxy_hops
from services.api.routes_auth import client_ip_from_forwarded, validate_auth_config

PEER = "10.0.0.9"


@pytest.mark.parametrize(
    ("xff", "hops", "expected"),
    [
        # Legacy (hops unset): leftmost entry, peer when no XFF — unchanged behaviour.
        ("1.2.3.4, 203.0.113.7", None, "1.2.3.4"),
        ("", None, PEER),
        # One trusted hop (the Envoy edge): the forged prefix is never reached.
        ("1.2.3.4, 203.0.113.7", 1, "203.0.113.7"),
        ("203.0.113.7", 1, "203.0.113.7"),
        # Two hops (e.g. ALB → gateway): second entry from the right.
        ("1.2.3.4, 203.0.113.7, 10.1.1.1", 2, "203.0.113.7"),
        # Fewer entries than hops ⇒ everything trusted ⇒ leftmost.
        ("203.0.113.7", 3, "203.0.113.7"),
        # Zero hops ⇒ XFF ignored entirely.
        ("1.2.3.4", 0, PEER),
        # Trusted hops but no header ⇒ peer; blanks/whitespace are not entries.
        ("", 1, PEER),
        (" 1.2.3.4 , ,203.0.113.7 ", 1, "203.0.113.7"),
    ],
)
def test_client_ip_from_forwarded(xff, hops, expected):
    assert client_ip_from_forwarded(xff, PEER, hops) == expected


def test_trust_proxy_hops_unset_is_legacy(monkeypatch):
    monkeypatch.delenv("AGENTOS_TRUST_PROXY_HOPS", raising=False)
    assert get_trust_proxy_hops() is None
    monkeypatch.setenv("AGENTOS_TRUST_PROXY_HOPS", "  ")
    assert get_trust_proxy_hops() is None


def test_trust_proxy_hops_parses_integer(monkeypatch):
    monkeypatch.setenv("AGENTOS_TRUST_PROXY_HOPS", "2")
    assert get_trust_proxy_hops() == 2
    monkeypatch.setenv("AGENTOS_TRUST_PROXY_HOPS", "0")
    assert get_trust_proxy_hops() == 0


@pytest.mark.parametrize("raw", ["-1", "1.5", "two", "true", "100"])
def test_trust_proxy_hops_malformed_fails_loud(monkeypatch, raw):
    monkeypatch.setenv("AGENTOS_TRUST_PROXY_HOPS", raw)
    with pytest.raises(ValueError, match="AGENTOS_TRUST_PROXY_HOPS"):
        get_trust_proxy_hops()


def test_malformed_hops_fails_at_boot_not_per_login(monkeypatch):
    """The per-login read sits next to a non-fatal audit block; a bad value must stop the
    API at import (``validate_auth_config``), never silently drop audit rows."""
    monkeypatch.setenv("AGENTOS_TRUST_PROXY_HOPS", "two")
    with pytest.raises(ValueError, match="AGENTOS_TRUST_PROXY_HOPS"):
        validate_auth_config()
