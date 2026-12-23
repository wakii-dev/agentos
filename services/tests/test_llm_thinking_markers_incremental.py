"""TD-0506 — the streaming marker filter does O(unsettled tail) work per delta.

It used to re-strip the WHOLE turn on every delta (quadratic over a long answer). It now
restarts after the last safe cut. Property: for any split of any turn, the streamed
output equals the one-shot strip of the whole turn (no leak, no garble, no retraction).
"""
from __future__ import annotations

import random

import pytest

from services.runtime.ai import llm_thinking_markers as mod
from services.runtime.ai.llm_thinking_markers import ThinkingMarkerFilter

_PIECES = [
    "Câu trả lời ", "là 12 ngày. ", "<think>suy nghĩ nội bộ</think>", "<thinking>x</thinking>",
    "<|channel>thought ẩn<channel|>", "<|channel|>analysis nháp ", "<|channel|>final ",
    "<|start|>assistant ", "<|end|>", "</think>", "a < b và c > d ", "<b>đậm</b> ",
    "\n", "Kết thúc.",
]


def _stream(raw: str, rng: random.Random) -> str:
    f = ThinkingMarkerFilter()
    out, i = [], 0
    while i < len(raw):
        step = rng.randint(1, 7)
        out.append(f.feed(raw[i:i + step]))
        i += step
    out.append(f.flush())
    return "".join(out)


@pytest.mark.parametrize("seed", range(300))
def test_streamed_output_equals_the_one_shot_strip(seed):
    rng = random.Random(seed)
    raw = "".join(rng.choice(_PIECES) for _ in range(rng.randint(1, 12)))
    assert _stream(raw, rng) == mod._strip(raw, trim=False)[0], raw


def test_per_delta_work_is_bounded_by_the_unsettled_tail(monkeypatch):
    """RED when ``feed`` re-strips the whole turn: 2 000 plain deltas then cost ~2M chars
    of stripping instead of ~2 000 × delta."""
    seen: list[int] = []
    real = mod._strip

    def counting(text, *, trim):
        seen.append(len(text))
        return real(text, trim=trim)

    monkeypatch.setattr(mod, "_strip", counting)
    f = ThinkingMarkerFilter()
    f.feed("<think>ẩn</think>")
    for _ in range(2000):
        f.feed("chữ, ")
    f.flush()
    assert sum(seen) < 20 * 2000


def test_marker_count_is_kept_across_safe_cuts(monkeypatch):
    counted: list[int] = []
    monkeypatch.setattr(mod, "_count", lambda path, n: counted.append(n))
    f = ThinkingMarkerFilter()
    for delta in ("<think>a</think>", " xin ", "<think>b</think>", " chào"):
        f.feed(delta)
    f.flush()
    assert counted == [2]
