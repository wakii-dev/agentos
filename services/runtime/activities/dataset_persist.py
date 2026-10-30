"""dataset_persist activity — idempotent, versioned ingest of a frame into the period
dataset store (spec: dataset-persist-activity, implements parent T-2).

Consumes ONE frame + a ``dataset_id`` (from ``dataset_register``), produces ONE receipt
(metadata, never data). Generic — every column semantic comes from the dataset catalog
(resolved by ``dataset_id``); there is NO per-use-case branch.

Write policy (D-6/D-7) — ``version_if_changed``, restatement-safe, via read-modify-write
(NOT ``INSERT … ON CONFLICT``: ``version`` is in the PK so a conflict never fires on a
version bump). Per key, inside ONE transaction:
  * no existing row      → INSERT version=1
  * exists, same payload → no-op (checksum match)
  * exists, changed      → INSERT version=max+1 (prior versions kept)

Invariants:
  * ``rows_in == rows_inserted + rows_updated + rows_noop + rows_deduped``
    (D-10/D-19, asserted).
  * business_date is NEVER the insert clock (D-8) — it comes from a per-row column or
    the batch as-of param.
  * fail-loud: missing/null key, unparseable date, missing catalog → raise (D-10).
  * atomic: all data writes share one transaction (D-11).
"""
from __future__ import annotations

import re
import json
import hashlib
import logging
from collections import Counter
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.relativedelta import relativedelta

from services.runtime.store import _to_pg_json_safe

from . import register
from ._db_write import use_domain_writer_role
from ._db_uow import activity_audit, activity_connection
from .dataset_completeness import expected_dates
from .dataset_coverage_store import (
    begin_fetch, complete_fetch, lock_fetch, mark_fetch_failed,
)
from .dataset_persist_pii import resolve_pii_scope as _resolve_pii_scope

logger = logging.getLogger(__name__)

_KEY_SEP = "\x1f"  # ASCII unit separator — composite natural_key join (B3)
_SOURCE = "portal"  # spec D-3: portal is the only source of truth
#: Advisory-lock namespace for monthly partition DDL (distinct from row-identity keys,
#: which never start with this prefix) — see ``_ensure_month_partition``.
_PARTITION_LOCK_NS = "domain.period_dataset_records:partition:"

# Date-format tokens → strptime directives. Substituted in ONE regex pass (longest tokens
# first in the alternation) so an inserted directive (e.g. '%d') is never re-scanned by a
# shorter token ('d') — a sequential str.replace corrupts '%d'→'%%d'. Deterministic,
# locale-independent. 'MM'=month/'mm'=minute (order in the alternation disambiguates).
_FMT_MAP = {
    "yyyy": "%Y", "MM": "%m", "dd": "%d",
    "HH": "%H", "mm": "%M", "ss": "%S",
    "M": "%m", "d": "%d",
}
_FMT_RE = re.compile("|".join(["yyyy", "MM", "dd", "HH", "mm", "ss", "M", "d"]))


def _canonical_checksum(payload: dict) -> str:
    """sha256 of the payload, canonicalized (sorted keys, stable separators) so
    equal-content rows produce equal checksums regardless of key order (B2)."""
    canon = json.dumps(
        _to_pg_json_safe(payload), sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), default=str, allow_nan=False,
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _natural_key_value(row: dict, key_cols: list[str]) -> str:
    """Join the natural-key column values into one text key (B3). Fail-loud on a
    missing / null / empty key column — never a silent partial key."""
    parts: list[str] = []
    for col in key_cols:
        if col not in row:
            raise ValueError(f"dataset_persist: natural_key column {col!r} absent from row")
        val = _to_pg_json_safe(row[col])
        if (
            val is None
            or (isinstance(val, str) and not val.strip())
        ):
            raise ValueError(f"dataset_persist: natural_key column {col!r} is null/empty")
        parts.append(str(val))
    return _KEY_SEP.join(parts)


def _fmt_to_strptime(fmt: str) -> str:
    """Convert a whitelist date format (dd/MM/yyyy HH:mm:ss …) to a strptime pattern in a
    single regex pass — no re-scan of inserted directives."""
    return _FMT_RE.sub(lambda m: _FMT_MAP[m.group(0)], fmt)


def _parse_business_date(
    value, fmt: str | None, timezone_name: str = "Asia/Ho_Chi_Minh",
) -> date:
    """Parse a date string to a ``date``. With ``fmt`` (whitelist tokens) use it; else
    ISO. Time components are dropped (business_date is day-grained); they stay in the
    payload. Fail-loud on unparseable input."""
    try:
        business_tz = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise ValueError(
            f"dataset_persist: unknown business_date timezone {timezone_name!r}"
        ) from exc
    if isinstance(value, datetime):
        localized = (
            value.replace(tzinfo=business_tz)
            if value.tzinfo is None
            else value.astimezone(business_tz)
        )
        return localized.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        raise ValueError("dataset_persist: empty business_date value")
    try:
        parsed = (
            datetime.strptime(s, _fmt_to_strptime(fmt))
            if fmt
            else datetime.fromisoformat(s)
        )
        localized = (
            parsed.replace(tzinfo=business_tz)
            if parsed.tzinfo is None
            else parsed.astimezone(business_tz)
        )
        return localized.date()
    except ValueError as exc:
        raise ValueError(
            f"dataset_persist: cannot parse business_date {s!r} "
            f"(format={fmt!r}): {exc}"
        ) from exc


def _resolve_business_date(row: dict, bdm: dict, ctx: dict) -> date:
    """Resolve one row's business_date from the catalog's business_date_map:
    (a) per-row column ``field`` OR (b) batch as-of run-input ``param``. Exactly one
    must be configured (D-8)."""
    field = bdm.get("field")
    param = bdm.get("param")
    fmt = bdm.get("format")
    timezone_name = bdm.get("timezone") or "Asia/Ho_Chi_Minh"
    if bool(field) == bool(param):
        raise ValueError(
            "dataset_persist: dataset must configure exactly one business_date field "
            "or param"
        )
    if field:
        if field not in row:
            raise ValueError(f"dataset_persist: business_date_field {field!r} absent from row")
        return _parse_business_date(row[field], fmt, timezone_name)
    if param:
        inputs = ctx.get("inputs", {})
        val = inputs.get(param)
        if val is None and isinstance(inputs.get("_inputs"), dict):
            val = inputs["_inputs"].get(param)
        if val is None:
            raise ValueError(
                f"dataset_persist: business_date_param {param!r} not in run inputs"
            )
        return _parse_business_date(val, fmt, timezone_name)
    raise ValueError(
        "dataset_persist: dataset has neither business_date field nor param configured "
        "(D-8: business_date is mandatory, never the insert clock)"
    )


def _dedupe_in_batch(prepared: list[dict], policy: str) -> list[dict]:
    """Collapse rows sharing the persisted business identity within this batch."""
    def identity(item: dict) -> tuple[date, str]:
        return item["_bd"], item["_nk"]

    if policy == "fail":
        seen: dict[tuple[date, str], int] = {}
        for p in prepared:
            key = identity(p)
            seen[key] = seen.get(key, 0) + 1
        dups = {k: n for k, n in seen.items() if n > 1}
        if dups:
            raise ValueError(
                f"dataset_persist: {len(dups)} natural_key(s) duplicated within the batch "
                f"(dedupe_in_batch='fail'): {sorted(dups)[:5]}"
            )
        return prepared
    if policy in ("keep_first", "keep_last"):
        by_key: dict[tuple[date, str], dict] = {}
        for p in prepared:
            key = identity(p)
            if policy == "keep_first" and key in by_key:
                continue
            by_key[key] = p  # keep_last overwrites; keep_first skips above
        return list(by_key.values())
    raise ValueError(f"dataset_persist: invalid dedupe_in_batch {policy!r}")


@register("dataset_persist")
async def dataset_persist(
    ctx: dict, *, _step_config: dict | None = None, rows=None,
    dataset_id: str | None = None, fetch_envelope: dict | None = None, **_
) -> dict:
    """Persist a frame into domain.period_dataset_records (versioned, idempotent).

    Args (step.inputs): rows (frame), dataset_id (from dataset_register).
    Args (step.config): dedupe_in_batch (natural_key/business_date/pii come from catalog).
    Returns: the receipt (D-12) — metadata only, no data.
    """
    store = ctx["store"]
    if _step_config is None:
        _step_config = ctx.get("inputs", {}).get("_step_config") or {}

    dataset_id = dataset_id or ctx.get("inputs", {}).get("dataset_id")
    if not dataset_id:
        raise ValueError("dataset_persist: 'dataset_id' required (from dataset_register step)")

    if rows is None:
        rows = ctx.get("inputs", {}).get("rows")
    if not isinstance(rows, list):
        raise ValueError(f"dataset_persist: rows must be a list, got {type(rows).__name__}")
    if not isinstance(fetch_envelope, dict):
        raise ValueError(
            "DATASET_FETCH_ENVELOPE_INVALID: dataset_store must provide a server-owned envelope"
        )

    dedupe_policy = _step_config.get("dedupe_in_batch", "fail")

    # ── Resolve the dataset DEFINITION from the catalog (authoritative — D-15/D-21) ──
    with activity_connection(ctx, store) as c:
        cat = store._fetchone(
            c,
            "SELECT tenant, portal, natural_key, business_date_map, pii_policy "
            "FROM domain.dataset_catalog WHERE dataset_id = ?",
            (dataset_id,),
        )
    if not cat:
        raise ValueError(
            f"dataset_persist: dataset_id {dataset_id!r} not in catalog — it must be "
            f"resolved by a dataset_register step before persist."
        )
    tenant = cat["tenant"]
    if not tenant or tenant == "default":
        raise ValueError("dataset_persist: catalog tenant is empty/'default' — refusing to write")
    run_tenant = ctx.get("vars", {}).get("chain")
    if not run_tenant or run_tenant == "default":
        raise ValueError("dataset_persist: no real tenant in run context — refusing to write")
    if run_tenant != tenant:
        raise ValueError(
            f"dataset_persist: run tenant {run_tenant!r} != catalog tenant {tenant!r} "
            f"for dataset {dataset_id!r} — refusing cross-tenant write"
        )
    if (
        fetch_envelope.get("tenant_id") != tenant
        or fetch_envelope.get("dataset_id") != dataset_id
        or fetch_envelope.get("portal") != cat["portal"]
    ):
        raise ValueError(
            "DATASET_FETCH_ENVELOPE_INVALID: envelope does not match the catalog identity"
        )
    key_cols = cat["natural_key"] or []
    if not key_cols:
        raise ValueError(f"dataset_persist: dataset {dataset_id!r} has empty natural_key in catalog")
    bdm = cat["business_date_map"] or {}
    pii_columns = _resolve_pii_scope(cat["pii_policy"], rows)

    written_by = (
        ctx.get("vars", {}).get("workflow_id")
        or ctx.get("initiator")
        or (f"run:{ctx.get('run_id')}" if ctx.get("run_id") else "workflow_runtime")
    )
    run_id = ctx.get("run_id")
    cached = begin_fetch(ctx, store, fetch_envelope)
    if cached is not None:
        return cached
    try:
        receipt = _persist_started_fetch(
            ctx, store, rows=rows, dataset_id=dataset_id, tenant=tenant,
            key_cols=key_cols, bdm=bdm, dedupe_policy=dedupe_policy,
            written_by=written_by, run_id=run_id, pii_columns=pii_columns,
            envelope=fetch_envelope,
        )
    except Exception as exc:
        mark_fetch_failed(
            ctx, store, fetch_envelope["fetch_id"],
            str(exc).split(":", 1)[0] or type(exc).__name__,
        )
        raise
    logger.info(
        "dataset_persist: dataset_id=%s in=%d ins=%d upd=%d noop=%d run_id=%s",
        dataset_id, receipt["rows_in"], receipt["rows_inserted"],
        receipt["rows_updated"], receipt["rows_noop"], run_id,
    )
    return receipt


def _persist_started_fetch(
    ctx, store, *, rows, dataset_id, tenant, key_cols, bdm, dedupe_policy,
    written_by, run_id, pii_columns, envelope,
) -> dict:
    """Write data and immutable daily coverage in one transaction."""
    rows_in = len(rows)
    prepared: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"dataset_persist: row must be a dict, got {type(row).__name__}")
        nk = _natural_key_value(row, key_cols)
        bd = _resolve_business_date(row, bdm, ctx)
        if not envelope["requested_start"] <= bd <= envelope["requested_end"]:
            raise ValueError(
                f"DATASET_ROW_OUTSIDE_FETCH_RANGE: business_date {bd.isoformat()}"
            )
        payload = _to_pg_json_safe(row)
        prepared.append({"_nk": nk, "_bd": bd, "_payload": payload,
                         "_checksum": _canonical_checksum(payload)})

    input_by_date = Counter(item["_bd"] for item in prepared)
    prepared = _dedupe_in_batch(prepared, dedupe_policy)
    kept_by_date = Counter(item["_bd"] for item in prepared)
    deduped_by_date = input_by_date - kept_by_date
    months = {item["_bd"].replace(day=1) for item in prepared}
    with activity_connection(ctx, store) as connection:
        for month_start in sorted(months):
            _ensure_month_partition(store, connection, month_start)

    inserted_by_date: Counter = Counter()
    updated_by_date: Counter = Counter()
    noop_by_date: Counter = Counter()
    with activity_connection(ctx, store) as connection:
        role_set = use_domain_writer_role(connection, store)
        cached = lock_fetch(store, connection, envelope)
        if cached is not None:
            if role_set:
                store._exec(connection, "RESET ROLE")
            return cached
        for item in prepared:
            bd = item["_bd"]
            _lock_version_key(store, connection, tenant, dataset_id, bd, item["_nk"])
            latest = store._fetchone(
                connection,
                "SELECT version, checksum FROM domain.period_dataset_records "
                "WHERE tenant_id = ? AND dataset_id = ? AND business_date = ? "
                "AND natural_key = ? ORDER BY version DESC LIMIT 1 FOR UPDATE",
                (tenant, dataset_id, bd, item["_nk"]),
            )
            if latest is None:
                _insert_version(store, connection, tenant, dataset_id, item, 1, written_by, run_id)
                inserted_by_date[bd] += 1
            elif latest["checksum"] == item["_checksum"]:
                noop_by_date[bd] += 1
            else:
                _insert_version(
                    store, connection, tenant, dataset_id, item,
                    int(latest["version"]) + 1, written_by, run_id,
                )
                updated_by_date[bd] += 1

        daily = []
        for bd in expected_dates(envelope["requested_start"], envelope["requested_end"]):
            daily.append({
                "business_date": bd,
                "rows_fetched": input_by_date[bd],
                "rows_inserted": inserted_by_date[bd],
                "rows_updated": updated_by_date[bd],
                "rows_noop": noop_by_date[bd],
                "rows_deduped": deduped_by_date[bd],
            })
        inserted = sum(inserted_by_date.values())
        updated = sum(updated_by_date.values())
        noop = sum(noop_by_date.values())
        deduped = sum(deduped_by_date.values())
        if rows_in != inserted + updated + noop + deduped:
            raise RuntimeError(
                "dataset_persist: row accounting mismatch — refusing to report success"
            )
        receipt = _receipt(
            dataset_id, rows_in, inserted, updated, noop, deduped, updated,
            sorted({item["_bd"].isoformat() for item in prepared}), run_id,
            pii_columns=pii_columns,
            business_date_range=[
                envelope["requested_start"].isoformat(),
                envelope["requested_end"].isoformat(),
            ],
        )
        receipt.update({
            "fetch_id": envelope["fetch_id"],
            "expected_dates_count": len(daily),
            "covered_dates_count": len(daily),
            "daily_coverage": [
                {**item, "business_date": item["business_date"].isoformat()}
                for item in daily
            ],
        })
        complete_fetch(store, connection, envelope, daily, receipt)
        if role_set:
            store._exec(connection, "RESET ROLE")
        activity_audit(
            ctx, store, connection=connection, event_type="dataset.persist", run_id=run_id,
            actor=written_by, tenant_id=tenant,
            payload={**receipt, "pii_scoped": bool(pii_columns)},
        )
    return receipt


def _lock_version_key(store, c, tenant, dataset_id, business_date, natural_key) -> None:
    """Serialize first insert and later version bumps for one logical row.

    ``FOR UPDATE`` cannot lock a missing row. A transaction-scoped PostgreSQL advisory
    lock closes that gap without adding a separate lock table.
    """
    identity = _KEY_SEP.join(
        (str(tenant), str(dataset_id), business_date.isoformat(), str(natural_key))
    )
    store._fetchone(c, "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))", (identity,))


def _insert_version(store, c, tenant, dataset_id, prepared_row, version, written_by, run_id) -> None:
    store._exec(
        c,
        "INSERT INTO domain.period_dataset_records "
        "(tenant_id, dataset_id, source, business_date, natural_key, version, payload, checksum, written_by, run_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?::jsonb, ?, ?, ?)",
        (
            tenant, dataset_id, _SOURCE, prepared_row["_bd"], prepared_row["_nk"], version,
            json.dumps(
                prepared_row["_payload"], ensure_ascii=False, default=str, allow_nan=False,
            ),
            prepared_row["_checksum"], written_by, run_id,
        ),
    )


def _ensure_month_partition(store, c, month_start: date) -> None:
    """Create the monthly RANGE partition for ``month_start`` if absent. Idempotent
    AND race-safe. Month bounds are code-generated dates (no user input), so the
    interpolated literals are injection-safe.

    ``CREATE TABLE IF NOT EXISTS`` alone is NOT concurrency-safe in PostgreSQL: two
    transactions that both pass the existence check before either commits collide on
    the catalog and the loser fails with DuplicateTable (42P07) — two runs writing the
    first rows of a new month at once would fail one of them (#1618). A transaction-
    scoped advisory lock keyed on the partition name serializes creators; the waiter
    re-checks after the winner commits and sees the table (IF NOT EXISTS → no-op).
    The lock is released at commit of the caller's transaction."""
    end = month_start + relativedelta(months=1)
    name = f"period_dataset_records_{month_start.year:04d}_{month_start.month:02d}"
    store._fetchone(
        c, "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))",
        (f"{_PARTITION_LOCK_NS}{name}",),
    )
    ddl = (
        f"CREATE TABLE IF NOT EXISTS domain.{name} "
        f"PARTITION OF domain.period_dataset_records "
        f"FOR VALUES FROM ('{month_start.isoformat()}') TO ('{end.isoformat()}')"
    )
    store._exec(c, ddl)


def _receipt(dataset_id, rows_in, inserted, updated, noop, deduped, version_bumped,
             partitions_touched, run_id, pii_columns=None, business_date_range=None) -> dict:
    return {
        "dataset_id": dataset_id,
        "rows_in": rows_in,
        "rows_inserted": inserted,
        "rows_updated": updated,
        "rows_noop": noop,
        "rows_deduped": deduped,
        "version_bumped": version_bumped,
        "partitions_touched": partitions_touched,
        "business_date_range": business_date_range or [],
        "pii_columns": pii_columns or [],
        "run_id": run_id,
        "source": _SOURCE,
    }
