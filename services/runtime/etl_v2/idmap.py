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
from services.runtime.etl_v2.ownership import IdCollisionError, key_match_sql
from services.runtime.etl_v2.translate import MissingParentError, canonical_value

MODES = ("write", "dry", "check")
#: Ids shown in one error message before truncation (the count is always exact).
_SHOW = 20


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
    unresolved_refs: dict[str, int] = field(default_factory=dict)

    def add_unresolved(self, column: str, n: int = 1) -> None:
        self.unresolved_refs[column] = self.unresolved_refs.get(column, 0) + n


class IdMaps:
    """Per-pass cache of ``etl_id_map`` plus the ids allocated in this pass.

    Each entity's map is loaded once, lazily; ids allocated or adopted during the pass
    are added in memory and persisted by the job together with the rows (same
    destination transaction), so a failed entity leaves no orphan mapping behind.
    """

    def __init__(self, dst_conn, *, mode: str, specs, pass_entities=frozenset()):
        if mode not in MODES:
            raise ValueError(f"unknown id-map mode {mode!r}")
        self.conn = dst_conn
        self.mode = mode
        self.specs = {s.entity: s for s in specs}
        self.pass_entities = frozenset(pass_entities)
        self._maps: dict[str, dict[str, str]] = {}
        self._unique_seen: dict[str, dict[tuple, str]] = {}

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
        if self.mode == "dry" and (target_entity in self.pass_entities
                                   or target_entity == own_entity):
            return self._provisional(spec, value)
        return _UNRESOLVED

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
        pending: list[tuple[dict, str]] = []
        for row in rows:
            src = canonical_value(row.get(pk))
            dst = self.lookup(spec.entity, src)
            if dst is not None:
                row[pk] = self._typed(spec, dst)
            else:
                pending.append((row, src))
        if not pending:
            return
        if self.mode == "check":
            for row, src in pending:
                row[pk] = self._provisional(spec, row.get(pk))
            return
        adopted = self._adopt(spec, dst_cols, [r for r, _ in pending])
        fresh = []
        for (row, src), dst in zip(pending, adopted):
            if dst is not None:
                stats.adopted += 1
                self._settle(spec, row, src, dst)
            else:
                fresh.append((row, src))
        if not fresh:
            return
        if self.mode == "dry":
            for row, src in fresh:
                row[pk] = self._provisional(spec, row.get(pk))
            return
        # Two rows of one batch with the same natural key (the frt→ho tenant merge)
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

    def _adopt(self, spec, dst_cols, rows: list[dict]) -> list[str | None]:
        """The v3 row each incoming row IS by natural key (seed rows, earlier folds)."""
        out: list[str | None] = [None] * len(rows)
        if not spec.unique_keys:
            return out
        pk = spec.remap_column
        seen = self._unique_seen.get(spec.entity, {})
        for key in spec.unique_keys:
            types = [dst_cols[c].data_type for c in key]
            one = "(" + ", ".join(["CAST(%s AS bigint)"]
                                  + [f"CAST(%s AS {t})" for t in types]) + ")"
            params: list[object] = []
            for i, row in enumerate(rows):
                params.append(i)
                params.extend(row.get(c) for c in key)
            names = ", ".join(["_i", *(f"_c{j}" for j in range(len(key)))])
            match = key_match_sql(spec, key)
            found = self.conn.execute(
                f"SELECT v._i, t.{_q(pk)}::text FROM (VALUES "
                f"{', '.join([one] * len(rows))}) AS v({names}) "
                f"JOIN {_q(spec.dst_table)} t ON {match}", params).fetchall()
            hits = {int(i): dst for i, dst in found}
            owned = set(self._map(spec.entity).values())
            for i, row in enumerate(rows):
                dst = seen.get(_ukey(key, row))
                if dst is None and hits.get(i) is not None:
                    dst = hits[i]
                    if dst in owned:
                        # Held by a row migrated from ANOTHER v2 id in an earlier pass
                        # (v2 renamed one row and reused its key for a new one).
                        # Adopting would merge two v2 rows into one v3 row.
                        raise IdCollisionError(
                            f"{spec.entity}: v2 id {row.get(pk)} has the natural key "
                            f"{list(key)} of v3 row {dst}, which an earlier pass "
                            f"migrated from a different v2 row. Resolve the duplicate "
                            f"in v2 (or retire the v3 row) and re-run.")
                if dst is None:
                    continue
                if out[i] is not None and out[i] != dst:
                    raise IdCollisionError(
                        f"{spec.entity}: v2 id {row.get(pk)} matches v3 row {out[i]} on "
                        f"one natural key and v3 row {dst} on another "
                        f"({list(spec.unique_keys)}). Decide which v3 row it is and "
                        f"retire the other before re-running.")
                out[i] = dst
        return out


class _Unresolved:
    def __repr__(self) -> str:
        return "<unresolved>"


_UNRESOLVED = _Unresolved()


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
    natural key with references already in v3 ids) → self-references.
    """
    stats = stats or ResolveStats()
    if not rows:
        return stats
    own = spec.entity
    plain = {c: e for c, e in spec.id_refs.items() if e != own}
    selfs = {c: e for c, e in spec.id_refs.items() if e == own}
    _resolve_plain(spec, rows, maps, plain, dst_cols, references, stats)
    _resolve_poly(spec, rows, maps, dst_cols, stats)
    _resolve_tokens(spec, rows, maps)
    _resolve_json(spec, rows, maps, stats)
    if spec.sorted_pair:
        a, b = spec.sorted_pair
        for row in rows:
            if row.get(a) is not None and row.get(b) is not None and row[a] > row[b]:
                row[a], row[b] = row[b], row[a]
    if spec.remap_column:
        maps.assign_pk(spec, dst_cols, rows, stats)
    _resolve_plain(spec, rows, maps, selfs, dst_cols, references, stats)
    return stats


def _resolve_plain(spec, rows, maps, refs, dst_cols, references, stats) -> None:
    for column, target in refs.items():
        failed: list[str] = []
        for row in rows:
            if column not in row:
                continue
            value = maps.ref(target, row[column], own_entity=spec.entity)
            if value is _UNRESOLVED and (column in references or dst_cols[column].not_null):
                value = maps.unresolved_hard(target, row[column])
                if value is _UNRESOLVED:
                    failed.append(canonical_value(row[column]))
                    continue
            elif value is _UNRESOLVED:
                stats.add_unresolved(column)
                value = None
            row[column] = value
        if failed:
            _fail(spec, column, target, failed)


def _resolve_poly(spec, rows, maps, dst_cols, stats) -> None:
    for column, (kind_column, targets) in spec.poly_refs.items():
        failed: list[str] = []
        for row in rows:
            target = targets.get(row.get(kind_column))
            if target is None or row.get(column) is None:
                continue
            value = maps.ref(target, row[column], own_entity=spec.entity)
            if value is _UNRESOLVED and dst_cols[column].not_null:
                value = maps.unresolved_hard(target, row[column])
                if value is _UNRESOLVED:
                    failed.append(f"{row.get(kind_column)}:{canonical_value(row[column])}")
                    continue
            elif value is _UNRESOLVED:
                stats.add_unresolved(column)
                value = None
            row[column] = value
        if failed:
            _fail(spec, column, "/".join(sorted(set(targets.values()))), failed)


def _resolve_tokens(spec, rows, maps) -> None:
    """``"<kind>:<digits>"`` subject tokens. An unmapped token fails loud: keeping it
    would name an unrelated v3 row with the same number (silent-wrong)."""
    for column, targets in spec.token_refs.items():
        failed: list[str] = []
        for row in rows:
            token = row.get(column)
            if not isinstance(token, str) or ":" not in token:
                continue
            kind, _, ident = token.partition(":")
            target = targets.get(kind)
            if target is None or not ident.isdigit():
                continue
            value = maps.ref(target, int(ident), own_entity=spec.entity)
            if value is _UNRESOLVED:
                value = maps.unresolved_hard(target, int(ident))
            if value is _UNRESOLVED:
                failed.append(token)
                continue
            row[column] = f"{kind}:{value}"
        if failed:
            _fail(spec, column, "/".join(sorted(set(targets.values()))), failed)


def _resolve_json(spec, rows, maps, stats) -> None:
    """Ids inside a JSON list of objects (``kb_message.citations``). Unmapped ⇒ null."""
    for column, keys in spec.json_refs.items():
        for row in rows:
            items = row.get(column)
            if not isinstance(items, list):
                continue
            out = []
            for item in items:
                if not isinstance(item, dict):
                    out.append(item)
                    continue
                item = dict(item)
                for key, target in keys.items():
                    if item.get(key) is None:
                        continue
                    value = maps.ref(target, item[key], own_entity=spec.entity)
                    if value is _UNRESOLVED:
                        stats.add_unresolved(f"{column}.{key}")
                        value = None
                    item[key] = value
                out.append(item)
            row[column] = out


def _fail(spec, column: str, target: str, values: list[str]) -> None:
    shown = ", ".join(sorted(set(values), key=lambda v: (len(v), v))[:_SHOW])
    raise MissingParentError(
        f"{spec.entity}: {spec.dst_table}.{column} references {target} v2 id(s) that "
        f"were never migrated ({len(values)} row(s): {shown}). Migrate the parent "
        f"first (run its group in the same pass) — the ETL will not keep a v2 id that "
        f"could name an unrelated v3 row."
    )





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
        targets = set(spec.id_refs.values())
        targets |= {e for _, kinds in spec.poly_refs.values() for e in kinds.values()}
        targets |= {e for kinds in spec.token_refs.values() for e in kinds.values()}
        targets |= {e for keys in spec.json_refs.values() for e in keys.values()}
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

__all__ = ["IdMapError", "IdMaps", "MODES", "ResolveStats", "check_plan", "resolve_rows"]
