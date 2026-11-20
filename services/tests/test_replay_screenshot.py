"""Replay ``screenshot`` step → stored PNG ref (spec recording-screenshot-evidence R-2,
R-7, R-10) + its uploader (``_MinIOArtifactWriter.upload_ref``) + noise hints (R-1).

Two layers, same production code (``replay_engine.replay`` → ``replay/screenshot.py``):

* fake page (no browser) — the step's contract: scopes, the result entry, every
  fail-loud boundary (element missing ⇒ the step fails WITH the usual failure shot,
  > 5 MB, no uploader, a repeated name) and the ``agentos_replay_screenshot_total``
  outcome count. Red when the dispatch / a check / the metric is reverted.
* real headless Chromium (``@pytest.mark.real``; the EKS test image ships Chromium — run
  with ``-m real`` or ``-m 'real or not real'``) on a static page: the three scopes give
  the expected PNG sizes and a ``mask`` covers the element with a solid block (pixels read
  back in the browser — no image library).

Synthetic data only.
"""
from __future__ import annotations

import base64
import hashlib
import struct
from unittest.mock import AsyncMock, MagicMock

import pytest
from prometheus_client import REGISTRY

from services.runtime.replay import screenshot as shot_mod
from services.runtime.replay_engine import replay

TENANT, RUN = "fptshop", "run_shot_1"
_PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 64


@pytest.fixture(autouse=True)
def _fast_floors(monkeypatch):
    """A missing element must give up in ~1 s, not the 60 s production floor."""
    from services.api.config import settings
    monkeypatch.setattr(settings, "replay_step_timeout_s", 1, raising=False)
    monkeypatch.setattr(settings, "replay_nav_timeout_s", 1, raising=False)


class _RefWriter:
    """The uploader contract: ``upload_ref`` → a platform ref; ``upload`` → failure shots."""

    def __init__(self):
        self.refs: list[tuple[str, bytes]] = []
        self.uploads: list[str] = []

    def upload_ref(self, *, name, body, content_type):
        assert content_type == "image/png"
        self.refs.append((name, body))
        return f"minio://agentos/tenants/{TENANT}/runs/{RUN}/browser/abc123abc123-{name}"

    def upload(self, *, name, body, content_type):
        self.uploads.append(name)
        return f"fail-key-{name}"


class _UploadOnlyWriter:
    """A best-effort writer with no ref contract (e.g. no object store)."""

    def __init__(self):
        self.uploads: list[str] = []

    def upload(self, *, name, body, content_type):
        self.uploads.append(name)
        return None


def _group(candidates):
    group = MagicMock()
    group.count = AsyncMock(return_value=len(candidates))
    group.nth = MagicMock(side_effect=lambda i: candidates[i])
    group.first = candidates[0] if candidates else MagicMock()
    return group


def _element():
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=True)
    loc.is_enabled = AsyncMock(return_value=True)
    loc.wait_for = AsyncMock()
    loc.screenshot = AsyncMock(return_value=_PNG + b"element")
    return loc


@pytest.fixture
def page():
    p = AsyncMock()
    p.context = MagicMock()
    p.context.on = MagicMock()
    p.on = MagicMock()
    p.screenshot = AsyncMock(return_value=_PNG)
    p.element = _element()
    group = _group([p.element])
    for name in ("get_by_test_id", "get_by_label", "get_by_role", "get_by_text", "locator"):
        setattr(p, name, MagicMock(return_value=group))
    return p


def _count(outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_replay_screenshot_total",
                                     {"outcome": outcome}) or 0.0


def _step(seq=0, **kw):
    return {"seq": seq, "action": "screenshot", "timeout_seconds": 1, **kw}


# ── fake page: the step contract ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_default_scope_is_the_full_page_and_the_entry_is_the_contract(page):
    writer, before = _RefWriter(), _count("ok")
    result = await replay(page, [_step(name="promotion-voucher")], minio_writer=writer)
    assert result.status == "success" and result.steps_completed == 1
    page.screenshot.assert_awaited_once_with(full_page=True, mask=[], timeout=1000)
    assert result.screenshots == [{
        "name": "promotion-voucher", "filename": "promotion-voucher.png",
        "ref": f"minio://agentos/tenants/{TENANT}/runs/{RUN}/browser/"
               "abc123abc123-promotion-voucher.png",
        "size_bytes": len(_PNG), "sha256": hashlib.sha256(_PNG).hexdigest()}]
    assert writer.refs == [("promotion-voucher.png", _PNG)]
    assert _count("ok") == before + 1


@pytest.mark.asyncio
async def test_viewport_scope_and_element_scope(page):
    result = await replay(page, [
        _step(0, name="top", scope="viewport"),
        _step(1, name="grid", scope="element",
              selectors=[{"strategy": "css", "value": "#grid"}]),
    ], minio_writer=_RefWriter())
    assert result.status == "success"
    page.screenshot.assert_awaited_once_with(full_page=False, mask=[], timeout=1000)
    page.element.screenshot.assert_awaited_once_with(mask=[], timeout=1000)
    assert [s["name"] for s in result.screenshots] == ["top", "grid"]
    assert result.screenshots[1]["size_bytes"] == len(_PNG + b"element")


@pytest.mark.asyncio
async def test_mask_selectors_become_locators_passed_to_playwright(page):
    masked = MagicMock(name="mask-locator")
    page.locator = MagicMock(side_effect=lambda value: masked if value == ".col-phone"
                             else _group([page.element]))
    await replay(page, [_step(name="grid", mask=[{"strategy": "css", "value": ".col-phone"}])],
                 minio_writer=_RefWriter())
    assert page.screenshot.await_args.kwargs["mask"] == [masked]


@pytest.mark.asyncio
async def test_missing_element_fails_the_step_with_the_failure_shot_not_an_image(page):
    empty = _group([])
    page.locator = MagicMock(return_value=empty)
    writer, before = _RefWriter(), _count("element_not_found")
    result = await replay(page, [
        _step(0, name="grid", scope="element", selectors=[{"strategy": "css", "value": "#x"}]),
    ], minio_writer=writer)
    assert result.status == "failed" and result.failed_step_seq == 0
    assert "không thấy vùng cần chụp" in result.error
    assert writer.refs == []                       # no PNG stored for the step
    assert writer.uploads == ["fail_step_0.png"]   # the usual failure screenshot
    assert result.screenshots == [{"step_seq": 0, "minio_key": "fail-key-fail_step_0.png"}]
    assert _count("element_not_found") == before + 1


@pytest.mark.asyncio
async def test_a_png_over_the_cap_fails_loud_and_is_not_stored(page, monkeypatch):
    monkeypatch.setattr(shot_mod, "MAX_SCREENSHOT_BYTES", 10)
    writer, before = _RefWriter(), _count("too_large")
    result = await replay(page, [_step(name="big")], minio_writer=writer)
    assert result.status == "failed" and "vượt giới hạn" in result.error
    assert writer.refs == [] and _count("too_large") == before + 1


@pytest.mark.parametrize("writer_factory", [_UploadOnlyWriter, lambda: None])
@pytest.mark.asyncio
async def test_no_ref_uploader_fails_loud_unlike_the_best_effort_failure_shot(
        page, writer_factory):
    before = _count("upload_unavailable")
    result = await replay(page, [_step(name="grid")], minio_writer=writer_factory())
    assert result.status == "failed" and "kho tệp" in result.error
    assert not any(s.get("ref") for s in result.screenshots)
    assert _count("upload_unavailable") == before + 1


@pytest.mark.asyncio
async def test_an_upload_error_fails_the_step(page):
    class _Broken(_RefWriter):
        def upload_ref(self, **kw):
            raise RuntimeError("object store down")

    result = await replay(page, [_step(name="grid")], minio_writer=_Broken())
    assert result.status == "failed" and "object store down" in result.error


@pytest.mark.parametrize("bad", [
    _step(0, name="Bad Name"), _step(0), _step(0, name="a", scope="page"),
    _step(0, name="a", scope="element"),
])
@pytest.mark.asyncio
async def test_a_malformed_step_fails_loud_at_replay(page, bad):
    result = await replay(page, [bad], minio_writer=_RefWriter())
    assert result.status == "failed" and result.failed_step_seq == 0


@pytest.mark.asyncio
async def test_a_repeated_name_fails_the_second_shot(page):
    writer = _RefWriter()
    result = await replay(page, [_step(0, name="grid"), _step(1, name="grid")],
                          minio_writer=writer)
    assert result.status == "failed" and result.failed_step_seq == 1
    assert "đã dùng" in result.error and len(writer.refs) == 1


def test_the_name_pattern_is_the_schema_pattern():
    from services.runtime.skill_types._schemas import SCREENSHOT_NAME_PATTERN

    assert shot_mod.NAME_PATTERN == SCREENSHOT_NAME_PATTERN


def test_the_metric_is_exposed_with_bounded_outcomes():
    names = {m.name for m in REGISTRY.collect()}
    assert {"agentos_replay_screenshot", "agentos_replay_screenshot_bytes"} <= names
    with pytest.raises(Exception):
        shot_mod.SCREENSHOT_TOTAL.labels(outcome="ok", extra="x")


# ── the uploader: a ref the later step can read, or an error ────────────────

class _S3:
    def __init__(self, fail=False):
        self.puts: list[dict] = []
        self.fail = fail

    def put_object(self, **kw):
        if self.fail:
            raise OSError("connection refused")
        self.puts.append(kw)


def _writer(monkeypatch, *, tenant=TENANT, run=RUN, s3=None, store=None):
    from services.runtime.browser_worker_artifacts import _MinIOArtifactWriter

    w = _MinIOArtifactWriter(store=store, run_id=run, tenant_id=tenant)
    w.bucket = "agentos-test-bucket"
    monkeypatch.setattr(w, "_client", lambda: s3)
    return w


def test_upload_ref_returns_a_platform_ref_under_the_run(monkeypatch):
    from services.runtime.object_refs import parse_ref, require_tenant_ref

    s3, store = _S3(), MagicMock()
    store.add_artifact = MagicMock(return_value=7)
    ref = _writer(monkeypatch, s3=s3, store=store).upload_ref(
        name="grid.png", body=b"png", content_type="image/png")
    bucket, key = parse_ref(ref)
    assert bucket == "agentos-test-bucket"
    assert key.startswith(f"tenants/{TENANT}/runs/{RUN}/browser/") and key.endswith("-grid.png")
    assert RUN in key.split("/")  # what mcp_file_input._require_own_file looks for
    require_tenant_ref(ref, TENANT)
    assert s3.puts[0]["Key"] == key and s3.puts[0]["ContentType"] == "image/png"
    store.add_artifact.assert_called_once()  # the run still lists the file


@pytest.mark.parametrize("kw", [{"s3": None}, {"tenant": None, "s3": _S3()},
                                {"run": None, "s3": _S3()}, {"s3": _S3(fail=True)}])
def test_upload_ref_fails_loud_where_upload_returns_none(monkeypatch, kw):
    w = _writer(monkeypatch, **kw)
    with pytest.raises(Exception):
        w.upload_ref(name="grid.png", body=b"png", content_type="image/png")


def test_upload_keeps_its_best_effort_contract(monkeypatch):
    assert _writer(monkeypatch, s3=None).upload(name="a.png", body=b"x",
                                                content_type="image/png") is None
    store = MagicMock()
    store.add_artifact = MagicMock(return_value=11)
    assert _writer(monkeypatch, s3=_S3(), store=store).upload(
        name="a.png", body=b"x", content_type="image/png") == 11


# ── noise hints: a screenshot is a result, never noise ──────────────────────

def test_a_screenshot_after_the_download_and_two_in_a_row_are_not_noise():
    from services.runtime.devices.step_noise import suggest_noise

    steps = [{"seq": 0, "action": "navigate", "url": "https://portal.example/x"},
             {"seq": 1, "action": "download"},
             {"seq": 2, "action": "screenshot", "name": "a"},
             {"seq": 3, "action": "screenshot", "name": "b"},
             {"seq": 4, "action": "click", "selectors": [{"strategy": "css", "value": "#x"}]}]
    assert suggest_noise(steps) == [{"seq": 4, "reason": "after_last_download"}]


def test_a_screenshot_is_not_a_write_commit_point():
    from services.runtime.devices.write_commit_point import is_state_changing

    steps = [{"seq": 0, "action": "input", "value": "x",
              "selectors": [{"strategy": "css", "value": "#q"}]},
             {"seq": 1, "action": "screenshot", "name": "a"}]
    assert is_state_changing(steps, 1) is False


# ── real Chromium on a static page ──────────────────────────────────────────

_HTML = """<html><body style="margin:0;background:#ffffff">
<div id="grid" style="width:400px;height:120px;background:#ffffff;color:#000000;
 font:40px monospace"><span class="col-phone">MOCK-PHONE</span></div>
<div style="height:2000px"></div></body></html>"""


def _png_size(png: bytes) -> tuple[int, int]:
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])


async def _pixel(page, png: bytes, x: int, y: int) -> list[int]:
    """RGBA of one pixel of ``png``, decoded by the browser's own canvas."""
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    return await page.evaluate(
        """async ([url, x, y]) => { const img = new Image(); img.src = url;
        await img.decode(); const c = document.createElement('canvas');
        c.width = img.width; c.height = img.height; const g = c.getContext('2d');
        g.drawImage(img, 0, 0); return Array.from(g.getImageData(x, y, 1, 1).data); }""",
        [url, x, y])


@pytest.mark.real
@pytest.mark.asyncio
async def test_real_chromium_scopes_and_mask():
    pytest.importorskip("playwright.async_api")
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 800, "height": 600})
            await page.set_content(_HTML)
            writer = _RefWriter()
            phone = [{"strategy": "css", "value": ".col-phone"}]
            result = await replay(page, [
                _step(0, name="full"),
                _step(1, name="view", scope="viewport"),
                _step(2, name="grid", scope="element",
                      selectors=[{"strategy": "css", "value": "#grid"}]),
                _step(3, name="grid-masked", scope="element", mask=phone,
                      selectors=[{"strategy": "css", "value": "#grid"}]),
            ], minio_writer=writer)
            assert result.status == "success", result.error
            shots = dict(writer.refs)
            assert _png_size(shots["full.png"])[1] >= 2000            # whole page
            assert _png_size(shots["view.png"]) == (800, 600)         # the viewport
            assert _png_size(shots["grid.png"]) == (400, 120)         # the element only
            box = await page.locator(".col-phone").bounding_box()
            cx, cy = int(box["width"] // 2), int(box["height"] // 2)
            assert (await _pixel(page, shots["grid-masked.png"], cx, cy))[:3] == [255, 0, 255]
            # unmasked, the same spot is text/background — never the mask colour
            assert (await _pixel(page, shots["grid.png"], cx, cy))[:3] != [255, 0, 255]
            assert [s["sha256"] for s in result.screenshots] == [
                hashlib.sha256(shots[f"{n}.png"]).hexdigest()
                for n in ("full", "view", "grid", "grid-masked")]
        finally:
            await browser.close()


@pytest.mark.real
@pytest.mark.asyncio
async def test_real_chromium_missing_element_fails_with_a_failure_shot():
    pytest.importorskip("playwright.async_api")
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(_HTML)
            writer = _RefWriter()
            result = await replay(page, [_step(
                0, name="gone", scope="element",
                selectors=[{"strategy": "css", "value": "#not-there"}])], minio_writer=writer)
            assert result.status == "failed" and writer.refs == []
            assert writer.uploads == ["fail_step_0.png"]
        finally:
            await browser.close()
