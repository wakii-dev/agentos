"""vendor-rest served for real (uvicorn + MCP SDK 2.3.0) in front of the fake vendors:
every profile passes the AgentOS conformance checker in ``--strict`` (writes probed too),
the idempotency key travels from ``params._meta`` to the engine, and a call without the
vendor token is refused before any vendor request.

Runs in the connector venv (``requirements-dev.txt``: the SDK is never in services/)."""
from __future__ import annotations

import json
from typing import Any

import fake_vendor as fv
import mcp_conformance as checker
import pytest
import server as vr

GATEWAY_BEARER = "conformance-token"
VENDOR_TOKEN = "SAMPLE-VENDOR-TOKEN-LIVE"


def _hub(app: Any, *, token: str | None = VENDOR_TOKEN) -> Any:
    """What the platform hub does per call: the vendor token + account + tenant headers,
    and a fresh idempotency key in ``params._meta`` of every tools/call."""
    extra = [(b"x-agentos-tenant", b"fptshop"), (b"x-vendor-account", b"ACCT-MOCK-1")]
    if token:
        extra.append((b"x-vendor-token", token.encode()))
    counter = iter(range(1, 1_000_000))

    async def wrapped(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await app(scope, receive, send)
            return
        body, more = b"", True
        while more:
            msg = await receive()
            body += msg.get("body", b"")
            more = msg.get("more_body", False)
        try:
            rpc = json.loads(body) if body else None
        except ValueError:
            rpc = None
        if isinstance(rpc, dict) and rpc.get("method") == "tools/call" and \
                isinstance(rpc.get("params"), dict):
            rpc["params"].setdefault("_meta", {}).setdefault("io.agentos/idempotency-key",
                                                             f"K-{next(counter)}")
            body = json.dumps(rpc).encode()
        sent = False

        async def replay() -> dict:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        headers = [(k, v) for k, v in scope.get("headers") or [] if k != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        await app({**scope, "headers": [*headers, *extra]}, replay, send)

    return wrapped


def _app(**kw: Any) -> tuple[Any, dict, Any]:
    transport, vendors = fv.fake_all()
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())
    profiles, apps = tmp / "profiles", tmp / "apps"
    profiles.mkdir()
    for key in fv.ALL_VENDORS:
        (profiles / f"{key}.json").write_text(fv.profile_path(key).read_text("utf-8"), "utf-8")
        (apps / key).mkdir(parents=True)
        (apps / key / "app_key").write_text(fv.SAMPLE_APP_KEY)
        (apps / key / "app_secret").write_text(fv.SAMPLE_APP_SECRET)
    from urllib.parse import urlsplit

    # the egress allow-list also holds every token host (render: profile_host_gaps, T-4)
    token_hosts = {urlsplit(fv.load(k)[0]["auth"]["oauth"]["token_url_by_env"]["ci"]).hostname
                   for k in fv.ALL_VENDORS if "oauth" in fv.load(k)[0]["auth"]}
    app = vr.create_app(profiles_dir=str(profiles), catalog_dir=str(fv.FIXTURE_DIR),
                        environment="ci",
                        allowed_hosts=",".join(sorted({fv.host_of(k) for k in fv.ALL_VENDORS}
                                                      | token_hosts)),
                        base_urls=[f"{k}=https://{fv.host_of(k)}" for k in fv.ALL_VENDORS],
                        app_credentials_dir=str(apps), inner_transport=transport, **kw)
    return app, vendors, transport


def _samples(key: str) -> dict[str, dict]:
    _, fixture = fv.load(key)
    out = {}
    for tool in fixture["tools"]:
        schema, args = tool["input_schema"], {}
        for name in schema.get("required") or []:
            prop = schema["properties"][name]
            if "enum" in prop:
                args[name] = prop["enum"][0]
            elif prop.get("type") == "integer":
                args[name] = max(1, prop.get("minimum", 1))
            elif prop.get("format") == "date":
                args[name] = "2026-10-24"
            elif name == "template_name":
                args[name] = "xac_nhan_don_mau"
            else:
                args[name] = "X-MOCK-1"
        out[tool["name"]] = args
    return out


@pytest.mark.parametrize("key", fv.ALL_VENDORS)
def test_every_vendor_is_conformant_strict(serve, key):
    app, _, _ = _app()
    url = serve(_hub(app))
    report = checker.run(f"{url}/{key}/mcp", server_key=key, token=GATEWAY_BEARER, strict=True,
                         probe_writes=True, samples=_samples(key),
                         descriptor_schema=checker.find_descriptor_schema(None))
    failed = [f"{c.id} {c.tool}: {c.message}" for c in report.checks if c.level != checker.PASS]
    assert not failed, failed


def test_the_idempotency_key_from_meta_reaches_the_vendor_once(serve):
    app, vendors, _ = _app()
    url = serve(_hub(app))
    client = checker.Client(f"{url}/meta-pages/mcp", GATEWAY_BEARER, 10)
    args = {"comment_id": "CMT-MOCK-1", "text": "Cảm ơn anh chị!"}
    answers = []
    for _ in range(2):  # the checker's rpc() drops _meta, so the body is built here
        body, headers = checker.build_request("tools/call", {"name": "reply_comment",
                                                             "arguments": args},
                                              request_id=1, token=GATEWAY_BEARER)
        body["params"]["_meta"]["io.agentos/idempotency-key"] = "K-SAME"
        headers["Authorization"] = f"Bearer {GATEWAY_BEARER}"
        ans = client.post_raw(json.dumps(body).encode(), headers)
        resp = checker.find_response(
            checker.parse_messages(ans.body, ans.headers.get("content-type", "")), 1)
        assert resp["result"]["isError"] is False, resp
        answers.append(resp["result"]["structuredContent"])
    assert answers[0] == answers[1] == {"reply_id": "CMT-MOCK-R1"}
    posts = [r for r in vendors["meta-pages"].requests if r.method == "POST"]
    assert len(posts) == 1


def test_a_call_without_the_vendor_token_never_reaches_the_vendor(serve):
    app, vendors, transport = _app()
    url = serve(_hub(app, token=None))
    client = checker.Client(f"{url}/meta-pages/mcp", GATEWAY_BEARER, 10)
    _, resp = client.rpc("tools/call", {"name": "list_posts", "arguments": {}})
    result = resp["result"]
    assert result["isError"] is True
    assert result["_meta"]["io.agentos/error"]["code"] == "upstream_unauthorized"
    assert vendors["meta-pages"].requests == [] and transport.unrouted == []


def test_mcp_without_the_gateway_bearer_is_401(serve):
    import urllib.error
    import urllib.request

    app, _, _ = _app()
    url = serve(app)
    req = urllib.request.Request(f"{url}/meta-pages/mcp", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)  # noqa: S310 - local test server
    assert exc.value.code == 401


def test_healthz_lists_every_vendor(serve):
    import urllib.request

    app, _, _ = _app()
    url = serve(app)
    with urllib.request.urlopen(f"{url}/healthz", timeout=5) as resp:  # noqa: S310
        body = json.loads(resp.read())
    # + the hidden OAuth admin server (spec mcp-external-gateway T-8)
    assert body["servers"] == sorted([*fv.ALL_VENDORS, vr.OAUTH_SERVER_KEY])
    assert body["environment"] == "ci"


def test_the_hidden_oauth_tools_are_served_apart_from_every_vendor(serve):
    """``/vendor-oauth/mcp`` lists exactly the four admin tools; no vendor server lists any
    of them (a worker's catalog never contains them); the authorize URL works over MCP."""
    app, vendors, _ = _app()
    url = serve(_hub(app, token=None))
    admin = checker.Client(f"{url}/{vr.OAUTH_SERVER_KEY}/mcp", GATEWAY_BEARER, 10)
    _, listing = admin.rpc("tools/list", {})
    names = {t["name"] for t in listing["result"]["tools"]}
    assert names == {"oauth_authorize_url", "oauth_exchange_code", "oauth_refresh",
                     "oauth_revoke"}
    for key in fv.ALL_VENDORS:
        _, vlist = checker.Client(f"{url}/{key}/mcp", GATEWAY_BEARER, 10).rpc("tools/list", {})
        assert not names & {t["name"] for t in vlist["result"]["tools"]}, key
    _, resp = admin.rpc("tools/call", {"name": "oauth_authorize_url", "arguments": {
        "server_key": "acme-social", "state": "S" * 43, "code_challenge": "C" * 43,
        "redirect_uri": "https://portal.example.test/api/integrations/vendor-oauth/acme-social/"
                        "callback"}})
    out = resp["result"]["structuredContent"]
    assert out["pkce"] is True and "code_challenge=" + "C" * 43 in out["authorize_url"]
    assert all(v.requests == [] for v in vendors.values())
