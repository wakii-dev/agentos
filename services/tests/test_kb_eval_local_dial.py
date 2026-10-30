"""The eval runners dial the local self-signed ingress on loopback (no hosts entry).

Found on the kind E2E (digital-worker-factory E2E-1): ``agentos.test`` deliberately has
NO /etc/hosts entry, so ``workflow_golden_run`` failed every case with a DNS error.
"""
from __future__ import annotations

import asyncio

import httpx

from services.runtime.ai.eval.kb_eval_auth import local_ingress_transport


def _seen(url: str) -> httpx.Request:
    transport = local_ingress_transport()
    captured: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    transport._inner = transport._plain = httpx.MockTransport(record)

    async def go() -> None:
        async with httpx.AsyncClient(transport=transport) as client:
            await client.get(url)

    asyncio.run(go())
    return captured[0]


def test_the_local_ingress_is_dialled_on_loopback_with_its_own_name():
    request = _seen("https://agentos.test:8443/api/healthz")
    assert request.url.host == "127.0.0.1" and request.url.port == 8443
    assert request.headers["host"] == "agentos.test:8443"
    assert request.extensions["sni_hostname"] == "agentos.test"


def test_any_other_host_is_never_re_pointed():
    request = _seen("https://kb.example.com/api/healthz")
    assert request.url.host == "kb.example.com"
    assert "sni_hostname" not in request.extensions


def _client_transport_of(base_url: str, monkeypatch):
    """Run ``kb_golden_run.execute`` until it builds its HTTP client; return the transport."""
    from services.runtime.ai.eval import kb_golden_run

    seen: dict[str, object] = {}

    class _Stop(Exception):
        pass

    def fake_client(*_a, **kwargs):
        seen["transport"] = kwargs.get("transport")
        raise _Stop

    monkeypatch.setattr(kb_golden_run.httpx, "AsyncClient", fake_client)
    try:
        asyncio.run(kb_golden_run.execute(
            [], base_url=base_url, password="x", concurrency=1, max_cost_usd=0,
            results_path=None, timeout=1.0))  # type: ignore[arg-type]
    except _Stop:
        pass
    return seen["transport"]


def test_kb_golden_run_dials_the_local_ingress_on_loopback(monkeypatch):
    # S5 kb-doc-faq-lifecycle: the KB golden failed every login with a DNS error because
    # kb_golden_run built its client WITHOUT the shared loopback transport.
    transport = _client_transport_of("https://agentos.test:8443/api", monkeypatch)
    assert transport is not None and hasattr(transport, "_inner")


def test_kb_golden_run_never_re_points_a_remote_host(monkeypatch):
    assert _client_transport_of("https://kb.example.com/api", monkeypatch) is None


def test_the_loopback_tls_decision_is_the_one_rule(monkeypatch):
    """#1607: the loopback transport takes its verification from ``tls_verify_for`` (the
    ONE allowlist), not from a literal — a host that the rule says to verify keeps
    verification on (red when the transport hard-codes it off again)."""
    import ssl

    from services.runtime.ai.eval import kb_eval_auth

    local = kb_eval_auth.local_ingress_transport()
    assert local._inner._pool._ssl_context.verify_mode == ssl.VerifyMode(0)
    monkeypatch.setattr(kb_eval_auth, "tls_verify_for", lambda _url: True)
    strict = kb_eval_auth.local_ingress_transport()
    assert strict._inner._pool._ssl_context.verify_mode == ssl.CERT_REQUIRED
