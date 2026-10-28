"""Types the ETL plan is written in — kept separate from the plan itself.

Split out of ``plan.py`` for the file-size budget (rules §6.2). This module is the
vocabulary (:class:`EntitySpec`, :class:`DerivedId`) and ``plan.py`` is the data;
there is still exactly one plan and one engine.

Every field here exists because the two real schemas differ in that specific way —
each one was verified by introspecting a migrated v2 database (worktree at commit
``54d9eed``) against a migrated v3 database, not inferred from the DDL text.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
from dataclasses import dataclass, field
from typing import Mapping

#: ADR-0062 §1 as decided by B on 2026-10-22 (TD-1202): "frt và ho là một" — the head
#: office is ONE tenant and its canonical v3 slug is ``frt`` (v3 seeds it as "FRT · Hội
#: sở" and ``fptshop``/``long_chau`` carry ``parent_slug='frt'``). There is no ``ho``
#: tenant in v3: a legacy ``ho`` value folds into ``frt``. Applied to every
#: tenant-bearing column and to ``tenants.slug`` itself (the two rows collapse into one
#: through the upsert). Supersedes the 2026-10-14 direction ``frt → ho``.
TENANT_MERGE: Mapping[str, str] = {"ho": "frt"}

#: The head office: tenant for v2 rows that carry no tenant and are not used by any
#: tenant's workflow (TD-1202 rule (a), see ``tenant_home``). v2 ``departments`` and
#: ``agents`` have no ``tenant_id`` column while v3 requires one, so a value is needed;
#: the head office is the parent of every subsidiary, never a pick between children.
DEFAULT_TENANT = "frt"

#: Value written to a NOT NULL timestamp column whose v3 default is ``now()`` when the
#: v2 row simply does not have the value (``agents.created_at`` and
#: ``workflows.created_at`` / ``updated_at`` are nullable in v2 and NOT NULL in v3).
#:
#: Why a fixed sentinel and not the time of the migration: the ETL must be able to run
#: again. Filling with wall-clock ``now()`` makes the translated row DIFFERENT on every
#: pass, so the upsert rewrites it forever, the row's ``created_at`` drifts later each
#: time, and "re-running changes nothing" stops being true. A constant is deterministic,
#: and it is honest — it says "v2 never recorded this" instead of inventing a plausible
#: date. The runbook lists it as the marker to look for when auditing migrated rows.
UNKNOWN_TIMESTAMP = _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)


def translate_object_key(key: object, tenant_segment: int | None) -> object:
    """Object-store key with its tenant path segment put through ``TENANT_MERGE``.

    ONE function for both sides of R-27: the plan writes the translated key into the
    row, and ``objects`` copies the bytes to that same translated key, so the row can
    never point at a path the copy did not use. Non-string / short keys pass through.
    """
    if tenant_segment is None or not isinstance(key, str):
        return key
    parts = key.split("/")
    if len(parts) <= tenant_segment + 1:
        return key
    parts[tenant_segment] = TENANT_MERGE.get(parts[tenant_segment], parts[tenant_segment])
    return "/".join(parts)


@dataclass(frozen=True)
class DerivedId:
    """A destination PK that v2 does not have, derived deterministically.

    v2 ``departments`` is keyed by ``slug``; v3 ``org_units`` by an opaque ``id``.
    The id is ``prefix + sha1(parts)[:16]``, so a second ETL run derives the *same*
    id and the upsert updates in place instead of inserting a duplicate — idempotency
    comes from the derivation being pure, not from bookkeeping being consulted.
    """

    column: str
    prefix: str
    parts: tuple[str, ...]

    def derive(self, row: Mapping[str, object]) -> str:
        seed = "\x1f".join(str(row.get(p, "")) for p in self.parts)
        return self.prefix + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class EntitySpec:
    """One source table → one destination table."""

    entity: str
    group: str
    src_table: str
    dst_table: str
    #: Destination columns forming the natural key — the ``ON CONFLICT`` target.
    key: tuple[str, ...]
    #: src column → dst column. Required: a missing one aborts the entity.
    column_map: Mapping[str, str] = field(default_factory=dict)
    #: src column → dst column, copied only when the source actually has it. v2 added
    #: columns by migration over time, so a given v2 database may legitimately lack
    #: them; a missing optional column leaves the v3 default in place.
    optional_column_map: Mapping[str, str] = field(default_factory=dict)
    #: dst column → fixed value. For destination columns the source cannot supply.
    constants: Mapping[str, object] = field(default_factory=dict)
    #: dst column → SQL expression evaluated **on the source**, aliased to that
    #: column. Used where v3 requires a value the source table does not hold but a
    #: source *neighbour* does — e.g. v2 ``workflow_versions`` has no ``tenant_id``
    #: while v3 does, so the version inherits its parent workflow's tenant instead of
    #: silently landing in the wrong (blank) tenant. Written by the ETL, never by a
    #: user, so the expression is a trusted constant of the plan — the engine still
    #: binds every *value* as a parameter.
    select_exprs: Mapping[str, str] = field(default_factory=dict)
    #: dst column → {source value: destination value}.
    value_maps: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: dst column → value substituted when the translated value is NULL **and** the
    #: destination column is NOT NULL with no usable default. Declared per entity so
    #: the substitution is visible in review, never invented at runtime.
    null_fill: Mapping[str, object] = field(default_factory=dict)
    derived_id: DerivedId | None = None
    #: Destination ``BIGSERIAL`` PK assigned through ``etl_id_map`` (T-9b): on first
    #: sight a v2 row is adopted by ``unique_keys`` or gets a NEW id from the v3
    #: sequence; later passes look it up. v2 ids are never carried verbatim, so a v3 KB
    #: that already has rows cannot collide (``idmap``).
    serial_pk: str | None = None
    #: Destination TEXT PK holding a random application id (``kbc_…``): kept on first
    #: sight unless v3 already uses it, then a fresh one is minted; mapped like above.
    minted_pk: str | None = None
    #: dst column → entity whose id map rewrites it (a reference to a remapped row).
    id_refs: Mapping[str, str] = field(default_factory=dict)
    #: dst column → (kind column, {kind value: entity}) for ``(subject_kind, subject_id)``.
    poly_refs: Mapping[str, tuple[str, Mapping[str, str]]] = field(default_factory=dict)
    #: dst column → {prefix: entity} for ``"<prefix>:<id>"`` subject tokens.
    token_refs: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: dst column → {json key: entity} for ids inside a JSON list of objects.
    json_refs: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: Two columns the application stores in sorted order (``kb_conflict`` subjects);
    #: re-sorted after their ids are rewritten so v3 lookups still find the row.
    sorted_pair: tuple[str, str] | None = None
    #: Restrict the source rows, e.g. the 90-day shift window. ``%(cutoff)s`` is
    #: bound as a query parameter, never interpolated.
    where: str = ""
    #: Source column carrying the row's last-change time, for the watermark pass
    #: (ADR-0069 §4.1: "lượt đầu dài, lượt chốt ngắn"). Absent ⇒ the entity is always
    #: migrated in full, which is the safe default.
    watermark_column: str = ""
    #: src column → why it legitimately diverges from ``contracts/naming-map.json``.
    #: Only these columns skip the contract check; everything else stays gated.
    contract_overrides: Mapping[str, str] = field(default_factory=dict)
    #: Why this entity writes a destination table the contract does not map
    #: ``src_table`` to. Exists for the single 1→2 projection in the plan (one v2
    #: ``agents`` row becomes a ``workers`` identity AND a ``skills`` node): the
    #: contract models column renames, not table projections. Empty ⇒ the table
    #: mapping is gated like everything else.
    contract_table_override: str = ""
    #: src column → why it is deliberately NOT carried (R-25). Together with the two
    #: maps this must cover every column the source table has: an unlisted column
    #: aborts the run before anything is written (``coverage.check_source_coverage``)
    #: instead of being dropped without a report line.
    dropped_columns: Mapping[str, str] = field(default_factory=dict)
    #: v3 UNIQUE constraints other than ``key`` (columns; NULLs compare equal, as the
    #: ``COALESCE`` expression indexes do). Used by ``ownership`` to adopt a v3 seed
    #: row that IS the same thing, and to fail loud on a same-name/different-id clash.
    unique_keys: tuple[tuple[str, ...], ...] = ()
    #: key column → (dst column, SQL template over ``{v}``) when v3's UNIQUE is on a
    #: GENERATED column computed from it (``kb_entity.name_folded``).
    unique_match: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    #: ``ON CONFLICT`` target SQL when the natural key is only unique through an
    #: expression index (``COALESCE(tenant_id, '')``). Empty ⇒ the ``key`` columns.
    conflict_target: str = ""
    #: dst column holding an object-store key → index of its tenant path segment
    #: (``kb/<tenant>/…`` ⇒ 1), or ``None`` when the key carries no tenant. The
    #: segment is translated by ``TENANT_MERGE`` in the row AND in the copied object.
    object_keys: Mapping[str, int | None] = field(default_factory=dict)
    #: ``(column, value)`` written by ``--retire-missing`` (OQ-10) to a migrated row
    #: whose v2 source row no longer exists. Soft-delete only; never ``DELETE``.
    retire: tuple[str, str] | None = None
    #: Why a vanished v2 row cannot happen for this entity (AD-S4-5): an entity without
    #: ``retire`` MUST declare this reason, so a future entity cannot silently leave
    #: stale rows live (``test_etl_v2_plan`` enforces it for the KB group).
    append_only: str = ""
    #: Source id column of a table WITHOUT a tenant whose v3 tenant is the tenant of
    #: the v2 workflows that use the row (TD-1202). Generates ``select_exprs['tenant_id']``
    #: through ``tenant_home.home_tenant_expr``; rows used by several tenants are listed
    #: in the report. Empty ⇒ not derived.
    tenant_from_usage: str = ""
    #: dst column → name of a function in ``transforms.TRANSFORMS`` applied by
    #: ``translate_row`` after the value maps (TD-1206: the converted definition from the
    #: ONE v2 converter, appended version labels). Only for columns the plan writes.
    transforms: Mapping[str, str] = field(default_factory=dict)
    #: dst column → why v3 refuses the row without a value (kb-doc-faq-lifecycle D-17:
    #: ``kb_category.owner_department_slug``). A source row whose value is NULL / blank,
    #: or whose v2 table lacks the column, is SKIPPED and counted — the ETL never invents
    #: a value — and so is every row whose reference names such a row, transitively
    #: (``required``). Never a raw CHECK violation, never a silent drop.
    required: Mapping[str, str] = field(default_factory=dict)
    notes: str = ""

    @property
    def remap_column(self) -> str | None:
        """The PK column assigned through ``etl_id_map``, if any."""
        return self.serial_pk or self.minted_pk

    @property
    def ref_columns(self) -> tuple[str, ...]:
        """Every destination column rewritten through another row's id map."""
        cols = [*self.id_refs, *self.poly_refs, *self.token_refs, *self.json_refs]
        return tuple(dict.fromkeys(cols))

    @property
    def dst_columns(self) -> tuple[str, ...]:
        """Destination columns this spec writes, de-duplicated, order preserved."""
        cols = list(self.column_map.values()) + list(self.optional_column_map.values())
        cols += list(self.constants) + list(self.select_exprs)
        if self.derived_id:
            cols.append(self.derived_id.column)
        seen: dict[str, None] = {}
        for c in cols:
            seen.setdefault(c, None)
        return tuple(seen)

    def __post_init__(self) -> None:
        """Reject a plan entry that cannot be executed coherently.

        Caught here rather than at write time: a destination column fed from two
        places (say ``constants`` *and* ``optional_column_map``) would make the row
        order-dependent — the silent-wrong class rules §0 forbids.
        """
        if not self.key:
            raise ValueError(f"{self.entity}: natural key is required for the upsert")
        if self.tenant_from_usage:
            from services.runtime.etl_v2.tenant_home import home_tenant_expr
            if "tenant_id" in self.select_exprs:
                raise ValueError(f"{self.entity}: tenant_from_usage and select_exprs both "
                                 "derive tenant_id")
            object.__setattr__(self, "select_exprs", {
                **self.select_exprs, "tenant_id": home_tenant_expr(self.tenant_from_usage)})
        written: dict[str, list[str]] = {}
        for origin, cols in (
            ("column_map", list(self.column_map.values())),
            ("optional_column_map", list(self.optional_column_map.values())),
            ("constants", list(self.constants)),
            ("select_exprs", list(self.select_exprs)),
            ("derived_id", [self.derived_id.column] if self.derived_id else []),
        ):
            for col in cols:
                written.setdefault(col, []).append(origin)
        clashes = {c: o for c, o in written.items() if len(o) > 1}
        if clashes:
            raise ValueError(
                f"{self.entity}: destination column(s) written from more than one "
                f"source, which makes the value order-dependent: {clashes}"
            )
        mapped_src = set(self.column_map) | set(self.optional_column_map)
        both = sorted(set(self.dropped_columns) & mapped_src)
        if both:
            raise ValueError(f"{self.entity}: source column(s) {both} are both mapped and dropped")
        if self.serial_pk and self.minted_pk:
            raise ValueError(f"{self.entity}: serial_pk and minted_pk are exclusive")
        if self.retire and self.append_only:
            raise ValueError(f"{self.entity}: retire and append_only are exclusive")
        named = [*self.object_keys, *([self.retire[0]] if self.retire else []),
                 *self.ref_columns, *(self.sorted_pair or ()), *self.required,
                 *([self.remap_column] if self.remap_column else [])]
        unwritten = [c for c in named if c not in written]
        if unwritten:
            raise ValueError(
                f"{self.entity}: object_keys/retire/refs/required name column(s) "
                f"{unwritten} that the plan never writes"
            )
        if self.transforms:
            from services.runtime.etl_v2.transforms import TRANSFORMS
            bad = {c: n for c, n in self.transforms.items() if c not in written or n not in TRANSFORMS}
            if bad:
                raise ValueError(f"{self.entity}: transforms name an unwritten column or an "
                                 f"unknown transform: {bad}")
        missing_key = [k for k in self.key if k not in written]
        if missing_key:
            raise ValueError(
                f"{self.entity}: natural key column(s) {missing_key} are never "
                f"written, so the upsert would have nothing to conflict on"
            )


__all__ = [
    "DEFAULT_TENANT",
    "TENANT_MERGE",
    "UNKNOWN_TIMESTAMP",
    "DerivedId",
    "EntitySpec",
    "translate_object_key",
]
