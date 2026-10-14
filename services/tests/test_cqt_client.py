"""Tests for CqtClient."""
import pytest
import httpx
from unittest.mock import AsyncMock, patch

from services.domain.tax_reconciliation.cqt_client import CqtClient

FAKE_SESSION = {
    "cookies": [
        {"name": "jwt", "value": "test-jwt-token-123"},
        {"name": "JSESSIONID", "value": "abc123"},
    ]
}
FAKE_EXCEL = b"PK\x03\x04fake-excel-content-bytes"


@pytest.fixture
def client():
    return CqtClient(FAKE_SESSION)


@pytest.mark.asyncio
async def test_export_hddt_returns_bytes(client):
    resp = httpx.Response(200, content=FAKE_EXCEL)
    with patch.object(client._client, "get", new=AsyncMock(return_value=resp)):
        data = await client.export_hddt("16/05/2026", "16/05/2026")
    assert data == FAKE_EXCEL


@pytest.mark.asyncio
async def test_export_mtt_returns_bytes(client):
    resp = httpx.Response(200, content=FAKE_EXCEL)
    with patch.object(client._client, "get", new=AsyncMock(return_value=resp)):
        data = await client.export_mtt("16/05/2026", "16/05/2026")
    assert data == FAKE_EXCEL


@pytest.mark.asyncio
async def test_auth_headers(client):
    resp = httpx.Response(200, content=FAKE_EXCEL)
    mock_get = AsyncMock(return_value=resp)
    with patch.object(client._client, "get", new=mock_get):
        await client.export_hddt("16/05/2026", "16/05/2026")
    _, kwargs = mock_get.call_args
    assert "Action" in kwargs["headers"]
    assert client._client.headers["Authorization"] == "Bearer test-jwt-token-123"


@pytest.mark.asyncio
async def test_error_401(client):
    resp = httpx.Response(401, content=b"")
    with patch.object(client._client, "get", new=AsyncMock(return_value=resp)):
        with pytest.raises(RuntimeError, match="HTTP 401"):
            await client.export_hddt("16/05/2026", "16/05/2026")


@pytest.mark.asyncio
async def test_error_500(client):
    resp = httpx.Response(500, content=b"")
    with patch.object(client._client, "get", new=AsyncMock(return_value=resp)):
        with pytest.raises(RuntimeError, match="HTTP 500"):
            await client.export_mtt("16/05/2026", "16/05/2026")


@pytest.mark.asyncio
async def test_empty_response(client):
    resp = httpx.Response(200, content=b"")
    with patch.object(client._client, "get", new=AsyncMock(return_value=resp)):
        with pytest.raises(RuntimeError, match="empty"):
            await client.export_hddt("16/05/2026", "16/05/2026")


@pytest.mark.asyncio
async def test_timeout(client):
    with patch.object(client._client, "get", new=AsyncMock(side_effect=httpx.ReadTimeout("timeout"))):
        with pytest.raises(httpx.ReadTimeout):
            await client.export_hddt("16/05/2026", "16/05/2026")


def test_missing_jwt():
    with pytest.raises(ValueError, match="missing JWT"):
        CqtClient({"cookies": [{"name": "other", "value": "x"}]})
