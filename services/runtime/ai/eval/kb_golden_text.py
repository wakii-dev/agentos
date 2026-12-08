"""Deterministic Vietnamese text utilities shared by the KB golden set (R-33, T-26).

ONE home for every text rule the golden set depends on, because the builder and
the scorer MUST agree: the builder extracts ``key_facts`` from a reference answer
with :func:`extract_key_facts`, and the scorer later asks "is this fact in the
reply?" with :func:`fact_in_text`. If the two sides normalised numbers
differently, recall would be measured against a moving target (a boundary-shape
bug — see ``.kiro/steering/rules.md`` §8.5). Keeping both directions in
this module makes that impossible.

Nothing here calls an LLM or the network: every transform is a pure function of
its input, so a rebuilt golden set is byte-identical and two runs are comparable.

Three groups:

* **Numbers / facts** — Vietnamese writes thousands with ``.`` and decimals with
  ``,`` (``1.500.000``, ``0,5``), while the same amount may come back from the
  model as ``1500000`` or ``1,500,000``. Comparison therefore happens on a
  normalised digit form, never on the surface string.
* **Paraphrase** — the deterministic "how a real employee actually types"
  rewrites (diacritic-less, teencode, GenZ openers). Variant choice is a stable
  hash of the question, so question → paraphrase is reproducible without RNG
  state leaking across rows.
* **Language** — diacritic ratio + Vietnamese function words, used to check the
  assistant answered in Vietnamese (R-32 persona speaks Vietnamese).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

# ── numbers & key facts ──────────────────────────────────────────────────────

#: A number as written in Vietnamese business text: optional grouping with ``.``
#: or ``,`` (``1.500.000``), or a plain/decimal run (``12``, ``0,5``).
#: MUST stay a non-capturing group: it is interpolated into larger patterns, and
#: a bare top-level ``|`` would make the trailing unit optional (so ``350.000``
#: alone would satisfy the "money" pattern).
_NUMBER = r"(?:\d{1,3}(?:[.\u00a0,]\d{3})+|\d+(?:[.,]\d+)?)"

#: Units that make a bare number a *fact* worth checking. Ordered longest-first
#: inside each alternation so ``triệu`` wins over ``tr``.
_MONEY_UNIT = r"(?:đồng|đ|vnđ|vnd|triệu|tỷ|tỉ|nghìn|ngàn|k)"
_PERIOD_UNIT = (
    r"(?:ngày|đêm|tháng|năm|tuần|giờ|phút|lần|lượt|ca|đợt|kỳ|người|suất|bậc|cấp"
    r"|%|phần trăm)"
)

#: Dates: ``30/09/2026``, ``1/6/25``, ``01-06-2026``.
_DATE = r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?"

_FACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("date", re.compile(rf"\b{_DATE}\b")),
    ("percent", re.compile(rf"{_NUMBER}\s*(?:%|phần trăm)", re.IGNORECASE)),
    ("money", re.compile(rf"{_NUMBER}\s*{_MONEY_UNIT}\b", re.IGNORECASE)),
    ("period", re.compile(rf"{_NUMBER}\s*{_PERIOD_UNIT}\b", re.IGNORECASE)),
    # A grouped number on its own (``1.500.000``) is an amount even with the unit
    # in a neighbouring cell — common in the HR sheets' table-derived answers.
    ("amount", re.compile(r"\b\d{1,3}(?:[.\u00a0,]\d{3})+\b")),
)

#: Cap per reference answer. An answer listing 40 numbers would make "recall"
#: measure transcription, not correctness; the first few carry the decision.
MAX_KEY_FACTS = 8

_GROUPED = re.compile(r"(?<!\d)(\d{1,3})((?:[.\u00a0,]\d{3})+)(?!\d)")


def normalise_numbers(text: str) -> str:
    """Collapse Vietnamese thousand grouping so ``1.500.000`` → ``1500000``.

    Only runs of *exactly* three digits are treated as grouping, so a decimal
    (``0,5``) and a date (``30/09/2026``) are left alone.
    """
    if not text:
        return ""
    normalised = unicodedata.normalize("NFC", text)
    return _GROUPED.sub(lambda m: m.group(1) + re.sub(r"[.\u00a0,]", "", m.group(2)),
                        normalised)


def fact_key(fact: str) -> str:
    """Comparable form of a key fact: lowercased, ungrouped, whitespace-free.

    ``"1.500.000 đồng"`` and ``"1500000đ"`` both reduce to ``1500000đ`` only
    after unit folding, which this deliberately does NOT do — the fact keeps its
    unit so ``12 ngày`` never matches ``12 tháng``. What it does fold is the
    grouping and the spacing, which carry no meaning.
    """
    folded = normalise_numbers(fact).lower()
    folded = folded.replace("\u00a0", " ")
    folded = re.sub(r"\s+", "", folded)
    return folded.replace("vnđ", "đ").replace("vnd", "đ").replace("đồng", "đ")


def extract_key_facts(text: str, *, limit: int = MAX_KEY_FACTS) -> list[str]:
    """Numbers / dates / amounts a correct answer has to reproduce.

    Returns surface strings in order of first appearance, de-duplicated by
    :func:`fact_key`, longest match preferred when two patterns overlap (so
    ``1.500.000 đồng`` is kept and the bare ``1.500.000`` inside it dropped).
    """
    if not text:
        return []
    source = unicodedata.normalize("NFC", text)
    spans: list[tuple[int, int, str]] = []
    for _kind, pattern in _FACT_PATTERNS:
        for match in pattern.finditer(source):
            spans.append((match.start(), match.end(), match.group(0).strip()))
    # Longest-first at each start offset, then drop spans contained in a kept one.
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    kept: list[tuple[int, int, str]] = []
    for start, end, surface in spans:
        if any(start >= k_start and end <= k_end for k_start, k_end, _ in kept):
            continue
        kept.append((start, end, surface))
    facts: list[str] = []
    seen: set[str] = set()
    for _start, _end, surface in sorted(kept, key=lambda s: s[0]):
        key = fact_key(surface)
        if not key or key in seen:
            continue
        seen.add(key)
        facts.append(re.sub(r"\s+", " ", surface))
        if len(facts) >= limit:
            break
    return facts


def _joined_code(haystack: str, start: int, key: str) -> bool:
    """Is the CODE-shaped ``key`` (it holds a hyphen, e.g. ``hs-01``) found at ``start``
    the TAIL of a longer code — preceded by a hyphen glued to a letter/digit
    ("gmt-hs-01")? Only the left side is guarded: a prefix-style marker ("sk-ant") must
    still match the longer token it opens ("sk-ant-…"). A plain fact ("9 ngày") is never
    code-guarded: "6-9 ngày" still states it."""
    if "-" not in key.strip("-") or not key[0].isalnum() or start < 2:
        return False
    return haystack[start - 1] == "-" and haystack[start - 2].isalnum()


def fact_in_text(fact: str, text: str) -> bool:
    """Is ``fact`` present in ``text``, ignoring grouping/spacing differences?

    Digit-boundary guarded: ``12`` must not be satisfied by ``120``. Code-boundary
    guarded too (#2876): the code ``HS-01`` is not satisfied by the longer code
    ``GMT-HS-01`` — a hyphen joining letters/digits BEFORE it makes it another code.
    """
    key = fact_key(fact)
    if not key:
        return False
    haystack = fact_key(text)
    if key not in haystack:
        return False
    for match in re.finditer(re.escape(key), haystack):
        before = haystack[match.start() - 1] if match.start() else ""
        after = haystack[match.end()] if match.end() < len(haystack) else ""
        if (before.isdigit() and key[0].isdigit()) or (after.isdigit() and key[-1].isdigit()):
            continue
        if _joined_code(haystack, match.start(), key):
            continue
        return True
    return False


def fact_recall(facts: list[str], text: str) -> tuple[int, list[str]]:
    """``(hits, missing)`` for ``facts`` against ``text``."""
    missing = [f for f in facts if not fact_in_text(f, text)]
    return len(facts) - len(missing), missing


# ── language check ───────────────────────────────────────────────────────────

_VN_DIACRITICS = set(
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợ"
    "ùúủũụưừứửữựỳýỷỹỵ"
)
_VN_WORDS = (
    "của", "được", "không", "trong", "khi", "theo", "và", "là", "với", "cho",
    "bạn", "nhân viên", "ngày", "công ty", "nhé", "ạ",
)


def diacritic_ratio(text: str) -> float:
    """Share of alphabetic characters carrying a Vietnamese diacritic."""
    lowered = unicodedata.normalize("NFC", text or "").lower()
    letters = [c for c in lowered if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if c in _VN_DIACRITICS) / len(letters)


def is_vietnamese(text: str) -> bool:
    """Heuristic: diacritics present, or enough Vietnamese function words.

    The second leg matters because a short correct reply can be almost
    diacritic-free (``"Có 12 ngay"``) and because employees read ASCII-folded
    Vietnamese as Vietnamese.
    """
    body = (text or "").strip()
    if not body:
        return False
    if diacritic_ratio(body) >= 0.02:
        return True
    lowered = strip_diacritics(body).lower()
    hits = sum(1 for w in _VN_WORDS if strip_diacritics(w).lower() in lowered)
    return hits >= 2


def strip_diacritics(text: str) -> str:
    """ASCII-fold Vietnamese (``nghỉ phép`` → ``nghi phep``), keeping case."""
    decomposed = unicodedata.normalize("NFD", text or "")
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.replace("Đ", "D").replace("đ", "d")


# ── paraphrase ───────────────────────────────────────────────────────────────

#: Teencode substitutions applied on word boundaries. Deliberately MEANING
#: PRESERVING — only forms a Vietnamese reader expands unambiguously. Anything
#: that could change the asked fact (e.g. abbreviating a unit) is excluded.
_TEENCODE: tuple[tuple[str, str], ...] = (
    ("không", "ko"), ("được", "dc"), ("bao nhiêu", "bn"), ("như thế nào", "ntn"),
    ("thế nào", "the nao"), ("mình", "mk"), ("với", "vs"), ("những", "nhg"),
    ("gì", "j"), ("vậy", "v"), ("biết", "bit"), ("giờ", "h"),
)

_OPENERS = ("cho mình hỏi", "cho em hỏi với", "ê cho hỏi cái", "hỏi nhanh cái")
_CLOSERS = ("ạ", "nhỉ", "vậy ạ", "nha")


def _apply_teencode(text: str) -> str:
    out = text
    for long_form, short in _TEENCODE:
        out = re.sub(rf"(?<![\w]){re.escape(long_form)}(?![\w])", short, out,
                     flags=re.IGNORECASE)
    return out


def question_body(question: str) -> str:
    """Question without trailing punctuation and with a lowered first letter."""
    trimmed = re.sub(r"[?.!\s]+$", "", (question or "").strip())
    if trimmed[:1].isupper() and not trimmed[:4].isupper():
        trimmed = trimmed[0].lower() + trimmed[1:]
    return trimmed


def _v_opener(question: str, slot: int) -> str:
    return f"{_OPENERS[slot % len(_OPENERS)]} {question_body(question)} {_CLOSERS[slot % len(_CLOSERS)]}?"


def _v_teencode(question: str, slot: int) -> str:
    return f"{_apply_teencode(question_body(question))} {_CLOSERS[(slot + 1) % len(_CLOSERS)]}?"


def _v_nodiacritic(question: str, _slot: int) -> str:
    return f"{strip_diacritics(question_body(question))}?"


def _v_genz(question: str, slot: int) -> str:
    opener = _OPENERS[(slot + 2) % len(_OPENERS)]
    return f"{opener} {_apply_teencode(question_body(question))} {_CLOSERS[slot % len(_CLOSERS)]}?"


def _v_flat(question: str, _slot: int) -> str:
    return strip_diacritics(_apply_teencode(question_body(question)))


#: Paraphrase variants, index-stable: ``PARAPHRASE_VARIANTS[i]`` keeps its
#: meaning across rebuilds so ``kind='paraphrase'`` stays comparable run to run.
PARAPHRASE_VARIANTS = (
    ("opener", _v_opener),
    ("teencode", _v_teencode),
    ("nodiacritic", _v_nodiacritic),
    ("genz", _v_genz),
    ("flat", _v_flat),
)


def stable_slot(text: str, modulus: int) -> int:
    """Deterministic 0..modulus-1 slot from ``text`` (no RNG state involved)."""
    if modulus <= 0:
        raise ValueError("modulus must be positive")
    digest = hashlib.sha256((text or "").encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % modulus


def paraphrase(question: str, *, variant: int | None = None) -> tuple[str, str]:
    """``(paraphrased_question, variant_name)`` — deterministic, no LLM.

    ``variant=None`` picks the variant from a stable hash of the question, so the
    same question always yields the same paraphrase.
    """
    slot = stable_slot(question, len(PARAPHRASE_VARIANTS)) if variant is None else variant
    name, fn = PARAPHRASE_VARIANTS[slot % len(PARAPHRASE_VARIANTS)]
    return re.sub(r"\s+", " ", fn(question, slot)).strip(), name


# ── follow-up topic ──────────────────────────────────────────────────────────

_STOP_PREFIX = re.compile(
    r"^(?:cho\s+(?:tôi|mình|em)\s+hỏi|tôi\s+(?:muốn|cần)|mình\s+(?:muốn|cần)|"
    r"em\s+(?:muốn|cần)|xin\s+hỏi|hỏi)\s+", re.IGNORECASE)


def topic_phrase(question: str, *, max_words: int = 7) -> str:
    """Short noun-ish phrase for an ellipsis follow-up ("vậy còn … thì sao?").

    Deterministic and intentionally crude: drop a leading politeness frame, cut
    at the first clause separator, keep at most ``max_words`` words. It only has
    to name the next topic well enough for the R-29 rewrite to resolve it.
    """
    body = question_body(_STOP_PREFIX.sub("", (question or "").strip()))
    clause = re.split(r"[,;:(]| thì | mà | nếu ", body, maxsplit=1)[0]
    words = clause.split()
    return " ".join(words[:max_words]).strip() or body[:60]


__all__ = [
    "MAX_KEY_FACTS", "PARAPHRASE_VARIANTS", "diacritic_ratio", "extract_key_facts",
    "fact_in_text", "fact_key", "fact_recall", "is_vietnamese", "normalise_numbers",
    "paraphrase", "question_body", "stable_slot", "strip_diacritics",
    "topic_phrase",
]
