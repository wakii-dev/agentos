"""KB applicability-scope resolver — NEVER guesses (ADR-0054; spec R-17/R-18, D-16/D-17).

Two independent axes exist in the KB (ADR-0054 §1):

* **visibility** — who may READ a document (``kb_document_audience``, enforced in
  the retrieval SQL, ``knowledge/hybrid.py``);
* **applicability** — who the content is VALID FOR (``kb_scope`` +
  ``kb_applicability``). This module owns the second one.

The protocol (ADR-0054 §2) is deliberately *incomplete by design*: a question's
scope is only ever **known**, never inferred. There is no "more specific wins"
and no "newer wins"; the only ORDER that exists is the one between four
**explicit bases** (R-30, B 2026-10-09), each of which is a fact rather than a
guess::

    1. explicit  — the (possibly rewritten) question NAMES a BU alias
    2. chosen    — the user picked a scope ON THIS TURN
    3. kept      — the scope this conversation is already running in
    4. account   — the asker's SSO department maps to ONE visible BU (or to
                   several that are NESTED, where their own unit is the deepest)

Naming another business unit mid-conversation therefore switches the
conversation for good (1 beats 3), while the account basis is the weakest: it
applies only when nothing stronger is known, and it is still a verified identity
fact — not an inference about intent (ADR-0054 §2b amendment, R-26). An account
mapped to no visible BU, or to several PEER ones, yields NO basis: ask back.

    bases 1..4 ────────────────────────> requested scope (may be none)
                                                │
                       retrieval candidates grouped by applicability scope
                                                │
          exactly one scope ─────────────────> resolved
          >1 scope, identical documents ─────> resolved with scope = None
                                                (answer cannot differ by scope;
                                                 every label is surfaced instead)
          >1 scope, one CONTAINS the rest ───> resolved AT the ancestor, pool cut
                                                to it (ADR-0068)
          >1 scope, different documents ─────> needs_scope (closed option list)
          no visible scope ─────────────────-> no_evidence (never reveals that
                                                content exists elsewhere)

ADR-0068 amends §2 for NESTED scopes only (``kb_scope.parent_id``): whole-tenant
content is valid inside every unit of that tenant, so when one candidate scope is
an ancestor of all the others the answer is given there — nothing is being elected
— and the pool is cut to that scope's own documents
(:func:`restrict_to_containing_scope`). Siblings are unchanged: electing one of
two peer units is still the guess ADR-0054 forbids, so that case asks back.

A kept/account scope does NOT skip that second phase: retrieval still runs
filtered to the scope and an empty candidate set still refuses, so an inherited
scope can never manufacture an answer.

Everything here is a pure function over rows plus three small read-only SQL
helpers, so the protocol is unit-testable without the answer cascade.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from . import kb_scope_tree as tree

logger = logging.getLogger("agentos.runtime.ai.kb_scope")

#: Resolution outcomes. ``resolved`` / ``needs_scope`` map onto the SSE
#: ``done.data.verdict`` vocabulary; ``no_evidence`` lets the caller run its own
#: refusal branch (it is not a verdict of its own).
STATUS_RESOLVED = "resolved"
STATUS_NEEDS_SCOPE = "needs_scope"
STATUS_NO_EVIDENCE = "no_evidence"

#: How a requested scope was established — ordered by precedence (R-30). Recorded
#: for observability AND used to decide what is worth KEEPING on the conversation:
#: only a deliberate act (``explicit`` / ``chosen``) is persisted; ``kept`` is what
#: was persisted earlier and ``account`` is re-derived from the token every turn.
BASIS_EXPLICIT = "explicit"
BASIS_CHOSEN = "chosen"
BASIS_KEPT = "kept"
BASIS_ACCOUNT = "account"
BASIS_SINGLE_CANDIDATE = "single_candidate"
BASIS_CO_APPLICABLE = "co_applicable"
#: Candidates sat on one ancestor chain and the ancestor answers for all of them
#: (ADR-0068) — not a precedence rule: its content is valid for every candidate.
BASIS_CONTAINING_SCOPE = "containing_scope"

#: Bases that represent a deliberate user act and are therefore remembered on
#: ``kb_conversation.scope_id`` for the following turns (R-30).
STICKY_BASES = (BASIS_EXPLICIT, BASIS_CHOSEN)

# Vietnamese "đ"/"Đ" carry no combining mark, so NFD alone does not fold them.
_EXTRA_FOLD = str.maketrans({"đ": "d", "Đ": "d", "ð": "d", "Ð": "d"})
_WS_RE = re.compile(r"\s+", re.UNICODE)


class UnknownScopeError(ValueError):
    """A scope id was supplied that the asker cannot see (fail-closed)."""


@dataclass(frozen=True)
class ScopeRow:
    """One ``kb_scope`` row. ``tenant_id is None`` = FRT-wide; ``business_unit is
    None`` = whole tenant.

    ``parent_id`` is the catalogue's own tree edge (TD-0263 backfill: each BU scope
    points at its tenant's whole-company row) and the ONLY proof of containment the
    resolver accepts (ADR-0068) — NULL, or a parent outside the asker's visible set,
    means "unknown relationship", i.e. peers. Kept LAST so every existing positional
    construction site stays valid.
    """

    id: int
    tenant_id: str | None
    business_unit: str | None
    label: str
    aliases: tuple[str, ...] = ()
    source_department_codes: tuple[str, ...] = ()
    parent_id: int | None = None

    def as_option(self) -> dict[str, Any]:
        """The pinned FE↔BE shape of ``done.data.scope`` / ``scope_options[]``."""
        return {"id": self.id, "label": self.label}


@dataclass(frozen=True)
class AskerScope:
    """Scope facts about the person asking — sourced ONLY from the verified token.

    ``department_codes`` comes from the ``departments`` claim (ADR-0054 §3), mapped
    to scopes through ``kb_scope.source_department_codes``. ONE mapped visible scope
    — or several that sit on one chain, where the DEEPEST is taken (ADR-0068) —
    becomes the weakest usable basis (``account``, ADR-0054 §2b amendment / R-26):
    an identity fact, not a guess. No match, or several PEER units, yields no basis
    at all and the ask-back protocol runs, because "pick one of the asker's units"
    WOULD be a guess.
    """

    tenant_id: str
    department_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.tenant_id:
            raise ValueError("AskerScope requires a non-empty tenant_id (fail-closed)")


@dataclass(frozen=True)
class RequestedScope:
    """Scope established BEFORE retrieval (conversation choice or an explicit
    mention). ``ambiguous`` is non-empty when the question named more than one
    scope — the caller must ask back instead of picking one."""

    scope: ScopeRow | None = None
    basis: str = ""
    ambiguous: tuple[ScopeRow, ...] = ()


@dataclass(frozen=True)
class ScopeResolution:
    """Outcome of the protocol. ``scope`` may be ``None`` on a ``resolved``
    outcome when several co-applicable scopes share the same documents."""

    status: str
    scope: ScopeRow | None = None
    options: tuple[ScopeRow, ...] = ()
    basis: str = ""

    @property
    def scope_ids(self) -> list[int]:
        if self.scope is not None:
            return [self.scope.id]
        return [s.id for s in self.options]


# ── text folding + explicit mention matching ─────────────────────────────────


def fold(text: str) -> str:
    """Lower-case, strip diacritics, collapse whitespace.

    Mirrors the retrieval side's ``kb_unaccent`` + ``simple`` config so a scope
    typed without diacritics ("nha thuoc") still matches its label ("Nhà thuốc").
    """
    folded = unicodedata.normalize("NFD", (text or "").translate(_EXTRA_FOLD))
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return _WS_RE.sub(" ", folded.casefold()).strip()


def _needles(scope: ScopeRow) -> list[str]:
    """Folded, de-duplicated match terms for one scope (label + aliases)."""
    out: list[str] = []
    # Besides the full label and the aliases, the unit's OWN name is a needle:
    #  * the last "·"-segment of the label ("FPTShop · Điện máy" → "Điện máy") —
    #    only the last one, since the leading tenant part is shared by every unit
    #    of the tenant and would make each mention ambiguous;
    #  * the business_unit code read as words ("dien_may" → "dien may").
    # Incident 2026-10-09: "Còn Điện máy thì sao?" matched nothing, the kept ICT
    # scope stayed, and ICT's figure was answered for Điện máy (silent-wrong).
    extra: list[str] = []
    if "·" in (scope.label or ""):
        extra.append(scope.label.rsplit("·", 1)[-1])
    if scope.business_unit:
        extra.append(scope.business_unit.replace("_", " ").replace("-", " "))
    for raw in (scope.label, *scope.aliases, *extra):
        needle = fold(raw)
        # One-character needles would match inside unrelated words even with a
        # boundary guard once diacritics are gone — refuse them rather than
        # produce false "explicit mentions".
        if len(needle) > 1 and needle not in out:
            out.append(needle)
    return out


def match_explicit_scopes(question: str, scopes: Sequence[ScopeRow]) -> tuple[ScopeRow, ...]:
    """Scopes whose label/alias the question names **explicitly** (ADR-0054 §2a).

    Word-boundary, diacritic-insensitive, case-insensitive. Deliberately dumb: it
    is a dictionary lookup, not inference — nothing here may conclude a scope from
    context (that is the rejected alternative A3).
    """
    haystack = fold(question)
    if not haystack:
        return ()
    hits: list[ScopeRow] = []
    for scope in scopes:
        for needle in _needles(scope):
            if re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack):
                hits.append(scope)
                break
    return tuple(sorted(hits, key=lambda s: s.id))


def scope_ids_for_departments(
    scopes: Sequence[ScopeRow], department_codes: Iterable[str],
) -> list[int]:
    """Scopes mapped from the asker's SSO department codes (ADR-0054 §3).

    Comparison is folded so "ICT " / "ict" / "Nhà Thuốc" all map. Returns scope
    ids ascending. Also drives the ``is_own`` UI hint on ``GET /kb/scopes/mine``.
    """
    wanted = {fold(c) for c in department_codes or () if fold(c)}
    if not wanted:
        return []
    return sorted(
        scope.id for scope in scopes
        if wanted & {fold(code) for code in scope.source_department_codes}
    )


def account_scope(
    scopes: Sequence[ScopeRow], department_codes: Iterable[str],
) -> ScopeRow | None:
    """The asker's own BU — ONLY when the mapping is unambiguous (R-26, T-19).

    Exactly one visible scope mapped from the ``departments`` claim ⇒ that scope
    (basis ``account``). Several mapped scopes that sit on ONE chain ⇒ the DEEPEST
    of them (ADR-0068): a Tiêm chủng employee whose codes also map to the
    whole-company scope belongs to both, and the child is the most specific fact
    that is TRUE of them — their own unit's rule is the one they must follow. Zero
    (no claim / unmapped code), or several PEER units, still ⇒ ``None``: electing
    one of two sibling units, or falling back to "the tenant", is the guess
    ADR-0054 forbids, so the ask-back protocol must run instead.
    """
    matched = scope_ids_for_departments(scopes, department_codes)
    by_id = {s.id: s for s in scopes}
    if len(matched) > 1:
        nested = tree.deepest_nested_scope_id(matched, by_id)
        return by_id.get(nested) if nested is not None else None
    if len(matched) != 1:
        return None
    return by_id.get(matched[0])


# ── SQL helpers (read-only) ──────────────────────────────────────────────────

_VISIBLE_SQL = """
    SELECT id, tenant_id, business_unit, label, aliases, source_department_codes,
           parent_id
    FROM kb_scope
    WHERE status = 'active'
      AND (tenant_id IS NULL OR tenant_id = ANY(%(tenants)s::text[]))
    ORDER BY id
"""


def _row_to_scope(row: dict[str, Any]) -> ScopeRow:
    parent = row.get("parent_id")
    return ScopeRow(
        id=int(row["id"]),
        tenant_id=row.get("tenant_id"),
        business_unit=row.get("business_unit"),
        label=row.get("label") or "",
        aliases=tuple(str(a) for a in (row.get("aliases") or [])),
        source_department_codes=tuple(
            str(c) for c in (row.get("source_department_codes") or [])
        ),
        parent_id=int(parent) if parent is not None else None,
    )


def list_visible_scopes(conn: Any, tenant_id: str) -> list[ScopeRow]:
    """Active scopes the asker may choose: their tenant's + the FRT-wide rows.

    This is the ONLY source of ``scope_options`` — a scope from another tenant can
    therefore never be offered, and ``needs_scope`` cannot leak the existence of
    content outside the asker's tenant.

    "Their tenant's" means the reader's VISIBLE TENANT SET since ADR-0067 — own
    tenant plus active ancestors — so a scope owned by the holding company
    (``tenant_id='frt'``) is selectable by a subsidiary, which it must be for a
    parent document's applicability label to resolve at all
    (``hybrid._SCOPE_SQL`` returns those scope ids, and
    :func:`resolve_from_candidates` drops any candidate scope the asker cannot
    see). A sibling subsidiary's scope is still never in the set. Note the
    pre-existing ``tenant_id IS NULL`` row class ("FRT-wide", visible to everyone)
    is a different, older mechanism and is unchanged.
    """
    if not tenant_id:
        raise ValueError("list_visible_scopes requires a non-empty tenant_id")
    from services.runtime.knowledge import tenant_scope

    with conn.cursor() as cur:
        cur.execute(_VISIBLE_SQL,
                    {"tenants": tenant_scope.visible_tenants(conn, tenant_id)})
        return [_row_to_scope(dict(r)) for r in cur.fetchall()]


# ── the protocol ─────────────────────────────────────────────────────────────


def resolve_requested_scope(
    asker: AskerScope,
    *,
    question: str,
    visible: Sequence[ScopeRow],
    chosen_scope_id: int | None = None,
    kept_scope_id: int | None = None,
) -> RequestedScope:
    """Phase 1 (before retrieval): is the scope already KNOWN?

    Precedence is fixed by R-30 (B 2026-10-09) and documented in the module
    docstring: **named in the question > chosen this turn > kept on the
    conversation > from the account**. Naming a different unit mid-conversation
    is the user's newest and most specific statement of intent, so it outranks
    both an older chip choice and the inherited scope — and the caller persists
    it, which is how "còn Điện máy?" switches the thread for good.

    Two or more named scopes are ambiguous and MUST be asked back; nothing here
    ever elects one of them.

    ``question`` should be the STANDALONE question when R-29 rewrote it, so a
    follow-up that only mentions the unit implicitly still resolves.

    Raises :class:`UnknownScopeError` when ``chosen_scope_id`` is not visible —
    fail-closed, so a forged id cannot widen applicability. A ``kept_scope_id``
    that is no longer visible (scope archived meanwhile) is NOT an error: the
    user did not ask for it on this turn, so it is dropped and the protocol falls
    through to the weaker bases.
    """
    by_id = {s.id: s for s in visible}
    chosen: ScopeRow | None = None
    if chosen_scope_id is not None:
        chosen = by_id.get(int(chosen_scope_id))
        if chosen is None:
            raise UnknownScopeError(
                f"Phạm vi {chosen_scope_id!r} không tồn tại hoặc không thuộc "
                f"tenant {asker.tenant_id!r}."
            )
    named = match_explicit_scopes(question, visible)
    if len(named) > 1:
        return RequestedScope(ambiguous=named)
    if len(named) == 1:
        return RequestedScope(scope=named[0], basis=BASIS_EXPLICIT)
    if chosen is not None:
        return RequestedScope(scope=chosen, basis=BASIS_CHOSEN)
    if kept_scope_id is not None:
        kept = by_id.get(int(kept_scope_id))
        if kept is not None:
            return RequestedScope(scope=kept, basis=BASIS_KEPT)
        logger.warning(
            "kb_scope: conversation scope %s no longer visible to tenant %s — dropped",
            kept_scope_id, asker.tenant_id,
        )
    account = account_scope(visible, asker.department_codes)
    if account is not None:
        return RequestedScope(scope=account, basis=BASIS_ACCOUNT)
    return RequestedScope()


def resolve_from_candidates(
    candidates: Sequence[dict[str, Any]],
    *,
    requested: RequestedScope,
    visible: Sequence[ScopeRow],
) -> ScopeResolution:
    """Phase 2 (after retrieval): group candidates by applicability scope.

    ``candidates`` are hits from ``KnowledgeRetriever.search`` (already filtered by
    tenant + audience + effectivity in SQL), each carrying ``document_id`` and
    ``scope_ids``.

    Two branches still answer with more than one candidate scope in play. The
    ">1 scope but identical documents" one returns ``scope=None`` with ALL labels
    in ``options``: the answer provably cannot differ by scope, so asking back
    would be noise, and no label is silently elected. The ADR-0068 containment one
    answers AT the ancestor when one candidate scope contains the others — see the
    module docstring, and note the pool cut it requires
    (:func:`restrict_to_containing_scope`). Anything else asks back.
    """
    if requested.ambiguous:
        return ScopeResolution(STATUS_NEEDS_SCOPE, options=requested.ambiguous)
    if requested.scope is not None:
        if not candidates:
            return ScopeResolution(STATUS_NO_EVIDENCE)
        return ScopeResolution(
            STATUS_RESOLVED, scope=requested.scope,
            options=(requested.scope,), basis=requested.basis,
        )

    by_id = {s.id: s for s in visible}
    scope_docs = tree.scope_documents(candidates)
    # Drop scopes the asker cannot see (archived, or another tenant's): content
    # labelled only with such a scope is treated as unlabelled → refuse, do not
    # leak that it exists (ADR-0054 §2 "0 phạm vi được xem").
    known = {sid: docs for sid, docs in scope_docs.items() if sid in by_id}
    if len(known) != len(scope_docs):
        logger.warning(
            "kb_scope: %d candidate scope(s) not visible to tenant — ignored",
            len(scope_docs) - len(known),
        )
    if not known:
        return ScopeResolution(STATUS_NO_EVIDENCE)
    options = tuple(by_id[sid] for sid in sorted(known))
    if len(known) == 1:
        return ScopeResolution(
            STATUS_RESOLVED, scope=options[0], options=options,
            basis=BASIS_SINGLE_CANDIDATE,
        )
    doc_sets = list(known.values())
    if all(docs == doc_sets[0] for docs in doc_sets):
        return ScopeResolution(
            STATUS_RESOLVED, scope=None, options=options, basis=BASIS_CO_APPLICABLE,
        )
    containing = tree.containing_scope_id(known, by_id)
    if containing is not None:
        # ADR-0068: one candidate is an ancestor of the rest, so its content is
        # valid for all of them — nothing to choose, and a stray unit-level chunk
        # may not veto a whole-tenant answer. The pool MUST then be cut with
        # :func:`restrict_to_containing_scope`.
        scope = by_id[containing]
        logger.info("kb_scope: scope %s contains candidate scope(s) %s — answered "
                    "at the ancestor instead of asking back", containing,
                    sorted(set(known) - {containing}))
        return ScopeResolution(
            STATUS_RESOLVED, scope=scope, options=(scope,),
            basis=BASIS_CONTAINING_SCOPE,
        )
    return ScopeResolution(STATUS_NEEDS_SCOPE, options=options)


def restrict_to_containing_scope(
    candidates: Sequence[dict[str, Any]], resolution: ScopeResolution,
) -> list[dict[str, Any]]:
    """The pool cut that basis ``containing_scope`` REQUIRES (ADR-0068 rule 2).

    Resolving at the ancestor states "this holds for the whole subtree", and only
    the ancestor's OWN documents carry that guarantee: a candidate labelled solely
    with a descendant scope must leave the pool before the composer, the citations
    and the cache see it, or a unit-only rule gets served under the whole-tenant
    label (silent-wrong at the applicability boundary, §0 invariant 4).

    A no-op for every other outcome — those pools are already uniform at the label
    they carry. At least one candidate always survives: the ancestor is itself a
    candidate scope.
    """
    if resolution.basis != BASIS_CONTAINING_SCOPE or resolution.scope is None:
        return list(candidates)
    keep = resolution.scope.id
    return [hit for hit in candidates or () if keep in tree.hit_scope_ids(hit)]


__all__ = [
    "BASIS_ACCOUNT", "BASIS_CHOSEN", "BASIS_CO_APPLICABLE",
    "BASIS_CONTAINING_SCOPE", "BASIS_EXPLICIT",
    "BASIS_KEPT", "BASIS_SINGLE_CANDIDATE", "STICKY_BASES",
    "STATUS_NEEDS_SCOPE", "STATUS_NO_EVIDENCE", "STATUS_RESOLVED",
    "AskerScope", "RequestedScope", "ScopeResolution", "ScopeRow", "UnknownScopeError",
    "account_scope", "fold", "list_visible_scopes", "match_explicit_scopes",
    "resolve_from_candidates", "resolve_requested_scope",
    "restrict_to_containing_scope", "scope_ids_for_departments",
]
