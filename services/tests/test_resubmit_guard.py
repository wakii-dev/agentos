"""P1.3 — ResubmitAction must refuse live execution without approval."""
from __future__ import annotations

import asyncio

import pytest

from services.domain.tax_reconciliation.einvoice.resubmit_action import (
    ResubmitAction, ApprovalRequired,
)


class FakePortal:
    async def search_invalid(self, **kw):
        return [{"id": 1}, {"id": 2}]


def test_dry_run_no_approval_ok():
    action = ResubmitAction(portal=FakePortal(), dry_run=True)
    res = asyncio.get_event_loop().run_until_complete(
        action.execute(invoice_type="MTT", start_date="01/05/2026", end_date="07/05/2026"),
    )
    assert res.success


def test_live_without_approval_raises():
    action = ResubmitAction(portal=FakePortal(), dry_run=False)
    with pytest.raises(ApprovalRequired):
        asyncio.get_event_loop().run_until_complete(
            action.execute(invoice_type="MTT", start_date="01/05/2026", end_date="07/05/2026"),
        )


def test_live_with_approval_ok():
    action = ResubmitAction(portal=FakePortal(), dry_run=False)
    res = asyncio.get_event_loop().run_until_complete(
        action.execute(invoice_type="MTT", start_date="01/05/2026", end_date="07/05/2026",
                       approval_granted=True, approval_id="appr_x"),
    )
    assert res.success
    assert res.metadata["approval_id"] == "appr_x"
