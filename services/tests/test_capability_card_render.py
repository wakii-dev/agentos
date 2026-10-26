"""Deterministic card renderers (spec R-1, R-6: "same shortlist + same cards ⇒
byte-identical prompt"). Pure — no DB, no model."""
from __future__ import annotations

import copy
import random
import unicodedata

import pytest

from services.runtime.capabilities import card_render
from services.runtime.capabilities.system_cards import system_card_bodies
from services.runtime.intent.decision import SYMBOLS


def _card(label: str, name: str, purpose: str = "", hint: str = "", en: bool = True) -> dict:
    vi = {"name": name, "purpose": purpose, "keys": [], "examples": [],
          "not_this": [{"hint": hint, "see": None}] if hint else []}
    return {"kind": "workflow", "family": "task", "label": label, "vi": vi,
            "en": {"name": f"{name} EN" if en else "", "purpose": "p", "keys": [],
                   "examples": [], "not_this": []},
            "slots": [], "filters": {}, "source": {"ref": "x@1", "version_hash": "h"}}


SHORTLIST = [
    (_card("workflow:b", "Tổng hợp quỹ", "Gom số quỹ cuối ngày."), 0.71),
    (_card("workflow:a", "Đối soát phiếu thu", "Kiểm phiếu thu chưa đẩy.", "phiếu đẩy 2 lần"),
     0.83),
    (_card("kb:default", "Hỏi đáp quy định"), 0.71),
]


def test_the_option_block_is_byte_identical_across_runs_and_input_orders():
    text, mapping = card_render.render_options(SHORTLIST)
    for seed in range(20):
        shuffled = copy.deepcopy(SHORTLIST)
        random.Random(seed).shuffle(shuffled)
        again, again_map = card_render.render_options(shuffled)
        assert again.encode("utf-8") == text.encode("utf-8")
        assert again_map == mapping
    assert card_render.prompt_hash(text) == card_render.prompt_hash(
        card_render.render_options(list(reversed(SHORTLIST)))[0])


def test_the_exact_rendering_score_then_label_and_none_last():
    text, mapping = card_render.render_options(SHORTLIST)
    assert text == (
        "A) Đối soát phiếu thu — Kiểm phiếu thu chưa đẩy. [không phải: phiếu đẩy 2 lần]\n"
        "B) Hỏi đáp quy định\n"
        "C) Tổng hợp quỹ — Gom số quỹ cuối ngày.\n"
        "D) Không phương án nào phù hợp")
    assert mapping == {"A": "workflow:a", "B": "kb:default", "C": "workflow:b",
                       "D": card_render.NONE_LABEL}


def test_a_float_wobble_does_not_reorder():
    a = [(_card("workflow:x", "X"), 0.5), (_card("workflow:y", "Y"), 0.5 + 1e-12)]
    b = [(_card("workflow:x", "X"), 0.5 + 1e-12), (_card("workflow:y", "Y"), 0.5)]
    assert card_render.render_options(a)[0] == card_render.render_options(b)[0]


def test_at_most_seven_real_options_plus_none():
    many = [(_card(f"workflow:w{i}", f"W{i}"), 0.1 * i) for i in range(len(SYMBOLS) - 1)]
    text, mapping = card_render.render_options(many)
    assert len(mapping) == len(SYMBOLS) and mapping[SYMBOLS[-1]] == card_render.NONE_LABEL
    with pytest.raises(ValueError):
        card_render.render_options(many + [(_card("workflow:extra", "E"), 0.0)])


def test_duplicate_or_reserved_labels_fail_loud():
    with pytest.raises(ValueError):
        card_render.render_options([(_card("workflow:a", "A"), 1), (_card("workflow:a", "B"), 0)])
    with pytest.raises(ValueError):
        card_render.render_options([(_card(card_render.NONE_LABEL, "A"), 1)])


def test_language_modes():
    card = _card("workflow:a", "Đối soát", "Kiểm.")
    assert card_render.option_title(card, "en") == "Đối soát EN — p"
    assert card_render.option_title(card, "bilingual") == "Đối soát — Kiểm. / Đối soát EN — p"
    text, _ = card_render.render_options([(card, 1.0)], mode="bilingual")
    assert text.endswith("Không phương án nào phù hợp / None of these options fit")
    with pytest.raises(ValueError):
        card_render.option_title(_card("workflow:a", "A", en=False), "en")
    with pytest.raises(ValueError):
        card_render.option_title(card, "fr")


def test_the_card_hash_covers_every_field_and_both_languages():
    base = _card("workflow:a", "Đối soát", "Kiểm.")
    digest = card_render.card_hash(base)
    assert digest == card_render.card_hash(copy.deepcopy(base))
    for path in (("vi", "name"), ("en", "purpose"), ("source", "version_hash")):
        edited = copy.deepcopy(base)
        edited[path[0]][path[1]] += "!"
        assert card_render.card_hash(edited) != digest, path
    edited = copy.deepcopy(base)
    edited["slots"] = [{"name": "x", "type": "text", "required": True}]
    assert card_render.card_hash(edited) != digest


def test_composed_and_decomposed_vietnamese_hash_the_same():
    nfc = _card("workflow:a", unicodedata.normalize("NFC", "Đối soát phiếu thu"))
    nfd = _card("workflow:a", unicodedata.normalize("NFD", "Đối soát phiếu thu"))
    assert card_render.card_hash(nfc) == card_render.card_hash(nfd)
    assert card_render.render_options([(nfc, 1)])[0] == card_render.render_options([(nfd, 1)])[0]


def test_system_cards_render_in_every_mode_and_are_stable():
    bodies = system_card_bodies("fptshop")
    assert [b["label"] for b in bodies] == sorted(b["label"] for b in bodies)
    assert {b["label"] for b in bodies} == {"kb:default", "status", "teach", "smalltalk",
                                            "out_of_scope"}
    for mode in card_render.LANGUAGE_MODES:
        text, _ = card_render.render_options([(b, 0.5) for b in bodies], mode=mode)
        assert text == card_render.render_options([(b, 0.5) for b in reversed(bodies)],
                                                  mode=mode)[0]
    assert [card_render.card_hash(b) for b in bodies] == \
        [card_render.card_hash(b) for b in system_card_bodies("fptshop")]
    assert card_render.card_hash(bodies[0]) != card_render.card_hash(
        system_card_bodies("long_chau")[0])
