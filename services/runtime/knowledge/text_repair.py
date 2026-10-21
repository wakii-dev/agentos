"""Rejoin extraction-split Vietnamese syllables, and measure what stays broken (R-12).

Why this exists
---------------
Some PDF producers emit one syllable as several positioned text runs, and the
extractor renders a space between them::

    "chính th ức tính đ ến th ời đi ểm ch ốt"   ← what extraction gives us
    "chính thức tính đến thời điểm chốt"        ← what the document says

Measured on the live corpus (156 documents, local kind cluster, 2026-10-16):
**93 of 2 142 chunks (4,3 %)** carry at least one split syllable, and the worst
document ("Hướng dẫn Chấm công app EHO") has 23 % of its word tokens broken.
Retrieval then misses the term, the verifier cannot tie a claim to the passage,
and the employee is refused text the KB actually holds (spec E-19 / N12).

The rule, and why it cannot invent words
----------------------------------------
Vietnamese writes one syllable per space-separated token, and a syllable is
``onset? + vowel nucleus + coda?``. So **a token with no vowel is not a word** —
it can only be a piece of one. That is the entire signal, and it is deterministic:

1. **forward (onset)** — the fragment opens the syllable that follows: accumulate
   tokens, one single space at a time, until the accumulation is a valid syllable
   (``th`` + ``ức`` → ``thức``; ``k`` + ``h`` + ``á`` → ``khá``);
2. **backward (coda)** — a fragment that is a valid coda closes the syllable
   before it (``cậ`` + ``p`` → ``cập``; ``ứ`` + ``ng`` → ``ứng``).

Forward is tried FIRST and that order is load-bearing: in ``truy c ậ p`` both
readings are shape-valid (``truyc`` satisfies the coda rule) and only the forward
one is right — same for ``của n gười``, where backward would produce ``củan``.
Every join is validated by :func:`is_syllable`, and only a SINGLE space may be
consumed, which structurally puts a list marker (``c) nội dung``), a unit
(``5 tr``, ``2 kg``), an acronym (``HR``, ``BHXH``) and any line break out of
reach. Verified on the whole corpus: 60 of 156 documents contain fragments, the
pass is a byte-for-byte no-op on the other 96, and a second pass changes nothing.

What it deliberately does NOT do
--------------------------------
A split whose BOTH halves carry a vowel (``đi ểm`` → ``điểm``, ``tả i`` → ``tải``)
cannot be resolved without a Vietnamese WORD list: ``đi``, ``ểm``, ``tả`` and
``i`` are all phonotactically possible syllables, so a rule that joined them would
also join the perfectly good ``cửa ở đây`` into ``cửaở``. Those are left alone —
"held back for a human" is recoverable, a corrupted policy is not (rules.md §0:
fail-loud or degrade-to-resolvable, never silently wrong). An extraction mangled
far enough that those leftovers dominate is caught by :data:`BROKEN_RATIO_MAX`
instead: :func:`broken_ratio` says how broken the text was, and a document over
the threshold is refused at parse time rather than published.
"""
from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

#: Vowel letters, every tone/diacritic form. A token containing none of these is
#: not a Vietnamese word — the one fact the whole repair rests on.
VOWELS = frozenset(
    "aăâeêioôơuưy"
    "áàảãạắằẳẵặấầẩẫậ"
    "éèẻẽẹếềểễệ"
    "íìỉĩị"
    "óòỏõọốồổỗộớờởỡợ"
    "úùủũụứừửữự"
    "ýỳỷỹỵ"
)

#: Syllable onsets, LONGEST FIRST — :func:`_onset_of` takes the first match, so
#: ``ngh`` must be tried before ``ng`` before ``n``.
ONSETS: tuple[str, ...] = (
    "ngh", "ch", "gh", "gi", "kh", "ng", "nh", "ph", "qu", "th", "tr",
    "b", "c", "d", "đ", "g", "h", "k", "l", "m", "n", "p", "r", "s", "t", "v", "x",
)

#: Syllable codas. Also the closed set the backward rule may attach.
CODAS = frozenset({"c", "ch", "m", "n", "ng", "nh", "p", "t"})

#: Fragments longer than this are not an onset/coda of anything (the longest
#: Vietnamese onset is ``ngh``) — such a token is an abbreviation (``fpt``, ``ssc``,
#: ``km``), never a syllable piece.
MAX_FRAGMENT_LEN = 3
#: How many tokens one join may consume. ``k h á m`` needs 3; nothing real needs
#: more, and a bound keeps a pathological line from quadratic scanning.
MAX_JOIN_SPAN = 4
#: Longest vowel run a syllable nucleus may have (``uyê``, ``oai``, ``ươ``).
MAX_NUCLEUS_LEN = 3

#: Above this fraction of broken word tokens an extraction is not trusted: the
#: document is refused at parse time (``source_parse``) and, for any path that
#: stores text without passing through the repair, held back by the publish gate
#: (``doc_quality``). Owned here because this module owns the measurement
#: (rules.md §13.1 Core: a threshold lives in the module that measures it).
#:
#: Calibrated on the live corpus (156 documents, local kind cluster, 2026-10-16),
#: not guessed. Every document that reads correctly after the repair measures
#: ≤ 0,043 ("Level Chuyên môn Tư vấn" 0,043 · FPTCare_4 0,031 · "Đi công tác"
#: 0,021); the two whose text stays unreadable measure 0,135 ("Hướng dẫn tạo yêu
#: cầu cấp VPN") and 0,463 ("Hướng dẫn Chấm công app EHO"). 0,10 sits between the
#: two clusters with margin on both sides.
BROKEN_RATIO_MAX = 0.10

#: Letter runs. Splitting on this keeps the separators, so a join can require that
#: exactly one space — not a newline, comma or bracket — sits between two pieces.
_WORDS = re.compile(r"([^\W\d_]+)", re.UNICODE)
_JOINABLE = frozenset(ONSETS) | CODAS


class RepairResult(NamedTuple):
    """Outcome of one repair pass.

    ``joins`` counts syllables rebuilt, ``word_tokens`` the tokens in the REPAIRED
    text (the denominator of :func:`broken_ratio`), and ``residual`` the fragments
    that are provably not words yet could not be attached to either neighbour —
    the signal that extraction produced something no rule can mend.
    """

    text: str
    joins: int
    word_tokens: int
    residual: int


def _onset_of(lowered: str) -> str:
    for onset in ONSETS:
        if lowered.startswith(onset):
            return onset
    return ""


def is_syllable(word: str) -> bool:
    """Is ``word`` a phonotactically possible Vietnamese syllable?

    Shape check only (``onset? + nucleus + coda?``), never a dictionary: it decides
    whether a JOIN is allowed, and it is deliberately strict about the parts that
    stop bad joins — the nucleus must start with a vowel (so ``ng`` + ``account``
    stays apart) and the coda must be one of :data:`CODAS` (so ``nh`` + ``chỉ``
    does too).
    """
    lowered = word.lower()
    if not lowered or not lowered.isalpha():
        return False
    rest = lowered[len(_onset_of(lowered)):]
    if not rest:
        return False                      # bare onset: "kh" is not a syllable
    nucleus = 0
    while nucleus < len(rest) and rest[nucleus] in VOWELS:
        nucleus += 1
    if nucleus == 0 or nucleus > MAX_NUCLEUS_LEN:
        return False
    coda = rest[nucleus:]
    return coda == "" or coda in CODAS


def is_fragment(token: str) -> bool:
    """Is ``token`` provably a piece of a syllable rather than a word?

    True only for a short letter run with NO vowel. An all-caps run of 2+ letters
    is an acronym (``HR``, ``BHXH``, ``XML``) and is excluded; a single capital is
    not, because ``B ước`` is exactly the break we must mend.
    """
    if not token or not token.isalpha():
        return False
    if any(char in VOWELS for char in token.lower()):
        return False
    if len(token) > 1 and token.isupper():
        return False
    return len(token) <= MAX_FRAGMENT_LEN


def _is_piece(token: str) -> bool:
    """May ``token`` be consumed as a MIDDLE element of a multi-token join?

    Either a vowel-less fragment (``h`` in ``k h á m``) or a bare vowel run
    (``á``). Both are shapes that cannot close a syllable on their own, so
    accumulating through them cannot swallow a real word.
    """
    lowered = token.lower()
    if is_fragment(token):
        return True
    return (bool(lowered) and lowered.isalpha()
            and len(lowered) <= MAX_NUCLEUS_LEN
            and all(char in VOWELS for char in lowered))


def _tokenize(text: str) -> list[tuple[str, str]]:
    """``text`` → ``[(separator_before, word), …]`` covering it with no loss."""
    parts = _WORDS.split(text)
    return [(parts[i], parts[i + 1] if i + 1 < len(parts) else "")
            for i in range(0, len(parts), 2)]


def _forward_join(pairs: list[tuple[str, str]], index: int) -> tuple[str, int] | None:
    """Accumulate from ``pairs[index]`` to the SHORTEST valid syllable.

    Returns ``(syllable, tokens_consumed_after_index)`` or ``None``. The next token
    is always TRIED first (so ``th`` + ``ức`` lands immediately); accumulation only
    continues through a token that could not stand alone anyway.
    """
    accumulated = pairs[index][1]
    for step in range(1, MAX_JOIN_SPAN):
        if index + step >= len(pairs):
            return None
        separator, following = pairs[index + step]
        if separator != " " or not following or not following.isalpha():
            return None
        candidate = accumulated + following
        if is_syllable(candidate):
            return candidate, step
        if not _is_piece(following):
            return None
        accumulated = candidate
    return None


def repair_spacing(text: str) -> RepairResult:
    """Rejoin split syllables in ``text``. Pure, deterministic and idempotent.

    Idempotence matters twice over: the re-ingest CLI must be re-runnable (V-19),
    and a pass that kept finding new joins would mean the rules disagree with each
    other. Both are pinned by tests and were verified over the whole live corpus.

    The text is NFC-normalised first — decomposed input would put a combining tone
    mark in its own token and every syllable would look broken.
    """
    if not text:
        return RepairResult(text, 0, 0, 0)
    pairs = _tokenize(unicodedata.normalize("NFC", text))
    out: list[str] = []
    joins = word_tokens = residual = 0
    index = 0
    while index < len(pairs):
        separator, word = pairs[index]
        if not word or not is_fragment(word):
            out += [separator, word]
            word_tokens += 1 if word else 0
            index += 1
            continue
        forward = _forward_join(pairs, index)
        if forward is not None:
            syllable, consumed = forward
            out += [separator, syllable]
            joins += 1
            word_tokens += 1             # consumed tokens became ONE syllable
            index += consumed + 1
            continue
        if (out and separator == " " and word.lower() in CODAS and out[-1]
                and is_syllable(out[-1] + word)):
            out[-1] += word              # merged into an already-counted token
            joins += 1
            index += 1
            continue
        if word.lower() in _JOINABLE and separator == " " and _space_follows(pairs, index):
            # Provably not a word, and neither neighbour can take it: extraction
            # produced something the rules cannot mend. Counted, never guessed.
            residual += 1
        out += [separator, word]
        word_tokens += 1
        index += 1
    return RepairResult("".join(out), joins, word_tokens, residual)


def _space_follows(pairs: list[tuple[str, str]], index: int) -> bool:
    """Is the fragment at ``index`` space-delimited on its right as well?

    A fragment hugging punctuation (``c) …``, ``mục b.``) is an enumeration label,
    not a broken syllable, and must not inflate the residual count.
    """
    return index + 1 < len(pairs) and pairs[index + 1][0] == " "


def broken_ratio(text: str) -> float:
    """Fraction of ``text``'s word tokens that are broken syllables (0.0 … 1.0).

    "Broken" = a split this module can prove and rebuild, so the number says how
    mangled the extraction of THIS text is. Measured on ``text`` as given, which
    makes it re-derivable from ``kb_document.content`` at any time — the parse-time
    refusal, the publish gate, the re-ingest selection and the ops SQL therefore
    all read one number instead of four estimates. A document that went through
    :func:`repair_spacing` measures 0,0 by construction, so a non-zero value on
    stored content means that text never passed the repair and wants a re-ingest.

    Matches the ``kb_document.broken_space_ratio`` CHECK (a ratio, not a percent).
    """
    result = repair_spacing(text)
    if result.word_tokens <= 0:
        return 0.0
    return result.joins / result.word_tokens


def measure(text: str) -> dict[str, object]:
    """The R-12 measurements for ``kb_document.quality_flags`` (one shape, one place).

    ``broken_tokens`` are the splits a repair can rebuild (the gate's input);
    ``unrepairable`` are fragments provably not words that neither neighbour can
    take — extraction damage no rule can mend, reported so a human can see WHY a
    document was held rather than being told only that it was.
    """
    result = repair_spacing(text)
    tokens = result.word_tokens
    return {
        "word_tokens": tokens,
        "broken_tokens": result.joins,
        "unrepairable": result.residual,
        "broken_ratio": round(result.joins / tokens, 4) if tokens else 0.0,
    }


__all__ = [
    "BROKEN_RATIO_MAX", "CODAS", "MAX_FRAGMENT_LEN", "MAX_JOIN_SPAN", "ONSETS",
    "RepairResult", "VOWELS",
    "broken_ratio", "is_fragment", "is_syllable", "measure", "repair_spacing",
]
