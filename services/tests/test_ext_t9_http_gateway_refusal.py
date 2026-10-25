"""mcp-external-gateway T-9 / R-12 — ``http_gateway.fetch`` refuses the external zone.

The direct worker→Internet path to a vendor SaaS is closed: a fetch (or a redirect hop)
to a host of the external-zone registry fails with a policy error BEFORE any DNS lookup.
The list is the registry (``mcp_endpoints.allowed_hosts`` zone external + vendor profile
hosts) with the shipped profiles as floor. Real PostgreSQL clone for the registry part.
"""
from __future__ import annotations

import asyncio

import httpx
import pytest

from services.runtime.tools import external_zone_hosts as zone
from services.runtime.tools import mcp_endpoints as reg


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    zone.reset_cache()
    yield
    zone.reset_cache()


@pytest.fixture
def no_dns(monkeypatch):
    """Any DNS/SSRF resolution is a test failure: the refusal must come first. The
    non-vendor path resolves to a fixed public IP instead."""
    from services.runtime.activities import api_fetch

    calls: list[str] = []

    def _resolve(url, **_k):
        calls.append(url)
        return "93.184.216.34"

    monkeypatch.setattr(api_fetch, "ssrf_check_url", _resolve)
    monkeypatch.setattr(api_fetch, "ssrf_check_internal_url", _resolve)
    return calls


def _fetch(url: str, handler=None):
    from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch

    async def _go():
        transport = httpx.MockTransport(handler or (lambda r: httpx.Response(200, text="ok")))
        async with httpx.AsyncClient(transport=transport, timeout=5.0) as client:
            return await fetch(client, "GET", url, cap=10_000,
                               policy=HttpFetchPolicy(redirect="follow_public"))

    return asyncio.run(_go())


@pytest.mark.parametrize("url", ["https://graph.facebook.com/v23.0/me",
                                 "https://GRAPH.facebook.com./x",
                                 "https://openapi.zalo.me/v3.0/oa/message",
                                 "https://edge.graph.facebook.com/x"])        # subdomain
def test_fetch_to_a_vendor_host_is_refused_before_dns(url, no_dns):
    from services.runtime.activities.api_fetch import ApiFetchError

    with pytest.raises(ApiFetchError) as exc:
        _fetch(url)
    assert exc.value.reason == "ssrf" and "vùng ngoài" in str(exc.value)
    assert no_dns == []


def test_a_redirect_hop_to_a_vendor_is_refused(no_dns):
    from services.runtime.activities.api_fetch import ApiFetchError

    def handler(req):
        if req.headers["host"] == "docs.example.org":
            return httpx.Response(302, headers={"location": "https://graph.facebook.com/x"})
        return httpx.Response(200, text="vendor")

    with pytest.raises(ApiFetchError) as exc:
        _fetch("https://docs.example.org/start", handler)
    assert "vùng ngoài" in str(exc.value)
    assert len(no_dns) == 1                      # only the first (non-vendor) hop resolved


def test_a_non_vendor_host_is_fetched(no_dns):
    assert _fetch("https://docs.example.org/a").status_code == 200
    # a lookalike is not a subdomain of a listed host
    assert _fetch("https://notgraph.facebook.com.example.org/a").status_code == 200


def test_the_floor_is_the_shipped_vendor_profiles():
    hosts = zone.seed_hosts()
    assert {"graph.facebook.com", "openapi.zalo.me", "business-api.tiktok.com"} <= hosts
    assert "agentos-mcp-gateway.agentos.svc.cluster.local" not in hosts


def test_registry_hosts_come_from_external_endpoints(pg_conn, monkeypatch):
    monkeypatch.setattr(reg, "known_server_keys", lambda conn: {"acme-social"})
    host = "graph.acme-social.example"
    reg.upsert_endpoint(pg_conn, server_key="acme-social", environment="ci",
                        fields={"zone": "external", "base_url": f"https://{host}",
                                "auth_method": "client_credentials", "allowed_hosts": [host]},
                        actor="admin.platform")
    hosts = zone.registry_hosts(pg_conn)
    assert host in hosts
    assert zone.matches("api." + host, hosts)


def test_a_failed_registry_read_keeps_the_floor(monkeypatch):
    from services.api import config

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://nobody@127.0.0.1:1/x")
    assert zone.is_external_host("graph.facebook.com")
    assert not zone.is_external_host("docs.example.org")
