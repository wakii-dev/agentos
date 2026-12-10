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

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from .labels import BARE_LABELS, FALLBACK_LABEL

logger = logging.getLogger("agentos.runtime.intent.context")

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

#: Ownership = ``membership_access.owner_predicate`` (``owner_sub``, else the legacy
#: ``created_by`` — ``_workflows_lifecycle_state.owner_of``): teach activation writes
#: ``created_by`` and a ``personal`` row, so without the fallback a person could not route
#: to a workflow they just taught (intent golden over the ingress, 2026-10-20).
_WORKFLOW_SQL_TEMPLATE = """
    SELECT id, name, description
    FROM workflows w
    WHERE tenant_id = %(tenant)s
      AND status = %(status)s
      AND NOT ephemeral
      AND (visibility = ANY(%(shared)s::text[]) OR {owner})
      AND ((%(run_trigger)s AND {assignment}) OR {explicit}){only}
    ORDER BY id
    LIMIT %(cap)s
"""


def _workflow_sql(only: bool = False) -> str:
    """The workflow label query = the R-9 run rule as ONE bounded statement.

    ``(runs.trigger ∧ assignment_predicate) ∨ explicit_member_predicate`` — the set
    twin of ``membership_access.may_trigger`` (spec ``kb-chat-intent-access`` R-3 "Ẩn"
    + R-9): a person who cannot run a workflow is not even OFFERED it; one who holds no
    ``runs.trigger`` but is an explicit runner (owner|user row) of its worker is. The
    predicate texts come from ``workers/membership`` + ``membership_access`` (the ONE
    rule, "one rule, two shapes"); ``run_trigger`` is bound from the ONE RBAC resolver
    (:func:`_may_trigger`). ``NOT ephemeral`` mirrors ``may_trigger``'s ephemeral deny.
    The effect door re-checks (``dispatch.start_run`` → ``may_run`` = ``may_trigger``).
    """
    from services.runtime.workers.membership import assignment_predicate
    from services.runtime.workers.membership_access import (
        explicit_member_predicate, owner_predicate,
    )

    return _WORKFLOW_SQL_TEMPLATE.format(
        owner=owner_predicate("w"), assignment=assignment_predicate("w"),
        explicit=explicit_member_predicate("w"),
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


def _tenant_mcp_views(conn: Any, tenant_id: str, catalog: list[dict]) -> dict[str, Any]:
    """The tenant's MCP tools (``mcp_tool_choice.tenant_mcp_tools`` — the SAME source the
    run step uses, R-12), read under a SAVEPOINT so a fault cannot poison the caller's
    transaction. Any failure ⇒ ``{}`` = no ``mcp:`` label (fail-CLOSED, logged): a
    suggestion we cannot authorise is not offered; the KB fallback keeps the turn alive."""
    from contextlib import nullcontext

    from services.runtime.ai.mcp_tool_choice import tenant_mcp_tools

    try:
        with (conn.transaction() if hasattr(conn, "transaction") else nullcontext()):
            return tenant_mcp_tools(conn, tenant_id, catalog=catalog)
    except Exception as exc:  # noqa: BLE001 — fail-closed for MCP labels only, logged
        logger.warning("intent: tenant MCP tools unreadable for %r, no mcp labels: %s",
                       tenant_id, exc)
        return {}


def _tool_labels(conn: Any, principal: Any, tenant_id: str) -> tuple[tuple[str, str], ...]:
    """``action:<tool>`` for the tools this principal may use, with a human title.

    Built-in (non-``mcp:``) registry tools are listed as before (:mod:`.gate` still
    refuses / escalates them by ``risk_level`` / ``delegation_level``). An ``mcp:`` tool
    is listed only when it is one of THIS tenant's tools (R-12) and the principal may use
    its server (``mcp_access.principal_may_use`` on ``mcp_servers.allowed_roles``, R-11 —
    the same rule ``mcp_tool_choice.check_tool_choice`` applies at the run step).
    """
    from services.runtime.tools.mcp_access import principal_may_use
    from services.runtime.tools.registry import ToolRegistry

    catalog = list(ToolRegistry.get_instance().list_tools())
    views: dict[str, Any] | None = None
    out: list[tuple[str, str]] = []
    for tool in catalog:
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        if name.startswith("mcp:"):   # every MCP name, parsable or not (fail-closed)
            if views is None:
                views = _tenant_mcp_views(conn, tenant_id, catalog)
            view = views.get(name)
            if view is None or not principal_may_use(principal, view.allowed_roles):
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
    # R-3 + R-9: only workflows this person may START are suggested (one statement).
    workflows = _rows(conn, _workflow_sql(), workflow_params)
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
        pairs.extend(_tool_labels(conn, principal, tenant_id))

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
    """The run rule's binds, resolved ONCE per query (one org-unit read, not one per row):
    the roster atoms + owner (``wm_*``, spec O-3 / R-9) and ``run_trigger`` (R-3)."""
    from services.runtime.workers.membership import assignment_params

    return {**params, **assignment_params(conn, principal, tenant_id=tenant_id),
            "run_trigger": _may_trigger(principal)}


def admits(conn: Any, principal: Any, allowed: AllowedLabels, label: str, *,
           tenant_id: str) -> bool:
    """``label`` is in ``allowed`` — or (#2201) the workflow family hit
    :data:`MAX_PER_FAMILY` and the SAME workflow query, narrowed to that one id, returns
    it. A refusal is given only on certain evidence, never because of the cap."""
    if label in allowed:
        return True
    if not (label.startswith("workflow:") and "workflow" in allowed.capped) or conn is None:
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
