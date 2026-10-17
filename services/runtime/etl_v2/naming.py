"""Read ``contracts/naming-map.json`` — the ONE authority for v2 → v3 names.

The ETL does **not** carry its own copy of the rename table. ``contracts/naming-map.json``
declares itself "Nguồn DUY NHẤT cho mọi codemod/schema/contract" and names T-41 (this
job) as a consumer, with the rule that for DB work the authority order is:

    tables → columns → columns_dropped → enum_values     (map note: "Bảng 'columns' là
    THẨM QUYỀN CAO NHẤT cho DB/DDL/ETL")

So the mapping lives there and is *read* here. :func:`verify_plan_against_contract`
then asserts the ETL plan agrees with it, which is the boundary check that matters:
if someone edits the contract (say ``workflows.status`` stops mapping ``active`` →
``published``) the ETL goes red instead of quietly writing a value the v3 CHECK
constraint rejects — or worse, one it accepts with the wrong meaning.

Note on direction: this file only ever reads v2 → v3. There is no inverse lookup,
because there is no reverse ETL (ADR-0069 §4.3, Alternatives A3).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from services.runtime.etl_v2.errors import EtlError

#: Repo root = four parents up from services/runtime/etl_v2/naming.py
_REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = _REPO_ROOT / "contracts" / "naming-map.json"


class NamingContractError(EtlError):
    """The naming contract is missing, malformed, or disagrees with the ETL plan."""


@lru_cache(maxsize=1)
def load_contract(path: str | None = None) -> dict:
    """Parse the naming map. Cached — it is a build-time constant, not live state."""
    target = Path(path) if path else CONTRACT_PATH
    if not target.is_file():
        raise NamingContractError(
            f"naming map not found at {target}. The ETL derives every v2→v3 table, "
            f"column and enum rename from that contract and refuses to guess."
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise NamingContractError(f"naming map at {target} is not valid JSON: {exc}") from exc
    for section in ("tables", "columns", "enum_values"):
        if not isinstance(data.get(section), dict):
            raise NamingContractError(
                f"naming map at {target} has no usable '{section}' object."
            )
    return data


def dest_table(src_table: str, *, contract: dict | None = None) -> str:
    """v3 table for a v2 table. Unlisted ⇒ unchanged (``tables_unchanged``)."""
    data = contract or load_contract()
    return data["tables"].get(src_table, src_table)


def dest_column(src_table: str, src_column: str, *, contract: dict | None = None) -> str:
    """v3 column for ``src_table.src_column``.

    Looks up the fully-qualified key only. A bare column name is never used as a
    fallback: ``agent_id`` maps to ``worker_id`` on the roster tables and to
    ``skill_id`` on the node tables (map §disambiguation), so a name-only lookup
    would silently pick the wrong one — the exact ambiguity the contract tells
    consumers to resolve per table.
    """
    data = contract or load_contract()
    return data["columns"].get(f"{src_table}.{src_column}", src_column)


def value_map(dst_table: str, dst_column: str, *, contract: dict | None = None) -> dict[str, str]:
    """Enum value translation for a destination column, e.g. ``{'active': 'published'}``.

    Keyed by destination table/column because that is how ``enum_values`` is written
    (``workflows.status``, ``worker_token_budget.level``).
    """
    data = contract or load_contract()
    entry = data["enum_values"].get(f"{dst_table}.{dst_column}")
    if entry is None:
        entry = data["enum_values"].get(dst_table, {})
        if isinstance(entry, dict) and dst_column in entry and isinstance(entry[dst_column], dict):
            return dict(entry[dst_column])
        entry = {}
    return dict(entry) if isinstance(entry, dict) else {}


def dropped_columns(*, contract: dict | None = None) -> frozenset[str]:
    """Fully-qualified v2 columns that must NOT be written to v3 (``columns_dropped``).

    ``agents.archetype`` is the live example: the ETL reads it to derive a job role
    and then deliberately does not carry it onto ``workers`` (OQ-22 / ADR-0058 §6).
    """
    data = contract or load_contract()
    out: set[str] = set()
    for item in data.get("columns_dropped", []) or []:
        if isinstance(item, dict) and item.get("column"):
            out.add(str(item["column"]))
        elif isinstance(item, str):
            out.add(item)
    return frozenset(out)


def verify_plan_against_contract(specs, *, contract: dict | None = None) -> list[str]:
    """Compare the ETL plan with the contract. Returns human-readable mismatches.

    Checked per entity:

    1. ``dst_table`` equals the contract's mapping for ``src_table``;
    2. every mapped column equals the contract's mapping for that table+column;
    3. no column in ``columns_dropped`` is written;
    4. every enum translation the contract declares for a written column is actually
       applied by the plan (a missing one is how ``active`` would reach a v3 CHECK
       that only accepts ``published``).

    A divergence is allowed ONLY where the plan declares a reason —
    ``EntitySpec.contract_overrides`` (per column) or ``contract_table_override``
    (the table). An override that no longer corresponds to a real divergence is
    ALSO reported: a stale exemption is how a gate quietly stops gating.

    Returned as a list rather than raised so the caller can report all drift at once;
    :mod:`services.runtime.etl_v2.job` turns a non-empty list into a hard failure.
    """
    data = contract or load_contract()
    dropped = dropped_columns(contract=data)
    problems: list[str] = []

    for spec in specs:
        expected_table = dest_table(spec.src_table, contract=data)
        table_diverges = spec.dst_table != expected_table
        if table_diverges and not spec.contract_table_override:
            problems.append(
                f"{spec.entity}: plan writes table {spec.dst_table!r} but naming map "
                f"says {spec.src_table!r} → {expected_table!r} (declare "
                f"contract_table_override with a reason if this is intended)"
            )
        elif not table_diverges and spec.contract_table_override:
            problems.append(
                f"{spec.entity}: contract_table_override is declared but the plan "
                f"agrees with the naming map — remove the stale exemption"
            )
        for src_col, dst_col in {**spec.column_map, **spec.optional_column_map}.items():
            qualified = f"{spec.src_table}.{src_col}"
            overridden = src_col in spec.contract_overrides
            if qualified in dropped:
                if not overridden:
                    problems.append(
                        f"{spec.entity}: {qualified} is in columns_dropped but the "
                        f"plan writes it as {dst_col!r}"
                    )
                continue
            expected_col = dest_column(spec.src_table, src_col, contract=data)
            if dst_col != expected_col and not overridden:
                problems.append(
                    f"{spec.entity}: plan maps {qualified} → {dst_col!r} but naming map "
                    f"says → {expected_col!r}"
                )
        written_cols = (set(spec.column_map.values())
                        | set(spec.optional_column_map.values())
                        | set(spec.constants))
        for dst_col in written_cols:
            expected_values = value_map(spec.dst_table, dst_col, contract=data)
            if not expected_values:
                continue
            applied = spec.value_maps.get(dst_col, {})
            missing = {k: v for k, v in expected_values.items() if applied.get(k) != v}
            if missing:
                problems.append(
                    f"{spec.entity}: naming map requires enum translation "
                    f"{spec.dst_table}.{dst_col} {missing} but the plan applies "
                    f"{applied or '{}'}"
                )
        problems.extend(_stale_column_overrides(spec, data, dropped))
    return problems


def _stale_column_overrides(spec, contract: dict, dropped: frozenset[str]) -> list[str]:
    """Column overrides that no longer exempt anything (the gate stopped gating)."""
    out: list[str] = []
    mapped = {**spec.column_map, **spec.optional_column_map}
    for src_col in spec.contract_overrides:
        if src_col not in mapped:
            out.append(
                f"{spec.entity}: contract_overrides names {src_col!r}, which the plan "
                f"does not map — remove the stale exemption"
            )
            continue
        qualified = f"{spec.src_table}.{src_col}"
        diverges = mapped[src_col] != dest_column(
            spec.src_table, src_col, contract=contract
        )
        if not diverges and qualified not in dropped:
            out.append(
                f"{spec.entity}: contract_overrides exempts {qualified} but the plan "
                f"agrees with the naming map — remove the stale exemption"
            )
    return out


__all__ = [
    "CONTRACT_PATH",
    "NamingContractError",
    "dest_column",
    "dest_table",
    "dropped_columns",
    "load_contract",
    "value_map",
    "verify_plan_against_contract",
]
