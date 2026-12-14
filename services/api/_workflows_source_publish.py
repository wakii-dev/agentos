"""Drafts from source: where they come from, and publishing one (spec
``workflow-create-api`` R-7, R-8, R-10; harness **Governance** + **Validation**).

A DRAFT is an immutable ``workflow_versions`` row with the snapshot marker
(``store.insert_draft_version``): ``resolve_pin`` never picks it, so only a run that
names its ``workflow_version_id`` runs it (a test run). It is written by
``POST /workflows/source-creates`` (the first version of a workflow created from
source) and by ``POST /workflows/{id}/source-edits`` with ``publish: false``.

``POST /workflows/{id}/publish`` hands over to :func:`publish_source_draft` ONLY when
the workflow carries ``_source_pack`` or the call names a ``version_id``; any other call
takes the route's own path unchanged (the Portal's teach activation uses it). Publishing
a draft needs a passing test run of exactly that definition — a run pinned to a draft
row with ``status='succeeded'`` and ``outcome='completed'`` whose definition hash
(authorization stamp stripped) is the draft's — or ``force=true`` with a ``reason``,
both written to the audit (OQ-11: some workflows cannot be tested on CI). The version
written is the next real number (``store.next_published_version``) with the draft's
source and skill usages, through ``publish_version`` + ``set_published`` in ONE
transaction that first locks the workflow row.

Known limits (spec §Design, noted, not enforced here): the run-start checks (inputs,
credentials) of a draft of an already published workflow read the LIVE definition while
the steps run the draft; ``retire_worker`` archives every workflow of a retired worker,
workflows created from source on its pack included.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ._workflows_lifecycle_state import can_write, owner_of
from ._workflows_text_edit import _conflict, _running_version
from .auth import Principal
from .errors import AppException, workflow_problem

_DRAFT_COLS = "id, version, definition_json, source_json, skill_refs, changelog, published_by"


def carries_source_pack(definition: Any) -> bool:
    """Whether a workflow definition is one created from source (``_source_pack``)."""
    from services.runtime.workflow_versions._common import coerce_definition
    from services.runtime.workforce_seed.workflow_source import SOURCE_PACK_KEY

    return SOURCE_PACK_KEY in coerce_definition(definition)


def locate_any(tenant_id: str, wf_id: str, row: dict) -> tuple[dict, dict] | None:
    """The pack a workflow's source compiles against: for a workflow created from source
    (``_source_pack``), the pack its stamp names (``locate_source_pack``); for any other,
    the image's pack that ships it (``locate_pack``, as before)."""
    from services.runtime.workforce_seed.workflow_source import locate_pack, locate_source_pack

    if carries_source_pack(row.get("definition_json")):
        # Its source lives in the database only, even when a pack shipped later takes the
        # same id (the seed skips it, OQ-3): never read it as that pack's workflow.
        return locate_source_pack(
            tenant_id, wf_id, row.get("definition_json"), row.get("worker_id")
        )
    return locate_pack(tenant_id, wf_id, row.get("worker_id"))


def _draft(row: Any) -> dict:
    from services.runtime.workflow_versions._common import coerce_definition, rowval

    keys = [k.strip() for k in _DRAFT_COLS.split(",")]
    out = {k: rowval(row, k, i) for i, k in enumerate(keys)}
    out["definition"] = coerce_definition(out.pop("definition_json"))
    return out


def latest_draft(cur, wf_id: str) -> dict | None:
    """The newest draft with a source of ``wf_id`` (``None`` when there is none)."""
    from services.runtime.workflow_versions import SNAPSHOT_PUBLISHED_BY

    cur.execute(
        f"SELECT {_DRAFT_COLS} FROM workflow_versions WHERE workflow_id=%s "
        "AND published_by=%s AND source_json IS NOT NULL "
        "ORDER BY published_at DESC, id DESC LIMIT 1",
        (wf_id, SNAPSHOT_PUBLISHED_BY),
    )
    row = cur.fetchone()
    return _draft(row) if row is not None else None


def source_base(cur, wf_id: str, row: dict) -> dict | None:
    """The version a source read / edit starts from: the running one of a published
    workflow; for a workflow created from source and not published yet, its newest
    draft. ``None`` otherwise (the caller's 409 "not published", as before)."""
    if row.get("status") == "published":
        return _running_version(cur, wf_id)
    return latest_draft(cur, wf_id) if carries_source_pack(row.get("definition_json")) else None


def drafted_response(
    store,
    actor: str,
    tenant_id: str | None,
    summary: dict,
    source: dict,
    base: dict,
    out: dict,
    missing: list,
) -> dict:
    """Audit + response of ``source-edits`` with ``publish: false`` (after the commit)."""
    store.audit(
        event_type="workflow.source_drafted",
        actor=actor,
        tenant_id=tenant_id or "",
        payload={
            "workflow_id": summary["workflow_id"],
            "base_version_id": base["id"],
            "base_version": base["version"],
            "source_version": source["source_version"],
            "draft_version_id": out["version_id"],
            "draft_version": out["version"],
            "pack_id": source["pack"]["pack_id"],
            "diff": summary["diff"],
        },
    )
    return {
        **summary,
        "status": "draft",
        "credentials_missing": missing,
        "version": out["version"],
        "version_id": out["version_id"],
        "definition_hash": out["definition_hash"],
    }


def _draft_to_publish(cur, wf_id: str, version_id: str | None) -> dict:
    from services.runtime.workflow_versions import SNAPSHOT_PUBLISHED_BY

    if not version_id:
        draft = latest_draft(cur, wf_id)
        if draft is None:
            raise _conflict(
                wf_id,
                "Quy trình không có bản nháp nào để publish.",
                "The workflow has no draft to publish.",
                "Tạo bản nháp bằng source-edits với publish: false.",
                "Write a draft with source-edits and publish: false.",
            )
        return draft
    cur.execute(
        f"SELECT {_DRAFT_COLS} FROM workflow_versions WHERE id=%s AND workflow_id=%s",
        (version_id, wf_id),
    )
    row = cur.fetchone()
    if row is None:
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy phiên bản {version_id} của quy trình này.",
            detail_en=f"Version {version_id} of this workflow was not found.",
            scope="workflow",
            resource_id=wf_id,
            field="version_id",
        )
    draft = _draft(row)
    if draft["published_by"] != SNAPSHOT_PUBLISHED_BY or draft["source_json"] is None:
        raise _conflict(
            wf_id,
            f"Phiên bản {draft['version']} không phải bản nháp từ bản nguồn.",
            f"Version {draft['version']} is not a draft written from source.",
            "Chọn version_id của một bản nháp (source-edits publish: false).",
            "Name the version_id of a draft (source-edits, publish: false).",
            field="version_id",
        )
    return draft


def _stale(wf_id: str, draft: dict, next_version: str) -> AppException:
    return workflow_problem(
        "RESOURCE_CONFLICT",
        scope="workflow",
        resource_id=wf_id,
        field="version_id",
        detail=f"Bản nháp {draft['version']} cũ hơn bản đã publish sau nó (bản kế tiếp "
        f"{next_version}): publish nó sẽ xoá thay đổi của bản đó.",
        detail_en=f"Draft {draft['version']} predates a later publish (next version "
        f"{next_version}): publishing it would drop that change.",
        resolution="Đọc lại GET /source, tạo bản nháp mới (source-edits publish: false) rồi "
        "chạy thử lại.",
        resolution_en="Read GET /source again, write a new draft (source-edits, publish: "
        "false) and test it again.",
        extensions={"reason": "stale_draft", "version_id": draft["id"]},
    )


def is_source_draft(store, version_id: str) -> bool:
    """Is ``version_id`` a DRAFT written from a source (a snapshot row carrying
    ``source_json``)? Such a draft goes live only through ``POST /publish`` (its test-run
    gate, R-10); snapshot rows written before this spec never carry a source."""
    from services.runtime.workflow_versions import SNAPSHOT_PUBLISHED_BY

    with store._conn() as c, c.cursor() as cur:
        cur.execute("SELECT 1 FROM workflow_versions WHERE id=%s AND published_by=%s "
                    "AND source_json IS NOT NULL", (version_id, SNAPSHOT_PUBLISHED_BY))
        return cur.fetchone() is not None


def passing_test_runs(cur, wf_id: str, dhash: str) -> list[str]:
    """Run ids of passing test runs of a definition with hash ``dhash`` (grants
    stripped): pinned to a draft row of ``wf_id``, ``succeeded`` + ``completed``."""
    from services.runtime.dataset_read_access import strip_authorization_grants
    from services.runtime.workflow_versions import SNAPSHOT_PUBLISHED_BY, definition_hash
    from services.runtime.workflow_versions._common import coerce_definition, rowval

    cur.execute(
        "SELECT r.run_id, v.definition_json FROM runs r JOIN workflow_versions v "
        "ON v.id = r.workflow_version_id WHERE v.workflow_id=%s "
        "AND v.published_by=%s AND r.status='succeeded' AND r.outcome='completed' "
        "ORDER BY r.run_id",
        (wf_id, SNAPSHOT_PUBLISHED_BY),
    )
    return [
        rowval(r, "run_id", 0)
        for r in cur.fetchall() or []
        if definition_hash(
            strip_authorization_grants(coerce_definition(rowval(r, "definition_json", 1)))
        )
        == dhash
    ]


def _no_test_run(wf_id: str, draft: dict) -> AppException:
    return workflow_problem(
        "RESOURCE_CONFLICT",
        scope="workflow",
        resource_id=wf_id,
        detail=f"Bản nháp {draft['version']} chưa có lượt chạy thử nào đạt (succeeded, completed).",
        detail_en=f"Draft {draft['version']} has no passing test run (succeeded, completed).",
        resolution="Chạy thử bằng POST /runs với workflow_version_id của bản nháp; không "
        "thử được trên CI thì gửi lại với force=true và reason.",
        resolution_en="Test it with POST /runs and the draft's workflow_version_id; when it "
        "cannot be tested on CI resend with force=true and a reason.",
        extensions={"reason": "no_passing_test_run", "version_id": draft["id"]},
    )


def publish_source_draft(
    store,
    p: Principal,
    wf: dict,
    wf_id: str,
    *,
    version_id: str | None,
    force: bool,
    reason: str | None,
    acting: str | None,
) -> dict:
    """Publish a draft (see the module docstring). Raises the canonical problems."""
    from services.runtime.dataset_read_access import (
        parse_workflow_definition,
        requires_raw_dataset_read,
        strip_authorization_grants,
    )
    from services.runtime.workflow_versions import (
        PublishRefused,
        definition_hash,
        next_published_version,
        publish_version,
        refresh_published_examples,
        set_published,
    )
    from services.runtime.workflow_versions._common import as_jsonb
    from services.runtime.workflow_versions.semver import parse as parse_semver
    from services.runtime.workforce_seed.writers import _seed_usage_strategies

    from ._dataset_read_access import stamp_raw_dataset_grant

    reason = (reason or "").strip()
    if force and not reason:
        raise workflow_problem(
            "VALIDATION_ERROR",
            scope="workflow",
            resource_id=wf_id,
            field="reason",
            detail="force=true cần reason (ghi audit).",
            detail_en="force=true needs a reason (it is audited).",
        )
    if not can_write(wf, p.username, is_admin=p.is_admin):
        raise workflow_problem(
            "PERMISSION_DENIED",
            scope="workflow",
            resource_id=wf_id,
            detail=f"quy trình {wf_id} thuộc {owner_of(wf) or 'không rõ'} — chỉ chủ sở hữu "
            "hoặc quản trị viên publish bản nháp được",
        )
    tenant_id = wf.get("tenant_id")
    found = locate_any(tenant_id, wf_id, wf)  # pack files: read before the lock
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    try:
        with store._conn() as c:
            with c.cursor() as cur:
                cur.execute(
                    "SELECT status FROM workflows WHERE id=%s "
                    "AND tenant_id IS NOT DISTINCT FROM %s FOR UPDATE",
                    (wf_id, tenant_id),
                )
                locked = cur.fetchone()
                if locked is None:
                    raise _conflict(
                        wf_id,
                        "Quy trình không còn.",
                        "The workflow is gone.",
                        "Tải lại.",
                        "Reload.",
                    )
                draft = _draft_to_publish(cur, wf_id, version_id)
                clean = strip_authorization_grants(draft["definition"])
                dhash = definition_hash(clean)
                running = (
                    _running_version(cur, wf_id)
                    if dict(locked).get("status") == "published"
                    else None
                )
                if (
                    running
                    and definition_hash(strip_authorization_grants(running["definition"])) == dhash
                ):
                    raise _conflict(
                        wf_id,
                        f"Bản nháp {draft['version']} đã là bản đang chạy ({running['version']}).",
                        f"Draft {draft['version']} is already the running "
                        f"version ({running['version']}).",
                        "Không cần publish lại.",
                        "Nothing to publish.",
                    )
                # A draft is numbered with the publish it was written for: a real version
                # published since (text edit, table republish, another draft) would be
                # silently dropped by publishing it (lost update) — refuse, force or not.
                upcoming = next_published_version(cur, wf_id)
                if parse_semver(draft["version"]) < parse_semver(upcoming):
                    raise _stale(wf_id, draft, upcoming)
                passed = passing_test_runs(cur, wf_id, dhash)
                if not passed and not force:
                    raise _no_test_run(wf_id, draft)
                if acting and requires_raw_dataset_read(parse_workflow_definition(clean)):
                    raise workflow_problem(
                        "PERMISSION_DENIED",
                        scope="workflow",
                        resource_id=wf_id,
                        detail=(
                            "Quy trình đọc dữ liệu dataset thô: người publish phải thuộc "
                            f"chính tenant {tenant_id} (quyền datasets.raw_read ở tenant "
                            "đó)."
                        ),
                    )
                definition = stamp_raw_dataset_grant(p, clean)
                out = publish_version(
                    cur,
                    wf_id,
                    definition,
                    published_by=p.username,
                    changelog=draft["changelog"] or f"publish bản nháp {draft['version']}",
                    tenant_id=tenant_id,
                    version=upcoming,
                    skill_refs=draft["skill_refs"] or None,
                )
                cur.execute(
                    "UPDATE workflow_versions SET source_json=%s WHERE id=%s",
                    (as_jsonb(draft["source_json"]), out["version_id"]),
                )
                if found is not None:  # the usages' strategies follow the current version
                    _seed_usage_strategies(store, c, found[0], tenant_id, wf_id, definition)
                published = set_published(  # registry R-2: the ONE door to 'published'
                    cur,
                    wf_id,
                    tenant_id=tenant_id,
                    version_id=out["version_id"],
                    version=out["version"],
                    definition=definition,
                    actor=p.username,
                    source="source_draft_publish",
                    published_at=now,
                )
    except PublishRefused as exc:
        raise workflow_problem(
            "RESOURCE_CONFLICT",
            scope="workflow",
            resource_id=wf_id,
            detail=f"Publish bị từ chối ({exc.reason}): {exc}",
        ) from exc
    refresh_published_examples(published, store._conn)
    store.audit(
        event_type="workflow.published",
        actor=p.username,
        tenant_id=tenant_id or "",
        payload={
            "workflow_id": wf_id,
            "version_id": out["version_id"],
            "version": out["version"],
            "definition_hash": out["definition_hash"],
            "draft_version_id": draft["id"],
            "draft_version": draft["version"],
            "test_run_ids": passed,
            "forced": bool(force and not passed),
            **({"force_reason": reason} if force else {}),
            **({"acting_tenant": acting} if acting else {}),
        },
    )
    return {
        "id": wf_id,
        "status": "published",
        "version_id": out["version_id"],
        "version": out["version"],
        "draft_version_id": draft["id"],
        "test_run_ids": passed,
        "forced": bool(force and not passed),
    }


__all__ = [
    "carries_source_pack",
    "drafted_response",
    "latest_draft",
    "locate_any",
    "passing_test_runs",
    "publish_source_draft",
    "source_base",
]
