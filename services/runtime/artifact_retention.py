"""Retention of workflow artifacts in the object store — uploads, run outputs and workflow
OCR page images — and the ONE daily sweep that enforces it (factory GOV2, DPIA HR C-3).

What is swept (platform bucket)::

    tenants/<t>/uploads/<upload_id>/…        files a person uploaded (run inputs)
    runs/<run_id>/…  ·  tenants/<t>/runs/<run_id>/…   run outputs (reports, documents, …)
    tenants/<t>/workflow-ocr/<run_id>/…      OCR page images (``workflow_ocr``, own setting)
    tenants/<t>/feedback/<feedback_id>/…     feedback attachments (``feedback.retention``,
                                             platform-wide days, by DB row — R-16)
    tenants/<t>/work-intake/<intake_id>/…    work-intake files (``work_intake.retention``,
                                             platform-wide days, by DB row — R-11)

How long: per tenant and per retention CATEGORY of the workflow's declared data classes
(``runtime.data_classes``: sensitive / personal / business / unclassified), setting
``workflow.artifacts.retention_days.<category>`` (int 1–3650; seed
``config_tunables.get_artifact_retention_days``), admin-editable with audit on
``/admin/settings`` (``routes_admin_workflow_ocr_settings`` — same panel as the OCR
images). A run output takes its run's workflow category; an upload takes the STRICTEST
category of the runs that used it (data minimisation), ``unclassified`` when none did.

Never deleted: anything of a run that has an OPEN approval (``approvals.status =
'pending'``) — the approver must still see what they decide on; it expires after the
approval closes. A run output whose run is not in the DB is kept and counted
(``orphans``) — its tenant and category are unknown (degrade-to-resolvable, never guess).

Audit: one ``workflow.artifacts`` row per tenant with deletions (``action: expire``,
counts per area and category — never keys or names). Metric
``agentos_artifact_expired_total{area,category}``. Harness: **Security** (minimisation) ·
**Governance** (retention is audited DATA).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Iterator

from prometheus_client import Counter

from .admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from .data_classes import CATEGORIES, category_of, merge_classes
from .tenant_config_store import get_value, set_value

logger = logging.getLogger(__name__)

AUDIT_EVENT = "workflow.artifacts"
TENANT_ROOT = "tenants"
KEY_PREFIX = "workflow.artifacts.retention_days."
RETENTION_MIN_DAYS, RETENTION_MAX_DAYS = 1, 3650

EXPIRED = Counter("agentos_artifact_expired_total",
                  "Workflow artifacts deleted by the retention sweep", ["area", "category"])


def _seed(category: str) -> Callable[[], int]:
    def resolve() -> int:
        from services.api.config_tunables import get_artifact_retention_days

        return get_artifact_retention_days(category)
    return resolve


CATEGORY_SETTINGS: dict[str, SettingDef] = {
    cat: SettingDef(key=f"{KEY_PREFIX}{cat}", env_key=f"AGENTOS_ARTIFACT_RETENTION_DAYS_"
                    f"{cat.upper()}", kind="int", group="workflow_artifacts",
                    seed_resolver=_seed(cat), minimum=RETENTION_MIN_DAYS,
                    maximum=RETENTION_MAX_DAYS, unit="ngày")
    for cat in CATEGORIES
}


# ── settings (one row shape for every tenant retention setting) ──────────────


def describe_setting(store: Any, tenant_id: str, defn: SettingDef) -> dict[str, Any]:
    """The ``KbSetting``-shaped row of one tenant setting (db | default | invalid)."""
    seed_value = defn.seed_resolver()
    raw = get_value(store, tenant_id, defn.key)
    value, source, stored_raw, error = seed_value, "default", None, None
    if raw is not None:
        try:
            value, source = parse_setting(defn, raw), "db"
        except SettingValueError as exc:
            source, stored_raw, error = "invalid", raw, str(exc)
    return {"key": defn.key, "env_key": defn.env_key, "group": defn.group, "kind": defn.kind,
            "value": value, "source": source, "seed_value": seed_value,
            "seed_source": "default", "read_only": False, "minimum": defn.minimum,
            "maximum": defn.maximum, "min_exclusive": defn.min_exclusive,
            "choices": list(defn.choices), "max_len": None, "unit": defn.unit,
            "stored_raw": stored_raw, "error": error}


def _registry() -> dict[str, SettingDef]:
    from .workflow_ocr import RETENTION_SETTING

    return {RETENTION_SETTING.key: RETENTION_SETTING,
            **{d.key: d for d in CATEGORY_SETTINGS.values()}}


def list_settings(store: Any, tenant_id: str) -> list[dict[str, Any]]:
    """Every retention setting of the panel: OCR images first, then the categories."""
    return [describe_setting(store, tenant_id, d) for d in _registry().values()]


def set_setting(store: Any, tenant_id: str, key: str, value: object,
                registry: dict[str, SettingDef] | None = None) -> tuple[dict, dict]:
    """Validate + store (``None`` removes the override). ``KeyError`` / ``SettingValueError``
    ⇒ nothing written. Returns ``(before, after)`` rows for the audit."""
    defn = (registry or _registry()).get(key)
    if defn is None:
        raise KeyError(key)
    text = "" if value is None else serialize_setting(defn, coerce_setting(defn, value))
    before = describe_setting(store, tenant_id, defn)
    set_value(store, tenant_id, defn.key, text)
    return before, describe_setting(store, tenant_id, defn)


def effective_days(store: Any, tenant_id: str, defn: SettingDef) -> int:
    """A setting's effective day count (an invalid stored row ⇒ the seed, logged)."""
    row = describe_setting(store, tenant_id, defn)
    if row["source"] == "invalid":
        logger.error("retention %s for %s is invalid; using the default", defn.key, tenant_id)
        return int(row["seed_value"])
    return int(row["value"])


def retention_days(store: Any, tenant_id: str, category: str) -> int:
    return effective_days(store, tenant_id, CATEGORY_SETTINGS[category])


# ── object store helpers (shared with workflow_ocr) ──────────────────────────


def list_pages(client: Any, bucket: str, prefix: str,
               delimiter: str | None = None) -> Iterator[dict]:
    token = None
    while True:
        kwargs = {"Bucket": bucket, "Prefix": prefix}
        if delimiter:
            kwargs["Delimiter"] = delimiter
        if token:
            kwargs["ContinuationToken"] = token
        page = client.list_objects_v2(**kwargs)
        yield page
        if not page.get("IsTruncated"):
            return
        token = page.get("NextContinuationToken")


def child_names(client: Any, bucket: str, prefix: str) -> list[str]:
    """Names of the "folders" directly under ``prefix`` (``prefix`` ends with ``/``)."""
    return [p["Prefix"][len(prefix):].rstrip("/") for page in list_pages(client, bucket,
                                                                          prefix, "/")
            for p in page.get("CommonPrefixes") or []]


def objects(client: Any, bucket: str, prefix: str) -> Iterator[dict]:
    for page in list_pages(client, bucket, prefix):
        yield from page.get("Contents") or []


def expired(obj: dict, cutoff: datetime) -> bool:
    modified = obj.get("LastModified")
    return isinstance(modified, datetime) and modified < cutoff


def open_approval_runs(store: Any, run_ids: Iterable[str]) -> set[str]:
    """The runs among ``run_ids`` with an approval still pending."""
    ids = sorted({r for r in run_ids if r})
    if not ids:
        return set()
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT DISTINCT run_id FROM approvals "
                                     "WHERE status = 'pending' AND run_id = ANY(%s)", (ids,))
    return {str(r["run_id"] if isinstance(r, dict) else r[0]) for r in rows}


def _classes(row: Any, a: str, b: str) -> list[str]:
    def as_list(raw: Any) -> list:
        raw = json.loads(raw) if isinstance(raw, str) and raw else raw
        return list(raw) if isinstance(raw, (list, tuple)) else []
    return merge_classes(as_list(row[a]), as_list(row[b]))


_RUN_SQL = ("SELECT r.run_id, r.tenant_id, r.inputs_json::text AS inputs, "
            "w.data_classes AS row_classes, w.definition_json -> 'data_classes' AS def_classes, "
            "EXISTS (SELECT 1 FROM approvals a WHERE a.run_id = r.run_id "
            "AND a.status = 'pending') AS open_approval "
            "FROM runs r JOIN workflows w ON w.id = r.workflow_id ")


def _run_rows(store: Any, where: str, params: tuple) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(conn, _RUN_SQL + where, params)
    keys = ("run_id", "tenant_id", "inputs", "row_classes", "def_classes", "open_approval")
    return [r if isinstance(r, dict) else dict(zip(keys, r)) for r in rows]


def _strictest(categories: Iterable[str]) -> str:
    found = set(categories)
    return next((c for c in CATEGORIES if c in found), "unclassified")


# ── the sweep ────────────────────────────────────────────────────────────────


class _Tally:
    def __init__(self) -> None:
        self.by_tenant: dict[str, dict[str, dict[str, int]]] = {}
        self.kept_for_approval = 0
        self.orphans = 0

    def add(self, tenant: str, area: str, category: str) -> None:
        area_counts = self.by_tenant.setdefault(tenant, {}).setdefault(area, {})
        area_counts[category] = area_counts.get(category, 0) + 1
        EXPIRED.labels(area=area, category=category).inc()


def _sweep_uploads(store, client, bucket, tenant: str, now: datetime, tally: _Tally) -> None:
    prefix = f"{TENANT_ROOT}/{tenant}/uploads/"
    upload_ids = child_names(client, bucket, prefix)
    if not upload_ids:
        return
    rows = _run_rows(store, "WHERE r.tenant_id = %s AND r.inputs_json::text LIKE %s",
                     (tenant, f"%{prefix}%"))
    for upload_id in upload_ids:
        users = [r for r in rows if f"{prefix}{upload_id}/" in (r["inputs"] or "")]
        if any(r["open_approval"] for r in users):
            tally.kept_for_approval += 1
            continue
        category = _strictest(category_of(_classes(r, "row_classes", "def_classes"))
                              for r in users) if users else "unclassified"
        cutoff = now - timedelta(days=retention_days(store, tenant, category))
        for obj in objects(client, bucket, f"{prefix}{upload_id}/"):
            if expired(obj, cutoff):
                client.delete_object(Bucket=bucket, Key=obj["Key"])
                tally.add(tenant, "uploads", category)


def _sweep_runs(store, client, bucket, prefix: str, now: datetime, tally: _Tally,
                tenant: str | None = None) -> None:
    run_ids = child_names(client, bucket, prefix)
    if not run_ids:
        return
    rows = {r["run_id"]: r for r in _run_rows(store, "WHERE r.run_id = ANY(%s)",
                                              (sorted(run_ids),))}
    for run_id in run_ids:
        row = rows.get(run_id)
        if row is None or (tenant is not None and row["tenant_id"] != tenant):
            tally.orphans += 1  # unknown run / foreign prefix ⇒ keep (never guess)
            continue
        if row["open_approval"]:
            tally.kept_for_approval += 1
            continue
        category = category_of(_classes(row, "row_classes", "def_classes"))
        cutoff = now - timedelta(days=retention_days(store, row["tenant_id"], category))
        for obj in objects(client, bucket, f"{prefix}{run_id}/"):
            if expired(obj, cutoff):
                client.delete_object(Bucket=bucket, Key=obj["Key"])
                tally.add(row["tenant_id"], "run_outputs", category)


def expire_artifacts(store: Any, *, now: datetime | None = None, client: Any = None,
                     bucket: str | None = None) -> dict[str, Any]:
    """Delete expired uploads and run outputs (OCR images: :func:`expire_all`). Errors
    propagate (the daily job claims the day first: a failure is visible, not retried)."""
    if client is None:
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()
    if bucket is None:
        from services.api.config import get_s3_bucket

        bucket = get_s3_bucket()
    now = now or datetime.now(timezone.utc)
    tally = _Tally()
    tenants = child_names(client, bucket, f"{TENANT_ROOT}/")
    for tenant in tenants:
        _sweep_uploads(store, client, bucket, tenant, now, tally)
        _sweep_runs(store, client, bucket, f"{TENANT_ROOT}/{tenant}/runs/", now, tally, tenant)
    _sweep_runs(store, client, bucket, "runs/", now, tally)
    for tenant, areas in tally.by_tenant.items():
        store.audit(event_type=AUDIT_EVENT, tenant_id=tenant,
                    payload={"action": "expire", "deleted": areas})
    deleted = {t: sum(sum(c.values()) for c in a.values()) for t, a in tally.by_tenant.items()}
    logger.info("artifact expiry: %d object(s) deleted, %d kept for an open approval, "
                "%d orphan run prefix(es)", sum(deleted.values()), tally.kept_for_approval,
                tally.orphans)
    return {"deleted": deleted, "by_area": tally.by_tenant,
            "kept_for_approval": tally.kept_for_approval, "orphans": tally.orphans}


class RetentionSweepError(RuntimeError):
    """One or more sweeps of :func:`expire_all` failed. ``result`` = what the sweeps that
    DID run recorded, plus ``sweeps`` (per-sweep ``ok`` / ``error: …``) — the daily job
    stores it before re-raising, so deletes that happened are never lost from the record."""

    def __init__(self, result: dict[str, Any], failed: dict[str, BaseException]) -> None:
        super().__init__("retention sweep(s) failed: " + ", ".join(
            f"{name} ({type(exc).__name__}: {exc})" for name, exc in failed.items()))
        self.result, self.failed = result, failed


def expire_all(store: Any, *, now: datetime | None = None, client: Any = None,
               bucket: str | None = None) -> dict[str, Any]:
    """The daily job body: OCR page images, uploads and run outputs, feedback attachments
    (``feedback.retention``, platform-feedback R-16 — the ONE retention path), work-intake
    files, their orphans and idle drafts (``work_intake.retention``, work-intake R-11).

    The sweeps (``feedback_orphans`` = feedback objects with no row, past the R-16
    age bound) run INDEPENDENTLY: one failing never skips the others. Any failure ⇒
    :class:`RetentionSweepError` (carries the partial result) after all of them ran."""
    from .feedback.retention import expire_attachments as expire_feedback_attachments
    from .feedback.retention import expire_orphans as expire_feedback_orphans
    from .work_intake import retention as work_intake
    from .workflow_ocr import expire_page_images

    if client is None:
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()
    if bucket is None:
        from services.api.config import get_s3_bucket

        bucket = get_s3_bucket()
    now = now or datetime.now(timezone.utc)
    kw = {"now": now, "client": client, "bucket": bucket}
    result: dict[str, Any] = {}
    sweeps: dict[str, str] = {}
    failed: dict[str, BaseException] = {}
    for name, sweep in (("ocr", expire_page_images), ("artifacts", expire_artifacts),
                        ("feedback", expire_feedback_attachments),
                        ("feedback_orphans", expire_feedback_orphans),
                        ("work_intake", work_intake.expire_attachments),
                        ("work_intake_orphans", work_intake.expire_orphans),
                        ("work_intake_drafts", work_intake.withdraw_idle_drafts)):
        try:
            out = sweep(store, **kw)
        except Exception as exc:  # noqa: BLE001 — collected, re-raised below (aggregate)
            logger.exception("retention sweep %s failed", name)
            sweeps[name], failed[name] = f"error: {type(exc).__name__}: {exc}", exc
            continue
        sweeps[name] = "ok"
        if name == "ocr":
            result.update(out)
        else:
            result[name] = out
    result["sweeps"] = sweeps
    if failed:
        raise RetentionSweepError(result, failed)
    return result


__all__ = ["AUDIT_EVENT", "CATEGORY_SETTINGS", "RetentionSweepError", "describe_setting", "effective_days",
           "expire_all", "expire_artifacts", "list_settings", "open_approval_runs",
           "retention_days", "set_setting"]
