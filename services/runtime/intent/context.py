"""S1 — the label set this principal is ALLOWED to be routed to (SDD ch.3.5).

This is the half of the gateway that makes "RBAC before kNN" possible: the
router never scores a label that is not in this set, so an unauthorised workflow
cannot win a turn even with cosine 0.99 (invariant 1, SDD 3.5; red-when-removed
test (a) in SDD 3.10).

Why compute it here and not inside the SQL of the router: the set is built from
THREE different sources (the user's workflows, the user's skills, the platform's
tool registry) plus a few always-available labels. Resolving it once, in code,
keeps the router's SQL a single bounded ``label = ANY(%s)`` instead of a join
graph that would have to be re-derived for every call site.

Everything in this module is a READ. Nothing here grants anything: being in
``allowed_labels`` means "this label may be CONSIDERED", and the real
authorisation for an effect happens at the S5 gate (:mod:`.gate`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from .labels import BARE_LABELS, FALLBACK_LABEL

#: Visibility values that make a row readable beyond its owner. ``department`` is
#: deliberately NOT here: the token carries SSO department CODES while the row
#: carries ``org_unit_id``, and the mapping between them only exists after the
#: identity ETL (T-41). Treating ``department`` as private until then can only
#: ever HIDE a row (fail-closed) — the same call B made for the worker roster.
_SHARED_VISIBILITY: tuple[str, ...] = ("tenant", "ho")

#: Workflow/skill lifecycle state that may be started from a chat turn. v3's
#: vocabulary (``migrations/_status_vocab.py``) is draft|tested|published|
#: deprecated|archived — SDD 3.5 says ``status='active'``, which is the *v2*
#: word; ``published`` is its v3 equivalent (SDD 2.5 maps active → published).
_RUNNABLE_STATUS = "published"

#: Ownership = ``owner_sub``, else the legacy ``created_by`` (the ONE rule,
#: ``_workflows_lifecycle_state.owner_of``): teach activation writes ``created_by`` and a
#: ``personal`` row, so without the fallback a person could not route to a workflow they
#: just taught (intent golden over the ingress, 2026-10-20: every workflow turn → kb).
_WORKFLOW_SQL_TEMPLATE = """
    SELECT id, name, description
    FROM workflows w
    WHERE tenant_id = %(tenant)s
      AND status = %(status)s
      AND NOT ephemeral
      AND (visibility = ANY(%(shared)s::text[]) OR owner_sub = %(sub)s
           OR (coalesce(owner_sub, '') = '' AND created_by = %(sub)s))
      AND {assignment}{only}
    ORDER BY id
    LIMIT %(cap)s
"""


def _workflow_sql(only: bool = False) -> str:
    """The workflow label query, with the worker-assignment predicate composed in.

    Spec O-3: a workflow whose owning digital worker is not assigned to this
    principal must not even be OFFERED as a candidate label — "Cowork không gợi ý
    nhãn đó". The predicate text comes from
    ``workers/membership.assignment_predicate`` (the ONE rule; see that module's
    "one rule, two shapes" note), so this stays a single bounded statement instead
    of an authorisation loop per workflow.

    The ``runs.trigger`` half is applied by the CALLER (:func:`allowed_labels` /
    :func:`admits`, :func:`_may_trigger`), not in this SQL: B decided on 2026-12-09
    (spec ``kb-chat-intent-access`` R-3, "Ẩn") that a person who cannot run a workflow
    must not even SEE it as a suggestion — the earlier reading ("gated at the effect
    door anyway, so offer it") let every employee be offered HR processes they could
    never start. One RBAC read per turn is the accepted cost. The effect door still
    re-checks both halves (``dispatch.start_run`` → ``may_run``).
    """
    from services.runtime.workers.membership import assignment_predicate

    return _WORKFLOW_SQL_TEMPLATE.format(assignment=assignment_predicate("w"),
                                         only="\n      AND id = %(wid)s" if only else "")

_SKILL_SQL = """
    SELECT DISTINCT skill_type
    FROM skills
    WHERE tenant_id = %(tenant)s
      AND status = %(status)s
      AND (visibility = ANY(%(shared)s::text[]) OR owner_sub = %(sub)s)
    ORDER BY skill_type
    LIMIT %(cap)s
"""

#: Hard cap per family. A principal with thousands of visible workflows would
#: otherwise build a multi-thousand-element ``ANY(%s)`` on every turn; the cap
#: keeps the T0 query bounded. Hitting it is a signal, not a silent truncation —
#: :attr:`AllowedLabels.capped` records it and the gateway audits it.
MAX_PER_FAMILY = 200


@dataclass(frozen=True)
class AllowedLabels:
    """The S1 result: the label set + the human titles for a clarify question."""

    labels: tuple[str, ...]
    #: label → short human title, used to build the T1 state text and the
    #: clarify options (the model sees descriptions, never raw labels — B-P0-3).
    titles: dict[str, str] = field(default_factory=dict)
    #: families that hit :data:`MAX_PER_FAMILY`.
    capped: tuple[str, ...] = ()
    #: workflow id → its NAME (no description), for name grounding
    #: (:mod:`.grounding`): which workflow a turn names, and which names are
    #: near-duplicates (TD-0614).
    names: dict[str, str] = field(default_factory=dict)

    def __contains__(self, label: object) -> bool:
        return label in self.labels

    def title_of(self, label: str) -> str:
        return self.titles.get(label) or label

    def display_title(self, label: str) -> str | None:
        """The title a PERSON may see, or ``None`` when the label has no human title
        (a tool without a Vietnamese name — spec R-6: omit it, never show the id)."""
        return self.titles.get(label) or None

    def with_label(self, label: str, title: str) -> "AllowedLabels":
        """This set plus ONE label the turn's own context offered (an attached file —
        ``gateway.TurnContext``). Scoped to the turn: nothing is persisted, and the
        label still has to pass S4/S5 like any other."""
        if label in self.labels:
            return self
        return AllowedLabels(labels=(*self.labels, label),
                             titles={**self.titles, label: title},
                             capped=self.capped, names=self.names)


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict]:
    """Run a read. Rows are indexed by COLUMN NAME — every connection in this
    repo is opened with ``row_factory=dict_row`` (``db_pool``, ``kb_connection``,
    the ``pg_conn`` test fixture), so positional access would break on all of
    them."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def _tool_title(tool: dict) -> str:
    """The HUMAN title of a tool, or ``""`` when it has none (spec R-6).

    ``display_name`` first, then the first sentence of ``description`` — but never a
    text that carries the tool's machine identifier (the MCP projection names a tool
    ``"<server> · <tool>"``, which is an id, not Vietnamese). ``""`` keeps the label
    routable while :meth:`AllowedLabels.display_title` hides it from clarify options.
    """
    name = str(tool.get("name") or "")
    ident = {p for p in re.split(r"[:.·\s]+", name) if len(p) > 2} - {"mcp"}
    for raw in (tool.get("display_name"), tool.get("description")):
        text = re.split(r"(?<=[.!?])\s", str(raw or "").strip(), maxsplit=1)[0].rstrip(".")
        if text and not any(part in text for part in ident):
            return text[:160]
    return ""


def _tool_labels() -> tuple[tuple[str, str], ...]:
    """``action:<tool>`` for every registered tool, with its human title (:func:`_tool_title`).

    NOTE (open question OQ-I1 in the handoff): SDD 3.5 writes
    "``ToolRegistry.list_tools()`` ∩ permission của role", but there is no
    tool→permission map in the code today. Including the whole registry here is
    the honest version: a tool label may be CONSIDERED, and :mod:`.gate` still
    refuses or escalates it by ``risk_level``/``delegation_level``. Narrowing
    later only removes labels, so it cannot widen access retroactively.
    """
    from services.runtime.tools.registry import ToolRegistry

    out: list[tuple[str, str]] = []
    for tool in ToolRegistry.get_instance().list_tools():
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        out.append((f"action:{name}", _tool_title(tool)))
    return tuple(sorted(out)[:MAX_PER_FAMILY])


def _kb_labels(departments: Sequence[str]) -> tuple[tuple[str, str], ...]:
    """``kb:<scope>`` for the identity's KB scopes, plus the safe default.

    ``kb:default`` always exists because it is the FALLBACK target: when nothing
    reaches ``tau_route`` the turn goes to the KB cascade, whose evidence gate
    and verifier can still refuse it. A turn must never be unroutable.
    """
    out = [(FALLBACK_LABEL, "Hỏi đáp quy trình/quy định")]
    for dept in departments:
        code = str(dept or "").strip().lower()
        if code:
            out.append((f"kb:{code}", f"Hỏi đáp quy định của {code}"))
    return tuple(dict(out).items())


def allowed_labels(
    conn: Any, principal: Any, *, tenant_id: str, include_tools: bool = True,
) -> AllowedLabels:
    """Build the allowed label set for ``principal`` in ``tenant_id``.

    ``conn`` is a psycopg connection (no ORM, parameterised SQL). ``principal``
    is an :class:`services.api.auth.Principal`; only ``username`` (the subject),
    ``departments`` and ``is_admin`` are read, so an eval harness can pass a
    lightweight stand-in with the same attribute names.
    """
    departments = list(getattr(principal, "departments", ()) or ())
    pairs: list[tuple[str, str]] = list(_kb_labels(departments))
    capped: list[str] = []

    params = _base_params(principal, tenant_id)

    workflow_params = _workflow_params(conn, principal, tenant_id=tenant_id, params=params)

    names: dict[str, str] = {}
    # R-3 ("Ẩn", B 2026-12-09): without runs.trigger no workflow is even suggested.
    workflows = _rows(conn, _workflow_sql(), workflow_params) if _may_trigger(principal) else []
    if len(workflows) > MAX_PER_FAMILY:
        capped.append("workflow")
        workflows = workflows[:MAX_PER_FAMILY]
    for row in workflows:
        wid, name, description = row["id"], row["name"], row["description"]
        title = str(name or wid)
        if description:
            title = f"{title} — {str(description)[:120]}"
        pairs.append((f"workflow:{wid}", title))
        if name:
            names[str(wid)] = str(name)
        # Same RBAC row, read-only twin: "how far has it got" (spec
        # tax-reconciliation-onboarding R-1). Derived HERE so a workflow the caller
        # may not run cannot even be asked about — one rule, not a second query.
        pairs.append((f"status:{wid}", f"Xem tình hình chạy — {name or wid}"))

    skills = _rows(conn, _SKILL_SQL, params)
    if len(skills) > MAX_PER_FAMILY:
        capped.append("skill")
        skills = skills[:MAX_PER_FAMILY]
    for row in skills:
        skill_type = str(row["skill_type"])
        pairs.append((f"skill:{skill_type}", _skill_title(skill_type)))

    if include_tools:
        pairs.extend(_tool_labels())

    # Always available: teaching a worker, the personal brain, and the two
    # end-turn labels (a greeting / an off-topic question are always possible).
    for bare in BARE_LABELS:
        pairs.append((bare, _BARE_TITLES[bare]))

    titles = dict(pairs)
    return AllowedLabels(labels=tuple(titles), titles=titles,
                         capped=tuple(capped), names=names)


def _base_params(principal: Any, tenant_id: str) -> dict[str, Any]:
    return {"tenant": tenant_id, "status": _RUNNABLE_STATUS,
            "shared": list(_SHARED_VISIBILITY),
            "sub": str(getattr(principal, "username", "") or ""), "cap": MAX_PER_FAMILY + 1}


def _may_trigger(principal: Any) -> bool:
    """The ``runs.trigger`` half of the run rule (the ONE RBAC resolver, fail-DENY)."""
    from services.runtime.workers.membership import has_permission

    return has_permission(principal)


def _workflow_params(conn: Any, principal: Any, *, tenant_id: str,
                     params: dict[str, Any]) -> dict[str, Any]:
    """Spec O-3: the worker-assignment half of the run rule, resolved ONCE per query and
    bound into the workflow query (``_workflow_sql``) — one org-unit read, not one per row."""
    from services.runtime.workers.membership import assignment_params

    return {**params, **assignment_params(conn, principal, tenant_id=tenant_id)}


def admits(conn: Any, principal: Any, allowed: AllowedLabels, label: str, *,
           tenant_id: str) -> bool:
    """``label`` is in ``allowed`` — or (#2201) the workflow family hit
    :data:`MAX_PER_FAMILY` and the SAME workflow query, narrowed to that one id, returns
    it. A refusal is given only on certain evidence, never because of the cap."""
    if label in allowed:
        return True
    if not (label.startswith("workflow:") and "workflow" in allowed.capped) or conn is None:
        return False
    if not _may_trigger(principal):
        return False
    params = _workflow_params(conn, principal, tenant_id=tenant_id,
                              params=_base_params(principal, tenant_id))
    return bool(_rows(conn, _workflow_sql(only=True),
                      {**params, "wid": label.split(":", 1)[1]}))


_BARE_TITLES: dict[str, str] = {
    "teach": "Dạy việc cho một nhân viên số",
    "brain": "Tra sổ tay cá nhân của tôi",
    "status": "Xem tình hình các lượt chạy gần đây của tôi",
    "smalltalk": "Chào hỏi / nói chuyện thường",
    "out_of_scope": "Ngoài phạm vi công việc",
}


def _skill_title(type_id: str) -> str:
    """Vietnamese label of a skill type, from the registry (never invented)."""
    try:
        from services.runtime.skill_types import get_skill_type_label

        return get_skill_type_label(type_id)
    except (KeyError, ImportError):
        return type_id


__all__ = ["MAX_PER_FAMILY", "AllowedLabels", "admits", "allowed_labels"]
