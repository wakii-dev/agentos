"""The LEXICAL half of hybrid KB retrieval: query text, match rule, SQL, probe.

Split out of :mod:`services.runtime.knowledge.hybrid` so the lexical rule has ONE
owner (hybrid keeps the vector leg, the fusion and the entry point). Everything
here is about the same question — *which of the question's words does this passage
contain, and is that enough?* — in four parts:

:func:`fts_query_text`
    the text handed to Postgres: the question minus question-filler words
:data:`MIN_SHOULD_MATCH` / :data:`SUPPORTED`
    the rule — a passage must contain at least half of the question's distinct
    lexemes
:func:`leg_sql`
    the leg: every chunk satisfying the rule (or an entity-expansion term),
    ``top_k`` of them, ordered by ``ts_rank_cd`` cover density
:func:`probe_sql` / :func:`support_rank`
    the rule asked about a candidate the leg did not rank

**Why the probe exists.** Before it, the rule did double duty inside the leg: a
candidate FILTER *and* a ``top_k`` candidate CUT. Downstream (``kb_answer``) reads
"the leg returned this chunk" (``fts_rank is not None``) as *"this passage has
lexical support"* and drops everything else before the composer — so the pool cut
silently became a support verdict. A passage that satisfies the rule can still be
absent from the leg because twenty chunks with denser term covers came first, and
it was then discarded as *unsupported*.

Measured on the live corpus (2026-10-13, 801 chunks, tenant fptshop): for "nhân
viên bình thường thì nhận lương ngày nào?" the passage that answers it ("Công ty
chi trả lương vào ngày 15 hàng tháng") matched 3 of the question's 6 lexemes and
was **vector rank 1**, yet its cover density put it 56th of 120 lexical
candidates ⇒ no ``fts_rank`` ⇒ dropped, and the turn answered from the "nhân viên
thôi việc" passage instead (TD-0330). 7 of 7 ways of asking failed the same way.

Design invariants (pinned by tests):

* The probe only ever asks about chunk ids a leg already nominated — it can NOT
  introduce a candidate retrieval would not otherwise have considered.
* Every probed row gets the SAME fusion rank (:func:`support_rank` =
  ``top_k + 1``), so the probe cannot re-order two passages on a lexical opinion
  it does not have, and stays strictly weaker than a genuine rank-``top_k`` hit.
* The probe uses the question's OWN lexemes only — not the entity-expansion
  branch, which widens candidate GENERATION and is not evidence that a passage
  addresses the question.
"""
from __future__ import annotations

import unicodedata

#: Lexical-support probe (TD-0329 / TD-0330) kill-switch. Module constant, NOT
#: config — a property of the retrieval design, flipped in code with a test
#: proving the OFF path is byte-identical to pre-probe retrieval (the same
#: precedent as ``hybrid.ENTITY_EXPANSION_ENABLED``).
PROBE_ENABLED = True

#: Minimum-should-match. OR semantics alone let one generic syllable ("quy",
#: "định" — present in every policy title) pull EVERY document into the leg,
#: which then fanned candidates across scopes and turned an unanswerable question
#: into a scope prompt. A chunk must contain at least half of the question's
#: distinct lexemes — the same idea as Lucene's ``minimum_should_match: 50%``.
MIN_SHOULD_MATCH = 0.5

# Leading/trailing punctuation trimmed off a token before the stopword comparison
# ("ngày?" → "ngày"). Internal characters are left alone so a document code
# (``QĐ-2026-015``) and an article reference (``Điều 5.1``) keep their shape.
_TRIM_CHARS = ".,;:!?()[]{}<>\"'«»“”‘’…·•-–—/\\|*#"

# Vietnamese question-filler / function words. Postgres has NO Vietnamese
# dictionary, so the ``simple`` config keeps every token as a lexeme — including
# interrogatives and grammatical glue that carry no topical signal. Under the
# OR-semantics tsquery those words would match nearly every chunk in the
# collection and flatten ``ts_rank_cd``, so they are dropped BEFORE the SQL.
# Compared accent-folded (see ``_ascii_fold``) so "được"/"duoc" both match.
# Deliberately a SMALL hand-curated list, not a general stoplist: anything
# domain-bearing ("phép", "nghỉ", "lương") must survive.
#
# The list is ALSO the denominator of :data:`MIN_SHOULD_MATCH`, so a missing
# member does more than add noise — it raises the bar a real answer has to clear.
# "đâu" (the WHERE interrogative; the one member missing from the interrogative
# set already here — mấy/bao/nhiêu/nào/gì/sao) cost the answer to "log nghỉ phép
# ở đâu em ?": 5 lexemes ⇒ bar 3, while the passage holding the answer ("Tạo đơn
# nghỉ phép … Nhân sự >> Nhân viên >> Tạo đơn nghỉ phép") can only ever match the
# 2 topical ones ⇒ rejected. The 4 chunks of 801 that DID pass were about sick
# leave and accident forms, and the turn abstained (TD-0329, measured 2026-10-13).
_VI_STOPWORDS_RAW = (
    "được", "mấy", "bao", "nhiêu", "là", "có", "không", "thì", "và", "của",
    "cho", "các", "những", "nào", "gì", "sao", "thế", "như", "phải", "về",
    "ở", "khi", "nếu", "để", "với", "trong", "ra", "vào", "đâu",
)


def _ascii_fold(text: str) -> str:
    """Lowercase + strip Vietnamese diacritics (the Python-side mirror of
    ``kb_unaccent``), so the stopword set and the query tokens are compared in the
    same normalized space.

    ``đ``/``Đ`` have no combining-mark decomposition, so NFD alone leaves them —
    hence the explicit fold (``unaccent``'s own rules table maps them the same
    way). Used ONLY for the stopword comparison; the text handed to Postgres keeps
    its original diacritics and is folded server-side by ``kb_unaccent``."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).replace("đ", "d")


_VI_STOPWORDS = frozenset(_ascii_fold(w) for w in _VI_STOPWORDS_RAW)


def fts_query_text(query_text: str) -> str:
    """The text handed to the full-text leg: ``query_text`` minus stopwords.

    Falls back to the ORIGINAL text when every token is a stopword (e.g. "có
    không?") — dropping everything would make the leg match nothing, which is
    strictly worse than letting the low-signal terms through and having
    ``ts_rank_cd`` rank them. The vector leg always sees the untouched question."""
    raw = (query_text or "").strip()
    if not raw:
        return ""
    kept: list[str] = []
    for token in raw.split():
        trimmed = token.strip(_TRIM_CHARS)
        if not trimmed:
            continue  # pure punctuation — no lexeme either way
        if _ascii_fold(trimmed) in _VI_STOPWORDS:
            continue
        kept.append(token)
    return " ".join(kept) if kept else raw


def or_tsquery(param: str) -> str:
    """SQL for an OR-semantics ``tsquery`` built from the bind parameter ``param``.

    ``plainto_tsquery`` ANDs every token, so a naturally phrased question ("Nghỉ
    phép năm được mấy ngày?") only matched a chunk containing ALL of its tokens —
    in practice none, leaving the lexical leg contributing nothing and the whole
    hybrid falling back to vector-only recall. Rewriting ``&`` → ``|`` makes the
    leg "match ANY term" and moves the discrimination to ``ts_rank_cd``, whose
    COVER DENSITY ranking rewards a chunk matching more of the query terms, closer
    together — a ranking signal instead of a hard filter.

    The textual rewrite is safe: the string passed to ``replace`` is
    ``plainto_tsquery``'s OWN output — already tokenized, normalized and escaped
    by Postgres, never raw user text — and ``plainto_tsquery`` emits ONLY ``&``
    between lexemes (no ``|``, ``!``, ``<->`` or parentheses), so the substitution
    cannot alter precedence or inject an operator. The user string itself still
    reaches the server exclusively through the bind parameter.
    """
    return (f"replace(plainto_tsquery('simple', kb_unaccent(%({param})s))::text, "
            f"' & ', ' | ')::tsquery")


#: The question's distinct lexemes, in the same normalized space as ``kb_chunk.tsv``.
QUERY_LEXEMES = "tsvector_to_array(to_tsvector('simple', kb_unaccent(%(qtext)s)))"

#: How many of them a chunk contains.
MATCHED_LEXEMES = (f"(SELECT count(*) FROM unnest({QUERY_LEXEMES}) ql "
                   f"WHERE ql = ANY(tsvector_to_array(c.tsv)))")

#: THE rule. Binds ``qtext`` + ``min_match``; assumes the chunk alias ``c``.
SUPPORTED = (f"(c.tsv @@ {or_tsquery('qtext')} AND {MATCHED_LEXEMES} "
             f">= ceil(cardinality({QUERY_LEXEMES}) * %(min_match)s))")


def leg_sql(select_cols: str, filters: str) -> str:
    """The lexical leg: ``top_k`` chunks satisfying :data:`SUPPORTED`, by density.

    Entity-aware expansion (T-7) is the same OR-semantics rewrite over terms
    resolved in Python (entity canonical/aliases + supersede-chain neighbours). It
    is ONLY ever an ADDITIONAL way to match — it does NOT raise the question's
    minimum-should-match bar (which would wrongly DROP legitimate matches as the
    query grows). A chunk therefore matches when it satisfies the rule OR contains
    an expansion term; ``filters`` still gates both. When ``exp_qtext`` is ``''``
    the OR branch is dead and the rank addend is 0, so the statement is
    byte-identical to pre-T-7 retrieval (proven by test).
    """
    exp = or_tsquery("exp_qtext")
    return f"""
    SELECT {select_cols},
           ts_rank_cd(c.tsv, {or_tsquery('qtext')}) AS leg_score
    {filters}
      AND (
            {SUPPORTED}
         OR (%(exp_qtext)s <> '' AND c.tsv @@ {exp})
      )
    ORDER BY (ts_rank_cd(c.tsv, {or_tsquery('qtext')})
              + CASE WHEN %(exp_qtext)s <> '' THEN ts_rank_cd(c.tsv, {exp})
                     ELSE 0 END) DESC,
             c.id
    LIMIT %(top_k)s
"""


def probe_sql(select_cols: str, filters: str) -> str:
    """:data:`SUPPORTED` asked of an explicit id list (binds ``support_ids``).

    ``filters`` is the caller's shared ACL/lifecycle predicate, passed in rather
    than re-stated: a chunk the asker may not see must not become visible through
    the probe either (D-6 — every filter stays IN SQL).
    """
    return f"""
    SELECT {select_cols},
           ts_rank_cd(c.tsv, {or_tsquery('qtext')}) AS leg_score
    {filters}
      AND c.id = ANY(%(support_ids)s::bigint[])
      AND {SUPPORTED}
    ORDER BY ts_rank_cd(c.tsv, {or_tsquery('qtext')}) DESC, c.id
"""


def support_rank(top_k: int) -> int:
    """The fusion rank given to every probed row: one past the leg's own pool.

    A single constant for all of them, deliberately: the leg ranked these chunks
    outside its best ``top_k``, so their relative cover densities are noise and
    ordering by them would be an opinion the leg has not earned. ``top_k + 1``
    keeps the probe strictly weaker than a genuine rank-``top_k`` hit
    (``1/(k+top_k) > 1/(k+top_k+1)``), so no existing leg hit can be overtaken on
    the strength of the probe alone.
    """
    return max(1, int(top_k)) + 1


def ids_to_probe(
    vector_rows: list[dict], fts_rows: list[dict], *, qtext: str,
) -> list[int]:
    """Chunk ids the vector leg nominated and the lexical leg did not rank.

    Empty when the probe is off or there is no query text — the two cases where
    retrieval must behave exactly as it did before this module existed.
    """
    if not PROBE_ENABLED or not qtext:
        return []
    ranked = {int(row["chunk_id"]) for row in fts_rows}
    return [int(row["chunk_id"]) for row in vector_rows
            if int(row["chunk_id"]) not in ranked]


__all__ = [
    "MATCHED_LEXEMES", "MIN_SHOULD_MATCH", "PROBE_ENABLED", "QUERY_LEXEMES",
    "SUPPORTED", "fts_query_text", "ids_to_probe", "leg_sql", "or_tsquery",
    "probe_sql", "support_rank",
]
