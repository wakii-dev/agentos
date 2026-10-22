"""v2 row → v3 row, plus the canonical rendering the checksum is taken over.

ONE translation, two consumers
==============================
:func:`translate_row` is used by the writer (:mod:`services.runtime.etl_v2.engine`)
*and* by the verifier (:mod:`services.runtime.etl_v2.reconcile`). That is deliberate:
the reconciliation then answers "is what v3 holds exactly what the ETL intended to
write from v2?", which is the question that detects **row loss, duplication and
in-transit corruption** — the failures ADR-0069 §4.2 requires a checksum for.

What this does NOT prove: that the *mapping itself* is right. A wrong column pair
would be translated consistently on both sides and the checksum would agree. That
layer is covered separately and deterministically — ``naming.verify_plan_against_contract``
against ``contracts/naming-map.json``, the destination CHECK/FK constraints, and the
plan's own tests. Stating the split explicitly because a checksum that is believed to
prove more than it does is worse than no checksum.
"""
from __future__ import annotations

import datetime as _dt
import decimal
import json
from typing import Mapping

from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.schema import NOW_DEFAULT, Column, SchemaError
from services.runtime.etl_v2.spec import UNKNOWN_TIMESTAMP, translate_object_key

#: Prefix for ``select_exprs`` aliases in the source query — kept out of the way of
#: any real v2 column name.
EXPR_ALIAS = "_etl_expr_"

#: Rendering of SQL NULL in a canonical row. A literal marker, so a NULL and the
#: string "None" (or "") can never hash the same. Deliberately NOT a NUL byte:
#: this rendering also builds ``etl_id_map`` keys, and PostgreSQL text columns
#: cannot store 0x00 — a marker that is unstorable half the time is a trap.
NULL_TOKEN = "\x1eNULL\x1e"


class TranslateError(EtlError):
    """A row cannot be translated into something v3 will accept. Fail loud."""


class MissingParentError(EtlError):
    """A foreign key value has no parent row in v3. Fail loud, name what is missing."""


def translate_row(
    spec,
    row: Mapping[str, object],
    *,
    present_src_columns: frozenset[str],
    dst_columns: Mapping[str, Column],
    now: _dt.datetime | None = None,
) -> dict[str, object]:
    """Build the destination row for one source row.

    Order matters and is fixed: required columns → optional columns that the source
    actually has → constants → source-side expressions → enum translation → derived
    id → declared null-fill → destination default for a NOT NULL column. Object-key
    tenant segments are translated right after the enum translation. Each step is
    disjoint by construction (``EntitySpec.__post_init__`` rejects a destination
    column fed from two places), so the result does not depend on dict ordering.
    """
    out: dict[str, object] = {}
    for src_col, dst_col in spec.column_map.items():
        if src_col not in row:
            raise TranslateError(
                f"{spec.entity}: required source column {spec.src_table}.{src_col} "
                f"is missing from the source row"
            )
        out[dst_col] = row[src_col]
    for src_col, dst_col in spec.optional_column_map.items():
        if src_col in present_src_columns:
            out[dst_col] = row.get(src_col)
    out.update(spec.constants)
    for dst_col in spec.select_exprs:
        out[dst_col] = row.get(EXPR_ALIAS + dst_col)
    for dst_col, mapping in spec.value_maps.items():
        if dst_col in out and isinstance(out[dst_col], str) and out[dst_col] in mapping:
            out[dst_col] = mapping[out[dst_col]]
    if spec.transforms:  # TD-1206: one converter, applied where every consumer translates
        from services.runtime.etl_v2.workflow_scope import TRANSFORMS
        for dst_col, name in spec.transforms.items():
            out[dst_col] = TRANSFORMS[name](out.get(dst_col), row)
    for dst_col, segment in spec.object_keys.items():
        if dst_col in out:
            out[dst_col] = translate_object_key(out[dst_col], segment)
    if spec.derived_id:
        out[spec.derived_id.column] = spec.derived_id.derive(row)
    for dst_col, fill in spec.null_fill.items():
        if out.get(dst_col) is None:
            out[dst_col] = fill
    _fill_not_null(spec, out, dst_columns)
    return out


def _fill_not_null(spec, out: dict[str, object], dst_columns) -> None:
    """Replace a NULL destined for a NOT NULL column with that column's default.

    v2 let several columns be NULL that v3 requires (``workflows.description``,
    ``agents.created_at``, ``workflow_versions.changelog`` — all verified by
    introspection). Taking the destination's OWN default is the only substitution
    that invents nothing: it is the value v3 would have used had the column been
    omitted. When there is no usable default the row is refused rather than guessed.

    A ``now()`` default becomes :data:`UNKNOWN_TIMESTAMP`, never the current time —
    see that constant for why a re-runnable job must not put wall-clock values into
    migrated rows.
    """
    for dst_col, value in list(out.items()):
        if value is not None:
            continue
        col = dst_columns.get(dst_col)
        if col is None:
            raise SchemaError(
                f"{spec.entity}: destination {spec.dst_table}.{dst_col} does not "
                f"exist — the plan and the v3 schema disagree"
            )
        if col.generated:
            raise SchemaError(
                f"{spec.entity}: {spec.dst_table}.{dst_col} is a GENERATED column "
                f"and must never be written by the ETL"
            )
        if not col.not_null:
            continue
        default = col.default_value()
        if default is NOW_DEFAULT:
            out[dst_col] = UNKNOWN_TIMESTAMP
        elif default is not None:
            out[dst_col] = default
        else:
            raise TranslateError(
                f"{spec.entity}: {spec.dst_table}.{dst_col} is NOT NULL with no "
                f"usable default, but the source value is NULL. Declare an explicit "
                f"null_fill for it in the plan — the ETL will not invent a value."
            )


def canonical_value(value: object) -> str:
    """Deterministic text for one value, identical for the same logical content.

    Rules chosen so that a value read back from v3 renders exactly like the value the
    ETL wrote: timestamps normalised to UTC microseconds, JSON with sorted keys and
    no insignificant whitespace, Decimal via its exact string, bytes as hex.
    """
    if value is None:
        return NULL_TOKEN
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, _dt.datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=_dt.timezone.utc)
        return moment.astimezone(_dt.timezone.utc).isoformat(timespec="microseconds")
    if isinstance(value, (_dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    if isinstance(value, (int, float, str)):
        return str(value)
    return str(value)


def canonical_row(row: Mapping[str, object], columns: tuple[str, ...]) -> str:
    """One row as a single canonical line, over ``columns`` in the given order."""
    return "\x1f".join(f"{c}={canonical_value(row.get(c))}" for c in columns)


__all__ = [
    "EXPR_ALIAS",
    "MissingParentError",
    "NULL_TOKEN",
    "TranslateError",
    "canonical_row",
    "canonical_value",
    "translate_row",
]
