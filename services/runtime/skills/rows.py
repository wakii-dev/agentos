"""Row shaping, visibility scope and field validation for the skill surface.

Split out of ``store.py`` to keep both files inside the §6.2 size budget; this
module is pure (one small FK existence read excepted) and has no lifecycle logic.
"""
from __future__ import annotations

import base64
from typing import Any

from . import SkillValidationError

VISIBILITIES = ("personal", "department", "tenant", "ho")
STATUSES = ("draft", "tested", "published", "deprecated", "archived")

#: Statuses a picker / catalog may offer. ``tested`` is deliberately excluded: a
#: skill nobody published is not something another person's workflow may bind to.
USABLE_STATUSES = ("published",)

MAX_LIMIT = 200
DEFAULT_LIMIT = 50
MAX_NAME = 200

#: Shared projection. ``current_version`` resolves the semver of the row pointed at
#: by ``current_version_id``; ``org_unit_*`` feed the contract's ``OrgUnitRef``.
SELECT = """
SELECT s.id, s.tenant_id, s.skill_type, s.name, s.description, s.owner_sub,
       s.org_unit_id, s.visibility, s.status, s.current_version_id,
       s.replaced_by, s.based_on, s.forked_from_version,
       s.created_at, s.updated_at,
       cv.version AS current_version,
       ou.id AS org_unit_ref_id, ou.slug AS org_unit_slug, ou.name AS org_unit_name
  FROM skills s
  LEFT JOIN skill_versions cv ON cv.id = s.current_version_id
  LEFT JOIN org_units ou ON ou.id = s.org_unit_id
"""


# ── Visibility scope ─────────────────────────────────────────────────────────

def visibility_scope(tenant_id: str, actor_sub: str, *, is_admin: bool = False
                     ) -> tuple[str, list[Any]]:
    """``(sql_predicate, params)`` selecting the skills ``actor_sub`` may READ.

    Always tenant-hard-scoped: another tenant's skill is invisible (a 404, never a
    403 that would confirm it exists). Within the tenant:

    * every skill the caller owns, at any visibility;
    * ``tenant`` / ``ho`` skills — shared chain-wide;
    * ``department`` skills of a unit the caller HEADS (``org_units.head_sub``).

    FAIL-CLOSED on the department case: there is no user→org-unit membership table
    yet (T-1/T-23 own it), so "heads the unit" is the only membership fact the
    schema can prove today. The consequence is under-sharing — visible and fixable
    — rather than showing a department skill to the whole chain, which would be a
    silent leak. Widening is one predicate once the membership map lands (IR-S6).

    A platform admin sees the whole tenant (the carried admin posture), never
    another tenant.
    """
    if is_admin:
        return "s.tenant_id = %s", [tenant_id]
    return (
        "s.tenant_id = %s AND ("
        "s.owner_sub = %s"
        " OR s.visibility IN ('tenant','ho')"
        " OR (s.visibility = 'department' AND s.org_unit_id IN ("
        "SELECT id FROM org_units WHERE tenant_id = %s AND head_sub = %s))"
        ")",
        [tenant_id, actor_sub, tenant_id, actor_sub],
    )


def can_write(row: dict, actor_sub: str, *, is_admin: bool = False) -> bool:
    """Whether ``actor_sub`` may MUTATE this skill: its owner, or a platform admin.

    Ownership is the PRIMARY control on every skill surface (the role gate is the
    coarse secondary one) — the same posture the carried recording surface uses.
    """
    return bool(is_admin or (row.get("owner_sub") and row["owner_sub"] == actor_sub))


# ── Serialisation (contract: contracts/openapi/agentos-core.yaml) ────────────

def iso(value: Any) -> Any:
    """``datetime`` → ISO-8601 string; anything else unchanged."""
    return value.isoformat() if hasattr(value, "isoformat") else value


def serialize(row: Any) -> dict:
    """A joined ``skills`` row → the contract's ``Skill`` object.

    ``usage`` / ``open_issues`` are intentionally ABSENT (both optional in the
    contract): usage aggregation belongs to the catalog task (T-30) and the open
    issue count to T-29. A hardcoded zero here would read as a computed fact.
    """
    data = dict(row)
    org_unit = None
    if data.get("org_unit_ref_id"):
        org_unit = {
            "id": data["org_unit_ref_id"],
            "slug": data.get("org_unit_slug") or "",
            "name": data.get("org_unit_name") or "",
        }
    return {
        "skill_id": data["id"],
        "skill_type": data["skill_type"],
        "name": data["name"],
        "description": data.get("description") or "",
        "owner_sub": data.get("owner_sub") or "",
        "org_unit": org_unit,
        "visibility": data["visibility"],
        "status": data["status"],
        "current_version": data.get("current_version"),
        "current_version_id": data.get("current_version_id"),
        "replaced_by": data.get("replaced_by"),
        "based_on": data.get("based_on"),
        "forked_from_version": data.get("forked_from_version"),
        "created_at": iso(data.get("created_at")),
        "updated_at": iso(data.get("updated_at")),
    }


def serialize_version(row: Any) -> dict:
    """A ``skill_versions`` row → the contract's ``SkillVersion`` object."""
    data = dict(row)
    return {
        "version_id": data["id"],
        "skill_id": data["skill_id"],
        "version": data["version"],
        "definition_hash": data["definition_hash"],
        "gate_signature": data.get("gate_signature"),
        "changelog": data.get("changelog") or "",
        "published_by": data.get("published_by") or "",
        "published_at": iso(data.get("published_at")),
    }


# ── Cursor (keyset) ──────────────────────────────────────────────────────────

def encode_cursor(row: dict) -> str:
    """Opaque cursor for the last row of a page — ``(created_at, id)`` keyset."""
    raw = f"{iso(row['created_at'])}|{row['id']}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Inverse of :func:`encode_cursor`. Any malformed value is one 422."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        created_at, skill_id = raw.rsplit("|", 1)
    except Exception as exc:  # noqa: BLE001 — every malformed cursor is the same 422
        raise SkillValidationError(f"invalid cursor: {exc}") from exc
    return created_at, skill_id


def like_pattern(term: str) -> str:
    """``term`` → a safe ``ILIKE`` pattern: wildcards typed by a user stay literal."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# ── Field validation ─────────────────────────────────────────────────────────

def require_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise SkillValidationError("name must not be empty")
    if len(cleaned) > MAX_NAME:
        raise SkillValidationError(f"name must be at most {MAX_NAME} characters")
    return cleaned


def require_visibility(visibility: str) -> str:
    if visibility not in VISIBILITIES:
        raise SkillValidationError(
            f"invalid visibility {visibility!r}: expected one of {VISIBILITIES}")
    return visibility


def require_status(status: str) -> str:
    if status not in STATUSES:
        raise SkillValidationError(
            f"invalid status {status!r}: expected one of {STATUSES}")
    return status


def require_known_type(store, skill_type: str) -> str:
    """``skill_type`` must exist in the PERSISTED registry (``skill_types``).

    Validated against data, not a static enum, so a newly approved type works with
    no code change (contract: "validated against the persisted skill-type registry,
    not a static enum"). The FK would raise anyway — this turns a 500 into a 422
    that names the field.
    """
    cleaned = (skill_type or "").strip()
    if not cleaned:
        raise SkillValidationError("skill_type must not be empty")
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT type_id FROM skill_types WHERE type_id=%s", (cleaned,))
    if not row:
        raise SkillValidationError(f"unknown skill_type {cleaned!r}")
    return cleaned


def require_org_unit(store, tenant_id: str, org_unit_id: str | None) -> str | None:
    """``org_unit_id`` must be a unit of the caller's own tenant (or ``None``)."""
    if org_unit_id is None:
        return None
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT id FROM org_units WHERE id=%s AND tenant_id=%s",
            (org_unit_id, tenant_id))
    if not row:
        raise SkillValidationError(f"unknown org_unit_id {org_unit_id!r}")
    return org_unit_id


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "MAX_NAME",
    "SELECT",
    "STATUSES",
    "USABLE_STATUSES",
    "VISIBILITIES",
    "can_write",
    "decode_cursor",
    "encode_cursor",
    "iso",
    "like_pattern",
    "require_known_type",
    "require_name",
    "require_org_unit",
    "require_status",
    "require_visibility",
    "serialize",
    "serialize_version",
    "visibility_scope",
]
