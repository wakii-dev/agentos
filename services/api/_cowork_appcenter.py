"""App Center client for RAI Cowork releases (spec ``cowork-appcenter-distribution`` R-4/R-5).

App Center is the ONE source of "latest version + download link" for every platform;
AgentOS keeps no version list. This module is the only place that talks to it:

* every call goes through the shared outbound door
  ``services.runtime.tools.http_gateway.fetch`` (SSRF re-pin per hop, byte cap, redirect
  rejected) with ``allowed_hosts`` = ``trusted_hosts`` = the configured App Center host —
  the API is plain ``http`` on an internal range, the same posture as
  ``_kb_upload.fetch_link_document`` / ``mcp_actor_token_refresh._grant``;
* timeout + bounded retry with jittered exponential backoff (both calls are GETs);
* ``agentos_cowork_appcenter_requests_total{endpoint,outcome}`` and
  ``agentos_cowork_appcenter_request_seconds{endpoint}`` per call (closed label sets).

Fail-loud: a missing config is :class:`NotConfigured` (503), an unreachable source or a
wrong shape is :class:`SourceFailed` (503: the edge proxy replaces a 502 body with its own
page), never a stale or guessed number. The
download link is never cached, logged or used as a metric label.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any, TypeVar
from urllib.parse import parse_qs, urlsplit

from prometheus_client import Counter, Histogram

from . import cowork_appcenter_config

logger = logging.getLogger("agentos.api.cowork_appcenter")

T = TypeVar("T")

PLATFORMS: tuple[str, ...] = ("macos", "windows", "ios", "android")

LATEST_PATH = "/api/v1/version/latest"
#: App Center's own spelling ("dowload") — it is the real route, not a typo here.
LINK_PATH = "/api/v1/link/dowload/{version_id}"

TIMEOUT_S = 5.0
ATTEMPTS = 3
RETRY_BASE_DELAY_S = 0.3
RESPONSE_CAP_BYTES = 256 * 1024
#: Metadata cache (R-4): absorbs the 15-minute poll of many Cowork clients.
CACHE_TTL_S = 60.0
CACHE_MAX_ENTRIES = 256

#: Values sent to App Center when the client did not report its own (a local build).
BASELINE_VERSION = "0.0.0"
BASELINE_CODE = 0

_VERSION_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_SEMVER_RE = re.compile(r"^(\d{1,9})\.(\d{1,9})\.(\d{1,9})$")

ENDPOINTS = ("latest", "link")
OUTCOMES = ("ok", "http_error", "unreachable", "bad_shape", "rejected")

APPCENTER_REQUESTS = Counter(
    "agentos_cowork_appcenter_requests_total",
    "App Center calls for RAI Cowork releases, by endpoint and outcome",
    ["endpoint", "outcome"],
)
APPCENTER_SECONDS = Histogram(
    "agentos_cowork_appcenter_request_seconds",
    "Latency of App Center calls for RAI Cowork releases (all attempts)",
    ["endpoint"],
)


# ── Errors (code + HTTP status the route maps 1:1) ───────────────────────────


class CoworkReleaseError(Exception):
    code = "cowork_release_error"
    status = 500

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BadPlatform(CoworkReleaseError):
    code, status = "cowork_release_bad_platform", 400


class BadVersionId(CoworkReleaseError):
    code, status = "cowork_release_bad_version_id", 400


class NotConfigured(CoworkReleaseError):
    code, status = "cowork_release_not_configured", 503


class SourceFailed(CoworkReleaseError):
    code, status = "cowork_release_source_failed", 503


class LinkRejected(CoworkReleaseError):
    code, status = "cowork_release_link_rejected", 503


class VersionNotLatest(CoworkReleaseError):
    code, status = "cowork_release_version_not_latest", 409


# ── Config ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class AppCenterTarget:
    base_url: str
    app_id: str
    os_id: str
    platform: str


def resolve_target(platform: str) -> AppCenterTarget:
    """The App Center coordinates for ``platform`` or a typed refusal."""
    if platform not in PLATFORMS:
        raise BadPlatform(f"platform phải là một trong {', '.join(PLATFORMS)}")
    base_url = cowork_appcenter_config.get_cowork_appcenter_url()
    app_id = cowork_appcenter_config.get_cowork_appcenter_app_id()
    try:
        os_ids = cowork_appcenter_config.get_cowork_appcenter_os_ids()
    except ValueError as exc:
        logger.error("cowork releases: OsId config is malformed: %s", exc)
        raise NotConfigured("Cấu hình OsId của App Center bị lỗi") from exc
    if not base_url or not app_id:
        raise NotConfigured("Chưa cấu hình App Center cho môi trường này")
    if not base_url.startswith(("http://", "https://")):
        raise NotConfigured("Địa chỉ App Center không hợp lệ")
    os_id = os_ids.get(platform, "")
    if not os_id:
        raise NotConfigured(f"Chưa cấu hình OsId App Center cho {platform}")
    return AppCenterTarget(base_url, app_id, os_id, platform)


# ── Outbound GET (the one door + retry + metric) ─────────────────────────────


def _record(endpoint: str, outcome: str, started: float) -> None:
    try:
        APPCENTER_REQUESTS.labels(endpoint=endpoint, outcome=outcome).inc()
        APPCENTER_SECONDS.labels(endpoint=endpoint).observe(time.monotonic() - started)
    except Exception as exc:  # noqa: BLE001 - telemetry must never break the request
        logger.warning("cowork appcenter metric write failed: %s", exc)


async def _get_json(endpoint: str, url: str, params: dict[str, Any] | None,
                    parse: Callable[[Any], T]) -> T:
    """GET ``url``, hand the JSON body (``None`` when empty) to ``parse``, return its value.

    Transport faults and 5xx are retried (:data:`ATTEMPTS` calls, jittered backoff);
    a refusal by the gateway policy (ssrf/redirect/oversize) or a 4xx is final. Exactly
    one ``outcome`` is counted per call: ``ok`` only once ``parse`` accepted the body."""
    import httpx

    from services.runtime.activities.api_fetch import ApiFetchError
    from services.runtime.store_boot import jittered_delay
    from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch

    host = httpx.URL(url).host
    policy = HttpFetchPolicy(redirect="reject", allowed_hosts=frozenset({host}),
                             trusted_hosts=frozenset({host}))
    started = time.monotonic()
    delay, last = RETRY_BASE_DELAY_S, "unknown"
    async with httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_S),
                                 follow_redirects=False) as client:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                result = await fetch(client, "GET", url, cap=RESPONSE_CAP_BYTES,
                                     policy=policy, params=params,
                                     headers={"Accept": "application/json"})
            except ApiFetchError as exc:
                last = getattr(exc, "reason", "error")
                if last in ("ssrf", "redirect", "oversize"):
                    break
            else:
                status = result.status_code
                if 400 <= status < 500:
                    _record(endpoint, "http_error", started)
                    raise SourceFailed(f"App Center trả HTTP {status}")
                if status < 300:
                    return _accept(endpoint, result.body, parse, started)
                last = f"HTTP {status}"
            if attempt < ATTEMPTS:
                await asyncio.sleep(jittered_delay(delay))
                delay *= 2
    outcome = "http_error" if last.startswith("HTTP") else "unreachable"
    _record(endpoint, outcome, started)
    logger.warning("cowork appcenter %s failed: %s", endpoint, last)
    raise SourceFailed(f"Không gọi được App Center ({last})")


def _accept(endpoint: str, body: bytes, parse: Callable[[Any], T], started: float) -> T:
    try:
        data = json.loads(body) if body and body.strip() else None
    except ValueError:
        _record(endpoint, "bad_shape", started)
        raise SourceFailed("App Center trả dữ liệu không phải JSON") from None
    try:
        value = parse(data)
    except LinkRejected:
        _record(endpoint, "rejected", started)
        raise
    except SourceFailed:
        _record(endpoint, "bad_shape", started)
        raise
    _record(endpoint, "ok", started)
    return value


# ── Latest version (R-4) ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class LatestVersion:
    version_id: str
    version: str
    version_code: int
    release_notes: str
    is_latest: bool
    is_force: bool
    is_show_popup: bool


_cache: dict[tuple[str, str, str, int], tuple[float, LatestVersion | None]] = {}


def clear_cache() -> None:
    _cache.clear()


def _shape_error(message: str) -> SourceFailed:
    return SourceFailed(f"App Center trả sai cấu trúc: {message}")


def _as_bool(data: dict, key: str) -> bool:
    value = data.get(key, False)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise _shape_error(f"{key} không phải boolean")
    return value


def _parse_latest(data: Any) -> LatestVersion | None:
    """Validate App Center's answer field-by-field; ``None`` = no version published."""
    if data is None:
        return None
    if not isinstance(data, dict):
        raise _shape_error("không phải object")
    version_id = data.get("id")
    if version_id in (None, ""):
        return None
    if not isinstance(version_id, str) or not _VERSION_ID_RE.match(version_id):
        raise _shape_error("id không hợp lệ")
    name = data.get("versionName")
    if not isinstance(name, str) or not name.strip():
        raise _shape_error("versionName thiếu")
    code = data.get("versionCode")
    if isinstance(code, str) and code.strip().isdigit():
        code = int(code.strip())
    if isinstance(code, bool) or not isinstance(code, int) or code < 0:
        raise _shape_error("versionCode không phải số nguyên")
    notes = data.get("releaseNotes")
    if notes is not None and not isinstance(notes, str):
        raise _shape_error("releaseNotes không phải chuỗi")
    return LatestVersion(
        version_id=version_id, version=name.strip(), version_code=code,
        release_notes=notes or "", is_latest=_as_bool(data, "isLatest"),
        is_force=_as_bool(data, "isForce"), is_show_popup=_as_bool(data, "isShowPopup"),
    )


async def fetch_latest(target: AppCenterTarget, *, current_version: str | None,
                       current_code: int | None) -> LatestVersion | None:
    """App Center's latest version for ``target``, cached :data:`CACHE_TTL_S` seconds.

    The cache key carries the VersionName/VersionCode sent: App Center computes
    ``isLatest`` against them, so one client's answer must not be served to another."""
    sent_version = current_version or BASELINE_VERSION
    sent_code = current_code if current_code is not None else BASELINE_CODE
    key = (target.app_id, target.os_id, sent_version, sent_code)
    now = time.monotonic()
    hit = _cache.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    latest = await _get_json("latest", target.base_url + LATEST_PATH, {
        "VersionName": sent_version, "VersionCode": sent_code,
        "AppId": target.app_id, "OsId": target.os_id,
    }, _parse_latest)
    if len(_cache) >= CACHE_MAX_ENTRIES:
        for stale in [k for k, (exp, _) in _cache.items() if exp <= now] or [next(iter(_cache))]:
            _cache.pop(stale, None)
    _cache[key] = (now + CACHE_TTL_S, latest)
    return latest


def parse_semver(value: str) -> tuple[int, int, int] | None:
    match = _SEMVER_RE.match(value.strip()) if isinstance(value, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def update_available(latest: LatestVersion | None, *, current_version: str | None,
                     current_code: int | None) -> bool:
    """Deterministic (spec §3): build code wins; else MAJOR.MINOR.PATCH; else ``False``."""
    if latest is None:
        return False
    if current_code is not None:
        return latest.version_code > current_code
    if current_version:
        mine, theirs = parse_semver(current_version), parse_semver(latest.version)
        if mine is None:
            raise ValueError("current_version must be MAJOR.MINOR.PATCH")
        if theirs is None:
            raise _shape_error("versionName không theo MAJOR.MINOR.PATCH")
        return theirs > mine
    return False


def show_popup(latest: LatestVersion | None) -> bool:
    """Same rule as the mobile ``app_service`` package: ``!isLatest && isShowPopup``."""
    return latest is not None and (not latest.is_latest) and latest.is_show_popup


# ── Download link (R-5) ──────────────────────────────────────────────────────


def validate_version_id(version_id: str) -> str:
    if not isinstance(version_id, str) or not _VERSION_ID_RE.match(version_id):
        raise BadVersionId("version_id không hợp lệ")
    return version_id


def _https_allowed(url: str, hosts: frozenset[str]) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and parts.username is None and parts.password is None
            and port in (None, 443) and (parts.hostname or "") in hosts)


def check_link(url: Any, *, platform: str, hosts: frozenset[str]) -> str:
    """Accept only ``https://<allowlisted host>/…`` — or, on iOS, an ``itms-services``
    manifest link whose single ``url`` parameter is such an https URL."""
    if not isinstance(url, str) or not url or any(c.isspace() for c in url):
        raise LinkRejected("Link tải không hợp lệ")
    if _https_allowed(url, hosts):
        return url
    if platform == "ios":
        # Same shape the Cowork host re-checks (app_update_wire::download_link): no
        # host, no path, no fragment, exactly ``action`` + ``url`` once each.
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True)
        inner = query.get("url", [])
        if (parts.scheme == "itms-services" and not parts.netloc and parts.path in ("", "/")
                and not parts.fragment and set(query) == {"action", "url"}
                and query["action"] == ["download-manifest"]
                and len(inner) == 1 and _https_allowed(inner[0], hosts)):
            return url
    raise LinkRejected("Link tải trỏ tới nơi không được phép")


async def fetch_download_link(target: AppCenterTarget, version_id: str) -> str:
    """A fresh signed link for ``version_id`` (never cached, never logged).

    Only the CURRENT latest version of this environment's AppId/OsId is served:
    App Center's link endpoint is keyed by version id alone and has no auth, so
    without this check any signed-in user could mint a link to any app's build on
    the company App Center through this route (confused deputy). An older id — a
    release published since the client looked — is 409 so the client re-reads."""
    validate_version_id(version_id)
    hosts = cowork_appcenter_config.get_cowork_download_hosts()
    if not hosts:
        raise NotConfigured("Chưa cấu hình danh sách host tải cho môi trường này")
    latest = await fetch_latest(target, current_version=None, current_code=None)
    if latest is None or latest.version_id.lower() != version_id.lower():
        raise VersionNotLatest("Bản này không còn là bản mới nhất — tải lại để lấy bản mới")

    def _parse(data: Any) -> str:
        url = data.get("url") if isinstance(data, dict) else None
        return check_link(url, platform=target.platform, hosts=hosts)

    try:
        return await _get_json(
            "link", target.base_url + LINK_PATH.format(version_id=version_id), None, _parse)
    except LinkRejected:
        logger.warning("cowork appcenter link rejected (platform=%s version_id=%s)",
                       target.platform, version_id)
        raise


__all__ = [
    "AppCenterTarget", "BadPlatform", "BadVersionId", "CoworkReleaseError", "LatestVersion",
    "LinkRejected", "NotConfigured", "PLATFORMS", "SourceFailed", "VersionNotLatest", "check_link",
    "clear_cache",
    "fetch_download_link", "fetch_latest", "resolve_target", "show_popup", "update_available",
    "validate_version_id",
]
