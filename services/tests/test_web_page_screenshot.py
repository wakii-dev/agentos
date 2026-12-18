"""GitLab #2895 — live capability ``web_page_screenshot`` (a public page → a full-page PNG).

Offline: no browser, no network, no object store. The pure decisions (URL rule, request guard)
are called directly; the activity runs on fake browser / writer objects injected through its
seams; the golden double (``_golden_fake_web_shot``) is driven the way the golden engine does.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.runtime.activities import REGISTRY
from services.runtime.activities import web_page_screenshot as wps
from services.runtime.replay.screenshot import MAX_SCREENSHOT_BYTES, TABLE_COLUMNS
from services.runtime.specs.live_capabilities import (
    FetchConfigError, live_capability, validate_live_config,
)
from services.tests._golden_fake_web_shot import WebShotStore, live_shot_ops

ALLOWED = ("fptshop.com.vn",)
PAGE = "https://fptshop.com.vn/dien-thoai/mock-product"
LIB = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs" / "library-report.json"


def run(coro):
    return asyncio.run(coro)


# ── URL rule ─────────────────────────────────────────────────────────────────


def test_valid_url_and_suffix_match():
    assert wps.validate_page_url(PAGE, ALLOWED) == "fptshop.com.vn"
    assert wps.validate_page_url("https://ci-estore-v2.fptshop.com.vn/p?x=1", ALLOWED) \
        == "ci-estore-v2.fptshop.com.vn"
    assert wps.host_allowed("www.fptshop.com.vn", ALLOWED)
    assert not wps.host_allowed("evilfptshop.com.vn", ALLOWED)
    assert not wps.host_allowed("fptshop.com.vn.evil.test", ALLOWED)


@pytest.mark.parametrize("url,outcome", [
    ("http://fptshop.com.vn/a", "invalid"),
    ("ftp://fptshop.com.vn/a", "invalid"),
    ("https://user:pw@fptshop.com.vn/a", "invalid"),
    ("https://fptshop.com.vn:8443/a", "invalid"),
    ("", "invalid"),
    (None, "invalid"),
    ("https://example.com/a", "host_not_allowed"),
    ("https://127.0.0.1/a", "ssrf"),
    ("https://10.1.2.3/a", "ssrf"),
    ("https://169.254.169.254/latest", "ssrf"),
    ("https://[::1]/a", "ssrf"),
    ("https://2130706433/a", "ssrf"),
    ("https://localhost/a", "ssrf"),
    ("https://agentos-api.agentos.svc.cluster.local/a", "ssrf"),
])
def test_bad_urls_are_refused(url, outcome):
    with pytest.raises(wps.PageShotError) as err:
        wps.validate_page_url(url, ALLOWED)
    assert err.value.outcome == outcome


def test_empty_allowlist_refuses_everything():
    with pytest.raises(wps.PageShotError) as err:
        wps.validate_page_url(PAGE, ())
    assert err.value.outcome == "host_not_allowed"


@pytest.mark.parametrize("name,ok", [
    ("product-page.png", True), ("a.png", True), ("page_1.2-x.png", True),
    ("Product.png", False), ("../x.png", False), ("a.jpg", False), ("-a.png", False),
    ("a" * 90 + ".png", False), (None, False),
])
def test_filename_rule(name, ok):
    if ok:
        assert wps.check_filename(name) == name
    else:
        with pytest.raises(wps.PageShotError):
            wps.check_filename(name)


def test_run_input_token_is_read_from_the_step_inputs():
    assert wps.resolve_run_input("${page_url}", {"page_url": PAGE}) == PAGE
    assert wps.resolve_run_input("${page_url}", {"_inputs": {"page_url": PAGE}}) == PAGE
    assert wps.resolve_run_input(PAGE, {"page_url": "x"}) == PAGE
    assert wps.resolve_run_input("${missing}", {}) is None


# ── request guard (pure) ─────────────────────────────────────────────────────


@pytest.mark.parametrize("url,main,allow,reason", [
    ("https://fptshop.com.vn/a", True, True, ""),
    ("https://cdn.example.com/a.js", False, True, ""),          # public sub-resource
    ("https://cdn.example.com/a", True, False, "off_allowlist"),  # main-frame redirect off the list
    ("https://www.fptshop.com.vn/a", True, True, ""),
    ("file:///etc/passwd", False, False, "scheme"),
    ("data:text/html,x", False, False, "scheme"),
    ("chrome://gpu", True, False, "scheme"),
    ("http://127.0.0.1:8080/x", False, False, "internal"),
    ("https://10.0.0.5/x", False, False, "internal"),
    ("https://[::1]/x", False, False, "internal"),
    ("http://localhost/x", False, False, "internal"),
    ("http://svc.agentos.svc/x", False, False, "internal"),
    ("http://db.agentos.svc.cluster.local/x", False, False, "internal"),
    ("http://metadata.internal/x", False, False, "internal"),
    ("http://printer.local/x", False, False, "internal"),
])
def test_route_decision(url, main, allow, reason):
    assert wps.route_decision(url, main_frame_nav=main, allowed=ALLOWED) == (allow, reason)


# ── fakes ────────────────────────────────────────────────────────────────────


class FakeResponse:
    def __init__(self, status):
        self.status = status


class FakePage:
    def __init__(self, *, status=200, shots=(b"PNG-FULL",), goto_error=None, title="Mock title",
                 images=(10, 0)):
        self.status, self.shots, self.goto_error, self._title = status, list(shots), goto_error, title
        self.images = images
        self.hid_overlays = False
        self.taken: list[bool] = []
        self.routed = None

    async def evaluate(self, script):
        if "naturalWidth" in script:
            return list(self.images)
        assert "position" in script and "fixed" in script and "display" in script
        self.hid_overlays = True
        return 3

    async def route(self, pattern, handler):
        self.routed = (pattern, handler)

    async def goto(self, url, wait_until=None, timeout=None):
        assert wait_until == "domcontentloaded" and timeout
        if self.goto_error:
            raise self.goto_error
        return FakeResponse(self.status)

    async def wait_for_timeout(self, ms):
        return None

    async def screenshot(self, *, full_page, type="png"):
        self.taken.append(full_page)
        return self.shots.pop(0)

    async def title(self):
        return self._title


class FakeBrowser:
    def __init__(self, page):
        self.page, self.contexts, self.kwargs = page, [], None

    async def new_context(self, **kwargs):
        self.kwargs = kwargs
        browser = self

        class Ctx:
            closed = False

            async def new_page(self):
                return browser.page

            async def close(self):
                Ctx.closed = True

        self.contexts.append(Ctx)
        return Ctx()


class FakeWriter:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def upload_ref(self, *, name, body, content_type):
        if self.fail:
            raise RuntimeError("s3 down secret-key-123")
        self.calls.append((name, len(body), content_type))
        return f"minio://agentos-artifacts/tenants/fptshop/runs/r1/browser/abc-{name}"


def opener(browser):
    state = {"closed": False}

    class CM:
        async def __aenter__(self_inner):
            return browser

        async def __aexit__(self_inner, *a):
            state["closed"] = True

    return (lambda: CM()), state


def call(page, *, writer=None, url=PAGE, filename="product-page.png", ssrf=None, tenant="fptshop"):
    browser = FakeBrowser(page)
    open_, state = opener(browser)
    ctx = {"tenant_id": tenant, "inputs": {}, "store": None}
    fetch = {"params": {"url": url, "filename": filename}}
    return browser, state, run(wps.web_page_screenshot(
        ctx, run_id="r1", fetch=fetch, _open=open_, _writer=writer or FakeWriter(),
        _ssrf=ssrf or (lambda u: None)))


# ── activity ─────────────────────────────────────────────────────────────────


def test_success_row_and_context_policy():
    page = FakePage()
    writer = FakeWriter()
    browser, state, result = call(page, writer=writer)
    (row,) = result["shots"]
    assert row["name"] == "product-page" and row["filename"] == "product-page.png"
    assert row["ref"].startswith("minio://") and "/tenants/fptshop/runs/r1/" in row["ref"]
    assert row["size_bytes"] == len(b"PNG-FULL") and len(row["sha256"]) == 64
    assert (row["url"], row["status"], row["title"], row["clipped"]) == (PAGE, 200, "Mock title", False)
    assert set(TABLE_COLUMNS) <= set(row)
    assert page.taken == [True] and page.routed[0] == "**/*"
    assert page.hid_overlays  # #3063: the site's popups are hidden before the shot
    assert browser.kwargs["viewport"] == {"width": 1366, "height": 900}
    assert writer.calls == [("product-page.png", 8, "image/png")]
    assert state["closed"] and browser.contexts[0].closed


def test_oversize_full_page_is_retaken_as_viewport_and_marked_clipped():
    big = b"x" * (MAX_SCREENSHOT_BYTES + 1)
    page = FakePage(shots=(big, b"small"))
    _, _, result = call(page)
    assert page.taken == [True, False]
    assert result["shots"][0]["clipped"] is True and result["shots"][0]["size_bytes"] == 5


def test_oversize_even_clipped_fails():
    big = b"x" * (MAX_SCREENSHOT_BYTES + 1)
    with pytest.raises(wps.PageShotError) as err:
        call(FakePage(shots=(big, big)))
    assert err.value.outcome == "too_large"


def test_a_page_whose_pictures_did_not_load_fails_loud_and_takes_no_shot():
    """#3014 (FADS-53464): cdn2.fptshop.com.vn did not resolve in the cluster, every picture was a
    grey box, and the AI 'found' a missing icon on that capture. Such a shot must never reach it."""
    page = FakePage(images=(40, 31))
    with pytest.raises(wps.PageShotError) as err:
        call(page)
    assert err.value.outcome == "incomplete" and "31/40" in str(err.value)
    assert page.taken == []


def test_the_overlay_rule_stays_on_for_a_popup_the_site_opens_later():
    """#3113 (FADS-53672): the location prompt opens 2-4 s after load, after the one-time pass at the
    2.5 s settle, and covered the shot. The rule is kept on by an observer that re-applies it on every
    DOM / class / style change and is disconnected while it runs (its own style edits never loop).
    Measured on EKS (/gio-hang, homepage): prompt still visible 5 s later with the one-time pass, gone
    with the observer, page height unchanged."""
    js = wps._HIDE_OVERLAYS_JS
    assert "new MutationObserver" in js and "subtree: true" in js and "attributes: true" in js
    callback = js.split("new MutationObserver(")[1].split("});")[0]
    assert callback.index("obs.disconnect()") < callback.index("hide()") < callback.index("obs.observe(")
    assert js.rstrip().endswith("const n = hide(); obs.observe(document.documentElement, opts); return n; }")


@pytest.mark.parametrize(("total", "broken", "ok"), [
    (40, 31, False), (40, 12, True), (40, 13, False), (4, 4, True), (0, 0, True)])
def test_images_ok_threshold(total, broken, ok):
    assert wps.images_ok(total, broken) is ok


def _noisy_png(w: int, h: int) -> bytes:
    import io
    import random

    from PIL import Image

    rnd = random.Random(7)
    img = Image.frombytes("RGB", (w, h), bytes(rnd.randrange(256) for _ in range(w * h * 3)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_fit_png_shrinks_a_shot_over_the_attachment_cap_and_keeps_it_a_png():
    """FADS-53464: an 840 KB full-page PNG was refused by the MCP gateway (413) when W1-02
    attached it to Jira. The stored shot must fit the cap; a small one is left as it is."""
    from PIL import Image
    import io

    body = _noisy_png(900, 700)
    assert len(body) > 300_000
    out = wps.fit_png(body, 300_000)
    assert len(out) <= 300_000 and out[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(out)) as img:
        assert img.width <= 900 and abs(img.width / img.height - 900 / 700) < 0.02
    assert wps.fit_png(b"small", 300_000) == b"small"


def test_fit_png_that_cannot_fit_is_too_large_not_truncated():
    with pytest.raises(wps.PageShotError) as err:
        wps.fit_png(_noisy_png(500, 500), 1_000)
    assert err.value.outcome == "too_large"


def test_the_stored_shot_is_fitted_to_the_configured_cap(monkeypatch):
    monkeypatch.setenv("AGENTOS_PAGE_SHOT_MAX_BYTES", "300000")
    body = _noisy_png(900, 700)
    writer = FakeWriter()
    _, _, result = call(FakePage(shots=(body,)), writer=writer)
    assert result["shots"][0]["size_bytes"] <= 300_000 and writer.calls[0][1] <= 300_000


@pytest.mark.parametrize("status", [400, 404, 500])
def test_http_status_from_400_raises_and_closes_browser(status):
    browser = FakeBrowser(FakePage(status=status))
    open_, state = opener(browser)
    with pytest.raises(wps.PageShotError) as err:
        run(wps.web_page_screenshot({"tenant_id": "t", "inputs": {}}, run_id="r1",
                                    fetch={"params": {"url": PAGE, "filename": "a.png"}},
                                    _open=open_, _writer=FakeWriter(), _ssrf=lambda u: None))
    assert err.value.outcome == "http_status" and str(status) in str(err.value)
    assert "fptshop.com.vn" in str(err.value) and "mock-product" not in str(err.value)
    assert state["closed"]


def test_timeout_and_blocked_navigation_are_distinct_errors():
    class PwTimeoutError(Exception):
        pass

    with pytest.raises(wps.PageShotError) as err:
        call(FakePage(goto_error=PwTimeoutError("Timeout 40000ms exceeded")))
    assert err.value.outcome == "timeout"

    page = FakePage(goto_error=RuntimeError("net::ERR_BLOCKED_BY_CLIENT"))
    orig_route = page.route

    async def route(pattern, handler):
        await orig_route(pattern, handler)

    page.route = route
    # the guard records a refused main-frame navigation; goto then fails → "blocked"

    async def goto(url, wait_until=None, timeout=None):
        class Req:
            url = "https://evil.example.com/x"
            frame = type("F", (), {"parent_frame": None})()

            def is_navigation_request(self):
                return True

        class Route:
            request = Req()
            aborted = None

            async def abort(self, why):
                Route.aborted = why

            async def continue_(self):
                raise AssertionError("must not continue")

        await page.routed[1](Route())
        assert Route.aborted == "blockedbyclient"
        raise RuntimeError("net::ERR_BLOCKED_BY_CLIENT")

    page.goto = goto
    with pytest.raises(wps.PageShotError) as err:
        call(page)
    assert err.value.outcome == "blocked"


def test_empty_png_and_store_failure_and_ssrf_and_bad_input_raise():
    with pytest.raises(wps.PageShotError) as err:
        call(FakePage(shots=(b"",)))
    assert err.value.outcome == "empty"
    with pytest.raises(wps.PageShotError) as err:
        call(FakePage(), writer=FakeWriter(fail=True))
    assert err.value.outcome == "no_store" and "secret-key" not in str(err.value)

    def deny(u):
        raise wps.PageShotError("ssrf", "fptshop.com.vn: nội bộ")

    with pytest.raises(wps.PageShotError) as err:
        call(FakePage(), ssrf=deny)
    assert err.value.outcome == "ssrf"
    for bad in ({"url": "http://fptshop.com.vn/a"}, {"url": "https://example.com/a"},
                {"filename": "X.png"}):
        with pytest.raises(wps.PageShotError):
            call(FakePage(), **bad)
    with pytest.raises(wps.PageShotError) as err:
        call(FakePage(), tenant=None)  # no tenant ⇒ no object store for this run
    assert err.value.outcome == "no_store"


def test_missing_required_param_is_a_config_error():
    with pytest.raises(FetchConfigError):
        run(wps.web_page_screenshot({"tenant_id": "t"}, run_id="r1", fetch={"params": {"url": PAGE}}))


def test_activity_reads_run_input_tokens():
    browser = FakeBrowser(FakePage())
    open_, _ = opener(browser)
    out = run(wps.web_page_screenshot(
        {"tenant_id": "t", "inputs": {"page_url": PAGE, "shot": "from-input.png"}}, run_id="r1",
        fetch={"params": {"url": "${page_url}", "filename": "${shot}"}},
        _open=open_, _writer=FakeWriter(), _ssrf=lambda u: None))
    assert out["shots"][0]["filename"] == "from-input.png" and out["shots"][0]["url"] == PAGE


def test_metrics_count_each_outcome():
    before = wps.PAGE_SHOT_TOTAL.labels(outcome="ok")._value.get()
    call(FakePage())
    assert wps.PAGE_SHOT_TOTAL.labels(outcome="ok")._value.get() == before + 1
    before = wps.PAGE_SHOT_TOTAL.labels(outcome="http_status")._value.get()
    with pytest.raises(wps.PageShotError):
        call(FakePage(status=404))
    assert wps.PAGE_SHOT_TOTAL.labels(outcome="http_status")._value.get() == before + 1


# ── registration + library skill ─────────────────────────────────────────────


def _skill():
    packs = json.loads(LIB.read_text(encoding="utf-8"))
    return next(s for s in packs["skills"] if s["skill_id"] == "web_page_screenshot")


def test_capability_is_registered_and_bound_to_the_activity():
    cap = live_capability("web_page_screenshot")
    assert cap and cap.needs_session is False and cap.allow_empty is False
    assert cap.generic_resolvable and cap.records_key == "shots"
    assert cap.activity_name in REGISTRY and REGISTRY[cap.activity_name] is wps.web_page_screenshot
    assert [(p.name, p.required) for p in cap.params] == [("url", True), ("filename", True)]
    assert validate_live_config("web_page_screenshot", {"url": PAGE, "filename": "a.png", "x": 1})[1] \
        == {"url": PAGE, "filename": "a.png"}


def test_library_skill_matches_the_capability():
    skill = _skill()
    spec = skill["spec"]
    assert (skill["version"], skill["status"], skill["delegation_level"], skill["credential"]) \
        == ("1.0.0", "published", "L0", "none")
    assert spec["skill_type"] == "fetch" and spec["outputs"] == [{"name": "shots", "type": "table"}]
    assert {i["name"] for i in spec["inputs"]} == {"url", "filename"} and skill["parameters"] == []
    assert {i["source"] for i in spec["inputs"]} == {"user"}
    assert all(i["required"] and i["type"] == "string" for i in spec["inputs"])
    (op,) = spec["operations"]
    assert op["kind"] == "fetch" and op["params"]["source"] == "live"
    assert op["params"]["access_method"] == "web_page_screenshot"
    assert op["params"]["params"] == {"url": "${url}", "filename": "${filename}"}
    assert live_shot_ops(spec) == [op]


def test_library_skill_with_usage_params_reaches_the_activity_params():
    from services.runtime.workforce_seed.skill_library import apply_params

    bound = apply_params(_skill()["spec"], {"url": PAGE, "filename": "p.png"}, "t")
    _, params = validate_live_config("web_page_screenshot", bound["operations"][0]["params"]["params"])
    assert params == {"url": PAGE, "filename": "p.png"}


def test_step_output_path_reads_the_ref():
    from services.runtime.executor import _resolve_value

    vars_ = {"shot": {"shots": [{"ref": "minio://b/tenants/t/runs/r/browser/x.png"}]}}
    assert _resolve_value("${shot.shots.0.ref}", vars_) == "minio://b/tenants/t/runs/r/browser/x.png"


# ── golden double ────────────────────────────────────────────────────────────

ROW = {"name": "page", "ref": "minio://test/tenants/fptshop/runs/r1/browser/x-page.png",
       "filename": "product-page-r1.png", "size_bytes": 1, "sha256": "x", "url": PAGE,
       "status": 200, "title": "t", "clipped": False}


def test_golden_double_serves_a_row_and_a_failure_without_a_browser():
    store = WebShotStore()
    spec = _skill()["spec"]
    spec = {**spec, "operations": [{**spec["operations"][0], "params": {
        **spec["operations"][0]["params"],
        "params": {"url": PAGE, "filename": "product-page-r1.png"}}}]}
    assert store.seed_records([{"url": PAGE, "row": ROW}]) == 1
    frames = store.fetch_data(step_id="s", spec=spec, inputs={})
    assert frames["shoot"].to_dict("records") == [ROW]
    assert store.stats()["calls"] == {"web-page-shot.fptshop.com.vn": 1}

    store.reset()
    store.seed_records([{"url": PAGE, "error": "trang trả mã 404"}])
    with pytest.raises(wps.PageShotError, match="404"):
        store.fetch_data(step_id="s", spec=spec, inputs={})
    store.reset()
    with pytest.raises(AssertionError, match="no record"):
        store.fetch_data(step_id="s", spec=spec, inputs={})
    for bad in ([], [{"row": ROW, "error": "x"}], [{"row": {"name": "x"}}], [{}]):
        with pytest.raises(ValueError):
            store.seed_records(bad)


def test_golden_double_is_wired_into_the_engine_mocks():
    from services.tests._golden_fake_engine import GoldenMocks

    mocks = GoldenMocks({"web-page-shot": "http://mock.test/web-page-shot"})
    assert isinstance(mocks.state("web-page-shot"), WebShotStore)
    assert mocks.call("POST", "http://mock.test/web-page-shot/__records",
                      {"records": [{"row": ROW}]}) == {"ok": True, "records": 1}
    assert mocks.call("POST", "http://mock.test/web-page-shot/__reset") == {"ok": True}
