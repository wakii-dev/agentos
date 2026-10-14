"""T-16 (spec kb-policy-chatbot R-19, ADR-0055 §1): the declarative REST connector.

No network: ``httpx.MockTransport`` answers a fake QMS, and the SSRF guard's DNS
lookup is stubbed the way ``test_api_fetch`` does it (``socket.getaddrinfo``), so
the REAL guard still runs — the tests exercise the production path, not a bypass.

Covered here:

* config validation (JSON Schema + the cross-field rules) with field-level messages;
* pagination in all three shapes (page / offset / cursor) incl. termination;
* ``updated_since`` rendering per wire format, and the "cursor watermark is not a
  date" rule;
* field mapping (dotted paths, deleted flags, inline content vs download url);
* auth header injection from the vault, and the fail-closed path when no secret
  was stored;
* the SSRF guard: public https only, private IPs refused, allowlisted internal
  host permitted, metadata/loopback refused EVEN when allowlisted, and a
  download_url that leaves the source's host refused;
* retry: 503 then 200 succeeds, 404 does not retry.
"""
from __future__ import annotations

import json

import httpx
import pytest

from services.runtime.knowledge.connectors import build_connector
from services.runtime.knowledge.connectors.base import ConnectorError, SourceRecord
from services.runtime.knowledge.connectors.config_schema import (
    ConnectorConfigError, validate_connector_config,
)
from services.runtime.knowledge.connectors.rest import RestConnector

TENANT = "fptshop"
HOST = "qms.example.com"
BASE = f"https://{HOST}/api"

BASE_CONFIG = {
    "base_url": BASE,
    "list": {"path": "/documents", "items_path": "data.items"},
    "pagination": {"kind": "page", "page_param": "page", "size_param": "size",
                   "page_size": 2, "start_page": 1},
    "updated_since": {"param": "updatedSince", "format": "iso8601"},
    "mapping": {"external_id": "id", "title": "name", "content": "body",
                "updated_at": "modifiedAt", "external_version": "rev",
                "deleted": "state", "deleted_true_value": "DELETED",
                "doc_code": "meta.code"},
    "defaults": {"scope_ids": [1], "audience": [{"kind": "all"}]},
}


def _patch_dns(monkeypatch, mapping: dict[str, str]) -> None:
    """Resolve only the hosts in ``mapping`` (the real SSRF guard still vets them)."""
    import services.runtime.activities.api_fetch as mod

    def fake_getaddrinfo(host, port, *a, **kw):
        if host not in mapping:
            raise OSError(f"unknown host {host}")
        return [(2, 1, 6, "", (mapping[host], port or 443))]

    monkeypatch.setattr(mod.socket, "getaddrinfo", fake_getaddrinfo)


class _Server:
    """Records requests and replies from a scripted handler."""

    def __init__(self, handler):
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        def _handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.handler(request, len(self.requests))

        return httpx.MockTransport(_handle)


@pytest.fixture()
def mock_http(monkeypatch):
    """Route every ``httpx.AsyncClient`` through a scripted MockTransport."""
    holder: dict[str, _Server] = {}
    real_init = httpx.AsyncClient.__init__

    def patched_init(self, *args, **kwargs):
        server = holder.get("server")
        if server is not None:
            kwargs["transport"] = server.transport()
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched_init)

    def install(handler) -> _Server:
        server = _Server(handler)
        holder["server"] = server
        return server

    return install


def _page(items: list[dict], *, next_cursor: str | None = None) -> httpx.Response:
    body: dict = {"data": {"items": items}}
    if next_cursor is not None:
        body["meta"] = {"next": next_cursor}
    return httpx.Response(200, json=body)


def _doc(i: int, *, rev: str = "1", state: str = "ACTIVE", body: str = "") -> dict:
    return {"id": f"QMS-{i}", "name": f"Quy định {i}", "rev": rev, "state": state,
            "modifiedAt": f"2026-10-0{i}T00:00:00+00:00",
            "body": body or f"# Điều {i}\nNội dung điều {i}.",
            "meta": {"code": f"QD-2026-{i:03d}"}}


def _connector(config: dict, **kw) -> RestConnector:
    return RestConnector(config, tenant_id=TENANT, source_id=7, **kw)


# ── config validation ────────────────────────────────────────────────────────


def test_valid_config_passes():
    assert validate_connector_config(dict(BASE_CONFIG)) is not None


@pytest.mark.parametrize("mutate,field", [
    (lambda c: c.pop("base_url"), "base_url"),
    (lambda c: c.update(base_url="ftp://x.example.com"), "base_url"),
    (lambda c: c.pop("list"), "list"),
    (lambda c: c.update(list={}), "list.path"),
    (lambda c: c.pop("mapping"), "mapping"),
    (lambda c: c.update(mapping={"title": "name"}), "mapping.external_id"),
    (lambda c: c.pop("defaults"), "defaults"),
    (lambda c: c.update(defaults={"scope_ids": []}), "defaults.scope_ids"),
    (lambda c: c.update(auth={"kind": "oauth2"}), "auth.kind"),
    (lambda c: c.update(pagination={"kind": "spiral"}), "pagination.kind"),
    (lambda c: c.update(updated_since={"param": "s", "format": "roman"}),
     "updated_since.format"),
    (lambda c: c.update(unknown_key=1), "config"),
])
def test_schema_rejects_with_field_message(mutate, field):
    config = json.loads(json.dumps(BASE_CONFIG))
    mutate(config)
    with pytest.raises(ConnectorConfigError) as err:
        validate_connector_config(config)
    assert err.value.field == field
    assert err.value.detail


def test_requires_a_content_route():
    config = json.loads(json.dumps(BASE_CONFIG))
    config["mapping"].pop("content")
    with pytest.raises(ConnectorConfigError) as err:
        validate_connector_config(config)
    assert err.value.field == "mapping.content"


@pytest.mark.parametrize("auth,field", [
    ({"kind": "bearer"}, "auth.credential_ref"),
    ({"kind": "api_key_header", "credential_ref": "api_cred:fptshop:x:token"},
     "auth.header_name"),
    ({"kind": "basic", "credential_ref": "api_cred:fptshop:x:basic_password"},
     "auth.username"),
])
def test_auth_cross_field_rules(auth, field):
    config = {**json.loads(json.dumps(BASE_CONFIG)), "auth": auth}
    with pytest.raises(ConnectorConfigError) as err:
        validate_connector_config(config)
    assert err.value.field == field


def test_cursor_pagination_requires_next_path():
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "pagination": {"kind": "cursor", "cursor_param": "c"}}
    with pytest.raises(ConnectorConfigError) as err:
        validate_connector_config(config)
    assert err.value.field == "pagination.next_path"


# ── listing: pagination, mapping, watermark ─────────────────────────────────


@pytest.mark.asyncio
async def test_page_pagination_walks_two_pages(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    server = mock_http(lambda req, n: _page([_doc(1), _doc(2)]) if n == 1
                       else _page([_doc(3)]))
    records = await _connector(dict(BASE_CONFIG)).list_changes(None)

    assert [r.external_id for r in records] == ["QMS-1", "QMS-2", "QMS-3"]
    assert [dict(r.url.params)["page"] for r in server.requests] == ["1", "2"]
    # A short page terminates the walk — no third request.
    assert len(server.requests) == 2
    first = records[0]
    assert first.title == "Quy định 1" and first.doc_code == "QD-2026-001"
    assert first.content.startswith("# Điều 1") and first.external_version == "1"
    assert first.updated_at is not None and not first.deleted


@pytest.mark.asyncio
async def test_offset_pagination(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "pagination": {"kind": "offset", "offset_param": "from",
                             "limit_param": "take", "page_size": 2}}
    server = mock_http(lambda req, n: _page([_doc(1), _doc(2)]) if n == 1
                       else _page([]))
    records = await _connector(config).list_changes(None)

    assert len(records) == 2
    assert [dict(r.url.params)["from"] for r in server.requests] == ["0", "2"]


@pytest.mark.asyncio
async def test_cursor_pagination_and_watermark(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "pagination": {"kind": "cursor", "cursor_param": "c",
                             "next_path": "meta.next"}}
    server = mock_http(lambda req, n: _page([_doc(1)], next_cursor="C2") if n == 1
                       else _page([_doc(2)], next_cursor=None))
    connector = _connector(config)
    records = await connector.list_changes(None)

    assert [r.external_id for r in records] == ["QMS-1", "QMS-2"]
    assert dict(server.requests[1].url.params)["c"] == "C2"
    # Walk completed (next is null) ⇒ keep the previous watermark, re-list next time.
    assert connector.next_cursor() == "C2"


@pytest.mark.asyncio
async def test_updated_since_formats(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    seen = {}
    for fmt, expected in [("iso8601", "2026-10-01T00:00:00+00:00"),
                          ("date", "2026-10-01"), ("epoch_s", "1790812800")]:
        config = json.loads(json.dumps(BASE_CONFIG))
        config["updated_since"] = {"param": "updatedSince", "format": fmt}
        server = mock_http(lambda req, n: _page([]))
        await _connector(config).list_changes("2026-10-01T00:00:00+00:00")
        seen[fmt] = dict(server.requests[0].url.params)["updatedSince"]
        assert seen[fmt] == expected


@pytest.mark.asyncio
async def test_cursor_watermark_is_not_sent_as_updated_since(monkeypatch, mock_http):
    """An opaque cursor must never be shipped in a date parameter."""
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "pagination": {"kind": "cursor", "cursor_param": "c",
                             "next_path": "meta.next"}}
    server = mock_http(lambda req, n: _page([], next_cursor=None))
    await _connector(config).list_changes("OPAQUE-TOKEN")

    params = dict(server.requests[0].url.params)
    assert params.get("c") == "OPAQUE-TOKEN"
    assert "updatedSince" not in params


@pytest.mark.asyncio
async def test_deleted_flag_mapping(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: _page([_doc(1, state="DELETED")]) if n == 1 else _page([]))
    records = await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert records[0].deleted is True


@pytest.mark.asyncio
async def test_bad_items_path_fails_loud(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: httpx.Response(200, json={"nope": []}))
    with pytest.raises(ConnectorError) as err:
        await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert err.value.reason == "payload"


@pytest.mark.asyncio
async def test_non_json_response_fails_loud(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: httpx.Response(200, content=b"<html>nope</html>"))
    with pytest.raises(ConnectorError) as err:
        await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert err.value.reason == "payload"


@pytest.mark.asyncio
async def test_record_without_content_route_is_rejected(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: _page([{"id": "X", "name": "n"}]))
    with pytest.raises(ConnectorError) as err:
        await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert err.value.reason == "payload"


# ── fetch ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_fetch_inline_content_needs_no_request(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    server = mock_http(lambda req, n: httpx.Response(200, json={}))
    record = SourceRecord(external_id="X", content="# Điều 1")
    assert await _connector(dict(BASE_CONFIG)).fetch(record) == "# Điều 1".encode()
    assert server.requests == []


@pytest.mark.asyncio
async def test_fetch_download_url(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: httpx.Response(200, content=b"%PDF-1.7 ..."))
    record = SourceRecord(external_id="X", download_url=f"{BASE}/files/x.pdf")
    assert (await _connector(dict(BASE_CONFIG)).fetch(record)).startswith(b"%PDF")


@pytest.mark.asyncio
async def test_fetch_refuses_foreign_host(monkeypatch, mock_http):
    """A mapped download_url is SOURCE-controlled — it may not leave the source."""
    _patch_dns(monkeypatch, {HOST: "93.184.216.34", "evil.test": "93.184.216.35"})
    mock_http(lambda req, n: httpx.Response(200, content=b"x"))
    record = SourceRecord(external_id="X", download_url="https://evil.test/x.pdf")
    with pytest.raises(ConnectorError) as err:
        await _connector(dict(BASE_CONFIG)).fetch(record)
    assert err.value.reason == "ssrf"


# ── SSRF guard ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_private_ip_is_refused(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "10.1.2.3"})
    mock_http(lambda req, n: _page([]))
    with pytest.raises(ConnectorError) as err:
        await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert err.value.reason == "ssrf"


@pytest.mark.asyncio
async def test_plain_http_is_refused_without_allowlist(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {"qms.internal": "93.184.216.34"})
    mock_http(lambda req, n: _page([]))
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "base_url": "http://qms.internal/api"}
    with pytest.raises(ConnectorError):
        await _connector(config).list_changes(None)


@pytest.mark.asyncio
async def test_allowlisted_internal_host_is_permitted(monkeypatch, mock_http):
    """An in-cluster/Kong endpoint resolves privately — allowlisted, it must work."""
    _patch_dns(monkeypatch, {"qms.internal": "10.1.2.3"})
    mock_http(lambda req, n: _page([_doc(1)]) if n == 1 else _page([]))
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "base_url": "http://qms.internal/api"}
    records = await _connector(
        config, trusted_hosts=frozenset({"qms.internal"})).list_changes(None)
    assert [r.external_id for r in records] == ["QMS-1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("ip", ["169.254.169.254", "127.0.0.1"])
async def test_allowlist_never_opens_metadata_or_loopback(monkeypatch, mock_http, ip):
    _patch_dns(monkeypatch, {"qms.internal": ip})
    mock_http(lambda req, n: _page([]))
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "base_url": "http://qms.internal/api"}
    with pytest.raises(ConnectorError) as err:
        await _connector(config,
                         trusted_hosts=frozenset({"qms.internal"})).list_changes(None)
    assert err.value.reason == "ssrf"


# ── auth ─────────────────────────────────────────────────────────────────────


class _FakeVault:
    def __init__(self, value: bytes | None):
        self.value = value
        self.calls: list[dict] = []

    def get(self, key, **kw):
        self.calls.append({"key": key, **kw})
        return self.value


@pytest.mark.asyncio
async def test_bearer_token_is_injected_from_vault(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    server = mock_http(lambda req, n: _page([]))
    ref = f"api_cred:{TENANT}:kb_source.7:token"
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "auth": {"kind": "bearer", "credential_ref": ref}}
    vault = _FakeVault(b"s3cret")
    await _connector(config, vault=vault).list_changes(None)

    assert server.requests[0].headers["authorization"] == "Bearer s3cret"
    # Read as the fixed sync service principal, tenant-scoped.
    assert vault.calls[0]["caller_kind"] == "service"
    assert vault.calls[0]["tenant_id"] == TENANT


@pytest.mark.asyncio
async def test_api_key_header_is_injected(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    server = mock_http(lambda req, n: _page([]))
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "auth": {"kind": "api_key_header", "header_name": "X-Api-Key",
                       "credential_ref": f"api_cred:{TENANT}:kb_source.7:token"}}
    await _connector(config, vault=_FakeVault(b"abc123")).list_changes(None)
    assert server.requests[0].headers["x-api-key"] == "abc123"


@pytest.mark.asyncio
async def test_missing_secret_fails_closed(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: _page([]))
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "auth": {"kind": "bearer",
                       "credential_ref": f"api_cred:{TENANT}:kb_source.7:token"}}
    with pytest.raises(ConnectorError) as err:
        await _connector(config, vault=_FakeVault(None)).list_changes(None)
    assert err.value.reason == "auth"


@pytest.mark.asyncio
async def test_cross_tenant_credential_ref_is_refused(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    mock_http(lambda req, n: _page([]))
    config = {**json.loads(json.dumps(BASE_CONFIG)),
              "auth": {"kind": "bearer",
                       "credential_ref": "api_cred:longchau:kb_source.7:token"}}
    with pytest.raises(ConnectorError) as err:
        await _connector(config, vault=_FakeVault(b"nope")).list_changes(None)
    assert err.value.reason == "config"


# ── retry ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_retries_transient_then_succeeds(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    import services.runtime.knowledge.connectors.rest as rest_mod

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(rest_mod.asyncio, "sleep", no_sleep)
    server = mock_http(lambda req, n: httpx.Response(503) if n == 1 else _page([_doc(1)]))
    records = await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert len(server.requests) >= 2 and [r.external_id for r in records] == ["QMS-1"]


@pytest.mark.asyncio
async def test_client_error_does_not_retry(monkeypatch, mock_http):
    _patch_dns(monkeypatch, {HOST: "93.184.216.34"})
    server = mock_http(lambda req, n: httpx.Response(404))
    with pytest.raises(ConnectorError) as err:
        await _connector(dict(BASE_CONFIG)).list_changes(None)
    assert err.value.reason == "http" and len(server.requests) == 1


# ── factory ──────────────────────────────────────────────────────────────────


def test_factory_validates_and_builds():
    connector = build_connector(dict(BASE_CONFIG), tenant_id=TENANT, source_id=7)
    assert connector.kind == "rest"


def test_factory_rejects_unknown_adapter():
    config = {**json.loads(json.dumps(BASE_CONFIG)), "adapter": "soap"}
    with pytest.raises(ConnectorConfigError):
        build_connector(config, tenant_id=TENANT, source_id=7)
