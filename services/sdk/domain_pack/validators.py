"""Domain Pack SDK — validators.

Schema validation for templates (against workflow-dsl.v1),
redactor signatures, and RBAC role uniqueness.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import DomainPack

_SCHEMA_PATH = Path("templates/_schema/workflow-dsl.v1.json")


def _load_schema() -> dict[str, Any]:
    if _SCHEMA_PATH.exists():
        return json.loads(_SCHEMA_PATH.read_text())
    return {}


class ValidationError:
    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message

    def __repr__(self) -> str:
        return f"ValidationError({self.field}: {self.message})"


def validate_pack(pack: DomainPack) -> list[ValidationError]:
    """Validate a domain pack. Returns list of errors (empty = valid)."""
    errors: list[ValidationError] = []

    if not pack.name or not pack.name.strip():
        errors.append(ValidationError("name", "name is required"))
    if not pack.version:
        errors.append(ValidationError("version", "version is required"))
    if not pack.vertical:
        errors.append(ValidationError("vertical", "vertical is required"))

    # RBAC role uniqueness
    if len(pack.rbac_roles) != len(set(pack.rbac_roles)):
        errors.append(ValidationError("rbac_roles", "duplicate roles found"))

    # Template validation against DSL schema
    schema = _load_schema()
    if schema:
        for i, tmpl in enumerate(pack.templates):
            tmpl_errors = _validate_template(tmpl, schema)
            for e in tmpl_errors:
                errors.append(ValidationError(f"templates[{i}]", e))

    # Redactor signature check
    if pack.redactor:
        if "patterns" not in pack.redactor and "entity_types" not in pack.redactor:
            errors.append(ValidationError("redactor", "must have 'patterns' or 'entity_types'"))

    return errors


def _validate_template(tmpl: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    """Basic template validation against workflow-dsl.v1 schema."""
    errors = []
    required = schema.get("required", [])
    for field in required:
        if field not in tmpl:
            errors.append(f"missing required field '{field}'")
    # Validate node types if present
    valid_kinds = None
    step_kind_def = schema.get("$defs", {}).get("stepKind", {})
    if "enum" in step_kind_def:
        valid_kinds = set(step_kind_def["enum"])
    if valid_kinds and "nodes" in tmpl:
        for node in tmpl["nodes"]:
            ntype = node.get("type") or (node.get("data", {}).get("stepType"))
            if ntype and ntype not in valid_kinds:
                errors.append(f"invalid step kind '{ntype}'")
    return errors
