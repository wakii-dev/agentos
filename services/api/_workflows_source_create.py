"""``POST /workflows/source-creates`` (spec ``workflow-create-api`` R-1, R-2, R-4, R-7).

Create a NEW workflow in the caller's tenant from an authoring source (``skill_ref`` +
``params``, ``${table.*}``), compiled against ONE installed worker pack (its servers and
tools — OQ-1) by the SAME compile as ``source-edits`` and the pack install
(``workflow_source.compile_source``; harness **Validation**, no second validator).

Same shell as ``_workflows_source_edit``: ``workflow.edit`` + ``workflow.publish``,
``workflow.publish_wide`` for a wide visibility or a step whose skill type is L3+
(OQ-5, ``delegation_hint.requires_human_approval``), the caller owns the worker or is an
admin (OQ-6), tenant from the identity (fail-closed). The id is the caller's (OQ-3):
refused (409) only when it is taken — in the database, or by any workflow a pack file of
the image ships. It is stored as the pack instances are (``<id>.<tenant>`` on a shared
pack, ``pack_v2.instance_id``).

The definition is stamped ``_source_pack`` (server-owned; it keeps the pack sync and
the seed away from the workflow and makes ``find_source`` read its source from the
database). By default the first version is a DRAFT (``store.insert_draft_version``, R-7):
the workflow stays ``draft``, its owner test-runs it by ``workflow_version_id`` and
publishes it with ``POST /workflows/{id}/publish`` (R-10). ``publish: true`` publishes
1.0.0 at once (``publish_version`` + ``set_published``, as ``source-edits``).
``dry_run`` runs everything in the transaction and rolls it back: nothing is written.
A refusal at any point rolls everything back (OQ-8).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflows_lifecycle_state import VISIBILITIES, needs_approver
from ._workflows_source_edit import MAX_SOURCE_BYTES, _invalid
from ._workflows_text_edit import MAX_CHANGELOG_LENGTH, _conflict, _store
from .auth import Principal, tenant_of
from .errors import AppException, canonical_errors, workflow_problem

router = APIRouter()

#: The caller's id (OQ-3: free, no forced prefix): lowercase ASCII, digits, ``_``; no
#: ``.`` (the tenant suffix of a shared pack instance is the server's).
WORKFLOW_ID_PATTERN = r"^[a-z][a-z0-9_]{2,79}$"
FIRST_VERSION = "1.0.0"


class SourceCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_id: str = Field(min_length=1, max_length=128)
    workflow_id: str = Field(pattern=WORKFLOW_ID_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    worker_id: str | None = Field(default=None, max_length=200)
    visibility: str = "personal"
    definition: dict
    changelog: str = Field(default="", max_length=MAX_CHANGELOG_LENGTH)
    dry_run: bool = False
    publish: bool = False


def _denied(wf_id: str, detail: str) -> AppException:
    return workflow_problem("PERMISSION_DENIED", scope="workflow", resource_id=wf_id, detail=detail)


def _bad(wf_id: str, field: str, detail: str, detail_en: str) -> AppException:
    return workflow_problem(
        "VALIDATION_ERROR",
        scope="workflow",
        resource_id=wf_id,
        field=field,
        detail=detail,
        detail_en=detail_en,
    )


def _taken(wf_id: str, where: str) -> AppException:
    return _conflict(
        wf_id,
        f"Mã quy trình {wf_id} đã có ({where}).",
        f"The workflow id {wf_id} is taken ({where}).",
        "Đặt một mã khác.",
        "Choose another id.",
        field="workflow_id",
    )


def high_delegation_steps(compiled: dict) -> list[str]:
    """Ids of the compiled steps whose skill type is L3+ (``requires_human_approval``;
    an unknown type counts — fail-safe). The type is the embedded skill's
    ``skill_type``; an MCP call compiled out of its skill (``mcp_call``) is the type its
    op belongs to — a write tool is ``action``, a read ``fetch`` (``ai/mcp_step``); any
    other step is its own ``type`` (``approval``, ``notify`` …)."""
    from services.runtime.tools.mcp_gate import FOLDER_TRANSFER_ACTIVITY, MCP_ACTIVITY
    from services.runtime.workers.delegation_hint import requires_human_approval

    out = []
    for step in compiled.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if isinstance(spec, dict) and spec.get("skill_type"):
            kind = str(spec["skill_type"])
        elif step.get("activity") == MCP_ACTIVITY:
            write = (step.get("inputs") or {}).get("compiled_effects") == "write"
            kind = "action" if write else "fetch"
        elif step.get("activity") == FOLDER_TRANSFER_ACTIVITY:
            kind = "action"  # sends a person's files outside
        else:
            kind = str(step.get("type") or "")
        if requires_human_approval(kind):
            out.append(str(step.get("id")))
    return out


def _worker_row(store, conn, worker_id: str, tenant_id: str) -> dict | None:
    row = store._fetchone(
        conn,
        "SELECT worker_id, owner_sub, manager_sub FROM workers WHERE worker_id=%s AND tenant_id=%s",
        (worker_id, tenant_id),
    )
    return dict(row) if row is not None else None


def _may_assign(store, worker: dict, p: Principal) -> bool:
    """OQ-6: the worker's owner / manager (``roster_store.may_write``), an ``owner``
    assignee of it (``membership_store.is_worker_owner``) or an admin."""
    from services.runtime.workers import membership_store, roster_store

    return roster_store.may_write(
        worker, p.username, p.is_admin
    ) or membership_store.is_worker_owner(store, worker["worker_id"], p.username)


def _plan(body: SourceCreateBody, p: Principal) -> dict[str, Any]:
    """Everything decided before the database: the pack instance, the worker, the
    stored id, the stamped source. Raises the canonical problems."""
    from services.runtime.workforce_seed import pack_v2
    from services.runtime.workforce_seed.workflow_source import (
        SOURCE_PACK_KEY,
        shipped_by_a_pack,
        source_entry,
        source_pack_view,
    )

    slug = body.workflow_id
    if len(json.dumps(body.definition, ensure_ascii=False).encode("utf-8")) > MAX_SOURCE_BYTES:
        raise _bad(
            slug,
            "definition",
            f"definition lớn hơn {MAX_SOURCE_BYTES} byte.",
            f"definition is larger than {MAX_SOURCE_BYTES} bytes.",
        )
    if body.visibility not in VISIBILITIES:
        raise _bad(
            slug,
            "visibility",
            f"visibility phải là một trong {list(VISIBILITIES)}.",
            f"visibility must be one of {list(VISIBILITIES)}.",
        )
    if needs_approver(body.visibility) and not has_lifecycle_permission(p, "workflow.publish_wide"):
        raise _denied(
            slug, f"Phạm vi {body.visibility} cần người duyệt (quyền workflow.publish_wide)"
        )
    if SOURCE_PACK_KEY in body.definition:
        raise _bad(
            slug,
            "definition",
            f"definition.{SOURCE_PACK_KEY} do máy chủ ghi.",
            f"definition.{SOURCE_PACK_KEY} is written by the server.",
        )
    tenant_id = tenant_of(p)
    found = source_pack_view(tenant_id, body.pack_id)
    if found is None:
        raise _bad(
            slug,
            "pack_id",
            f"Không có worker pack {body.pack_id} cho tenant {tenant_id} trong bản cài này.",
            f"No worker pack {body.pack_id} for tenant {tenant_id} in this image.",
        )
    pack, view = found
    worker_id = str(view["worker"]["worker_id"])
    if body.worker_id is not None and body.worker_id != worker_id:
        raise _bad(
            slug,
            "worker_id",
            f"worker_id phải là nhân viên số của pack: {worker_id}.",
            f"worker_id must be the pack's digital worker: {worker_id}.",
        )
    wf_id = pack_v2.instance_id(slug, tenant_id, pack_v2.is_shared(pack))
    shipped = shipped_by_a_pack({slug, wf_id})
    if shipped:
        raise _taken(wf_id, f"pack {shipped}")
    stamp = {"pack_id": str(pack["pack_id"])}
    entry = source_entry(
        wf_id, stamp, name=body.name, description=body.description, version=FIRST_VERSION
    )
    if "workflow_id" in body.definition:  # frozen: it may only name this workflow
        if body.definition["workflow_id"] != wf_id:
            raise _bad(
                wf_id,
                "definition",
                f"definition.workflow_id phải là {wf_id} hoặc bỏ trống.",
                f"definition.workflow_id must be {wf_id} or absent.",
            )
        entry["definition"]["workflow_id"] = wf_id
    return {
        "tenant_id": tenant_id,
        "view": view,
        "worker_id": worker_id,
        "wf_id": wf_id,
        "entry": entry,
        "source": {**body.definition, SOURCE_PACK_KEY: stamp},
    }


@router.post(
    "/source-creates", dependencies=[Depends(require_lifecycle_permission("workflow.publish"))]
)
@canonical_errors("PERMISSION_DENIED", "RESOURCE_CONFLICT", "VALIDATION_ERROR")
async def create_workflow_from_source(
    body: SourceCreateBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.edit")),
) -> dict:
    """Compile ``definition`` against pack ``pack_id`` and create the workflow (see the
    module docstring). 409: the id is taken or a publish gate refuses; 422: the source
    fails a pack check (the detail names the step) or the body is wrong; 403: the
    worker, the visibility or an L3+ step needs a right the caller lacks."""
    from psycopg.errors import UniqueViolation

    from services.runtime.workflow_versions import (
        PublishRefused,
        definition_hash,
        insert_draft_version,
        publish_version,
        refresh_published_examples,
        set_published,
    )
    from services.runtime.workflow_versions._common import as_jsonb
    from services.runtime.workforce_seed.workflow_source import (
        SourceError,
        bound_tables,
        compile_source,
    )
    from services.runtime.workforce_seed.writers import _seed_usage_strategies

    from ._dataset_read_access import stamp_raw_dataset_grant
    from ._workflows_source_credentials import missing_after

    plan = _plan(body, p)
    tenant_id, wf_id, view = plan["tenant_id"], plan["wf_id"], plan["view"]
    store, actor = _store(), p.username
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    published = None
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                worker = _worker_row(store, c, plan["worker_id"], tenant_id)
                if worker is None:
                    raise _bad(
                        wf_id,
                        "pack_id",
                        f"Pack {body.pack_id} chưa được cài cho tenant {tenant_id}.",
                        f"Pack {body.pack_id} is not installed for {tenant_id}.",
                    )
                if not _may_assign(store, worker, p):
                    raise _denied(
                        wf_id,
                        f"Chỉ chủ nhân viên số {plan['worker_id']} hoặc "
                        "quản trị viên gắn quy trình mới vào nó được.",
                    )
                cur.execute("SELECT 1 FROM workflows WHERE id=%s", (wf_id,))
                if cur.fetchone() is not None:
                    raise _taken(wf_id, "cơ sở dữ liệu")
                try:
                    compiled, refs = compile_source(
                        store,
                        c,
                        view,
                        plan["entry"],
                        tenant_id,
                        definition=plan["source"],
                        version=FIRST_VERSION,
                    )
                except SourceError as exc:
                    raise _invalid(wf_id, exc) from None
                high = high_delegation_steps(compiled)
                if high and not has_lifecycle_permission(p, "workflow.publish_wide"):
                    raise _denied(
                        wf_id,
                        f"Bước {high} thuộc loại kỹ năng L3+: cần người "
                        "duyệt (quyền workflow.publish_wide).",
                    )
                definition = stamp_raw_dataset_grant(p, compiled)
                cur.execute(  # plain INSERT: a racing create of the same id fails (409)
                    "INSERT INTO workflows (id, tenant_id, name, description, worker_id, "
                    "visibility, status, version, definition_json, created_by, owner_sub, "
                    "created_at, updated_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,'draft',%s,%s,%s,%s,%s,%s)",
                    (
                        wf_id,
                        tenant_id,
                        body.name,
                        body.description,
                        plan["worker_id"],
                        body.visibility,
                        FIRST_VERSION,
                        as_jsonb(definition),
                        actor,
                        actor,
                        now,
                        now,
                    ),
                )
                _seed_usage_strategies(store, c, view, tenant_id, wf_id, definition)
                missing = missing_after(
                    store,
                    c,
                    cur,
                    pack=view,
                    tenant_id=tenant_id,
                    wf_id=wf_id,
                    compiled=compiled,
                    plan=[],
                )
                summary = {
                    "workflow_id": wf_id,
                    "pack_id": body.pack_id,
                    "worker_id": plan["worker_id"],
                    "visibility": body.visibility,
                    "version": FIRST_VERSION,
                    "tables": bound_tables(compiled),
                    "steps": [
                        str(s.get("id")) for s in compiled.get("steps") or [] if isinstance(s, dict)
                    ],
                    "approval_required_steps": high,
                    "credentials_missing": missing,
                }
                if body.dry_run:
                    c.rollback()  # every row above goes: a dry run writes nothing
                    return {
                        **summary,
                        "status": "dry_run",
                        "definition_hash": definition_hash(definition),
                    }
                changelog = body.changelog.strip() or f"tạo từ bản nguồn (pack {body.pack_id})"
                if body.publish:
                    out = publish_version(
                        cur,
                        wf_id,
                        definition,
                        published_by=actor,
                        changelog=changelog,
                        tenant_id=tenant_id,
                        version=FIRST_VERSION,
                        skill_refs=refs,
                    )
                    cur.execute(
                        "UPDATE workflow_versions SET source_json=%s WHERE id=%s",
                        (as_jsonb(plan["source"]), out["version_id"]),
                    )
                    published = set_published(  # registry R-2: the ONE door to 'published'
                        cur,
                        wf_id,
                        tenant_id=tenant_id,
                        version_id=out["version_id"],
                        version=out["version"],
                        actor=actor,
                        source="source_create",
                        definition=definition,
                        published_at=now,
                    )
                else:  # R-7: a draft its owner test-runs by workflow_version_id
                    out = insert_draft_version(
                        cur,
                        wf_id,
                        definition,
                        source=plan["source"],
                        tenant_id=tenant_id,
                        changelog=changelog,
                        skill_refs=refs,
                    )
    except UniqueViolation:
        raise _taken(wf_id, "cơ sở dữ liệu") from None
    except PublishRefused as exc:
        raise _conflict(
            wf_id,
            f"Tạo bị từ chối ({exc.reason}): {exc}",
            f"Create refused ({exc.reason}).",
            "Xử lý lý do nêu trên rồi thử lại; chưa có gì được ghi.",
            "Resolve the stated reason and retry; nothing was written.",
        ) from exc
    if published is not None:
        refresh_published_examples(published, store._conn)
    store.audit(
        event_type="workflow.created_from_source",
        actor=actor,
        tenant_id=tenant_id,
        payload={
            "workflow_id": wf_id,
            "pack_id": body.pack_id,
            "worker_id": plan["worker_id"],
            "visibility": body.visibility,
            "version_id": out["version_id"],
            "version": out["version"],
            "published": body.publish,
            "approval_required_steps": high,
        },
    )
    return {
        **summary,
        "status": "published" if body.publish else "draft",
        "version": out["version"],
        "version_id": out["version_id"],
        "definition_hash": out["definition_hash"],
    }


__all__ = ["SourceCreateBody", "create_workflow_from_source", "high_delegation_steps", "router"]
