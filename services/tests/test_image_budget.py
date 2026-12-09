"""Vision budget rule (spec ocr-core-quality R-2) — ``ai/image_budget.py``.

Red when reverted: the dense/regular split by megapixels, the unknown-size default,
the fail-loud size check, the settings read (defaults = 280 = behaviour before R-2;
a stored override wins) and the carry wrapper used by ``complete_with_tool``.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.image_budget import (
    ImageBudget, carry_image_tokens, choose_image_tokens, image_tokens_for, load_budget,
    retry_image_tokens,
)

_B = ImageBudget(image_tokens=280, image_tokens_dense=1120, dense_min_megapixels=1.5,
                 image_tokens_retry=560)


@pytest.mark.parametrize("size,want", [
    ((1500, 1000), 1120),   # exactly 1.5 MP ⇒ dense (threshold is inclusive)
    ((2400, 1080), 1120),   # 2.59 MP desktop screen
    ((1499, 1000), 280),    # just under
    ((1080, 1080), 280),    # 1.17 MP
    (None, 280),            # pixels unknown ⇒ regular budget
])
def test_dense_or_regular_by_megapixels(size, want):
    assert choose_image_tokens(size, _B) == want


@pytest.mark.parametrize("bad", [(0, 100), (100, -1), (1.5, 100), (True, 100), ("10", 10)])
def test_a_bad_size_fails_loud(bad):
    with pytest.raises(ValueError, match="image size"):
        choose_image_tokens(bad, _B)


def test_defaults_match_the_behaviour_before_r2():
    """No stored override ⇒ every budget is the server default 280, retry 1120."""
    budget = load_budget()
    assert budget == ImageBudget(image_tokens=280, image_tokens_dense=280,
                                 dense_min_megapixels=1.5, image_tokens_retry=1120)
    assert image_tokens_for((4000, 3000)) == 280 and image_tokens_for(None) == 280
    assert retry_image_tokens() == 1120


def test_reads_the_settings_through_the_shared_reader(monkeypatch):
    from services.runtime import kb_settings_store as kbs

    stored = {"kb.ocr.image_tokens": "140", "kb.ocr.image_tokens_dense": "560",
              "kb.ocr.dense_min_megapixels": 2.0, "kb.ocr.image_tokens_retry": "1120"}
    seen: list[object] = []

    def _effective(key, store=None):
        seen.append(store)
        return stored[key]

    monkeypatch.setattr(kbs, "effective", _effective)
    marker = object()
    assert image_tokens_for((2000, 1000), store=marker) == 560
    assert image_tokens_for((1999, 1000), store=marker) == 140
    assert seen and all(s is marker for s in seen)


class _Svc:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.name = "svc"

    def complete(self, **kw):
        self.calls.append(kw)
        return kw


def test_carry_none_is_the_service_itself():
    svc = _Svc()
    assert carry_image_tokens(svc, None) is svc


def test_carry_adds_the_budget_to_every_complete_call():
    svc = _Svc()
    view = carry_image_tokens(svc, 560)
    view.complete(feature="f", images=["x"])
    view.complete(feature="f", image_tokens=70)  # the carried budget wins
    assert [c["image_tokens"] for c in svc.calls] == [560, 560]
    assert view.name == "svc"  # other attributes pass through
