"""``/v2/sessions`` projection (``_v2_shapes.session_item``) — #1709.

The "Phiên đăng nhập portal" card names an unnamed session from portal · owner · created_at
and labels a machine credential (``api_cred:`` / ``social_token:``) by its key. The FE type
``SessionItem`` (``services/ui-v2/src/lib/types.ts``) declares ``actor`` + ``key``; the
projection used to drop both, so every unnamed card read "api". Pure test (no DB).
"""
from __future__ import annotations

from services.api import _v2_shapes as shapes

_ENGINE_ROW = {
    "key": "api_cred:fptshop:mcp_user.run_x:access_token:principal",
    "name": None,
    "name_source": "auto",
    "actor": "finance.lead",
    "status": "expired",
    "source_system": "api",
    "created_at": "2026-10-31 18:31",
    "bound_workflows": [],
    "bound_workflow_count": 0,
}


def test_session_item_keeps_actor_and_key_for_distinct_card_titles():
    out = shapes.session_item(_ENGINE_ROW)
    assert out["actor"] == "finance.lead"
    assert out["key"] == _ENGINE_ROW["key"]
    # key is the session identity, not extra provenance: same value as session_id.
    assert out["session_id"] == out["key"]


def test_session_item_still_drops_internal_provenance():
    out = shapes.session_item(_ENGINE_ROW)
    assert "name_source" not in out


def test_session_item_absent_actor_and_key_stay_absent():
    out = shapes.session_item({"session_id": "s-1", "source_system": "tax"})
    assert out == {"session_id": "s-1", "source_system": "tax"}
