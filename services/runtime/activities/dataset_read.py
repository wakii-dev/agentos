"""Read a version-resolved period dataset into a raw pandas DataFrame."""
from __future__ import annotations

from datetime import date, datetime
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# NOTE: heavy / non-deterministic deps (pandas, services.api.config, the redactor)
# are imported LAZILY inside the functions that use them — matching the activity
# convention (cf. dataset_persist.py which defers the redactor import too). This
# module is reachable from the Temporal workflow-sandbox import graph
# (activities/__init__ imports every activity; the sandbox validates RunWorkflow),
# and a module-level `import pandas` / `import services.api.config` runs code the
# sandbox forbids — pandas loads numpy ("cannot load module more than once per
# process") and config.py calls `pathlib.Path.home()` at import
# (RestrictedWorkflowAccessError) → RunWorkflow validation fails → worker CrashLoop.
# `from __future__ import annotations` keeps the `pd.DataFrame` hints valid as
# lazy strings without importing pandas.
from . import register
from ._db_read import use_domain_reader_role
from ._db_uow import activity_audit, activity_connection
from .dataset_period import resolve_dataset_period
from .dataset_completeness import expected_dates, incomplete_error

logger = logging.getLogger(__name__)
_VERSION_POLICY = "latest_then_active"
_MASK = "***"


def _resolve_dataset_id(config: dict, runtime_id: str | None) -> str:
    ref = config.get("dataset_ref")
    if not isinstance(ref, dict):
        raise ValueError("dataset_read: config.dataset_ref must be an object")
    mode = ref.get("mode")
    if mode == "upstream":
        if set(ref) != {"mode", "from_step"} or not ref.get("from_step"):
            raise ValueError(
                "dataset_read: upstream dataset_ref requires only mode/from_step"
            )
        if not runtime_id:
            raise ValueError("dataset_read: upstream dataset_id was not resolved by DAG wiring")
        return str(runtime_id)
    if mode == "catalog":
        if set(ref) != {"mode", "dataset_id"} or not ref.get("dataset_id"):
            raise ValueError(
                "dataset_read: catalog dataset_ref requires only mode/dataset_id"
            )
        configured = str(ref["dataset_id"])
        if runtime_id is not None and str(runtime_id) != configured:
            raise ValueError("dataset_read: runtime dataset_id conflicts with catalog selection")
        return configured
    raise ValueError("dataset_read: dataset_ref.mode must be 'upstream' or 'catalog'")


def _resolve_now(ctx: dict, store: Any, connection: Any, timezone_name: str) -> date | datetime:
    supplied = ctx.get("now") or ctx.get("vars", {}).get("now")
    if supplied is None:
        run_id = ctx.get("run_id")
        if not run_id:
            raise ValueError(
                "dataset_read: immutable as-of time is unavailable (no ctx.now or run_id)"
            )
        run = store._fetchone(
            connection,
            "SELECT started_at FROM runs WHERE run_id = ?",
            (run_id,),
        )
        supplied = run.get("started_at") if run else None
        if supplied is None:
            raise ValueError(
                "dataset_read: immutable as-of time is unavailable for the run"
            )
    if not isinstance(supplied, (date, datetime)):
        raise ValueError("dataset_read: immutable as-of time must be a date or datetime")
    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"dataset_read: unknown timezone {timezone_name!r}") from exc
    if isinstance(supplied, datetime):
        return supplied.astimezone(zone) if supplied.tzinfo else supplied.replace(tzinfo=zone)
    return supplied


def _validate_catalog(catalog: dict, tenant: str, dataset_id: str) -> tuple[list[str], dict]:
    if catalog.get("tenant") != tenant:
        raise ValueError(
            f"dataset_read: dataset {dataset_id!r} does not belong to run tenant"
        )
    columns = catalog.get("columns_raw")
    if not isinstance(columns, list) or not columns or not all(
        isinstance(column, str) and column for column in columns
    ):
        raise ValueError("dataset_read: catalog columns_raw is missing or malformed")
    date_map = catalog.get("business_date_map")
    if not isinstance(date_map, dict):
        raise ValueError("dataset_read: catalog business_date_map is malformed")
    return columns, date_map


def _pii_columns(policy: Any, columns: list[str]) -> list[str]:
    from services.runtime.ai.redactor import PolicyRegistry, UnknownPolicyError  # deferred (keep out of workflow sandbox)
    from services.runtime.dataset_pii_policy import complete_dataset_pii_policy

    policy = complete_dataset_pii_policy(policy)
    if policy is None:
        return []
    if not isinstance(policy, dict):
        raise ValueError("dataset_read: catalog pii_policy is malformed — fail-closed")
    pii_columns = policy.get("columns") or []
    if not isinstance(pii_columns, list) or not all(isinstance(c, str) for c in pii_columns):
        raise ValueError("dataset_read: pii_policy.columns must be a list of strings")
    missing = [column for column in pii_columns if column not in columns]
    if missing:
        raise ValueError(
            f"dataset_read: pii_policy columns absent from catalog: {missing}"
        )
    if pii_columns:
        domain, feature = policy.get("domain"), policy.get("feature")
        if not isinstance(domain, str) or not isinstance(feature, str):
            raise ValueError(
                "dataset_read: PII columns require a resolvable domain/feature policy"
            )
        try:
            PolicyRegistry.get_instance().get(domain, feature)
        except UnknownPolicyError as exc:
            raise ValueError(
                "dataset_read: PII redaction policy cannot be resolved — fail-closed"
            ) from exc
    return pii_columns


def _mask_pii(frame: pd.DataFrame, pii_columns: list[str]) -> pd.DataFrame:
    import pandas as pd  # deferred: keep pandas/numpy out of the Temporal workflow sandbox
    masked = frame.copy(deep=True)
    for column in pii_columns:
        values: list[Any] = []
        for value in masked[column].tolist():
            if value is None or (not isinstance(value, (list, dict, set, tuple)) and pd.isna(value)):
                values.append(value)
            elif isinstance(value, (str, int, float, bool, date, datetime)):
                values.append(_MASK)
            else:
                raise ValueError(
                    f"dataset_read: PII column {column!r} contains an unsupported "
                    f"{type(value).__name__} cell — fail-closed"
                )
        masked[column] = values
    return masked


def _to_frame(rows: list[dict], columns: list[str], pii_columns: list[str]) -> pd.DataFrame:
    import pandas as pd  # deferred: keep pandas/numpy out of the Temporal workflow sandbox
    output_columns = [*columns]
    output_columns.extend(
        column for column in ("business_date", "natural_key") if column not in output_columns
    )
    materialized: list[dict] = []
    for row in rows:
        payload = row.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("dataset_read: stored payload is not a JSON object")
        materialized.append({
            **{column: payload.get(column) for column in columns},
            "business_date": row["business_date"],
            "natural_key": row["natural_key"],
        })
    frame = pd.DataFrame(materialized, columns=output_columns)
    return _mask_pii(frame, pii_columns)


@register("dataset_read")
async def dataset_read(
    ctx: dict, *, _step_config: dict | None = None,
    dataset_id: str | None = None, period: str | None = None, **_: Any,
) -> dict:
    """Read latest-then-active rows for one tenant-scoped dataset and period."""
    from services.api.config import settings  # deferred (config.py Path.home() is workflow-sandbox restricted)
    store = ctx["store"]
    config = _step_config or ctx.get("inputs", {}).get("_step_config") or {}
    selected_id = _resolve_dataset_id(config, dataset_id or ctx.get("inputs", {}).get("dataset_id"))
    selected_period = period or config.get("period")
    tenant = ctx.get("vars", {}).get("chain")
    if not tenant or tenant == "default":
        raise ValueError("dataset_read: a non-default run tenant is required")

    with activity_connection(ctx, store) as connection:
        # Resolve the immutable run anchor before assuming domain_reader: the run
        # timestamp is platform metadata in public.runs, outside that role's grant.
        timezone_name = str(config.get("timezone") or "Asia/Ho_Chi_Minh")
        now = _resolve_now(ctx, store, connection, timezone_name)
        use_domain_reader_role(connection, store)
        catalog = store._fetchone(
            connection,
            "SELECT dataset_id, tenant, columns_raw, business_date_map, pii_policy "
            "FROM domain.dataset_catalog WHERE tenant = ? AND dataset_id = ?",
            (tenant, selected_id),
        )
        if not catalog:
            raise ValueError(
                f"dataset_read: dataset_id {selected_id!r} not found in run tenant catalog"
            )
        columns, date_map = _validate_catalog(catalog, tenant, selected_id)
        catalog_timezone = str(date_map.get("timezone") or timezone_name)
        if catalog_timezone != timezone_name:
            now = _resolve_now({"now": now}, store, connection, catalog_timezone)
        start, end = resolve_dataset_period(
            selected_period,
            now,
            max_lookback_days=settings.dataset_read_max_lookback,
        )
        covered_rows = store._fetchall(
            connection,
            "SELECT DISTINCT c.business_date FROM domain.dataset_date_coverage c "
            "JOIN domain.dataset_fetch_runs r ON r.fetch_id = c.fetch_id "
            " AND r.tenant_id = c.tenant_id AND r.dataset_id = c.dataset_id "
            "WHERE c.tenant_id = ? AND c.dataset_id = ? "
            "AND c.business_date BETWEEN ? AND ? AND r.status = 'complete'",
            (tenant, selected_id, start, end),
        )
        covered = {row["business_date"] for row in covered_rows}
        required = expected_dates(start, end)
        missing = [business_date for business_date in required if business_date not in covered]
        pii_columns = [] if missing else _pii_columns(catalog.get("pii_policy"), columns)
        rows = [] if missing else store._fetchall(
            connection,
            "WITH latest AS ("
            " SELECT DISTINCT ON (tenant_id, dataset_id, business_date, natural_key)"
            "        business_date, natural_key, version, status, payload"
            " FROM domain.period_dataset_records"
            " WHERE tenant_id = ? AND dataset_id = ?"
            "   AND business_date BETWEEN ? AND ?"
            " ORDER BY tenant_id, dataset_id, business_date, natural_key, version DESC"
            ") SELECT business_date, natural_key, payload FROM latest"
            " WHERE status = 'active' ORDER BY business_date, natural_key",
            (tenant, selected_id, start, end),
        )
        store._exec(connection, "RESET ROLE")

    actor = ctx.get("initiator") or ctx.get("vars", {}).get("workflow_id") or "workflow_runtime"
    if missing:
        refusal = {
            "dataset_id": selected_id,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "expected_dates_count": len(required),
            "covered_dates_count": len(covered),
            "missing_dates": [value.isoformat() for value in missing],
        }
        activity_audit(
            ctx, store, event_type="dataset.read_refused", run_id=ctx.get("run_id"),
            actor=actor, tenant_id=tenant, payload=refusal,
        )
        raise incomplete_error(selected_id, start, end, missing)

    frame = _to_frame(rows, columns, pii_columns)
    business_dates = sorted({row["business_date"].isoformat() for row in rows})
    receipt = {
        "dataset_id": selected_id,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "rows_read": len(frame),
        "business_dates_present": business_dates,
        "expected_dates_count": len(required),
        "covered_dates_count": len(covered),
        "missing_dates": [],
        "version_policy": _VERSION_POLICY,
        "tenant_id": tenant,
        "run_id": ctx.get("run_id"),
        "redaction_applied": bool(pii_columns),
        "pii_columns": pii_columns,
    }
    activity_audit(
        ctx, store, event_type="dataset.read", run_id=ctx.get("run_id"), actor=actor,
        tenant_id=tenant, payload=receipt,
    )
    if frame.empty:
        logger.info("dataset_read: empty period dataset_id=%s run_id=%s", selected_id, ctx.get("run_id"))
    return {"frame": frame, **receipt}


__all__ = ["dataset_read"]
