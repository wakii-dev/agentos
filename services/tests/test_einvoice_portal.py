from __future__ import annotations

import pytest

from services.domain.tax_reconciliation.einvoice.portal import (
    STATUS_APPROVED,
    STATUS_RECEIVED_INVALID,
    EinvoicePortal,
)


@pytest.mark.asyncio
async def test_search_invalid_uses_real_einvoice_status_fields():
    portal = EinvoicePortal()
    portal._client = object()
    captured = {}

    async def fake_api_search(filter_obj, count=10):
        captured["filter"] = filter_obj
        captured["count"] = count
        return []

    portal._api_search = fake_api_search

    await portal.search_invalid("MTT", "16/05/2026", "17/05/2026")

    assert captured["count"] == 1000
    assert captured["filter"]["status"] == STATUS_APPROVED
    assert captured["filter"]["status_received"] == STATUS_RECEIVED_INVALID
    assert "taxStatus" not in captured["filter"]


@pytest.mark.asyncio
async def test_api_search_raises_for_portal_errors():
    class Response:
        status_code = 500
        text = "column does not exist"

    class Client:
        async def get(self, _url):
            return Response()

    portal = EinvoicePortal()
    portal._client = Client()

    with pytest.raises(RuntimeError, match="Portal API 500"):
        await portal._api_search({"type": "01/MTT"})
