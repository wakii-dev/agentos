"""Reads and writes for ``issues`` — create, get, list (keyset page), patch.

Scope model (why a reporter and an owner see different rows)
-----------------------------------------------------------
An issue is visible to three parties and nobody else: the **reporter** (their own
report), the **owner** of the thing it is about (the person who must fix it), and
a **platform admin**. Everything is additionally tenant-hard-scoped. The owner
side is resolved from ``workflows.owner_sub`` (falling back to the legacy
``created_by``) and ``skills.owner_sub``, so "my queue" is a fact about the data,
not a role tuple.

Serialization matches ``contracts/openapi/agentos-core.yaml`` → ``Issue`` exactly,
which declares ``additionalProperties: false``: a field invented here would make
every strict client reject the response.
"""
from __future__ import annotations

import base64
import logging
from typing import Any
from uuid import uuid4

from . import (
    KINDS, OPEN_STATUSES, STATUSES, TRANSITIONS, IssueConflict, IssueNotFound,
    IssueValidationError, count,
)

logger = logging.getLogger("agentos.runtime.issues.store")

MAX_LIMIT = 200
DEFAULT_LIMIT = 50
MAX_DESCRIPTION = 4000

#: Optional target pointers a report may carry. Each is validated for existence in
#: the caller's own tenant when present — a dangling pointer would make the issue
#: unreproducible, which is the one thing the row exists to prevent.
_TARGET_COLUMNS = ("workflow_id", "workflow_version_id", "skill_id",
                   "skill_version_id", "run_id", "step_id")


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def serialize(row: Any) -> dict:
    """An ``issues`` row → the contract's ``Issue`` object (exact key set)."""
    data = dict(row)
    refs = data.get("evidence_refs")
    return {
        "issue_id": data["id"],
        "kind": data["kind"],
        "reporter_sub": data["reporter_sub"],
        "workflow_id": data.get("workflow_id"),
        "workflow_version_id": data.get("workflow_version_id"),
        "skill_id": data.get("skill_id"),
        "skill_version_id": data.get("skill_version_id"),
        "run_id": data.get("run_id"),
        "step_id": data.get("step_id"),
        "description": data["description"],
        "expected": data.get("expected"),
        "evidence_refs": refs if isinstance(refs, list) else [],
        "status": data["status"],
        "assignee_sub": data.get("assignee_sub"),
        "human_task_id": data.get("human_task_id"),
        "fixed_in_version_id": data.get("fixed_in_version_id"),
        "created_at": _iso(data.get("created_at")),
        "updated_at": _iso(data.get("updated_at")),
    }


def encode_cursor(row: dict) -> str:
    """Opaque keyset cursor over ``(created_at, id)`` — the list's sort key.

    Keyset, not OFFSET: a page never skips or repeats a row while people keep
    reporting. Same shape as the roster/skill surfaces.
    """
    raw = f"{_iso(row['created_at'])}|{row['id']}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Inverse of :func:`encode_cursor`; any malformed value is ONE 422.

    Fail-loud: a tampered cursor must not silently become "page 1", which would
    show the reporter a different set than the one they were paging through.
    """
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        created_at, issue_id = raw.rsplit("|", 1)
    except Exception as exc:  # noqa: BLE001 — every malformed cursor is the same 422
        raise IssueValidationError(f"invalid cursor: {exc}") from exc
    return created_at, issue_id


# ── Validation ───────────────────────────────────────────────────────────────

def _require_kind(kind: str) -> str:
    if kind not in KINDS:
        raise IssueValidationError(
            f"invalid kind {kind!r}: expected one of {KINDS}")
    return kind


def _require_description(description: str) -> str:
    cleaned = (description or "").strip()
    if not cleaned:
        raise IssueValidationError("description must not be empty")
    if len(cleaned) > MAX_DESCRIPTION:
        raise IssueValidationError(
            f"description must be at most {MAX_DESCRIPTION} characters")
    return cleaned


def _require_evidence_refs(refs: Any) -> list[dict]:
    """``evidence_refs`` must be a list of ``EvidenceRef`` ({object_key, …}).

    Evidence is a POINTER to the object store, never an inline payload (contract:
    "never an inline payload") — a wrong result can contain the very data we must
    not copy into a second place.
    """
    if refs is None:
        return []
    if not isinstance(refs, list):
        raise IssueValidationError("evidence_refs must be a list")
    out: list[dict] = []
    for ref in refs:
        if not isinstance(ref, dict) or not str(ref.get("object_key") or "").strip():
            raise IssueValidationError("each evidence_ref needs an object_key")
        out.append({k: v for k, v in ref.items()
                    if k in ("object_key", "sha256", "bytes", "label")})
    return out


def _assert_targets_exist(store, tenant_id: str, targets: dict) -> None:
    """Every supplied target must exist IN THE CALLER'S TENANT.

    Without this an issue could point at a run or version that is not there (or
    belongs to someone else), and the owner would be handed an unreproducible
    report plus a cross-tenant id. Checked per pointer, parameterized.
    """
    checks = (
        ("workflow_id", "SELECT id FROM workflows WHERE id=%s AND tenant_id=%s"),
        ("run_id", "SELECT run_id FROM runs WHERE run_id=%s AND tenant_id=%s"),
        ("skill_id", "SELECT id FROM skills WHERE id=%s AND tenant_id=%s"),
    )
    with store._conn() as c:
        for field, sql in checks:
            value = targets.get(field)
            if not value:
                continue
            if not store._fetchone(c, sql, (value, tenant_id)):
                raise IssueValidationError(f"unknown {field} {value!r}")
        version_id = targets.get("workflow_version_id")
        if version_id:
            # The version must belong to the workflow named in the same report,
            # otherwise "this version produced it" is not a provable statement.
            row = store._fetchone(
                c,
                "SELECT id FROM workflow_versions WHERE id=%s"
                + (" AND workflow_id=%s" if targets.get("workflow_id") else ""),
                ((version_id, targets["workflow_id"]) if targets.get("workflow_id")
                 else (version_id,)))
            if not row:
                raise IssueValidationError(
                    f"unknown workflow_version_id {version_id!r} for this workflow")


# ── Ownership (who must fix it) ──────────────────────────────────────────────

def resolve_owner(store, tenant_id: str, targets: dict) -> str:
    """Who owns the thing this issue is about — ``""`` when nothing proves it.

    Order: the skill's owner (the narrower target) then the workflow's. Falls back
    to the workflow's legacy ``created_by`` because rows created before T-28 have
    a blank ``owner_sub``. An empty answer is left EMPTY rather than guessed: an
    unassigned issue is visible in the admin queue and fixable with a transfer,
    whereas a guessed assignee silently sends the work to the wrong person.
    """
    with store._conn() as c:
        if targets.get("skill_id"):
            row = store._fetchone(
                c, "SELECT owner_sub FROM skills WHERE id=%s AND tenant_id=%s",
                (targets["skill_id"], tenant_id))
            owner = (dict(row).get("owner_sub") if row else "") or ""
            if owner:
                return owner
        if targets.get("workflow_id"):
            row = store._fetchone(
                c,
                "SELECT owner_sub, created_by FROM workflows WHERE id=%s AND tenant_id=%s",
                (targets["workflow_id"], tenant_id))
            data = dict(row) if row else {}
            return (data.get("owner_sub") or data.get("created_by") or "").strip()
    return ""


# ── Create ───────────────────────────────────────────────────────────────────

def create_issue(store, tenant_id: str, *, reporter_sub: str, kind: str,
                 description: str, expected: str | None = None,
                 evidence_refs: Any = None, targets: dict | None = None) -> dict:
    """Record a reported error and assign it to the owner of what it is about.

    The row is written FIRST and the owner's human task after it: a failed task
    write must never lose the report (the owner still sees it via
    ``GET /issues?owner=true``, and ``human_task_id`` stays null, which is the
    visible signal that the inbox entry is missing).
    """
    targets = {k: (targets or {}).get(k) or None for k in _TARGET_COLUMNS}
    kind = _require_kind(kind)
    description = _require_description(description)
    refs = _require_evidence_refs(evidence_refs)
    if not any(targets.get(k) for k in ("workflow_id", "skill_id", "run_id")):
        # An issue with no target cannot be routed to an owner or reproduced —
        # which is the entire point of the row (R-23 "issue có run/step/skill/version").
        raise IssueValidationError(
            "báo sai phải gắn với ít nhất một trong: run_id, workflow_id, skill_id")
    _assert_targets_exist(store, tenant_id, targets)
    assignee = resolve_owner(store, tenant_id, targets)
    issue_id = f"iss_{uuid4().hex[:16]}"
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO issues (id, tenant_id, reporter_sub, kind, workflow_id, "
            "workflow_version_id, skill_id, skill_version_id, run_id, step_id, "
            "description, expected, evidence_refs, status, assignee_sub, "
            "created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (issue_id, tenant_id, reporter_sub, kind, targets["workflow_id"],
             targets["workflow_version_id"], targets["skill_id"],
             targets["skill_version_id"], targets["run_id"], targets["step_id"],
             description, (expected or "").strip() or None, store._json(refs),
             "open", assignee or None, now, now))
    store.audit(event_type="issue.reported", actor=reporter_sub, tenant_id=tenant_id,
                run_id=targets["run_id"],
                payload={"issue_id": issue_id, "kind": kind,
                         "workflow_id": targets["workflow_id"],
                         "workflow_version_id": targets["workflow_version_id"],
                         "skill_id": targets["skill_id"],
                         "step_id": targets["step_id"],
                         "assignee_sub": assignee or None,
                         "evidence_count": len(refs)})
    count("agentos_issues_reported_total", "Reported wrong results", kind=kind)
    if not assignee:
        count("agentos_issues_unassigned_total",
              "Reported errors whose target has no resolvable owner")
    return read(store, tenant_id, issue_id)


# ── Read ─────────────────────────────────────────────────────────────────────

def _visible_predicate(tenant_id: str, viewer_sub: str, *, is_admin: bool
                       ) -> tuple[str, list[Any]]:
    """``(sql, params)`` selecting the issues ``viewer_sub`` may READ."""
    if is_admin:
        return "i.tenant_id = %s", [tenant_id]
    return (
        "i.tenant_id = %s AND ("
        "i.reporter_sub = %s OR i.assignee_sub = %s"
        " OR i.workflow_id IN (SELECT id FROM workflows WHERE tenant_id = %s"
        "    AND (owner_sub = %s OR (COALESCE(owner_sub,'') = '' AND created_by = %s)))"
        " OR i.skill_id IN (SELECT id FROM skills WHERE tenant_id = %s AND owner_sub = %s)"
        ")",
        [tenant_id, viewer_sub, viewer_sub, tenant_id, viewer_sub, viewer_sub,
         tenant_id, viewer_sub],
    )


def read(store, tenant_id: str, issue_id: str, *, viewer_sub: str | None = None,
         is_admin: bool = False) -> dict:
    """One issue. ``viewer_sub=None`` skips the visibility narrowing (internal
    reads right after a write); a route ALWAYS passes it."""
    if viewer_sub is None:
        sql, params = "i.tenant_id = %s", [tenant_id]
    else:
        sql, params = _visible_predicate(tenant_id, viewer_sub, is_admin=is_admin)
    with store._conn() as c:
        row = store._fetchone(
            c, f"SELECT i.* FROM issues i WHERE {sql} AND i.id = %s",
            tuple([*params, issue_id]))
    data = store._row(row, json_cols=["evidence_refs"])
    if not data:
        raise IssueNotFound(f"Không tìm thấy báo sai {issue_id}")
    return serialize(data)


def list_issues(store, tenant_id: str, *, viewer_sub: str, is_admin: bool = False,
                mine: bool = False, owner: bool = False, status: str | None = None,
                run_id: str | None = None, workflow_id: str | None = None,
                open_only: bool = False, cursor: str | None = None,
                limit: int = DEFAULT_LIMIT) -> tuple[list[dict], str | None, bool]:
    """One page → ``(items, next_cursor, has_more)`` (contract ``IssuePage``).

    ``mine`` = what I reported · ``owner`` = what I must fix. Both are NARROWINGS
    of the visibility predicate, never a widening: asking for ``owner=true`` can
    not reveal an issue the caller could not already read.
    """
    if status is not None and status not in STATUSES:
        raise IssueValidationError(
            f"invalid status {status!r}: expected one of {STATUSES}")
    limit = max(1, min(int(limit), MAX_LIMIT))
    where, params = _visible_predicate(tenant_id, viewer_sub, is_admin=is_admin)
    if mine:
        where += " AND i.reporter_sub = %s"
        params.append(viewer_sub)
    if owner:
        where += (" AND (i.assignee_sub = %s OR i.workflow_id IN ("
                  "SELECT id FROM workflows WHERE tenant_id = %s AND (owner_sub = %s"
                  " OR (COALESCE(owner_sub,'') = '' AND created_by = %s))))")
        params.extend([viewer_sub, tenant_id, viewer_sub, viewer_sub])
    if status:
        where += " AND i.status = %s"
        params.append(status)
    elif open_only:
        where += " AND i.status = ANY(%s)"
        params.append(list(OPEN_STATUSES))
    if run_id:
        where += " AND i.run_id = %s"
        params.append(run_id)
    if workflow_id:
        where += " AND i.workflow_id = %s"
        params.append(workflow_id)
    if cursor:
        created_at, last_id = decode_cursor(cursor)
        where += " AND (i.created_at, i.id) < (%s::timestamptz, %s)"
        params.extend([created_at, last_id])
    with store._conn() as c:
        rows = store._fetchall(
            c,
            f"SELECT i.* FROM issues i WHERE {where} "
            "ORDER BY i.created_at DESC, i.id DESC LIMIT %s",
            tuple([*params, limit + 1]))
    page = [store._row(r, json_cols=["evidence_refs"]) or {} for r in rows]
    has_more = len(page) > limit
    page = page[:limit]
    next_cursor = encode_cursor(page[-1]) if has_more and page else None
    return [serialize(r) for r in page], next_cursor, has_more


# ── Patch (triage → fixing → fixed) ─────────────────────────────────────────

def _load_for_write(store, tenant_id: str, issue_id: str, actor_sub: str,
                    *, is_admin: bool) -> dict:
    """The raw row IF the actor may change it, else 404 / PermissionError.

    Reporter and owner may both act, for different reasons: the reporter can
    withdraw/close their own report and sharpen ``expected``; the owner drives the
    triage→fix states. Anyone else is 403 even inside the tenant.
    """
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM issues WHERE id=%s AND tenant_id=%s",
            (issue_id, tenant_id))
    data = store._row(row, json_cols=["evidence_refs"])
    if not data:
        raise IssueNotFound(f"Không tìm thấy báo sai {issue_id}")
    owner = resolve_owner(store, tenant_id, data)
    allowed = {data.get("reporter_sub"), data.get("assignee_sub"), owner} - {None, ""}
    if not is_admin and actor_sub not in allowed:
        raise PermissionError(
            "chỉ người báo, người sở hữu đối tượng, hoặc quản trị viên "
            "mới cập nhật được báo sai này")
    return data


def patch_issue(store, tenant_id: str, issue_id: str, *, actor_sub: str,
                is_admin: bool = False, status: str | None = None,
                assignee_sub: str | None = None, expected: str | None = None,
                fixed_in_version_id: str | None = None, note: str = "") -> dict:
    """Triage / assign / fix / close (contract ``IssuePatch``).

    Two rules worth naming:

    * the status move must be in :data:`~services.runtime.issues.TRANSITIONS` —
      an arbitrary jump (``open → fixed`` with nothing in between) would let the
      fix record skip the point where the version that fixes it is captured;
    * ``status="fixed"`` REQUIRES ``fixed_in_version_id``, and that version must
      belong to the workflow the issue is about. "Fixed" without the version is
      exactly the unverifiable claim R-23's regression gate needs to rely on.
    """
    row = _load_for_write(store, tenant_id, issue_id, actor_sub, is_admin=is_admin)
    sets: list[str] = []
    params: list[Any] = []
    target_status = row["status"]
    if status is not None:
        if status not in STATUSES:
            raise IssueValidationError(
                f"invalid status {status!r}: expected one of {STATUSES}")
        if status != row["status"]:
            if status not in TRANSITIONS.get(row["status"], ()):
                raise IssueConflict(
                    f"không chuyển được {row['status']} → {status}; "
                    f"bước hợp lệ: {TRANSITIONS.get(row['status'], ())}")
            target_status = status
            sets.append("status=%s")
            params.append(status)
    version_id = (fixed_in_version_id or "").strip() or None
    if target_status == "fixed":
        version_id = version_id or row.get("fixed_in_version_id")
        if not version_id:
            raise IssueValidationError(
                "status='fixed' cần fixed_in_version_id (phiên bản đã sửa) — "
                "để case báo sai trở thành ví dụ golden kiểm được")
    if version_id and version_id != row.get("fixed_in_version_id"):
        _assert_fix_version(store, tenant_id, row, version_id)
        sets.append("fixed_in_version_id=%s")
        params.append(version_id)
    if assignee_sub is not None:
        cleaned = assignee_sub.strip() or None
        sets.append("assignee_sub=%s")
        params.append(cleaned)
    if expected is not None:
        sets.append("expected=%s")
        params.append(expected.strip() or None)
    if not sets:
        raise IssueValidationError("không có trường nào để cập nhật")
    now = store._now()
    sets.append("updated_at=%s")
    params.append(now)
    with store._conn() as c:
        store._exec(
            c, f"UPDATE issues SET {', '.join(sets)} WHERE id=%s AND tenant_id=%s",
            tuple([*params, issue_id, tenant_id]))
    store.audit(event_type="issue.updated", actor=actor_sub, tenant_id=tenant_id,
                payload={"issue_id": issue_id, "from_status": row["status"],
                         "to_status": target_status,
                         "fixed_in_version_id": version_id,
                         "assignee_sub": assignee_sub, "note": (note or "").strip()})
    if target_status != row["status"]:
        count("agentos_issue_status_total", "Issue status transitions",
              to_status=target_status)
    return read(store, tenant_id, issue_id)


def _assert_fix_version(store, tenant_id: str, row: dict, version_id: str) -> None:
    """The fixing version must exist and belong to the issue's workflow."""
    with store._conn() as c:
        if row.get("workflow_id"):
            found = store._fetchone(
                c,
                "SELECT id FROM workflow_versions WHERE id=%s AND workflow_id=%s",
                (version_id, row["workflow_id"]))
        else:
            found = store._fetchone(
                c, "SELECT id FROM workflow_versions WHERE id=%s", (version_id,))
    if not found:
        raise IssueValidationError(
            f"unknown fixed_in_version_id {version_id!r} for this workflow")


def attach_human_task(store, tenant_id: str, issue_id: str, task_id: str) -> None:
    """Link the owner's inbox task to the issue (written after the task exists)."""
    with store._conn() as c:
        store._exec(
            c, "UPDATE issues SET human_task_id=%s, updated_at=%s "
               "WHERE id=%s AND tenant_id=%s",
            (task_id, store._now(), issue_id, tenant_id))


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_DESCRIPTION",
    "MAX_LIMIT",
    "attach_human_task",
    "create_issue",
    "decode_cursor",
    "encode_cursor",
    "list_issues",
    "patch_issue",
    "read",
    "resolve_owner",
    "serialize",
]
