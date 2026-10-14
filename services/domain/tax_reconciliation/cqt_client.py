"""CQT Portal API client — direct HTTP export (no browser needed)."""
from __future__ import annotations

import logging
from urllib.parse import quote

import httpx

from services.api.config import get_cqt_base_url, get_cqt_base_url_for_tenant

logger = logging.getLogger("domain.tax_reconciliation.cqt_client")

BASE_URL = get_cqt_base_url()
HDDT_PATH = "/api/query/invoices/export-excel"
MTT_PATH = "/api/sco-query/invoices/export-excel"


class CqtClient:
    """CQT e-invoice portal client for Excel export."""

    def __init__(self, session_state: dict, tenant_id: str | None = None) -> None:
        cookies = {c["name"]: c["value"] for c in session_state.get("cookies", [])}
        self._jwt = cookies.get("jwt") or session_state.get("jwt", "")
        if not self._jwt:
            raise ValueError("CQT session missing JWT token")
        # Per-tenant CQT URL (tenant_config integration.cqt_url) → env default.
        base_url = get_cqt_base_url_for_tenant(tenant_id) if tenant_id else BASE_URL
        self._client = httpx.AsyncClient(
            base_url=base_url,
            cookies=cookies,
            headers={
                "Authorization": f"Bearer {self._jwt}",
                "End-Point": "/tra-cuu/tra-cuu-hoa-don",
                "Referer": f"{base_url}/tra-cuu/tra-cuu-hoa-don",
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "vi",
            },
            timeout=httpx.Timeout(connect=10.0, read=180.0, write=15.0, pool=5.0),
        )

    @property
    def jwt(self) -> str:
        return self._jwt

    async def export_hddt(self, from_date: str, to_date: str) -> bytes:
        """Export HDDT Excel. Dates: dd/MM/yyyy."""
        action = quote("Xuất hóa đơn (hóa đơn bán ra)")
        return await self._export(HDDT_PATH, from_date, to_date, action)

    async def export_mtt(self, from_date: str, to_date: str) -> bytes:
        """Export MTT Excel. Dates: dd/MM/yyyy."""
        action = quote("Xuất hóa đơn (hóa đơn máy tính tiền bán ra)")
        return await self._export(MTT_PATH, from_date, to_date, action)

    async def _export(self, path: str, from_date: str, to_date: str, action: str) -> bytes:
        search = f"tdlap=ge={from_date}T00:00:00;tdlap=le={to_date}T23:59:59"
        url = f"{path}?sort=tdlap:desc&search={search}"
        resp = await self._client.get(url, headers={"Action": action})
        if resp.status_code != 200:
            raise RuntimeError(f"CQT export failed: HTTP {resp.status_code} — {resp.text[:200]}")
        if not resp.content:
            raise RuntimeError("CQT export returned empty response")
        # Detect HTML error pages (not Excel)
        if resp.content[:5] == b"<html" or resp.content[:14] == b"<!DOCTYPE html":
            raise RuntimeError(f"CQT export returned HTML error: {resp.text[:200]}")
        return resp.content

    async def close(self) -> None:
        await self._client.aclose()
