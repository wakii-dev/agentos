"""Builder-palette kinds — read FROM the skill-spec validator's own definitions
(sot-closeout A1, §3 Part A — "SoT = the code validator").

The builder palette's operation kinds, acceptance-criterion kinds and runtime step
types are a PLATFORM CONTRACT enforced by the code validator + the runtime DSL.
They are NOT admin config and must NOT be invented into a DB table; instead this
module reads them from their single authoritative source so the API can expose them
and the FE stops hardcoding:

  * ``op_kinds``   — the ``operations[].kind`` enum in
    ``schemas/operation_kinds.schema.json`` (the interpreter is fail-closed on any
    kind outside this set).
  * ``ac_kinds``   — the ``acceptance_criteria[].kind`` enum in
    ``schemas/skill_spec.schema.json``.
  * ``step_types`` — the runtime DSL step vocabulary
    (``ai.builder_copilot.STEP_TYPES``) the graph builder + skill-type config
    schemas consume.

Reading from the schema/code (not a copied literal) means the API can never drift
from what the validator actually enforces.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_SCHEMA_DIR = Path(__file__).parent / "schemas"
_OPERATION_SCHEMA_FILE = _SCHEMA_DIR / "operation_kinds.schema.json"
_SKILL_SCHEMA_FILE = _SCHEMA_DIR / "skill_spec.schema.json"


@lru_cache(maxsize=1)
def _operation_schema() -> dict[str, Any]:
    return json.loads(_OPERATION_SCHEMA_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _skill_schema() -> dict[str, Any]:
    return json.loads(_SKILL_SCHEMA_FILE.read_text(encoding="utf-8"))


def _op_kinds() -> list[str]:
    """The ``operations[].kind`` enum from operation_kinds.schema.json — the single
    source the interpreter is fail-closed against."""
    schema = _operation_schema()
    operation = (schema.get("$defs", {}) or {}).get("operation", {})
    kind = (operation.get("properties", {}) or {}).get("kind", {})
    enum = kind.get("enum")
    if not isinstance(enum, list):
        raise ValueError("operation_kinds.schema.json: $defs.operation.properties.kind.enum missing")
    return list(enum)


def _ac_kinds() -> list[str]:
    """The ``acceptance_criteria[].kind`` enum from skill_spec.schema.json."""
    schema = _skill_schema()
    props = schema.get("properties", {}) or {}
    ac = props.get("acceptance_criteria", {}) or {}
    items = ac.get("items", {}) or {}
    kind = (items.get("properties", {}) or {}).get("kind", {})
    enum = kind.get("enum")
    if not isinstance(enum, list):
        raise ValueError("skill_spec.schema.json: acceptance_criteria.items.properties.kind.enum missing")
    return list(enum)


def _step_types() -> list[str]:
    """The runtime DSL step vocabulary from ai.builder_copilot.STEP_TYPES."""
    from ..ai.builder_copilot import STEP_TYPES
    return list(STEP_TYPES)


def fetch_sources() -> list[str]:
    """Fetch-source ids from the validator schema — their single source of truth."""
    schema = _operation_schema()
    params = (schema.get("$defs", {}) or {}).get("params_fetch", {})
    source = (params.get("properties", {}) or {}).get("source", {})
    enum = source.get("enum")
    if not isinstance(enum, list) or not all(isinstance(v, str) for v in enum):
        raise ValueError("operation_kinds.schema.json: params_fetch.source.enum missing")
    return list(enum)


def builder_kinds() -> dict[str, list[str]]:
    """Return ``{op_kinds, ac_kinds, step_types}`` read from the validator's own
    definitions. This is the API SoT for the builder palette."""
    return {
        "op_kinds": _op_kinds(),
        "ac_kinds": _ac_kinds(),
        "step_types": _step_types(),
        "fetch_sources": fetch_sources(),
    }
