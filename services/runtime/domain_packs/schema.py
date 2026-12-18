"""Domain-pack descriptor + validator (spec §Design — DomainPack descriptor).

A pack is a declarative JSON bundle (``infra/domain_packs/<slug>.json``). ``parse``
turns a raw dict into a validated, frozen ``DomainPack``; any structural problem
raises ``DomainPackError`` with a clear message (the registry catches it so one
bad file never crashes boot).

VALIDATION (the security-relevant invariants, checked HERE so a bad pack is
rejected before it ever reaches the DB):

  * ``slug`` is non-empty and matches the domain-store slug grammar.
  * every ``permission_grants`` key MUST exist in ``services.api.permissions``.
  * an ADMIN-FLOOR (admin-class) permission may NEVER be granted via a pack
    (fail-safe — a pack cannot hand itself admin-class powers).
  * every role named in ``permission_grants`` MUST be declared in the pack's own
    ``roles`` list (a pack only grants its OWN roles, never someone else's).
  * the optional ``insights`` block (spec insights-ticket-dashboard §Design 2) names the
    department's "intake" / "conclude" / "reminder" workflows and the steps holding their
    data; every key is checked here, an UNKNOWN key fails loud (a typo never becomes a
    silently empty dashboard). The block also names the ticket-read skill (§Design 9a), the
    "hold" path of the conclusion and the transition skills (§Design 9b); ``jira_status.final_statuses``
    (§Design 10) lists the Jira statuses after which a ticket's status is not read again.

NOTE: this module is import-safe (it imports the permission registry, which is
itself import-safe — no DB). It does NOT validate roles against
``auth.VALID_ROLES`` here: a brand-new pack legitimately names roles that are not
yet in code (the code half is added separately), and the loader drops any such
role from the matrix at apply time so the DB never references an unknown role.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_SLUG_RE = re.compile(r"^[a-z0-9_-]{2,40}$")


class DomainPackError(Exception):
    """A domain-pack descriptor failed validation (bad input)."""


@dataclass(frozen=True)
class IntakeRole:
    """The workflow a ticket first arrives in (``run_spawns.origin='ticket'``) and where its
    title / request type are read (``runs.outputs_json``, step id first).

    ``read_skill`` = the skill that reads the ticket (its calls are found in the ``tool_invocations``
    ledger); ``created_field`` / ``monitor_field`` = the output fields of that skill holding the
    ticket's creation time and its Monitor (spec §Design 9a) — declared together, with the skill."""

    workflow: str
    ticket_step: str
    title_field: str
    type_path: tuple[str, ...] | None = None
    type_field: str | None = None
    read_skill: str | None = None
    created_field: str | None = None
    monitor_field: str | None = None


@dataclass(frozen=True)
class ConcludeRole:
    """The workflow whose success means "the ticket reached its conclusion".

    ``hold_path`` = where a run of it says "I only asked the requester back and kept the ticket's
    status" (step id first, like every path here): a run with a truthy value there did not conclude
    (spec §Design 9c, R-19)."""

    workflow: str
    hold_path: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ReminderRole:
    """The scan workflow that reminds silent tickets: ``items_path`` = the frame of scanned
    tickets, ``write_step`` = the step whose ``report[{index, status}]`` says what was written."""

    workflow: str
    items_path: tuple[str, ...]
    key_field: str
    title_field: str
    write_step: str


@dataclass(frozen=True)
class TransitionsRole:
    """The skills that move a ticket to another status: ``write_skill`` makes the move,
    ``list_skill`` answers the moves open to a ticket (id → target status), spec §Design 9d.

    ``write_tool`` / ``list_tool`` = the MCP tool each skill calls. The ledger row of a call made
    through a workflow step can carry no ``skill_id`` (only ``tool_name``), so the timing finds the
    call by the skill OR, when the row has no skill, by this tool. Both optional: left out, only
    the skill id matches."""

    write_skill: str
    list_skill: str
    write_tool: str | None = None
    list_tool: str | None = None


@dataclass(frozen=True)
class JiraStatusRole:
    """What the background refresh of the Jira status (spec §Design 10, #3387) is told about the
    department's tickets: ``final_statuses`` = the Jira status texts after which a ticket is never
    read again (the last stored status is the answer from then on)."""

    final_statuses: tuple[str, ...] = ()


@dataclass(frozen=True)
class InsightsConfig:
    """The ``insights`` block of a department pack; a role left out is "not configured"."""

    intake: IntakeRole | None = None
    conclude: ConcludeRole | None = None
    reminder: ReminderRole | None = None
    transitions: TransitionsRole | None = None
    jira_status: JiraStatusRole | None = None


@dataclass(frozen=True)
class DomainPack:
    """A validated, immutable domain-pack descriptor."""

    slug: str
    name: str
    vertical: str
    keywords: tuple[str, ...] = ()
    owner_role: str = "platform.admin"
    default_approver_role: str = "platform.admin"
    nist: dict[str, Any] | None = None
    redaction: tuple[dict[str, Any], ...] = ()
    department: dict[str, Any] | None = None
    tenants: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    permission_grants: dict[str, tuple[str, ...]] = field(default_factory=dict)
    insights: InsightsConfig | None = None


def _require_str(raw: dict, key: str, *, required: bool = True,
                 default: str = "") -> str:
    val = raw.get(key, default)
    if val is None:
        val = default
    if not isinstance(val, str):
        raise DomainPackError(f"{key!r} must be a string, got {type(val).__name__}")
    val = val.strip()
    if required and not val:
        raise DomainPackError(f"{key!r} is required and must be non-empty")
    return val


def _str_list(raw: dict, key: str) -> tuple[str, ...]:
    val = raw.get(key) or []
    if not isinstance(val, list):
        raise DomainPackError(f"{key!r} must be a list")
    out: list[str] = []
    for item in val:
        if not isinstance(item, str) or not item.strip():
            raise DomainPackError(f"{key!r} entries must be non-empty strings")
        out.append(item.strip())
    return tuple(out)


# ── the ``insights`` block (spec insights-ticket-dashboard §Design 2) ────────

_INTAKE_KEYS = frozenset({"workflow", "ticket_step", "title_field", "type_path", "type_field",
                         "read_skill", "created_field", "monitor_field"})
_CONCLUDE_KEYS = frozenset({"workflow", "hold_path"})
_REMINDER_KEYS = frozenset({"workflow", "items_path", "key_field", "title_field", "write_step"})
_TRANSITIONS_KEYS = frozenset({"write_skill", "list_skill", "write_tool", "list_tool"})
_JIRA_STATUS_KEYS = frozenset({"final_statuses"})
_INSIGHTS_KEYS = frozenset({"intake", "conclude", "reminder", "transitions", "jira_status"})


def _role_obj(raw: Any, where: str, allowed: frozenset[str]) -> dict:
    if not isinstance(raw, dict):
        raise DomainPackError(f"{where!r} must be an object")
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise DomainPackError(f"{where!r} has unknown key(s) {unknown} "
                              f"(allowed: {sorted(allowed)})")
    return raw


def _role_str(raw: dict, where: str, key: str, *, required: bool = True) -> str | None:
    val = raw.get(key)
    if val is None and not required:
        return None
    if not isinstance(val, str) or not val.strip():
        raise DomainPackError(f"'{where}.{key}' must be a non-empty string")
    return val.strip()


def _role_path(raw: dict, where: str, key: str, *, required: bool = True
               ) -> tuple[str, ...] | None:
    val = raw.get(key)
    if val is None and not required:
        return None
    if (not isinstance(val, list) or not val
            or not all(isinstance(p, str) and p.strip() for p in val)):
        raise DomainPackError(f"'{where}.{key}' must be a non-empty list of non-empty strings")
    return tuple(p.strip() for p in val)


def _parse_insights(raw: Any) -> InsightsConfig | None:
    """The ``insights`` block, or ``None`` when the pack declares none. Unknown keys, wrong
    types and a half-declared request type (``type_path`` without ``type_field``) all raise."""
    if raw is None:
        return None
    block = _role_obj(raw, "insights", _INSIGHTS_KEYS)
    intake = conclude = reminder = transitions = jira_status = None
    if block.get("intake") is not None:
        r = _role_obj(block["intake"], "insights.intake", _INTAKE_KEYS)
        where = "insights.intake"
        type_path = _role_path(r, where, "type_path", required=False)
        type_field = _role_str(r, where, "type_field", required=False)
        if (type_path is None) != (type_field is None):
            raise DomainPackError("'insights.intake.type_path' and 'type_field' are "
                                  "declared together or not at all")
        created_field = _role_str(r, where, "created_field", required=False)
        monitor_field = _role_str(r, where, "monitor_field", required=False)
        read_skill = _role_str(r, where, "read_skill", required=False)
        if (created_field is None) != (monitor_field is None):
            raise DomainPackError("'insights.intake.created_field' and 'monitor_field' are "
                                  "declared together or not at all")
        if created_field is not None and read_skill is None:
            raise DomainPackError("'insights.intake.created_field' needs 'read_skill' "
                                  "(the skill whose output holds it)")
        intake = IntakeRole(workflow=_role_str(r, where, "workflow"),
                            ticket_step=_role_str(r, where, "ticket_step"),
                            title_field=_role_str(r, where, "title_field"),
                            type_path=type_path, type_field=type_field, read_skill=read_skill,
                            created_field=created_field, monitor_field=monitor_field)
    if block.get("conclude") is not None:
        r = _role_obj(block["conclude"], "insights.conclude", _CONCLUDE_KEYS)
        conclude = ConcludeRole(workflow=_role_str(r, "insights.conclude", "workflow"),
                                hold_path=_role_path(r, "insights.conclude", "hold_path",
                                                     required=False))
    if block.get("reminder") is not None:
        where = "insights.reminder"
        r = _role_obj(block["reminder"], where, _REMINDER_KEYS)
        reminder = ReminderRole(workflow=_role_str(r, where, "workflow"),
                                items_path=_role_path(r, where, "items_path"),
                                key_field=_role_str(r, where, "key_field"),
                                title_field=_role_str(r, where, "title_field"),
                                write_step=_role_str(r, where, "write_step"))
    if block.get("transitions") is not None:
        where = "insights.transitions"
        r = _role_obj(block["transitions"], where, _TRANSITIONS_KEYS)
        transitions = TransitionsRole(
            write_skill=_role_str(r, where, "write_skill"),
            list_skill=_role_str(r, where, "list_skill"),
            write_tool=_role_str(r, where, "write_tool", required=False),
            list_tool=_role_str(r, where, "list_tool", required=False))
    if block.get("jira_status") is not None:
        r = _role_obj(block["jira_status"], "insights.jira_status", _JIRA_STATUS_KEYS)
        jira_status = JiraStatusRole(final_statuses=_str_list(r, "final_statuses"))
    return InsightsConfig(intake=intake, conclude=conclude, reminder=reminder,
                          transitions=transitions, jira_status=jira_status)


def parse(raw: Any) -> DomainPack:
    """Validate a raw dict (a parsed pack JSON) into a ``DomainPack``.

    Raises ``DomainPackError`` on any structural / security problem."""
    if not isinstance(raw, dict):
        raise DomainPackError("pack must be a JSON object")

    slug = _require_str(raw, "slug")
    if not _SLUG_RE.fullmatch(slug):
        raise DomainPackError(
            f"invalid slug {slug!r}: must match ^[a-z0-9_-]{{2,40}}$")
    name = _require_str(raw, "name")
    vertical = _require_str(raw, "vertical", required=False, default=slug) or slug
    vertical = vertical.lower()

    keywords = _str_list(raw, "keywords")
    owner_role = _require_str(raw, "owner_role", required=False,
                              default="platform.admin") or "platform.admin"
    default_approver_role = _require_str(
        raw, "default_approver_role", required=False,
        default="platform.admin") or "platform.admin"

    nist = raw.get("nist")
    if nist is not None and not isinstance(nist, dict):
        raise DomainPackError("'nist' must be an object or null")

    redaction_raw = raw.get("redaction") or []
    if not isinstance(redaction_raw, list):
        raise DomainPackError("'redaction' must be a list")
    redaction: list[dict[str, Any]] = []
    for i, policy in enumerate(redaction_raw):
        if not isinstance(policy, dict):
            raise DomainPackError(f"redaction[{i}] must be an object")
        feature = policy.get("feature")
        if not isinstance(feature, str) or not feature.strip():
            raise DomainPackError(
                f"redaction[{i}] must carry a non-empty 'feature'")
        redaction.append(dict(policy))

    department = raw.get("department")
    if department is not None:
        if not isinstance(department, dict):
            raise DomainPackError("'department' must be an object or null")
        # Validate the required string fields up front so a bad type surfaces a
        # clear DomainPackError (not a downstream AttributeError on .strip()).
        _require_str(department, "slug")
        _require_str(department, "name")

    tenants = _str_list(raw, "tenants")
    roles = _str_list(raw, "roles")
    role_set = set(roles)

    grants_raw = raw.get("permission_grants") or {}
    if not isinstance(grants_raw, dict):
        raise DomainPackError("'permission_grants' must be an object")

    # Validate every grant against the permission registry (import-safe, no DB).
    from services.api.permissions import PERMISSIONS, is_admin_floor

    permission_grants: dict[str, tuple[str, ...]] = {}
    for perm_key, grant_roles in grants_raw.items():
        if perm_key not in PERMISSIONS:
            raise DomainPackError(
                f"permission_grants key {perm_key!r} is not a known permission "
                f"(must be one of {sorted(PERMISSIONS)})")
        if is_admin_floor(perm_key):
            raise DomainPackError(
                f"permission_grants key {perm_key!r} is an admin-class permission; "
                "a domain pack may not grant admin-floor permissions (fail-safe)")
        if not isinstance(grant_roles, list):
            raise DomainPackError(
                f"permission_grants[{perm_key!r}] must be a list of roles")
        cleaned: list[str] = []
        for r in grant_roles:
            if not isinstance(r, str) or not r.strip():
                raise DomainPackError(
                    f"permission_grants[{perm_key!r}] entries must be role strings")
            r = r.strip()
            # A pack may only grant its OWN declared roles.
            if r not in role_set:
                raise DomainPackError(
                    f"permission_grants[{perm_key!r}] references role {r!r} that is "
                    f"not in the pack's own 'roles' {sorted(role_set)}")
            if r not in cleaned:
                cleaned.append(r)
        permission_grants[perm_key] = tuple(cleaned)

    return DomainPack(
        slug=slug,
        name=name,
        vertical=vertical,
        keywords=keywords,
        owner_role=owner_role,
        default_approver_role=default_approver_role,
        nist=dict(nist) if nist else None,
        redaction=tuple(redaction),
        department=dict(department) if department else None,
        tenants=tenants,
        roles=roles,
        permission_grants=permission_grants,
        insights=_parse_insights(raw.get("insights")),
    )
