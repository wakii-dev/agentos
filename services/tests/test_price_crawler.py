"""W5 T-5.1 — price-intelligence crawler unit tests.

Covers the lane contract:
  * MOCK adapter returns rows with the EXACT contract columns + is deterministic.
  * flag ``price_crawler_live`` OFF → the factory + activity use the MOCK adapter.
  * the live crawler's ToS allowlist REJECTS an un-approved host (never fetched).
  * per-host rate-limit + retry exponential-backoff+jitter are invoked (clock +
    sleep are mocked — no real wall-clock waits).
  * a robots.txt disallow is respected (the disallowed URL is NOT fetched).

All HTTP is faked via an injected ``client`` (no network); time is faked via the
injected ``clock`` + ``sleep`` seams on ``HttpPriceConnector``.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.price_crawler import (
    MockPriceConnector,
    PriceRecord,
    PriceTarget,
    PRICE_RECORD_COLUMNS,
    TargetNotAllowedError,
    get_price_connector,
)
from services.runtime.price_crawler.http_crawler import (
    HttpPriceConnector,
    _parse_price_number,
)


# ── Fakes ────────────────────────────────────────────────────────────────────
class _FakeResponse:
    def __init__(self, status_code=200, text="", url=""):
        self.status_code = status_code
        self.text = text
        self._url = url

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=None, response=self  # type: ignore[arg-type]
            )

    # httpx.HTTPStatusError reads .response.status_code via the response object.
    @property
    def response(self):
        return self


class _FakeClient:
    """Records every GET and returns scripted responses keyed by URL substring."""

    def __init__(self, routes: dict, default=None):
        self.routes = routes  # substring -> _FakeResponse | callable | Exception
        self.default = default or _FakeResponse(200, "")
        self.calls: list[str] = []

    async def get(self, url, **_kw):
        self.calls.append(url)
        for needle, resp in self.routes.items():
            if needle in url:
                if isinstance(resp, Exception):
                    raise resp
                if callable(resp):
                    return resp(url, len([c for c in self.calls if needle in c]))
                return resp
        return self.default

    async def aclose(self):
        return None


class _Clock:
    """A manual monotonic clock the connector reads; advanced by fake sleeps."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ── MOCK adapter ─────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_mock_adapter_returns_contract_columns():
    conn = MockPriceConnector()
    targets = [
        {"sku": "IPHONE15-128", "url": "https://tiki.vn/iphone-15", "competitor": "tiki"},
        {"sku": "SAMSUNG-S24", "url": "https://shopee.vn/s24"},
    ]
    records = await conn.fetch(targets)
    assert len(records) == 2
    for rec in records:
        d = rec.to_dict()
        # EXACT contract columns, no more no less.
        assert set(d.keys()) == set(PRICE_RECORD_COLUMNS)
        assert isinstance(d["sku"], str) and d["sku"]
        assert isinstance(d["price"], float) and d["price"] > 0
        assert d["currency"] == "VND"
        assert isinstance(d["url"], str)
        assert isinstance(d["fetched_at"], str) and d["fetched_at"]
    # competitor defaults to the URL host when omitted.
    assert records[1].competitor == "shopee.vn"


@pytest.mark.asyncio
async def test_mock_adapter_is_deterministic():
    targets = [{"sku": "X1", "url": "https://tiki.vn/x1", "competitor": "tiki"}]
    a = await MockPriceConnector().fetch(targets)
    b = await MockPriceConnector().fetch(targets)
    assert a[0].price == b[0].price  # same target → same price (no RNG/clock)


@pytest.mark.asyncio
async def test_mock_adapter_default_sample_when_no_targets():
    records = await MockPriceConnector().fetch([])
    assert records, "mock must return a deterministic sample when given no targets"
    for rec in records:
        assert set(rec.to_dict().keys()) == set(PRICE_RECORD_COLUMNS)


# ── factory + flag OFF → mock ────────────────────────────────────────────────
def test_factory_flag_off_returns_mock(monkeypatch):
    monkeypatch.delenv("AGENTOS_PRICE_CRAWLER_LIVE", raising=False)
    conn = get_price_connector()
    assert isinstance(conn, MockPriceConnector)
    assert conn.adapter_name == "mock"


def test_factory_flag_on_returns_live(monkeypatch):
    monkeypatch.setenv("AGENTOS_PRICE_CRAWLER_LIVE", "true")
    monkeypatch.setenv("AGENTOS_PRICE_CRAWLER_ALLOWLIST", "tiki.vn")
    conn = get_price_connector()
    assert isinstance(conn, HttpPriceConnector)
    assert conn.adapter_name == "live"


@pytest.mark.asyncio
async def test_activity_flag_off_uses_mock(monkeypatch):
    monkeypatch.delenv("AGENTOS_PRICE_CRAWLER_LIVE", raising=False)
    from services.runtime.activities.price import fetch_competitor_prices

    ctx = {"inputs": {"targets": [
        {"sku": "IPHONE15", "url": "https://tiki.vn/iphone", "competitor": "tiki"},
    ]}}
    out = await fetch_competitor_prices(ctx, run_id="r1")
    assert out["source"] == "mock"
    assert out["count"] == 1
    assert out["records"] == out["price_records"]
    row = out["records"][0]
    assert set(row.keys()) == set(PRICE_RECORD_COLUMNS)


# ── ToS allowlist rejects un-approved host ───────────────────────────────────
@pytest.mark.asyncio
async def test_allowlist_rejects_unapproved_host():
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        client=_FakeClient({}),  # never used: rejected before any GET
        sleep=_noop_sleep,
        clock=_Clock(),
    )
    with pytest.raises(TargetNotAllowedError):
        await conn.fetch([{"sku": "X", "url": "https://evil-not-approved.com/x"}])


@pytest.mark.asyncio
async def test_empty_allowlist_rejects_everything():
    conn = HttpPriceConnector(
        allowlist=[], client=_FakeClient({}), sleep=_noop_sleep, clock=_Clock())
    with pytest.raises(TargetNotAllowedError):
        await conn.fetch([{"sku": "X", "url": "https://tiki.vn/x"}])


@pytest.mark.asyncio
async def test_allowlist_allows_subdomain_of_approved():
    fake = _FakeClient({
        "/robots.txt": _FakeResponse(404, ""),
        "shop.tiki.vn/p": _FakeResponse(
            200, '<meta property="product:price:amount" content="1299000">'),
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"], client=fake, sleep=_noop_sleep, clock=_Clock())
    records = await conn.fetch([{"sku": "X", "url": "https://shop.tiki.vn/p"}])
    assert len(records) == 1 and records[0].price == 1299000.0


# ── per-host rate-limit invoked (clock/sleep mocked) ─────────────────────────
async def _noop_sleep(_seconds):
    return None


@pytest.mark.asyncio
async def test_rate_limit_sleeps_between_same_host_requests():
    clock = _Clock()
    slept: list[float] = []

    async def fake_sleep(seconds):
        slept.append(seconds)
        clock.t += seconds  # advance virtual time exactly by the wait

    fake = _FakeClient({
        "/robots.txt": _FakeResponse(404, ""),
        "tiki.vn/p": _FakeResponse(
            200, '<meta property="product:price:amount" content="100000">'),
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        rate_limit_per_host_s=2.0,
        client=fake,
        sleep=fake_sleep,
        clock=clock,
    )
    # Two requests to the SAME host back-to-back (clock does NOT advance on its own).
    await conn.fetch([
        {"sku": "A", "url": "https://tiki.vn/p1"},
        {"sku": "B", "url": "https://tiki.vn/p2"},
    ])
    # The second same-host request must have waited ~the rate-limit interval.
    assert any(abs(s - 2.0) < 1e-6 for s in slept), slept


# ── retry exponential backoff + jitter invoked ───────────────────────────────
@pytest.mark.asyncio
async def test_retry_backoff_with_jitter_invoked(monkeypatch):
    clock = _Clock()
    slept: list[float] = []

    async def fake_sleep(seconds):
        slept.append(seconds)
        clock.t += seconds

    # First two GETs to the product URL → transient 503; third → success.
    state = {"n": 0}

    def product_route(url, _count):
        state["n"] += 1
        if state["n"] <= 2:
            return _FakeResponse(503, "busy")
        return _FakeResponse(
            200, '<meta property="product:price:amount" content="500000">')

    fake = _FakeClient({
        "/robots.txt": _FakeResponse(404, ""),
        "tiki.vn/p": product_route,
    })
    # Deterministic jitter: full-jitter uses random.uniform(0, ceiling) → force max.
    monkeypatch.setattr(
        "services.runtime.price_crawler.http_crawler.random.uniform",
        lambda lo, hi: hi,
    )
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        rate_limit_per_host_s=0.0,  # isolate backoff sleeps from rate-limit sleeps
        max_retries=3,
        backoff_base_s=0.5,
        backoff_max_s=30.0,
        client=fake,
        sleep=fake_sleep,
        clock=clock,
    )
    records = await conn.fetch([{"sku": "A", "url": "https://tiki.vn/p"}])
    assert len(records) == 1 and records[0].price == 500000.0
    # Two retries → two backoff sleeps: 0.5·2^0=0.5 then 0.5·2^1=1.0 (full jitter=max).
    assert slept == [0.5, 1.0], slept


@pytest.mark.asyncio
async def test_retry_exhausted_skips_target_not_crash():
    fake = _FakeClient({
        "/robots.txt": _FakeResponse(404, ""),
        "tiki.vn/p": _FakeResponse(503, "always busy"),
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        rate_limit_per_host_s=0.0,
        max_retries=2,
        client=fake,
        sleep=_noop_sleep,
        clock=_Clock(),
    )
    # All attempts 503 → connector exhausts retries, the bad target is SKIPPED
    # (one bad page must not sink the batch), so an empty record list comes back.
    records = await conn.fetch([{"sku": "A", "url": "https://tiki.vn/p"}])
    assert records == []


# ── robots.txt disallow respected ────────────────────────────────────────────
@pytest.mark.asyncio
async def test_robots_disallow_respected():
    # naming-ignore: the robots.txt PROTOCOL directive below (map keep) is not one of
    # identifiers — renaming it makes the rule unparseable.
    robots_body = "User-agent: *\nDisallow: /private\n"  # naming-ignore: robots.txt directive
    product_resp = _FakeResponse(
        200, '<meta property="product:price:amount" content="999000">')
    fake = _FakeClient({
        "/robots.txt": _FakeResponse(200, robots_body),
        "tiki.vn/private/p": product_resp,
        "tiki.vn/public/p": product_resp,
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        respect_robots=True,
        rate_limit_per_host_s=0.0,
        client=fake,
        sleep=_noop_sleep,
        clock=_Clock(),
    )
    records = await conn.fetch([
        {"sku": "PRIV", "url": "https://tiki.vn/private/p"},   # disallowed → skipped
        {"sku": "PUB", "url": "https://tiki.vn/public/p"},     # allowed → fetched
    ])
    # Only the public (allowed) URL produced a record.
    assert [r.sku for r in records] == ["PUB"]
    # The disallowed URL was NEVER fetched (no GET to /private/p).
    assert not any("/private/p" in c for c in fake.calls)
    # robots.txt itself was fetched exactly once (cached per host).
    assert sum(1 for c in fake.calls if c.endswith("/robots.txt")) == 1


@pytest.mark.asyncio
async def test_robots_ignored_when_disabled():
    robots_body = "User-worker: *\nDisallow: /\n"  # disallow everything
    fake = _FakeClient({
        "/robots.txt": _FakeResponse(200, robots_body),
        "tiki.vn/p": _FakeResponse(
            200, '<meta property="product:price:amount" content="111000">'),
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        respect_robots=False,  # robots checking OFF → fetch despite Disallow: /
        rate_limit_per_host_s=0.0,
        client=fake,
        sleep=_noop_sleep,
        clock=_Clock(),
    )
    records = await conn.fetch([{"sku": "A", "url": "https://tiki.vn/p"}])
    assert len(records) == 1


# ── price parsing helper ─────────────────────────────────────────────────────
@pytest.mark.parametrize("raw,expected", [
    ("1.299.000", 1299000.0),
    ("1,299,000", 1299000.0),
    ("1299000", 1299000.0),
    ("1.299.000 ₫", 1299000.0),
    ("", None),
    ("abc", None),
])
def test_parse_price_number(raw, expected):
    assert _parse_price_number(raw) == expected


@pytest.mark.asyncio
async def test_live_extracts_jsonld_offers_price():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"Product","offers":{"@type":"Offer","price":"2490000",'
        '"priceCurrency":"VND"}}</script>'
    )
    fake = _FakeClient({
        "/robots.txt": _FakeResponse(404, ""),
        "tiki.vn/p": _FakeResponse(200, html),
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"], rate_limit_per_host_s=0.0,
        client=fake, sleep=_noop_sleep, clock=_Clock())
    records = await conn.fetch([{"sku": "A", "url": "https://tiki.vn/p"}])
    assert records[0].price == 2490000.0


# ── Temporal-worker nested inputs + fetch-op-block target resolution ─────────
@pytest.mark.asyncio
async def test_activity_temporal_nested_inputs_path():
    import json as _json
    from services.runtime.activities.price import (
        fetch_competitor_prices, _resolve_tenant)

    ctx = {"inputs": {"_inputs": {
        "targets": [{"sku": "S1", "url": "https://tiki.vn/s1", "competitor": "tiki"}],
        "_run_chain": "fptshop",
    }}}
    assert _resolve_tenant(ctx) == "fptshop"
    out = await fetch_competitor_prices(ctx, run_id="r9")
    _json.dumps(out)  # result must be JSON-safe for the Temporal activity boundary
    assert out["count"] == 1 and out["source"] == "mock"


def test_resolve_targets_from_config_fetch_block():
    from services.runtime.activities.price import _resolve_targets

    inputs = {"config": {"fetch": {"params": {"targets": [
        {"sku": "S2", "url": "https://tiki.vn/s2"}]}}}}
    assert len(_resolve_targets(inputs, {})) == 1


@pytest.mark.asyncio
async def test_robots_fetch_failure_fails_open():
    import httpx
    fake = _FakeClient({
        "/robots.txt": httpx.ConnectError("boom"),  # robots unreachable
        "tiki.vn/p": _FakeResponse(
            200, '<meta property="product:price:amount" content="777000">'),
    })
    conn = HttpPriceConnector(
        allowlist=["tiki.vn"], respect_robots=True, rate_limit_per_host_s=0.0,
        client=fake, sleep=_noop_sleep, clock=_Clock())
    records = await conn.fetch([{"sku": "A", "url": "https://tiki.vn/p"}])
    # robots unreachable → fail-open (allow) per the robots spec → product fetched.
    assert len(records) == 1 and records[0].price == 777000.0


# ── activity-level allowlist rejection surfaces (non-retryable) ──────────────
@pytest.mark.asyncio
async def test_activity_live_rejects_unapproved(monkeypatch):
    monkeypatch.setenv("AGENTOS_PRICE_CRAWLER_LIVE", "true")
    monkeypatch.setenv("AGENTOS_PRICE_CRAWLER_ALLOWLIST", "tiki.vn")
    from services.runtime.activities.price import fetch_competitor_prices

    ctx = {"inputs": {"targets": [
        {"sku": "X", "url": "https://not-approved.example/x"},
    ]}}
    with pytest.raises(TargetNotAllowedError):
        await fetch_competitor_prices(ctx, run_id="r1")


# ── SSRF/redirect guard: a redirect hop OFF the allowlist is blocked ─────────
@pytest.mark.asyncio
async def test_redirect_to_offsite_host_is_blocked():
    """An open-redirect on an APPROVED host must not escape the ToS allowlist:
    the owned client's per-request hook rejects the off-allowlist hop and the
    evil host never receives a request (real httpx redirect machinery via
    MockTransport — not a fake client)."""
    import httpx

    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "tiki.vn":
            # Open redirect on the approved host → an internal/off-list target.
            return httpx.Response(302, headers={"Location": "http://evil.internal/x"})
        return httpx.Response(
            200, text='<meta property="product:price:amount" content="1">')

    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        rate_limit_per_host_s=0.0,
        respect_robots=False,
        transport=httpx.MockTransport(handler),
        sleep=_noop_sleep,
        clock=_Clock(),
    )
    try:
        with pytest.raises(TargetNotAllowedError):
            await conn.fetch([{"sku": "X", "url": "https://tiki.vn/redirect-me"}])
    finally:
        await conn.aclose()
    # The off-allowlist hop was blocked BEFORE any request reached it.
    assert "evil.internal" not in seen_hosts


@pytest.mark.asyncio
async def test_non_http_scheme_is_blocked():
    """The guard also rejects non-http(s) schemes on the owned client."""
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(200, text="")

    conn = HttpPriceConnector(
        allowlist=["tiki.vn"],
        rate_limit_per_host_s=0.0,
        respect_robots=False,
        transport=httpx.MockTransport(handler),
        sleep=_noop_sleep,
        clock=_Clock(),
    )
    req = httpx.Request("GET", "ftp://tiki.vn/file")
    with pytest.raises(TargetNotAllowedError):
        await conn._assert_request_allowed(req)
    await conn.aclose()


# ── run-path wiring: resolve_price_fetch_data threads rows into fetch_data ───
@pytest.mark.asyncio
async def test_resolver_threads_mock_rows_into_fetch_data(monkeypatch):
    """The run_skill_spec wiring (correction ④): An Dò Giá's fetch op gets its
    ``fetch_data[op_id]`` frame from the crawl activity (mock while the flag is
    OFF) — without it a real run fail-closes on FetchNotAvailable."""
    monkeypatch.delenv("AGENTOS_PRICE_CRAWLER_LIVE", raising=False)
    from services.runtime.activities.price import resolve_price_fetch_data
    from services.runtime.workers.bootstrap_price_intel import (
        COMPETITOR_PRICES_TABLE, FETCH_PRICES_SPEC)

    inputs = {"_inputs": {
        "targets": [{"sku": "S1", "url": "https://tiki.vn/s1", "competitor": "tiki"}],
        "_run_chain": "fptshop",
    }}
    fetch = await resolve_price_fetch_data(
        FETCH_PRICES_SPEC, {}, run_id="r1", task_id="t1", inputs=inputs, store=None)
    frame = fetch["fetch_data"][COMPETITOR_PRICES_TABLE]
    assert list(frame.columns) == list(PRICE_RECORD_COLUMNS)
    assert frame.iloc[0]["sku"] == "S1"


@pytest.mark.asyncio
async def test_resolver_noop_without_price_fetch_op():
    from services.runtime.activities.price import resolve_price_fetch_data

    spec = {"operations": [{"id": "x", "kind": "merge", "params": {}}]}
    out = await resolve_price_fetch_data(
        spec, {"fetch_data": {"y": 1}}, run_id="r", task_id="t", inputs={}, store=None)
    assert out == {"fetch_data": {"y": 1}}


@pytest.mark.asyncio
async def test_resolver_leaves_already_supplied_op_untouched():
    """A fixture snapshot (trial) wins — the resolver never re-crawls it."""
    from services.runtime.activities.price import resolve_price_fetch_data
    from services.runtime.workers.bootstrap_price_intel import (
        COMPETITOR_PRICES_TABLE, FETCH_PRICES_SPEC)

    sentinel = object()
    out = await resolve_price_fetch_data(
        FETCH_PRICES_SPEC, {"fetch_data": {COMPETITOR_PRICES_TABLE: sentinel}},
        run_id="r", task_id="t", inputs={}, store=None)
    assert out["fetch_data"][COMPETITOR_PRICES_TABLE] is sentinel
