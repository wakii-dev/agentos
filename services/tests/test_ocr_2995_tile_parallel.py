"""Bounded parallel read of the tiles of one image (spec ocr-core-quality R-15, #2995;
harness: Orchestration).

``read_page_image`` reads up to ``kb.ocr.tile_parallel`` tiles at the same time. Each
test is RED when the piece is reverted:

* the bound — never more tile calls in flight than the setting, and more than one when
  the setting allows it; 1 = one after another in tile order (the read of before);
* the result — texts joined in TILE order (not completion order), tokens summed;
* context — a context variable of the caller is visible inside every tile call;
* failure — the lowest failing tile is named with the same reason, ``failed`` counted
  once, no partial text, no worker thread left behind;
* the admin setting: default, bounds; a value above the tile count is fine.

Doubles: gateway double that answers by the tile number of the call (``metadata.page_no``),
so the answer does not depend on scheduling. Images are synthetic, no PII.
"""
from __future__ import annotations

import base64
import contextvars
import io
import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image

from services.runtime import kb_settings_store as kbs
from services.runtime.admin_settings import SettingValueError, coerce_setting
from services.runtime.ai import image_budget
from services.runtime.knowledge import ocr_page
from services.runtime.knowledge.metrics_extra import OCR_TILED_IMAGES

TENANT = "long_chau"
BUDGET = image_budget.ImageBudget(image_tokens=280, image_tokens_dense=1120,
                                  dense_min_megapixels=1.0, image_tokens_retry=560)
LANDSCAPE = (1500, 800)  # 1.2 MP >= 1.0, w > h ⇒ tiled 3x2 = 6 tiles
_PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 32).decode()
KEY = "kb.ocr.tile_parallel"
#: Set by the caller before the read; every tile call must see it.
CALLER_MARK: contextvars.ContextVar[str] = contextvars.ContextVar("ocr_2995_mark",
                                                                  default="unset")


class _Gateway:
    """``LLMService`` double. Tile ``i`` answers ``("T<i>", 10 + i)`` after ``delay(i)``
    seconds, or raises when ``i`` is in ``fail``. Records, under a lock: the tile numbers
    in call order, the highest number of calls in flight, the caller mark each call saw
    and the thread each call ran on."""

    def __init__(self, *, delay=lambda i: 0.05, fail: tuple[int, ...] = ()) -> None:
        self.delay, self.fail = delay, fail
        self.order: list[int] = []
        self.marks: list[str] = []
        self.threads: set[str] = set()
        self.in_flight = self.peak = 0
        self._lock = threading.Lock()

    def complete(self, **kwargs):
        i = kwargs["metadata"]["page_no"]
        with self._lock:
            self.order.append(i)
            self.marks.append(CALLER_MARK.get())
            self.threads.add(threading.current_thread().name)
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
        try:
            time.sleep(self.delay(i))
            if i in self.fail:
                raise RuntimeError(f"endpoint down for tile {i}")
            return SimpleNamespace(text=f"T{i}",
                                   usage={"input_tokens": 10, "output_tokens": i})
        finally:
            with self._lock:
                self.in_flight -= 1


def _image(size: tuple[int, int]) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def env(monkeypatch):
    """Settings doubles: ``values`` overrides single keys, the rest is the real seed."""
    state = SimpleNamespace(values={"kb.ocr.tile_layout": "grid_3x2"})
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: BUDGET)
    real_effective = kbs.effective
    monkeypatch.setattr(
        kbs, "effective",
        lambda key, store=None: (state.values[key] if key in state.values
                                 else real_effective(key, store)))
    return state


def _read(gateway, source: str = "image") -> tuple[str, int]:
    return ocr_page.read_page_image(gateway, _image(LANDSCAPE), "image/png", _PNG,
                                    page_no=1, total=1, tenant_id=TENANT, source=source)


def _tiled(outcome: str) -> float:
    return OCR_TILED_IMAGES.labels(layout="grid_3x2", outcome=outcome)._value.get()


def _tile_threads() -> list[str]:
    return [t.name for t in threading.enumerate() if t.name.startswith("ocr-tile")]


# ── the bound ────────────────────────────────────────────────────────────────


def test_the_default_reads_that_many_tiles_at_a_time_never_more(env):
    assert KEY not in env.values                         # the real default is in force
    gateway = _Gateway()

    _read(gateway)

    assert sorted(gateway.order) == [1, 2, 3, 4, 5, 6]   # every tile exactly once
    assert 1 < kbs.OCR_TILE_PARALLEL_DEFAULT <= 6        # the default IS parallel
    assert gateway.peak == kbs.OCR_TILE_PARALLEL_DEFAULT  # parallel, and bounded


@pytest.mark.parametrize("source", ["image", "document_page"])
def test_setting_one_reads_the_tiles_one_after_another_in_tile_order(env, source):
    env.values[KEY] = 1
    gateway = _Gateway(delay=lambda i: 0.0)

    _read(gateway, source)

    assert gateway.order == [1, 2, 3, 4, 5, 6]
    assert gateway.peak == 1
    assert gateway.threads == {threading.current_thread().name}   # no worker thread


def test_a_pdf_page_tile_read_follows_the_setting_too(env):
    env.values[KEY] = 2
    gateway = _Gateway()

    _read(gateway, "document_page")

    assert gateway.peak == 2


def test_a_setting_above_the_tile_count_reads_all_tiles_at_once(env):
    env.values[KEY] = 60                                  # more than the 6 tiles
    gateway = _Gateway()

    text, _ = _read(gateway)

    assert gateway.peak == 6
    assert text == "\n\n".join(f"T{i}" for i in range(1, 7))


# ── the result ───────────────────────────────────────────────────────────────


def test_texts_are_joined_in_tile_order_when_later_tiles_finish_first(env):
    env.values[KEY] = 6
    gateway = _Gateway(delay=lambda i: 0.02 * (7 - i))    # tile 6 answers first
    before = _tiled("tiled")

    text, tokens = _read(gateway)

    assert text == "T1\n\nT2\n\nT3\n\nT4\n\nT5\n\nT6"
    assert tokens == 6 * 10 + (1 + 2 + 3 + 4 + 5 + 6)     # input + output of every tile
    assert _tiled("tiled") == before + 1                  # one image, counted once


# ── context ──────────────────────────────────────────────────────────────────


def test_a_context_variable_of_the_caller_reaches_every_tile_call(env):
    gateway = _Gateway()
    token = CALLER_MARK.set("tenant-run-42")
    try:
        _read(gateway)
    finally:
        CALLER_MARK.reset(token)

    assert gateway.marks == ["tenant-run-42"] * 6
    assert all(name.startswith("ocr-tile") for name in gateway.threads)  # on workers


# ── failure ──────────────────────────────────────────────────────────────────


def test_the_lowest_failing_tile_is_named_and_nothing_is_left_running(env):
    # tile 5 fails first in time, tile 2 later: the message still names tile 2
    gateway = _Gateway(delay=lambda i: 0.15 if i == 2 else 0.02, fail=(2, 5))
    failed, tiled = _tiled("failed"), _tiled("tiled")

    with pytest.raises(ocr_page.OcrUnavailable) as err:
        _read(gateway)

    assert err.value.reason == "model_failed"
    assert str(err.value).startswith("Trang 1/1, ô 2/6 (grid_3x2): OCR trang 2/6 thất bại: "
                                     "RuntimeError: endpoint down for tile 2")
    assert (_tiled("failed"), _tiled("tiled")) == (failed + 1, tiled)   # once, no success
    assert gateway.in_flight == 0                          # every tile call has ended
    assert _tile_threads() == []


def test_an_undeliverable_tile_keeps_its_reason(env, monkeypatch):
    from services.runtime.ai import image_fetch

    calls = iter(range(1, 7))
    lock = threading.Lock()

    def deliverable(url, *, size_bytes=None):
        with lock:
            return next(calls) != 4                        # one of the six is refused

    monkeypatch.setattr(image_fetch, "can_deliver_image", deliverable)
    gateway = _Gateway()

    with pytest.raises(ocr_page.OcrUnavailable) as err:
        _read(gateway)

    assert err.value.reason == "image_undelivered"
    assert len(gateway.order) == 5 and _tile_threads() == []


# ── the admin setting ────────────────────────────────────────────────────────


def test_the_setting_is_an_admin_only_ocr_knob_with_the_default_and_bounds():
    defn = kbs.get_setting_def(KEY)
    assert (defn.kind, defn.group, defn.env_key, defn.read_only) == ("int", "ocr", "", False)
    assert kbs.effective(KEY) == kbs.OCR_TILE_PARALLEL_DEFAULT  # the ONE place it is set
    assert (defn.minimum, defn.maximum) == (1, kbs.OCR_TILE_PARALLEL_MAX) == (1, 6)


def test_the_ceiling_is_the_tile_count_of_the_largest_layout():
    from services.runtime.ai.image_tiles import TILE_LAYOUTS

    assert kbs.OCR_TILE_PARALLEL_MAX == max(c * r for c, r in TILE_LAYOUTS.values())


@pytest.mark.parametrize("value", [0, 7, -1, "3", 3.5, True])
def test_a_value_out_of_bounds_is_refused(value):
    with pytest.raises(SettingValueError):
        coerce_setting(kbs.get_setting_def(KEY), value)


@pytest.mark.parametrize("value", [1, 3, 6])
def test_a_value_inside_the_bounds_is_accepted(value):
    defn = kbs.get_setting_def(KEY)
    assert coerce_setting(defn, value) == value
    kbs._check_cross_field(None, defn, value)               # no refusal
