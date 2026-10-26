"""Deterministic card renderers (spec capability-registry-orchestrator R-1, R-6).

PURE functions, no DB, no model. Two renderings:

* :func:`canonical_card` / :func:`card_hash` — the byte-exact serialisation a card is
  hashed and reviewed on. ``card_hash`` covers BOTH languages and the slots, so any
  edit (or a changed source version) is a new hash ⇒ a new review (R-1).
* :func:`render_options` — the option block the decision tier reads (Stage B):
  one line per option ``A) <name> — <purpose> [không phải: <hint>]``, ordered by
  Stage-A score then label, LAST line always "Không phương án nào phù hợp". Same
  shortlist + same cards ⇒ byte-identical text (and :func:`prompt_hash`), which is
  what lets an ``intent_event`` prove which prompt a decision was made on.
  :func:`option_title` is the same line without the symbol, shaped for
  ``intent.decision.build_state(titles=…)`` (Stage 2 wires it there).

The model only ever sees descriptions, never raw labels (B-P0-3 in decision.py).
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any, Iterable, Mapping, Sequence

#: The reserved "none of these" option (always the last line of a shortlist).
NONE_LABEL = "none"
NONE_TEXT = {"vi": "Không phương án nào phù hợp", "en": "None of these options fit"}
LANGUAGE_MODES: tuple[str, ...] = ("vi", "en", "bilingual")
_MAX_FIELD = 200


def _norm(text: Any) -> str:
    """NFC + collapsed whitespace: two visually identical Vietnamese strings must
    hash the same (composed vs decomposed diacritics)."""
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


def canonical_card(body: Mapping[str, Any]) -> str:
    """Sorted keys, no insignificant whitespace, NFC text, non-ASCII kept."""
    def _walk(node: Any) -> Any:
        if isinstance(node, Mapping):
            return {str(k): _walk(v) for k, v in node.items()}
        if isinstance(node, (list, tuple)):
            return [_walk(v) for v in node]
        if isinstance(node, str):
            return unicodedata.normalize("NFC", node)
        return node

    return json.dumps(_walk(body), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def card_hash(body: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(canonical_card(body).encode("utf-8")).hexdigest()


def _lang_text(body: Mapping[str, Any], lang: str, field: str) -> str:
    return _norm((body.get(lang) or {}).get(field))[:_MAX_FIELD]


def _hint(body: Mapping[str, Any], lang: str) -> str:
    hints = [_norm(item.get("hint")) for item in (body.get(lang) or {}).get("not_this") or []
             if isinstance(item, Mapping) and _norm(item.get("hint"))]
    return "; ".join(hints)[:_MAX_FIELD]


def _one(body: Mapping[str, Any], lang: str) -> str:
    name, purpose = _lang_text(body, lang, "name"), _lang_text(body, lang, "purpose")
    if not name:
        raise ValueError(f"card {body.get('label')!r} has no {lang} name")
    line = f"{name} — {purpose}" if purpose else name
    hint = _hint(body, lang)
    if hint:
        word = "không phải" if lang == "vi" else "not"
        line += f" [{word}: {hint}]"
    return line


def option_title(body: Mapping[str, Any], mode: str = "vi") -> str:
    """One option line WITHOUT its symbol. ``bilingual`` = ``<vi> / <en>``; a card
    whose EN text is not reviewed yet fails loud in ``en``/``bilingual`` mode."""
    if mode not in LANGUAGE_MODES:
        raise ValueError(f"unknown card language mode {mode!r}")
    if mode == "bilingual":
        return f"{_one(body, 'vi')} / {_one(body, 'en')}"
    return _one(body, mode)


def _symbols() -> tuple[str, ...]:
    from ..intent.decision import SYMBOLS

    return SYMBOLS


def order_shortlist(scored: Iterable[tuple[Mapping[str, Any], float]]
                    ) -> list[Mapping[str, Any]]:
    """Stage-A score descending, then label — scores rounded so a float wobble in
    the last bit cannot reorder two options between two runs."""
    items = list(scored)
    items.sort(key=lambda pair: (-round(float(pair[1]), 6), str(pair[0].get("label"))))
    return [body for body, _ in items]


def render_options(scored: Sequence[tuple[Mapping[str, Any], float]], *,
                   mode: str = "vi") -> tuple[str, dict[str, str]]:
    """``(text, {symbol: label})`` for the decision tier.

    At most ``len(SYMBOLS) - 1`` real options: the last symbol is reserved for the
    "none" option, so the model never chooses among more than 8 (R-6). More is a
    caller bug and fails loud (a silent cut would drop the right answer).
    """
    symbols = _symbols()
    cards = order_shortlist(scored)
    if len(cards) > len(symbols) - 1:
        raise ValueError(f"shortlist of {len(cards)} > {len(symbols) - 1} options")
    labels = [str(c.get("label")) for c in cards]
    if len(set(labels)) != len(labels) or NONE_LABEL in labels:
        raise ValueError(f"shortlist labels must be unique and not {NONE_LABEL!r}")
    lines, mapping = [], {}
    for symbol, body in zip(symbols, cards):
        lines.append(f"{symbol}) {option_title(body, mode)}")
        mapping[symbol] = str(body["label"])
    none_symbol = symbols[len(cards)]
    none_text = (f"{NONE_TEXT['vi']} / {NONE_TEXT['en']}" if mode == "bilingual"
                 else NONE_TEXT[mode])
    lines.append(f"{none_symbol}) {none_text}")
    mapping[none_symbol] = NONE_LABEL
    return "\n".join(lines), mapping


def prompt_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


__all__ = [
    "LANGUAGE_MODES", "NONE_LABEL", "NONE_TEXT", "canonical_card", "card_hash",
    "option_title", "order_shortlist", "prompt_hash", "render_options",
]
