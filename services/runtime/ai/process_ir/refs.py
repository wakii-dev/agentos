"""Deterministic skill references in teacher text (spec teach-compose-v2 D-26, D-36, T-29).

ONE resolver shared by the topic router (D-36, ``topic_router.py``) and the wiring grammar
(D-26, ``wiring.py``) — neither writes its own parser. A teacher names a skill three ways:

* **letter** — a standalone upper-case token equal to an existing skill's ``letter``
  (``A``, ``AB`` …). A token of several consecutive letters that is NOT itself a letter in
  use (``AB`` with < 28 skills) is the group A, B (D-26). Consecutive only (``BCD`` yes,
  ``CK``/``OK``/``VAT`` no) so finance abbreviations are never read as groups (AD-C5B-2). After
  a cue word (``bước``, ``kỹ năng``) a lower-case letter counts too (``bước b``). A letter in
  quotes or right after a comparison operator is a data value (``loại = "A"``), never a ref.
* **name** — the skill's IR ``name``, matched as a whole phrase after folding accents and
  case (``_op_grounding.fold``, the one fold of the package).
* **id** — the element id itself (``stp_loc_loi``).

A phrase that names two or more skills (two skills with the same folded name) is reported in
:attr:`Resolution.ambiguous`, never guessed (D-26: "khớp đúng một kỹ năng"). Spans are offsets
in the ORIGINAL text. Pure: no model, no I/O, no chat transcript. Callers pass an IR already
read through :func:`.assemble.upgrade_ir` (letters present); an element without a letter can
still be named by name or id.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping, Sequence

from .._op_grounding import fold
from .assemble import letter_index, skill_order
from .enums import SKILL_SECTIONS


class RefBy(StrEnum):
    """How a reference named its skill."""

    LETTER = "letter"
    NAME = "name"
    ID = "id"


@dataclass(frozen=True)
class SkillEntry:
    """One skill of the IR as the resolver sees it."""

    element_id: str
    letter: str | None
    name: str | None
    section: str


@dataclass(frozen=True)
class SkillRef:
    """One resolved reference. Members of a letter group (``AB``) share ``span`` and
    ``group``; every other reference has its own ``group``."""

    element_id: str
    letter: str | None
    by: RefBy
    start: int
    end: int
    group: int


@dataclass(frozen=True)
class AmbiguousRef:
    """A phrase naming more than one skill — the router asks, nothing is applied."""

    text: str
    start: int
    end: int
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class Resolution:
    refs: tuple[SkillRef, ...]
    ambiguous: tuple[AmbiguousRef, ...]

    @property
    def element_ids(self) -> tuple[str, ...]:
        """Distinct referenced skills, in order of first appearance."""
        return tuple(dict.fromkeys(r.element_id for r in self.refs))

    @property
    def groups(self) -> tuple[tuple[str, ...], ...]:
        """References grouped as written: ``"AB và C"`` → ``(("a","b"), ("c",))`` by id."""
        out: dict[int, list[str]] = {}
        for r in self.refs:
            out.setdefault(r.group, []).append(r.element_id)
        return tuple(tuple(ids) for _, ids in sorted(out.items()))


#: Words after which a lower-case single letter is a reference (folded form).
CUE_WORDS: tuple[tuple[str, ...], ...] = (("buoc",), ("ky", "nang"), ("skill",))
#: Characters that make the next / enclosing letter a data value, not a reference.
_VALUE_BEFORE = set("=<>≠≤≥\"'«“‘")
_VALUE_AFTER = set("\"'»”’")
_ARROWS = ("->", "=>")
_WORD = re.compile(r"\w+", re.UNICODE)
_LETTER_TOKEN = re.compile(r"^[A-Z]{1,3}$")


def skill_entries(ir: Mapping[str, Any]) -> tuple[SkillEntry, ...]:
    """The IR's skills (D-21) in proposal order (:func:`.assemble.skill_order`)."""
    by_id: dict[str, SkillEntry] = {}
    for section in SKILL_SECTIONS:
        for el in ir.get(section) or []:
            if not isinstance(el, Mapping) or not isinstance(el.get("id"), str):
                continue
            letter = el.get("letter") if isinstance(el.get("letter"), str) else None
            name = el.get("name") if isinstance(el.get("name"), str) and el["name"].strip() \
                else None
            by_id.setdefault(el["id"], SkillEntry(el["id"], letter, name, section))
    return tuple(by_id[eid] for eid in skill_order(ir) if eid in by_id)


def _tokens(text: str) -> list[tuple[str, str, int, int]]:
    """``(raw, folded, start, end)`` per word; words that fold to nothing are dropped."""
    out = []
    for m in _WORD.finditer(text):
        f = fold(m.group())
        if f:
            out.append((m.group(), f, m.start(), m.end()))
    return out


def _is_value_letter(text: str, start: int, end: int) -> bool:
    """A letter written as a data value: quoted, or right after a comparison operator."""
    before = text[:start].rstrip()
    after = text[end:].lstrip()
    if before.endswith(_ARROWS):  # "A->C", "A=>C": wiring arrows, not comparisons
        return False
    if before and before[-1] in _VALUE_BEFORE:
        return True
    return bool(after) and after[0] in _VALUE_AFTER


def _after_cue(tokens: Sequence[tuple[str, str, int, int]], i: int) -> bool:
    for cue in CUE_WORDS:
        n = len(cue)
        if i >= n and tuple(t[1] for t in tokens[i - n:i]) == cue:
            return True
    return False


def _letter_group(raw: str, letters: Mapping[str, list[SkillEntry]]) -> list[str] | None:
    """``raw`` as a letter group: ≥ 2 consecutive letters (A,B,C…), each a skill letter."""
    if len(raw) < 2 or not raw.isascii() or not raw.isalpha() or not raw.isupper():
        return None
    idx = [letter_index(c) for c in raw]
    if any(b != a + 1 for a, b in zip(idx, idx[1:])):
        return None
    return list(raw) if all(len(letters.get(c, ())) == 1 for c in raw) else None


def _index(entries: Sequence[SkillEntry]):
    letters: dict[str, list[SkillEntry]] = {}
    names: dict[tuple[str, ...], list[SkillEntry]] = {}
    ids = {e.element_id: e for e in entries}
    for e in entries:
        if e.letter:
            letters.setdefault(e.letter, []).append(e)
        if e.name:
            key = tuple(fold(e.name).split())
            if key:
                names.setdefault(key, []).append(e)
    return letters, names, ids


def resolve(text: str, ir: Mapping[str, Any]) -> Resolution:
    """Every deterministic skill reference in ``text`` (D-26/D-36), in text order.

    Precedence on overlapping words: id, then the longest name, then letters — a letter
    inside a matched name (``"Bảng A"``) is part of that name, not a second reference."""
    text = str(text or "")
    letters, names, ids = _index(skill_entries(ir))
    toks = _tokens(text)
    taken = [False] * len(toks)
    found: list[tuple[int, int, list[SkillEntry], RefBy, str]] = []  # start, end, hits, by, raw
    ambiguous: list[AmbiguousRef] = []

    for i, (raw, _f, s, e) in enumerate(toks):
        if raw in ids:
            taken[i] = True
            found.append((s, e, [ids[raw]], RefBy.ID, raw))

    for key in sorted(names, key=lambda k: (-len(k), k)):
        n = len(key)
        for i in range(len(toks) - n + 1):
            if any(taken[i:i + n]) or tuple(t[1] for t in toks[i:i + n]) != key:
                continue
            s, e = toks[i][2], toks[i + n - 1][3]
            for j in range(i, i + n):
                taken[j] = True
            hits = names[key]
            if len(hits) == 1:
                found.append((s, e, hits, RefBy.NAME, text[s:e]))
            else:
                ambiguous.append(AmbiguousRef(text[s:e], s, e,
                                              tuple(h.element_id for h in hits)))

    for i, (raw, _f, s, e) in enumerate(toks):
        if taken[i] or _is_value_letter(text, s, e):
            continue
        cand = raw.upper() if len(raw) == 1 and raw.isascii() and raw.isalpha() \
            and _after_cue(toks, i) else raw
        if not _LETTER_TOKEN.match(cand):
            continue
        if len(letters.get(cand, ())) == 1:
            found.append((s, e, letters[cand], RefBy.LETTER, raw))
        elif cand in letters:  # one letter on two elements: a corrupt IR, never guessed
            ambiguous.append(AmbiguousRef(raw, s, e, tuple(h.element_id for h in letters[cand])))
        elif (group := _letter_group(cand, letters)) is not None:
            found.append((s, e, [letters[c][0] for c in group], RefBy.LETTER, raw))

    refs: list[SkillRef] = []
    for g, (s, e, hits, by, _raw) in enumerate(sorted(found, key=lambda f: (f[0], f[1]))):
        refs.extend(SkillRef(h.element_id, h.letter, by, s, e, g) for h in hits)
    return Resolution(tuple(refs), tuple(sorted(ambiguous, key=lambda a: (a.start, a.end))))


def resolve_token(token: str, ir: Mapping[str, Any]) -> tuple[str, ...]:
    """Element ids ONE wiring operand names — a letter, a letter group, a name or an id that
    covers the whole operand (D-26). ``()`` when it names nothing, names something only in
    part, or is ambiguous (the grammar then does not parse; it never guesses)."""
    token = str(token or "").strip()
    if not token:
        return ()
    res = resolve(token, ir)
    if res.ambiguous or not res.refs:
        return ()
    spans = {(r.start, r.end) for r in res.refs}
    if len(spans) != 1:
        return ()
    (s, e), = spans
    if token[:s].strip() or token[e:].strip():
        return ()
    return res.element_ids


def letters_of(element_ids: Sequence[str], ir: Mapping[str, Any]) -> tuple[str, ...]:
    """The letters of ``element_ids`` (in that order) — for read-backs and buttons."""
    by_id = {e.element_id: e.letter for e in skill_entries(ir)}
    missing = [eid for eid in element_ids if not by_id.get(eid)]
    if missing:
        raise KeyError(f"skill without a letter: {missing}")
    return tuple(str(by_id[eid]) for eid in element_ids)


__all__ = ["AmbiguousRef", "CUE_WORDS", "RefBy", "Resolution", "SkillEntry", "SkillRef",
           "letters_of", "resolve", "resolve_token", "skill_entries"]
