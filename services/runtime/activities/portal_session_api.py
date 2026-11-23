"""``portal_session_api`` — read a portal's own JSON API with the RUNNER's login session
(HR-07b G-1: R-1, R-2, R-3, R-17; ADR-0108).

A live capability (``specs/live_capabilities.py``) resolved by the generic live resolver
into ``fetch_data[op_id]`` — no new op kind, no new resolver. Flow per call:

1. the portal's ``login_url`` comes from the tenant's ``portal_catalog`` (via the vault);
   the API URL (``path``) and ``refresh_url`` must be on that SAME origin — else refused
   before anything is read or called;
2. the session is the runner's OWN session of that portal (``own_portal_session_key``),
   read through the runtime session API on the runner's behalf — none ⇒ the shift parks
   ``awaiting_login`` ("Cần đăng nhập <cổng>");
3. R-3 (2026-11-23): NO refresh ahead of time by the JWT ``exp`` — a gateway portal
   (eContract: JHipster gateway + UAA) renews the token SERVER-side when a request carries
   a live refresh cookie, and answers it in ``Set-Cookie``. Every non-logged-out response's
   ``Set-Cookie`` of the portal host is merged into the session (``merge_set_cookies``) and,
   when the jar changed, written back at once with the read ``credential_generation``
   (a 409 ⇒ re-read); later requests use the new cookies. The token's claims still fill
   the query (decoded offline, expired or not);
4. ``GET`` page by page through ``tools/http_gateway`` (host allowlist = the portal host,
   no redirect, byte cap), cookies of THAT host only; 401/403 or an HTML 200 (a login
   page) ⇒ ONE browser refresh (``portal_session_refresh``, written back the same way),
   then the request again; logged out again or no fresh token ⇒ awaiting_login.
5. per row (R-22, ``each_input``): the step input table (read through the one table door
   ``perf.table_transport.maybe_resolve``) gives one ``GET`` per row, ``path`` slots
   ``{column}`` filled from it (one safe path segment each), every URL checked same-origin
   BEFORE the session is read; one page per row, the row's slot columns added to each
   record; more rows than ``max_items`` ⇒ refused before any call; no rows ⇒ ``[]``.

Fail-loud: config/structure problems, a 4xx from the session API and a gateway refusal
(ssrf/redirect/oversize) raise :class:`PortalSessionError` (not retried); a page GET's
5xx / network fault is retried here (bounded, jittered) and then raised as a plain
error, as is a 5xx from the session API (the activity retry policy applies). No cookie,
token or claim value ever reaches a log line, an error message or the audit (R-17).
Harness: **Context** (a system's own data) · **Security** (owner-only session, same
origin, host-scoped cookies) · **Governance** (awaiting_login) · **Observability**.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, NoReturn
from urllib.parse import urljoin, urlsplit

from prometheus_client import Counter, Histogram

from . import register
from ._db_uow import activity_audit
from .live_fetch import _resolve_run_chain
from .portal_session_helpers import (
    FRESH_MARGIN_S, PortalSessionError, cookie_header, encode_query, fill_claims, fill_path,
    host_storage_state, merge_set_cookies, more_rows, path_slots, pick_token_cookie, rows_at, same_origin,
    token_claims, token_fresh,
)

logger = logging.getLogger(__name__)

ACCESS_METHOD = "portal_session_api"
#: The fetch worker the run-start binding + the runtime session API know this read by.
WORKER_ID = "automation_portal_api"
AUDIT_EVENT = "session_api.read"
DEFAULT_PAGE_SIZE, DEFAULT_MAX_PAGES, DEFAULT_MAX_ROWS = 50, 20, 1000
#: R-22: rows of ``each_input`` read per call by default / at most (same bound as a step's
#: ``for_each``: ``step_for_each.DEFAULT_MAX_ITEMS`` / ``MAX_ITEMS_CEILING``).
DEFAULT_MAX_ITEMS, MAX_ITEMS_CEILING = 50, 200
#: Byte cap of one API page (the gateway refuses a larger body, never truncates).
RESPONSE_CAP = 5_000_000
GENERATION_CONFLICT = "SESSION_GENERATION_CONFLICT"
#: R-1: one page GET is tried this many times on a 5xx / network fault, the wait
#: doubling from the base plus the repo's jitter (``store_boot.jittered_delay``).
PAGE_ATTEMPTS = 3
PAGE_RETRY_BASE_DELAY_S = 0.5
#: Gateway refusals a retry cannot fix (the same request is refused again).
_FIXED_FETCH_REASONS = frozenset({"ssrf", "redirect", "oversize"})

SESSION_API_FETCH = Counter(
    "agentos_session_api_fetch_total",
    "Portal API reads through a saved login session, by outcome (HR-07b R-17)",
    ["portal", "outcome"],  # outcome: ok | refreshed | awaiting_login | error
)
SESSION_API_SECONDS = Histogram(
    "agentos_session_api_fetch_seconds",
    "Latency of one portal_session_api read (all pages + any refresh)",
    ["portal"],
    buckets=[0.5, 1, 2, 5, 10, 20, 30, 60, 120],
)


class _NoQueryInHttpxLog(logging.Filter):
    """httpx logs every request URL at INFO, and the query here carries claim values
    (the runner's e-mail) — drop the query from that record (R-17). Same leak class as
    ``test_ext_t5_token_never_logged`` (a token in the URL); the request line stays."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(str(a).split("?", 1)[0] if type(a).__name__ == "URL" else a
                                for a in record.args)
        return True


_httpx_logger = logging.getLogger("httpx")
if not any(isinstance(f, _NoQueryInHttpxLog) for f in _httpx_logger.filters):
    _httpx_logger.addFilter(_NoQueryInHttpxLog())


def _logged_out(status: int, content_type: str | None) -> bool:
    """401/403, or a 200 that is not JSON (the SPA's login page)."""
    return status in (401, 403) or (status == 200 and "json" not in (content_type or "").lower())


def _limit(params: dict, name: str, default: int) -> int:
    value = params.get(name, default)
    try:
        ok = int(value) == value and value >= 1
    except (TypeError, ValueError, OverflowError):
        ok = False
    if not ok:
        raise PortalSessionError(f"{name} phải là số nguyên ≥ 1")
    return int(value)


# ── seams (real defaults; tests inject fakes) ────────────────────────────────


class RuntimeSessionApi:
    """The runtime's ONLY session doors: catalog (vault), own-key pick (binding
    resolver), read/write (runtime session API). All sync — called via a thread."""

    def portal(self, slug: str, *, tenant_id: str) -> dict | None:
        from ..session_vault import runtime_vault
        return runtime_vault().get_portal(slug, tenant_id=tenant_id)

    def session_key(self, store: Any, *, tenant_id: str, owner: str,
                    source_system: str) -> str | None:
        from ..session_binding_resolver import own_portal_session_key
        return own_portal_session_key(store, worker_id=WORKER_ID, tenant_id=tenant_id,
                                      owner=owner, source_system=source_system)

    def read(self, key: str, *, chain: str | None, on_behalf_of: str | None) -> dict:
        from ..runtime_session_client import fetch_session
        return fetch_session(key, WORKER_ID, chain, on_behalf_of)

    def write(self, key: str, *, chain: str | None, on_behalf_of: str | None,
              expected_generation: int, storage_state: dict) -> dict:
        from ..runtime_session_client import write_session
        return write_session(key, WORKER_ID, chain=chain, on_behalf_of=on_behalf_of,
                             expected_generation=expected_generation,
                             storage_state=storage_state)


def _default_client() -> Any:
    import httpx
    return httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=60, write=10, pool=5))


async def _default_refresh(storage_state: dict, **kw: Any) -> dict | None:
    from .portal_session_refresh import refresh_storage_state
    return await refresh_storage_state(storage_state, **kw)


# ── one read ─────────────────────────────────────────────────────────────────


class _PortalRead:
    """State of one activity call (session, token claims, the single refresh)."""

    def __init__(self, ctx: dict, params: dict, *, api: Any, refresh: Any,
                 client_factory: Any, sleep: Any = None) -> None:
        self.ctx, self.p, self.api = ctx, params, api
        self._refresh, self._client_factory = refresh, client_factory
        self._sleep = sleep or asyncio.sleep
        self.refreshed, self.pages = False, 0  # refreshed: a new token by any path (metric)
        self.browser_refreshed = False  # the single browser refresh of this call is spent
        self.items: int | None = None  # R-22: rows read per row; None = a list read
        self.key: str | None = None
        self.owner: str | None = None
        self.portal = self.display = params["portal"]
        self.login_url = ""

    async def run(self) -> list[dict]:
        from ..session_runner_gate import resolve_run_actor

        p = self.p
        limits = (_limit(p, "page_size", DEFAULT_PAGE_SIZE),
                  _limit(p, "max_pages", DEFAULT_MAX_PAGES),
                  _limit(p, "max_rows", DEFAULT_MAX_ROWS))
        chain = _resolve_run_chain(self.ctx)
        self.tenant_id = str(self.ctx.get("tenant_id") or chain or "").strip()
        if not self.tenant_id:
            raise PortalSessionError(f"{ACCESS_METHOD}: thiếu tenant của lượt chạy")
        self.chain = chain or self.tenant_id
        row = await asyncio.to_thread(self.api.portal, p["portal"], tenant_id=self.tenant_id)
        if not row or not row.get("login_url"):
            raise PortalSessionError(f"portal_unknown:{p['portal']} không có trong danh mục")
        self.portal = row.get("source_system") or p["portal"]
        self.display = row.get("display_name") or self.portal
        self.login_url = row["login_url"]
        self.host = (urlsplit(self.login_url).hostname or "").lower()
        self.url = urljoin(self.login_url, p["path"])
        if not (same_origin(self.url, self.login_url)
                and same_origin(p["refresh_url"], self.login_url)):
            raise PortalSessionError(f"cross_origin: path/refresh_url phải cùng địa chỉ "
                                     f"với cổng {self.portal}")
        targets = self._targets()
        if targets == []:
            self.items = 0
            return []  # nothing to read: no session needed, no call
        self.owner = resolve_run_actor(self.ctx)
        if self.owner:
            self.key = await asyncio.to_thread(
                self.api.session_key, self.ctx.get("store"), tenant_id=self.tenant_id,
                owner=self.owner, source_system=self.portal)
        if not self.key:
            await self._park()
        self._load(await self._read())
        if targets is not None:
            return await self._each_rows(targets, limits[0], limits[2])
        return await self._all_pages(*limits)

    def _targets(self) -> list[tuple[str, dict]] | None:
        """R-22: ``(url, slot values)`` per row of ``each_input``; ``None`` = a list read.
        Every refusal happens here, before the session is read or anything is called."""
        p, slots = self.p, path_slots(self.p["path"])
        name = p.get("each_input")
        if not name:
            if slots:
                raise PortalSessionError(f"path_slots_without_each_input: {slots} cần "
                                         "each_input")
            return None
        from ..perf.table_transport import maybe_resolve
        inputs = self.ctx.get("inputs") or {}
        if name not in inputs:
            raise PortalSessionError(f"each_input_missing:{name} không có trong đầu vào bước")
        table = maybe_resolve(inputs[name])
        if hasattr(table, "to_dict") and hasattr(table, "columns"):
            table = table.to_dict(orient="records")
        if table is None:
            table = []
        if not isinstance(table, list) or not all(isinstance(r, dict) for r in table):
            raise PortalSessionError(f"each_input_not_table:{name} không phải bảng")
        limit = _limit(p, "max_items", DEFAULT_MAX_ITEMS)
        if limit > MAX_ITEMS_CEILING:
            raise PortalSessionError(f"max_items phải ≤ {MAX_ITEMS_CEILING}")
        if len(table) > limit:
            raise PortalSessionError(f"max_items: {name} có {len(table)} dòng, vượt {limit} "
                                     "— chưa gọi lần nào")
        targets = []
        for row in table:
            url = urljoin(self.login_url, fill_path(p["path"], row))
            if not same_origin(url, self.login_url):
                raise PortalSessionError(f"cross_origin: path phải cùng địa chỉ với cổng "
                                         f"{self.portal}")
            targets.append((url, {col: row[col] for col in slots}))
        return targets

    async def _each_rows(self, targets: list[tuple[str, dict]], page_size: int,
                         max_rows: int) -> list[dict]:
        """One page per target; each record gets the row's slot columns (a clash with a
        column the API already returns is refused, never overwritten)."""
        records: list[dict] = []
        async with self._client_factory() as client:
            for url, extra in targets:
                rows, _ = await self._page(client, 0, page_size, url=url)
                self.pages += 1
                for row in rows:
                    clash = sorted(set(extra) & set(row))
                    if clash:
                        raise PortalSessionError(f"slot_column_clash:{clash} trùng cột "
                                                 "API trả về")
                    records.append({**row, **extra})
                if len(records) > max_rows:
                    raise PortalSessionError(f"max_rows: vượt {max_rows} dòng")
        self.items = len(targets)
        return records

    def _load(self, payload: dict) -> None:
        state = (payload or {}).get("storage_state")
        if not isinstance(state, dict):
            raise PortalSessionError(f"{ACCESS_METHOD}: phiên không có storage_state")
        self.token = pick_token_cookie(state.get("cookies") or [],
                                       name=self.p["token_cookie"], host=self.host)
        self.claims = token_claims(self.token.get("value"))
        self.state, self.generation = state, payload.get("credential_generation")

    def _session_failed(self, exc: Any, what: str) -> Exception:
        """A session API refusal (4xx: not owner, bad cookie domain …) is deterministic;
        only a 5xx is worth the activity's retry."""
        cls = RuntimeError if (exc.status or 0) >= 500 else PortalSessionError
        return cls(f"{ACCESS_METHOD}: {what} phiên {self.portal} lỗi "
                   f"({exc.status} {exc.code})")

    async def _read(self) -> dict:
        from ..runtime_session_client import RuntimeSessionError
        from ..session_runner_gate import AWAITING_LOGIN_CODE
        try:
            return await asyncio.to_thread(self.api.read, self.key, chain=self.chain,
                                           on_behalf_of=self.owner)
        except RuntimeSessionError as exc:
            if exc.resolution_code == AWAITING_LOGIN_CODE:
                await self._park()
            raise self._session_failed(exc, "đọc") from exc

    async def _renew(self) -> None:
        """The single BROWSER refresh of this call (after a logged-out answer); a second
        need, or no fresh token from it, parks ``awaiting_login``."""
        if self.browser_refreshed:
            await self._park()
        self.browser_refreshed = True
        new_state = await self._refresh(self.state, url=self.p["refresh_url"],
                                        token_cookie=self.p["token_cookie"], host=self.host)
        if not new_state:
            await self._park()
        await self._store(new_state)
        self.refreshed = True
        if not token_fresh(self.claims, now=time.time()):
            await self._park()

    async def _store(self, new_state: dict) -> None:
        """Write ``new_state`` back as the session (R-4) and use it. Only the portal's own
        cookies/origins are kept: a browser context also holds e.g. IdP cookies, which the
        session write refuses (422). A 409 = rewritten meanwhile ⇒ read theirs and use it."""
        from ..runtime_session_client import RuntimeSessionError
        generation = self.generation
        if isinstance(generation, bool) or not isinstance(generation, int):
            raise PortalSessionError(f"{ACCESS_METHOD}: phiên thiếu credential_generation")
        new_state = host_storage_state(new_state, host=self.host, origin_url=self.login_url)
        try:
            written = await asyncio.to_thread(
                self.api.write, self.key, chain=self.chain, on_behalf_of=self.owner,
                expected_generation=generation, storage_state=new_state)
        except RuntimeSessionError as exc:
            if exc.status != 409 or exc.code != GENERATION_CONFLICT:
                raise self._session_failed(exc, "ghi") from exc
            logger.info("%s: session of %s was rewritten meanwhile — reading it again",
                        ACCESS_METHOD, self.portal)
            self._load(await self._read())  # someone else refreshed first: use theirs
            return
        self._load({"storage_state": new_state,
                    "credential_generation": (written or {}).get("credential_generation")})

    async def _harvest(self, res: Any) -> None:
        """R-3: the portal host's ``Set-Cookie`` of a (not logged-out) answer merged into
        the session; a changed jar is written back at once, a new token counts as a
        refresh. Values are never logged."""
        get_list = getattr(res.headers, "get_list", None)
        lines = list(get_list("set-cookie")) if callable(get_list) else []
        if not lines:
            return
        state = {**self.state, "cookies": list(self.state.get("cookies") or [])}
        if not merge_set_cookies(state, lines, host=self.host, now=time.time()):
            return
        old_token = self.token.get("value")
        await self._store(state)
        if self.token.get("value") != old_token:
            self.refreshed = True
            logger.info("%s: %s renewed the token server-side (Set-Cookie)", ACCESS_METHOD,
                        self.portal)

    async def _park(self) -> NoReturn:
        from ..session_resume import (
            login_task_title, park_and_raise_awaiting_login, park_context,
        )
        park = park_context(self.ctx)
        await park_and_raise_awaiting_login(
            park["store"], run_id=park["run_id"], tenant_id=park["tenant_id"] or self.tenant_id,
            step_id=park["step_id"], on_behalf_of=self.owner, source_system=self.portal,
            target_url=self.login_url, worker_id=WORKER_ID, session_key=self.key,
            title=login_task_title(self.display))
        raise AssertionError("park_and_raise_awaiting_login returned")  # pragma: no cover

    async def _all_pages(self, page_size: int, max_pages: int, max_rows: int) -> list[dict]:
        """Every row, page by page; stops at the first short page. ``max_pages`` pages
        fetched with the last one FULL ⇒ raise only if rows may remain: a recognisable
        total in that page (``last`` / ``totalPages`` / ``totalElements``,
        :func:`more_rows`) saying the list ended is a clean end; no total ⇒ raise."""
        records: list[dict] = []
        async with self._client_factory() as client:
            for page in range(max_pages):
                rows, body = await self._page(client, page, page_size)
                records.extend(rows)
                self.pages += 1
                if len(records) > max_rows:
                    raise PortalSessionError(f"max_rows: vượt {max_rows} dòng")
                if len(rows) < page_size:
                    return records
        if not more_rows(body, self.p["rows_path"], pages=self.pages, rows=len(records)):
            return records
        raise PortalSessionError(f"max_pages: vẫn còn dòng sau {max_pages} trang")

    async def _get(self, client: Any, page: int, size: int, url: str | None = None) -> Any:
        """One page GET through the gateway. R-1: a 5xx or a network fault is retried
        (:data:`PAGE_ATTEMPTS` calls, jittered doubling wait), then raised as a plain
        (retryable) error; a gateway refusal (ssrf/redirect/oversize) is not retried."""
        from ..store_boot import jittered_delay
        from ..tools.http_gateway import HttpFetchPolicy, fetch
        from .api_fetch import ApiFetchError
        policy = HttpFetchPolicy(redirect="reject", allowed_hosts=frozenset({self.host}))
        query = encode_query({**fill_claims(self.p.get("query") or {}, self.claims),
                              "page": page, "size": size})
        headers = {"Cookie": cookie_header(self.state.get("cookies"), self.host,
                                           token=self.token),
                   "Accept": "application/json"}
        for attempt in range(1, PAGE_ATTEMPTS + 1):
            try:
                res = await fetch(client, "GET", url or self.url, cap=RESPONSE_CAP, policy=policy,
                                  headers=headers, params=query)
            except ApiFetchError as exc:
                if exc.reason in _FIXED_FETCH_REASONS:
                    raise PortalSessionError(f"{exc.reason}: cổng {self.portal} bị chặn "
                                             "khi gọi API") from exc
                fault = type(exc.__cause__ or exc).__name__
            else:
                if res.status_code < 500:
                    return res
                fault = f"HTTP {res.status_code}"
            if attempt == PAGE_ATTEMPTS:
                raise RuntimeError(f"{ACCESS_METHOD}: {self.portal} lỗi sau {attempt} lần "
                                   f"gọi ({fault})")
            delay = jittered_delay(PAGE_RETRY_BASE_DELAY_S * 2 ** (attempt - 1))
            logger.warning("%s: %s page %d failed (%s, attempt %d/%d); retrying in %.2fs",
                           ACCESS_METHOD, self.portal, page, fault, attempt, PAGE_ATTEMPTS,
                           delay)
            await self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    async def _page(self, client: Any, page: int, size: int,
                    url: str | None = None) -> tuple[list[dict], Any]:
        while True:
            res = await self._get(client, page, size, url)
            if not _logged_out(res.status_code, res.content_type):
                await self._harvest(res)
                break
            await self._renew()  # parks when this call already refreshed once
        if res.status_code != 200:
            raise PortalSessionError(f"http_{res.status_code}: {self.portal} từ chối yêu cầu")
        try:
            body = json.loads(res.body)
        except ValueError as exc:
            raise PortalSessionError(f"response_not_json: {self.portal}") from exc
        return rows_at(body, self.p["rows_path"]), body


@register(ACCESS_METHOD)
async def portal_session_api(
    ctx: dict, *, run_id: str | None = None, fetch: dict | None = None,
    _client_factory: Any = None, _refresh: Any = None, _session_api: Any = None,
    _sleep: Any = None, **_: Any,
) -> dict:
    """``{"records": [...]}`` — every row of the portal API list (``[]`` is valid)."""
    # Lazy: keep operations.base (pandas) out of the module-load graph (live_fetch note).
    from ..operations.base import AwaitingLoginError
    from ..specs.live_capabilities import validate_live_config

    _, params = validate_live_config(ACCESS_METHOD, (fetch or {}).get("params"))
    read = _PortalRead(ctx, params, api=_session_api or RuntimeSessionApi(),
                       refresh=_refresh or _default_refresh,
                       client_factory=_client_factory or _default_client, sleep=_sleep)
    started, outcome = time.monotonic(), "error"
    try:
        records = await read.run()
        outcome = "refreshed" if read.refreshed else "ok"
    except AwaitingLoginError:
        outcome = "awaiting_login"
        raise
    finally:
        SESSION_API_FETCH.labels(portal=read.portal, outcome=outcome).inc()
        SESSION_API_SECONDS.labels(portal=read.portal).observe(time.monotonic() - started)
    payload = {"portal": read.portal, "rows": len(records), "pages": read.pages,
               "refreshed": read.refreshed}
    if read.items is not None:
        payload["items"] = read.items
    activity_audit(ctx, ctx.get("store"), run_id=run_id, event_type=AUDIT_EVENT,
                   payload=payload)
    logger.info("%s: %s → %d row(s) in %d page(s) (refreshed=%s)", ACCESS_METHOD,
                read.portal, len(records), read.pages, read.refreshed)
    return {"records": records}


__all__ = [
    "ACCESS_METHOD", "FRESH_MARGIN_S", "PortalSessionError", "RuntimeSessionApi",
    "WORKER_ID", "cookie_header", "encode_query", "fill_claims", "host_storage_state",
    "more_rows", "pick_token_cookie", "portal_session_api", "rows_at", "same_origin",
    "token_claims", "token_fresh",
]
