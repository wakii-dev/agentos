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
