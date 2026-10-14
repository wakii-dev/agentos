"""Generic DECLARATIVE REST connector — "thêm nguồn = thêm cấu hình" (T-16, R-19).

One adapter serves every REST/JSON source: endpoint, pagination, the
``updated_since`` parameter, the field mapping and the auth shape all come from the
validated config (:mod:`.config_schema`). Adding QMS — or the next system like it —
writes a config row, not a module (ADR-0055 §1, alternative A2c rejected).

Reuse, not reinvention (the repo already had all of this):

* **transport** — ``tools.http_gateway.fetch``: SSRF guard with IP PINNING (resolve
  once, connect to that IP, keep ``Host`` + TLS SNI ⇒ no DNS-rebinding window), a
  hard streamed byte cap, redirects refused.
* **internal endpoints** — a QMS behind Kong does not resolve publicly, so a host
  the OPERATOR allowlisted (``AGENTOPS_KB_CONNECTOR_TRUSTED_HOSTS``) may use plain
  http and a private address (``policy.trusted_hosts`` →
  ``api_fetch.ssrf_check_internal_url``). Loopback / link-local (cloud metadata) /
  reserved / multicast stay blocked for every host. Empty allowlist by default.
* **credentials** — the shared Fernet vault via :mod:`.credentials`; the config
  carries a vault KEY, never a secret, and the secret is injected per request.
* **retry** — bounded exponential backoff with the repo's ``jittered_delay``
  (code-health §4.1: backoff + jitter, never a fixed sleep). Only transient classes
  retry: transport faults, 429 and 5xx. A 4xx, an SSRF refusal or an oversize body
  is deterministic — retrying it burns the activity budget for nothing.
* **metrics** — ``knowledge.metrics.measure_connector(kind, op)`` wraps EVERY
  outbound call (latency histogram + error counter), per ADR-0055 §1.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlsplit

from .base import ConnectorError, SourceRecord
from ..sync_runner import MAX_LISTED_RECORDS as _MAX_LISTED_RECORDS

logger = logging.getLogger("agentops.kb.connector.rest")

#: Hard ceiling on records materialised from ONE sync run. Imported from the sync
#: runner so the cap and the "was this listing truncated?" test that drives
#: deletion-propagation read the SAME number (``sync_runner.detect_vanished``).
MAX_RECORDS = _MAX_LISTED_RECORDS

#: HTTP statuses worth another attempt (the far side is busy / briefly broken).
RETRY_STATUS = (429, 500, 502, 503, 504)

#: ``ConnectorError.reason`` values that must NEVER be retried — they are properties
#: of the request, not of the moment.
TERMINAL_REASONS = ("config", "auth", "payload", "ssrf", "oversize", "redirect")


def dig(obj: Any, path: str) -> Any:
    """Walk a dot-path into nested dicts/lists; empty path → ``obj`` itself.

    Shares the dotted-path convention with ``activities.api_fetch`` and additionally
    accepts numeric segments for list indexing (``items.0.id``), which mapping a
    real payload occasionally needs.
    """
    cur = obj
    for part in (p for p in (path or "").split(".") if p):
        if isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            index = int(part)
            if index >= len(cur):
                return None
            cur = cur[index]
        else:
            return None
    return cur


def _as_text(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = str(value).strip()
    return text or None


def as_datetime(value: Any) -> datetime | None:
    """Parse a mapped timestamp: ISO 8601 (``Z`` tolerated), epoch seconds or ms."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if isinstance(value, (int, float)) or str(value).strip().isdigit():
        raw = float(value)
        # >1e11 cannot be seconds (year 5138) ⇒ milliseconds.
        seconds = raw / 1000.0 if raw > 1e11 else raw
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def format_since(value: str, fmt: str) -> str:
    """Render the watermark for the wire (it is always STORED as ISO 8601)."""
    moment = as_datetime(value)
    if moment is None:
        return value
    if fmt == "date":
        return moment.date().isoformat()
    if fmt == "epoch_s":
        return str(int(moment.timestamp()))
    if fmt == "epoch_ms":
        return str(int(moment.timestamp() * 1000))
    return moment.isoformat()


def _is_deleted(raw: Any, true_value: Any) -> bool:
    if raw is None:
        return False
    if true_value is not None:
        return str(raw).strip().lower() == str(true_value).strip().lower()
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in ("true", "1", "yes", "y", "deleted", "inactive")


class RestConnector:
    """Declarative REST adapter (see :class:`~.base.Connector`)."""

    kind = "rest"

    def __init__(
        self, config: dict[str, Any], *, tenant_id: str, source_id: int,
        vault: Any = None, trusted_hosts: frozenset[str] | None = None,
        timeout_s: int = 30, retry_attempts: int = 3, max_pages: int = 50,
        list_max_bytes: int = 8 * 1024 * 1024, doc_max_bytes: int = 25 * 1024 * 1024,
    ) -> None:
        self.config = config
        self.tenant_id = tenant_id
        self.source_id = int(source_id)
        self._vault = vault
        self._trusted = frozenset(trusted_hosts or ())
        self._timeout_s = max(1, int(timeout_s))
        self._attempts = max(1, int(retry_attempts))
        self._max_pages = max(1, int(max_pages))
        self._list_cap = int(list_max_bytes)
        self._doc_cap = int(doc_max_bytes)
        self._auth_header: dict[str, str] | None = None
        self._auth_basic: Any = None
        self._next_cursor: str | None = None
        self._base_host = (urlsplit(str(config.get("base_url") or "")).hostname or "").lower()

    @property
    def pagination_kind(self) -> str:
        return str((self.config.get("pagination") or {}).get("kind") or "")

    # ── url + auth ───────────────────────────────────────────────────────────

    def _url(self, path_or_url: str) -> str:
        """Absolute URL for a configured path or a record's ``download_url``.

        An absolute URL is accepted ONLY while it stays on the source's own host: a
        mapped field is SOURCE-controlled data, so following it to an arbitrary host
        would let a compromised source steer the fetch anywhere (an SSRF behind a
        legitimate-looking config). Same-origin keeps the operator's trusted-host
        decision meaningful.
        """
        target = (path_or_url or "").strip()
        if not target:
            raise ConnectorError("Thiếu đường dẫn khi gọi nguồn.", reason="config")
        absolute = urljoin(str(self.config.get("base_url") or ""), target)
        host = (urlsplit(absolute).hostname or "").lower()
        if host != self._base_host:
            raise ConnectorError(
                f"Địa chỉ {host!r} khác host của base_url ({self._base_host!r}) — từ chối.",
                reason="ssrf")
        return absolute

    async def _auth(self) -> tuple[dict[str, str], Any]:
        """``(headers, httpx_auth)`` for the configured auth kind, resolved once.

        The secret is read from the vault HERE and injected into the request; it is
        never stored in the config, logged, or returned by any endpoint.
        """
        if self._auth_header is not None:
            return self._auth_header, self._auth_basic
        auth = dict(self.config.get("auth") or {})
        kind = str(auth.get("kind") or "none")
        if kind == "none":
            self._auth_header, self._auth_basic = {}, None
            return {}, None
        if self._vault is None:
            raise ConnectorError(
                "Không có vault để đọc thông tin xác thực của nguồn.", reason="auth")
        from .credentials import load_source_secret

        # The vault is psycopg/SQLite-backed (blocking) — keep it off the event loop.
        secret = await asyncio.to_thread(
            load_source_secret, self._vault, str(auth.get("credential_ref") or ""),
            tenant_id=self.tenant_id)
        if kind == "bearer":
            self._auth_header, self._auth_basic = {"Authorization": f"Bearer {secret}"}, None
        elif kind == "api_key_header":
            header = str(auth.get("header_name") or "").strip()
            if not header:
                raise ConnectorError("Thiếu header_name cho api_key_header.", reason="config")
            self._auth_header, self._auth_basic = {header: secret}, None
        elif kind == "basic":
            import httpx

            self._auth_header = {}
            self._auth_basic = httpx.BasicAuth(str(auth.get("username") or ""), secret)
        else:  # pragma: no cover - the schema enum keeps this unreachable
            raise ConnectorError(f"auth.kind không hỗ trợ: {kind!r}", reason="config")
        return self._auth_header, self._auth_basic

    # ── transport ────────────────────────────────────────────────────────────

    async def _request(
        self, method: str, url: str, *, cap: int, op: str,
        params: dict[str, Any] | None = None, json_body: Any = None,
    ) -> bytes:
        """One SSRF-pinned, byte-bounded, metered call with jittered retry."""
        import httpx

        from services.runtime.activities.api_fetch import ApiFetchError
        from services.runtime.knowledge import metrics as _m
        from services.runtime.store_boot import jittered_delay
        from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch

        headers, basic = await self._auth()
        headers = {**headers, "Accept": "application/json, */*"}
        policy = HttpFetchPolicy(redirect="reject", trusted_hosts=self._trusted)
        delay, last = 1.0, None
        for attempt in range(1, self._attempts + 1):
            try:
                with _m.measure_connector(self.kind, op):
                    async with httpx.AsyncClient(
                        timeout=self._timeout_s, follow_redirects=False,
                    ) as client:
                        result = await fetch(
                            client, method, url, cap=cap, policy=policy,
                            headers=headers, params=params, json_body=json_body,
                            auth=basic)
                    self._raise_for_status(result.status_code)
                return result.body
            except ApiFetchError as exc:
                reason = getattr(exc, "reason", "error")
                if reason in TERMINAL_REASONS:
                    raise ConnectorError(str(exc), reason=reason) from exc
                last = exc  # transport fault → transient
            except ConnectorError as exc:
                if exc.reason != "transient":
                    raise
                last = exc
            if attempt < self._attempts:
                wait = jittered_delay(delay)
                logger.warning("kb connector %s retry %s/%s in %.1fs: %s",
                               op, attempt, self._attempts, wait, last)
                await asyncio.sleep(wait)
                delay = min(delay * 2, 30.0)
        raise ConnectorError(
            f"Gọi nguồn thất bại sau {self._attempts} lần thử: {last}", reason="http")

    @staticmethod
    def _raise_for_status(status: int) -> None:
        if status in RETRY_STATUS:
            raise ConnectorError(f"Nguồn trả {status}.", reason="transient")
        if status >= 400:
            raise ConnectorError(
                f"Nguồn trả {status} — kiểm tra endpoint và quyền truy cập của nguồn.",
                reason="http")

    @staticmethod
    def _decode(body: bytes) -> Any:
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ConnectorError(
                f"Response của nguồn không phải JSON hợp lệ: {exc}",
                reason="payload") from exc

    # ── listing ──────────────────────────────────────────────────────────────

    def _page_params(self, page: int, cursor: str | None) -> dict[str, Any]:
        cfg = dict(self.config.get("pagination") or {})
        kind = str(cfg.get("kind") or "")
        size = int(cfg.get("page_size") or 100)
        if kind == "page":
            out: dict[str, Any] = {str(cfg["page_param"]): page}
            if cfg.get("size_param"):
                out[str(cfg["size_param"])] = size
            return out
        if kind == "offset":
            start = int(cfg.get("start_page") or 0)
            out = {str(cfg["offset_param"]): max(0, page - start) * size}
            if cfg.get("limit_param"):
                out[str(cfg["limit_param"])] = size
            return out
        if kind == "cursor" and cursor:
            return {str(cfg.get("cursor_param") or "cursor"): cursor}
        return {}

    def _map_record(self, item: Any) -> SourceRecord:
        mapping = dict(self.config.get("mapping") or {})
        if not isinstance(item, dict):
            raise ConnectorError(
                f"Mỗi bản ghi phải là đối tượng JSON, nhận {type(item).__name__}.",
                reason="payload")

        def field(name: str) -> Any:
            path = mapping.get(name)
            return dig(item, str(path)) if path else None

        return SourceRecord(
            external_id=str(_as_text(field("external_id")) or ""),
            title=_as_text(field("title")) or "",
            external_version=_as_text(field("external_version")),
            updated_at=as_datetime(field("updated_at")),
            deleted=_is_deleted(field("deleted"), mapping.get("deleted_true_value")),
            content=_as_text(field("content")),
            download_url=_as_text(field("download_url")),
            content_type=_as_text(field("content_type")),
            filename=_as_text(field("filename")),
            doc_code=_as_text(field("doc_code")),
            effective_from=_as_text(field("effective_from")),
            effective_to=_as_text(field("effective_to")),
        )

    def _list_params(self, since: str | None) -> dict[str, Any]:
        """Static list params + the ``updated_since`` watermark when it applies.

        With ``pagination.kind == "cursor"`` the stored watermark IS the cursor, so
        it must NOT also be sent as ``updated_since`` (that would ship an opaque
        token in a date parameter). The two watermark meanings never mix.
        """
        cfg = dict(self.config.get("list") or {})
        params = {str(k): v for k, v in (cfg.get("params") or {}).items()}
        since_cfg = dict(self.config.get("updated_since") or {})
        if since and since_cfg.get("param") and self.pagination_kind != "cursor":
            params[str(since_cfg["param"])] = format_since(
                since, str(since_cfg.get("format") or "iso8601"))
        return params

    async def list_changes(self, since: str | None) -> list[SourceRecord]:
        """Page through the listing endpoint and map every record (T-16).

        Stops on: an empty page, a short page (``page``/``offset`` kinds), an absent
        next cursor, :data:`MAX_RECORDS`, or the configured page ceiling — a source
        with broken pagination must terminate, not spin.
        """
        cfg = dict(self.config.get("list") or {})
        method = str(cfg.get("method") or "GET").upper()
        url = self._url(str(cfg.get("path") or ""))
        page_cfg = dict(self.config.get("pagination") or {})
        kind = self.pagination_kind
        size = int(page_cfg.get("page_size") or 100)
        base_params = self._list_params(since)

        records: list[SourceRecord] = []
        newest: datetime | None = None
        cursor: str | None = since if kind == "cursor" else None
        last_cursor: str | None = None
        page = int(page_cfg.get("start_page") or (1 if kind == "page" else 0))
        self._next_cursor = None
        for _ in range(self._max_pages):
            params = {**base_params, **self._page_params(page, cursor)}
            body = await self._request(
                method, url, cap=self._list_cap, op="list",
                params=params if method == "GET" else None,
                json_body=params if method == "POST" else None)
            payload = self._decode(body)
            items = (dig(payload, str(cfg["items_path"]))
                     if cfg.get("items_path") else payload)
            if items is None:
                raise ConnectorError(
                    f"Không tìm thấy danh sách bản ghi tại items_path="
                    f"{cfg.get('items_path') or '(gốc)'!r} trong response của nguồn.",
                    reason="payload")
            if not isinstance(items, list):
                raise ConnectorError(
                    "items_path phải trỏ tới một mảng JSON.", reason="payload")
            capped = False
            for item in items:
                records.append(self._map_record(item))
                updated = records[-1].updated_at
                if updated and (newest is None or updated > newest):
                    newest = updated
                if len(records) >= MAX_RECORDS:
                    logger.warning("kb connector list capped at %s records", MAX_RECORDS)
                    capped = True
                    break
            if capped or not items:
                break
            if kind == "cursor":
                cursor = _as_text(dig(payload, str(page_cfg.get("next_path") or "")))
                if not cursor:
                    break
                last_cursor = cursor
            elif kind in ("page", "offset"):
                if len(items) < size:
                    break
                page += 1
            else:
                break  # no pagination configured ⇒ single page
        # Watermark for the next run. ``None`` keeps the previous one, which re-lists
        # the same window next time — safe, because the content hash then classifies
        # every unchanged record as ``unchanged`` (no re-embed).
        self._next_cursor = (last_cursor if kind == "cursor"
                             else (newest.isoformat() if newest else None))
        return records

    def next_cursor(self) -> str | None:
        return self._next_cursor

    # ── fetch ────────────────────────────────────────────────────────────────

    async def fetch(self, record: SourceRecord) -> bytes:
        """Bytes for one record: inline ``content`` encoded, or ``download_url``."""
        if record.content is not None:
            return record.content.encode("utf-8")
        return await self._request(
            "GET", self._url(str(record.download_url or "")),
            cap=self._doc_cap, op="fetch")


__all__ = ["MAX_RECORDS", "RETRY_STATUS", "TERMINAL_REASONS", "RestConnector",
           "as_datetime", "dig", "format_since"]
