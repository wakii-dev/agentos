"""External MCP gateway T-5 / R-5 — a vendor token never reaches a log, a tool error, a tool
output or a metric of the vendor-rest adapter.

The adapter receives the token per call (header inserted by the platform hub) and uses it
once. The real leak found while building it: ``httpx2`` logs every request URL at INFO,
and a profile with ``oauth2_query_token`` puts the token IN the URL. ``vr_engine`` holds the
``httpx2`` / ``httpcore2`` loggers at WARNING; this test drives every path (success, vendor
error, rate limit, redirect, refused call) with the root logger at DEBUG and is red when
that line is removed.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import tempfile
from pathlib import Path

import pytest
from prometheus_client import REGISTRY, generate_latest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
                       / "tests"))

import fake_vendor as fv  # noqa: E402
from agentos_mcp_sdk.contract import ToolFailure  # noqa: E402
from vr_engine import IDEMPOTENCY_HEADER, TENANT_HEADER  # noqa: E402
from vr_registry import build_engines, load_pairs  # noqa: E402

#: A distinctive test value (placeholder, never a real credential).
TOKEN = "SAMPLE-LEAK-CANARY-7f3a9c"


def _engines(scheme: dict):
    profile, _ = fv.load("acme-social")
    profile["auth"] = scheme
    tmp = tempfile.mkdtemp()
    Path(tmp, "acme-social.json").write_text(json.dumps(profile), encoding="utf-8")
    transport, vendors = fv.fake_all(("acme-social",))
    engines = build_engines(load_pairs(tmp, fv.FIXTURE_DIR), environment="ci",
                            allowed_hosts=frozenset({fv.host_of("acme-social")}),
                            overrides={"acme-social": f"https://{fv.host_of('acme-social')}"},
                            inner_transport=transport)
    return engines["acme-social"], vendors["acme-social"]


async def _every_path(engine, vendor) -> list[str]:
    seen: list[str] = []
    headers = {"x-vendor-token": TOKEN, TENANT_HEADER: "fptshop"}

    async def call(tool, args, extra=None, mode="default"):
        vendor.modes[tool] = mode
        try:
            seen.append(json.dumps(await engine.call(tool, args, {**headers, **(extra or {})}),
                                   ensure_ascii=False))
        except ToolFailure as exc:
            seen.append(f"{exc.code} {exc.message}")

    await call("list_mentions", {})
    await call("list_mentions", {}, mode="__expired_token__")
    await call("list_mentions", {}, mode="__redirect_internal__")
    await call("list_mentions", {}, mode="__rate_limited__")
    await call("reply_mention", {"mention_id": "MEN-MOCK-1", "text": "Cảm ơn!"},
               {IDEMPOTENCY_HEADER: "K-LEAK"})
    await call("reply_mention", {"mention_id": "MEN-MOCK-1", "text": "Cảm ơn!"})  # no key
    await engine.aclose()
    return seen


@pytest.mark.parametrize("scheme", [
    {"scheme": "oauth2_query_token", "query_param": "access_token"},
    {"scheme": "oauth2_bearer"},
    {"scheme": "static_header", "header_name": "Access-Token"},
], ids=["query", "bearer", "header"])
def test_the_token_never_reaches_logs_errors_outputs_or_metrics(scheme, caplog):
    caplog.set_level(logging.DEBUG)
    engine, vendor = _engines(scheme)
    seen = asyncio.run(_every_path(engine, vendor))
    assert vendor.requests, "the vendor must have been called (else the test proves nothing)"
    assert any(TOKEN in (str(r.url) + str(dict(r.headers))) for r in vendor.requests)
    assert TOKEN not in caplog.text, "vendor token found in the logs"
    assert all(TOKEN not in s for s in seen), "vendor token found in a tool output / error"
    assert TOKEN not in generate_latest(REGISTRY).decode(), "vendor token found in /metrics"


def test_the_http_client_loggers_are_held_above_info():
    """The guard itself (red when the logger-level line in vr_engine is removed)."""
    import vr_engine  # noqa: F401

    for name in ("httpx2", "httpcore2"):
        assert logging.getLogger(name).level >= logging.WARNING  # own level, not inherited
