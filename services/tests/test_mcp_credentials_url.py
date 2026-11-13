"""R-12 — an MCP ``base_url`` cannot aim a credential inward; the dial refuses redirects.

Red when reverted: drop ``assert_safe_mcp_base_url`` from ``mcp_server_admin._check_url``
→ ``test_admin_door_refuses_dangerous_urls``; drop the guard's IP/name checks → the
parametrised ``test_guard_refuses``.
"""
from __future__ import annotations

import pytest

from services.runtime.tools import mcp_server_admin
from services.runtime.tools.mcp_catalog_sync import CatalogError
from services.runtime.tools.mcp_credentials_url import UnsafeMcpUrl, assert_safe_mcp_base_url

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    captured,
    cred_db,
    vault,
)

DANGEROUS = [
    "http://jira.example.test/mcp",            # plain http outside the cluster
    "https://127.0.0.1/mcp",                   # loopback
    "https://10.0.0.5/mcp",                    # private
    "https://169.254.169.254/latest/meta-data",  # link-local / cloud metadata
    "https://[::ffff:127.0.0.1]/mcp",          # IPv4-mapped IPv6 loopback
    "https://[::1]/mcp",                       # IPv6 loopback
    "https://localhost/mcp",
    "https://metadata.google.internal/",
    "https://2130706433/",                     # integer form of 127.0.0.1
    "https://0x7f.1/",                         # hex short form
    "https://user:pw@jira.example.test/",      # credential in the URL
    "https://0.0.0.0/",
]

SAFE = [
    "https://jira.example.test/mcp",
    "http://tracker.agentos.svc.cluster.local:8000",
    "https://8.8.8.8/mcp",
]


@pytest.mark.parametrize("url", DANGEROUS)
def test_guard_refuses(url):
    with pytest.raises(UnsafeMcpUrl):
        assert_safe_mcp_base_url(url)


@pytest.mark.parametrize("url", SAFE)
def test_guard_allows(url):
    assert assert_safe_mcp_base_url(f"  {url} ") == url


def test_http_internal_suffix_is_opt_in(monkeypatch):
    """ADR-0097: plain http to ``*.frt.local`` is refused by default and allowed only
    when the operator lists the suffix; a public host stays https-only either way."""
    monkeypatch.delenv("AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES", raising=False)
    with pytest.raises(UnsafeMcpUrl) as exc:
        assert_safe_mcp_base_url("http://ci-aegis.frt.local/mcp/lc-leave")
    assert exc.value.code == "insecure_scheme"

    monkeypatch.setenv("AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES", " .frt.local , ")
    assert (assert_safe_mcp_base_url("http://ci-aegis.frt.local/mcp/lc-leave")
            == "http://ci-aegis.frt.local/mcp/lc-leave")
    for url in ("http://jira.example.test/mcp", "http://evilfrt.local/mcp"):
        with pytest.raises(UnsafeMcpUrl):
            assert_safe_mcp_base_url(url)


@pytest.mark.parametrize("bad", [".local", "frt.local", ".frt..local"])
def test_http_internal_suffix_must_be_specific(monkeypatch, bad):
    monkeypatch.setenv("AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES", bad)
    with pytest.raises(ValueError):
        assert_safe_mcp_base_url("http://ci-aegis.frt.local/")


@pytest.mark.parametrize("url", DANGEROUS[:6])
def test_admin_door_refuses_dangerous_urls(url, monkeypatch):
    """The operator door (route → 422) runs the guard (gateway transport unlocks it)."""
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    with pytest.raises(CatalogError):
        mcp_server_admin._check("base_url", url)
    assert mcp_server_admin._check("base_url", SAFE[0]) == SAFE[0]


@pytest.mark.asyncio
async def test_owner_secret_dial_refuses_redirects(cred_db, vault, captured):
    """The credential leaves only through the shared door with redirects rejected and
    the egress pinned to the operator's host — a 30x cannot carry the PAT elsewhere."""
    from services.runtime.tools import mcp_client_hub
    from services.runtime.tools import mcp_credentials as mc

    from ._mcp_credentials_support import (
        CONSENT, OWNER, PAT, RUN, SERVER, TENANT, WORKFLOW, future)

    cred = mc.register_credential(
        cred_db, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER, secret=PAT,
        expires_at=future(), consent_text_version=CONSENT, actor=OWNER)
    mc.bind_credential(cred_db, vault, tenant_id=TENANT, workflow_id=WORKFLOW,
                       usage_id="s_search_a", server_key=SERVER, credential_id=cred["id"],
                       actor=OWNER)
    await mcp_client_hub.call_tool(
        cred_db, tenant_id=TENANT, server_key=SERVER, tool_name="search",
        arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id="s_search_a")
    policy = captured[0]["policy"]
    assert policy.redirect == "reject"
    assert policy.allowed_hosts == frozenset({"tracker.svc.cluster.local"})
