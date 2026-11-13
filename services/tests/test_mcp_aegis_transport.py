"""Per-server ``aegis`` transport (spec mcp-aegis-inside R-1/R-2/R-3/R-5/R-10).

A server row with ``transport='aegis'`` is dialled with MCP ``tools/call`` at its OWN
``base_url`` using the UNPREFIXED tool name, whatever ``AGENTOS_MCP_TRANSPORT`` says;
``transport IS NULL`` keeps today's behaviour. The network is stubbed at the ONE door
(``http_gateway.fetch``) exactly like ``test_mcp_transport_switch`` — except the
redirect test, which runs the REAL ``fetch`` over an ``httpx.MockTransport`` so the
refusal is the gateway's own policy, not a stub's.
"""
from __future__ import annotations

import json

import httpx
import psycopg
import pytest

from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.tools import http_gateway, mcp_client_hub, mcp_wire
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "longchau"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
AEGIS = "https://ci-aegis.frt.local/mcp/lc-inside-service"
AEGIS_HOST = "ci-aegis.frt.local"
#: a platform contract reading a NAME → VALUE map as rows (mcp-aegis-jira-confluence R-4)
ENTRIES_SCHEMA = {"type": "object", "required": ["items"], "x-agentos-entries": True,
                  "properties": {"items": {"type": "array", "items": {
                      "type": "object", "required": ["key", "value"],
                      "properties": {"key": {"type": "string"}, "value": {"type": "string"}}}}}}


def _seed(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, token_strategy, "
            " delegation_level, timeout_s, transport) VALUES "
            "('s1', %s, 'inside', 'http://mcp-mock-inside:8000', 'user', 'L1', 30, NULL), "
            "('s2', %s, 'lcinside', %s, 'user', 'L3', 30, 'aegis')",
            (TENANT, TENANT, AEGIS))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, input_schema, "
            " output_schema, effects, delegation_level, idempotency) VALUES "
            "('t1', %s, 'inside', 'leave_balance', '{\"type\":\"object\"}'::jsonb, "
            " '{}'::jsonb, 'read', 'L0', 'none'),"
            "('t2', %s, 'lcinside', 'getLeaveTypes', '{\"type\":\"object\"}'::jsonb, "
            " %s::jsonb, 'read', 'L0', 'none'),"
            "('t3', %s, 'lcinside', 'createLeaveRequest', '{\"type\":\"object\"}'::jsonb, "
            " '{}'::jsonb, 'write', 'L3', 'run_step'),"
            "('t4', %s, 'lcinside', 'submitStrict', '{\"type\":\"object\"}'::jsonb, "
            " %s::jsonb, 'write', 'L3', 'run_step'),"
            "('t5', %s, 'lcinside', 'listRoles', '{\"type\":\"object\"}'::jsonb, "
            " %s::jsonb, 'read', 'L0', 'none')",
            (TENANT, TENANT,
             json.dumps({"type": "object", "required": ["items"],
                         "properties": {"items": {"type": "array"}}}), TENANT,
             TENANT, json.dumps({"type": "object", "required": ["id"]}),
             TENANT, json.dumps(ENTRIES_SCHEMA)))
    conn.commit()


@pytest.fixture
def hub_db(pg_conn):
    apply_to(pg_conn)
    _seed(pg_conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def wire(monkeypatch):
    """Scripted door: each call pops the next responder; default = a JSON-array text."""
    calls: list[dict] = []
    script: list = []

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        req = {"url": url, "headers": dict(headers or {}), "body": json_body,
               "policy": policy}
        calls.append(req)
        if script:
            return script.pop(0)(req)
        return _ok_text('[{"code": "NP"}, {"code": "OM"}]')(req)

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    monkeypatch.setattr(mcp_wire, "_backoff", lambda attempt: 0)
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    monkeypatch.delenv("AGENTOS_MCP_CA_BUNDLE", raising=False)
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    return calls, script


def _ok_text(text: str):
    def responder(req):
        msg = {"jsonrpc": "2.0", "id": req["body"]["id"],
               "result": {"content": [{"type": "text", "text": text}], "isError": False}}
        return HttpFetchResult(200, json.dumps(msg).encode(), content_type="application/json")
    return responder


def _transport_fault(req):
    raise ApiFetchError("connect failed") from httpx.ConnectError("boom")


def _jwt(**claims) -> str:
    """A bearer as Keycloak mints it (signature irrelevant: the hub only reads a claim)."""
    import jwt

    return jwt.encode({"sub": "u1", **claims}, "test-only-hmac-key-not-a-secret-000000", algorithm="HS256")


#: The requester signed in through a company IdP (spec v3-sso-login R-5).
SSO_TOKEN = _jwt(identity_provider="frt-identity-lc")


async def _call(conn, **kw):
    args = {"tenant_id": TENANT, "server_key": "lcinside", "tool_name": "getLeaveTypes",
            "arguments": {}, "principal_token": SSO_TOKEN}
    return await mcp_client_hub.call_tool(conn, **{**args, **kw})


# ── R-1: transport NULL is unchanged; aegis goes to base_url ─────────────────


@pytest.mark.asyncio
async def test_null_transport_still_follows_the_global_switch(hub_db, wire):
    calls, script = wire
    script.append(_ok_text('{"balance_days": 7}'))
    outcome = await _call(hub_db, server_key="inside", tool_name="leave_balance")
    assert outcome.policy.transport is None
    assert [c["url"] for c in calls] == [GW]
    assert calls[0]["body"]["params"]["name"] == "inside_leave_balance"


@pytest.mark.asyncio
async def test_aegis_dials_base_url_with_the_unprefixed_name(hub_db, wire):
    calls, _ = wire
    outcome = await _call(hub_db)
    assert outcome.policy.transport == "aegis"
    assert [c["url"] for c in calls] == [AEGIS]  # never the gateway
    body, headers = calls[0]["body"], calls[0]["headers"]
    assert body["method"] == "tools/call"
    assert body["params"]["name"] == "getLeaveTypes"
    assert headers["Mcp-Name"] == "getLeaveTypes"
    assert calls[0]["policy"].allowed_hosts == frozenset({AEGIS_HOST})
    assert calls[0]["policy"].redirect == "reject"


@pytest.mark.parametrize("switch", ["legacy_http", "gateway"])
@pytest.mark.asyncio
async def test_aegis_ignores_the_global_switch(hub_db, wire, monkeypatch, switch):
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", switch)
    calls, _ = wire
    await _call(hub_db)
    assert [c["url"] for c in calls] == [AEGIS]


@pytest.mark.asyncio
async def test_aegis_without_base_url_fails_loud_and_never_dials(hub_db, wire):
    with hub_db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET base_url = '' WHERE server_key = 'lcinside'")
    hub_db.commit()
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    calls, _ = wire
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "policy"
    assert calls == []


# ── R-2: retry discipline matches the gateway path ───────────────────────────


@pytest.mark.asyncio
async def test_aegis_read_is_retried_after_a_transport_fault(hub_db, wire):
    calls, script = wire
    script.append(_transport_fault)
    outcome = await _call(hub_db)
    assert outcome.output == {"items": [{"code": "NP"}, {"code": "OM"}]}
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_aegis_write_is_sent_exactly_once(hub_db, wire):
    calls, script = wire
    script.extend([_transport_fault, _ok_text('{"result": true}')])
    with pytest.raises(mcp_client_hub.McpCallError):
        await _call(hub_db, tool_name="createLeaveRequest", idempotency_key="k1")
    assert len(calls) == 1


# ── R-3: the requester's own bearer, or auth ─────────────────────────────────


@pytest.mark.asyncio
async def test_aegis_sends_the_requesters_bearer(hub_db, wire):
    calls, _ = wire
    outcome = await _call(hub_db)
    assert calls[0]["headers"]["Authorization"] == f"Bearer {SSO_TOKEN}"
    assert outcome.identity.kind == "user"


@pytest.mark.parametrize("token", [_jwt(), _jwt(identity_provider=""), "opaque-usertok"],
                         ids=["password-jwt", "empty-idp", "not-a-jwt"])
@pytest.mark.asyncio
async def test_aegis_password_sign_in_is_sso_required_and_never_dials(hub_db, wire, token):
    """A password sign-in has no company identity: refused up front, naming the SSO
    buttons (the enabled provider labels), never a doomed call to Inside."""
    calls, _ = wire
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, principal_token=token)
    assert err.value.reason == "sso_required"
    assert "tên đăng nhập và mật khẩu" in str(err.value)
    assert calls == []


@pytest.mark.asyncio
async def test_non_aegis_user_server_still_takes_a_password_bearer(hub_db, wire):
    """The rule is the company transport's, not every ``user`` server's (the mock is not)."""
    calls, script = wire
    script.append(_ok_text('{"balance_days": 7}'))
    await _call(hub_db, server_key="inside", tool_name="leave_balance",
                principal_token="opaque-usertok")
    assert calls[0]["headers"]["Authorization"] == "Bearer opaque-usertok"


@pytest.mark.asyncio
async def test_aegis_missing_token_is_auth_and_never_dials(hub_db, wire):
    calls, _ = wire
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, principal_token=None)
    assert err.value.reason == "auth"
    assert calls == []


# ── R-2: a redirect to another host is refused by the REAL door ──────────────


@pytest.mark.asyncio
async def test_aegis_redirect_to_another_host_is_refused(monkeypatch):
    seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["host"])
        return httpx.Response(302, headers={"location": "https://evil.example.org/mcp"})

    real_client = httpx.AsyncClient

    def _client(*args, **kwargs):
        kwargs.pop("verify", None)
        return real_client(*args, transport=httpx.MockTransport(_handler), **kwargs)

    async def _pinned(client, url, *, trusted, allow_public_http):
        return "10.20.30.40"

    monkeypatch.setattr(httpx, "AsyncClient", _client)
    monkeypatch.setattr(http_gateway, "_resolve_pinned", _pinned)
    monkeypatch.delenv("AGENTOS_MCP_CA_BUNDLE", raising=False)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await mcp_wire.call_tool(AEGIS, "getLeaveTypes", {}, token="t", timeout_s=5,
                                 repeatable=True)
    assert err.value.reason == "http"
    assert seen == [AEGIS_HOST]  # one hop, the redirect target never reached


# ── R-5: JSON array → {"items": [...]} ───────────────────────────────────────


def test_array_text_is_normalised_to_items():
    out = mcp_wire.tool_output(
        {"content": [{"type": "text", "text": "[1, 2]"}]}, qualified="getLeaveTypes")
    assert out == {"items": [1, 2]}


def test_object_text_is_unchanged():
    out = mcp_wire.tool_output(
        {"content": [{"type": "text", "text": '{"employeeCode": "E1", "leaves": []}'}]},
        qualified="getLeaveTypes")
    assert out == {"employeeCode": "E1", "leaves": []}


def test_non_json_text_is_still_a_schema_error():
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        mcp_wire.tool_output({"content": [{"type": "text", "text": "OK"}]}, qualified="x")
    assert err.value.reason == "schema"


# ── mcp-aegis-jira-confluence: a 204 write answers empty text; a name → value map ──


def _empty(req):
    msg = {"jsonrpc": "2.0", "id": req["body"]["id"],
           "result": {"content": [{"type": "text", "text": ""}], "isError": False}}
    return HttpFetchResult(200, json.dumps(msg).encode(), content_type="application/json")


@pytest.mark.parametrize("content", [[{"type": "text", "text": ""}],
                                     [{"type": "text", "text": "  "}], []])
def test_empty_success_is_an_empty_object_only_when_allowed(content):
    result = {"content": content, "isError": False}
    assert mcp_wire.tool_output(result, qualified="w", empty_ok=True) == {}
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        mcp_wire.tool_output(result, qualified="w")
    assert err.value.reason == "schema"


def test_non_json_text_on_a_write_degrades_to_empty_when_empty_is_allowed():
    # A write whose contract accepts {} (empty_ok) succeeding with a non-JSON status text is
    # a 204-style "wrote, no business body": aegis cannot template an empty 204 into JSON
    # (Higress gjson_template rejects a non-JSON body), so Jira's PUT /issue & transitions
    # arrive empty or as plain text. Degrade to {} (§0), never fail the governed write.
    assert mcp_wire.tool_output({"content": [{"type": "text", "text": "OK"}]}, qualified="w",
                                empty_ok=True) == {}
    # A READ never sets empty_ok, so a read answering non-JSON still fails loud.
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        mcp_wire.tool_output({"content": [{"type": "text", "text": "OK"}]}, qualified="w")
    assert err.value.reason == "schema"


@pytest.mark.asyncio
async def test_a_write_answered_204_succeeds_when_its_contract_accepts_empty(hub_db, wire):
    calls, script = wire
    script.append(_empty)
    outcome = await _call(hub_db, tool_name="createLeaveRequest", idempotency_key="k204")
    assert outcome.output == {} and len(calls) == 1


@pytest.mark.parametrize("tool", ["getLeaveTypes", "submitStrict"])
@pytest.mark.asyncio
async def test_empty_answer_stays_loud_for_a_read_or_a_write_promising_fields(hub_db, wire,
                                                                               tool):
    _, script = wire
    script.extend([_empty, _empty, _empty])  # a read is retried on nothing here: one call
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, tool_name=tool, idempotency_key="k-empty")
    assert err.value.reason == "schema"


def test_contract_view_reads_a_map_as_entries_and_leaves_the_rest():
    roles = {"Administrators": "https://j/role/10002", "Developers": "https://j/role/10001"}
    assert mcp_wire.contract_view(roles, ENTRIES_SCHEMA) == {"items": [
        {"key": "Administrators", "value": "https://j/role/10002"},
        {"key": "Developers", "value": "https://j/role/10001"}]}
    assert mcp_wire.contract_view(roles, {"type": "object"}) == roles  # not declared
    nested = {"a": {"b": 1}}
    assert mcp_wire.contract_view(nested, ENTRIES_SCHEMA) == nested  # not a flat map
    assert mcp_wire.contract_view({}, ENTRIES_SCHEMA) == {"items": []}


@pytest.mark.asyncio
async def test_the_hub_validates_the_entries_view(hub_db, wire):
    _, script = wire
    script.append(_ok_text('{"Users": "https://j/role/10000"}'))
    outcome = await _call(hub_db, tool_name="listRoles")
    assert outcome.output == {"items": [{"key": "Users", "value": "https://j/role/10000"}]}


# ── R-10: CA bundle, never verify=False ──────────────────────────────────────


def test_no_ca_bundle_uses_system_trust(monkeypatch):
    monkeypatch.delenv("AGENTOS_MCP_CA_BUNDLE", raising=False)
    assert mcp_wire.tls_verify() is True


def test_configured_ca_bundle_becomes_an_ssl_context(monkeypatch):
    import ssl

    import certifi

    monkeypatch.setenv("AGENTOS_MCP_CA_BUNDLE", certifi.where())
    ctx = mcp_wire.tls_verify()
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED


@pytest.mark.asyncio
async def test_ca_bundle_reaches_the_http_client(monkeypatch):
    import ssl

    import certifi

    captured: dict = {}
    real_client = httpx.AsyncClient

    def _client(*args, **kwargs):
        captured["verify"] = kwargs.get("verify")
        return real_client(*args, **{k: v for k, v in kwargs.items() if k != "verify"})

    async def _fake_fetch(client, method, url, **kw):
        return _ok_text("[]")({"body": kw["json_body"]})

    monkeypatch.setenv("AGENTOS_MCP_CA_BUNDLE", certifi.where())
    monkeypatch.setattr(httpx, "AsyncClient", _client)
    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    out = await mcp_wire.call_tool(AEGIS, "getLeaveTypes", {}, token="t", timeout_s=5,
                                   repeatable=True)
    assert out == {"items": []}
    assert isinstance(captured["verify"], ssl.SSLContext)


@pytest.mark.asyncio
async def test_missing_ca_bundle_path_is_policy_and_never_dials(monkeypatch, tmp_path):
    calls: list = []

    async def _fake_fetch(*a, **kw):
        calls.append(1)

    monkeypatch.setenv("AGENTOS_MCP_CA_BUNDLE", str(tmp_path / "no-such-ca.pem"))
    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await mcp_wire.call_tool(AEGIS, "getLeaveTypes", {}, token="t", timeout_s=5,
                                 repeatable=True)
    assert err.value.reason == "policy"
    assert "AGENTOS_MCP_CA_BUNDLE" in str(err.value)
    assert calls == []


# ── R-1: schema guard + idempotent DDL ───────────────────────────────────────


def test_transport_check_rejects_unknown_values(hub_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        with hub_db.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET transport = 'gateway' "
                        "WHERE server_key = 'inside'")
    hub_db.rollback()


def test_ddl_applies_twice_and_keeps_the_column(pg_conn):
    apply_to(pg_conn)
    apply_to(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'mcp_servers' AND column_name = 'transport'")
        row = cur.fetchone()
        cur.execute("SELECT count(*) AS n FROM pg_constraint "
                    "WHERE conname = 'chk_mcp_servers_transport'")
        n = cur.fetchone()["n"]
    assert row["is_nullable"] == "YES"
    assert n == 1


# ── R-10: a REAL TLS handshake against a server signed by a private CA ───────


def _private_ca_and_server_cert(tmp_path):
    """A throw-away CA and a ``localhost`` server cert it signed (both PEM files)."""
    import datetime as dt
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = dt.datetime.now(dt.UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-internal-ca")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - dt.timedelta(minutes=1))
          .not_valid_after(now + dt.timedelta(hours=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True,
                                       crl_sign=True, content_commitment=False,
                                       key_encipherment=False, data_encipherment=False,
                                       key_agreement=False, encipher_only=False,
                                       decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
                         critical=False)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
            .issuer_name(ca_name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=1))
            .not_valid_after(now + dt.timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
                           critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    ca_path, cert_path, key_path = (tmp_path / "ca.pem", tmp_path / "srv.pem",
                                    tmp_path / "srv.key")
    ca_path.write_bytes(ca.public_bytes(pem))
    cert_path.write_bytes(cert.public_bytes(pem))
    key_path.write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return ca_path, cert_path, key_path


async def _tls_get(tmp_path, monkeypatch, *, trust_ca: bool) -> int:
    """GET over TLS to a local server signed by a private CA, with the wire's ``verify``."""
    import asyncio
    import ssl

    ca_path, cert_path, key_path = _private_ca_and_server_cert(tmp_path)
    server_ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    server_ctx.load_cert_chain(cert_path, key_path)

    async def _handle(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError, ssl.SSLError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(_handle, "127.0.0.1", 0, ssl=server_ctx)
    port = server.sockets[0].getsockname()[1]
    if trust_ca:
        monkeypatch.setenv("AGENTOS_MCP_CA_BUNDLE", str(ca_path))
    else:
        monkeypatch.delenv("AGENTOS_MCP_CA_BUNDLE", raising=False)
    try:
        async with httpx.AsyncClient(verify=mcp_wire.tls_verify(), timeout=5) as client:
            return (await client.get(f"https://localhost:{port}/")).status_code
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_private_ca_bundle_completes_a_real_tls_handshake(tmp_path, monkeypatch):
    assert await _tls_get(tmp_path, monkeypatch, trust_ca=True) == 200


@pytest.mark.asyncio
async def test_without_the_ca_bundle_the_private_cert_is_refused(tmp_path, monkeypatch):
    with pytest.raises(httpx.ConnectError):
        await _tls_get(tmp_path, monkeypatch, trust_ca=False)


def test_ca_bundle_adds_to_the_default_roots_instead_of_replacing_them(tmp_path,
                                                                       monkeypatch):
    """The internal CA must not drop the public roots another MCP endpoint relies on."""
    ca_path, _, _ = _private_ca_and_server_cert(tmp_path)
    monkeypatch.setenv("AGENTOS_MCP_CA_BUNDLE", str(ca_path))
    assert mcp_wire.tls_verify().cert_store_stats()["x509_ca"] > 1


# ── mcp-aegis-jira-confluence R-14: the aegis endpoint is resolved at CALL time ──


@pytest.mark.asyncio
async def test_aegis_base_setting_wins_over_the_seeded_row(hub_db, wire, monkeypatch):
    """The deployment's ``AGENTOS_MCP_AEGIS_BASE_URL`` moves every aegis server at call
    time — the row still holds the kind-mock URL it was seeded with (no re-seed)."""
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "http://ci-aegis.frt.local/")
    calls, _ = wire
    await _call(hub_db)
    assert [c["url"] for c in calls] == ["http://ci-aegis.frt.local/mcp/lcinside"]


@pytest.mark.asyncio
async def test_aegis_base_setting_also_serves_a_row_without_base_url(hub_db, wire, monkeypatch):
    with hub_db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET base_url = '' WHERE server_key = 'lcinside'")
    hub_db.commit()
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "http://ci-aegis.frt.local")
    calls, _ = wire
    await _call(hub_db)
    assert [c["url"] for c in calls] == ["http://ci-aegis.frt.local/mcp/lcinside"]


def test_seed_writer_uses_the_same_endpoint_formula(monkeypatch):
    from services.runtime.workforce_seed.writers import _aegis_base_url

    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "http://ci-aegis.frt.local/")
    assert _aegis_base_url({"server_key": "jira", "transport": "aegis"}) == \
        "http://ci-aegis.frt.local/mcp/jira"
    assert _aegis_base_url({"server_key": "jira", "transport": None}) is None
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL")
    assert _aegis_base_url({"server_key": "jira", "transport": "aegis"}) is None


# ── R-5 prerequisite: aegis's "call failed, status: 404" of a READ = absent ────

#: The REAL aegis answer for an unknown Jira user (probe 2026-10-27, OQ-3).
_JIRA_404 = ('call failed, status: 404, response: {"errorMessages":["The user named '
             "'90099' does not exist\"],\"errors\":{}}")


def _tool_error(text: str):
    def responder(req):
        msg = {"jsonrpc": "2.0", "id": req["body"]["id"],
               "result": {"content": [{"type": "text", "text": text}], "isError": True}}
        return HttpFetchResult(200, json.dumps(msg).encode(), content_type="application/json")
    return responder


def _declare_absent(conn, tool: str, statuses) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_server_tools SET output_schema = output_schema || %s::jsonb "
                    "WHERE server_key = 'lcinside' AND tool_name = %s",
                    (json.dumps({"x-agentos-absent-on": statuses}), tool))
    conn.commit()
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()


@pytest.mark.asyncio
async def test_declared_404_of_a_read_is_the_absent_answer(hub_db, wire):
    _declare_absent(hub_db, "getLeaveTypes", [404])
    calls, script = wire
    script.append(_tool_error(_JIRA_404))
    outcome = await _call(hub_db)
    assert outcome.output == {"items": []}  # every required array empty — schema-valid
    assert len(calls) == 1  # an answer, not a retried failure


@pytest.mark.asyncio
async def test_undeclared_404_stays_a_tool_error(hub_db, wire):
    calls, script = wire
    script.append(_tool_error(_JIRA_404))
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == "http"


@pytest.mark.asyncio
async def test_a_write_never_reads_404_as_absent(hub_db, wire):
    _declare_absent(hub_db, "createLeaveRequest", [404])
    calls, script = wire
    script.append(_tool_error(_JIRA_404))
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db, tool_name="createLeaveRequest", idempotency_key="k1")
    assert err.value.reason == "http"


@pytest.mark.parametrize(("status", "reason"), [(401, "auth"), (403, "not_permitted")])
@pytest.mark.asyncio
async def test_upstream_credential_status_maps_to_the_credential_reason(
        hub_db, wire, status, reason):
    calls, script = wire
    script.append(_tool_error(f"call failed, status: {status}, response: {{}}"))
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await _call(hub_db)
    assert err.value.reason == reason


def test_absent_output_is_the_smallest_valid_answer():
    import jsonschema

    from services.runtime.tools.mcp_aegis_result import absent_output, upstream_status

    user = {"type": "object", "additionalProperties": False, "x-agentos-absent-on": [404],
            "properties": {"name": {"type": ["string", "null"]}}}
    groups = {"type": "object", "required": ["items"], "x-agentos-absent-on": [404],
              "properties": {"items": {"type": "array", "items": {"type": "string"}}}}
    assert absent_output(user, 404) == {}
    assert absent_output(groups, 404) == {"items": []}
    jsonschema.validate({"items": []}, groups)
    assert absent_output(groups, 500) is None
    assert absent_output({**groups, "required": ["items", "id"]}, 404) is None
    assert upstream_status({"isError": True, "content": [
        {"type": "text", "text": "No user: call failed, status: 404"}]}) is None
    assert upstream_status({"isError": False, "content": [
        {"type": "text", "text": "call failed, status: 404"}]}) is None
