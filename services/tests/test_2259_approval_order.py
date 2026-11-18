"""#2259 review P1-2 (spec ams-w1-02-single-card D-2): the cross-tenant merge of
``GET /approvals`` sorts by ``surfaced_at`` else ``created_at``, newest first — the key
``store.list_approvals`` orders by (``COALESCE(surfaced_at, created_at) DESC``).

Red when reverted: ``_approval_cross_tenant.merge`` back on ``created_at`` alone puts a
bumped home card (old ``created_at``, fresh ``surfaced_at``) below a newer card of another
tenant, i.e. the merged list disagrees with the store order.
"""
from __future__ import annotations


def test_a_bumped_card_sorts_by_its_surfaced_at():
    from services.api import _approval_cross_tenant as xt

    home = [{"approval_id": "bumped", "created_at": "2026-11-01T08:00:00+00:00",
             "surfaced_at": "2026-11-18T05:00:00+00:00"},
            {"approval_id": "h2", "created_at": "2026-11-05T08:00:00+00:00"}]
    extra = [{"approval_id": "x1", "created_at": "2026-11-10T08:00:00+00:00"}]
    assert [r["approval_id"] for r in xt.merge(home, extra)] == ["bumped", "x1", "h2"]


def test_a_null_surfaced_at_falls_back_to_created_at():
    from services.api import _approval_cross_tenant as xt

    home = [{"approval_id": "h1", "created_at": "2026-11-07T10:00:00+00:00",
             "surfaced_at": None}]
    extra = [{"approval_id": "x1", "created_at": "2026-11-03T08:00:00+00:00",
              "surfaced_at": "2026-11-08T08:00:00+00:00"},
             {"approval_id": "x2", "created_at": "2026-11-02T08:00:00+00:00"}]
    assert [r["approval_id"] for r in xt.merge(home, extra)] == ["x1", "h1", "x2"]
