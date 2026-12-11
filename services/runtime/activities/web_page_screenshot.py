"""``web_page_screenshot`` — open ONE public web page in the server browser pool and keep a
full-page PNG of it (GitLab #2895; first user: a ticket that needs the product page as
evidence).

A live capability (``specs/live_capabilities.py``) resolved by the generic live resolver
into ``fetch_data[op_id]`` — no new op kind, no new resolver. Flow per call:

1. the URL is checked BEFORE a browser starts: ``https`` only, no user-info, port 443, the
   host on the allowlist (``config_infra.get_page_shot_allowed_hosts``, exact or dot-suffix),
   not an internal name / private IP literal, and every resolved address public
   (``api_fetch.ssrf_check_url``);
2. a browser from the ONE acquisition door (``browser_pool_client.acquire_browser``), a fresh
   context through the ONE TLS policy (``browser_context_opts.apply_tls_opts``);
3. a ``page.route`` guard decides EVERY request with the pure :func:`route_decision`: a
   non-http(s) scheme, an internal / private target, or a main-frame navigation (a redirect
   too) to a host off the allowlist is aborted — sub-resources (CDN, fonts) from public hosts
   still load;
4. ``goto`` → settle → full-page PNG; larger than ``MAX_SCREENSHOT_BYTES`` ⇒ retaken as the
   viewport only and marked ``clipped=True`` (degraded, never silently cut, never dropped);
5. the PNG is stored through ``_MinIOArtifactWriter.upload_ref`` under the run's tenant, so
   a later step reads it by its ``minio://`` ref (e.g. attaches it to a ticket).

Fail-loud (:class:`PageShotError`, deterministic, never retried; messages name the host and
the reason, never the query string): bad URL / file name, host off the allowlist, SSRF,
blocked navigation, timeout, HTTP status ≥ 400, no PNG, too large even clipped, no object
store. The browser is always closed.

Harness: **Tool** (a registered live capability) · **Security** (allowlist + SSRF + request
guard) · **Observability** (latency histogram, outcome counter, audit with host only).
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import logging
import re
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from urllib.parse import urlsplit

from prometheus_client import Counter, Histogram

from ..operations.base import OperationError
from ..replay.screenshot import MAX_SCREENSHOT_BYTES
from . import register
from ._db_uow import activity_audit
from .live_fetch import _resolve_run_chain

logger = logging.getLogger(__name__)

ACCESS_METHOD = "web_page_screenshot"
AUDIT_EVENT = "page_shot.capture"
VIEWPORT = {"width": 1366, "height": 900}
FILENAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,80}\.png$"
_FILENAME_RE = re.compile(FILENAME_PATTERN)
_RUN_INPUT_RE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")
#: A host Chromium reads as an IP in a legacy form (decimal / octal / hex parts).
_NUMERIC_HOST_RE = re.compile(r"^(0x[0-9a-f]+|\d+)(\.(0x[0-9a-f]+|\d+))*$")
_INTERNAL_SUFFIXES = (".svc", ".svc.cluster.local", ".internal", ".local", ".localhost")
OUTCOMES = ("ok", "clipped", "invalid", "host_not_allowed", "ssrf", "blocked", "timeout",
            "http_status", "empty", "too_large", "incomplete", "no_store", "error")
#: #3014 (FADS-53464): a page whose pictures did not load (CDN unreachable from the cluster) shows
#: grey boxes everywhere — comparing it with the requester's screenshot gives a WRONG verdict.
#: ``[visible images, of them failed]``: loaded-and-broken (``complete`` with no pixels); a lazy
#: image not started yet is not counted.
_IMAGE_HEALTH_JS = (
    "() => { const imgs = [...document.images].filter(i => { const r = i.getBoundingClientRect();"
    " return r.width >= 16 && r.height >= 16; });"
    " return [imgs.length, imgs.filter(i => i.complete && i.naturalWidth === 0).length]; }")
#: at least this many visible images before the share is judged; above this share broken ⇒ fail
IMAGE_HEALTH_MIN_IMAGES = 5
IMAGE_HEALTH_MAX_BROKEN_SHARE = 0.3


def images_ok(total: int, broken: int) -> bool:
    """The page's pictures loaded well enough to stand for what the user sees."""
    return total < IMAGE_HEALTH_MIN_IMAGES or broken <= total * IMAGE_HEALTH_MAX_BROKEN_SHARE


#: #3063 (FADS-53565 / 53566): the site's own location / cookie / promo popups and their dim
#: backdrop covered the page and the AI judged the popup. Every ``position: fixed`` box is
#: hidden before the shot except a full-width bar at the very top (the site header) — the
#: user closes those popups too. ``sticky`` is kept: product columns are sticky and hiding
#: them removed the specs block. Returns how many were hidden.
#: #3113 (FADS-53672): a popup the site opens LATER (the location prompt shows 2-4 s after
#: ``domcontentloaded``, the settle is 2.5 s) slipped past a one-time pass into the shot. The
#: rule therefore stays on until the page is closed: a ``MutationObserver`` re-applies it on
#: every DOM / class / style change (disconnected while it runs, so its own edits never loop).
_HIDE_OVERLAYS_JS = (
    "() => { const vw = innerWidth, vh = innerHeight;"
    " const hide = () => { let n = 0;"
    "  for (const el of document.querySelectorAll('body *')) {"
    "   if (getComputedStyle(el).position !== 'fixed') continue;"
    "   const r = el.getBoundingClientRect(); if (r.width === 0 || r.height === 0) continue;"
    "   if (r.top <= 1 && r.height < vh * 0.25 && r.width > vw * 0.9) continue;"
    "   el.style.setProperty('display', 'none', 'important'); n++; }"
    "  for (const el of [document.documentElement, document.body])"
    "   el.style.setProperty('overflow', 'auto', 'important');"
    "  return n; };"
    " const opts = {childList: true, subtree: true, attributes: true,"
    "  attributeFilter: ['class', 'style', 'open', 'hidden']};"
    " const obs = new MutationObserver(() => { obs.disconnect(); hide();"
    "  obs.observe(document.documentElement, opts); });"
    " const n = hide(); obs.observe(document.documentElement, opts); return n; }")

PAGE_SHOT_TOTAL = Counter(
    "agentos_page_shot_total",
    "Public web-page screenshots (web_page_screenshot), by outcome",
    ["outcome"],
)
PAGE_SHOT_SECONDS = Histogram(
    "agentos_page_shot_seconds",
    "Latency of one web_page_screenshot call (browser acquire → stored PNG)",
    buckets=[1, 2, 5, 10, 20, 30, 45, 60, 90, 120],
)


class PageShotError(OperationError):
    """A page screenshot that cannot be delivered; ``outcome`` is the metric label.
    Deterministic — never retried. The message names the host and the reason only."""

    def __init__(self, outcome: str, message: str) -> None:
        self.outcome = outcome if outcome in OUTCOMES else "error"
        super().__init__(message)


# ── pure decisions (no I/O — unit-tested without a browser) ──────────────────


def host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    """Exact or dot-suffix match (``www.fptshop.com.vn`` ∈ ``fptshop.com.vn``;
    ``evilfptshop.com.vn`` is not)."""
    h = (host or "").lower().strip(".")
    return bool(h) and any(h == a or h.endswith("." + a) for a in allowed)


def internal_host(host: str) -> bool:
    """``True`` ⇒ never reachable from a page: an IP literal that is not public (or a legacy
    numeric form), ``localhost``, a cluster / ``.internal`` / ``.local`` name."""
    h = (host or "").lower().strip("[]").rstrip(".")
    if not h:
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        if _NUMERIC_HOST_RE.match(h):
            return True
        return h == "localhost" or h.endswith(_INTERNAL_SUFFIXES)
    mapped = getattr(ip, "ipv4_mapped", None) or ip
    return not mapped.is_global or ip.is_multicast


def validate_page_url(url: Any, allowed: tuple[str, ...]) -> str:
    """The host of an acceptable page URL, else :class:`PageShotError` (no network)."""
    if not isinstance(url, str) or not url.strip():
        raise PageShotError("invalid", "Thiếu địa chỉ trang web cần chụp (url).")
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise PageShotError("invalid", "Địa chỉ trang web không hợp lệ.") from None
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() != "https" or not host or parts.username or parts.password:
        raise PageShotError("invalid", "Chỉ chụp địa chỉ https, không kèm tài khoản; "
                            f"máy chủ: {host or '(trống)'}.")
    if port not in (None, 443):
        raise PageShotError("invalid", f"Chỉ chụp cổng 443 của {host}.")
    if internal_host(host):
        raise PageShotError("ssrf", f"{host}: địa chỉ nội bộ, không được phép chụp.")
    if not host_allowed(host, allowed):
        raise PageShotError("host_not_allowed",
                            f"{host}: không thuộc danh sách trang được phép chụp.")
    return host


def route_decision(url: str, *, main_frame_nav: bool, allowed: tuple[str, ...]) -> tuple[bool, str]:
    """``(allow, reason)`` for ONE browser request; ``reason`` is bounded and empty on allow."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False, "bad_url"
    if parts.scheme.lower() not in ("http", "https"):
        return False, "scheme"
    if internal_host(host):
        return False, "internal"
    if main_frame_nav and not host_allowed(host, allowed):
        return False, "off_allowlist"
    return True, ""


def check_filename(filename: Any) -> str:
    if not isinstance(filename, str) or not _FILENAME_RE.match(filename):
        raise PageShotError("invalid", f"Tên tệp phải khớp {FILENAME_PATTERN}.")
    return filename


def resolve_run_input(value: Any, inputs: dict) -> Any:
    """A whole ``${name}`` param is the run input ``name`` (flat, as the step received it);
    anything else is the literal. Live ops are resolved before the interpreter's own
    ``${param}`` substitution, so the activity reads the run input itself."""
    match = _RUN_INPUT_RE.match(value) if isinstance(value, str) else None
    if not match:
        return value
    inner = inputs.get("_inputs") if isinstance(inputs.get("_inputs"), dict) else {}
    return inputs.get(match.group(1), inner.get(match.group(1)))


async def take_png(page: Any) -> tuple[bytes, bool]:
    """``(png, clipped)``: the full page; over the size cap ⇒ the viewport only (clipped)."""
    body = await page.screenshot(full_page=True, type="png")
    if body and len(body) > MAX_SCREENSHOT_BYTES:
        body = await page.screenshot(full_page=False, type="png")
        if body and len(body) <= MAX_SCREENSHOT_BYTES:
            return body, True
        raise PageShotError("too_large", "Ảnh trang vượt 5 MB kể cả khi chỉ chụp phần đầu trang.")
    return body, False


def fit_png(body: bytes, max_bytes: int) -> bytes:
    """``body`` re-encoded as a PNG of at most ``max_bytes``: 256-colour palette first, then the
    width halved step by step (aspect kept). Already small ⇒ unchanged. Cannot fit ⇒ ``too_large``
    (never a silently truncated image)."""
    if len(body) <= max_bytes:
        return body
    import io

    from PIL import Image

    def encode(img: Any) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    with Image.open(io.BytesIO(body)) as src:
        img = src.convert("RGB").quantize(colors=256)
    out = encode(img)
    while len(out) > max_bytes and img.width > 400:
        img = img.resize((img.width * 3 // 4, max(1, img.height * 3 // 4)))
        out = encode(img)
    if len(out) > max_bytes:
        raise PageShotError("too_large", f"Ảnh trang vượt {max_bytes // 1000} KB kể cả khi đã thu nhỏ.")
    return out


# ── seams (real defaults; tests inject fakes) ────────────────────────────────


@asynccontextmanager
async def _open_browser() -> AsyncIterator[Any]:
    """A browser from the ONE acquisition door (pool, in-process fallback), closed after."""
    from playwright.async_api import async_playwright

    from ..browser_pool_client import acquire_browser

    async with async_playwright() as playwright:
        browser, _pooled = await acquire_browser(playwright)
        try:
            yield browser
        finally:
            await browser.close()


def _default_writer(store: Any, run_id: str, tenant_id: str) -> Any:
    from ..browser_worker_artifacts import _MinIOArtifactWriter

    return _MinIOArtifactWriter(store=store, run_id=run_id, tenant_id=tenant_id)


def _ssrf_check(url: str) -> None:
    from .api_fetch import ApiFetchError, ssrf_check_url

    try:
        ssrf_check_url(url)
    except ApiFetchError as exc:
        host = urlsplit(url).hostname or ""
        raise PageShotError("ssrf", f"{host}: không chụp được ({exc}).") from None


def _install_guard(page: Any, allowed: tuple[str, ...], blocked: list[str]) -> Any:
    async def handler(route: Any) -> None:
        request = route.request
        main = bool(request.is_navigation_request() and request.frame.parent_frame is None)
        ok, reason = route_decision(request.url, main_frame_nav=main, allowed=allowed)
        if ok:
            await route.continue_()
            return
        if main and reason not in blocked:
            blocked.append(reason)
        await route.abort("blockedbyclient")

    return page.route("**/*", handler)


async def _capture(browser: Any, url: str, host: str, allowed: tuple[str, ...],
                   timeout_ms: int, settle_ms: int) -> dict:
    from ..browser_context_opts import apply_tls_opts
    from ..browser_pool_client import _looks_like_timeout

    context = await browser.new_context(**apply_tls_opts({"viewport": dict(VIEWPORT)}))
    blocked: list[str] = []
    try:
        page = await context.new_page()
        await _install_guard(page, allowed, blocked)
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        except Exception as exc:  # noqa: BLE001 - playwright errors are classified, then re-raised typed
            if blocked:
                raise PageShotError("blocked", f"{host}: bị chặn ({blocked[0]}), không chuyển sang "
                                    "trang ngoài danh sách cho phép.") from None
            if _looks_like_timeout(exc):
                raise PageShotError("timeout", f"{host}: trang không mở được trong "
                                    f"{timeout_ms // 1000} giây.") from None
            reason = (str(exc).splitlines() or [type(exc).__name__])[0][:120]
            raise PageShotError("error", f"{host}: không mở được trang ({reason}).") from None
        if response is None:
            raise PageShotError("empty", f"{host}: trang không trả kết quả.")
        status = int(response.status)
        if status >= 400:
            raise PageShotError("http_status", f"{host}: trang trả mã {status}.")
        if settle_ms:
            await page.wait_for_timeout(settle_ms)
        total, broken = await page.evaluate(_IMAGE_HEALTH_JS)
        if not images_ok(int(total), int(broken)):
            raise PageShotError("incomplete", f"{host}: {broken}/{total} ảnh trên trang không tải được "
                                "(máy chủ chưa tới được kho ảnh của trang), ảnh chụp không đúng như "
                                "người dùng thấy nên không dùng để so lỗi.")
        hidden = await page.evaluate(_HIDE_OVERLAYS_JS)
        if hidden:
            logger.info("%s: %s hid %s fixed overlay(s) before the shot", ACCESS_METHOD, host, hidden)
        body, clipped = await take_png(page)
        if not body:
            raise PageShotError("empty", f"{host}: không chụp được ảnh.")
        return {"png": body, "clipped": clipped, "status": status,
                "title": (await page.title() or "")[:200]}
    finally:
        await context.close()


@register(ACCESS_METHOD)
async def web_page_screenshot(
    ctx: dict, *, run_id: str | None = None, fetch: dict | None = None,
    _open: Any = None, _writer: Any = None, _ssrf: Any = None, **_: Any,
) -> dict:
    """``{"shots": [row]}`` — one stored full-page PNG of the page (see module docstring)."""
    from services.api.config_infra import (
        get_page_shot_allowed_hosts, get_page_shot_max_bytes, get_page_shot_settle_ms,
        get_page_shot_timeout_ms,
    )
    from ..specs.live_capabilities import validate_live_config

    started, outcome = time.monotonic(), "error"
    try:
        _, params = validate_live_config(ACCESS_METHOD, (fetch or {}).get("params"))
        inputs = ctx.get("inputs") or {}
        url = resolve_run_input(params["url"], inputs)
        filename = check_filename(resolve_run_input(params["filename"], inputs))
        allowed = get_page_shot_allowed_hosts()
        host = validate_page_url(url, allowed)
        tenant_id = ctx.get("tenant_id") or _resolve_run_chain(ctx)
        if not run_id or not tenant_id:
            raise PageShotError("no_store", f"{host}: lượt chạy chưa có kho tệp (thiếu run hoặc tenant).")
        await asyncio.to_thread(_ssrf or _ssrf_check, url)
        async with (_open or _open_browser)() as browser:
            shot = await _capture(browser, url, host, allowed, get_page_shot_timeout_ms(),
                                  get_page_shot_settle_ms())
        taken = len(shot["png"])
        shot["png"] = await asyncio.to_thread(fit_png, shot["png"], get_page_shot_max_bytes())
        if len(shot["png"]) != taken:
            logger.info("%s: %s shrunk %d → %d bytes (Jira attachment cap)", ACCESS_METHOD, host,
                        taken, len(shot["png"]))
        writer = _writer or _default_writer(ctx.get("store"), run_id, tenant_id)
        try:
            ref = await asyncio.to_thread(writer.upload_ref, name=filename, body=shot["png"],
                                          content_type="image/png")
        except Exception as exc:  # noqa: BLE001 - any store failure ⇒ one clear error
            logger.warning("web_page_screenshot: store failed (%s)", type(exc).__name__)
            raise PageShotError("no_store", f"{host}: không lưu được ảnh vào kho tệp.") from None
        row = {"name": filename[:-4], "ref": ref, "filename": filename,
               "size_bytes": len(shot["png"]), "sha256": hashlib.sha256(shot["png"]).hexdigest(),
               "url": url, "status": shot["status"], "title": shot["title"],
               "clipped": shot["clipped"]}
        outcome = "clipped" if shot["clipped"] else "ok"
        if ctx.get("store") is not None:
            activity_audit(ctx, ctx["store"], run_id=run_id, event_type=AUDIT_EVENT,
                           payload={"host": host, "status": shot["status"],
                                    "size_bytes": row["size_bytes"], "clipped": shot["clipped"]})
        logger.info("%s: %s → %d bytes (clipped=%s)", ACCESS_METHOD, host, row["size_bytes"],
                    shot["clipped"])
        return {"shots": [row]}
    except PageShotError as exc:
        outcome = exc.outcome
        raise
    finally:
        PAGE_SHOT_TOTAL.labels(outcome=outcome).inc()
        PAGE_SHOT_SECONDS.observe(time.monotonic() - started)


__all__ = [
    "ACCESS_METHOD", "FILENAME_PATTERN", "PageShotError", "check_filename", "fit_png", "host_allowed",
    "images_ok",
    "internal_host", "resolve_run_input", "route_decision", "take_png", "validate_page_url",
    "web_page_screenshot",
]
