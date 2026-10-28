"""Id remapping through ``etl_id_map`` (ADR-0069 §4.1, kb-v2-port T-9b / AD-S1-1 revised).

Why
===
v2 and v3 both create ``kb_*`` rows from their own sequences, so carrying a v2 id
verbatim collides with a row v3 made itself (T-9 found this on v3 local and had to
stop). Every KB entity with its own id therefore goes through the map:

* **first sight** — a v2 row whose natural key (``EntitySpec.unique_keys``) already
  exists in v3 is *adopted* (the natural-key upsert); otherwise it gets a NEW id from
  the v3 sequence (``serial_pk``), or keeps its random text id unless v3 already uses
  it (``minted_pk``, then a fresh one is minted);
* **later passes** — the same v2 id is looked up and lands on the same v3 row, so a
  second pass is a no-op;
* **natural key is the identity** (entities with ``unique_keys``) — a row lands on the
  v3 row holding its natural key: from a vanished v2 id (re-ingest succession) or a live
  one that now carries another key (rename / permutation, incl. cycles); only a live v2
  row with the SAME key is a duplicate and fails loud
  (:mod:`services.runtime.etl_v2.succession`);
* **references** — every column that points at another remapped row is rewritten
  through that entity's map: plain ids (``id_refs``), ``(kind, id)`` pairs
  (``poly_refs``), ``"kind:<id>"`` tokens (``token_refs``) and ids inside a JSON list
  (``json_refs``).

One resolver, three modes, so the writer, the reconciliation and the verifier render
the SAME row (rules §0: one translation, two consumers):

* ``write`` — allocate on first sight; an unmapped reference behind a real FK fails
  loud; an unmapped soft reference (no FK: the target was hard-deleted in v2 or left
  the window) becomes NULL when the column allows it, and is counted;
* ``dry`` — allocate nothing; an unmapped id of an entity this pass writes gets a
  *provisional* value (negative for integers) that can never match a real row;
* ``check`` — read-only lookup after the writes; an unmapped id gets a provisional
  value, so a row that should have moved and did not shows up as a mismatch.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.ownership import IdCollisionError
from services.runtime.etl_v2.ref_resolve import (
    UNRESOLVED as _UNRESOLVED,
)
from services.runtime.etl_v2.ref_resolve import (
    live_rows,
    resolve_json,
    resolve_plain,
    resolve_poly,
    resolve_tokens,
)
from services.runtime.etl_v2.required import (
    affected_entities,
    excluded_at_source,
    mark_required,
)
from services.runtime.etl_v2.succession import alive_at_source, resolve_batch
from services.runtime.etl_v2.translate import canonical_value

MODES = ("write", "dry", "check")
#: ``etl_id_map.src_id`` of a v3 row left without a v2 owner (see ``IdMaps.orphan``).
ORPHAN_PREFIX = "etl-orphaned:"


class IdMapError(EtlError):
    """The id map cannot resolve a row consistently. Fail loud."""


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


@dataclass
class ResolveStats:
    """What resolving one batch did — summed into the entity result."""

    new_ids: int = 0
    adopted: int = 0
    #: v3 rows taken over from a v2 id that no longer exists (re-ingest, succession).
    succeeded: int = 0
    #: live v2 ids re-pointed to the v3 row their natural key names (rename/permutation).
    rekeyed: int = 0
    unresolved_refs: dict[str, int] = field(default_factory=dict)
    #: rows skipped because a non-nullable reference names a row gone from v2.
    dangling: dict[str, int] = field(default_factory=dict)
    #: rows skipped because v3 requires a value v2 lacks, own or a parent's (``required``).
    excluded: dict[str, int] = field(default_factory=dict)

    def add_unresolved(self, column: str, n: int = 1) -> None:
        self.unresolved_refs[column] = self.unresolved_refs.get(column, 0) + n


class IdMaps:
    """Per-pass cache of ``etl_id_map`` plus the ids allocated in this pass.

    Each entity's map is loaded once, lazily; ids allocated or adopted during the pass
    are added in memory and persisted by the job together with the rows (same
    destination transaction), so a failed entity leaves no orphan mapping behind.
    """

    def __init__(self, dst_conn, *, mode: str, specs, pass_entities=frozenset(),
                 src_conn=None, collect: bool = False):
        if mode not in MODES:
            raise ValueError(f"unknown id-map mode {mode!r}")
        self.conn = dst_conn
        #: read-only v2 connection — tells a vanished owner from a live duplicate.
        self.src_conn = src_conn
        #: dry run: every collision is gathered; the job fails ONCE at the end (§13.3).
        self.collected: list[str] | None = [] if (collect and mode == "dry") else None
        self.mode = mode
        self.specs = {s.entity: s for s in specs}
        self._affected = affected_entities(self.specs)
        self.pass_entities = frozenset(pass_entities)
        self._maps: dict[str, dict[str, str]] = {}
        self._unique_seen: dict[str, dict[tuple, str]] = {}
        #: entities whose live v2 ids changed v3 row this pass (job: re-read referrers).
        self.rekeyed: set[str] = set()
        #: v2 ids READ this pass per entity: a dry run only gives a provisional value to
        #: a reference the write pass would also resolve (no dry/write divergence).
        self._read: dict[str, set[str]] = {}

    # ── map access ───────────────────────────────────────────────────────────
    def _map(self, entity: str) -> dict[str, str]:
        if entity not in self._maps:
            present = self.conn.execute(
                "SELECT to_regclass('etl_id_map') IS NOT NULL").fetchone()[0]
            rows = self.conn.execute(
                "SELECT src_id, dst_id FROM etl_id_map WHERE entity = %s", (entity,)
            ).fetchall() if present else []
            self._maps[entity] = {r[0]: r[1] for r in rows}
        return self._maps[entity]

    def lookup(self, entity: str, src_id: str) -> str | None:
        return self._map(entity).get(src_id)

    def _put(self, entity: str, src_id: str, dst_id: str) -> None:
        self._map(entity)[src_id] = dst_id

    def owners(self, entity: str) -> dict[str, set[str]]:
        """v3 id → the v2 ids mapped onto it."""
        out: dict[str, set[str]] = {}
        for src, dst in self._map(entity).items():
            out.setdefault(dst, set()).add(src)
        return out

    def collision(self, exc: IdCollisionError) -> None:
        """Raise ``exc`` — or, in a collecting dry run, record it and carry on."""
        if self.collected is None:
            raise exc
        self.collected.append(str(exc))

    def orphan(self, entity: str, dst_id: str) -> None:
        """A v3 row whose last v2 owner moved away gets a mapping no v2 id matches, so it
        is reported missing at source (``--retire-missing`` retires it), never silent."""
        src = f"{ORPHAN_PREFIX}{dst_id}"
        self._put(entity, src, dst_id)
        if self.mode == "write":
            self.conn.execute("INSERT INTO etl_id_map (entity, src_id, dst_id) "
                              "VALUES (%s, %s, %s) ON CONFLICT (entity, src_id) DO NOTHING",
                              (entity, src, dst_id))

    def forget(self, entity: str, src_ids: set[str]) -> None:
        """Drop stale mappings (succession). ``write`` also deletes them from
        ``etl_id_map`` in the entity's destination transaction; ``dry`` only in memory."""
        mapping = self._map(entity)
        for src in src_ids:
            mapping.pop(src, None)
        if self.mode == "write" and src_ids:
            self.conn.execute("DELETE FROM etl_id_map WHERE entity = %s AND src_id = ANY(%s)",
                              (entity, sorted(src_ids)))

    def _target(self, entity: str):
        spec = self.specs.get(entity)
        if spec is None or not spec.remap_column:
            raise IdMapError(f"reference to {entity!r}, which is not a remapped entity "
                             f"of the plan")
        return spec

    @staticmethod
    def _typed(spec, dst_id: str):
        return int(dst_id) if spec.serial_pk else dst_id

    def _provisional(self, spec, value):
        """A value that cannot be a real destination row (dry run / unmapped check)."""
        if spec.serial_pk:
            return -abs(int(value)) if str(value).lstrip("-").isdigit() else None
        return f"etl-provisional:{value}"

    # ── references ───────────────────────────────────────────────────────────
    def ref(self, target_entity: str, value, *, own_entity: str):
        """Destination value for a reference, or ``_UNRESOLVED``."""
        if value is None:
            return None
        spec = self._target(target_entity)
        src = canonical_value(value)
        dst = self.lookup(target_entity, src)
        if dst is not None:
            return self._typed(spec, dst)
        if self.mode == "write" and target_entity == own_entity and spec.serial_pk:
            # Forward self-reference (a document superseding a later id): allocate the
            # target's id now; the row itself picks it up when it arrives.
            new = self._allocate(spec, 1)[0]
            self._put(target_entity, src, str(new))
            return new
        if self.mode == "dry" and (target_entity == own_entity
                                   or src in self._read.get(target_entity, ())):
            return self._provisional(spec, value)
        return _UNRESOLVED

    def dangling(self, target_entity: str, values: set[str]) -> set[str]:
        """Which of ``values`` (v2 ids of ``target_entity``) no longer exist in v2.
        Empty without a source connection: nothing is ever presumed gone."""
        if self.src_conn is None or not values:
            return set()
        spec = self._target(target_entity)
        return set(values) - alive_at_source(self.src_conn, spec, set(values))

    def excluded(self, target_entity: str, values: set[str]) -> set[str]:
        """Which of ``values`` (v2 ids of ``target_entity``) a v3 requirement skips,
        own or inherited (``required``). Empty without a source connection."""
        if self.src_conn is None or not values:
            return set()
        return excluded_at_source(self.src_conn, self.specs, target_entity, set(values),
                                  self._affected)

    def unresolved_hard(self, target_entity: str, value):
        """An unmapped reference that must not be NULLed: provisional in ``check``
        mode (the row then mismatches), ``_UNRESOLVED`` (⇒ fail loud) otherwise."""
        if self.mode == "check":
            return self._provisional(self._target(target_entity), value)
        return _UNRESOLVED

    # ── own primary key ──────────────────────────────────────────────────────
    def _allocate(self, spec, n: int) -> list[int]:
        seq = self.conn.execute("SELECT pg_get_serial_sequence(%s, %s)",
                                (spec.dst_table, spec.serial_pk)).fetchone()[0]
        if not seq:
            raise IdMapError(f"{spec.entity}: {spec.dst_table}.{spec.serial_pk} has no "
                             f"sequence to allocate new ids from")
        rows = self.conn.execute("SELECT nextval(%s) FROM generate_series(1, %s)",
                                 (seq, n)).fetchall()
        return [int(r[0]) for r in rows]

    def assign_pk(self, spec, dst_cols, rows: list[dict], stats: ResolveStats) -> None:
        """Replace each row's v2 id with its v3 id (lookup → adopt → allocate/mint)."""
        pk = spec.remap_column
        srcs = [canonical_value(row.get(pk)) for row in rows]
        self._read.setdefault(spec.entity, set()).update(srcs)
        if self.mode == "check" or not spec.unique_keys:
            final = {src: self.lookup(spec.entity, src) for src in srcs}
        else:  # natural key is the identity (succession · rename · permutation)
            final, outcome = resolve_batch(self, spec, dst_cols, rows, srcs,
                                           self._unique_seen.get(spec.entity, {}), _ukey)
            for src in srcs:
                kind = outcome.get(src)
                if kind:
                    setattr(stats, kind, getattr(stats, kind) + 1)
            if any(outcome.get(src) == "rekeyed" for src in srcs):
                self.rekeyed.add(spec.entity)
        fresh = []
        for row, src in zip(rows, srcs):
            dst = final.get(src)
            if dst is not None:
                self._settle(spec, row, src, dst)
            elif self.mode == "check":
                row[pk] = self._provisional(spec, row.get(pk))
            else:
                fresh.append((row, src))
        if not fresh:
            return
        if self.mode == "dry":
            for row, src in fresh:
                row[pk] = self._provisional(spec, row.get(pk))
            return
        # Two rows of one batch with the same natural key (the ho→frt tenant merge)
        # are ONE v3 row: the second reuses the first's new id.
        leaders: list[tuple[dict, str]] = []
        followers: list[tuple[dict, str, int]] = []
        first_of: dict[tuple, int] = {}
        for row, src in fresh:
            hit = next((first_of[(k, _ukey(k, row))] for k in spec.unique_keys
                        if (k, _ukey(k, row)) in first_of), None)
            if hit is None:
                for k in spec.unique_keys:
                    first_of[(k, _ukey(k, row))] = len(leaders)
                leaders.append((row, src))
            else:
                followers.append((row, src, hit))
        if spec.serial_pk:
            dsts = [str(n) for n in self._allocate(spec, len(leaders))]
        else:
            taken = self._text_ids_taken(spec, [src for _, src in leaders])
            dsts = [_mint(src) if src in taken else src for _, src in leaders]
        for (row, src), dst in zip(leaders, dsts):
            stats.new_ids += 1
            self._settle(spec, row, src, dst)
        for row, src, leader in followers:
            self._settle(spec, row, src, dsts[leader])

    def _settle(self, spec, row, src: str, dst: str) -> None:
        self._put(spec.entity, src, dst)
        row[spec.remap_column] = self._typed(spec, dst)
        for key in spec.unique_keys:
            self._unique_seen.setdefault(spec.entity, {})[_ukey(key, row)] = dst

    def _text_ids_taken(self, spec, ids: list[str]) -> set[str]:
        col = spec.remap_column
        rows = self.conn.execute(
            f"SELECT {_q(col)}::text FROM {_q(spec.dst_table)} WHERE {_q(col)}::text = ANY(%s)",
            (ids,)).fetchall()
        return {r[0] for r in rows}

def _ukey(key: tuple[str, ...], row: dict) -> tuple:
    return tuple(canonical_value(row.get(c)) for c in key)


def _mint(src: str) -> str:
    """A fresh text id in the application's own shape (``<prefix>_<hex12>``)."""
    from services.runtime.ai.kb_answer_store import new_id

    prefix = src.split("_", 1)[0] if "_" in src else "etl"
    return new_id(prefix)


def resolve_rows(spec, rows: list[dict], maps: IdMaps, *, dst_cols, references,
                 stats: ResolveStats | None = None) -> ResolveStats:
    """Rewrite one batch of translated rows into v3 ids, in place.

    Order: references to OTHER entities → own primary key (adoption compares the
    natural key with references already in v3 ids) → self-references. Rows marked
    ``ref_resolve.DANGLING`` stay in ``rows``; every caller filters with ``live_rows``.
    """
    stats = stats or ResolveStats()
    if not rows:
        return stats
    mark_required(spec, rows, stats)  # v3 needs a value v2 lacks: skipped, counted
    own = spec.entity
    plain = {c: e for c, e in spec.id_refs.items() if e != own}
    selfs = {c: e for c, e in spec.id_refs.items() if e == own}
    resolve_plain(spec, rows, maps, plain, dst_cols, references, stats)
    resolve_poly(spec, rows, maps, dst_cols, stats)
    resolve_tokens(spec, rows, maps, stats)
    resolve_json(spec, rows, maps, stats)
    # A row whose parent no longer exists in v2 is skipped by every consumer.
    live = live_rows(rows)
    if spec.sorted_pair:
        a, b = spec.sorted_pair
        for row in live:
            if row.get(a) is not None and row.get(b) is not None and row[a] > row[b]:
                row[a], row[b] = row[b], row[a]
    if spec.remap_column and live:  # a batch can be all-skipped (``required``)
        maps.assign_pk(spec, dst_cols, live, stats)
    resolve_plain(spec, live, maps, selfs, dst_cols, references, stats)
    return stats


def ref_targets(spec) -> set[str]:
    """Every remapped entity ``spec`` references (plain, poly, token, JSON)."""
    targets = set(spec.id_refs.values())
    targets |= {e for _, kinds in spec.poly_refs.values() for e in kinds.values()}
    targets |= {e for kinds in spec.token_refs.values() for e in kinds.values()}
    return targets | {e for keys in spec.json_refs.values() for e in keys.values()}


def check_plan(specs, dst_conn=None) -> None:
    """Refuse a plan whose references cannot be resolved, before anything moves.

    1. every reference names a remapped entity planned EARLIER in this pass (or the
       entity itself), so its map is complete when the reference is rewritten;
    2. with ``dst_conn``: every v3 foreign key whose parent table is a remapped
       entity's table is declared in ``id_refs`` — an undeclared one would carry a v2
       id onto an unrelated v3 row (silent-wrong), so it stops the pass instead.
    """
    from services.runtime.etl_v2 import schema as sch

    order = {s.entity: i for i, s in enumerate(specs)}
    remapped = {s.dst_table: s.entity for s in specs if s.remap_column}
    problems: list[str] = []
    for i, spec in enumerate(specs):
        targets = ref_targets(spec)
        for target in sorted(targets):
            if target not in order or order[target] > i:
                problems.append(f"{spec.entity}: references {target}, which this pass "
                                f"does not migrate before it")
            elif target not in remapped.values():
                problems.append(f"{spec.entity}: references {target}, which is not "
                                f"remapped (no serial_pk/minted_pk)")
        if dst_conn is None:
            continue
        for column, (parent, _col) in sch.foreign_keys(dst_conn, spec.dst_table).items():
            if parent in remapped and column not in spec.id_refs:
                problems.append(f"{spec.entity}: {spec.dst_table}.{column} → {parent} is "
                                f"a v3 foreign key the plan does not rewrite (id_refs)")
    if problems:
        raise IdMapError("ETL plan cannot remap ids consistently:\n  - "
                         + "\n  - ".join(problems))

__all__ = ["IdMapError", "IdMaps", "MODES", "ResolveStats", "check_plan", "ref_targets",
           "resolve_rows"]
