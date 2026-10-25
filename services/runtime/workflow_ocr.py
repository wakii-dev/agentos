"""Workflow OCR page images: tenant-scoped key, retention setting, daily expiry (factory S2b).

``read_ref`` (document) OCRs an attachment through the KB OCR path, which writes one page
image per OCR'd page and hands the vision tier a presigned url to it. Those images are
copies of a person's documents (a sick-leave certificate), so they:

* live under the run's TENANT prefix, in a workflow area — never the KB prefix::

      tenants/<tenant>/workflow-ocr/<run_id>/<content hash>/page-NNNN.jpg

  (``services.infra.object_key_scope.tenant_key_prefix`` — the one tenant key convention);
* are kept ``workflow.ocr.retention_days`` days (per tenant, default
  :data:`DEFAULT_RETENTION_DAYS` = 30, admin-editable with audit on ``/admin/settings`` →
  ``routes_admin_workflow_ocr_settings``), then deleted by the daily job
  (``triggers.daily_jobs`` → :func:`expire_page_images`);
* every OCR and every expiry is audited as event type :data:`AUDIT_EVENT`
  (``workflow.ocr``) — counts and run ids only, never text or keys of a person.

Harness: **Security** (tenant isolation, retention) · **Governance** (the retention is
audited DATA, not a constant) · **Observability** (audit rows).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from services.infra.object_key_scope import TENANT_KEY_ROOT, tenant_key_prefix

from .admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from .tenant_config_store import get_value, set_value

logger = logging.getLogger(__name__)

AREA = "workflow-ocr"
AUDIT_EVENT = "workflow.ocr"
KEY_RETENTION_DAYS = "workflow.ocr.retention_days"
DEFAULT_RETENTION_DAYS = 30
RETENTION_MIN_DAYS, RETENTION_MAX_DAYS = 1, 365

RETENTION_SETTING = SettingDef(
    key=KEY_RETENTION_DAYS, env_key="", kind="int", group="workflow_ocr",
    seed_resolver=lambda: DEFAULT_RETENTION_DAYS, minimum=RETENTION_MIN_DAYS,
    maximum=RETENTION_MAX_DAYS, unit="ngày")
_OWN = {RETENTION_SETTING.key: RETENTION_SETTING}


def page_key(tenant_id: str, run_id: str, digest: str, page_no: int) -> str:
    """``tenants/<tenant>/workflow-ocr/<run_id>/<digest>/page-NNNN.jpg`` (fail closed on a
    missing / unclean tenant, run id or digest — ``ObjectKeyScopeError``)."""
    prefix = tenant_key_prefix(tenant_id, AREA, run_id or "unscoped", digest)
    return f"{prefix}page-{int(page_no):04d}.jpg"


# ── setting (same row shape as intent_admin_settings / KbSetting) ─────────────


def _describe(store: Any, tenant_id: str, defn: SettingDef) -> dict[str, Any]:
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


def list_settings(store: Any, tenant_id: str) -> list[dict[str, Any]]:
    return [_describe(store, tenant_id, d) for d in _OWN.values()]


def set_setting(store: Any, tenant_id: str, key: str, value: object) -> tuple[dict, dict]:
    """Validate + store (``None`` removes the override). ``KeyError`` / ``SettingValueError``
    ⇒ nothing written. Returns ``(before, after)`` rows for the audit."""
    defn = _OWN.get(key)
    if defn is None:
        raise KeyError(key)
    text = "" if value is None else serialize_setting(defn, coerce_setting(defn, value))
    before = _describe(store, tenant_id, defn)
    set_value(store, tenant_id, defn.key, text)
    return before, _describe(store, tenant_id, defn)


def retention_days(store: Any, tenant_id: str) -> int:
    """The tenant's effective retention (an invalid stored row ⇒ the default, logged)."""
    row = _describe(store, tenant_id, RETENTION_SETTING)
    if row["source"] == "invalid":
        logger.error("workflow ocr retention for %s is invalid; using the default", tenant_id)
    return int(row["value"] if row["source"] != "invalid" else DEFAULT_RETENTION_DAYS)


# ── audit + daily expiry ─────────────────────────────────────────────────────


def audit_ocr(store: Any, *, tenant_id: str, run_id: str | None, pages: int) -> None:
    """One ``workflow.ocr`` row per OCR'd document (no text, no key)."""
    if store is not None and hasattr(store, "audit"):
        store.audit(event_type=AUDIT_EVENT, tenant_id=tenant_id, run_id=run_id or None,
                    payload={"action": "ocr", "pages": int(pages)})


def _list(client: Any, bucket: str, prefix: str, delimiter: str | None = None):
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


def expire_page_images(store: Any, *, now: datetime | None = None,
                       client: Any = None, bucket: str | None = None) -> dict[str, Any]:
    """Delete every workflow OCR page image older than its tenant's retention.

    Tenants are the ``tenants/<t>/`` prefixes present in the bucket; each tenant's
    ``workflow-ocr/`` area is listed and objects with ``LastModified`` before
    ``now - retention`` are deleted. One ``workflow.ocr`` audit row per tenant with
    deletions (``action: expire``, count, retention). Errors propagate (the daily job
    claims the day first, so a failed run is visible, not retried silently)."""
    if client is None:
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()
    if bucket is None:
        from services.api.config import get_s3_bucket

        bucket = get_s3_bucket()
    now = now or datetime.now(timezone.utc)
    deleted: dict[str, int] = {}
    tenants = [p["Prefix"].split("/")[1] for page in _list(client, bucket, f"{TENANT_KEY_ROOT}/", "/")
               for p in page.get("CommonPrefixes") or []]
    for tenant in tenants:
        days = retention_days(store, tenant)
        cutoff = now - timedelta(days=days)
        count = 0
        for page in _list(client, bucket, tenant_key_prefix(tenant, AREA)):
            for obj in page.get("Contents") or []:
                modified = obj.get("LastModified")
                if isinstance(modified, datetime) and modified < cutoff:
                    client.delete_object(Bucket=bucket, Key=obj["Key"])
                    count += 1
        if count:
            deleted[tenant] = count
            store.audit(event_type=AUDIT_EVENT, tenant_id=tenant,
                        payload={"action": "expire", "deleted": count,
                                 "retention_days": days})
    logger.info("workflow ocr expiry: %d image(s) deleted in %d tenant(s)",
                sum(deleted.values()), len(deleted))
    return {"deleted": deleted, "tenants_checked": len(tenants)}


__all__ = ["AREA", "AUDIT_EVENT", "DEFAULT_RETENTION_DAYS", "KEY_RETENTION_DAYS",
           "RETENTION_SETTING", "audit_ocr", "expire_page_images", "list_settings",
           "page_key", "retention_days", "set_setting"]
