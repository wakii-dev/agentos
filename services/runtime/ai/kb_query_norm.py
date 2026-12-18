"""Chat-shorthand + synonym normalisation for KB RETRIEVAL (Harness · Context).

Employees type the way they chat: "nghỉ phép dc bn ngày", "ko có mã pin thì sao",
"tạo ticket ntn". Full-text search and e5 both see those as unknown tokens, so an
answerable question falls to the evidence gate and is refused. This expands a
dictionary of common Vietnamese chat abbreviations **as whole words only** before
retrieval / intent routing.

Two KINDS, two operations (``kb_shorthand.kind``, R-8 of ``kb-feedback-wave``):

``abbreviation``  REPLACES the matched word — :func:`normalize_query`, applied to
                  the turn's question. "dc" is a short form of one wording, so
                  rewriting it loses nothing.
``synonym``       is ADDED to the RETRIEVAL query — :func:`expand_query`, applied
                  at the retrieval seam only. HR says "phép năm", the policy says
                  "nghỉ phép hằng năm"; the corpus may hold either, so both have
                  to be searched and neither may be thrown away. Keeping it off
                  the question is deliberate — see :func:`expand_query`.

It never changes what the user sees (the transcript keeps their words) and adds
no facts — every expansion is the conventional meaning of the abbreviation.
Ambiguous short forms are deliberately NOT in the table: "k" (also "nghìn" in
amounts), "kh" (also "khách hàng"), "hong" (also "Hồng" — "Báo Hồng" policy),
"ns" (also "nhân sự"). That caution is the POINT of the dictionary and survives
the move to data: a new term reaches the live dictionary only after a human
reviews it (B 2026-10-15, D-4).

**The dictionary is DATA** (``kb_shorthand``), because employee wording is
open-ended (GenZ/Alpha spelling, abbreviations, no diacritics) and must grow
without a deploy. Resolution: ``kb_shorthand`` rows with ``status='active'``
(a tenant row overrides a shared ``tenant_id IS NULL`` row for the same term) →
:data:`SHORTHAND`, this module, as the fallback when the DB is unavailable or the
table is not provisioned. :data:`SHORTHAND` is also what the migration SEEDS, so
the stored dictionary and the code fallback cannot drift (same pattern as
``guard/policy_store`` ↔ ``guard_tables``). The read goes through ``sot_cache``
(short TTL + explicit invalidate on write): an admin edit is live on every replica
immediately and a KB turn does not pay a query per call.

FAIL-SAFE: every DB fault degrades to :data:`SHORTHAND` — counted on
``agentos_kb_shorthand_source_total{source="fallback"}`` and logged on each state
change. Normalisation never raises and never blocks an answer; the worst case is
the recall we had before the table existed.

Every ``kb_shorthand`` STATEMENT (admin CRUD + the HITL mining that turns refused
questions into ``proposed`` rows) lives in :mod:`kb_shorthand_store`; this module
owns the dictionary semantics, the cache and the rewrite. Only ``active`` rows are
ever applied.

Folding the CORPUS is not this module's job: ``kb_chunk.tsv`` and the lexical leg both
run through ``kb_unaccent``, so a question typed without diacritics already matches
accented text (proven by
``test_kb_shorthand::test_unaccented_question_retrieves_accented_document``). Matching
the DICTIONARY is (#2784): a term matches what the employee typed with fewer marks
("nghi viec" → the synonym "nghỉ việc"), never with different ones — see
:func:`_char_class`. Only SYNONYMS fold: they ADD search words. An abbreviation
REWRITES what the employee typed, so it matches only as written (case aside).
"""
from __future__ import annotations

import logging
import re
import unicodedata
from functools import lru_cache
from typing import Iterable

from services.runtime.migrations.kb_shorthand import KIND_ABBREVIATION, KIND_SYNONYM, KINDS

from .metrics import KB_SHORTHAND_SOURCE

logger = logging.getLogger("agentos.runtime.ai.kb_query_norm")

#: abbreviation → expansion (lower-case keys; matched case-insensitively).
#: ALSO the migration's seed (``migrations/kb_shorthand.py``) and the fallback
#: dictionary. Add a term here only when it is UNAMBIGUOUS; everything else goes
#: in as a ``proposed`` row for a human to decide.
SHORTHAND: dict[str, str] = {
    "ko": "không", "khong": "không", "hok": "không",
    "dc": "được", "đc": "được", "duoc": "được",
    "ntn": "như thế nào", "nthe nao": "như thế nào",
    "bn": "bao nhiêu", "bnhieu": "bao nhiêu",
    "j": "gì", "gi": "gì",
    "mk": "mình", "mik": "mình",
    "vs": "với", "nv": "nhân viên", "cbnv": "cán bộ nhân viên",
    "trc": "trước", "r": "rồi", "z": "vậy", "zậy": "vậy", "dzậy": "vậy",
    "ak": "à", "ah": "à", "uk": "ừ", "oke": "ok",
    "lm": "làm", "đk": "đăng ký", "dk": "đăng ký",
    "sdt": "số điện thoại", "sđt": "số điện thoại",
    "bhxh": "bảo hiểm xã hội", "bhyt": "bảo hiểm y tế", "hđlđ": "hợp đồng lao động",
    "hdld": "hợp đồng lao động", "tncn": "thu nhập cá nhân",
    # Observed in the CI tester log 2026-10-15 — refused questions whose only
    # problem was the wording. Each is unambiguous in an HR context: "ksk"/"mtxt"
    # are the house abbreviations, "tui" is spoken "tôi", "bao nhiều"/"buối tối"
    # are the common mistypings. "hong" ("không") stays OUT: also the name "Hồng".
    "ksk": "khám sức khoẻ", "mtxt": "máy tính xách tay", "tui": "tôi",
    "bao nhiều": "bao nhiêu", "buối tối": "buổi tối",
    # #2967 B13 — tenant chat log 2026-12: refused turns whose only problem was a typo.
    "bao nhiu": "bao nhiêu", "khônh": "không",
}

#: synonym → the OTHER wording of the same thing (R-8, spec ``kb-feedback-wave``).
#: Seeded with ``kind='synonym'`` and applied by ADDING, never replacing: HR says
#: "phép năm", the policy says "nghỉ phép hằng năm", and the retrieval query must
#: carry BOTH — rewriting one into the other would lose whichever wording the
#: corpus actually uses. Both directions are listed on purpose (each is its own
#: ``term`` row, which the ``(tenant, term)`` uniqueness allows): an employee may
#: type either side, and the corpus may hold either side.
SYNONYMS: dict[str, str] = {
    "phép năm": "nghỉ phép hằng năm",
    "nghỉ phép hằng năm": "phép năm",
    "nghỉ việc": "thôi việc",
    "thôi việc": "nghỉ việc",
    "công tác phí": "phụ cấp công tác",
    "phụ cấp công tác": "công tác phí",
    "thai sản": "sinh con",
    "sinh con": "thai sản",
    # HR feedback 4.4 (#2784): the laptop policy says "máy tính xách tay" / "MTXT",
    # employees type "laptop" / "lap top". One group — each spelling its own member (a
    # term's word gap is never optional: "cadem" must not be "ca đêm") — and "mtxt" as a
    # member, so a query that arrives as the expansion still searches the policy's own
    # abbreviation.
    "laptop": "máy tính xách tay",
    "lap top": "laptop",
    "máy tính xách tay": "mtxt",
}

#: How many synonym wordings one question may be widened with. The lexical leg has
#: OR semantics (``lexical_leg.or_tsquery``) and ranks by cover density, so extra
#: terms can only ADD candidates — but an unbounded tail would dilute the vector
#: leg's embedding, so the widening is capped.
MAX_SYNONYM_TERMS = 4

#: ``sot_cache`` namespace + a short TTL backstop; correctness on an admin edit
#: comes from :func:`invalidate_cache`.
_CACHE_NAMESPACE = "kb_shorthand"
_CACHE_TTL_SECONDS = 60

#: Which dictionary a normalisation used. ``fallback`` > 0 means the DB read is
#: failing (or the table is unseeded) and recall is back to the code dictionary.
#: Declared once in :mod:`ai.metrics` (kb-v2-port T-3); re-bound here under v2's name.
SHORTHAND_SOURCE = KB_SHORTHAND_SOURCE

#: True while the DB dictionary is unusable, so the degrade is logged on each
#: STATE CHANGE instead of once per question.
_degraded = False


def _rows_to_table(rows: Iterable[dict]) -> dict[str, dict[str, str]]:
    """``{kind: {term: expansion}}``, skipping rows with nothing to apply.

    The TERM is resolved first and bucketed by kind afterwards, which is what
    makes a tenant override TOTAL: ``active_rows`` yields shared rows first and
    tenant rows last, so a tenant row replaces the shared row's expansion AND its
    kind. Bucketing first would have left the shared entry alive in the other
    bucket and given one term two contradictory behaviours (replace the word *and*
    widen the query) — the exact ambiguity the single ``(tenant, term)``
    uniqueness key exists to prevent (AD-5).

    **Synonym edges respect the override (R-23 / ADR-0072 §4 — AD-5).** A synonym
    is an undirected edge ``term — expansion`` that :func:`expand_query` groups into
    a connected component. A tenant that OVERRIDES a term redefines that term's
    relation entirely, so a SHARED edge pointing INTO the overridden term must not
    re-link it to its old shared cluster (the override would otherwise "leak" the
    shared group's members back to the tenant). Shared edges whose expansion names a
    tenant-overridden term are therefore dropped; the tenant's own edge stands, and
    every other shared edge still groups transitively. Abbreviations are a per-term
    REPLACE and carry no such cross-term edge, so they are unaffected.

    One table per KIND because the two are applied by DIFFERENT rules, and a
    nested dict of strings survives the cache's JSON round-trip unchanged (a tuple
    would come back as a list)."""
    resolved: dict[str, tuple[str, str]] = {}
    tenant_terms: set[str] = set()
    shared: dict[str, tuple[str, str]] = {}
    for row in rows:
        term = str(row.get("term") or "").strip().lower()
        expansion = str(row.get("expansion") or "").strip()
        kind = str(row.get("kind") or KIND_ABBREVIATION).strip()
        if not (term and expansion and kind in KINDS):
            continue
        if row.get("tenant_id"):
            tenant_terms.add(term)
            resolved[term] = (expansion, kind)   # a tenant row always wins its term
        else:
            shared[term] = (expansion, kind)
    for term, (expansion, kind) in shared.items():
        resolved.setdefault(term, (expansion, kind))
    table: dict[str, dict[str, str]] = {kind: {} for kind in KINDS}
    for term, (expansion, kind) in resolved.items():
        if (kind == KIND_SYNONYM and term not in tenant_terms
                and expansion.strip().lower() in tenant_terms):
            # a SHARED synonym edge pointing into an overridden term — dropped so the
            # override replaces rather than re-links the shared cluster (AD-5)
            continue
        table[kind][term] = expansion
    return table


def _db_table(tenant_id: str | None) -> dict[str, dict[str, str]]:
    """``{kind: {term: expansion}}`` of the ACTIVE rows visible to ``tenant_id``.

    Raises on any DB fault — the caller degrades and caches NOTHING (never cache a
    value born of a transient failure; same posture as ``guard/policy_store``)."""
    from . import kb_shorthand_store as store

    with store.connection() as conn:
        return _rows_to_table(store.active_rows(conn, tenant_id))


def _fallback_table() -> dict[str, dict[str, str]]:
    """The in-code dictionary, in the resolved shape."""
    return {KIND_ABBREVIATION: dict(SHORTHAND), KIND_SYNONYM: dict(SYNONYMS)}


def _note_source(source: str, detail: str = "") -> None:
    """Count the dictionary source; log only when the state CHANGES."""
    global _degraded
    SHORTHAND_SOURCE.labels(source=source).inc()
    if source == "fallback" and not _degraded:
        _degraded = True
        logger.warning("kb_shorthand: using the in-code dictionary (%s)", detail)
    elif source == "db" and _degraded:
        _degraded = False
        logger.info("kb_shorthand: DB dictionary available again")


def shorthand_entries(tenant_id: str | None = None) -> dict[str, dict[str, str]]:
    """``{kind: {term: expansion}}`` to apply: ``kb_shorthand`` ACTIVE rows →
    :data:`SHORTHAND` + :data:`SYNONYMS`.

    Cached (``sot_cache``, short TTL + invalidate on write). FAIL-SAFE: a DB error
    OR an empty/unprovisioned table degrades to the in-code dictionary, so a KB
    turn keeps the recall it had before the table existed. (An admin who rejects
    every single term therefore still gets the seeded behaviour — provisioning gaps
    are far likelier than a deliberately empty dictionary.)"""
    def _load() -> dict[str, dict[str, str]]:
        return _db_table(tenant_id)

    try:
        from services.runtime.sot_cache import cached_get

        table = cached_get(
            _CACHE_NAMESPACE, tenant_id or "", _load, ttl=_CACHE_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001 — fail-safe: never block a question
        _note_source("fallback", f"{type(exc).__name__}: {exc}")
        return _fallback_table()
    if not any((table or {}).values()):
        _note_source("fallback", "kb_shorthand has no active row (not seeded?)")
        return _fallback_table()
    _note_source("db")
    return {kind: dict(table.get(kind) or {}) for kind in KINDS}


def shorthand_map(tenant_id: str | None = None) -> dict[str, str]:
    """``{term: expansion}`` across EVERY kind — the flat view.

    Kept for callers (and the admin screen) that only need "what does this term
    mean"; the behaviour difference between the kinds lives in
    :func:`normalize_query` / :func:`expand_query`, which read
    :func:`shorthand_entries`."""
    flat: dict[str, str] = {}
    for table in shorthand_entries(tenant_id).values():
        flat.update(table)
    return flat


#: Vietnamese TONE marks (huyền, sắc, ngã, hỏi, nặng) — the ones a hurried typist drops
#: first. The vowel-shape marks (^ ˘ ơ ư) and đ are dropped only by typing with no
#: diacritics at all, which :func:`_char_class` also accepts.
_TONE_MARKS = frozenset("\u0300\u0301\u0303\u0309\u0323")


def _fold(text: str) -> str:
    """Lower-case, no diacritics, đ → d, whitespace collapsed (``kb_scope.fold``'s rule)."""
    decomposed = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "d"))
    bare = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(bare.casefold().split())


def _char_class(ch: str) -> str:
    """What may stand for the term letter ``ch`` in what the employee typed: the letter
    itself, the letter without its tone, the letter with no diacritic at all (đ → d,
    ^ ˘ ơ ư dropped).

    ONE direction only (#2784): typing FEWER marks than the term matches it, typing
    DIFFERENT marks never does — "nghi viec" is "nghỉ việc", but "túi" is not the
    term "tui" (→ "tôi") and "được" is not "dược"."""
    toneless = unicodedata.normalize("NFC", "".join(
        c for c in unicodedata.normalize("NFD", ch) if c not in _TONE_MARKS))
    forms = sorted({ch, toneless, _fold(ch) or ch})
    return re.escape(ch) if len(forms) == 1 else "[" + "".join(map(re.escape, forms)) + "]"


def _term_regex(term: str, *, rewrite: bool = False, gap: str = r"\s+") -> str:
    """The pattern body of one dictionary term: words separated by ``gap`` (one or more
    spaces — "lap top" matches "lap  top", never "laptop"; "ca đêm" never "cadem").

    ``rewrite`` (abbreviations, which REPLACE what was typed): letters only as written
    (case aside), one word or several — folded, a house term claims spellings nobody
    reviewed ("đt" đào tạo would rewrite every "dt" điện thoại; D-4: a bare spelling, if
    wanted, is its own row). Synonyms only ADD search words: folded per :func:`_char_class`."""
    words = unicodedata.normalize("NFC", term).lower().split()
    if rewrite:
        return gap.join(re.escape(word) for word in words)
    return gap.join("".join(_char_class(ch) for ch in word) for word in words)


@lru_cache(maxsize=256)   # keyed by CONTENT (term set + kind): every tenant × both kinds
def _matcher(terms: tuple[str, ...], rewrite: bool = False
             ) -> tuple[re.Pattern[str], tuple[tuple[str, re.Pattern[str]], ...]] | None:
    """Whole-word alternation over ``terms`` (longest first) + each term's own full-match
    pattern, which resolves a hit back to the term it came from. Cached per term set.

    ``(?<![\\w])…(?![\\w])`` rather than ``\\b`` so a shorthand inside a longer
    token is left alone ("bn" in "bnhieu", "r" in "trc")."""
    if not terms:
        return None
    ordered = sorted(terms, key=len, reverse=True)
    alternation = "|".join(_term_regex(t, rewrite=rewrite) for t in ordered)
    each = tuple((t, re.compile(_term_regex(t, rewrite=rewrite), re.IGNORECASE))
                 for t in ordered)
    return re.compile(rf"(?<![\w])({alternation})(?![\w])", re.IGNORECASE), each


def _resolve(matched: str, table: dict[str, str],
             each: tuple[tuple[str, re.Pattern[str]], ...]) -> str | None:
    """The dictionary term ``matched`` stands for. The exact spelling wins; otherwise the
    single term it is a less-marked spelling of — two candidates ("ma" for both "má"
    and "mã") is ambiguous and resolves to nothing, so the text is left as typed."""
    exact = " ".join(unicodedata.normalize("NFC", matched).lower().split())
    if exact in table:
        return exact
    hits = [term for term, pattern in each if pattern.fullmatch(matched)]
    return hits[0] if len(hits) == 1 else None


def normalize_query(text: str, *, tenant_id: str | None = None) -> str:
    """``text`` with known chat ABBREVIATIONS expanded (whole words only).

    Deterministic and never raising: an unavailable dictionary degrades, it does
    not fail the turn. ``tenant_id`` selects that tenant's overrides on top of the
    shared dictionary; the KB cascade passes the turn's tenant (#2784 — without it the
    terms HR adds on the Dictionary tab never reached the question).

    Only ``kind='abbreviation'`` rows are applied here, because only they are a
    REWRITE of what the employee typed ("dc" → "được"). Synonyms are a different
    operation on a different surface — see :func:`expand_query`.
    """
    if not text:
        return text
    table = shorthand_entries(tenant_id)[KIND_ABBREVIATION]
    matcher = _matcher(tuple(sorted(table)), rewrite=True)
    if matcher is None:
        return text
    pattern, each = matcher

    def replace(m: re.Match[str]) -> str:
        term = _resolve(m.group(1), table, each)
        return table[term] if term is not None else m.group(0)

    composed = unicodedata.normalize("NFC", text)
    rewritten = pattern.sub(replace, composed)
    # Nothing applied → the caller's own string, byte for byte (not its NFC form).
    return text if rewritten == composed else rewritten


def _synonym_groups(table: dict[str, str]) -> dict[str, list[str]]:
    """``{term: [other members of its synonym GROUP]}`` (R-23 / ADR-0072).

    ``table`` is ``{term: expansion}`` where EACH entry is one UNDIRECTED edge of the
    synonym graph (a ``kb_shorthand`` synonym row, or a :data:`SYNONYMS` fallback
    entry). Synonymy is an equivalence relation, so widening must be the CLOSURE of a
    term's connected component — ``{A↔B}`` and ``{B↔C}`` put ``A``, ``B`` and ``C``
    in one group and a query on ``A`` reaches ``C``, which directed-pair expansion
    never did. Built in-process with union-find over the folded edges, so it is
    correct the instant an admin accepts a synonym, independent of whether the
    ``group_id`` migration (``migrations/kb_shorthand_group``) has run yet —
    ``group_id`` is the stored/review form of the SAME partition. The returned map
    is keyed by the LOWER-CASED term (the pattern matches case-insensitively) and
    excludes each term from its own member list."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        root = x
        while parent[root] != root:
            root = parent[root]
        while parent[x] != root:
            parent[x], x = root, parent[x]
        return root

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    members: dict[str, str] = {}  # folded term -> an original spelling to emit
    for term, expansion in table.items():
        a, b = term.strip().lower(), expansion.strip().lower()
        if not a or not b or a == b:
            continue
        members.setdefault(a, term.strip())
        members.setdefault(b, expansion.strip())
        union(a, b)
    groups: dict[str, list[str]] = {}
    for folded in members:
        groups.setdefault(find(folded), []).append(folded)
    out: dict[str, list[str]] = {}
    for component in groups.values():
        for folded in component:
            out[folded] = [members[o] for o in component if o != folded]
    return out


def expand_query(text: str, *, tenant_id: str | None = None) -> str:
    """``text`` PLUS the other wording of every synonym it contains (R-8).

    The retrieval query only — never the turn's question. Two reasons it must not
    be folded into :func:`normalize_query`:

    * **the original wording has to survive.** The corpus may use either side, and
      the lexical leg ORs its terms and ranks by cover density
      (``lexical_leg.or_tsquery``), so carrying both can only add candidates;
      replacing "phép năm" with "nghỉ phép hằng năm" would lose every chunk that
      says it the employee's way.
    * **the question is used for more than searching.** ``turn.search_question``
      feeds the T1 FAQ near-exact gate (``kb_faq_evidence.is_near_exact``), the
      refusal's verbatim topic phrase (``kb_clarify.topic_phrase``) and the
      prompt. Appending words there would have made a curated FAQ stop looking
      like the question that was asked — a measurable regression of the cheapest,
      most verbatim tier — and would have put dictionary words inside copy that
      promises to quote the employee.

    Additions are the OTHER members of each matched term's synonym GROUP (the
    connected component, :func:`_synonym_groups`), de-duplicated, skipped when the
    text already says them, and capped at :data:`MAX_SYNONYM_TERMS`. Expanding to
    the whole group — not just the one stored neighbour — is what makes synonymy
    transitive (R-23): a query that matches any term in ``{phép năm, nghỉ phép
    hằng năm, nghỉ phép năm}`` searches for all of them.
    """
    if not text:
        return text
    table = shorthand_entries(tenant_id)[KIND_SYNONYM]
    matcher = _matcher(tuple(sorted(table)))
    if matcher is None:
        return text
    pattern, each = matcher
    groups = _synonym_groups(table)
    # Matched on the composed form; the caller's own string is what is returned (with
    # the additions appended), so ``retrieve.lexical_expansion_for``'s "starts with the
    # query" contract holds for a decomposed (NFD) query too.
    composed = unicodedata.normalize("NFC", text)
    additions: list[str] = []
    for match in pattern.finditer(composed):
        term = _resolve(match.group(1), table, each)
        members = sorted(groups.get(term, ()) if term is not None else (),
                         key=lambda m: m.count(" "))   # "laptop" before "lap top"
        for member in members:
            # Already said — by the question or an earlier addition, in any spelling the
            # matcher accepts, gap or none ("laptop" covers "lap top", whose "lap" is
            # every "lập"). The optional gap here only SUPPRESSES an addition.
            said = re.search(rf"(?<![\w]){_term_regex(member, gap=r'\s*')}(?![\w])",
                             " ".join([composed, *additions]), re.IGNORECASE)
            squeezed = _fold(member).replace(" ", "")
            if said or any(_fold(a).replace(" ", "") == squeezed for a in additions):
                continue
            additions.append(member)
            if len(additions) >= MAX_SYNONYM_TERMS:
                break
        if len(additions) >= MAX_SYNONYM_TERMS:
            break
    return f"{text} {' '.join(additions)}" if additions else text


def synonym_groups(tenant_id: str | None = None) -> dict[str, list[str]]:
    """``{term: [other members of its synonym group]}`` for the ACTIVE dictionary.

    The review surface (Dictionary tab, T-15) shows synonyms as GROUPS rather than
    directed pairs; this is the resolved closure a reviewer sees, built from the
    same edges :func:`expand_query` widens with."""
    return _synonym_groups(shorthand_entries(tenant_id)[KIND_SYNONYM])


def invalidate_cache() -> None:
    """Drop the cached dictionary on every replica (call AFTER a commit)."""
    try:
        from services.runtime.sot_cache import invalidate

        invalidate(_CACHE_NAMESPACE)
    except Exception:  # noqa: BLE001 — best-effort; the write already committed
        logger.debug("kb_shorthand: cache invalidate best-effort failed", exc_info=True)
    _matcher.cache_clear()


__all__ = [
    "KINDS", "KIND_ABBREVIATION", "KIND_SYNONYM", "MAX_SYNONYM_TERMS", "SHORTHAND",
    "SYNONYMS", "expand_query", "invalidate_cache", "normalize_query",
    "shorthand_entries", "shorthand_map", "synonym_groups",
]
