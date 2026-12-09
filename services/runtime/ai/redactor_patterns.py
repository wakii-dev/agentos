"""Deterministic PII recognisers of the regex layer (Security component, R-9b).

Before R-9b the regex layer knew names (Title Case), CCCD, MST and invoice numbers and
left everything else to the English Presidio NER — which misses Vietnamese phone
shapes ("0909.999.999", "(028) 3999 0000"), employee codes, bank accounts, ALL-CAPS and
lower-case names, and is not there at all when the layer is switched off. The
independent held-out set (``services/tests/fixtures/redaction_heldout``) measured 22/46
leaked PII substrings regex-only and 14/46 with NER. NER is now the SECOND layer; this
module is the first one for every class below, and ``redactor._find_identities`` feeds
both the masking pass and ``Redactor.assert_no_leak`` from it (one rule set).

Families (category → rule):

* ``EMAIL_ADDRESS`` — any ``local@domain.tld`` (``+tags``, any TLD, any case), except a
  configured shared role mailbox (``hr@…``), which is a company contact point.
* ``PHONE_NUMBER`` — Vietnamese numbers in any grouping (space / dot / dash, ``+84``,
  ``(0xx)`` area code): a mobile is ``0`` + ``[35789]`` + 8 digits, a landline ``02`` +
  9 digits; ``+84`` replaces the leading ``0``. A phone id inside a link on a declared
  host stays (``redactor_entities`` Links rule 2), like the NER's ``PHONE_NUMBER``.
* ``EMPLOYEE_ID`` — a configured prefix + digits (``NV0099999``).
* contextual ids — ``ACCOUNT`` / ``NATID`` / ``TAXID`` / ``PASSPORT``: a number of the
  rule's shape preceded, in the same clause, by one of its keywords ("số tài khoản",
  "CMND", "hộ chiếu"). The keyword itself stays.
* ``NAME`` — two shapes the Title-Case regex cannot see: an ALL-CAPS run led by a
  family name inside mixed-case text ("ĐỖ THỊ KIỂM", "NGUYEN THI MAU"), and a
  lower-case run family name + middle-name marker + given name ("tran van mau").
  In the lower-case run a word typed WITH diacritics is compared tone-exact
  (``_vn_lexicon.spelled_as``): "đó thì sao" is a clause, "đỗ thị sao" a name; typed
  without diacritics the two cannot be told apart and the run masks (#2840). A name
  word that only folds to a marker ("vân" in "trần vân anh") is a marker entry itself.
  Both honour the same exemptions as the Title-Case NAME (place/religion allowlist,
  non-PII entities, the tenant gazetteer + vocabulary).

Business vocabulary (prefixes, keywords, markers, blockers) is DATA in
``redactor_patterns.json``; a missing or corrupt file RAISES — the redactor must not run
believing a recogniser is active. Failure direction everywhere else: when in doubt,
mask.
"""
from __future__ import annotations

import bisect
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from ._vn_lexicon import VN_SURNAMES, _fold, is_surname_word, is_vn_syllable, spelled_as
from .redactor_entities import _is_place_or_religion, _norm, in_declared_link

DATA_FILE = Path(__file__).with_name("redactor_patterns.json")

Finding = tuple[str, str, int, int]

_EMAIL = re.compile(r"(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
#: A digit run: optional ``+cc`` / ``(area)`` lead, groups joined by ONE separator.
_NUM_RUN = re.compile(
    r"(?<![\w+.,/-])(?:\+\d{2}[ .\- ]?|\(\+?\d{2,4}\)[ .\- ]?)?"
    r"\d+(?:[ .\- ]\d+)*(?!\w)")
_GROUP = re.compile(r"\d+")
_THOUSANDS = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_CURRENCY_AFTER = re.compile(r"\s*(?:đ|đồng|vnd|vnđ|triệu|tr|nghìn|ngàn|k)\b", re.IGNORECASE)
_PASSPORT = re.compile(r"(?<!\w)[A-Za-z]\d{7}(?!\w)")
_CLAUSE_END = re.compile(r"[.!?;\n]")
_UPPER = "A-ZÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬĐÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴ"
_CAPS_RUN = re.compile(rf"(?<!\w)[{_UPPER}]{{2,}}(?:[ \t]+[{_UPPER}]{{2,}})+(?!\w)")
_WORD = re.compile(r"[^\W\d_]+")
#: A Vietnamese full name has at most this many words ("Âu Dương Thị Mẫu", "Tôn Nữ …").
MAX_NAME_WORDS = 5


@lru_cache(maxsize=1)
def _data() -> dict[str, Any]:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    emp = data["employee_code"]
    prefixes = "|".join(re.escape(p) for p in sorted(emp["prefixes"], key=len, reverse=True))
    ctx = data["contextual_ids"]
    rules = []
    for r in ctx["rules"]:
        kws = "|".join(re.escape(_fold(k).strip()) for k in r["keywords"])
        rules.append((r["category"], r["value"], int(r["min_digits"]), int(r["max_digits"]),
                      re.compile(rf"\b(?:{kws})\b")))
    return {
        "version": str(data["version"]),
        "employee": re.compile(
            rf"(?<!\w)(?:{prefixes})[-_]?\d{{{int(emp['min_digits'])},{int(emp['max_digits'])}}}"
            r"(?!\w)", re.IGNORECASE),
        "window": int(ctx["window_chars"]),
        "rules": tuple(rules),
        "markers": frozenset(_norm(m) for m in data["name_markers"]["markers"]),
        "blockers": frozenset(_norm(p) for p in data["lowercase_name_blockers"]["pairs"]),
        "stopwords": frozenset(data["lowercase_name_stopwords"]["words"]),
        "role_mailboxes": frozenset(x.lower() for x in data["role_mailboxes"]["locals"]),
    }


def data_version() -> str:
    return _data()["version"]


# ── numbers ──────────────────────────────────────────────────────────────────

#: Longest digit count any recogniser compares (``+84`` + a landline = 12). Prefixes of a
#: run beyond it can never match, so they are not built: a 50k-char run of "1 1 1 …"
#: must cost one linear pass, not a quadratic one (review Pass 1, ReDoS-class).
_MAX_PREFIX_DIGITS = 12


def _prefixes(text: str, m: re.Match) -> list[tuple[int, str]]:
    """``(end, digits)`` of every group-prefix of a digit run (up to the longest digit
    count any rule compares), longest first."""
    cap = max(_MAX_PREFIX_DIGITS, max((hi for *_x, hi, _kw in _data()["rules"]), default=0))
    out: list[tuple[int, str]] = []
    digits = ""
    for g in _GROUP.finditer(m.group(0)):
        digits += g.group(0)
        if len(digits) > cap:
            break
        out.append((m.start() + g.end(), digits))
    return out[::-1]


def is_vn_phone(raw: str, digits: str) -> bool:
    """A Vietnamese mobile / landline number (see module docstring)."""
    if raw.lstrip("(").startswith("+"):
        if not digits.startswith("84"):
            return False
        digits = "0" + digits[2:]
    if not digits.startswith("0"):
        return False
    return (len(digits) == 10 and digits[1] in "35789") or (
        len(digits) == 11 and digits[1] == "2")


def _context_hit(text: str, start: int, pattern: re.Pattern, window: int) -> bool:
    before = text[max(0, start - window):start]
    cut = [m.end() for m in _CLAUSE_END.finditer(before)]
    return bool(pattern.search(_fold(before[cut[-1]:] if cut else before)))


def _amount(text: str, start: int, end: int) -> bool:
    return bool(_THOUSANDS.fullmatch(text[start:end]) or _CURRENCY_AFTER.match(text, end))


def _numbers(text: str, links, link_hosts) -> list[Finding]:
    data = _data()
    out: list[Finding] = []
    for m in _NUM_RUN.finditer(text):
        prefixes = _prefixes(text, m)
        for cat, kind, lo, hi, kw in data["rules"]:
            if kind != "digits" or not _context_hit(text, m.start(), kw, data["window"]):
                continue
            end = next((e for e, d in prefixes if lo <= len(d) <= hi), None)
            if end is not None and not _amount(text, m.start(), end):
                out.append((cat, text[m.start():end], m.start(), end))
                break
        for end, digits in prefixes:
            if is_vn_phone(m.group(0), digits):
                if not in_declared_link("PHONE_NUMBER", m.start(), end, links, link_hosts):
                    out.append(("PHONE_NUMBER", text[m.start():end], m.start(), end))
                break
    for m in _PASSPORT.finditer(text):
        for cat, kind, _lo, _hi, kw in data["rules"]:
            if kind == "passport" and _context_hit(text, m.start(), kw, data["window"]):
                out.append((cat, m.group(0), m.start(), m.end()))
                break
    out += [("EMPLOYEE_ID", m.group(0), m.start(), m.end())
            for m in data["employee"].finditer(text)]
    out += [("EMAIL_ADDRESS", m.group(0), m.start(), m.end()) for m in _EMAIL.finditer(text)
            if m.group(0).split("@", 1)[0].lower() not in data["role_mailboxes"]]
    return out


# ── names the Title-Case regex cannot see ────────────────────────────────────

def _exempt(value: str, gazetteer: Any) -> bool:
    return _is_place_or_religion(value) or (gazetteer is not None and gazetteer.allows(value))


def _caps_names(view: str) -> list[tuple[int, int]]:
    spans = []
    for m in _CAPS_RUN.finditer(view):
        line_start = view.rfind("\n", 0, m.start()) + 1
        line_end = view.find("\n", m.end())
        line = view[line_start:line_end if line_end != -1 else len(view)]
        if not any(c.islower() for c in line):
            continue  # an all-caps heading line, not a name inside prose
        words = list(_WORD.finditer(m.group(0)))
        i = 0
        while i < len(words):
            if _fold(words[i].group(0)) not in VN_SURNAMES:
                i += 1
                continue
            j = i + 1
            while (j < len(words) and j - i < MAX_NAME_WORDS
                   and is_vn_syllable(words[j].group(0))):
                j += 1
            if j - i >= 2:
                spans.append((m.start() + words[i].start(), m.start() + words[j - 1].end()))
            i = max(j, i + 1)
    return spans


def _lower_names(view: str) -> list[tuple[int, int]]:
    data = _data()
    words = list(_WORD.finditer(view))

    def adjacent(a: int, b: int) -> bool:
        return (b < len(words) and words[b].group(0).islower()
                and not view[words[a].end():words[b].start()].strip()
                and is_vn_syllable(words[b].group(0)))

    spans = []
    for i, w in enumerate(words):
        text = w.group(0)
        # #2840: family name and marker are tone-exact when typed with diacritics —
        # folded, the clause "đó thì sao" read as Đỗ + Thị + a given name.
        if not (text.islower() and is_surname_word(text) and adjacent(i, i + 1)
                and spelled_as(words[i + 1].group(0), data["markers"])
                and adjacent(i + 1, i + 2)):
            continue
        if f"{_norm(words[i + 1].group(0))} {_norm(words[i + 2].group(0))}" in data["blockers"]:
            continue  # accent-exact: an unaccented pair is ambiguous and masks
        last = i + 2
        if adjacent(last, last + 1) and _fold(words[last + 1].group(0)) not in data["stopwords"]:
            last += 1
        spans.append((w.start(), words[last].end()))
    return spans


def _names(text: str, view: str, gazetteer: Any) -> list[Finding]:
    out = []
    for start, end in _caps_names(view) + _lower_names(view):
        value = text[start:end]
        if not _exempt(value, gazetteer):
            out.append(("NAME", value, start, end))
    return out


# ── entry points ─────────────────────────────────────────────────────────────

def find_pattern_identities(text: str, view: str, gazetteer: Any, links,
                            link_hosts: frozenset[str] = frozenset(), *,
                            names: bool = True) -> list[Finding]:
    """Findings of every family above. ``view`` is ``text`` with links blanked (names
    never cross a link); numbers and emails are read from ``text`` itself.
    ``names=False`` (``RedactionPolicy.mask_names``) drops the NAME family."""
    found = _numbers(text, links, link_hosts)
    return found + _names(text, view, gazetteer) if names else found


def resolve_overlaps(findings: list[Finding]) -> list[Finding]:
    """Non-overlapping findings, longest span first (ties: first found), returned
    right-to-left so callers can splice tokens without shifting offsets.

    Two recognisers may claim one number (an MST-shaped mobile, a phone in an account
    context): splicing both would corrupt the text, so the wider span wins and the
    other is dropped — the value is masked either way."""
    kept: list[Finding] = []
    starts: list[int] = []          # starts of ``spans`` (kept, non-overlapping, sorted)
    spans: list[tuple[int, int]] = []
    for f in sorted(findings, key=lambda f: -(f[3] - f[2])):
        i = bisect.bisect_left(starts, f[2])
        if i > 0 and spans[i - 1][1] > f[2]:
            continue                # the kept span on the left reaches into ``f``
        if i < len(spans) and spans[i][0] < f[3]:
            continue                # the kept span on the right starts inside ``f``
        starts.insert(i, f[2])
        spans.insert(i, (f[2], f[3]))
        kept.append(f)
    return sorted(kept, key=lambda f: f[2], reverse=True)


__all__ = ["DATA_FILE", "MAX_NAME_WORDS", "data_version", "find_pattern_identities",
           "is_vn_phone", "resolve_overlaps"]
