"""Shared SSRF-pinned, byte-bounded HTTP transport with explicit redirect policy."""
from __future__ import annotations

from dataclasses import dataclass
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


async def fetch(
    client: Any, method: str, raw_url: str, *, cap: int,
    policy: HttpFetchPolicy = HttpFetchPolicy(), headers: dict[str, str] | None = None,
    params: Any = None, json_body: Any = None, data: Any = None, auth: Any = None,
) -> HttpFetchResult:
    """Fetch a URL, validating and re-pinning every redirect hop."""
    import httpx
    from services.runtime.activities.api_fetch import (
        ApiFetchError, _safe_url, ssrf_check_internal_url, ssrf_check_url,
    )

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
        trusted = u.host in policy.trusted_hosts
        ip = (ssrf_check_internal_url(current) if trusted
              else ssrf_check_url(current, allow_public_http=policy.redirect == "follow_public"))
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
                )
        except httpx.HTTPError as exc:
            raise ApiFetchError(f"Lỗi gọi API {_safe_url(current)}: {exc}") from exc
    raise ApiFetchError(f"Redirect vượt giới hạn {policy.max_hops} hop.", reason="redirect")


__all__ = ["HttpFetchPolicy", "HttpFetchResult", "fetch"]
