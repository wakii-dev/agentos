"""The LEXICAL half of hybrid KB retrieval: query text, match rule, SQL, probe.

Split out of :mod:`services.runtime.knowledge.hybrid` so the lexical rule has ONE
owner (hybrid keeps the vector leg, the fusion and the entry point). Everything
here is about the same question — *which of the question's words does this passage
contain, and is that enough?* — in four parts:

:func:`fts_query_text`
    the text handed to Postgres: the question minus question-filler words
:data:`MIN_SHOULD_MATCH` / :data:`MAX_SHOULD_MATCH` /
:data:`UBIQUITOUS_SYLLABLES` / :data:`SUPPORTED`
    the rule — a passage must contain at least half of the question's distinct
    SUBJECT lexemes (topical, and not the filtered scope's own name; never more
    than :data:`MAX_SHOULD_MATCH`), one of which must be topical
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
* Nothing here owns an ACL predicate. :func:`leg_sql` and :func:`probe_sql` both
  take ``filters`` from :mod:`hybrid` and splice it verbatim, so the tenant
  predicate they run under is whatever hybrid binds — since ADR-0067 that is the
  reader's VISIBLE TENANT SET (``col.tenant_id = ANY(%(tenants)s::text[])``: own
  tenant + active ancestors), not a single tenant. Consequence worth stating: the
  probe can confirm lexical support for a holding-company passage, and it still
  cannot widen visibility by one row, because it adds no predicate of its own.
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
#:
#: It is a SHARE, so it only ever says "half of them"; :data:`MAX_SHOULD_MATCH`
#: and :data:`UBIQUITOUS_SYLLABLES` say *half of what*, and *at most how many*.
MIN_SHOULD_MATCH = 0.5

#: Absolute ceiling on the bar, in LEXEMES — the fix for R-3 (spec
#: ``kb-quality-wave-2``, evidence E-7/E-8).
#:
#: A share alone makes the bar grow without limit as the question grows, so
#: *writing more about the same topic* made retrieval stricter. Measured on the
#: real CI log (2026-10-16, ``report.md`` N3 = spec evidence E-7): of 347 turns,
#: the 16 whose bar reached ≥ 9 were answered **15 %** of the time against ~45 %
#: overall, and 4 of them at a bar of **25–27** came back with
#: ``n_supported = 0`` — no passage on earth contains 25 distinct syllables of one
#: question. BUG-1 (E-8) is the same defect in one A/B pair, same corpus and same
#: user: "Công tác phí đi tỉnh tính thế nào?" answered, the same question written
#: as a paragraph refused.
#:
#: **7 is the measured value.** Replaying all 347 logged questions against the
#: served corpus (1 869 chunks, read-only, 2026-10-16 — query and numbers in
#: ``docs/_handoff/kb-quality-wave-2-stage-2-2C.md``; the cohort is 22 rather than
#: E-7's 16 because the replay re-derives the bar against today's corpus): those
#: 22 turns at a bar ≥ 9 included **5 with an EMPTY lexical pool and 7 with a pool
#: under 5 passages**; at a ceiling of 7 both counts are **0**, and across all 347
#: turns the starved-pool count falls 32 → 16. The same replay shows the BUG-1
#: long question's pool going from **4 passages to the leg's full 20** while the
#: short half of the pair is untouched (same rows, same ranks). 7 also keeps every
#: question strictly below the 9-lexeme cliff the log measured, and on the
#: retrieval benchmark 7 and 8 score identically while 6 is one turn worse and 10
#: worse again — the evidence picks a plateau and 7 is its lower edge.
#:
#: Module constant, NOT config: like :data:`MIN_SHOULD_MATCH` and
#: ``hybrid.RRF_K`` it changes retrieval SEMANTICS, so it moves in code with a
#: test, never per environment.
MAX_SHOULD_MATCH = 7

#: Vietnamese syllables that carry (almost) no topical signal in THIS corpus —
#: the data half of R-3's IDF approximation.
#:
#: Postgres has no Vietnamese dictionary and no IDF for the lexical bar, so every
#: syllable of a question counted as a keyword: a chunk had to match half of
#: "quy định nghỉ phép của nhân viên công ty" including "quy", "định", "nhân",
#: "viên", "công" — syllables present in a third of all chunks, which therefore
#: discriminate nothing while RAISING the bar the real topic words have to clear.
#:
#: A LIST, not a live statistic, on purpose: this is "approximate IDF with a
#: stop-syllable list as DATA" (spec D-1 R-3). Derived by measurement, not taste
#: — chunk frequency over the whole served corpus (kind app DB, 2026-10-16, 1 869
#: chunks with a ``tsv``), keeping every alphabetic syllable of **DF ≥ 0.25** that
#: is not already dropped by :data:`_VI_STOPWORDS_RAW`. Re-measure with the query
#: in ``docs/_handoff/kb-quality-wave-2-stage-2-2C.md`` when the corpus changes
#: shape; a drifted entry costs a little recall, never correctness, because of the
#: three guards around it:
#:
#: * subtracted from the bar's DENOMINATOR only — never from the tsquery (it
#:   still matches, still feeds ``ts_rank_cd``) and never from the numerator,
#:   because Vietnamese folds distinct words onto one syllable
#:   (:func:`bar_denominator_sql`; a SCOPE identifier is withdrawn from both,
#:   :func:`scope_identifier_sql`);
#: * ONLY-ubiquitous matches are still not support (:func:`topicality_floor_sql`);
#: * an all-ubiquitous question falls back to the pre-R-3 bar, floor vacuous.
UBIQUITOUS_SYLLABLES = (
    "dong", "nhan", "cong", "dieu", "so", "dinh", "tai", "tu", "dung", "bo",
    "ban", "thuc", "loi", "theo", "cap", "ty", "cau", "ho", "quy", "tra",
    "phan", "thong", "hoi", "thu", "tren", "chi",
)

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

#: "the candidate chunk contains this lexeme", for one ``ql`` row of
#: ``unnest(QUERY_LEXEMES)``. EVERY counter of the rule reads this one predicate,
#: so "how many matched" and "did a subject one match" cannot ask about
#: different sets.
MATCHED = "ql = ANY(tsvector_to_array(c.tsv))"


def _syllable_array_sql(syllables: tuple[str, ...]) -> str:
    """``ARRAY['a','b',…]::text[]`` for :data:`UBIQUITOUS_SYLLABLES`.

    The list is Python DATA and the SQL is GENERATED from it, so there is one
    place to edit and no literal scattered through the statements. Every member
    is asserted to be a bare ASCII-folded syllable (the shape ``kb_unaccent`` +
    ``to_tsvector('simple', …)`` produce) before it is embedded: that keeps the
    embedding provably injection-free — the values are module constants, never
    user input, and a typo with a quote in it fails at IMPORT rather than
    becoming SQL.
    """
    for syllable in syllables:
        if not syllable or not syllable.isascii() or not syllable.isalnum() \
                or syllable != syllable.lower():
            raise ValueError(
                f"UBIQUITOUS_SYLLABLES entries must be bare lower-case ASCII "
                f"syllables (the kb_unaccent form); got {syllable!r}")
    if not syllables:
        return "ARRAY[]::text[]"
    return "ARRAY[" + ",".join(f"'{s}'" for s in syllables) + "]::text[]"


def _topical(ubiquitous: tuple[str, ...]) -> str:
    """The predicate "this lexeme carries topical signal", for one ``ql`` row.

    One generator for both halves of the rule: the bar's denominator
    (:func:`bar_denominator_sql`) and the floor (:func:`topicality_floor_sql`)
    MUST partition the question the same way, or the rule asks for a share of one
    set and accepts payment in another — see :func:`topicality_floor_sql`.
    """
    return f"ql <> ALL({_syllable_array_sql(ubiquitous)})"


def scope_identifier_sql() -> str:
    """Lexemes of the scope the retrieval is FILTERED to. Binds ``scope_ids``.

    Inside a scope-filtered pool the unit's own name has document frequency ≈ 1 —
    EVERY candidate carries it, so it discriminates nothing. Same reason
    :data:`UBIQUITOUS_SYLLABLES` exists, but derived per turn from ``kb_scope``
    (data the system already has) rather than a static list, and from the very
    terms ``ai.kb_scope._needles`` matches on (label, aliases, ``business_unit``
    as words) so "which unit" is spelled one way system-wide.

    TD-0415, measured 2026-10-16: "Khối Beta ngày chi trả lương hằng kỳ là ngày
    nào" was answered from the Beta LEAVE policy on ``khoi`` + ``beta`` + a
    generic ``ngay`` — a bar of 3 paid without one subject word (numbers:
    ``docs/_handoff/kb-quality-wave-2-fix-td0415.md``).

    SUBTRACTIVE ONLY: narrows support, never widens visibility (no predicate
    added to the ACL filters; reads only label TEXT of scopes already filtered
    to). ``scope_ids`` NULL ⇒ empty array ⇒ pre-TD-0415 statement, byte-for-byte.
    """
    return ("coalesce((SELECT array_agg(DISTINCT lx) FROM kb_scope s, "
            "unnest(ARRAY[s.label, replace(replace(coalesce(s.business_unit, ''), "
            "'_', ' '), '-', ' ')] || coalesce(s.aliases, ARRAY[]::text[])) AS n(term), "
            "unnest(tsvector_to_array(to_tsvector('simple', kb_unaccent(n.term)))) "
            "AS l(lx) WHERE s.id = ANY(%(scope_ids)s::bigint[])), ARRAY[]::text[])")


def _payable(scope_identifier: bool) -> str:
    """"can be EVIDENCE at all" — false only for a scope identifier."""
    return f"ql <> ALL({scope_identifier_sql()})" if scope_identifier else "true"


def _subject(ubiquitous: tuple[str, ...], scope_identifier: bool) -> str:
    """"topical AND payable" — the ONE set the denominator and the floor both
    partition on. Collapses to :func:`_topical` when the partition is off."""
    if not scope_identifier:
        return _topical(ubiquitous)
    return f"{_topical(ubiquitous)} AND {_payable(scope_identifier)}"


def bar_denominator_sql(ubiquitous: tuple[str, ...] = UBIQUITOUS_SYLLABLES, *,
                        scope_identifier: bool = False) -> str:
    """How many lexemes the bar is a SHARE of: the question's own, minus
    :data:`UBIQUITOUS_SYLLABLES` (and, with ``scope_identifier``, minus the pool's
    scope identifier), falling back to all of them when that empties.

    Assumes it is evaluated inside an aggregate over ``unnest(QUERY_LEXEMES) ql``.

    ``coalesce(nullif(…, 0), count(*))`` is the fail-safe — a question with no
    subject lexeme left ("quy định công ty", or nothing but the unit's name) keeps
    the pre-R-3 bar, the direction :func:`fts_query_text` takes on all-stopwords.

    The NUMERATOR of the share keeps counting every matched UBIQUITOUS lexeme,
    because Vietnamese folds distinct words onto one syllable — "nhân" (person)
    and "nhận" (receive) are both ``nhan`` — so a syllable that is ubiquitous in
    one reading is the topic in another, and withdrawing its match withdraws
    support from the TD-0330 passage (2 topical matches against a bar of 3, red on
    ``TestPayDateCase``). :func:`topicality_floor_sql`, not a filter on this
    count, is what stops that asymmetry manufacturing support. A SCOPE IDENTIFIER
    IS withdrawn (:func:`scope_identifier_sql`): not a fold collision, but a term
    whose in-pool frequency is 1, so it cannot discriminate at all.
    """
    rare = f"count(*) FILTER (WHERE {_subject(ubiquitous, scope_identifier)})"
    return f"coalesce(nullif({rare}, 0), count(*))"


def topicality_floor_sql(ubiquitous: tuple[str, ...] = UBIQUITOUS_SYLLABLES, *,
                         scope_identifier: bool = False) -> str:
    """"At least ONE of the matched lexemes is a SUBJECT lexeme" — the guard that
    makes the relaxed bar safe.

    Assumes the same aggregate over ``unnest(QUERY_LEXEMES) ql`` as
    :func:`bar_denominator_sql`, and partitions on the same :func:`_subject` set —
    or the rule asks for a share of one set and accepts payment in another.

    Why it exists (measured, 2026-10-16): subtracting
    :data:`UBIQUITOUS_SYLLABLES` from the denominator alone left a bar reading
    "half of the question's TOPICAL syllables" payable in the very syllables just
    declared non-topical — "quy trình mua sắm tài sản cố định" ⇒ bar 2, which a
    passage opening "Quy định QĐ-2026-700 nghỉ phép khối Vaccine" clears on
    ``quy`` + ``dinh`` with zero topical overlap. ``kb_answer`` reads lexical
    support as EVIDENCE, so that is manufactured evidence for an unanswerable
    question (silent-wrong, rules.md §0) and what made R-30's
    ``test_a_kept_scope_without_evidence_still_refuses`` red.

    A floor, not a share: ONE subject match is enough, so it never re-raises the
    bar R-3 lowered (the BUG-1 long question matches 9, the pay-date passage 2).
    Vacuous when the question has no subject lexeme at all (the same fail-safe
    branch as the denominator) and when ``ubiquitous`` is empty with the partition
    off (every lexeme is then subject and the bar of ≥ 1 implies it), so the
    pre-R-3 statement is unchanged by it.
    """
    topical = _subject(ubiquitous, scope_identifier)
    return (f"(count(*) FILTER (WHERE {topical}) = 0 "
            f"OR count(*) FILTER (WHERE {topical} AND {MATCHED}) >= 1)")


def supported_sql(
    *,
    max_should_match: int = MAX_SHOULD_MATCH,
    ubiquitous: tuple[str, ...] = UBIQUITOUS_SYLLABLES,
    topicality_floor: bool = True,
    scope_identifier: bool = True,
) -> str:
    """THE rule, as SQL. Binds ``qtext`` + ``min_match`` + ``scope_ids``; assumes
    chunk alias ``c``.

    Three conditions over ONE aggregate, all required:

    quantity
        the passage matches at least ``min_match`` of the question's SUBJECT
        syllables, never more than ``max_should_match`` of them
        (:data:`MAX_SHOULD_MATCH`, :func:`bar_denominator_sql`);
    topicality
        at least one matched lexeme is topical (:func:`topicality_floor_sql`) —
        the quantity bar alone is payable in ubiquitous syllables, which is
        support for *Vietnamese*, not for this question;
    subject
        a scope identifier pays for neither (:func:`scope_identifier_sql`): in a
        scope-filtered pool the unit's name is on every candidate, so it answers
        "which unit", never "what was asked" (TD-0415).

    All four counters are one aggregate sub-select over a single ``unnest``, so
    ``to_tsvector`` is evaluated ONCE per candidate. Tunables are ARGUMENTS
    defaulting to the module constants (:data:`SUPPORTED` is built from them at
    import), so a test can ask for the pre-R-3 statement — or for any one guard
    removed — and prove each is load-bearing without reaching into internals.
    """
    bar = (f"LEAST(GREATEST(ceil("
           f"{bar_denominator_sql(ubiquitous, scope_identifier=scope_identifier)} "
           f"* %(min_match)s), 1), {int(max_should_match)})")
    matched = (f"{MATCHED} AND {_payable(scope_identifier)}" if scope_identifier
               else MATCHED)
    rule = f"count(*) FILTER (WHERE {matched}) >= {bar}"
    if topicality_floor:
        rule = (f"{rule} AND "
                f"{topicality_floor_sql(ubiquitous, scope_identifier=scope_identifier)}")
    return (f"(c.tsv @@ {or_tsquery('qtext')} AND (SELECT {rule} "
            f"FROM unnest({QUERY_LEXEMES}) ql))")


#: THE rule as it ships — generated from the module constants at import, so the
#: leg (:func:`leg_sql`) and the probe (:func:`probe_sql`) cannot drift apart and
#: ``hybrid._FTS_SQL``/``_SUPPORT_SQL`` both contain this exact fragment.
SUPPORTED = supported_sql()


def leg_sql(select_cols: str, filters: str, *, rule: str | None = None) -> str:
    """The lexical leg: ``top_k`` chunks satisfying :data:`SUPPORTED`, by density.

    Entity-aware expansion (T-7) is the same OR-semantics rewrite over terms
    resolved in Python (entity canonical/aliases + supersede-chain neighbours). It
    is ONLY ever an ADDITIONAL way to match — it does NOT raise the question's
    minimum-should-match bar (which would wrongly DROP legitimate matches as the
    query grows). A chunk therefore matches when it satisfies the rule OR contains
    an expansion term; ``filters`` still gates both. When ``exp_qtext`` is ``''``
    the OR branch is dead and the rank addend is 0, so the statement is
    byte-identical to pre-T-7 retrieval (proven by test).

    ``rule`` defaults to :data:`SUPPORTED`; passing one built by
    :func:`supported_sql` with other tunables is how a test asks for the pre-R-3
    behaviour of this very statement.
    """
    exp = or_tsquery("exp_qtext")
    supported = SUPPORTED if rule is None else rule
    return f"""
    SELECT {select_cols},
           ts_rank_cd(c.tsv, {or_tsquery('qtext')}) AS leg_score
    {filters}
      AND (
            {supported}
         OR (%(exp_qtext)s <> '' AND c.tsv @@ {exp})
      )
    ORDER BY (ts_rank_cd(c.tsv, {or_tsquery('qtext')})
              + CASE WHEN %(exp_qtext)s <> '' THEN ts_rank_cd(c.tsv, {exp})
                     ELSE 0 END) DESC,
             c.id
    LIMIT %(top_k)s
"""


def probe_sql(select_cols: str, filters: str, *, rule: str | None = None) -> str:
    """:data:`SUPPORTED` asked of an explicit id list (binds ``support_ids``).

    ``filters`` is the caller's shared ACL/lifecycle predicate, passed in rather
    than re-stated: a chunk the asker may not see must not become visible through
    the probe either (D-6 — every filter stays IN SQL). ``rule`` is the same
    escape hatch as in :func:`leg_sql`.
    """
    supported = SUPPORTED if rule is None else rule
    return f"""
    SELECT {select_cols},
           ts_rank_cd(c.tsv, {or_tsquery('qtext')}) AS leg_score
    {filters}
      AND c.id = ANY(%(support_ids)s::bigint[])
      AND {supported}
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
    "MATCHED", "MAX_SHOULD_MATCH", "MIN_SHOULD_MATCH", "PROBE_ENABLED",
    "QUERY_LEXEMES", "SUPPORTED", "UBIQUITOUS_SYLLABLES", "bar_denominator_sql",
    "fts_query_text", "ids_to_probe", "leg_sql", "or_tsquery", "probe_sql",
    "scope_identifier_sql", "support_rank", "supported_sql",
    "topicality_floor_sql",
]
