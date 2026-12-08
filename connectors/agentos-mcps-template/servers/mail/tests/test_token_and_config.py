"""Rotating refresh token (R-5) through the real Graph adapter on a fake Transport, the
Secret persister on a fake Kubernetes API, and the allowed-domain validation (R-7)."""
from __future__ import annotations

import asyncio
import base64
import json

import httpx2
import mcp_conformance as checker
import pytest
import server as mail
from fake_mail import BUCKET, KEYS, MAILBOX, MemoryStore, send_args, with_tenant, write_files
from m365_connector import TransportResult
from mail_config import AllowedDomainError, parse_allowed_domains
from mail_graph import HttpxTransport, KubeSecretPersister, build_graph_connector


class FakeGraph:
    """Token endpoint + an empty mailbox; records every request host/path."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.refreshes = 0

    async def request(self, method, url, *, headers, params=None, json=None, cap, retry,
                      data=None):
        self.calls.append((method, url))
        if "login.microsoftonline.com" in url:
            self.refreshes += 1
            body = {"access_token": f"at-{self.refreshes}", "refresh_token":
                    f"rt-{self.refreshes}", "expires_in": 3600}
            return TransportResult(200, _json(body))
        return TransportResult(200, _json({"value": []}))


def _json(obj) -> bytes:
    return json.dumps(obj).encode()


def _graph_calls(fake: FakeGraph) -> list[str]:
    return [u for _, u in fake.calls if "graph.microsoft.com" in u]


def _app(tmp_path, fake, persist):
    conn = build_graph_connector(transport=fake, tenant="t", client_id="c",
                                 client_secret="s", refresh_token="rt-0", persist=persist)
    return mail.create_app(mock=False, mailbox=MAILBOX, connector=conn, store=MemoryStore(),
                           store_bucket=BUCKET, **write_files(tmp_path))


def _get(url):
    _, resp = checker.Client(f"{url}/mcp/dispatch", KEYS["dispatch"], 10).rpc(
        "tools/call", {"name": "get_mail_dispatch", "arguments": {"dispatch_id": "d"}})
    return resp["result"]


def test_rotated_token_is_persisted_before_graph_is_called(serve, tmp_path):
    fake, stored = FakeGraph(), []
    url = serve(with_tenant(_app(tmp_path, fake, stored.append)))
    assert _get(url)["structuredContent"] == {"status": "not_found"}
    assert stored == ["rt-1"] and _graph_calls(fake)


def test_persist_failure_fails_the_call_and_never_reaches_graph(serve, tmp_path):
    fake = FakeGraph()

    def broken(_token: str) -> None:
        raise PermissionError("forbidden")

    url = serve(with_tenant(_app(tmp_path, fake, broken)))
    for _ in range(2):  # the provider stays disabled: no retry on the old token
        result = _get(url)
        assert result["isError"] is True
        assert result["_meta"]["io.agentos/error"]["code"] == "internal"
    assert fake.refreshes == 1 and _graph_calls(fake) == []
    _, resp = checker.Client(f"{url}/mcp/send", KEYS["send"], 10).rpc(
        "tools/call", {"name": "send_tracked_mail", "arguments": send_args()})
    assert resp["result"]["isError"] is True and _graph_calls(fake) == []


def _sa(tmp_path):
    sa = tmp_path / "sa"
    sa.mkdir()
    (sa / "token").write_text("sa-token", encoding="utf-8")
    (sa / "namespace").write_text("agentos", encoding="utf-8")
    return sa


def test_secret_persister_merge_patches_only_refresh_token(tmp_path):
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={})

    persist = KubeSecretPersister("mcp-mail-graph", sa_dir=_sa(tmp_path),
                                  transport=httpx2.MockTransport(handler))
    asyncio.run(persist("rt-new"))
    (req,) = seen
    assert req.method == "PATCH"
    assert req.url.path == "/api/v1/namespaces/agentos/secrets/mcp-mail-graph"
    assert req.headers["content-type"] == "application/merge-patch+json"
    assert req.headers["authorization"] == "Bearer sa-token"
    body = json.loads(req.content)
    assert body == {"data": {"refresh_token": base64.b64encode(b"rt-new").decode()}}


def test_secret_persister_raises_on_refusal(tmp_path):
    persist = KubeSecretPersister("mcp-mail-graph", sa_dir=_sa(tmp_path), transport=(
        httpx2.MockTransport(lambda _r: httpx2.Response(403, json={}))))
    with pytest.raises(RuntimeError):
        asyncio.run(persist("rt-new"))


def test_transport_refuses_hosts_outside_graph_and_login():
    from m365_connector import M365Error

    transport = HttpxTransport(transport=httpx2.MockTransport(
        lambda _r: httpx2.Response(200)))
    with pytest.raises(M365Error):
        asyncio.run(transport.request("GET", "https://elsewhere.invalid/x", headers={},
                                      cap=10, retry=True))


@pytest.mark.parametrize("raw", [None, [], ["not a domain"], ["fpt.com", ""], ["@fpt.com"]])
def test_bad_allowed_domain_refuses(raw):
    with pytest.raises(AllowedDomainError):
        parse_allowed_domains(raw)

def test_allowed_domain_normalises():
    assert parse_allowed_domains([" FPT.com ", "fpt.com"]) == frozenset({"fpt.com"})
