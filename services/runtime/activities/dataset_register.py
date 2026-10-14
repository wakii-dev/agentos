"""dataset_register activity — register-or-get a period dataset (spec DT-2b).

Runs at REAL run time (not trial — trial goes through the interpreter, never dispatches
activities). A separate job that stands BEFORE ``dataset_persist`` in the flow: it
resolves the dataset identity from the REAL fetched frame and hands ``dataset_id`` to
persist.

Identity = ``(tenant, portal, column_signature)`` (spec D-20/D-21):
  * ``column_signature`` — sha256 of the frame's column names, normalized (lowercase +
    trim) and ORDER-SENSITIVE. Computed from the REAL portal file at run time (not a
    config-time sample), so a schema-drift is visible as a signature change.
  * TRÙNG (match) → REUSE the existing ``dataset_id``. The dataset DEFINITION
    (natural_key / business_date map / PII) is taken from the catalog master row — a
    workflow declaring it differently does NOT fork a new dataset (natural_key is an
    ordinary column, not part of the identity).
  * KHÔNG TRÙNG → CREATE ``dataset_id = '<tenant>:<portal>:<uuid>'``, seed ``tenant``
    from run context and store the definition from config.

Race (two runs, same new source, concurrently): the UNIQUE (tenant, portal,
column_signature) constraint + insert-then-get (``ON CONFLICT DO NOTHING`` then SELECT)
guarantee exactly one ``dataset_id``.

The workflow supplies a canonical key when known, otherwise a user-facing source identity
and login URL. The activity resolves those only against the current tenant's portal catalog;
missing, conflicting or ambiguous matches fail loud before any dataset write.
"""
from __future__ import annotations

import json
import hashlib
import logging
import uuid
from urllib.parse import urlparse

from services.runtime.dataset_pii_policy import complete_dataset_pii_policy

from . import register
from ._db_write import safe_ident  # noqa: F401 — reserved for future column checks
from ._db_uow import activity_connection

logger = logging.getLogger(__name__)


def _portal_host(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = urlparse(text if "://" in text else f"https://{text}")
        if parsed.scheme.casefold() not in {"http", "https"}:
            return ""
        return (parsed.hostname or "").rstrip(".").casefold()
    except ValueError:
        return ""


def _resolve_portal_key(store, connection, tenant: str, portal: object,
                        portal_url: object) -> str:
    """Resolve a user-facing source to the tenant's canonical portal key."""
    rows = store._fetchall(
        connection,
        "SELECT source_system, display_name, login_url FROM portal_catalog WHERE tenant_id = ?",
        (tenant,),
    )
    requested = str(portal or "").strip().casefold()
    exact = [row for row in rows if str(row.get("source_system") or "").casefold() == requested]
    if len(exact) == 1:
        return str(exact[0]["source_system"])
    if len(exact) > 1:
        raise ValueError("dataset_register: mã portal khớp nhiều bản ghi; cần chuẩn hóa portal catalog")
    display = [row for row in rows if str(row.get("display_name") or "").strip().casefold() == requested]
    host = _portal_host(portal_url)
    by_host = [row for row in rows if host and _portal_host(row.get("login_url")) == host]
    if len(display) == 1 and len(by_host) == 1:
        if display[0].get("source_system") != by_host[0].get("source_system"):
            raise ValueError(
                "dataset_register: tên nguồn và địa chỉ đăng nhập trỏ tới hai portal khác nhau"
            )
        return str(display[0]["source_system"])
    if len(display) == 1:
        return str(display[0]["source_system"])
    if len(by_host) == 1:
        return str(by_host[0]["source_system"])
    if len(by_host) > 1 or len(display) > 1:
        raise ValueError("dataset_register: nguồn dữ liệu khớp nhiều portal; cần chọn portal cụ thể")
    raise ValueError(
        "dataset_register: nguồn dữ liệu chưa được liên kết với portal đã đăng ký; "
        "hãy cấu hình portal catalog hoặc dạy lại nguồn"
    )


def _column_signature(
    rows: list[dict], schema_columns: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Return (sha256 hex signature, raw column list) for a frame.

    Signature is over the column NAMES, normalized (lowercase + strip) and
    ORDER-SENSITIVE (column order is part of a source's identity). Raises on an empty
    frame — a signature cannot identify a dataset with no columns (fail-loud)."""
    if rows:
        first = rows[0]
        if not isinstance(first, dict):
            raise ValueError(f"dataset_register: row must be a dict, got {type(first).__name__}")
        columns_raw = list(first.keys())
    else:
        columns_raw = list(schema_columns or [])
        if not columns_raw or not all(isinstance(column, str) and column for column in columns_raw):
            raise ValueError(
                "DATASET_SCHEMA_UNAVAILABLE: empty fetch requires server-approved sample columns"
            )
    normalized = [str(c).strip().lower() for c in columns_raw]
    payload = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    sig = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return sig, columns_raw


@register("dataset_register")
async def dataset_register(
    ctx: dict, *, _step_config: dict | None = None, rows=None, portal: str | None = None, **_
) -> dict:
    """Register-or-get a dataset; output ``dataset_id`` for the downstream persist step.

    Args (step.config):
      - portal: required — portal_catalog.source_system this source logs into (A2).
      - natural_key / business_date_field / business_date_param / date_format /
        timezone / pii_policy: dataset DEFINITION, stored on CREATE.

    Args (step.inputs, auto-resolved):
      - rows: required — the REAL fetched frame (list of row dicts).
      - portal: alternative to config.portal (workflow may wire it from the fetch step).

    Returns: {dataset_id, created: bool, portal, column_signature}
    """
    store = ctx["store"]
    if _step_config is None:
        _step_config = ctx.get("inputs", {}).get("_step_config") or {}

    portal = portal or _step_config.get("portal")
    portal_url = _step_config.get("portal_url")
    if (not portal or not str(portal).strip()) and not portal_url:
        raise ValueError(
            "dataset_register: 'portal' is required (portal_catalog.source_system this "
            "source logs into) — wire it from the fetch step's bound source."
        )
    tenant = ctx.get("vars", {}).get("chain")
    if not tenant or tenant == "default":
        raise ValueError(
            "dataset_register: no real tenant in run context (vars.chain) — refusing to "
            "register a dataset under tenant='default'. A production run carries its tenant."
        )

    if not isinstance(rows, list):
        raise ValueError("dataset_register: 'rows' must be a list (the fetched frame)")

    schema_columns = _step_config.get("schema_columns")
    signature, columns_raw = _column_signature(rows, schema_columns)
    normalized_columns = [str(column).strip().lower() for column in columns_raw]
    if len(set(normalized_columns)) != len(normalized_columns):
        raise ValueError("dataset_register: frame has duplicate normalized column names")

    natural_key = _step_config.get("natural_key") or []
    if (not isinstance(natural_key, list) or not natural_key
            or not all(isinstance(column, str) and column in columns_raw for column in natural_key)):
        raise ValueError(
            "dataset_register: natural_key must be a non-empty list of frame columns"
        )
    date_field = _step_config.get("business_date_field")
    date_param = _step_config.get("business_date_param")
    if bool(date_field) == bool(date_param):
        raise ValueError(
            "dataset_register: configure exactly one business_date_field or business_date_param"
        )
    if date_field not in (None, "") and date_field not in columns_raw:
        raise ValueError("dataset_register: business_date_field must be a frame column")
    business_date_map = {
        "field": date_field,
        "param": date_param,
        "format": _step_config.get("date_format"),
        "timezone": _step_config.get("timezone") or "Asia/Ho_Chi_Minh",
    }
    pii_policy = complete_dataset_pii_policy(_step_config.get("pii_policy"))
    if pii_policy is not None:
        pii_columns = pii_policy.get("columns") if isinstance(pii_policy, dict) else None
        if not isinstance(pii_columns, list) or not all(
            isinstance(column, str) and column in columns_raw for column in pii_columns
        ):
            raise ValueError(
                "dataset_register: pii_policy columns must exist in the approved schema"
            )

    with activity_connection(ctx, store) as c:
        portal = _resolve_portal_key(store, c, tenant, portal, portal_url)
        # 1. Try REUSE.
        existing = store._fetchone(
            c,
            "SELECT dataset_id, business_date_map FROM domain.dataset_catalog "
            "WHERE tenant = ? AND portal = ? AND column_signature = ?",
            (tenant, portal, signature),
        )
        if existing:
            dataset_id = existing["dataset_id"]
            logger.info(
                "dataset_register: REUSE dataset_id=%s tenant=%s portal=%s run_id=%s",
                dataset_id, tenant, portal, ctx.get("run_id"),
            )
            return {"dataset_id": dataset_id, "created": False,
                    "portal": portal, "column_signature": signature,
                    "business_date_map": existing["business_date_map"]}

        # 2. CREATE (insert-then-get — race-safe via the UNIQUE identity constraint).
        dataset_id = f"{tenant}:{portal}:{uuid.uuid4().hex}"
        store._exec(
            c,
            "INSERT INTO domain.dataset_catalog "
            "(dataset_id, tenant, portal, column_signature, columns_raw, natural_key, "
            " business_date_map, pii_policy, owner, workflow_id) "
            "VALUES (?, ?, ?, ?, ?::jsonb, ?::jsonb, ?::jsonb, ?::jsonb, ?, ?) "
            "ON CONFLICT (tenant, portal, column_signature) DO NOTHING",
            (
                dataset_id, tenant, portal, signature,
                json.dumps(columns_raw, ensure_ascii=False),
                json.dumps(natural_key, ensure_ascii=False),
                json.dumps(business_date_map, ensure_ascii=False),
                json.dumps(pii_policy, ensure_ascii=False) if pii_policy is not None else None,
                ctx.get("initiator"),
                ctx.get("vars", {}).get("workflow_id"),
            ),
        )
        # Re-select: on a concurrent CREATE, the row that actually won owns the id.
        winner = store._fetchone(
            c,
            "SELECT dataset_id, business_date_map FROM domain.dataset_catalog "
            "WHERE tenant = ? AND portal = ? AND column_signature = ?",
            (tenant, portal, signature),
        )

    if not winner:
        raise RuntimeError(
            "dataset_register: register-or-get failed to resolve a dataset_id after insert "
            "(no row for the identity) — check the dataset_catalog UNIQUE constraint"
        )
    resolved_id = winner["dataset_id"]
    created = resolved_id == dataset_id
    logger.info(
        "dataset_register: %s dataset_id=%s tenant=%s portal=%s run_id=%s",
        "CREATE" if created else "REUSE(race)", resolved_id, tenant, portal, ctx.get("run_id"),
    )
    return {"dataset_id": resolved_id, "created": created,
            "portal": portal, "column_signature": signature,
            "business_date_map": winner["business_date_map"]}
