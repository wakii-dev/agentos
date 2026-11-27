"""The v2 draft carries the show-me door bit (spec portal-v2-setup-from-data R-8).

The wizard form mounts the "Kết quả mong đợi" upload only when
``intake_from_example_enabled`` is true, and the bit must come from the SAME resolver
the engine gates on (``config_flags.intake_from_example_enabled``) — otherwise the
upload shows for a tenant whose describe/build calls answer ``FEATURE_DISABLED`` (or
hides for a tenant that has the door ON). The v1 draft contract stays unchanged.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest


def _get(monkeypatch, enabled: bool) -> tuple[dict, dict]:
    from services.api import config_flags, routes_teams_drafts as drafts, _teams_helpers
    from services.api import routes_v2_setup as v2

    classic = {"ok": True, "data": {"form_draft": {}}}
    seen: dict = {}

    async def fake_get(_sid, _principal):
        return {"ok": True, "data": dict(classic["data"])}

    def fake_flag(*, tenant_id=None):
        seen["tenant_id"] = tenant_id
        return enabled

    monkeypatch.setattr(drafts, "get_draft", fake_get)
    monkeypatch.setattr(config_flags, "intake_from_example_enabled", fake_flag)
    monkeypatch.setattr(_teams_helpers, "_get_tenant_id", lambda _p: "tenant-a")
    monkeypatch.setattr(_teams_helpers, "_get_store", lambda: object())
    monkeypatch.setattr(_teams_helpers, "_require_session", lambda *_a, **_kw: {"v2_setup": {}})
    out = asyncio.run(v2.v2_get_draft("s1", SimpleNamespace(username="user", is_admin=False)))
    return out, {**seen, "classic": classic}


@pytest.mark.parametrize("enabled", [True, False])
def test_v2_draft_carries_the_engine_flag_for_the_callers_tenant(monkeypatch, enabled):
    out, seen = _get(monkeypatch, enabled)

    assert out["data"]["intake_from_example_enabled"] is enabled
    assert seen["tenant_id"] == "tenant-a"
    # v1 contract untouched: the bit is projected by the v2 facade only.
    assert "intake_from_example_enabled" not in seen["classic"]["data"]


def test_flag_resolver_defaults_off_without_override(monkeypatch):
    from services.api import config_flags

    monkeypatch.delenv("AGENTOS_INTAKE_FROM_EXAMPLE", raising=False)
    monkeypatch.setattr(config_flags, "_tenant_flag_override", lambda *_a, **_kw: None)

    assert config_flags.intake_from_example_enabled(tenant_id="tenant-a") is False
