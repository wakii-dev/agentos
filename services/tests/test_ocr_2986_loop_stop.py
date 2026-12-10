"""OCR loop stop package (spec ocr-core-quality R-14, #2986; harness: Validation).

A vision read sometimes loops until the output ceiling; those calls cost half the OCR
time. Three pieces ship together, each test is RED when its piece is reverted:

1. guard — ``find_repeat_spans`` recognises a LINE loop (one line of any content >= 50
   times; a block of 2..8 lines >= 30 times covering >= 60 lines), so a loop the endpoint
   stopped early still takes the one retry and is cut; legitimate repeats stay untouched;
2. tile cap — a tile call's ``max_tokens`` is ``kb.ocr.tile_max_tokens``; reaching it is
   ``cap_hit`` (counted, retried once); a whole read keeps the page ceiling;
3. server-side stop — ``repetition_detection`` rides the gateway's per-call ``extra_body``
   door on openai_compat with the configured count; off at 0; never sent to anthropic;
4. the two admin settings: defaults and bounds.

2 and 3 apply to the IMAGE frame only (the one frame measured): a ``document_page`` read,
whole or tile, is sent exactly as before. 1 is generic.

Doubles: gateway double for the OCR path, fake ``httpx.Client`` for the wire. All text
and images are synthetic, no PII.
"""
from __future__ import annotations

import base64
import io
import json
import time
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image

from services.runtime import kb_settings_store as kbs
from services.runtime.admin_settings import SettingValueError, coerce_setting
from services.runtime.ai import dataset_gate, image_budget
from services.runtime.ai import gateway as ai_gateway
from services.runtime.ai import llm_openai_compat as oai
from services.runtime.ai import llm_service as mod
from services.runtime.knowledge import ocr_degenerate as dg
from services.runtime.knowledge import ocr_page
from services.runtime.knowledge.metrics_extra import OCR_SANITIZED
from services.runtime.knowledge.ocr_degenerate import cut_repeats, find_repeat_spans

TENANT = "long_chau"
PAGE_CAP = ocr_page.OCR_MAX_TOKENS_PER_PAGE
BUDGET = image_budget.ImageBudget(image_tokens=280, image_tokens_dense=1120,
                                  dense_min_megapixels=1.0, image_tokens_retry=560)
LANDSCAPE = (1500, 800)  # 1.2 MP >= 1.0, w > h ⇒ tiled 3x2
_PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 32).decode()

HEAD = "Bang ke mau so MOCK-0001"
TAIL = "Tong cong: 1.250.000"
GLYPH_ROW = "| 12 | 34 |"                                   # no letter at all
BLOCK3 = ["| Thuoc mau A | 1 |", "| 20 | 30 |", "---"]
#: two table rows of 11 tokens each: 22 > the 16-token in-line phrase rule, so only the
#: line-block rule can see this block
BLOCK2 = ["| Hang mau | 10 | 20 | 30 | 40 |", "| 1 | 2 | 3 | 4 | 5 |"]
WATERMARK = ["BAN SAO", "Luu hanh noi bo", "Khong phat hanh", "Ma: MOCK-7", "---"]


def _doc(*parts: list[str] | str) -> str:
    lines: list[str] = []
    for part in parts:
        lines.extend([part] if isinstance(part, str) else part)
    return "\n".join(lines)


# ── 1. guard: line loops ─────────────────────────────────────────────────────


def test_one_letterless_line_at_the_minimum_is_a_loop_and_one_below_is_not():
    assert dg.OCR_LINE_LOOP_MIN == 50
    loop = _doc(HEAD, [GLYPH_ROW] * 50, TAIL)
    assert find_repeat_spans(loop)
    assert cut_repeats(loop) == _doc(HEAD, GLYPH_ROW, TAIL)
    assert find_repeat_spans(_doc(HEAD, [GLYPH_ROW] * 49, TAIL)) == []


def test_a_block_of_three_lines_repeated_thirty_times_is_cut_to_one_block():
    loop = _doc(HEAD, BLOCK3 * 30, TAIL)
    [(start, end)] = find_repeat_spans(loop)
    assert loop[:start] == _doc(HEAD, BLOCK3)      # the first occurrence stays outside
    assert loop[end:] == "\n" + TAIL                # the text after the loop is kept
    assert cut_repeats(loop) == _doc(HEAD, BLOCK3, TAIL)


def test_a_two_line_block_needs_thirty_repeats_covering_sixty_lines():
    assert (dg.OCR_BLOCK_LOOP_MIN_REPEATS, dg.OCR_BLOCK_LOOP_MIN_LINES,
            dg.OCR_BLOCK_LOOP_MAX_LINES) == (30, 60, 8)
    assert cut_repeats(_doc(HEAD, BLOCK2 * 30, TAIL)) == _doc(HEAD, BLOCK2, TAIL)
    assert find_repeat_spans(_doc(HEAD, BLOCK2 * 29, TAIL)) == []


def test_a_block_cut_mid_way_by_the_stop_leaves_no_dangling_part():
    loop = _doc(HEAD, BLOCK3 * 40, BLOCK3[:2])
    assert cut_repeats(loop) == _doc(HEAD, BLOCK3)


def test_blank_lines_between_repeats_do_not_hide_the_loop():
    loop = HEAD + "\n" + "\n\n".join([GLYPH_ROW] * 60) + "\n\n" + TAIL
    assert cut_repeats(loop) == HEAD + "\n" + GLYPH_ROW + "\n\n" + TAIL


@pytest.mark.parametrize("text", [
    _doc(HEAD, BLOCK2 * 13, TAIL),                              # 13 identical table rows
    _doc(*[[f"Trang {i} noi dung rieng", *WATERMARK] for i in range(1, 5)]),  # watermark
    _doc(HEAD, WATERMARK * 4, TAIL),                            # the same block 4x in a row
    _doc(HEAD, ["•"] * 38, TAIL),                               # 38 identical glyph lines
    _doc(HEAD, ["| 1 | 2 |", "| 3 | 4 |"] * 40, TAIL),          # letter-less block: a table
], ids=["table_rows_x13", "watermark_per_page", "watermark_x4", "glyph_lines_x38",
        "digit_block_x40"])
def test_legitimate_repeats_are_left_untouched(text):
    assert find_repeat_spans(text) == []
    assert cut_repeats(text) == text


def test_the_rules_of_before_are_unchanged():
    """A worded line 8x is still a loop (#2354); 7x is still not."""
    worded = "| [khong doc duoc] |"
    assert cut_repeats(_doc(HEAD, [worded] * 8, TAIL)) == _doc(HEAD, worded, TAIL)
    assert find_repeat_spans(_doc(HEAD, [worded] * 7, TAIL)) == []


def test_a_long_letterless_table_is_scanned_in_one_pass():
    """A block that can never be a loop is not counted per line: 12,000 rows of a digit
    table took ~10 s when every line re-counted the whole run; one pass is well under 1 s."""
    table = _doc(HEAD, ["| 1 | 2 |", "| 3 | 4 |"] * 6000, TAIL)
    started = time.perf_counter()
    assert find_repeat_spans(table) == []
    assert time.perf_counter() - started < 4.0


def test_a_stopped_line_loop_below_the_cap_takes_the_one_retry():
    """Why the guard ships WITH the server-side stop: a loop stopped early never reaches
    the cap, so only the guard can send it to the retry."""
    calls: list[dict] = []

    def _retry(**kw):
        calls.append(kw)
        return _doc(HEAD, GLYPH_ROW, TAIL), 80, False

    text, tokens = dg.resolve_degenerate(_doc(HEAD, [GLYPH_ROW] * 60), 700, _retry,
                                         page_no=2, total=6, cap_hit=False)
    assert calls == [{}]                                 # one retry, same parameters
    assert (text, tokens) == (_doc(HEAD, GLYPH_ROW, TAIL), 780)


# ── 2 + 3. the OCR call: tile cap and repetition stop ────────────────────────


class _Gateway:
    """``LLMService`` double: canned ``(text, output_tokens)`` per call, records kwargs."""

    def __init__(self, reads: list[tuple[str, int]]) -> None:
        self.reads, self.calls = reads, []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        text, out = self.reads[min(len(self.calls), len(self.reads)) - 1]
        return SimpleNamespace(text=text, usage={"input_tokens": 10, "output_tokens": out})


def _image(size: tuple[int, int]) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def env(monkeypatch):
    """Settings doubles: ``values`` overrides single keys, the rest is the real seed.
    Tiles are read one after another (``kb.ocr.tile_parallel`` = 1): the gateway double
    answers by CALL order; the parallel read has its own file (``test_ocr_2995_…``)."""
    state = SimpleNamespace(values={"kb.ocr.tile_layout": "grid_3x2",
                                    "kb.ocr.tile_parallel": 1})
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: BUDGET)
    real_effective = kbs.effective
    monkeypatch.setattr(
        kbs, "effective",
        lambda key, store=None: (state.values[key] if key in state.values
                                 else real_effective(key, store)))
    return state


def _read(gateway, size: tuple[int, int], source: str = "image") -> tuple[str, int]:
    return ocr_page.read_page_image(gateway, _image(size), "image/png", _PNG, page_no=1,
                                    total=1, tenant_id=TENANT, source=source)


def _cap_hits() -> float:
    return OCR_SANITIZED.labels(kind="token_cap_hit")._value.get()


def test_a_tile_call_uses_the_tile_cap_setting_as_max_tokens(env):
    gateway = _Gateway([("T", 5)])
    _read(gateway, LANDSCAPE)
    assert [c["max_tokens"] for c in gateway.calls] == [1500] * 6

    env.values["kb.ocr.tile_max_tokens"] = 900
    gateway = _Gateway([("T", 5)])
    _read(gateway, LANDSCAPE)
    assert [c["max_tokens"] for c in gateway.calls] == [900] * 6


def test_a_tile_at_the_tile_cap_is_a_cap_hit_and_is_retried_once(env):
    gateway = _Gateway([("T1", 5), ("T2 dai", 1500), ("T2", 5), ("T3", 5), ("T4", 5),
                        ("T5", 5), ("T6", 5)])
    before = _cap_hits()

    text, _ = _read(gateway, LANDSCAPE)

    assert len(gateway.calls) == 7                      # 6 tiles + the one retry of tile 2
    retry = gateway.calls[2]
    assert retry["metadata"]["page_no"] == 2
    assert retry["image_tokens"] == BUDGET.image_tokens_retry
    assert retry["max_tokens"] == 1500                  # the retry keeps the tile ceiling
    assert _cap_hits() == before + 1
    assert text == "T1\n\nT2\n\nT3\n\nT4\n\nT5\n\nT6"


def test_a_tile_one_token_below_the_tile_cap_is_not_retried(env):
    gateway = _Gateway([("T", 1499)])
    before = _cap_hits()
    _read(gateway, LANDSCAPE)
    assert len(gateway.calls) == 6 and _cap_hits() == before


def test_a_whole_image_call_keeps_the_page_cap(env):
    gateway = _Gateway([("ONE", 1500)])                 # 1500 is far below the page ceiling
    before = _cap_hits()

    text, _ = _read(gateway, (800, 1500))               # portrait ⇒ read whole

    [call] = gateway.calls
    assert call["max_tokens"] == PAGE_CAP == 3000
    assert text == "ONE" and _cap_hits() == before


def test_a_document_page_tile_keeps_the_page_cap(env):
    """The tile cap was measured on image attachments only: a PDF page tile that writes
    1500 tokens is neither capped there nor retried."""
    gateway = _Gateway([("T", 1500)])
    before = _cap_hits()

    _read(gateway, LANDSCAPE, source="document_page")

    assert [c["max_tokens"] for c in gateway.calls] == [PAGE_CAP] * 6
    assert _cap_hits() == before


def test_only_the_measured_frame_carries_the_loop_stop():
    assert {name: frame.loop_stop for name, frame in ocr_page.OCR_FRAMES.items()} == {
        "image": True, "document_page": False}


@pytest.fixture
def wire(monkeypatch):
    """Fake ``httpx.Client`` for the chat POST: records every JSON body."""
    sent: list[dict] = []

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": "Mau doc"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 3}}

    class _Client:
        def __init__(self, *a, **k) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a) -> bool:
            return False

        def post(self, url, json=None, headers=None):  # noqa: A002 — httpx's own name
            sent.append(json)
            return _Resp()

    monkeypatch.setattr(oai.httpx, "Client", _Client)
    return SimpleNamespace(sent=sent)


def _service(monkeypatch, provider: str) -> mod.LLMService:
    cfg = {"model": "m", "provider": provider, "base_url": "http://vllm.test/v1",
           "extra_body": {"reasoning_effort": "none"}}
    monkeypatch.setattr(mod, "_resolve_tier_config", lambda *a, **k: ("vision", dict(cfg)))
    monkeypatch.setattr(mod, "_check_opt_in_route", lambda *a, **k: None)
    # the dataset gate reads a per-tenant flag from the store; not under test here
    monkeypatch.setattr(dataset_gate, "verify_synthetic_dataset", lambda *a, **k: None)
    monkeypatch.setattr(mod, "llm_slot", lambda *_: nullcontext())
    monkeypatch.setattr(mod.LLMService, "_audit", lambda self, **k: None)
    return mod.LLMService(api_key="test-key")


def _tile_read(service) -> tuple[str, int]:
    return ocr_page._ocr_page(service, _PNG, page_no=1, total=6, tenant_id=TENANT,
                              image_tokens=1120, source="image", tile=True)


def test_the_repetition_stop_is_on_the_wire_of_a_tile_and_of_a_whole_read(env, wire,
                                                                          monkeypatch):
    service = _service(monkeypatch, mod._LLM_PROVIDER_OPENAI_COMPAT)

    text, tokens = _tile_read(service)
    ocr_page._ocr_page(service, _PNG, page_no=1, total=1, tenant_id=TENANT, source="image")

    tile, whole = wire.sent
    stop = {"max_pattern_size": 80, "min_pattern_size": 1, "min_count": 60}
    assert tile["repetition_detection"] == whole["repetition_detection"] == stop
    assert tile["reasoning_effort"] == "none"           # the tier's own field is kept
    assert (tile["max_tokens"], whole["max_tokens"]) == (1500, PAGE_CAP)
    assert (text, tokens) == ("Mau doc", 10)            # the answer comes back unchanged


def test_a_document_page_read_is_sent_without_the_repetition_stop(env, wire, monkeypatch):
    """PDF pages hold legitimate long same-token runs (leader dots, rule lines) nobody
    measured: whole or tile, the body is the body of before."""
    service = _service(monkeypatch, mod._LLM_PROVIDER_OPENAI_COMPAT)

    for tile in (False, True):
        ocr_page._ocr_page(service, _PNG, page_no=1, total=6, tenant_id=TENANT,
                           source="document_page", tile=tile)

    assert len(wire.sent) == 2
    for body in wire.sent:
        assert "repetition_detection" not in body
        assert body["reasoning_effort"] == "none"       # the tier's own field is kept
        assert body["max_tokens"] == PAGE_CAP


def test_the_repetition_stop_count_comes_from_the_setting(env, wire, monkeypatch):
    env.values["kb.ocr.repetition_stop_count"] = 120
    _tile_read(_service(monkeypatch, mod._LLM_PROVIDER_OPENAI_COMPAT))
    assert wire.sent[0]["repetition_detection"]["min_count"] == 120


def test_setting_zero_sends_no_repetition_stop(env, wire, monkeypatch):
    env.values["kb.ocr.repetition_stop_count"] = 0
    assert ocr_page.repetition_stop_body() is None
    _tile_read(_service(monkeypatch, mod._LLM_PROVIDER_OPENAI_COMPAT))
    assert "repetition_detection" not in wire.sent[0]
    assert wire.sent[0]["reasoning_effort"] == "none"


def test_an_anthropic_tier_is_never_sent_the_repetition_stop(env, monkeypatch):
    service = _service(monkeypatch, "anthropic")
    seen: list[dict] = []

    def _create(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="Mau doc")],
                               model="m",
                               usage=SimpleNamespace(input_tokens=7, output_tokens=3,
                                                     cache_read_input_tokens=0,
                                                     cache_creation_input_tokens=0))

    client = MagicMock()
    client.messages.create = _create
    monkeypatch.setattr(mod.LLMService, "_client", lambda self: client)

    _tile_read(service)

    assert len(seen) == 1
    assert "repetition_detection" not in json.dumps(seen[0], default=str)
    assert "extra_body" not in seen[0]


def test_the_stop_body_holds_no_gateway_owned_key_and_a_clash_raises():
    body = {"repetition_detection": {"max_pattern_size": 80, "min_pattern_size": 1,
                                     "min_count": 60}}
    assert ocr_page.repetition_stop_body() == body      # seed default, no store
    service = mod.LLMService(api_key="unused")
    assert isinstance(ai_gateway.with_extra_body(service, body), mod.LLMService)
    with pytest.raises(ValueError, match="gateway-owned"):
        ai_gateway.with_extra_body(service, {**body, "max_tokens": 9000})


# ── 4. the two admin settings ────────────────────────────────────────────────


def test_the_settings_are_admin_only_ocr_knobs_with_the_measured_defaults():
    tile, stop = (kbs.get_setting_def("kb.ocr.tile_max_tokens"),
                  kbs.get_setting_def("kb.ocr.repetition_stop_count"))
    for defn in (tile, stop):
        assert (defn.kind, defn.group, defn.env_key, defn.read_only) == ("int", "ocr", "",
                                                                         False)
    assert (kbs.effective("kb.ocr.tile_max_tokens"),
            kbs.effective("kb.ocr.repetition_stop_count")) == (1500, 60)
    assert (tile.minimum, tile.maximum) == (200, PAGE_CAP)   # never above the page ceiling
    assert kbs.OCR_TILE_MAX_TOKENS_CEILING == PAGE_CAP
    assert (stop.minimum, stop.maximum) == (0, 500)


@pytest.mark.parametrize("key,value", [
    ("kb.ocr.tile_max_tokens", 199), ("kb.ocr.tile_max_tokens", 3001),
    ("kb.ocr.tile_max_tokens", "1500"), ("kb.ocr.tile_max_tokens", 1500.5),
    ("kb.ocr.repetition_stop_count", -1), ("kb.ocr.repetition_stop_count", 501),
    ("kb.ocr.repetition_stop_count", True),
])
def test_a_value_out_of_bounds_is_refused(key, value):
    with pytest.raises(SettingValueError):
        coerce_setting(kbs.get_setting_def(key), value)


@pytest.mark.parametrize("key,value", [
    ("kb.ocr.tile_max_tokens", 200), ("kb.ocr.tile_max_tokens", 3000),
    ("kb.ocr.repetition_stop_count", 0), ("kb.ocr.repetition_stop_count", 20),
    ("kb.ocr.repetition_stop_count", 500),
])
def test_a_value_inside_the_bounds_is_accepted(key, value):
    defn = kbs.get_setting_def(key)
    assert coerce_setting(defn, value) == value
    kbs._check_cross_field(None, defn, value)           # no refusal


@pytest.mark.parametrize("value", [1, 19])
def test_a_stop_count_below_the_floor_is_refused_unless_it_is_off(value):
    defn = kbs.get_setting_def("kb.ocr.repetition_stop_count")
    assert coerce_setting(defn, value) == value
    with pytest.raises(SettingValueError, match="0 .off. or >= 20"):
        kbs._check_cross_field(None, defn, value)
