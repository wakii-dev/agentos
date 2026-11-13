"""Shared SSRF-pinned, byte-bounded HTTP transport with explicit redirect policy."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urljoin


@dataclass(frozen=True)
class HttpFetchPolicy:
    redirect: Literal["reject", "follow_public"] = "reject"
    max_hops: int = 3
    allowed_hosts: frozenset[str] | None = None
    #: Hosts an OPERATOR has allowlisted as internal (in-cluster service, Kong
    #: route, on-prem system). For these — and only these — a private/ULA address
    #: and plain ``http`` are accepted (``api_fetch.ssrf_check_internal_url``);
    #: loopback, link-local/metadata, reserved and multicast stay blocked for
    #: everyone. Empty by default ⇒ no existing caller changes behaviour.
    #: Narrower than ``allowed_hosts`` (which RESTRICTS which hosts may be reached);
    #: this one RELAXES the address classes a listed host may resolve to, so the two
    #: are independent and may be combined.
    trusted_hosts: frozenset[str] = frozenset()


@dataclass(frozen=True)
class HttpFetchResult:
    """One completed fetch. Carries the FINAL response's ``content_type`` + resolved
    ``final_url`` (after any followed redirect) so a caller can classify by the
    authoritative server signal, not just the request URL's extension — the
    ``(đuôi → content-type → sniff)`` order the ingestion classifier documents. The
    api path only reads ``status_code``/``body`` (a redirect is rejected there, so the
    final url == the request url), so these extra fields are additive."""

    status_code: int
    body: bytes
    content_type: str | None = None
    final_url: str | None = None
    #: The final response's headers (a refusal's ``x-authz-reason``, #1806). Kept out of
    #: ``repr``/equality: they may carry a cookie and are not part of the result's value.
    headers: Mapping[str, str] = field(default_factory=dict, repr=False, compare=False)


#: Dedicated resolver threads — NOT the loop's default executor: ``asyncio.run`` (the
#: sync callers' bridge, e.g. ``rerank_adapters._run_sync``) joins its default executor
#: on exit, which would wait out a hung ``getaddrinfo`` and undo the budget below. A
#: queued resolution is cancelled with its awaiting future, so a saturated pool still
#: fails within the budget instead of piling up.
_RESOLVER = ThreadPoolExecutor(max_workers=8, thread_name_prefix="http-gw-resolve")


def _connect_budget_s(client: Any) -> float | None:
    """The caller's CONNECT budget, read off the httpx client (``None`` ⇒ unbounded).

    Name resolution belongs to that budget: a plain httpx call resolves inside
    ``connect`` (httpcore wraps ``connect_tcp`` — getaddrinfo included — in the connect
    timeout), so pinning the IP ourselves must not silently take it out of the budget."""
    timeout = getattr(client, "timeout", None)
    return getattr(timeout, "connect", None)


async def _resolve_pinned(client: Any, url: str, *, trusted: bool,
                          allow_public_http: bool) -> str:
    """Resolve + vet ``url``'s host OFF the event loop, bounded by the connect budget.

    ``ssrf_check_*`` call blocking ``socket.getaddrinfo``; glibc's stub resolver retries
    for ~5 s per query across every ``ndots`` search suffix, so a dropped DNS packet
    stalls it for 20 s+. Run inline it (a) blocks whatever loop awaits ``fetch`` — the
    API's own loop for an async route — and (b) escapes the caller's timeout. A budget
    overrun raises ``ApiFetchError`` *from* ``httpx.ConnectTimeout``, so every caller
    classifies it exactly like the connect timeout plain httpx would have raised."""
    import httpx
    from services.runtime.activities.api_fetch import (
        ApiFetchError, _safe_url, ssrf_check_internal_url, ssrf_check_url,
    )

    def _check() -> str:
        refuse_external_zone(url)
        if trusted:
            return ssrf_check_internal_url(url)
        return ssrf_check_url(url, allow_public_http=allow_public_http)

    budget = _connect_budget_s(client)
    try:
        return await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(_RESOLVER, _check), timeout=budget)
    except TimeoutError:
        cause = httpx.ConnectTimeout(f"name resolution exceeded the {budget}s connect budget")
        raise ApiFetchError(f"Lỗi gọi API {_safe_url(url)}: {cause}") from cause


def refuse_external_zone(url: str) -> None:
    """R-12 (spec mcp-external-gateway): a vendor SaaS host (the external-zone registry,
    ``external_zone_hosts``) is reached ONLY through the external MCP gateway — never by a
    direct fetch, which would skip its egress guard, approval and token vault. Checked on
    every hop (a redirect cannot land on a vendor either), before any DNS lookup."""
    import httpx
    from services.runtime.activities.api_fetch import ApiFetchError

    from .external_zone_hosts import is_external_host

    host = httpx.URL(url).host
    if is_external_host(host):
        raise ApiFetchError(
            f"Host {host!r} thuộc vùng ngoài (hãng SaaS) — chỉ gọi qua cổng MCP ngoài, "
            "không gọi trực tiếp.", reason="ssrf")


async def fetch(
    client: Any, method: str, raw_url: str, *, cap: int,
    policy: HttpFetchPolicy = HttpFetchPolicy(), headers: dict[str, str] | None = None,
    params: Any = None, json_body: Any = None, data: Any = None, auth: Any = None,
) -> HttpFetchResult:
    """Fetch a URL, validating and re-pinning every redirect hop."""
    import httpx
    from services.runtime.activities.api_fetch import ApiFetchError, _safe_url

    current = raw_url
    seen: set[str] = set()
    request_headers = dict(headers or {})
    for hop in range(policy.max_hops + 1):
        if current in seen:
            raise ApiFetchError("Vòng lặp chuyển hướng bị chặn.", reason="redirect")
        seen.add(current)
        u = httpx.URL(current)
        if policy.allowed_hosts is not None and u.host not in policy.allowed_hosts:
            raise ApiFetchError(f"Host {u.host!r} không nằm trong allowlist.", reason="ssrf")
        ip = await _resolve_pinned(client, current, trusted=u.host in policy.trusted_hosts,
                                   allow_public_http=policy.redirect == "follow_public")
        target = u.copy_with(host=ip)
        hdrs = {**request_headers, "Host": u.host}
        try:
            async with client.stream(
                method, target, headers=hdrs, params=params, json=json_body, data=data,
                auth=auth, extensions={"sni_hostname": u.host},
            ) as response:
                if 300 <= response.status_code < 400:
                    if policy.redirect == "reject":
                        raise ApiFetchError(f"API chuyển hướng ({response.status_code}) — bị chặn ({_safe_url(current)}).", reason="redirect")
                    location = response.headers.get("location")
                    if not location:
                        raise ApiFetchError("Redirect thiếu Location.", reason="redirect")
                    if hop >= policy.max_hops:
                        raise ApiFetchError(f"Redirect vượt giới hạn {policy.max_hops} hop.", reason="redirect")
                    nxt = urljoin(current, location)
                    next_url = httpx.URL(nxt)
                    if u.scheme == "https" and next_url.scheme != "https":
                        raise ApiFetchError("HTTPS downgrade redirect bị chặn.", reason="redirect")
                    if (u.scheme, u.host, u.port) != (next_url.scheme, next_url.host, next_url.port):
                        request_headers = {
                            k: v for k, v in request_headers.items()
                            if k.lower() not in {"authorization", "proxy-authorization", "cookie"}
                        }
                        auth = None
                    current = nxt
                    params = None
                    json_body = data = None
                    method = "GET" if response.status_code in (301, 302, 303) else method
                    continue
                # F-3 (by-construct): a plaintext http hop is tolerated ONLY to obtain a
                # redirect to https — a NON-redirect http response is refused HERE, before
                # ``aiter_bytes`` below, so a document body is NEVER read over plaintext.
                # Credentials were already dropped on the scheme/origin change above, so
                # nothing sensitive rode the http request either (only the request line +
                # non-credential headers, unavoidable to fetch the redirect at all).
                if u.scheme != "https" and policy.redirect == "follow_public":
                    raise ApiFetchError("URL tài liệu cuối phải dùng HTTPS.", reason="redirect")
                total = 0
                chunks: list[bytes] = []
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > cap:
                        raise ApiFetchError(f"Response vượt giới hạn {cap} bytes.", reason="oversize")
                    chunks.append(chunk)
                return HttpFetchResult(
                    status_code=response.status_code,
                    body=b"".join(chunks),
                    content_type=response.headers.get("content-type"),
                    final_url=current,
                    headers=response.headers,
                )
        except httpx.HTTPError as exc:
            raise ApiFetchError(f"Lỗi gọi API {_safe_url(current)}: {exc}") from exc
    raise ApiFetchError(f"Redirect vượt giới hạn {policy.max_hops} hop.", reason="redirect")


__all__ = ["HttpFetchPolicy", "HttpFetchResult", "fetch", "refuse_external_zone"]
