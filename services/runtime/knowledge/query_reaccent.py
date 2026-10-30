"""Put an unaccented question back into the corpus's script for the VECTOR leg (R-8).

**The gap** (spec ``kb-learning-loop`` R-8, RCA 2026-10-29: 9 questions typed without
diacritics failed although a Q&A row answered them verbatim). The two retrieval legs
treat a missing tone mark very differently:

* the LEXICAL leg is already script-blind on both sides — ``kb_chunk.tsv`` is
  generated over ``kb_unaccent(section_path || text)`` (migration
  ``knowledge_policy_kb._chunk_ddl``) and the query goes through ``kb_unaccent`` too
  (:func:`lexical_leg.or_tsquery`), so no migration is needed there;
* the VECTOR leg compares the question's embedding with embeddings of ACCENTED text.
  "chua nhan duoc hop dong thu viec" is, to the embedder, a different string in a
  different script from every passage it is compared against.

**Why restore the query rather than fold the corpus.** Folding the QUERY changes
nothing (an unaccented question is already folded) and folding an accented one only
makes it worse. Folding BOTH sides would mean a second embedding of every chunk — the
whole index twice, re-embedded on every ingest — for 3 % of traffic, and an embedder
that was trained on accented text. The reranker can fold both sides cheaply because
it sees both texts per call (``rerank._fold_payload_if_unaccented``); the vector leg
cannot. So the question is brought INTO the corpus's script instead, from words the
corpus itself contains.

**How** (deterministic, no model — grounding, not "a smarter model"): the lexical
leg's own candidates for this question are the tenant's text that already matched it
in folded form. Each unaccented token takes the accented spelling those passages use
for it — the spelling of the BIGRAM it forms with a neighbour first (Vietnamese
syllables are ambiguous alone, "nhan" → nhân/nhận, far less in pairs), then the most
frequent single-word spelling, else the token unchanged. The caller UNIONS the two
vector searches (:func:`merge_vector_rows`), so a wrong restoration can only add
candidates, never remove the ones the question as typed found.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, Sequence

from .lexical_leg import _ascii_fold

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def is_unaccented(text: str) -> bool:
    """True when ``text`` has letters and folding it changes nothing but case.

    The same definition as ``rerank._is_unaccented`` (decided by the fold itself, so
    the predicate and the transform cannot disagree); a partially accented question
    is ACCENTED — the user has a Vietnamese keyboard and typed what they meant."""
    raw = text or ""
    return any(ch.isalpha() for ch in raw) and _ascii_fold(raw) == raw.lower()


def _spellings(texts: Iterable[str]) -> dict[tuple[str, ...], Counter]:
    """Folded key → counts of its accented spellings, for words AND bigrams.

    A word's key is ``(fold,)``; a bigram's is ``(fold1, fold2)`` and its spelling
    the accented pair."""
    seen: dict[tuple[str, ...], Counter] = {}
    for text in texts:
        tokens = [t.lower() for t in _WORD_RE.findall(text or "")]
        for index, token in enumerate(tokens):
            seen.setdefault((_ascii_fold(token),), Counter())[(token,)] += 1
            if index + 1 < len(tokens):
                pair = (token, tokens[index + 1])
                key = (_ascii_fold(pair[0]), _ascii_fold(pair[1]))
                seen.setdefault(key, Counter())[pair] += 1
    return seen


def _best(seen: dict[tuple[str, ...], Counter], key: tuple[str, ...]):
    """Most frequent spelling for ``key`` (ties → lexicographically first)."""
    found = seen.get(key)
    if not found:
        return None
    return sorted(found.items(), key=lambda item: (-item[1], item[0]))[0][0]


def restore(question: str, passages: Sequence[str]) -> str:
    """``question`` re-spelt with the accents ``passages`` use, or unchanged.

    Unchanged when the question already carries a diacritic, or when no passage
    spells any of its words differently — the caller treats "unchanged" as "no
    second vector search". Pure.
    """
    if not is_unaccented(question) or not passages:
        return question
    seen = _spellings(passages)
    tokens = _WORD_RE.findall(question.lower())
    out: list[str] = []
    for index, token in enumerate(tokens):
        spelt = None
        if index + 1 < len(tokens):
            pair = _best(seen, (token, tokens[index + 1]))
            spelt = pair[0] if pair else None
        if spelt is None and index > 0:
            pair = _best(seen, (tokens[index - 1], token))
            spelt = pair[1] if pair else None
        if spelt is None:
            word = _best(seen, (token,))
            spelt = word[0] if word else None
        out.append(spelt or token)
    restored = " ".join(out)
    return question if restored == " ".join(tokens) else restored


def passages_of(rows: Sequence[dict[str, Any]]) -> list[str]:
    """The text a restoration may draw its spellings from: each lexical row's
    address and body — exactly what its ``tsv`` (and so its match) was built over."""
    return [f"{row.get('section_path') or ''} {row.get('text') or ''}" for row in rows]


def merge_vector_rows(
    first: Sequence[dict[str, Any]], second: Sequence[dict[str, Any]], *, top_k: int,
) -> list[dict[str, Any]]:
    """UNION of two vector-leg results, best cosine similarity per chunk, ``top_k``.

    Both searches ran in the same embedding space, so their ``leg_score`` (cosine
    similarity) is comparable; ties break on ``chunk_id`` like the leg's own ORDER BY.
    With ``second`` empty this returns ``first`` unchanged (same rows, same order).
    """
    if not second:
        return list(first)
    best: dict[int, dict[str, Any]] = {}
    for row in (*first, *second):
        cid = int(row["chunk_id"])
        kept = best.get(cid)
        if kept is None or float(row.get("leg_score") or 0.0) > float(
                kept.get("leg_score") or 0.0):
            best[cid] = row
    ordered = sorted(best.values(),
                     key=lambda r: (-float(r.get("leg_score") or 0.0), int(r["chunk_id"])))
    return ordered[: max(1, int(top_k))]


__all__ = ["is_unaccented", "merge_vector_rows", "passages_of", "restore"]
