"""BI Report client — Playwright-based CSV export from bi.fptshop.com.vn."""
from __future__ import annotations

import logging

from services.api.config import (
    get_bi_base_url,
    get_bi_export_timeout_ms,
    get_bi_report_path,
    get_bi_url_for_tenant,
)

logger = logging.getLogger("domain.tax_reconciliation.bi_client")

BI_BASE = get_bi_base_url()
FAF_PAGE = get_bi_report_path()
BI_EXPORT_TIMEOUT_MS = get_bi_export_timeout_ms()


class BiClient:
    """BI report client. Uses Playwright to export CSV via ASP.NET postback."""

    def __init__(self, session_state: dict, tenant_id: str | None = None) -> None:
        self._cookies = session_state.get("cookies", [])
        if not self._cookies:
            raise ValueError("BI session missing cookies")
        self._browser = None
        self._context = None
        self._pooled = False
        # Per-tenant BI base URL (tenant_config integration.bi_url) → env default.
        self._bi_base = get_bi_url_for_tenant(tenant_id) if tenant_id else BI_BASE

    async def export_csv(self, from_date: str, to_date: str) -> bytes:
        """Export CSV from BI FAF001 page. Dates: dd/MM/yyyy."""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise RuntimeError("Playwright not installed. Run: pip install playwright && playwright install chromium")

        pw = await async_playwright().start()
        try:
            # TD-0114b: acquire through the ONE shared pool door (like browser_session,
            # browser_worker, routes_recording_library, session_outcome) instead of an
            # in-process chromium.launch(). Pooling ON → Chromium runs OFF this pod (no
            # ~1.3GB in-process browser that can OOM a small worker); pooling OFF or a pool
            # connect hiccup → acquire_browser's fail-safe in-process fallback.
            from services.runtime.browser_pool_client import acquire_browser
            self._browser, self._pooled = await acquire_browser(pw)
            # Package 4A: the ONE shared TLS policy — this creator used to build a
            # context with no policy at all, so it silently kept full validation on CI
            # where every other creator had the gated bypass. Routed through the policy
            # so there is a single decision point (and an AST inventory that proves it).
            from services.runtime.browser_context_opts import apply_tls_opts
            self._context = await self._browser.new_context(**apply_tls_opts())
            await self._context.add_cookies(self._cookies)
            page = await self._context.new_page()
            await page.goto(f"{self._bi_base}{FAF_PAGE}", wait_until="domcontentloaded", timeout=300000)
            await page.wait_for_timeout(3000)
            if "/Home.aspx" in page.url:
                raise RuntimeError(
                    "BI report is not accessible with the captured session; "
                    f"requested {FAF_PAGE}, landed on {page.url}. "
                    "Use an account with access to the report or set AGENTOPS_BI_REPORT_PATH."
                )

            # Wait for page to fully render (Telerik controls load async)
            await page.wait_for_selector(
                "#ctl00_MainContent_cbo_fromDate_dateInput",
                state="attached",
                timeout=BI_EXPORT_TIMEOUT_MS,
            )
            await page.wait_for_timeout(2000)  # Extra wait for Telerik init

            # Fill date range (triple-click to select, then fill — triggers proper Telerik events)
            from_input = page.locator("#ctl00_MainContent_cbo_fromDate_dateInput")
            to_input = page.locator("#ctl00_MainContent_cbo_toDate_dateInput")
            await from_input.click(click_count=3)
            await from_input.fill(from_date)
            await to_input.click(click_count=3)
            await to_input.fill(to_date)

            # View report first (loads data)
            await page.click("#ctl00_MainContent_btnView_input")
            await page.wait_for_load_state("networkidle", timeout=BI_EXPORT_TIMEOUT_MS)

            # Click export CSV and wait for download
            async with page.expect_download(timeout=BI_EXPORT_TIMEOUT_MS) as dl_info:
                await page.evaluate("__doPostBack('ctl00$MainContent$btnExportCSVDemo','')")
            download = await dl_info.value
            path = await download.path()
            if not path:
                raise RuntimeError("BI export: download failed")
            import pathlib
            import zipfile
            import io
            raw_data = pathlib.Path(path).read_bytes()
            if not raw_data:
                raise RuntimeError("BI export: empty file")
            # BI exports as ZIP containing CSV
            if raw_data[:4] == b'PK\x03\x04':
                with zipfile.ZipFile(io.BytesIO(raw_data)) as zf:
                    csv_name = zf.namelist()[0]
                    return zf.read(csv_name)
            return raw_data
        finally:
            if self._browser:
                await self._browser.close()
            await pw.stop()

    async def close(self) -> None:
        pass
