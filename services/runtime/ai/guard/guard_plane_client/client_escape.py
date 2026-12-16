"""Escaping of closing tags and the end marker in untrusted text."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# Ranges of Default_Ignorable_Code_Point outside category Cf; Cf itself is wider
# than the property, so a few extra format characters are escaped harmlessly.
_IGNORABLE_RANGES = (
    (0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x2065, 0x2065), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8), (0xE0000, 0xE0FFF),
)
# Single-code-point confusables from Unicode confusables.txt 18.0.0, folded to the
# character a model reads: `<` is the file's single code points plus U+276C,
# U+27E8, U+3008 and U+2329; `/` is complete for 18.0.0. The matcher never reads
# `>`, so no `>` look-alike is folded.
CONFUSABLE_FOLDS = {
    "∕": "/", "⁄": "/", "⧸": "/", "╱": "/",
    "᜵": "/", "⁁": "/", "⟋": "/", "\U0001d23a": "/",
    "㇒": "/", "㇓": "/", "〳": "/", "Ⳇ": "/", "ⳇ": "/", "ノ": "/",
    "ﾉ": "/", "丿": "/", "⼃": "/",
    "‹": "<", "❮": "<", "˂": "<", "＜": "<", "﹤": "<",
    "\U0001d236": "<", "ⵦ": "<", "ᐸ": "<", "ᚲ": "<", "\U00016aec": "<",
    "\U0001032d": "<", "❬": "<", "⟨": "<", "\u3008": "<", "\u2329": "<",
}
_MARKER_CHARS = frozenset("[﹇［")
_OPENER_CHARS = frozenset("<") | {
    char for char, folded in CONFUSABLE_FOLDS.items() if folded == "<"
}
_NON_ASCII = r"[^\x00-\x7f]"
# The C-level scan only yields possible openers; the fold runs from each candidate.
_OPENER_START = re.compile(
    rf"[{re.escape(''.join(sorted(_OPENER_CHARS)))}](?=\s*(?:[/]|{_NON_ASCII}))"
    rf"|[{re.escape(''.join(sorted(_MARKER_CHARS)))}](?=\s*(?:[eE]|{_NON_ASCII}))"
)
_ESCAPED_MARKER = "&lsqb;end of document&rsqb;"
_SLOW = -2


@lru_cache(maxsize=4096)
def _is_default_ignorable(char: str) -> bool:
    """Characters a model reads through: format characters and the other ranges
    of the Default_Ignorable_Code_Point property."""
    if unicodedata.category(char) == "Cf":
        return True
    code = ord(char)
    return any(low <= code <= high for low, high in _IGNORABLE_RANGES)


@lru_cache(maxsize=4096)
def _fold_char(char: str) -> str:
    if char in CONFUSABLE_FOLDS:
        return CONFUSABLE_FOLDS[char]
    return unicodedata.normalize("NFKC", char).casefold()


def _fold_tag(tag: str) -> str:
    return "".join(_fold_char(char) for char in tag if not _is_default_ignorable(char))


class _FoldedSuffix:
    """The folded characters of one candidate's suffix, built only as far as a match needs."""

    __slots__ = ("text", "raw_index", "chars", "sources")

    def __init__(self, text: str, start: int) -> None:
        self.text = text
        self.raw_index = start
        self.chars: list[str] = []
        self.sources: list[int] = []

    def ensure(self, index: int) -> bool:
        while len(self.chars) <= index and self.raw_index < len(self.text):
            source = self.raw_index
            char = self.text[source]
            self.raw_index += 1
            if _is_default_ignorable(char):
                continue
            folded = _fold_char(char)
            self.chars.extend(folded)
            self.sources.extend([source] * len(folded))
        return index < len(self.chars)


def _literal_end_slow(folded: _FoldedSuffix, index: int, literal: str) -> int | None:
    for expected in literal:
        if not folded.ensure(index) or folded.chars[index] != expected:
            return None
        index += 1
    return index


def _match_at_slow(text: str, start: int, folded_tag: str, raw_tag: str) -> tuple[int, str] | None:
    folded = _FoldedSuffix(text, start)
    if not folded.ensure(0):
        return None
    char = folded.chars[0]
    if char == "<":
        index = 1
        while folded.ensure(index) and folded.chars[index].isspace():
            index += 1
        if not folded.ensure(index) or folded.chars[index] != "/":
            return None
        index += 1
        space_start = index
        while folded.ensure(index) and folded.chars[index].isspace():
            index += 1
        space_end = index
        for tag_start in range(space_end, space_start - 1, -1):
            end = _literal_end_slow(folded, tag_start, folded_tag)
            if end is not None:
                return folded.sources[end - 1] + 1, f"&lt;/{raw_tag}"
        return None
    if char == "[":
        index = 1
        while folded.ensure(index) and folded.chars[index].isspace():
            index += 1
        for literal in ("end", "of", "document"):
            index = _literal_end_slow(folded, index, literal)
            if index is None:
                return None
            while folded.ensure(index) and folded.chars[index].isspace():
                index += 1
        if not folded.ensure(index) or folded.chars[index] != "]":
            return None
        return folded.sources[index] + 1, _ESCAPED_MARKER
    return None


def _skip_space_fast(text: str, index: int) -> int:
    while index < len(text):
        char = text[index]
        if char.isascii():
            if not char.isspace():
                return index
        elif _is_default_ignorable(char):
            pass
        else:
            folded = _fold_char(char)
            if len(folded) != 1:
                return _SLOW
            if not folded.isspace():
                return index
        index += 1
    return index


def _match_at_fast(
    text: str, start: int, folded_tag: str, raw_tag: str
) -> tuple[int, str] | int | None:
    if start >= len(text):
        return None
    char = text[start]
    if char == "<":
        index = _skip_space_fast(text, start + 1)
        if index == _SLOW:
            return _SLOW
        if index >= len(text):
            return None
        char = text[index]
        if char == "/":
            pass
        elif char.isascii():
            return None
        else:
            folded = _fold_char(char)
            if len(folded) != 1:
                return _SLOW
            if folded != "/":
                return None
        index = _skip_space_fast(text, index + 1)
        if index == _SLOW:
            return _SLOW
        if not folded_tag or folded_tag[0].isspace():
            return _SLOW
        for expected in folded_tag:
            while True:
                if index >= len(text):
                    return None
                char = text[index]
                if char.isascii():
                    if char.lower() != expected:
                        return None
                    index += 1
                    break
                if _is_default_ignorable(char):
                    index += 1
                    continue
                folded = _fold_char(char)
                if len(folded) != 1:
                    return _SLOW
                if folded != expected:
                    return None
                index += 1
                break
        return index, f"&lt;/{raw_tag}"
    if char == "[":
        index = _skip_space_fast(text, start + 1)
        if index == _SLOW:
            return _SLOW
        for literal in ("end", "of", "document"):
            for expected in literal:
                while True:
                    if index >= len(text):
                        return None
                    char = text[index]
                    if char.isascii():
                        if char.lower() != expected:
                            return None
                        index += 1
                        break
                    if _is_default_ignorable(char):
                        index += 1
                        continue
                    folded = _fold_char(char)
                    if len(folded) != 1:
                        return _SLOW
                    if folded != expected:
                        return None
                    index += 1
                    break
            index = _skip_space_fast(text, index)
            if index == _SLOW:
                return _SLOW
        if index >= len(text):
            return None
        char = text[index]
        if char == "]":
            return index + 1, _ESCAPED_MARKER
        if char.isascii():
            return None
        folded = _fold_char(char)
        if len(folded) != 1:
            return _SLOW
        if folded != "]":
            return None
        return index + 1, _ESCAPED_MARKER
    if char.isascii() or _is_default_ignorable(char):
        return None
    folded = _fold_char(char)
    if len(folded) != 1:
        return _SLOW
    if folded in ("<", "["):
        return _SLOW
    return None


def _match_at(text: str, start: int, folded_tag: str, raw_tag: str) -> tuple[int, str] | None:
    hit = _match_at_fast(text, start, folded_tag, raw_tag)
    if hit == _SLOW:
        return _match_at_slow(text, start, folded_tag, raw_tag)
    return hit


def escape_closing_tag(text: str, tag: str) -> str:
    """Escape every closing form of ``tag`` and the end marker so the text cannot
    end its own wrapper. Look-alike brackets, solidus and tag letters are folded
    before matching; the source span is replaced, so plain text is untouched."""
    if _OPENER_START.search(text) is None:
        return text
    folded_tag = _fold_tag(tag)
    spans: list[tuple[int, int, str]] = []
    for match in _OPENER_START.finditer(text):
        hit = _match_at(text, match.start(), folded_tag, tag)
        if hit is not None:
            end, replacement = hit
            spans.append((match.start(), end, replacement))
    if not spans:
        return text
    spans.sort()
    out: list[str] = []
    cursor = 0
    for start, end, replacement in spans:
        if start < cursor:
            continue
        out.append(text[cursor:start])
        out.append(replacement)
        cursor = end
    out.append(text[cursor:])
    return "".join(out)
