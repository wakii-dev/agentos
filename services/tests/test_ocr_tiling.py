"""Tiled OCR of a dense landscape page image (spec ocr-core-quality R-10).

Each test is RED when its piece is reverted:

* geometry — ``grid_3x2`` = 6 boxes in reading order, 12 % overlap, the whole image covered;
* rule — a landscape image ≥ ``kb.ocr.dense_min_megapixels`` with ``kb.ocr.tile_layout =
  grid_3x2`` is read as 6 tile calls at ``kb.ocr.image_tokens_dense``; portrait, below the
  threshold, or layout ``off`` (the default) ⇒ exactly one call as before;
* texts joined in reading order, one page marker, the original bytes stored once;
* one tile failing ⇒ the whole image fails with the same reason (no partial text, no
  whole-image fallback); the cap retry runs on the tile that hit it only;
* a PDF page goes through the same read; Pillow unable to cut ⇒ one whole read, counted;
* the settings choices and the geometry cannot drift; an unknown layout is refused (422).

Doubles: object store + gateway. Images are synthetic gradients (Pillow), no PII.
"""
from __future__ import annotations

import base64
import io
from types import SimpleNamespace

import pytest
from PIL import Image

from services.runtime import kb_settings_store as kbs
from services.runtime.admin_settings import SettingValueError, coerce_setting
from services.runtime.ai import image_budget, image_tiles
from services.runtime.knowledge import ocr_page, pdf_ocr
from services.runtime.knowledge.metrics_extra import OCR_TILED_IMAGES

TENANT = "long_chau"
CAP = pdf_ocr.OCR_MAX_TOKENS_PER_PAGE
BUDGET = image_budget.ImageBudget(image_tokens=280, image_tokens_dense=1120,
                                  dense_min_megapixels=1.0, image_tokens_retry=560)
LANDSCAPE = (1500, 800)      # 1.2 MP ≥ 1.0, w > h
PORTRAIT = (800, 1500)       # 1.2 MP, w < h (phone screen)
SMALL_LANDSCAPE = (1200, 700)  # 0.84 MP < 1.0


def _gradient(size: tuple[int, int], fmt: str = "PNG") -> bytes:
    """R grows with x, G with y: a tile's top-left pixel tells where it was cut."""
    w, h = size
    red = Image.linear_gradient("L").rotate(90).resize((w, h))
    green = Image.linear_gradient("L").resize((w, h))
    out = io.BytesIO()
    Image.merge("RGB", (red, green, Image.new("L", (w, h)))).save(out, format=fmt)
    return out.getvalue()


class _Gateway:
    """``LLMService`` double: call k answers ``reads[k]`` (text, output tokens) or raises."""

    def __init__(self, reads: list) -> None:
        self.reads, self.calls = reads, []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        read = self.reads[min(len(self.calls), len(self.reads)) - 1]
        if isinstance(read, Exception):
            raise read
        text, out = read
        return SimpleNamespace(text=text, usage={"input_tokens": 10, "output_tokens": out})


class _Store:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, *, Bucket, Key, Body, ContentType=""):
        self.objects[Key] = (Body, ContentType)
        return {"ETag": "x"}


@pytest.fixture
def env(monkeypatch):
    """Budget + layout doubles, object-store double; ``layout`` is mutable per test.
    Tiles are read one after another (``kb.ocr.tile_parallel`` = 1): the gateway double
    answers by CALL order; the parallel read has its own file (``test_ocr_2995_…``)."""
    state = SimpleNamespace(layout="grid_3x2", store=_Store())
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: BUDGET)
    real_effective = kbs.effective
    pinned = {"kb.ocr.tile_layout": lambda: state.layout, "kb.ocr.tile_parallel": lambda: 1}
    monkeypatch.setattr(kbs, "effective", lambda key, store=None: pinned[key]()
                        if key in pinned else real_effective(key, store))
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: state.store)
    return state


def _read(image: bytes, gateway: _Gateway, media: str = "image/png"):
    return pdf_ocr.ocr_image_to_markdown(image, media_type=media, filename="anh.png",
                                         tenant_id=TENANT, service=gateway)


def _sent(call: dict) -> Image.Image:
    [url] = call["images"]
    return Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))


def _tiled(outcome: str) -> float:
    return OCR_TILED_IMAGES.labels(layout="grid_3x2", outcome=outcome)._value.get()


# ── geometry ─────────────────────────────────────────────────────────────────


def test_grid_3x2_is_six_overlapping_boxes_in_reading_order_covering_the_image():
    boxes = image_tiles.grid_boxes(1868, 903, 3, 2, image_tiles.OCR_TILE_OVERLAP)

    assert len(boxes) == 6
    assert [(b[0], b[1]) for b in boxes][:3] == [(0, 0), (int(1868 / 3 * 0.88), 0),
                                                  (int(2 * 1868 / 3 - 1868 / 3 * 0.12), 0)]
    assert boxes[3][1] == boxes[4][1] == boxes[5][1] > 0               # row 2 below row 1
    assert min(b[0] for b in boxes) == 0 and max(b[2] for b in boxes) == 1868
    assert min(b[1] for b in boxes) == 0 and max(b[3] for b in boxes) == 903
    overlap = boxes[0][2] - boxes[1][0]                                 # shared columns
    assert overlap == pytest.approx(2 * 1868 / 3 * 0.12, abs=2)
    assert boxes[0][3] - boxes[3][1] == pytest.approx(2 * 903 / 2 * 0.12, abs=2)


@pytest.mark.parametrize(("size", "layout", "tiled"), [
    (LANDSCAPE, "grid_3x2", True), (PORTRAIT, "grid_3x2", False),
    (SMALL_LANDSCAPE, "grid_3x2", False), (LANDSCAPE, "off", False),
    ((1100, 1100), "grid_3x2", False), (None, "grid_3x2", False),
])
def test_tile_plan_is_landscape_dense_and_switched_on_only(size, layout, tiled):
    plan = ocr_page.tile_plan(size, layout, BUDGET.dense_min_megapixels)
    assert (plan is not None) is tiled
    if tiled:
        assert len(plan) == 6


def test_a_layout_without_geometry_is_a_loud_error():
    with pytest.raises(ValueError, match="no geometry"):
        ocr_page.tile_plan(LANDSCAPE, "grid_9x9", 1.0)


# ── the read ─────────────────────────────────────────────────────────────────


def test_a_dense_landscape_image_is_read_as_six_tiles_at_the_dense_budget(env):
    image = _gradient(LANDSCAPE)
    gateway = _Gateway([(f"T{i}", 50) for i in range(1, 7)])
    before = _tiled("tiled")

    result = _read(image, gateway)

    boxes = image_tiles.grid_boxes(*LANDSCAPE, 3, 2, image_tiles.OCR_TILE_OVERLAP)
    assert len(gateway.calls) == 6
    assert {c["image_tokens"] for c in gateway.calls} == {BUDGET.image_tokens_dense}
    assert [c["metadata"]["page_no"] for c in gateway.calls] == [1, 2, 3, 4, 5, 6]
    original = Image.open(io.BytesIO(image)).convert("RGB")
    for call, box in zip(gateway.calls, boxes):
        tile = _sent(call).convert("RGB")
        assert tile.size == (box[2] - box[0], box[3] - box[1])
        assert tile.getpixel((0, 0)) == original.getpixel((box[0], box[1]))  # cut right there
    assert result.markdown == "<!-- page: 1 -->\n\nT1\n\nT2\n\nT3\n\nT4\n\nT5\n\nT6"
    assert result.tokens == 6 * 60 and result.page_count == 1
    assert [body for body, _ in env.store.objects.values()] == [image]  # stored once, whole
    assert _tiled("tiled") == before + 1


def test_a_jpeg_image_keeps_its_format_per_tile(env):
    gateway = _Gateway([("x", 5)])
    _read(_gradient(LANDSCAPE, "JPEG"), gateway, media="image/jpeg")
    assert len(gateway.calls) == 6
    assert all(c["images"][0].startswith("data:image/jpeg;base64,") for c in gateway.calls)


@pytest.mark.parametrize("size", [PORTRAIT, SMALL_LANDSCAPE])
def test_portrait_or_below_threshold_is_one_call_as_before(env, size):
    gateway = _Gateway([("ONE", 50)])

    result = _read(_gradient(size), gateway)

    [call] = gateway.calls
    assert _sent(call).size == size
    assert call["image_tokens"] == image_budget.choose_image_tokens(size, BUDGET)
    assert result.markdown == "<!-- page: 1 -->\n\nONE"


def test_layout_off_is_one_call(env):
    env.layout = "off"
    gateway = _Gateway([("ONE", 50)])

    _read(_gradient(LANDSCAPE), gateway)

    [call] = gateway.calls
    assert _sent(call).size == LANDSCAPE


def test_one_tile_failing_fails_the_whole_image_with_the_same_reason(env):
    gateway = _Gateway([("T1", 5), ("T2", 5), RuntimeError("vllm 503")])
    before = _tiled("failed")

    with pytest.raises(pdf_ocr.OcrUnavailable, match="ô 3/6") as err:
        _read(_gradient(LANDSCAPE), gateway)

    assert err.value.reason == "model_failed"
    assert len(gateway.calls) == 3                     # stopped; no whole-image fallback call
    assert _tiled("failed") == before + 1


def test_the_cap_retry_runs_on_the_tile_that_hit_it_only(env):
    gateway = _Gateway([("T1", 5), ("T2 dai", CAP), ("T2", 5), ("T3", 5), ("T4", 5),
                        ("T5", 5), ("T6", 5)])

    result = _read(_gradient(LANDSCAPE), gateway)

    assert [c["image_tokens"] for c in gateway.calls] == [1120, 1120, 560, 1120, 1120,
                                                           1120, 1120]
    assert gateway.calls[2]["metadata"]["page_no"] == 2
    assert "T2" in result.markdown and "T6" in result.markdown


def test_a_landscape_pdf_page_goes_through_the_same_tiled_read(env, monkeypatch):
    page = _gradient(LANDSCAPE, "JPEG")
    monkeypatch.setattr(pdf_ocr, "open_pdf",
                        lambda *_a, **_k: SimpleNamespace(page_count=1, close=lambda: None))
    monkeypatch.setattr(pdf_ocr, "_render_page_jpeg", lambda *_a, **_k: page)
    gateway = _Gateway([("x", 5)])

    pdf_ocr.ocr_pdf_to_markdown(b"%PDF", filename="scan.pdf", tenant_id=TENANT,
                                service=gateway)

    assert len(gateway.calls) == 6
    assert [body for body, _ in env.store.objects.values()] == [page]


def test_an_image_pillow_cannot_cut_is_read_whole_and_counted(env, monkeypatch):
    def _broken(*_a, **_k):
        raise image_tiles.TileCropError("decoder")

    monkeypatch.setattr(image_tiles, "crop", _broken)
    gateway = _Gateway([("ONE", 5)])
    before = _tiled("crop_failed")

    _read(_gradient(LANDSCAPE), gateway)

    assert len(gateway.calls) == 1
    assert _tiled("crop_failed") == before + 1


# ── setting ──────────────────────────────────────────────────────────────────


def test_the_setting_choices_are_off_plus_the_measured_geometries():
    defn = kbs.get_setting_def("kb.ocr.tile_layout")
    assert defn.choices == ("off", *image_tiles.TILE_LAYOUTS)
    assert (defn.group, defn.env_key, defn.read_only) == ("ocr", "", False)
    assert defn.seed_resolver() == "off"                 # shipping changes nobody's cost


@pytest.mark.parametrize("value", ["grid_2x2", "strips_3", "", 1, "GRID_3X2"])
def test_the_setting_refuses_an_unknown_layout(value):
    with pytest.raises(SettingValueError):
        coerce_setting(kbs.get_setting_def("kb.ocr.tile_layout"), value)
