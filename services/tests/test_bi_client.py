"""Tests for BiClient."""
import pytest

try:
    import playwright  # noqa: F401
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

from services.domain.tax_reconciliation.bi_client import BiClient

FAKE_SESSION = {
    "cookies": [
        {"name": "ASP.NET_SessionId", "value": "sess123"},
        {"name": "idsrv.session", "value": "idsrv456"},
    ]
}


def test_bi_client_init():
    client = BiClient(FAKE_SESSION)
    assert client._cookies == FAKE_SESSION["cookies"]


def test_bi_client_missing_cookies():
    with pytest.raises(ValueError, match="missing cookies"):
        BiClient({"cookies": []})


@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_PLAYWRIGHT, reason="Playwright not installed")
async def test_export_csv_interface():
    """Verify BiClient has the expected interface."""
    client = BiClient(FAKE_SESSION)
    assert hasattr(client, "export_csv")
    assert hasattr(client, "close")


@pytest.mark.asyncio
async def test_export_csv_no_playwright(monkeypatch):
    """If playwright is missing, raise RuntimeError."""
    import builtins
    real_import = builtins.__import__

    def mock_import(name, *args, **kwargs):
        if name == "playwright.async_api":
            raise ImportError("no playwright")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", mock_import)
    client = BiClient(FAKE_SESSION)
    with pytest.raises(RuntimeError, match="Playwright not installed"):
        await client.export_csv("16/05/2026", "16/05/2026")
