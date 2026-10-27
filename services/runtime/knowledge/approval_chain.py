"""The approval chain as DATA: resolve it, separate its duties (R-13), and the three
generic chain rules of spec kb-doc-faq-lifecycle D-4 (skip-ahead, entry-by-creator,
owner-lock). :mod:`faq_approval` owns the TRANSITIONS and re-exports every name here.

**Resolution is by SPECIFICITY, and it never guesses.** A row may be scoped by tenant
(+2), by business category (+1), by both or by neither (the FLOOR). Per ``stage_key``
the most specific ELIGIBLE row wins; the losers' ids ride along in
:attr:`Stage.alias_ids` so an FAQ waiting on a superseded row stays in the chain. An
``archived`` specific row REMOVES a step the floor keeps. A category-scoped row is never
applied to an FAQ without a category: a step that exists ONLY per category is then
**ambiguous** and :meth:`Chain.require` refuses with ``STAGE_AMBIGUOUS`` (409).

**Separation of duties is a property of the STEP** (``sod_mode``, default ``off``):
``no_prev_actor`` reads the JOURNAL (who moved this FAQ through the previous step);
``no_self_edit`` refuses whoever wrote or last rewrote it (``kb_faq.edited_by``).

**Who holds a stage** (:func:`may_act`) is the token roles read through
``LEGACY_ROLE_EQUIVALENTS`` (``hr.operator`` = ``kb.author``, ``hr.lead`` = ``kb.lead``).
``platform.admin`` is no longer an override (D-15). The department half of "may act"
lives in :mod:`department_access`. Pure DB reads; callers own the transaction.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Sequence

from services.runtime.migrations.kb_governance_wave3 import (
    ROLE_ID_PATTERN, SOD_NO_PREV_ACTOR, SOD_OFF,
)
from services.runtime.migrations.kb_sod_self_edit import SOD_MODES, SOD_NO_SELF_EDIT
from services.runtime.migrations.kb_quality_wave2 import (
    STAGE_GRANULARITIES, STAGE_STATUSES,
)

from . import faq_gate as gate

logger = logging.getLogger(__name__)

#: A stage's review UNIT: ``per_question`` = tick each question (HR staff / lead) ·
#: ``per_document`` = one decision for the whole document (the director releasing a
#: policy). The vocabulary is owned by the migration's CHECK; asserted here so a
#: rename fails the boot instead of silently matching nothing.
GRANULARITY_PER_QUESTION = "per_question"
GRANULARITY_PER_DOCUMENT = "per_document"
if set(STAGE_GRANULARITIES) != {GRANULARITY_PER_QUESTION, GRANULARITY_PER_DOCUMENT}:
    raise RuntimeError(f"kb_approval_stage.granularity drifted: {STAGE_GRANULARITIES}")

#: ``kb_approval_stage.status`` — soft-delete only (rules §5.3): an archived row keeps
#: every ``kb_gate_log`` entry and every waiting FAQ pointing at a valid id.
STATUS_ACTIVE = "active"
STATUS_ARCHIVED = "archived"
if set(STAGE_STATUSES) != {STATUS_ACTIVE, STATUS_ARCHIVED}:
    raise RuntimeError(f"kb_approval_stage.status drifted: {STAGE_STATUSES}")

#: ``kb_gate_log.decision`` additions of wave 2: ``submitted`` = the FAQ ENTERED the
#: chain · ``stage_approved`` = a non-final stage passed it on. ``published`` stays the
#: FINAL stage's decision, so "what went live, released by whom" is one word, one query.
DECISION_SUBMITTED = "submitted"
DECISION_STAGE_APPROVED = "stage_approved"

#: Journalled decisions that mean "this person MOVED the FAQ FORWARD through a step" —
#: the SoD predicate. ``rejected`` / ``changes_requested`` are deliberately absent:
#: they move content OUT of service, and gating the conservative direction would mean
#: the only person who noticed a problem is barred from acting on it.
SOD_FORWARD_DECISIONS: tuple[str, ...] = (DECISION_STAGE_APPROVED, DECISION_SUBMITTED)

#: ``platform.admin`` is NOT a stage override any more (spec kb-doc-faq-lifecycle D-15,
#: OQ-7): it reads and configures every department but gives no verdict. Kept as a name
#: so a refusal can say ``ADMIN_READ_ONLY`` and reports can leave it out.
ADMIN_ROLE = "platform.admin"
CODE_ADMIN_READ_ONLY = "ADMIN_READ_ONLY"
CODE_FORBIDDEN_STAGE = "FORBIDDEN_APPROVAL_STAGE"
#: owner-lock (D-4): only the FINAL stage may act on this FAQ.
CODE_FINAL_STAGE_ONLY = "FINAL_STAGE_ONLY"

#: Machine code of the refusal R-13 asks for when the category cannot be resolved.
#: The FE keys its state off this, never off the Vietnamese prose.
CODE_STAGE_AMBIGUOUS = "STAGE_AMBIGUOUS"
CODE_FORBIDDEN_SOD = "FORBIDDEN_SOD"

#: What a step IS — the ONE column list. The admin writer (``api._kb_approval_db``)
#: selects through these too, so the screen and the resolver cannot disagree about a
#: step's shape.
STAGE_COLUMNS = ("s.id, s.tenant_id, s.category_id, s.stage_key, s.label, s.role, "
                 "s.granularity, s.can_edit, s.ord, s.status, s.sod_mode, "
                 "cat.slug AS category_slug, cat.label AS category_label")
STAGE_FROM = ("FROM kb_approval_stage s "
              "LEFT JOIN kb_category cat ON cat.id = s.category_id")


@dataclass(frozen=True)
class Stage:
    """One configured approval step. Built only by :func:`resolve_chain`."""
    id: int
    stage_key: str
    label: str
    role: str
    granularity: str
    can_edit: bool
    ord: int
    tenant_id: str | None = None
    #: Business category this step governs; ``None`` = every category (the floor).
    category_id: int | None = None
    category_slug: str = ""
    category_label: str = ""
    #: ``off`` | ``no_prev_actor`` — see :func:`sod_blocking_stage`.
    sod_mode: str = SOD_OFF
    #: Other ``kb_approval_stage.id`` values naming the SAME step — an override is a
    #: different ROW for the same ``stage_key``, and FAQ already waiting on the row it
    #: superseded must not silently fall out of the chain when one is added.
    alias_ids: tuple[int, ...] = ()

    @property
    def ids(self) -> tuple[int, ...]:
        """Every id that means "waiting at this step" (winner + superseded rows)."""
        return (self.id, *self.alias_ids)

    def as_dict(self) -> dict[str, Any]:
        """Wire shape for the screen (the FE reads the chain, never guesses it)."""
        return {"id": self.id, "stage_key": self.stage_key, "label": self.label,
                "role": self.role, "granularity": self.granularity, "ord": self.ord,
                "can_edit": self.can_edit, "shared": self.tenant_id is None,
                "category_id": self.category_id, "category_slug": self.category_slug,
                "category_label": self.category_label, "sod_mode": self.sod_mode}


class ChainStateError(ValueError):
    """Row/chain state forbids this step (409). ``code`` + ``status`` make the API
    envelope stable instead of prose the FE would have to pattern-match."""

    def __init__(self, message: str, *, code: str, status: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.status = status


class ChainRoleError(PermissionError):
    """Caller lacks the role a stage requires (403). Deliberately NOT a ``ValueError``:
    collapsing the two would answer 422 for an authorization failure."""

    def __init__(self, message: str, *, stage: Stage, code: str) -> None:
        super().__init__(message)
        self.stage = stage
        self.code = code


@dataclass(frozen=True)
class Ambiguity:
    """A step that exists only per category, asked for without one (R-13).

    Carries the candidate categories so the message can NAME them: "pick one of
    Finance / HR" is actionable, "ambiguous" is not.
    """
    stage_key: str
    category_ids: tuple[int, ...]
    category_labels: tuple[str, ...]

    @property
    def message_vi(self) -> str:
        names = " · ".join(self.category_labels) or "các danh mục đã cấu hình"
        return (f"Bước “{self.stage_key}” chỉ được cấu hình theo DANH MỤC ({names}) "
                "và FAQ/yêu cầu này không có danh mục — hệ thống không tự chọn hộ. "
                "Hãy gán danh mục cho văn bản nguồn, hoặc thêm một bước dùng chung "
                "(không danh mục) làm mặc định.")


@dataclass(frozen=True)
class Chain:
    """The resolved chain for one ``(tenant, category)`` pair + what could NOT resolve.

    Two readers with different needs, ONE resolution: a verdict must fail loud on an
    unresolvable step (:meth:`require`), while a report — the D-A2 sweep, the admin
    banner — has to be able to DESCRIBE a broken configuration without crashing. A
    second resolver for the second need is how the two would start disagreeing.
    """
    stages: tuple[Stage, ...]
    ambiguous: tuple[Ambiguity, ...] = ()
    category_id: int | None = None

    def require(self) -> tuple[Stage, ...]:
        """The stages, or ``STAGE_AMBIGUOUS`` (409) when a step could not be resolved."""
        if self.ambiguous:
            raise ChainStateError(self.ambiguous[0].message_vi,
                                  code=CODE_STAGE_AMBIGUOUS,
                                  status=self.ambiguous[0].stage_key)
        return self.stages


def _specificity(row: dict[str, Any]) -> int:
    return (2 if row["tenant_id"] is not None else 0) + (
        1 if row["category_id"] is not None else 0)


def _stage(row: dict[str, Any], alias_ids: tuple[int, ...]) -> Stage:
    return Stage(
        id=int(row["id"]), stage_key=str(row["stage_key"]), label=str(row["label"]),
        role=str(row["role"]), granularity=str(row["granularity"]),
        can_edit=bool(row["can_edit"]), ord=int(row["ord"]),
        tenant_id=row["tenant_id"],
        category_id=None if row["category_id"] is None else int(row["category_id"]),
        category_slug=str(row.get("category_slug") or ""),
        category_label=str(row.get("category_label") or ""),
        sod_mode=str(row.get("sod_mode") or SOD_OFF), alias_ids=alias_ids)


def resolve_chain(conn: Any, tenant_id: str, *,
                  category_id: int | None = None) -> Chain:
    """THE resolver — the chain that governs ``(tenant_id, category_id)``. Never raises.

    One query over the tenant's whole configuration (shared rows + its own), then the
    specificity table in the module docstring decides per ``stage_key``. Rows of a
    DIFFERENT category are not candidates; when the request has no category at all
    they are what makes a step :class:`Ambiguity` instead of a winner.
    """
    with conn.cursor() as cur:
        cur.execute(f"SELECT {STAGE_COLUMNS} {STAGE_FROM} "
                    "WHERE s.tenant_id IS NULL OR s.tenant_id = %s "
                    "ORDER BY s.ord, s.id", (tenant_id,))
        rows = [dict(r) for r in cur.fetchall()]

    wanted = None if category_id is None else int(category_id)
    winner: dict[str, dict[str, Any]] = {}
    eligible_ids: dict[str, list[int]] = {}
    foreign: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = str(row["stage_key"])
        row_cat = None if row["category_id"] is None else int(row["category_id"])
        if row_cat is not None and row_cat != wanted:
            # Another category's step: never applied here, but remembered — with no
            # category of our own it is the reason this step cannot be resolved.
            if str(row["status"]) == STATUS_ACTIVE:
                foreign.setdefault(key, []).append(row)
            continue
        eligible_ids.setdefault(key, []).append(int(row["id"]))
        current = winner.get(key)
        if current is None or _specificity(row) > _specificity(current):
            winner[key] = row

    stages = [
        _stage(row, tuple(i for i in eligible_ids[key] if i != int(row["id"])))
        for key, row in winner.items() if str(row["status"]) == STATUS_ACTIVE
    ]
    ambiguous = tuple(
        Ambiguity(stage_key=key,
                  category_ids=tuple(int(r["category_id"]) for r in cands),
                  category_labels=tuple(str(r["category_label"] or r["category_slug"]
                                             or f"#{r['category_id']}")
                                        for r in cands))
        for key, cands in sorted(foreign.items()) if key not in winner
    )
    return Chain(stages=tuple(sorted(stages, key=lambda s: (s.ord, s.id))),
                 ambiguous=ambiguous, category_id=wanted)


def load_chain(conn: Any, tenant_id: str, *,
               category_id: int | None = None) -> tuple[Stage, ...]:
    """The ACTIVE chain, in order. Empty tuple = no chain configured.

    TOLERANT by contract: a step that could not be resolved is simply absent, so a
    governance REPORT (``approval_consistency``, the admin screens) can describe a
    broken configuration instead of failing. Every path that gives or gates a VERDICT
    must use ``resolve_chain(...).require()`` — a missing step there would publish
    content that was supposed to wait.
    """
    return resolve_chain(conn, tenant_id, category_id=category_id).stages


def category_of_document(conn: Any, document_id: Any) -> int | None:
    """The business category an FAQ inherits — ``kb_document.category_id``.

    R-13 keeps the category where it already is (projected by ``faq_store`` at
    ``kb_faq.source_document_id`` → ``kb_document.category_id``): no new column on
    ``kb_faq``, no second join in the serving path, nothing to backfill.
    """
    if document_id is None:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT category_id FROM kb_document WHERE id = %s",
                    (int(document_id),))
        row = cur.fetchone()
    value = None if row is None else row["category_id"]
    return None if value is None else int(value)


def category_of_row(row: dict[str, Any]) -> int | None:
    """The category of an FAQ row as ``faq_store`` already returns it (no extra query)."""
    value = row.get("category_id")
    return None if value is None else int(value)


# ── navigation (pure, on an already-resolved chain) ──────────────────────────


def stage_by_id(chain: Sequence[Stage], stage_id: Any) -> Stage | None:
    if stage_id is None:
        return None
    wanted = int(stage_id)
    return next((s for s in chain if wanted in s.ids), None)


def stage_by_key(chain: Sequence[Stage], stage_key: str) -> Stage | None:
    return next((s for s in chain if s.stage_key == str(stage_key or "")), None)


def first_stage(chain: Sequence[Stage]) -> Stage | None:
    return chain[0] if chain else None  # where a new FAQ enters; None = no chain


def _position(chain: Sequence[Stage], stage: Stage) -> int:
    return next((i for i, c in enumerate(chain) if c.id == stage.id), -1)


def next_stage(chain: Sequence[Stage], stage: Stage) -> Stage | None:
    """The stage after ``stage``, or ``None`` when it is the FINAL one (⇒ serve)."""
    index = _position(chain, stage)
    return chain[index + 1] if 0 <= index < len(chain) - 1 else None


def previous_stage(chain: Sequence[Stage], stage: Stage) -> Stage | None:
    """Where "yêu cầu chỉnh sửa" sends the row back to; ``None`` at the first stage."""
    index = _position(chain, stage)
    return chain[index - 1] if index > 0 else None


def is_final(chain: Sequence[Stage], stage: Stage) -> bool:
    return bool(chain) and chain[-1].id == stage.id  # passing it crosses the boundary


def held_roles(roles: Sequence[str]) -> frozenset[str]:
    """The token roles plus the level each legacy HR role stands for (D-3:
    ``hr.operator`` → ``kb.author``, ``hr.lead`` → ``kb.lead``) — one reading of
    "which roles does this person hold" for every stage check."""
    from services.runtime.migrations.kb_doc_faq_lifecycle_data import (
        LEGACY_ROLE_EQUIVALENTS,
    )

    held = {str(r) for r in roles or ()}
    return frozenset(held | {LEGACY_ROLE_EQUIVALENTS[r] for r in held
                             if r in LEGACY_ROLE_EQUIVALENTS})


def may_act(stage: Stage, roles: Sequence[str]) -> bool:
    """Whether ``roles`` hold THIS stage's role (legacy equivalents count, admin not)."""
    return stage.role in held_roles(roles)


def may_edit(stage: Stage, roles: Sequence[str]) -> bool:
    """May ``roles`` rewrite the FAQ waiting at ``stage``? Both halves are data:
    ``role`` (who) + ``can_edit`` — a ``can_edit = FALSE`` stage reviews, never writes."""
    return bool(stage.can_edit) and may_act(stage, roles)


def acting_role(stage: Stage, roles: Sequence[str]) -> str:
    # journalled with the decision: the stage role the person acted as
    return stage.role if may_act(stage, roles) else ""


# ── D-4: the three generic chain rules (every department, never per case) ─────


def acted_through(chain: Sequence[Stage], stage: Stage, roles: Sequence[str], *,
                  final_only: bool = False) -> Stage | None:
    """skip-ahead: the HIGHEST stage at or after ``stage`` that ``roles`` hold — a
    later stage's holder may decide an earlier step, and the FAQ then goes past that
    highest stage. The jump never crosses a change of granularity (a per-document
    release is one decision) nor a ``no_prev_actor`` step (it needs ANOTHER person than
    the one who just passed the step before). ``final_only`` (owner-lock) admits only
    the final stage. ``None`` = may not act."""
    index = _position(chain, stage)
    best: Stage | None = None
    for candidate in chain[index:] if index >= 0 else ():
        if candidate.granularity != stage.granularity or (
                candidate is not stage and candidate.sod_mode == SOD_NO_PREV_ACTOR):
            break
        if may_act(candidate, roles) and (not final_only or candidate is chain[-1]):
            best = candidate
    return best


def passed_stages(chain: Sequence[Stage], stage: Stage, target: Stage) -> tuple[Stage, ...]:
    """The steps one skip-ahead decision covers, ``stage`` … ``target`` inclusive."""
    return tuple(chain[_position(chain, stage):_position(chain, target) + 1])


def holds_final(chain: Sequence[Stage], roles: Sequence[str]) -> bool:
    return bool(chain) and may_act(chain[-1], roles)


def entry_after_creator(chain: Sequence[Stage], roles: Sequence[str]) -> Stage | None:
    """entry-by-creator: a hand-added FAQ starts right AFTER the creator's highest
    stage (the creator already approved their own level). ``None`` = past the final
    stage ⇒ released (or no chain). Holding no stage ⇒ the first stage."""
    held = [i for i, s in enumerate(chain) if may_act(s, roles)]
    if not held:
        return first_stage(chain)
    following = max(held) + 1
    return chain[following] if following < len(chain) else None


def refusal_code(chain: Sequence[Stage], roles: Sequence[str]) -> str:
    """``ADMIN_READ_ONLY`` for a platform admin who holds no stage (D-15), otherwise the
    stage refusal — so the screen can tell "admins only watch" from "not your step"."""
    holds_any = any(may_act(s, roles) for s in chain)
    if ADMIN_ROLE in {str(r) for r in roles or ()} and not holds_any:
        return CODE_ADMIN_READ_ONLY
    return CODE_FORBIDDEN_STAGE


# ── separation of duties (R-13 (3)) ──────────────────────────────────────────


def sod_blocking_stage(conn: Any, tenant_id: str, *, faq_id: Any,
                       chain: Sequence[Stage], stage: Stage,
                       actor: str) -> Stage | None:
    """The previous step THIS actor already moved THIS FAQ through, or ``None``.

    Only when the step asks for it (``sod_mode = 'no_prev_actor'``) — ``off`` is the
    default and returns ``None`` without a query, so a tenant that has not opted in
    pays nothing and behaves exactly as before (OQ-16).

    The evidence is the JOURNAL (``kb_gate_log``: stage + actor + decision), not a new
    column: the audit trail and the rule can then never disagree, and a step that was
    superseded by an override still counts (``alias_ids``) because it is the SAME step.
    Read-only.
    """
    if str(stage.sod_mode or SOD_OFF) != SOD_NO_PREV_ACTOR:
        return None
    previous = previous_stage(chain, stage)
    if previous is None or not str(actor or "").strip():
        return None   # nothing before the first step; an unattributed call cannot clash
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM kb_gate_log WHERE tenant_id = %s AND subject_kind = %s "
            "  AND subject_id = %s AND approval_stage_id = ANY(%s::bigint[]) "
            "  AND actor = %s AND decision = ANY(%s::text[]) LIMIT 1",
            (tenant_id, gate.SUBJECT_FAQ, int(faq_id), list(previous.ids),
             str(actor), list(SOD_FORWARD_DECISIONS)))
        hit = cur.fetchone() is not None
    return previous if hit else None


def assert_sod(conn: Any, tenant_id: str, *, faq_id: Any, chain: Sequence[Stage],
               stage: Stage, actor: str) -> None:
    """Raise ``FORBIDDEN_SOD`` (403) when ``actor`` already passed this FAQ forward at
    the previous step and this step demands separation of duties."""
    previous = sod_blocking_stage(conn, tenant_id, faq_id=faq_id, chain=chain,
                                  stage=stage, actor=actor)
    if previous is None:
        return
    logger.info("kb approval SoD block: faq=%s stage=%s actor=%s previous=%s",
                faq_id, stage.stage_key, actor, previous.stage_key)
    raise ChainRoleError(
        f"Bước “{stage.label}” yêu cầu người duyệt KHÁC người đã xử lý ở bước "
        f"“{previous.label}” — anh chị đã gửi/duyệt FAQ này ở bước trước, nên bước này "
        "phải do người khác quyết.", stage=stage, code=CODE_FORBIDDEN_SOD)

#: Four-eyes: at a ``no_self_edit`` step nobody passes forward content they wrote or
#: last rewrote.
CODE_FORBIDDEN_SELF_APPROVAL = "FORBIDDEN_SELF_APPROVAL"


def assert_four_eyes(row: dict[str, Any], *, stage: Stage, actor: str) -> None:
    """Raise ``FORBIDDEN_SELF_APPROVAL`` (403) when the step demands it
    (``sod_mode = 'no_self_edit'``) and ``actor`` authored or last edited the FAQ's
    content (``kb_faq.edited_by``: set by manual create and by every content edit).

    A property of the STEP (spec kb-faq-admin-restore R-9): ``off`` / ``no_prev_actor``
    return at once. Generated FAQ carry no human ``edited_by`` and system actors
    (``seed:…``) never match a person.
    """
    if str(stage.sod_mode or SOD_OFF) != SOD_NO_SELF_EDIT:
        return
    editor = str(row.get("edited_by") or "").strip().lower()
    if not editor or editor != str(actor or "").strip().lower():
        return
    logger.info("kb approval four-eyes block: faq=%s stage=%s actor=%s",
                row.get("id"), stage.stage_key, actor)
    raise ChainRoleError(
        f"Anh chị là người soạn/sửa nội dung FAQ này nên không thể duyệt nó ở bước "
        f"“{stage.label}” — cần một người khác duyệt.", stage=stage,
        code=CODE_FORBIDDEN_SELF_APPROVAL)


__all__ = [
    "ADMIN_ROLE", "CODE_ADMIN_READ_ONLY", "CODE_FINAL_STAGE_ONLY", "CODE_FORBIDDEN_STAGE",
    "acted_through", "entry_after_creator", "held_roles", "holds_final", "passed_stages",
    "refusal_code", "CODE_FORBIDDEN_SELF_APPROVAL", "CODE_FORBIDDEN_SOD", "CODE_STAGE_AMBIGUOUS",
    "DECISION_STAGE_APPROVED", "DECISION_SUBMITTED", "GRANULARITY_PER_DOCUMENT",
    "GRANULARITY_PER_QUESTION", "ROLE_ID_PATTERN", "SOD_FORWARD_DECISIONS",
    "SOD_MODES", "SOD_NO_PREV_ACTOR", "SOD_NO_SELF_EDIT", "SOD_OFF", "STAGE_COLUMNS",
    "STAGE_FROM",
    "STAGE_GRANULARITIES", "STAGE_STATUSES", "STATUS_ACTIVE", "STATUS_ARCHIVED",
    "Ambiguity", "Chain", "ChainRoleError", "ChainStateError", "Stage", "acting_role",
    "assert_four_eyes", "assert_sod", "category_of_document", "category_of_row", "first_stage",
    "is_final",
    "load_chain", "may_act", "may_edit", "next_stage", "previous_stage",
    "resolve_chain", "sod_blocking_stage", "stage_by_id", "stage_by_key",
]
