"""External MCP gateway T-5 — a WRITE to a vendor is never repeated by the adapter.

T-1 (docs/integrations/external-vendors/README.md): no phase-1 vendor honours an
idempotency key, so a second send is a second public reply / message. Rules pinned here
(each test is red when its rule is reverted in ``vr_engine``):

* a write is sent at most once per call — not after a 429, not after a vendor 5xx, not
  after a timeout (reads keep their bounded retry);
* a write whose outcome is unknown (timeout after connecting, transport fault, vendor 5xx)
  burns its platform idempotency key: the same key never sends again (``conflict``,
  non-retryable), so a re-run cannot double-post;
* a write that provably sent nothing (connection refused, allow-list refusal, 4xx/429)
  keeps its key usable.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx2
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
                       / "tests"))

import fake_vendor as fv  # noqa: E402
from agentos_mcp_sdk.contract import ERROR_CODES, ToolFailure  # noqa: E402
from vr_engine import IDEMPOTENCY_HEADER, TENANT_HEADER  # noqa: E402
from vr_registry import build_engines, load_pairs  # noqa: E402

TOKEN = "SAMPLE-VENDOR-TOKEN-0003"
KEY = "acme-social"
WRITE = ("reply_mention", {"mention_id": "MEN-MOCK-1", "text": "Cảm ơn!"})
READ = ("list_mentions", {})


class Scripted(httpx2.AsyncBaseTransport):
    """Answers each request with the next scripted outcome (a status or an exception)."""

    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.requests: list[httpx2.Request] = []

    async def handle_async_request(self, request):
        await request.aread()
        self.requests.append(request)
        step = self.script.pop(0) if self.script else 200
        if isinstance(step, Exception):
            raise step
        if step == 200:
            body = {"reply": {"id": "REP-MOCK-1"}} if request.method == "POST" else {"items": []}
            return httpx2.Response(200, json=body, request=request)
        return httpx2.Response(step, headers={"Retry-After": "0"}, json={}, request=request)


def _engine(tmp: Path, transport: Scripted, waits: list[float]):
    profile, _ = fv.load(KEY)
    profile["rate_limit"]["max_retries"] = 2
    (tmp / f"{KEY}.json").write_text(json.dumps(profile), encoding="utf-8")

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    engines = build_engines(load_pairs(tmp, fv.FIXTURE_DIR), environment="ci",
                            allowed_hosts=frozenset({fv.host_of(KEY)}),
                            overrides={KEY: f"https://{fv.host_of(KEY)}"},
                            inner_transport=transport, sleep=sleep)
    return engines[KEY]


def _h(idem: str | None = "K-1") -> dict[str, str]:
    h = {"x-vendor-token": TOKEN, TENANT_HEADER: "fptshop"}
    if idem:
        h[IDEMPOTENCY_HEADER] = idem
    return h


def _calls(tmp_path, script, calls):
    """Run ``calls`` [(tool, args, headers)] in order; returns (outcomes, transport, waits)."""
    transport, waits = Scripted(script), []

    async def go():
        engine = _engine(tmp_path, transport, waits)
        out = []
        for tool, args, headers in calls:
            try:
                out.append(("ok", await engine.call(tool, args, headers)))
            except ToolFailure as exc:
                out.append((exc.code, exc.message))
        await engine.aclose()
        return out

    return asyncio.run(go()), transport, waits


def _read_timeout():
    return httpx2.ReadTimeout("read timed out")


@pytest.mark.parametrize("first", [429, 503, 502, "timeout"], ids=str)
def test_a_write_is_sent_once_whatever_the_failure(tmp_path, first):
    step = _read_timeout() if first == "timeout" else first
    out, transport, waits = _calls(tmp_path, [step, 200, 200], [(*WRITE, _h())])
    assert out[0][0] != "ok"
    assert len(transport.requests) == 1, "a write was repeated"
    assert waits == []


def test_a_read_is_still_retried_after_a_429(tmp_path):
    out, transport, waits = _calls(tmp_path, [429, 200], [(*READ, _h(None))])
    assert out[0][0] == "ok" and len(transport.requests) == 2 and waits == [0.0]


@pytest.mark.parametrize("first", [503, "timeout"], ids=str)
def test_an_unknown_outcome_burns_the_idempotency_key(tmp_path, first):
    step = _read_timeout() if first == "timeout" else first
    out, transport, _ = _calls(tmp_path, [step, 200],
                               [(*WRITE, _h("K-X")), (*WRITE, _h("K-X")), (*WRITE, _h("K-Y"))])
    assert out[0][0] == "conflict" and ERROR_CODES["conflict"] is False  # never auto-retried
    assert "KHÔNG gửi lại" in out[0][1]
    assert out[1][0] == "conflict"            # same key: refused, nothing sent
    assert out[2][0] == "ok"                  # a NEW key (a human re-decided) may send
    assert len(transport.requests) == 2


@pytest.mark.parametrize("first", [httpx2.ConnectError("refused"), 429, 400], ids=str)
def test_a_write_that_provably_sent_nothing_keeps_its_key(tmp_path, first):
    out, transport, _ = _calls(tmp_path, [first, 200], [(*WRITE, _h("K-Z")), (*WRITE, _h("K-Z"))])
    assert out[0][0] != "ok" and out[0][0] != "conflict"
    assert out[1][0] == "ok" and len(transport.requests) == 2
