"""EinvoicePortal — E-invoice portal API client.

Browser used only for login (captcha). All search/resubmit operations use
the HTTP API directly (no browser required after login).

Ported from:
  frtai-af/src/frtai_af/workflows/tax_reconciliation/einvoice/portal.py
"""
from __future__ import annotations

import json
import logging
from urllib.parse import quote

import httpx

from services.api.config import (
    get_einvoice_portal_origin,
    get_einvoice_portal_origin_for_tenant,
)

logger = logging.getLogger("domain.tax_reconciliation.einvoice.portal")

PORTAL_ORIGIN = get_einvoice_portal_origin()
LOGIN_URL = f"{PORTAL_ORIGIN}/#!/login"
API_BASE = f"{PORTAL_ORIGIN}/api"

# Invoice type codes for E-invoice portal API (per spec BR-01)
INVOICE_TYPE_CODES = {
    "MTT": "01/MTT",
    "HOAN_THUE": "01/KHT",
    "GTGT": "01GTKT",
}

STATUS_APPROVED = 3
STATUS_RECEIVED_INVALID = 13


class EinvoicePortal:
    """E-invoice portal client. API-based search; browser only for login.

    Flow:
    1. login() opens browser page, user types credentials + captcha
    2. JWT token extracted from request headers once user is logged in
    3. All search/resubmit operations use HTTP API (no browser)
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 30.0,
        tenant_id: str | None = None,
    ) -> None:
        # An explicit base_url wins; else resolve per-tenant (tenant_config
        # integration.einvoice_portal_url) → env default, then append /api.
        if base_url is None:
            if tenant_id:
                base_url = f"{get_einvoice_portal_origin_for_tenant(tenant_id)}/api"
            else:
                base_url = API_BASE
        self.base_url = base_url
        self.timeout = timeout
        self._token: str | None = None
        self._client: httpx.AsyncClient | None = None

    @property
    def token(self) -> str | None:
        return self._token

    async def login(self, page: object, timeout_ms: int = 120_000) -> str:
        """Open login page, wait for user login, extract JWT token.

        Args:
            page: Playwright Page object.
            timeout_ms: Milliseconds to wait for user to complete login.

        Returns:
            Captured JWT token string.
        """
        await page.goto(LOGIN_URL, wait_until="networkidle")
        logger.info("Waiting for user to login on einvoice portal...")

        token_holder: dict[str, str] = {}

        def capture_token(request: object) -> None:
            auth = request.headers.get("authorization", "")
            if auth.startswith("Bearer ") and len(auth) > 50:
                token_holder["token"] = auth.replace("Bearer ", "")

        page.on("request", capture_token)

        await page.wait_for_url(lambda url: "#!/login" not in url, timeout=timeout_ms)
        await page.wait_for_timeout(2000)

        # Trigger an API call to capture token
        try:
            await page.locator("text=Invoice search").click()
            await page.wait_for_timeout(2000)
        except Exception:  # pragma: no cover
            pass  # Not fatal — token may already be captured

        self._token = token_holder.get("token", "")
        if self._token:
            logger.info("User logged in, token captured successfully")
            self._init_client()
        else:
            logger.error("Could not capture token after login")

        return self._token or ""

    def set_token(self, token: str) -> None:
        """Set token directly (e.g. from saved session)."""
        self._token = token
        self._init_client()

    def _init_client(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Referer": f"{PORTAL_ORIGIN}/",
            },
            timeout=httpx.Timeout(
                connect=10.0,
                read=30.0,
                write=15.0,
                pool=5.0,
            ),
        )

    async def search(
        self,
        invoice_type: str,
        start_date: str,
        end_date: str,
        *,
        invoice_number: str | None = None,
        mau_so: str | None = None,
        invoice_symbol_suffix: str | None = None,
        **_kwargs: object,
    ) -> list[dict]:
        """Search invoices via API.

        Args:
            invoice_type: Classifier output (MTT/HOAN_THUE/GTGT) or raw API code.
            start_date: dd/MM/yyyy
            end_date: dd/MM/yyyy
            invoice_number: Sequence (zero-padded to 8 digits).
            mau_so: Form number (default "1").
            invoice_symbol_suffix: Serial (6 chars).

        Returns:
            List of invoice dicts from the portal API.
        """
        if not self._client:
            raise RuntimeError("Not logged in. Call login() or set_token() first.")

        type_code = INVOICE_TYPE_CODES.get(invoice_type, invoice_type)

        filter_obj: dict = {
            "fd": _to_api_date(start_date),
            "td": _to_api_date(end_date),
            "type": type_code,
        }
        if mau_so:
            filter_obj["form"] = mau_so
        if invoice_number:
            filter_obj["seq"] = str(invoice_number).zfill(8)
        if invoice_symbol_suffix:
            filter_obj["serial"] = invoice_symbol_suffix

        return await self._api_search(filter_obj)

    async def search_invalid(
        self,
        invoice_type: str,
        start_date: str,
        end_date: str,
    ) -> list[dict]:
        """Search invalid invoices (approved but rejected by tax authority).

        Args:
            invoice_type: MTT/HOAN_THUE/GTGT or raw API code.
            start_date: dd/MM/yyyy
            end_date: dd/MM/yyyy

        Returns:
            List of invalid invoice dicts.
        """
        if not self._client:
            raise RuntimeError("Not logged in. Call login() or set_token() first.")

        type_code = INVOICE_TYPE_CODES.get(invoice_type, invoice_type)

        filter_obj = {
            "fd": _to_api_date(start_date),
            "td": _to_api_date(end_date),
            "type": type_code,
            "form": "1",
            "status": STATUS_APPROVED,
            "status_received": STATUS_RECEIVED_INVALID,
        }

        return await self._api_search(filter_obj, count=1000)

    async def _api_search(self, filter_obj: dict, count: int = 10) -> list[dict]:
        """Execute search API call with retries."""
        filter_json = json.dumps(filter_obj)
        url = f"/sea?start=0&count={count}&filter={quote(filter_json)}"

        try:
            resp = await self._client.get(url)
        except httpx.TransportError as exc:
            raise RuntimeError(f"Portal API transport error: {exc}") from exc

        if resp.status_code == 401:
            raise PermissionError("Portal API: 401 Unauthorized; token may have expired")
        if resp.status_code != 200:
            raise RuntimeError(f"Portal API {resp.status_code}: {resp.text[:200]}")

        try:
            data = resp.json()
        except Exception as exc:
            raise RuntimeError(f"Portal API: failed to parse JSON: {exc}") from exc

        if isinstance(data, list):
            logger.info("Found %d invoices", len(data))
            return data
        if isinstance(data, dict) and "data" in data:
            results = data["data"]
            logger.info("Found %d invoices", len(results))
            return results

        logger.info("Portal API: no results")
        return []

    async def close(self) -> None:
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None


def _to_api_date(d: str) -> str:
    """Convert dd/MM/yyyy to yyyy-MM-dd HH:mm:ss for the portal API."""
    parts = d.split("/")
    if len(parts) == 3:
        return f"{parts[2]}-{parts[1]}-{parts[0]} 00:00:00"
    return d
