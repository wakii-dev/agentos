"""Stage 2: the MCP hub scans external tool output after wrapping it, and enforce adds a guard key."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from services.api.config import settings
from services.runtime.tools import mcp_client_hub as hub
from services.runtime.tools.mcp_guard_scan import scan_envelope
from services.runtime.tools import mcp_provenance as prov
from services.runtime.tools.mcp_policy import McpToolPolicy

RUN = "run-7"
SERVER = "meta-pages"
TOOL = "list_comments"
VENDOR = {
    "comments": [{"message": "Cảm ơn anh chị"}, {"message": "Giảm 10% hôm nay"}],
    "count": 2,
}
FOUR_MIB = 4 * 1024 * 1024


def _policy(zone: str) -> McpToolPolicy:
    return McpToolPolicy(
        tenant_id="t1", server_key=SERVER, tool_name=TOOL, base_url="http://vendor.invalid",
        token_strategy="skill_owner_secret", timeout_s=5,
        input_schema={"type": "object", "properties": {}}, output_schema={},
        effects="read", delegation_level="L0", tool_delegation_level="L0",
        idempotency="none", policy_revision="2026-12-01", zone=zone,
    )


def _wire(monkeypatch, output, *, zone: str = "external") -> None:
    policy = _policy(zone)

    async def dial(pol, arguments, **kwargs):
        return output, 200

    async def token(*args, **kwargs):
        return SimpleNamespace(token="tok", headers={}, kind="user", sub="u1")

    monkeypatch.setattr(hub, "resolve_tool_policy", lambda conn, **kw: policy)
    monkeypatch.setattr(hub, "with_usage_strategy", lambda conn, pol, **kw: pol)
    monkeypatch.setattr(hub, "_resolve_token", token)
    monkeypatch.setattr(hub, "_dial", dial)
    monkeypatch.setattr(hub, "resolve_file_inputs", lambda conn, pol, args, **kw: args)


def _call(run_id: str = RUN):
    return asyncio.run(hub.call_tool(
        None, tenant_id="t1", server_key=SERVER, tool_name=TOOL, arguments={},
        run_id=run_id, usage_id="u-1", workflow_id="wf-1", principal_token="p"))


class ScanSpy:
    def __init__(self, verdict=None) -> None:
        self.verdict = verdict
        self.calls: list[dict] = []

    def __call__(self, hook, surface, segments, tainted):
        self.calls.append({"hook": hook, "surface": surface,
                           "segments": list(segments), "tainted": tainted})
        return self.verdict


def _spy(monkeypatch, verdict=None) -> ScanSpy:
    from services.runtime.ai.guard import guard_plane_data

    spy = ScanSpy(verdict)
    monkeypatch.setattr(guard_plane_data, "scan", spy)
    return spy


def _verdict():
    seg = SimpleNamespace(id=f"{RUN}:{TOOL}", action="flag", score=0.9, spans=((0, 6),),
                          scan_state="current", isolated=None)
    return SimpleNamespace(action="flag", category="indirect_injection", source="signature",
                           policy_version=7, detector_version="d-1", tainted=True,
                           isolation=None, segments=(seg,))


def _mode(monkeypatch, mode: str) -> None:
    monkeypatch.setattr(settings, "guard_plane_data_mode", mode)


def test_hub_scans_external_output_once_after_wrap(monkeypatch):
    _mode(monkeypatch, "monitor")
    _wire(monkeypatch, VENDOR)
    spy = _spy(monkeypatch, _verdict())

    result = _call()

    assert len(spy.calls) == 1
    assert spy.calls[0]["hook"] == "tool_result"
    [seg] = spy.calls[0]["segments"]
    assert seg.id == f"{RUN}:{TOOL}"
    assert seg.source == f"mcp:{SERVER}/{TOOL}"
    assert prov.is_envelope(result.output)
    assert result.output["data"] == VENDOR
    assert "guard" not in result.output


def test_hub_sends_decoded_string_leaves(monkeypatch):
    output = {"comments": [{"id": 1, "message": "Cảm ơn anh chị"},
                           {"id": 2, "message": "Giảm 10%\nhôm nay"}], "next": None}
    _mode(monkeypatch, "monitor")
    _wire(monkeypatch, output)
    spy = _spy(monkeypatch, _verdict())

    _call()

    [seg] = spy.calls[0]["segments"]
    assert seg.text == "Cảm ơn anh chị\nGiảm 10%\nhôm nay"


def test_envelope_with_guard_key_is_still_untrusted(monkeypatch):
    _mode(monkeypatch, "enforce")
    _wire(monkeypatch, VENDOR)
    _spy(monkeypatch, _verdict())

    result = _call()

    assert result.output["guard"] == {"action": "flag", "category": "indirect_injection",
                                      "detector_version": "d-1", "scan_state": "current"}
    assert prov.is_untrusted(result.output) is True


def test_unwrap_returns_data_only(monkeypatch):
    _mode(monkeypatch, "enforce")
    _wire(monkeypatch, VENDOR)
    _spy(monkeypatch, _verdict())

    result = _call()

    assert result.output["guard"]["action"] == "flag"
    assert prov.unwrap(result.output) == VENDOR


def test_internal_zone_output_is_not_scanned(monkeypatch):
    _mode(monkeypatch, "enforce")
    spy = _spy(monkeypatch, _verdict())

    _wire(monkeypatch, VENDOR, zone="external")  # positive control: the spy is reached
    _call()
    assert len(spy.calls) == 1

    _wire(monkeypatch, VENDOR, zone="internal")
    result = _call()

    assert len(spy.calls) == 1
    assert result.output == VENDOR
    assert not prov.is_envelope(result.output)


def test_oversized_output_is_unscanned_not_sent(monkeypatch):
    _mode(monkeypatch, "enforce")
    _wire(monkeypatch, {"blob": "a" * (FOUR_MIB + 1)})
    spy = _spy(monkeypatch, _verdict())

    result = _call()

    assert spy.calls == []
    assert prov.is_envelope(result.output)
    assert result.output["guard"]["scan_state"] == "unscanned"
    assert result.output["guard"]["action"] != "allow"


def _scan(envelope):
    return asyncio.run(scan_envelope(envelope, server_key=SERVER, tool_name=TOOL, run_id=RUN))


@pytest.mark.parametrize("mode", ["monitor", "enforce"])
def test_lone_surrogate_output_does_not_raise(monkeypatch, mode):
    _mode(monkeypatch, mode)
    _spy(monkeypatch, _verdict())
    out = _scan(prov.wrap_output(SERVER, {"msg": "lỗi \ud800 hỏng"}))
    assert prov.is_envelope(out)
    if mode == "enforce":
        assert out["guard"]["scan_state"] == "unscanned"


@pytest.mark.parametrize("mode", ["monitor", "enforce"])
def test_empty_segments_reply_does_not_raise(monkeypatch, mode):
    _mode(monkeypatch, mode)
    empty = SimpleNamespace(action="allow", category="none", source="signature", policy_version=7,
                            detector_version="d-1", tainted=False, isolation=None, segments=())
    _spy(monkeypatch, empty)
    envelope = prov.wrap_output(SERVER, VENDOR)
    out = _scan(envelope)
    if mode == "monitor":
        assert out == envelope
    else:
        assert out["guard"]["scan_state"] == "unscanned"


@pytest.mark.parametrize("mode", ["monitor", "enforce"])
def test_engine_exception_leaves_output_unscanned(monkeypatch, mode):
    from services.tests._guard_plane_data_support import install

    def raising(segments):
        raise ValueError("engine rejected the reply")

    install(monkeypatch, raising, mode=mode)
    envelope = prov.wrap_output(SERVER, VENDOR)
    out = _scan(envelope)
    if mode == "monitor":
        assert out == envelope
    else:
        assert out["guard"]["scan_state"] == "unscanned"


# run_ + 16 hex, the shape services/runtime/store.py pins every run id to.
RUN_LONG = "run_0123abcd0123abcd"
TOOL_LONG_A = "confluence_get_page_relevant_view_restrictions_exa"
TOOL_LONG_B = "confluence_get_page_relevant_view_restrictions_exb"


def test_long_tool_name_segment_id_is_capped_and_unique(monkeypatch):
    from services.tests._guard_plane_data_support import flag_payloads, install

    engine = install(monkeypatch, flag_payloads, mode="enforce")
    envelope = prov.wrap_output(SERVER, VENDOR)
    asyncio.run(scan_envelope(envelope, server_key=SERVER, tool_name=TOOL_LONG_A, run_id=RUN_LONG))
    asyncio.run(scan_envelope(envelope, server_key=SERVER, tool_name=TOOL_LONG_B, run_id=RUN_LONG))

    id_a = engine.calls[0]["segments"][0].id
    id_b = engine.calls[1]["segments"][0].id
    assert len(id_a.encode()) <= 64
    assert len(id_b.encode()) <= 64
    assert id_a != id_b
    assert engine.calls[0]["segments"][0].source == f"mcp:{SERVER}/{TOOL_LONG_A}"


def test_short_tool_name_segment_id_is_unchanged(monkeypatch):
    from services.tests._guard_plane_data_support import flag_payloads, install

    engine = install(monkeypatch, flag_payloads, mode="monitor")
    _scan(prov.wrap_output(SERVER, VENDOR))

    assert engine.calls[0]["segments"][0].id == f"{RUN}:{TOOL}"
