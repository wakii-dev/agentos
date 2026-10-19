"""Skill rows: create / read / scoped list / patch / version capture / tested gate.

Every function takes the ONE ``PgStore`` the app already owns (no store singleton
here — see the package docstring) and only touches tables that already exist in
``migrations/_core_ddl_workforce.py``.

Visibility is enforced in SQL BEFORE any limit, so a page can never leak a row the
caller may not see. Row shaping / scope / field validation live in ``rows.py``;
state transitions after publish live in ``lifecycle.py``.
"""
from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from . import SkillConflict, SkillNotFound, SkillValidationError
from .rows import (
    DEFAULT_LIMIT, MAX_LIMIT, SELECT, VISIBILITIES, can_write, decode_cursor,
    encode_cursor, like_pattern, require_known_type, require_name, require_org_unit,
    require_status, require_visibility, serialize, serialize_version,
    visibility_scope,
)
from .versioning import (
    FIRST_VERSION, bump_semver, definition_hash, gate_signature, infer_bump,
    is_semver, latest_semver, max_bump, parse_semver,
)

logger = logging.getLogger("agentos.runtime.skills.store")

_EDITABLE_FIELDS = ("name", "description", "org_unit_id", "visibility")


# ── Read ─────────────────────────────────────────────────────────────────────

def get_skill(store, tenant_id: str, skill_id: str, *, actor_sub: str,
              is_admin: bool = False) -> dict:
    """One skill the caller may read. Raises ``SkillNotFound`` otherwise."""
    predicate, params = visibility_scope(tenant_id, actor_sub, is_admin=is_admin)
    with store._conn() as c:
        row = store._fetchone(
            c, f"{SELECT} WHERE {predicate} AND s.id = %s", tuple([*params, skill_id]))
    if not row:
        raise SkillNotFound(f"skill {skill_id!r} not found")
    return dict(row)


def get_skill_for_write(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                        is_admin: bool = False) -> dict:
    """Like :func:`get_skill`, plus the write-authority check (owner / admin).

    Raises ``PermissionError`` (route → 403) when the caller may read but not write.
    The read check already turned "exists outside my scope" into a 404, so this 403
    leaks nothing new.
    """
    row = get_skill(store, tenant_id, skill_id, actor_sub=actor_sub, is_admin=is_admin)
    if not can_write(row, actor_sub, is_admin=is_admin):
        raise PermissionError(f"skill {skill_id!r} is owned by someone else")
    return row


def list_skills(store, tenant_id: str, *, actor_sub: str, is_admin: bool = False,
                skill_type: str | None = None, visibility: str | None = None,
                status: str | None = None, q: str | None = None,
                usable_only: bool = False, owner_sub: str | None = None,
                cursor: str | None = None, limit: int = DEFAULT_LIMIT) -> dict:
    """A visibility-scoped page of skills, newest first (contract ``SkillPage``).

    Keyset pagination on ``(created_at, id)`` — stable while rows are inserted,
    unlike OFFSET. ``usable_only=True`` is the WIZARD PICKER source (SDD §1.10
    "picker wizard đọc từ đây"): published skills only, i.e. exactly what another
    workflow may bind to.
    """
    if limit < 1 or limit > MAX_LIMIT:
        raise SkillValidationError(f"limit must be between 1 and {MAX_LIMIT}")
    predicate, params = visibility_scope(tenant_id, actor_sub, is_admin=is_admin)
    clauses = [predicate]
    if skill_type:
        clauses.append("s.skill_type = %s")
        params.append(skill_type)
    if visibility:
        clauses.append("s.visibility = %s")
        params.append(require_visibility(visibility))
    if status:
        clauses.append("s.status = %s")
        params.append(require_status(status))
    if usable_only:
        from .rows import USABLE_STATUSES
        clauses.append("s.status = ANY(%s)")
        params.append(list(USABLE_STATUSES))
    if owner_sub:
        clauses.append("s.owner_sub = %s")
        params.append(owner_sub)
    if q and q.strip():
        clauses.append("(s.name ILIKE %s OR s.description ILIKE %s)")
        pattern = like_pattern(q.strip())
        params.extend([pattern, pattern])
    if cursor:
        created_at, last_id = decode_cursor(cursor)
        clauses.append("(s.created_at, s.id) < (%s::timestamptz, %s)")
        params.extend([created_at, last_id])
    sql = (f"{SELECT} WHERE " + " AND ".join(clauses)
           + " ORDER BY s.created_at DESC, s.id DESC LIMIT %s")
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple([*params, limit + 1]))
    page = [dict(r) for r in rows]
    has_more = len(page) > limit
    page = page[:limit]
    return {
        "items": [serialize(r) for r in page],
        "next_cursor": encode_cursor(page[-1]) if (has_more and page) else None,
        "has_more": has_more,
    }


# ── Write ────────────────────────────────────────────────────────────────────

def create_skill(store, tenant_id: str, *, skill_type: str, name: str, actor_sub: str,
                 description: str = "", org_unit_id: str | None = None,
                 visibility: str = "personal", based_on: str | None = None,
                 forked_from_version: str | None = None) -> dict:
    """Insert a ``draft`` skill owned by ``actor_sub``. Returns the contract shape."""
    clean_name = require_name(name)
    clean_type = require_known_type(store, skill_type)
    clean_visibility = require_visibility(visibility)
    clean_unit = require_org_unit(store, tenant_id, org_unit_id)
    skill_id = f"skl_{uuid4().hex[:12]}"
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO skills (id, tenant_id, skill_type, name, description, "
            "owner_sub, org_unit_id, visibility, status, based_on, "
            "forked_from_version, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'draft',%s,%s,%s,%s)",
            (skill_id, tenant_id, clean_type, clean_name, (description or "").strip(),
             actor_sub, clean_unit, clean_visibility, based_on, forked_from_version,
             now, now),
        )
    store.audit(event_type="skill.created", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "skill_type": clean_type,
                         "visibility": clean_visibility, "based_on": based_on})
    return read_own(store, tenant_id, skill_id)


def read_own(store, tenant_id: str, skill_id: str) -> dict:
    """Re-read a row the caller just wrote (scope already proven). Contract shape."""
    with store._conn() as c:
        row = store._fetchone(c, f"{SELECT} WHERE s.tenant_id=%s AND s.id=%s",
                              (tenant_id, skill_id))
    if not row:
        raise SkillNotFound(f"skill {skill_id!r} not found")
    return serialize(dict(row))


def update_skill(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                 is_admin: bool = False, **fields: Any) -> dict:
    """Patch a skill's METADATA (name / description / org_unit_id / visibility).

    The spec is NOT patchable here: a behaviour change is a new version
    (:func:`create_version`), which is what keeps a pinned run reproducible.
    WIDENING the scope through a PATCH is refused — sharing to a department or
    wider is the publish decision and goes through the approver gate
    (``lifecycle.publish_skill``), never through a metadata edit.
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    if row["status"] == "archived":
        raise SkillConflict("an archived skill must be unarchived before editing")
    sets: list[str] = []
    params: list[Any] = []
    if fields.get("name") is not None:
        sets.append("name=%s")
        params.append(require_name(fields["name"]))
    if fields.get("description") is not None:
        sets.append("description=%s")
        params.append(str(fields["description"]).strip())
    if "org_unit_id" in fields:
        sets.append("org_unit_id=%s")
        params.append(require_org_unit(store, tenant_id, fields["org_unit_id"]))
    if fields.get("visibility") is not None:
        target = require_visibility(fields["visibility"])
        current = row["visibility"]
        if VISIBILITIES.index(target) > VISIBILITIES.index(current):
            raise SkillConflict(
                "widening the sharing scope is a publish decision — use "
                "POST /skills/{skill_id}/publish with the target visibility")
        sets.append("visibility=%s")
        params.append(target)
    if not sets:
        raise SkillValidationError("nothing to update")
    sets.append("updated_at=%s")
    params.extend([store._now(), skill_id, tenant_id])
    with store._conn() as c:
        store._exec(c, f"UPDATE skills SET {', '.join(sets)} "
                       "WHERE id=%s AND tenant_id=%s", tuple(params))
    store.audit(event_type="skill.updated", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id,
                         "fields": sorted(k for k in fields if k in _EDITABLE_FIELDS)})
    return read_own(store, tenant_id, skill_id)


def delete_draft(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                 is_admin: bool = False) -> dict:
    """Hard-delete a never-published draft (SDD §1.4 "draft personal: hard delete").

    Anything that has ever been published is refused: its versions are evidence a
    run may be pinned to. Those go deprecate → archive (soft), never away.
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    if row["status"] not in ("draft", "tested"):
        raise SkillConflict(
            f"skill is {row['status']} — deprecate then archive it instead of deleting")
    if row.get("current_version_id"):
        raise SkillConflict(
            "skill has a published version — deprecate then archive it instead")
    with store._conn() as c:
        store._exec(c, "DELETE FROM skill_versions WHERE skill_id=%s AND tenant_id=%s",
                    (skill_id, tenant_id))
        store._exec(c, "DELETE FROM skills WHERE id=%s AND tenant_id=%s",
                    (skill_id, tenant_id))
    store.audit(event_type="skill.deleted", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "status_before": row["status"]})
    return {"skill_id": skill_id, "deleted": True}


# ── Versions ─────────────────────────────────────────────────────────────────

def list_versions(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                  is_admin: bool = False) -> list[dict]:
    """Every captured version of a readable skill, newest first.

    Ordered by SEMVER, not by ``published_at``: ``1.10.0`` is newer than ``1.9.0``
    whatever order the rows were written in, and a consumer that trusts "first item
    = newest" must not be handed the wrong one.
    """
    get_skill(store, tenant_id, skill_id, actor_sub=actor_sub, is_admin=is_admin)
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM skill_versions WHERE skill_id=%s AND tenant_id=%s",
            (skill_id, tenant_id))
    ordered = sorted(
        (dict(r) for r in rows),
        key=lambda r: (parse_semver(r["version"]) if is_semver(r["version"]) else (0, 0, 0),
                       str(r.get("published_at") or "")),
        reverse=True,
    )
    return [serialize_version(r) for r in ordered]


def get_version_row(store, tenant_id: str, skill_id: str, version: str) -> dict:
    """The raw ``skill_versions`` row for ``version``, else ``SkillNotFound``."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM skill_versions WHERE skill_id=%s AND tenant_id=%s "
               "AND version=%s", (skill_id, tenant_id, version))
    if not row:
        raise SkillNotFound(f"version {version!r} of skill {skill_id!r} not found")
    return dict(row)


def latest_version_row(store, tenant_id: str, skill_id: str) -> dict | None:
    """The newest captured version by SEMVER order (not insertion order)."""
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM skill_versions WHERE skill_id=%s AND tenant_id=%s",
            (skill_id, tenant_id))
    parsed = [dict(r) for r in rows]
    newest = latest_semver([r["version"] for r in parsed])
    if newest is None:
        return None
    return next(r for r in parsed if r["version"] == newest)


def create_version(store, tenant_id: str, skill_id: str, *, spec: dict, actor_sub: str,
                   changelog: str = "", bump: str | None = None,
                   is_admin: bool = False) -> dict:
    """Capture ``spec`` as the next immutable version of the skill.

    * Validated by the ONE canonical validator
      (``services.runtime.specs.validator.validate_skill_spec``) — no second
      validator, no "trust the client".
    * Idempotent by content: re-capturing a spec whose ``definition_hash`` already
      exists returns THAT version instead of minting a duplicate.
    * The semver floor comes from the diff against the newest version
      (``versioning.infer_bump``); an explicit ``bump`` may RAISE it, never lower it
      (SDD §1.5: the owner confirms the bump at publish).
    * The skill returns to ``draft``: a new definition has not been trialled, so the
      publish gate closes again (SDD §1.4 "gate hết hạn / sửa ⇒ draft").
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    if row["status"] == "archived":
        raise SkillConflict("an archived skill must be unarchived before editing")
    if not isinstance(spec, dict):
        raise SkillValidationError("spec must be an object")
    if bump is not None and bump not in ("patch", "minor", "major"):
        raise SkillValidationError(f"invalid bump {bump!r}")
    from ..specs.validator import validate_skill_spec
    result = validate_skill_spec(spec)
    if not result.ok:
        raise SkillValidationError("skill spec is invalid", [
            {"code": e.code, "path": e.path, "message": e.message} for e in result.errors
        ])

    new_hash = definition_hash(spec)
    with store._conn() as c:
        existing = store._fetchone(
            c, "SELECT * FROM skill_versions WHERE skill_id=%s AND tenant_id=%s "
               "AND definition_hash=%s", (skill_id, tenant_id, new_hash))
    if existing:
        return serialize_version(existing)

    previous = latest_version_row(store, tenant_id, skill_id)
    if previous is None:
        version = FIRST_VERSION
    else:
        floor = infer_bump(previous.get("spec_json") or {}, spec)
        version = bump_semver(previous["version"], max_bump(floor, bump or floor))
    version_id = f"skv_{uuid4().hex[:12]}"
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO skill_versions (id, skill_id, tenant_id, version, spec_json, "
            "definition_hash, changelog, published_by, published_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (version_id, skill_id, tenant_id, version, store._json(spec), new_hash,
             (changelog or "").strip(), actor_sub, now),
        )
        store._exec(c, "UPDATE skills SET status='draft', updated_at=%s "
                       "WHERE id=%s AND tenant_id=%s", (now, skill_id, tenant_id))
    store.audit(event_type="skill.version_captured", actor=actor_sub,
                tenant_id=tenant_id,
                payload={"skill_id": skill_id, "version": version,
                         "version_id": version_id, "definition_hash": new_hash})
    return serialize_version(get_version_row(store, tenant_id, skill_id, version))


def mark_tested(store, tenant_id: str, skill_id: str, *, version: str, signature: str,
                actor_sub: str, is_admin: bool = False) -> dict:
    """Record a PASSED trial for ``version`` and open the publish gate.

    The signature is VERIFIED, not stored on trust: it must equal
    ``versioning.gate_signature(spec_json)`` of that exact version — the hash of the
    op-chain the trial actually ran. A mismatch is a 409, so a green verdict from a
    different (older / edited) chain can never unlock publish.
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    if not is_semver(version):
        raise SkillValidationError(f"invalid version {version!r}")
    version_row = get_version_row(store, tenant_id, skill_id, version)
    if row["status"] == "published" and row.get("current_version_id") == version_row["id"]:
        raise SkillConflict(
            f"version {version} is already published — capture a new version to edit it")
    expected = gate_signature(version_row.get("spec_json") or {})
    if expected is None:
        raise SkillConflict(
            f"version {version} has no runnable operations — there is nothing to trial")
    if (signature or "").strip() != expected:
        raise SkillConflict(
            "gate signature does not match this version's operation chain — "
            "re-run the trial on the current version")
    now = store._now()
    with store._conn() as c:
        store._exec(c, "UPDATE skill_versions SET gate_signature=%s WHERE id=%s",
                    (expected, version_row["id"]))
        store._exec(c, "UPDATE skills SET status='tested', updated_at=%s "
                       "WHERE id=%s AND tenant_id=%s", (now, skill_id, tenant_id))
    store.audit(event_type="skill.tested", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "version": version,
                         "version_id": version_row["id"]})
    return {"skill_id": skill_id, "version": version, "status": "tested",
            "gate_signature": expected}


__all__ = [
    "create_skill",
    "create_version",
    "delete_draft",
    "get_skill",
    "get_skill_for_write",
    "get_version_row",
    "latest_version_row",
    "list_skills",
    "list_versions",
    "mark_tested",
    "read_own",
    "update_skill",
]
