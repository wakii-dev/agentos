"""T-13 C5: the adapter admits ONLY the gateway's static key on ``/<key>/mcp``.

Prometheus may reach the adapter's port for ``/metrics`` (NetworkPolicy
``adapter-metrics-scrape``); a bearer that merely EXISTS must not open the vendor tools or
the hidden OAuth tools. With ``--gateway-key-file`` the SDK compares the bearer with the
mounted key in constant time; a configured but missing/empty file refuses to start.
Runs in the connector venv (SDK)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import fake_vendor as fv
import mcp_conformance as checker
import pytest
from agentos_mcp_sdk.server import BearerKeyError
from test_server_live import _app

KEY = "SAMPLE-GATEWAY-ADAPTER-KEY-0001"


def _post(url: str, bearer: str | None) -> int:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if bearer is not None:
        headers["Authorization"] = f"Bearer {bearer}"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - local server
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


def _key_file(tmp_path: Path, value: str = KEY) -> str:
    path = tmp_path / "key"
    path.write_text(value + "\n", encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("server", ["meta-pages", "vendor-oauth"])
def test_only_the_gateway_key_reaches_the_tools(serve, tmp_path, server):
    app, vendors, _ = _app(gateway_key_file=_key_file(tmp_path))
    url = serve(app)
    assert _post(f"{url}/{server}/mcp", "any-other-bearer") == 401   # e.g. a scraper
    assert _post(f"{url}/{server}/mcp", KEY[:-1]) == 401
    assert _post(f"{url}/{server}/mcp", None) == 401
    _, listing = checker.Client(f"{url}/{server}/mcp", KEY, 10).rpc("tools/list", {})
    assert listing["result"]["tools"]
    assert all(v.requests == [] for v in vendors.values())


def test_metrics_and_health_stay_open_without_a_bearer(serve, tmp_path):
    app, _, _ = _app(gateway_key_file=_key_file(tmp_path))
    url = serve(app)
    for path in ("/healthz", "/vendor-oauth/metrics", "/meta-pages/healthz"):
        with urllib.request.urlopen(f"{url}{path}", timeout=5) as resp:  # noqa: S310
            assert resp.status == 200, path


@pytest.mark.parametrize("content", [None, "", "  \n"])
def test_a_configured_key_file_missing_or_empty_refuses_to_start(tmp_path, content):
    path = tmp_path / "key"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(BearerKeyError):
        _app(gateway_key_file=str(path))


def test_without_a_key_file_any_bearer_still_works_for_local_use(serve):
    app, _, _ = _app()
    url = serve(app)
    assert _post(f"{url}/zalo-oa/mcp", "whatever") == 200
    assert fv.ALL_VENDORS
