"""``GET /workflows/{wf_id}/source`` · ``POST /workflows/{wf_id}/source-edits`` (spec
``workflow-source-edit``).

Change the STEPS of a published pack workflow by publishing a new version, without a
pack change and a deploy. The caller reads the authoring source (``skill_ref`` +
``params``, ``${table.*}``), edits it and sends the whole ``definition`` back; the
server compiles and checks it with the functions the pack install runs
(:mod:`services.runtime.workforce_seed.workflow_source` — harness **Validation**), so
only capabilities the tenant already has (library skills, tables, the pack's servers
and tools) can be wired in.

Same shell as ``_workflows_text_edit`` (whose helpers this module reuses): the gate of
Publish (``workflow.edit`` + ``workflow.publish``, ``workflow.publish_wide`` for a wide
visibility, owner-or-admin, an owning digital employee), then ``publish_version`` +
``set_published`` in ONE transaction that first locks the workflow row. A refused
publish rolls everything back: the workflow keeps its version.

Differences from the pack install, on purpose (spec §Design): the publisher is the
caller, the version is the next MINOR, and the raw-dataset grant is stamped in the
caller's name like ``POST /publish`` does — the editor changed what the workflow reads.
"""
from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ._dataset_read_access import stamp_raw_dataset_grant, strip_authorization_grants
from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflows_lifecycle_state import (
    WorkflowNotFound, can_write, diff_definitions, load_for_write, needs_approver, owner_of,
)
from ._workflows_text_edit import (
    MAX_CHANGELOG_LENGTH, _conflict, _not_found, _not_published, _store,
)
from .auth import Principal, tenant_of
from .errors import AppException, canonical_errors, workflow_problem

router = APIRouter()

#: Serialized size limit of one source ``definition`` (spec AD-7).
MAX_SOURCE_BYTES = 1024 * 1024


class SourceEditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: str = Field(min_length=1, max_length=64)
    definition: dict
    changelog: str = Field(default="", max_length=MAX_CHANGELOG_LENGTH)
    dry_run: bool = False
    allow_stale_source: bool = False
    #: New step id -> a running step whose owner connection it reuses (spec AD-11).
    reuse_credentials: dict[str, str] = Field(default_factory=dict)
    #: ``False`` writes a DRAFT (spec ``workflow-create-api`` R-10, OQ-10) instead of
    #: publishing: a version a test run pins to, published later by ``POST /publish``.
    publish: bool = True


def _is_source_created(row: dict) -> bool:
    """A workflow created from source (spec ``workflow-create-api``): its source is
    edited and read before the first publish too."""
    from ._workflows_source_publish import carries_source_pack
    return carries_source_pack(row.get("definition_json"))


def _no_source(wf_id: str, exc: Exception) -> AppException:
    return _conflict(
        wf_id, f"Quy trình không có bản nguồn để sửa: {exc}",
        f"The workflow has no source to edit from: {exc}",
        "Chỉ quy trình của một pack đã cài mới sửa bước qua API; quy trình khác sửa bằng "
        "bản nháp rồi Publish.",
        "Only a workflow of an installed pack can be edited from its source; edit any "
        "other workflow as a draft, then publish.")


def _invalid(wf_id: str, exc: Exception) -> AppException:
    return workflow_problem(
        "VALIDATION_ERROR", scope="workflow", resource_id=wf_id, field="definition",
        detail=f"Bản nguồn không qua được phép kiểm của pack: {exc}",
        detail_en=f"The source fails the pack checks: {exc}",
        resolution="Sửa đúng bước được nêu rồi gửi lại; kỹ năng, bảng, tool chưa có ở "
                   "tenant thì phải thêm bằng pack trước.",
        resolution_en="Fix the named step and resend; a skill, table or tool the tenant "
                      "does not have must be added by a pack first.")


@router.get("/{wf_id}/source")
@canonical_errors("WORKFLOW_NOT_FOUND", "RESOURCE_CONFLICT")
async def get_workflow_source(
    wf_id: str,
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict:
    """The authoring source of the version that runs. ``stale`` is true when the
    running version is newer than the source (a text edit, a table republish or a
    Publish came after it): sending the source back would drop what they changed."""
    from services.runtime.workforce_seed.workflow_source import SourceError, find_source

    from . import routes_workflows
    from ._workflows_source_publish import locate_any, source_base
    store = _store()
    wf = routes_workflows._load_owned_workflow(
        store, wf_id, tenant_of(p), is_admin=p.is_admin, principal=p,
        json_cols=["definition_json"])
    if not wf:
        raise _not_found(wf_id)
    if wf.get("status") != "published" and not _is_source_created(wf):
        raise _not_published(wf_id, wf.get("status"))
    found = locate_any(wf["tenant_id"], wf_id, wf)
    with store._conn() as c:
        with c.cursor() as cur:
            base = source_base(cur, wf_id, wf)
        if base is None:
            raise _not_published(wf_id, wf.get("status"))
        try:
            source = find_source(store, c, wf["tenant_id"], wf_id, found)
        except SourceError as exc:
            raise _no_source(wf_id, exc) from None
    return {"workflow_id": wf_id, "version": base["version"],
            "source_version": source["source_version"], "source_origin": source["origin"],
            "pack_id": source["pack"]["pack_id"],
            "stale": source["source_version"] != base["version"],
            "definition": source["workflow"].get("definition") or {}}


@router.post("/{wf_id}/source-edits", dependencies=[
    Depends(require_lifecycle_permission("workflow.publish"))])
@canonical_errors("WORKFLOW_NOT_FOUND", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "VALIDATION_ERROR")
async def edit_workflow_source(
    wf_id: str, body: SourceEditBody,
    p: Principal = Depends(require_lifecycle_permission("workflow.edit")),
) -> dict:
    """Compile the edited source and publish it as the next MINOR version.

    409: ``base_version`` is not the running one, the source is stale (unless
    ``allow_stale_source``), nothing changes, there is no source, or the publish gate
    refuses. 422: the source fails a pack check (the detail names the step).
    ``dry_run`` compiles, checks and returns the diff without writing; the publish
    gate itself only runs on a real request."""
    from services.runtime.migrations.workflow_owner_backfill import missing_owner_reason
    from services.runtime.workflow_versions import (
        PublishRefused, insert_draft_version, next_published_version, publish_version,
        refresh_published_examples, set_published)
    from services.runtime.workflow_versions._common import as_jsonb
    from services.runtime.workflow_versions.publish import next_version_for
    from services.runtime.dataset_read_access import (
        parse_workflow_definition, requires_raw_dataset_read)
    from services.runtime.workforce_seed.workflow_source import (
        SourceError, bound_tables, compile_source, find_source)
    from services.runtime.workforce_seed.writers import _seed_usage_strategies

    from ._workflows_source_credentials import apply_reuse, missing_after, plan_reuse
    from ._workflows_source_publish import drafted_response as _drafted
    from ._workflows_source_publish import locate_any, source_base

    if len(json.dumps(body.definition, ensure_ascii=False).encode("utf-8")) > MAX_SOURCE_BYTES:
        raise workflow_problem(
            "VALIDATION_ERROR", scope="workflow", resource_id=wf_id, field="definition",
            detail=f"definition lớn hơn {MAX_SOURCE_BYTES} byte.",
            detail_en=f"definition is larger than {MAX_SOURCE_BYTES} bytes.")
    if not body.publish and body.reuse_credentials:
        raise _conflict(wf_id, "reuse_credentials chỉ áp khi publish; bản nháp không gắn "
                               "kết nối.",
                        "reuse_credentials applies to a publish only; a draft binds no "
                        "connection.", "Bỏ reuse_credentials, gửi lại khi publish.",
                        "Drop reuse_credentials and send it with the publish.",
                        field="reuse_credentials")
    store = _store()
    actor = p.username
    try:
        row = load_for_write(store, tenant_of(p), wf_id, actor_sub=actor,
                             is_admin=p.is_admin)
    except WorkflowNotFound:
        raise _not_found(wf_id) from None
    except PermissionError as exc:
        raise workflow_problem("PERMISSION_DENIED", detail=str(exc), scope="workflow",
                               resource_id=wf_id) from None
    tenant_id = row["tenant_id"]
    if needs_approver(row.get("visibility")) and \
            not has_lifecycle_permission(p, "workflow.publish_wide"):
        raise workflow_problem("PERMISSION_DENIED", scope="workflow", resource_id=wf_id, detail=(
            f"Publish ở phạm vi {row.get('visibility')} cần người duyệt "
            "(quyền workflow.publish_wide)"))
    if no_owner := missing_owner_reason(row):
        raise _conflict(wf_id, f"Publish bị từ chối: {no_owner}",
                        "Publish refused: the workflow has no owning digital employee.",
                        "Chọn nhân viên số phụ trách quy trình rồi thử lại.",
                        "Assign an owning digital employee, then retry.")
    # The image's pack files are read before the row is locked (no database needed).
    found = locate_any(tenant_id, wf_id, row)
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                cur.execute("SELECT status, owner_sub, created_by, definition_json "
                            "FROM workflows "
                            "WHERE id=%s AND tenant_id IS NOT DISTINCT FROM %s FOR UPDATE",
                            (wf_id, tenant_id))
                locked = cur.fetchone()
                if locked is None:
                    raise _not_found(wf_id)
                locked = dict(locked)
                if not can_write(locked, actor, is_admin=p.is_admin):
                    raise workflow_problem(
                        "PERMISSION_DENIED", scope="workflow", resource_id=wf_id,
                        detail=f"quy trình {wf_id} thuộc {owner_of(locked) or 'không rõ'} — "
                               "chỉ chủ sở hữu hoặc quản trị viên sửa được")
                base = source_base(cur, wf_id, locked)
                if base is None:
                    raise _not_published(wf_id, locked.get("status"))
                draft_only = locked.get("status") != "published"
                if draft_only and body.publish and not body.dry_run:
                    raise _conflict(  # R-10: a source draft goes live through POST /publish
                        wf_id, "Quy trình chưa publish: sửa bằng publish: false (bản nháp), "
                               "chạy thử rồi publish qua POST /workflows/{wf_id}/publish.",
                        "The workflow is not published yet: edit it with publish: false (a "
                        "draft), test it, then publish it with POST /workflows/{wf_id}/publish.",
                        "Gửi lại với publish: false.", "Resend with publish: false.",
                        field="publish")
                if body.base_version != base["version"]:
                    raise _conflict(
                        wf_id,
                        f"Quy trình đang chạy version {base['version']}, không phải "
                        f"{body.base_version}.",
                        f"The workflow runs version {base['version']}, not "
                        f"{body.base_version}.",
                        "Đọc lại GET /workflows/{wf_id}/source rồi gửi lại với "
                        "base_version mới.",
                        "Read GET /workflows/{wf_id}/source again and resend with the new "
                        "base_version.", field="base_version")
                try:
                    source = find_source(store, c, tenant_id, wf_id, found)
                except SourceError as exc:
                    raise _no_source(wf_id, exc) from None
                stale = source["source_version"] != base["version"]
                if stale and not (body.allow_stale_source or body.dry_run):
                    raise _conflict(
                        wf_id,
                        f"Bản nguồn là của version {source['source_version']}, quy trình "
                        f"đang chạy {base['version']}: các thay đổi sau bản nguồn (sửa câu "
                        "chữ, Publish) sẽ mất nếu ghi đè.",
                        f"The source belongs to version {source['source_version']} but the "
                        f"workflow runs {base['version']}: changes made after the source "
                        "(text edits, a Publish) would be lost.",
                        "Chạy với dry_run để xem diff; chấp nhận thì gửi lại kèm "
                        "allow_stale_source: true.",
                        "Run with dry_run to see the diff; to accept it resend with "
                        "allow_stale_source: true.", field="allow_stale_source")
                version = next_version_for(cur, wf_id) if body.publish \
                    else next_published_version(cur, wf_id)
                try:
                    compiled, refs = compile_source(
                        store, c, source["pack"], source["workflow"], tenant_id,
                        definition=body.definition, version=version)
                except SourceError as exc:
                    raise _invalid(wf_id, exc) from None
                running = strip_authorization_grants(base["definition"])
                diff = diff_definitions(running, compiled)
                if compiled == running:
                    raise _conflict(
                        wf_id, "Không có gì thay đổi: bản nguồn biên dịch ra đúng bản "
                               "đang chạy.",
                        "Nothing changed: the source compiles to the running version.",
                        "Chỉ gửi khi bản nguồn thực sự khác.",
                        "Send a source that differs.", field="definition")
                plan = plan_reuse(cur, p, tenant_id=tenant_id, wf_id=wf_id, running=running,
                                  compiled=compiled, mapping=body.reuse_credentials)
                reused = [{k: i[k] for k in ("usage_id", "server_key", "from_usage")}
                          for i in plan]
                summary = {"workflow_id": wf_id, "base_version": base["version"],
                           "source_version": source["source_version"],
                           "stale": stale, "tables": bound_tables(compiled), "diff": diff,
                           "credentials_reused": reused}
                if body.dry_run:
                    return {**summary, "status": "dry_run", "version": version,
                            "credentials_missing": missing_after(
                                store, c, cur, pack=source["pack"], tenant_id=tenant_id,
                                wf_id=wf_id, compiled=compiled, plan=plan)}
                # As POST /publish: a grant is stamped from the caller's HOME tenant and
                # the runtime refuses one whose tenant is not the workflow's.
                if tenant_of(p) != tenant_id and \
                        requires_raw_dataset_read(parse_workflow_definition(compiled)):
                    raise workflow_problem(
                        "PERMISSION_DENIED", scope="workflow", resource_id=wf_id, detail=(
                            "Quy trình đọc dữ liệu dataset thô: người sửa phải thuộc chính "
                            f"tenant {tenant_id} (quyền datasets.raw_read ở tenant đó)."))
                definition = stamp_raw_dataset_grant(p, compiled)
                changelog = body.changelog.strip() or (
                    f"sửa bước từ bản nguồn {source['source_version']}")
                if not body.publish:  # R-10: a draft — nothing that runs today changes
                    out = insert_draft_version(cur, wf_id, definition, source=body.definition,
                                               tenant_id=tenant_id, changelog=changelog,
                                               skill_refs=refs)
                    missing = missing_after(store, c, cur, pack=source["pack"],
                                            tenant_id=tenant_id, wf_id=wf_id,
                                            compiled=compiled, plan=[])
                    c.commit()  # the draft first, then its audit (as a publish below)
                    return _drafted(store, actor, tenant_id, summary, source, base, out,
                                    missing)
                out = publish_version(
                    cur, wf_id, definition, published_by=actor, changelog=changelog,
                    tenant_id=tenant_id, version=version, skill_refs=refs)
                # The source of this version, for the next edit and for the pack
                # (spec AD-4): not part of the immutable definition.
                cur.execute("UPDATE workflow_versions SET source_json=%s WHERE id=%s",
                            (as_jsonb(body.definition), out["version_id"]))
                if cur.rowcount != 1:  # a version without its source cannot be edited again
                    raise RuntimeError(f"source of {out['version_id']} was not stored")
                _seed_usage_strategies(store, c, source["pack"], tenant_id, wf_id, definition)
                apply_reuse(c, cur, p, tenant_id=tenant_id, wf_id=wf_id,
                            version_id=out["version_id"], plan=plan)
                published = set_published(  # registry R-2: the ONE door to 'published'
                    cur, wf_id, tenant_id=tenant_id, version_id=out["version_id"],
                    version=out["version"], actor=actor, source="source_edit",
                    definition=definition, published_at=now)
    except PublishRefused as exc:
        raise _conflict(wf_id, f"Publish bị từ chối ({exc.reason}): {exc}",
                        f"Publish refused ({exc.reason}).",
                        "Xử lý lý do nêu trên rồi thử lại; quy trình giữ nguyên version cũ. "
                        "Bước mới thiếu kết nối: gửi lại kèm reuse_credentials "
                        "(dry_run liệt kê ở credentials_missing).",
                        "Resolve the stated reason and retry; the workflow keeps its "
                        "version. A new step without a connection: resend with "
                        "reuse_credentials (a dry run lists them in "
                        "credentials_missing).") from exc
    refresh_published_examples(published, store._conn)
    store.audit(event_type="workflow.source_edited", actor=actor, tenant_id=tenant_id or "",
                payload={"workflow_id": wf_id, "base_version_id": base["id"],
                         "base_version": base["version"],
                         "source_version": source["source_version"],
                         "new_version_id": out["version_id"], "new_version": out["version"],
                         "pack_id": source["pack"]["pack_id"], "diff": diff,
                         "credentials_reused": reused})
    return {**summary, "status": "published", "credentials_missing": [],
            "version": out["version"],
            "version_id": out["version_id"], "definition_hash": out["definition_hash"]}


__all__ = ["SourceEditBody", "edit_workflow_source", "get_workflow_source", "router"]
