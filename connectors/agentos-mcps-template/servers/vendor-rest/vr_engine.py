"""One vendor's call engine: profile data in, a vendor request out, the vendor answer back.

Generic over every ``vendor_rest`` profile — the code never names a vendor. One
:class:`VendorEngine` per profile (per server_key) per process. A call:

1. takes this call's vendor token from the header the hub inserted (fail-closed);
2. a write needs the platform idempotency key (``params._meta["io.agentos/idempotency-key"]``,
   surfaced by ``server.py`` as :data:`IDEMPOTENCY_HEADER`); a key already answered for the
   same (tenant, account, tool) returns the first answer and makes NO vendor request;
3. builds the request from the profile mapping (``vr_mapping``), places the token
   (``vr_auth``), signs when the scheme says so;
4. sends it through ``agentos_mcp_sdk.upstream.Upstream`` (timeout, no redirect, retry +
   jitter for reads, metrics) on the :class:`vr_egress.GuardedTransport` (host allow-list
   on every request, egress proxy);
5. honours the vendor's rate limit: the adapter's own limits (``vr_limits``: buckets per
   profile and per tool class, per-recipient pacing, usage-header hints, quotas) run
   before any byte is sent; a 429 or a quota error code on a READ waits ``Retry-After``
   or the vendor usage hint, whichever is longer (else a jittered backoff), at most
   ``max_retries`` times and never longer than ``max_wait_s`` — then
   ``upstream_rate_limited``, never a hang;
6. maps vendor error codes (``errors``) onto the SDK error codes; the vendor's raw body
   never reaches a message or a log;
7. maps the answer (``returns``) and stamps ``provenance: external_untrusted`` on a tool
   that returns user-generated content.

Tokens: received per call, used once, never stored, logged or echoed. ``httpx2`` logs the
full request URL at INFO (a query-placed token would be in it), so its logger is held at
WARNING by this module.
"""
from __future__ import annotations

import asyncio
import email.utils
import json
import logging
import random
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

import httpx2
from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.upstream import Upstream
from prometheus_client import Counter
from vr_auth import AppCredentials, call_token, place, sign
from vr_egress import CURRENT_CALL, CallCapture, EgressRefused, GuardedTransport
from vr_limits import Limits, TokenBucket
from vr_mapping import ACCOUNT_PLACEHOLDER, MappingError, lookup, query_value, render, render_path
from vr_profile import PROVENANCE_FIELD, PROVENANCE_UNTRUSTED, Profile, ToolMap, uses_account
from vr_relay import relay_output, relay_request

#: Request header ``server.py`` fills from ``params._meta[IDEMPOTENCY_META_KEY]`` (and strips
#: from the inbound request first, so a client cannot forge it).
IDEMPOTENCY_META_KEY = "io.agentos/idempotency-key"
IDEMPOTENCY_HEADER = "x-agentos-idempotency-key"
TENANT_HEADER = "x-agentos-tenant"

DEFAULT_MAX_RETRIES = 2
DEFAULT_MAX_WAIT_S = 10.0
IDEMPOTENCY_TTL_S = 24 * 3600.0
IDEMPOTENCY_MAX_ENTRIES = 10_000
_BACKOFF_BASE_S, _BACKOFF_CAP_S = 0.5, 4.0

# The URL of every request is logged by httpx2 at INFO — keep it out of every log.
logging.getLogger("httpx2").setLevel(logging.WARNING)
logging.getLogger("httpcore2").setLevel(logging.WARNING)
logger = logging.getLogger("vendor_rest.engine")

RETRIES = Counter("agentos_mcp_external_adapter_retries_total",
                  "Vendor calls repeated after a rate limit", ["vendor", "tool"])
REPLAYS = Counter("agentos_mcp_external_adapter_idempotent_replays_total",
                  "Writes answered from the idempotency store (no vendor request)",
                  ["vendor", "tool"])
WRITE_UNKNOWN = Counter("agentos_mcp_external_adapter_write_outcome_unknown_total",
                        "Writes that may have reached the vendor without a clear answer",
                        ["vendor", "tool"])
VENDOR_LIMITED = Counter("agentos_mcp_external_adapter_vendor_rate_limited_total",
                         "Vendor answers that were a rate limit / quota signal (each attempt)",
                         ["vendor", "tool"])
VENDOR_ERRORS = Counter("agentos_mcp_external_adapter_vendor_errors_total",
                        "Vendor answers mapped to a tool error", ["vendor", "tool", "code"])

Sleep = Callable[[float], Awaitable[None]]


class IdempotencyStore:
    """In-memory TTL map of write answers (one replica per adapter Deployment).

    ``lock(key)`` serialises concurrent calls with the same key, so a duplicate that
    arrives while the first is in flight waits for it instead of sending twice."""

    def __init__(self, ttl_s: float = IDEMPOTENCY_TTL_S,
                 max_entries: int = IDEMPOTENCY_MAX_ENTRIES,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl, self._max, self._clock = ttl_s, max_entries, clock
        self._items: OrderedDict[tuple[str, ...], tuple[float, dict[str, Any]]] = OrderedDict()
        self._locks: dict[tuple[str, ...], asyncio.Lock] = {}

    def get(self, key: tuple[str, ...]) -> dict[str, Any] | None:
        hit = self._items.get(key)
        if hit is None:
            return None
        if hit[0] < self._clock():
            del self._items[key]
            return None
        return json.loads(json.dumps(hit[1]))

    def put(self, key: tuple[str, ...], value: dict[str, Any]) -> None:
        self._items[key] = (self._clock() + self._ttl, json.loads(json.dumps(value)))
        self._items.move_to_end(key)
        while len(self._items) > self._max:
            self._items.popitem(last=False)

    def lock(self, key: tuple[str, ...]) -> asyncio.Lock:
        return self._locks.setdefault(key, asyncio.Lock())

    def release(self, key: tuple[str, ...]) -> None:
        lock = self._locks.get(key)
        if lock is not None and not lock.locked():
            self._locks.pop(key, None)


_UNKNOWN_OUTCOME = "__outcome_unknown__"


class UnknownOutcome(ToolFailure):
    """A write whose request may have reached the vendor (timeout after connect, transport
    fault mid-request, vendor 5xx). Never retried; its idempotency key is burnt."""


def _outcome_unknown(failure: ToolFailure, resp: Any) -> bool:
    """True unless the vendor PROVABLY did not act: it answered < 500, or the connection
    was never established (nothing was sent)."""
    if resp is not None:
        return resp.status_code >= 500
    if isinstance(failure, EgressRefused):
        return False  # refused by the allow-list before any connection
    cause = failure.__cause__
    return not isinstance(cause, (httpx2.ConnectError, httpx2.ConnectTimeout))


def retry_after_s(value: str | None) -> float | None:
    """``Retry-After`` as seconds (delta-seconds or an HTTP date), ``None`` if absent/bad."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - time.time())


def _backoff(attempt: int) -> float:
    return random.uniform(0, min(_BACKOFF_CAP_S, _BACKOFF_BASE_S * (2 ** attempt)))  # noqa: S311


def _json_or_none(resp: Any) -> Any:
    try:
        return resp.json() if resp is not None and resp.content else None
    except ValueError:
        return None


class VendorEngine:
    def __init__(self, profile: Profile, *, base_url: str, allowed_hosts: frozenset[str],
                 inner_transport: Any, app: AppCredentials | None = None,
                 sleep: Sleep = asyncio.sleep, clock: Callable[[], float] = time.monotonic,
                 ) -> None:
        self.profile = profile
        self.server_key = profile.server_key
        # vendor_mcp: the URL is the vendor's MCP endpoint — origin for the client, its path
        # for every request (httpx would turn a path-only base into ".../mcp/")
        self._mcp_path = ""
        if profile.kind == "vendor_mcp":
            parts = urlsplit(base_url)
            base_url, self._mcp_path = f"{parts.scheme}://{parts.netloc}", parts.path or "/"
        self.upstream = Upstream(
            profile.server_key, base_url, timeout_s=profile.timeout_s,
            transport=GuardedTransport(profile.server_key, allowed_hosts, inner_transport))
        self._app = app
        self._sleep = sleep
        rl = profile.rate_limit
        self._max_retries = int(rl.get("max_retries", DEFAULT_MAX_RETRIES))
        self._max_wait = float(rl.get("max_wait_s", DEFAULT_MAX_WAIT_S))
        self._retry_header = str(rl.get("retry_after_header") or "Retry-After")
        self._quota_codes = {str(c) for c in rl.get("quota_error_codes") or []}
        self.limits = Limits(profile, max_wait_s=self._max_wait, sleep=sleep, clock=clock)
        self.idempotency = IdempotencyStore(clock=clock)

    async def aclose(self) -> None:
        await self.upstream.aclose()

    # ── one tool call ────────────────────────────────────────────────────────
    async def call(self, tool: str, args: dict[str, Any],
                   headers: dict[str, str]) -> dict[str, Any]:
        tm = self.profile.tools[tool]
        token = call_token(self.profile.auth, headers)
        account = self._account(headers)
        tenant = (headers.get(TENANT_HEADER) or "").strip()
        if tm.idempotency != "required":
            return await self._send(tm, args, token, account, tenant=tenant)
        idem = (headers.get(IDEMPOTENCY_HEADER) or "").strip()
        if not idem or len(idem) > 200:
            raise ToolFailure("invalid_arguments",
                              "Bước ghi ra hãng ngoài cần khoá idempotency của nền tảng.")
        key = (tenant, account or "", tool, idem)
        try:
            async with self.idempotency.lock(key):
                cached = self.idempotency.get(key)
                if cached is not None and cached.get(_UNKNOWN_OUTCOME):
                    raise ToolFailure("conflict", self._message(_UNKNOWN_OUTCOME, None))
                if cached is not None:
                    REPLAYS.labels(self.server_key, tool).inc()
                    return cached
                try:
                    out = await self._send(tm, args, token, account, tenant=tenant,
                                          idempotency_key=idem)
                except UnknownOutcome:
                    # the vendor may have acted: this key may never send again
                    self.idempotency.put(key, {_UNKNOWN_OUTCOME: True})
                    raise
                self.idempotency.put(key, out)
                return out
        finally:
            self.idempotency.release(key)

    def _account(self, headers: dict[str, str]) -> str | None:
        name = self.profile.auth.get("account_header")
        if not name:
            return None
        value = (headers.get(str(name).lower()) or "").strip()
        return value or None

    def _request_parts(self, tm: ToolMap, args: dict[str, Any], token: str,
                       account: str | None, idempotency_key: str | None,
                       ) -> tuple[str, dict[str, str], dict[str, str], Any, str | None]:
        placement = place(self.profile.auth, token)
        if self.profile.kind == "vendor_mcp":
            body, headers = relay_request(tm.name, args, idempotency_key=idempotency_key)
            return self._mcp_path, dict(placement.params), {**placement.headers, **headers}, body, \
                placement.bearer
        if account is None and uses_account(tm.path, tm.query, tm.body):
            raise ToolFailure("upstream_unauthorized",
                              "Chưa chọn tài khoản hãng (trang / OA / shop / tài khoản quảng "
                              "cáo) cho kỹ năng này — chủ sở hữu cần kết nối tài khoản.")
        try:
            path = render_path(tm.path, args=args, variables=self.profile.variables,
                               account_ref=account)
        except MappingError as exc:
            raise ToolFailure("invalid_arguments", str(exc)) from exc
        doc = {**args, ACCOUNT_PLACEHOLDER: account} if account else args
        params = {k: query_value(v) for k, v in (render(tm.query, doc) or {}).items()
                  if v is not None}
        body = render(tm.body, doc) if tm.body is not None else None
        params.update(placement.params)
        headers = dict(placement.headers)
        if tm.idempotency_header and idempotency_key:
            headers[tm.idempotency_header] = idempotency_key
        raw_body = b"" if body is None else json.dumps(
            body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        params.update(sign(self.profile.auth, self._app, path=path, params=params,
                           body=raw_body))
        return path, params, headers, body, placement.bearer

    async def _send(self, tm: ToolMap, args: dict[str, Any], token: str,
                    account: str | None, *, tenant: str = "",
                    idempotency_key: str | None = None) -> dict[str, Any]:
        path, params, headers, body, bearer = self._request_parts(
            tm, args, token, account, idempotency_key)
        for attempt in range(self._max_retries + 1):
            capture = CallCapture()
            ctx = CURRENT_CALL.set(capture)
            failure: ToolFailure | None = None
            data: Any = None
            # every adapter limit waits or raises BEFORE anything is sent
            await self.limits.admit(tm, args, account=account, tenant=tenant)
            try:
                data = await self.upstream.request(tm.name, tm.method, path, token=bearer,
                                                   json_body=body, params=params or None,
                                                   headers=headers or None)
            except ToolFailure as exc:
                failure = exc
            finally:
                CURRENT_CALL.reset(ctx)
            resp = capture.last
            hint = self.limits.observe(resp, account)
            vendor_code = self._vendor_code(_json_or_none(resp) if failure else data)
            if failure is None and not self._is_error_code(vendor_code):
                return self._shape(tm, data)
            if tm.write and failure is not None and _outcome_unknown(failure, resp):
                WRITE_UNKNOWN.labels(self.server_key, tm.name).inc()
                raise UnknownOutcome("conflict", self._message(_UNKNOWN_OUTCOME, resp))
            code = self._map(vendor_code, failure)
            limited = code == "upstream_rate_limited"
            if limited:
                VENDOR_LIMITED.labels(self.server_key, tm.name).inc()
            # a WRITE is never repeated here, not even after a 429: no phase-1 vendor
            # honours an idempotency key (T-1), so only reads are retried
            wait = self._wait_s(resp, attempt, hint) if limited and not tm.write else None
            if limited and attempt < self._max_retries and wait is not None:
                RETRIES.labels(self.server_key, tm.name).inc()
                logger.warning("vendor %s.%s rate limited — retry %d in %.1fs",
                               self.server_key, tm.name, attempt + 1, wait)
                await self._sleep(wait)
                continue
            VENDOR_ERRORS.labels(self.server_key, tm.name, code).inc()
            raise ToolFailure(code, self._message(code, resp))
        raise ToolFailure("upstream_rate_limited", self._message("upstream_rate_limited", None))

    # ── vendor answer → tool error / tool output ─────────────────────────────
    def _vendor_code(self, doc: Any) -> str | None:
        path = self.profile.errors.get("code_path")
        if not path or not isinstance(doc, dict):
            return None
        value = lookup(doc, path)
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return None  # a vendor code is a scalar; anything else is not a code
        return str(value)

    def _is_error_code(self, code: str | None) -> bool:
        """A 2xx answer that still carries a vendor error code (vendors answering 200
        with ``code != 0``): only when the profile lists its ``success_codes``."""
        success = self.profile.errors.get("success_codes")
        if code is None or success is None:
            return False
        return code not in {str(c) for c in success}

    def _map(self, vendor_code: str | None, failure: ToolFailure | None) -> str:
        if vendor_code is not None:
            if vendor_code in self._quota_codes:
                return "upstream_rate_limited"
            mapped = (self.profile.errors.get("map") or {}).get(vendor_code)
            if mapped:
                return str(mapped)
        return failure.code if failure is not None else "upstream_bad_response"

    def _wait_s(self, resp: Any, attempt: int, usage_hint: float | None = None) -> float | None:
        """Seconds to wait before the next try of a READ: the longer of ``Retry-After`` and
        the vendor usage hint, else a jittered backoff; ``None`` past the cap."""
        hinted = retry_after_s(resp.headers.get(self._retry_header)) if resp is not None \
            else None
        if usage_hint is not None:
            hinted = usage_hint if hinted is None else max(hinted, usage_hint)
        wait = hinted if hinted is not None else _backoff(attempt)
        return None if wait > self._max_wait else wait

    def _message(self, code: str, resp: Any) -> str:
        status = f" (HTTP {resp.status_code})" if resp is not None else ""
        reasons = {
            _UNKNOWN_OUTCOME: "không rõ hãng đã nhận yêu cầu ghi hay chưa — nền tảng KHÔNG gửi "
                              "lại tự động; kiểm tra trên hãng trước khi chạy lại bước này",
            "upstream_unauthorized": "token của tài khoản hãng hết hạn hoặc đã bị thu hồi — "
                                     "chủ sở hữu cần kết nối lại",
            "upstream_forbidden": "ứng dụng chưa được cấp quyền (scope / App Review) cho thao "
                                  "tác này",
            "upstream_rate_limited": "đã chạm giới hạn gọi của hãng — thử lại sau",
            "not_found": "không tìm thấy đối tượng trên hãng",
            "invalid_arguments": "hãng từ chối tham số của yêu cầu",
            "conflict": "hãng từ chối vì xung đột trạng thái",
            "upstream_timeout": "hãng không phản hồi kịp",
            "upstream_unavailable": "không kết nối được hãng",
        }
        why = reasons.get(code, "hãng trả kết quả không dùng được")
        return f"Hãng {self.server_key}: {why}{status}."

    def _shape(self, tm: ToolMap, data: Any) -> dict[str, Any]:
        if self.profile.kind == "vendor_mcp":
            out: Any = relay_output(data)
        else:
            out = render(tm.returns, data if data is not None else {}, drop_missing=False)
        if not isinstance(out, dict):
            raise ToolFailure("upstream_bad_response", self._message("upstream_bad_response",
                                                                     None))
        if tm.untrusted_content:
            out[PROVENANCE_FIELD] = PROVENANCE_UNTRUSTED
        return out


__all__ = ["IDEMPOTENCY_HEADER", "IDEMPOTENCY_META_KEY", "TENANT_HEADER", "IdempotencyStore",
           "TokenBucket", "VendorEngine", "retry_after_s"]
