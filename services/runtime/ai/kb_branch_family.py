"""Document FAMILIES — sibling documents of one case split (spec
``kb-role-clarify-conflict-precision`` Rev 3, R-8 + R-9).

A *family* is a set of documents that state the same rule for different cases and
say so in their TITLE: "Thưởng giới thiệu ứng viên - Nhân viên bán hàng" / "… - Kỹ
thuật viên" / "… - Cửa hàng trưởng". Retrieval ranks passages, not cases, so it
often returns ONE member (kind E2E 2026-10-29 U6/U7: only the sales-staff document
reached the composer, which then answered one role's amount to a question that named
no role), and the T1 FAQ tier answered a role-free FAQ from one member before any
branch check ran (U1). Both are the same gap: the branch decision of :mod:`kb_branch`
never SAW the other cases.

Two consumers, one definition of "family" (:func:`same_family`):

* :func:`with_siblings` — before :func:`kb_clarify.decide`, the best section of every
  sibling the retrieval missed is APPENDED to the pool, so the decision can ask back
  (or narrow to the case the question names) with every case in view (R-9);
* :func:`faq_case_ok` — the T1 FAQ tier may answer verbatim only when the FAQ's
  document has no siblings, or the question names THAT document's case; otherwise
  the turn falls through to retrieval, where the same decision runs (R-8).

Deterministic and title-only: no role list, no model (rules.md §3.2). Two titles are
one family when they share a leading or trailing run of at least
:data:`MIN_STEM_TERMS` content words (``kb_clarify_terms.tokens`` — structure words,
numbers and fragments never count) and each keeps a content word of its own. Rows
come through the ONE visibility predicate (:data:`kb_acl_predicates.KB_ACL_PREDICATES`,
tenant set · serving · audience · scope), so a sibling the asker may not read is never
pulled; every bind is a parameter. Bounded: one query, :data:`MAX_FAMILY_CHUNKS` rows.
"""
from __future__ import annotations

import logging
from typing import Any, Collection, Mapping, Sequence

from services.runtime.knowledge import tenant_scope
from services.runtime.knowledge.kb_acl_predicates import KB_ACL_PREDICATES, KB_CHUNK_FROM

from . import kb_branch as branch_mod
from . import kb_scope as scope_mod
from . import kb_topic_closure as closure
from .kb_clarify_terms import (
    MIN_TOKEN, STRUCTURE, covers_topic, shared_words, specific_topic, tokens, topic_terms, words,
)

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: A shared title run of fewer content words is a coincidence ("Quy định …" is all
#: structure words, so it counts zero), not a family.
MIN_STEM_TERMS = 2

#: Documents of the pool whose families are looked up (on-topic documents, pool order).
MAX_SEED_DOCS = 3

#: Siblings appended per turn — the clarify step shows at most ``MAX_OPTIONS`` (4)
#: cases, so more would never be a button.
MAX_SIBLINGS = 4

#: Chunks per pulled section (a sibling contributes at most two sections, in order).
MAX_SIBLING_SECTION_CHUNKS = 2

#: Title cap of the candidate lookup — titles only, so a whole ~300-document tenant
#: fits; the substring anchors are a cheap SUPERSET, :func:`same_family` decides.
MAX_FAMILY_TITLES = 400

#: Row cap of one chunk fetch (all pulled siblings together). Per document it is
#: ``MAX_FAMILY_CHUNKS // MAX_SIBLINGS`` chunks in document order — a big unrelated
#: document can no longer eat the budget of the real siblings (review Pass 3).
MAX_FAMILY_CHUNKS = 120

_FOLDED_TITLE = "kb_unaccent(lower(d.title))"

_TITLES_SQL = f"""
    SELECT d.id AS document_id, d.title
    {KB_CHUNK_FROM}
    WHERE {KB_ACL_PREDICATES}
      AND d.id <> ALL(%(exclude)s::bigint[])
      AND c.section_id IS NOT NULL
      AND ((strpos({_FOLDED_TITLE}, %(a1)s) > 0 AND strpos({_FOLDED_TITLE}, %(a2)s) > 0)
        OR (strpos({_FOLDED_TITLE}, %(b1)s) > 0 AND strpos({_FOLDED_TITLE}, %(b2)s) > 0))
    GROUP BY d.id, d.title
    ORDER BY d.id
    LIMIT %(limit)s
"""

_ROWS_SQL = f"""
    SELECT r.*,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'document'
               AND ap.subject_id = r.document_id) AS scope_ids
      FROM (
        SELECT c.id AS chunk_id, c.document_id, c.text, c.section_path, c.section_id,
               c.page_from, d.doc_code, d.title, d.effective_from, d.effective_to,
               col.tenant_id,
               row_number() OVER (PARTITION BY d.id ORDER BY c.ord, c.id) AS rn
        {KB_CHUNK_FROM}
        WHERE {KB_ACL_PREDICATES}
          AND d.id = ANY(%(docs)s::bigint[])
          AND c.section_id IS NOT NULL
      ) r
     WHERE r.rn <= %(per_doc)s
     ORDER BY r.document_id, r.rn
"""

_SECTION_DOC_SQL = f"""
    SELECT d.id AS document_id, d.title
    {KB_CHUNK_FROM}
    WHERE {KB_ACL_PREDICATES}
      AND c.section_id = %(section)s
    LIMIT 1
"""


def _content(title: str) -> list[str]:
    """Folded content words of ``title`` in order (the filter of ``tokens``)."""
    return [w for w in words(title)
            if len(w) >= MIN_TOKEN and not w.isdigit() and w not in STRUCTURE]


def _stem(a: list[str], b: list[str]) -> list[str]:
    """The longer shared leading / trailing run of content words."""
    head = 0
    while head < min(len(a), len(b)) and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < min(len(a), len(b)) and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    return a[:head] if head >= tail else a[len(a) - tail:]


def same_family(a: str, b: str, *, topic: Collection[str] | None = None) -> bool:
    """Are titles ``a`` and ``b`` two cases of one rule (module docstring)?

    ``topic`` (the question's topic words): the shared run must also be what the
    question is ABOUT — two documents that share only the CASE ("Thưởng giới thiệu
    - Kỹ thuật viên" / "Phụ cấp ca gãy - Kỹ thuật viên") are two rules, not one."""
    wa, wb = _content(a), _content(b)
    stem = _stem(wa, wb)
    if len(stem) < MIN_STEM_TERMS or not (set(wa) - set(wb)) or not (set(wb) - set(wa)):
        return False
    return topic is None or len(set(stem) & set(topic)) >= MIN_STEM_TERMS


def _anchors(title: str) -> tuple[tuple[str, str], tuple[str, str]] | None:
    """SQL pre-filter: two content words a member's title must contain — the first
    two (a shared LEADING run) or the last two (a shared TRAILING run)."""
    content = _content(title)
    if len(content) < MIN_STEM_TERMS:
        return None
    return (content[0], content[1]), (content[-2], content[-1])


def _binds(turn: Any, scope_ids: Sequence[int] | None) -> dict[str, Any]:
    """The visibility binds of :data:`KB_ACL_PREDICATES` — resolved ONCE per call."""
    return {
        "tenants": tenant_scope.visible_tenants(turn.conn, turn.tenant_id),
        "groups": [str(g) for g in getattr(turn, "groups", ()) or ()],
        "roles": [str(r) for r in getattr(turn, "roles", ()) or ()],
        "scope_ids": [int(s) for s in scope_ids] if scope_ids else None,
    }


def _query(turn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with turn.conn.cursor() as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _family_titles(
    turn: Any, titles: Mapping[int, str], *, exclude: Sequence[int],
    binds: Mapping[str, Any],
) -> dict[int, str]:
    """``{sibling document id: title}`` of the seed ``titles`` the asker may see, in
    seed then id order. Documents in ``exclude`` (and the seeds) are never returned.
    One bounded, titles-only query per seed title."""
    topic = topic_terms(turn.search_question)
    out: dict[int, str] = {}
    for title in dict.fromkeys(titles.values()):
        anchors = _anchors(title)
        if anchors is None:
            continue
        (a1, a2), (b1, b2) = anchors
        rows = _query(turn, _TITLES_SQL, {
            **binds, "exclude": sorted({*titles, *exclude}),
            "a1": a1, "a2": a2, "b1": b1, "b2": b2, "limit": MAX_FAMILY_TITLES})
        for row in rows:
            other = str(row.get("title") or "")
            if int(row["document_id"]) not in out and same_family(title, other, topic=topic):
                out[int(row["document_id"])] = other
    return out


def _family_rows(
    turn: Any, docs: Sequence[int], *, binds: Mapping[str, Any],
) -> dict[int, list[dict[str, Any]]]:
    """``{document id: its visible chunk rows, in document order}`` for ``docs`` —
    one query, at most ``MAX_FAMILY_CHUNKS // MAX_SIBLINGS`` chunks per document."""
    if not docs:
        return {}
    rows = _query(turn, _ROWS_SQL, {
        **binds, "docs": [int(d) for d in docs],
        "per_doc": MAX_FAMILY_CHUNKS // MAX_SIBLINGS})
    out: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(int(row["document_id"]), []).append(row)
    return out


def _hit(row: dict[str, Any], score: float, seed: int) -> dict[str, Any]:
    eff_from, eff_to = row.get("effective_from"), row.get("effective_to")
    return {
        "chunk_id": int(row["chunk_id"]), "document_id": int(row["document_id"]),
        "text": row.get("text") or "", "section_path": row.get("section_path") or "",
        "section_id": int(row["section_id"]), "page_from": row.get("page_from"),
        "doc_code": row.get("doc_code"), "title": row.get("title") or "",
        "tenant_id": row.get("tenant_id") or "",
        "effective_from": eff_from.isoformat() if eff_from else None,
        "effective_to": eff_to.isoformat() if eff_to else None,
        "score": score, "vector_rank": None, "fts_rank": None,
        "vector_score": None, "fts_score": None,
        "scope_ids": [int(s) for s in (row.get("scope_ids") or [])],
        "family_of": seed,
    }


def _heading_terms(hit: Mapping[str, Any]) -> frozenset[str]:
    """Content words of a passage's own section heading (last ``section_path`` part)."""
    return frozenset(tokens(str(hit.get("section_path") or "").split("›")[-1]))


def _best_sections(rows: Sequence[dict[str, Any]], terms: frozenset[str],
                   mirror: frozenset[str]) -> list[dict]:
    """The sibling's sections to pull, at most two: the one MIRRORING the seed's best
    passage (same heading — members of a family are parallel documents, so "2. Mức
    thưởng" of one answers what "2. Mức thưởng" of another answers) and the one
    covering most of the question's topic words (a NAMED sibling must bring the part
    the question asks about — N6's "Điều kiện"). Only sections ON the topic; ``[]``
    when none is (a family title alone is not evidence)."""
    by_section: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        by_section.setdefault(int(row["section_id"]), []).append(row)
    ranked: list[tuple[bool, int, int]] = []
    for section_id, chunks in by_section.items():
        text = "\n".join([str(chunks[0].get("title") or "")]
                         + [str(c.get("text") or "") for c in chunks])
        if covers_topic(text, terms):
            ranked.append((bool(mirror) and _heading_terms(chunks[0]) == mirror,
                           len(terms & set(words(text))), -section_id))
    if not ranked:
        return []
    picks = [max(ranked), max(ranked, key=lambda r: (r[1], r[2]))]
    out: list[dict[str, Any]] = []
    for pick in dict.fromkeys(picks):
        out += by_section[-pick[2]][:MAX_SIBLING_SECTION_CHUNKS]
    return out


def with_siblings(
    turn: Any, hits: Sequence[dict[str, Any]], *, requested: Any, resolution: Any,
    exclude: Collection[int] = (),
) -> list[dict[str, Any]]:
    """R-9 — ``hits`` plus the on-topic best section of each missing family sibling.

    Appended, never reordered, so ``hits[0]`` (the evidence gate's input) is
    unchanged. A sibling chunk carries its SEED's best score: it is offered as one
    more CASE of the same slot, so the clarify score-tie must not exclude it — the
    retrieval rank of the seed is exactly the rank of "this rule", which every
    member states. The resolved scope cut (ADR-0068 rule 2) applies to them too.
    """
    pool = list(hits or ())
    question = turn.search_question
    on_topic = branch_mod.evidence_document_ids(pool, question=question)
    seeds: dict[int, str] = {}
    best: dict[int, dict[str, Any]] = {}
    for hit in pool:
        doc = hit.get("document_id")
        if doc is None or int(doc) not in on_topic or not hit.get("title"):
            continue
        if float(hit.get("score") or 0.0) > float(best.get(int(doc), {}).get("score") or -1):
            best[int(doc)] = hit
        if int(doc) not in seeds and len(seeds) < MAX_SEED_DOCS:
            seeds[int(doc)] = str(hit["title"])
    if not seeds:
        return pool
    present = {int(h["document_id"]) for h in pool if h.get("document_id") is not None}
    present |= {int(d) for d in exclude}  # #2894: referred documents are never siblings
    binds = _binds(turn, closure.retrieval_scope_ids(turn, requested))
    titles = _family_titles(turn, seeds, exclude=sorted(present), binds=binds)
    family = _family_rows(turn, list(titles)[:MAX_SIBLINGS], binds=binds)
    terms = topic_terms(question)
    added: list[dict[str, Any]] = []
    for doc, rows in family.items():
        seed = next((s for s, t in seeds.items()
                     if same_family(t, titles[doc], topic=terms)), None)
        if seed is None:
            continue
        top = best[seed]
        added += [_hit(r, float(top.get("score") or 0.0), seed)
                  for r in _best_sections(rows, terms, _heading_terms(top))]
    added = scope_mod.restrict_to_containing_scope(added, resolution)
    if added:
        logger.info("kb turn %s: pulled %d sibling document(s) of the case family",
                    getattr(turn, "turn_id", "?"), len({h["document_id"] for h in added}))
    return pool + added


def named_member(question: str, titles: Mapping[int, str]) -> int | None:
    """The family member the question names: its own title words (minus the stem
    every member shares) overlap the question the MOST, uniquely. ``None`` = none
    or a tie — the turn must not pick a case for the user."""
    if len(titles) < 2:
        return None
    sets = {d: tokens(t) for d, t in titles.items()}
    shared = set.intersection(*sets.values())
    score = {d: len((s - shared) & shared_words(question, titles[d]))
             for d, s in sets.items()}
    top = max(score.values())
    winners = [d for d, v in score.items() if v == top]
    return winners[0] if top > 0 and len(winners) == 1 else None


def _members(hits: Sequence[dict[str, Any]], *, question: str) -> list[int]:
    """The largest family among the pool's documents, best-scored first; ``[]`` when no
    two documents form one. Membership needs the shared title run to carry at least
    :data:`MIN_STEM_TERMS` of the question's topic words (:func:`same_family` with
    ``topic``) — the title IS the grounding that every member is on the question.
    The topic is :func:`specific_topic` (#2966): a shared "Chính sách"/"Quy định" opens
    every policy title, so it never makes two titles one rule for the question."""
    terms = frozenset(token for token, _key in specific_topic(question))
    title: dict[int, str] = {}
    score: dict[int, float] = {}
    for hit in hits:
        doc = branch_mod._int(hit.get("document_id"))
        if doc is None or not hit.get("title"):
            continue
        title.setdefault(doc, str(hit["title"]))
        score[doc] = max(score.get(doc, 0.0), float(hit.get("score") or 0.0))
    docs = sorted(title, key=lambda d: (-score[d], d))
    best: list[int] = []
    for doc in docs:
        group = [d for d in docs if d == doc or same_family(title[doc], title[d], topic=terms)]
        if len(group) > len(best):
            best = group
    return best if len(best) >= 2 else []


def decide(hits: Sequence[dict[str, Any]], *, question: str,
           naming: str = "") -> Any | None:
    """R-8 at T2 — the case decision at DOCUMENT level, for a family in the pool.

    ``None`` when the pool holds no family (the section-level :func:`kb_clarify.decide`
    then runs as before). The question names a member ⇒ ``Clarification(narrowed=…)``
    without the OTHER members' hits (non-members stay: a general rule is neutral).
    It names none ⇒ ``Clarification(options=…)``: one option per member — its section
    covering most of the question — labelled with the case phrase of its title. The
    section-level rule could miss this: it needs the TOP-ranked section itself to be
    on the topic, and a member's "Đối tượng áp dụng" often ranks first. ``naming``:
    the question with the TENANT's abbreviations expanded (data, ``kb_shorthand``),
    used only to find the named member — R-8 "sau khi mở viết tắt".
    """
    from . import kb_clarify as clarify

    members = _members(hits, question=question)
    sections = branch_mod.group(hits) if members else None
    if not sections:
        return None
    titles = {s.document_id: s.document_title for s in sections if s.document_id in members}
    named = named_member(naming or question, titles)
    if named is not None:
        drop = set(members) - {named}
        return clarify.Clarification(narrowed=tuple(
            h for h in hits if branch_mod._int(h.get("document_id")) not in drop))
    terms = topic_terms(question)
    chosen = []
    for doc in members[:clarify.MAX_OPTIONS]:
        own = [s for s in sections if s.document_id == doc]
        if own:
            chosen.append(max(own, key=lambda s: (
                len(terms & set(words(f"{s.document_title}\n{s.text}"))), s.score)))
    if len(chosen) < clarify.MIN_REAL_OPTIONS:
        return None
    options = [clarify.ClarifyOption(s.section_id, label, s.document_title)
               for s, label in zip(chosen, branch_mod.option_labels(chosen))]
    return clarify.Clarification(options=(*options, clarify.escape_option()))


def branch_step(turn: Any, hits: Sequence[dict[str, Any]], *, requested: Any,
                resolution: Any) -> tuple[list[dict[str, Any]], Any]:
    """The cascade's ONE case step (R-8/R-9 + R-1/R-2): pull missing siblings, decide
    at document level for a family, then at section level within what is kept.
    Returns ``(hits, Clarification)``; the caller asks back on options, else answers
    from ``narrowed`` (or ``hits``). Referred evidence (#2894, ``kb_followup_referral``)
    is set aside for the decision and handed back with whatever is kept."""
    from . import kb_clarify as clarify
    from . import metrics as ai_metrics
    from .kb_followup_referral import own

    question = turn.search_question
    cases, referred = own(hits)  # #2894: a referred document is never a rival case
    pool = with_siblings(turn, cases, requested=requested, resolution=resolution,
                         exclude={int(h["document_id"]) for h in referred})
    found = decide(pool, question=question, naming=_naming(turn))
    if found is not None and clarify.may_ask(found.options):
        ai_metrics.KB_CLARIFY.labels(kind="cross_document").inc()
        return [*pool, *referred], found
    if found is not None and found.narrowed is not None:
        pool = list(found.narrowed)
    section = clarify.decide(pool, question=question)
    if found is not None and found.narrowed is not None and section == clarify.Clarification():
        ai_metrics.KB_CLARIFY.labels(kind="narrowed").inc()
    if section.narrowed is not None:
        section = clarify.Clarification(narrowed=(*section.narrowed, *referred))
    return [*pool, *referred], section


def _naming(turn: Any) -> str:
    """The question with the tenant's own abbreviation rows applied — for naming a case
    only. Every writer of ``search_question`` now normalises with the turn's tenant
    (#2784), so it already is that question; this used to re-normalise it because the
    cascade then had the SHARED dictionary only."""
    return str(getattr(turn, "search_question", "") or "")


def faq_case_ok(turn: Any, faq: Any, *, scope_ids: Sequence[int] | None) -> bool:
    """R-8 at T1 — may this FAQ answer verbatim, given its document's family?

    ``True`` when the FAQ's document has no visible sibling, or the question names
    that document's case. A role-free question about a split rule (U1), or one that
    names ANOTHER member, falls through to retrieval, where the branch decision asks
    back / narrows with every member in view.
    """
    doc, title = getattr(faq, "document_id", None), str(getattr(faq, "title", "") or "")
    if doc is None or not title:
        return True
    siblings = _family_titles(turn, {int(doc): title}, exclude=(),
                              binds=_binds(turn, scope_ids))
    if not siblings:
        return True
    titles = {int(doc): title, **siblings}
    named = named_member(_naming(turn), titles)
    if named != int(doc):
        logger.info("kb turn %s: T1 FAQ %s skipped — its document has %d sibling case(s) "
                    "and the question names %s", getattr(turn, "turn_id", "?"),
                    getattr(faq, "id", "?"), len(siblings), named or "none")
        return False
    return True


def pick_evidence(turn: Any, hits: Sequence[dict[str, Any]], section_id: Any, *,
                  requested: Any) -> list[dict[str, Any]]:
    """The evidence of a PICKED ask-back option (R-31 turn 2).

    Within one document a case is a section, so the pick keeps that section only
    (:func:`kb_clarify.restrict`, unchanged). For a family member the case is the
    DOCUMENT — the option only points at one of its sections ("1. Đối tượng áp dụng"
    when every section tied on the title's words), so keeping that section alone
    answered nothing (kind E2E 2026-10-29, G7). The pick then keeps that document:
    its retrieved hits plus the sections retrieval missed (same ACL'd, per-document
    capped fetch as :func:`with_siblings`), the picked section first, at most
    ``MAX_CONTEXT_CHUNKS``. Never widens past the picked document; a section the
    asker cannot see resolves to nothing, exactly as before."""
    from . import kb_answer_prompt as prompt_mod
    from . import kb_clarify as clarify

    picked = clarify.restrict(hits, section_id)
    if clarify.is_escape(section_id) or branch_mod._int(section_id) is None:
        return picked
    binds = _binds(turn, closure.retrieval_scope_ids(turn, requested))
    found = _query(turn, _SECTION_DOC_SQL, {**binds, "section": int(section_id)})
    if not found:
        return picked
    doc, title = int(found[0]["document_id"]), str(found[0].get("title") or "")
    if not _family_titles(turn, {doc: title}, exclude=(), binds=binds):
        return picked
    own = [h for h in hits or () if branch_mod._int(h.get("document_id")) == doc]
    have = {int(h["chunk_id"]) for h in own if h.get("chunk_id") is not None}
    score = max((float(h.get("score") or 0.0) for h in own),
                default=max((float(h.get("score") or 0.0) for h in hits or ()), default=0.0))
    # The user CHOSE this document: its sections are the evidence whether or not
    # they repeat the question's words (the topic words are what retrieval missed).
    extra = [_hit(r, score, doc) for r in _family_rows(turn, [doc], binds=binds).get(doc, [])
             if int(r["chunk_id"]) not in have]
    first = [h for h in own + extra if branch_mod._int(h.get("section_id")) == int(section_id)]
    out = first + [h for h in own + extra if h not in first]
    logger.info("kb turn %s: picked case is document %s (%d retrieved + %d fetched hit(s))",
                getattr(turn, "turn_id", "?"), doc, len(own), len(extra))
    return out[:prompt_mod.MAX_CONTEXT_CHUNKS]


__all__ = [
    "MAX_FAMILY_CHUNKS", "MAX_FAMILY_TITLES", "MAX_SEED_DOCS", "MAX_SIBLINGS",
    "MAX_SIBLING_SECTION_CHUNKS", "MIN_STEM_TERMS", "branch_step", "decide", "faq_case_ok",
    "named_member", "pick_evidence", "same_family", "with_siblings",
]
