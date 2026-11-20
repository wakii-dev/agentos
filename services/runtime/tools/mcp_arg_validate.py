"""The hub's schema gate (T-16) — one validator, both directions.

MCP SDK v2 dropped automatic validation, so this is OUR gate on what goes out (tool
arguments) and what comes back (output). ``format`` is an annotation, never checked
(no FormatChecker): a contract may render a date to a system's own layout
(``x-agentos-date-format``, :mod:`.mcp_arg_format`) BEFORE validation, and turning format
checking on would change behaviour for every pack (orchestrator decision, T-2c). A value
shape that must be enforced is declared with ``pattern``.

A READ tool's answer first loses the fields its contract does not declare
(:func:`drop_undeclared`, spec mcp-output-unknown-fields R-1…R-3): an upstream adding a
field is a backward-compatible change and must not stop the run. Everything else — types,
required fields, enums, patterns — is still checked by :func:`validate_schema`.
"""
from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import unquote

import jsonschema
from prometheus_client import Counter
from referencing.exceptions import Unresolvable

logger = logging.getLogger("agentos.runtime.tools.mcp_arg_validate")

#: R-3: fields dropped from a READ tool's answer. Bounded labels only (never a field value).
OUTPUT_DROPPED_FIELDS = Counter(
    "agentos_mcp_output_dropped_fields_total",
    "Undeclared fields dropped from a read tool's answer before the schema check",
    ["server", "tool"],
)

#: Keywords that may sit beside ``$ref`` without changing what the ref validates.
_REF_ANNOTATIONS = frozenset({"$ref", "description", "title", "$comment", "examples",
                              "default", "deprecated", "readOnly", "writeOnly"})
_MAX_REF_HOPS = 32  #: a ``$ref`` chain longer than this is not followed (no pruning there)
_LOG_FIELDS_MAX = 20  #: distinct field paths named in one log line


def _schema_error_text(payload: Any, schema: dict) -> str:
    from .mcp_wire import error_text

    return error_text(payload, schema.get("x-agentos-error-text"))


def validate_schema(payload: Any, schema: dict, *, what: str) -> None:
    """Validate against a stored JSON Schema. The seed loader refuses a tool without
    schemas. Fails loud with ``McpCallError``."""
    from .mcp_client_hub import McpCallError  # the hub owns the error type

    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        # exc.message is the library's own short reason; the path locates the
        # offending field.
        path = "/".join(str(p) for p in exc.absolute_path) or "(gốc)"
        raise McpCallError(
            f"{what} không đạt lược đồ tại {path}: {exc.message}"
            + _schema_error_text(payload, schema), reason="schema",
        ) from exc
    except jsonschema.SchemaError as exc:
        raise McpCallError(
            f"Lược đồ {what} được lưu bị sai: {exc.message}", reason="policy") from exc


def _allows(schema: dict, kind: str) -> bool:
    declared = schema.get("type")
    return declared is None or declared == kind or (isinstance(declared, list)
                                                    and kind in declared)


def _matches(pattern: Any, key: str) -> bool:
    """``patternProperties`` match (search, as JSON Schema does). A pattern Python cannot
    compile counts as a match, so the key is kept — never dropped on a guess."""
    try:
        return re.search(str(pattern), key) is not None
    except re.error:
        return True


def _has_nested_id(node: Any, top: bool = True) -> bool:
    if isinstance(node, dict):
        if not top and "$id" in node:
            return True
        return any(_has_nested_id(v, False) for v in node.values())
    if isinstance(node, list):
        return any(_has_nested_id(v, False) for v in node)
    return False


class _Pruner:
    """One walk of a payload against its schema; collects dropped paths (names only)."""

    def __init__(self, root: dict) -> None:
        self.root = root
        # a nested ``$id`` moves the base a local ref resolves against: refs are then not
        # followed at all rather than followed to a possibly wrong schema
        self.refs_ok = not _has_nested_id(root)
        self.dropped: list[tuple[Any, ...]] = []
        self._validator: Any = None

    def resolve(self, schema: dict) -> dict | None:
        """``schema`` with a local ``$ref`` (``#`` / ``#/…``) followed inside the root.
        ``None`` = do not prune here: a remote or anchor ref, a pointer that resolves to
        nothing, a ref with sibling constraints, a nested ``$id``, or a chain too long."""
        for _ in range(_MAX_REF_HOPS):
            ref = schema.get("$ref")
            if ref is None:
                return schema
            if (not self.refs_ok or not isinstance(ref, str) or not ref.startswith("#")
                    or set(schema) - _REF_ANNOTATIONS):
                return None
            pointer = ref[1:]
            if pointer and not pointer.startswith("/"):
                return None  # an anchor (``#name``), not a pointer
            target: Any = self.root
            for raw in pointer.split("/")[1:]:
                part = unquote(raw).replace("~1", "/").replace("~0", "~")
                if isinstance(target, dict) and part in target:
                    target = target[part]
                elif isinstance(target, list) and part.isdigit() and int(part) < len(target):
                    target = target[int(part)]
                else:
                    return None
            if not isinstance(target, dict):
                return None
            schema = target
        return None

    def is_valid(self, value: Any, branch: dict) -> bool:
        """``value`` against one branch, refs resolved against the ROOT schema."""
        try:
            if self._validator is None:
                self._validator = jsonschema.validators.validator_for(self.root)(self.root)
            return self._validator.evolve(schema=branch).is_valid(value)
        except (jsonschema.SchemaError, Unresolvable):
            return False  # cannot be decided: not a candidate (AD-2 — no guess)

    def prune(self, value: Any, schema: Any, path: tuple[Any, ...]) -> Any:
        if not isinstance(schema, dict):
            return value
        resolved = self.resolve(schema)
        if resolved is None:
            return value
        if isinstance(value, dict) and _allows(resolved, "object"):
            value = self._object(value, resolved, path)
        elif isinstance(value, list) and _allows(resolved, "array"):
            value = self._array(value, resolved, path)
        for keyword in ("anyOf", "oneOf"):
            branches = resolved.get(keyword)
            if isinstance(branches, list) and isinstance(value, (dict, list)):
                value = self._choice(value, branches, path)
        return value

    def _object(self, value: dict, schema: dict, path: tuple[Any, ...]) -> dict:
        props = schema.get("properties")
        props = props if isinstance(props, dict) else {}
        patterns = schema.get("patternProperties")
        patterns = patterns if isinstance(patterns, dict) else {}
        extra = schema.get("additionalProperties")
        out: dict[str, Any] = {}
        for key, item in value.items():
            matching = [sub for pattern, sub in patterns.items() if _matches(pattern, key)]
            if key in props:
                out[key] = item if matching else self.prune(item, props[key], path + (key,))
            elif matching:
                out[key] = (self.prune(item, matching[0], path + (key,))
                            if len(matching) == 1 else item)
            elif extra is False:  # AD-1: only where the contract closes the object
                self.dropped.append(path + (key,))
            else:
                out[key] = self.prune(item, extra, path + (key,))
        return out

    def _array(self, value: list, schema: dict, path: tuple[Any, ...]) -> list:
        prefix, items = schema.get("prefixItems"), schema.get("items")
        out = []
        for index, item in enumerate(value):
            if isinstance(prefix, list):
                sub = prefix[index] if index < len(prefix) else items
            elif isinstance(items, list):  # the draft-4…7 tuple form
                sub = items[index] if index < len(items) else schema.get("additionalItems")
            else:
                sub = items
            out.append(self.prune(item, sub, path + (index,)))
        return out

    def _choice(self, value: Any, branches: list, path: tuple[Any, ...]) -> Any:
        """AD-2: prune by the ONE branch the value fits after pruning; none or several fit
        ⇒ unchanged, and the schema check reports what it reports today."""
        fits = []
        for branch in branches:
            if not isinstance(branch, dict):
                continue
            trial = _Pruner(self.root)
            trial._validator = self._validator
            pruned = trial.prune(value, branch, path)
            if self.is_valid(pruned, branch):
                fits.append((pruned, trial.dropped))
        if len(fits) != 1:
            return value
        pruned, dropped = fits[0]
        self.dropped.extend(dropped)
        return pruned


def prune_undeclared(payload: Any, schema: Any) -> tuple[Any, list[str]]:
    """``(pruned, dropped_paths)``: ``payload`` without the keys an object of ``schema``
    closes with ``additionalProperties: false`` and declares neither in ``properties`` nor
    by ``patternProperties`` (spec mcp-output-unknown-fields R-1, AD-1). Pure: ``payload``
    is never mutated; with nothing to drop it is returned AS IS (same object), otherwise
    the result is a new structure that shares the untouched sub-values.

    Walks ``properties``, ``patternProperties`` (exactly one matching pattern),
    ``additionalProperties`` (a schema), ``items`` / ``prefixItems`` (and the old tuple
    form + ``additionalItems``), and ``anyOf`` / ``oneOf`` — there only by the single branch
    the value fits AFTER pruning; ambiguous ⇒ not pruned (AD-2). ``"type": ["object",
    "null"]`` is an object type. ``$ref``: a local JSON pointer (``#`` / ``#/$defs/…``) is
    followed inside the same schema; a remote or anchor ref, a pointer to nothing, a ref with
    sibling constraints, or a schema carrying a nested ``$id`` is NOT followed and that
    subtree is left unpruned (the check then decides). ``allOf`` / ``if`` / ``not`` /
    ``unevaluatedProperties`` are not walked. Paths are ``/``-joined names and array
    indexes (``shipment/carrierCode``, ``lines/0/x``) — never values."""
    if not isinstance(schema, dict):
        return payload, []
    pruner = _Pruner(schema)
    pruned = pruner.prune(payload, schema, ())
    if not pruner.dropped:
        return payload, []
    return pruned, ["/".join(str(part) for part in path) for path in pruner.dropped]


def drop_undeclared(output: Any, policy: Any) -> Any:
    """A READ tool's answer (``policy`` = its :class:`~.mcp_policy.McpToolPolicy`) without
    the fields its ``output_schema`` does not declare, before :func:`validate_schema`. Each
    drop is logged (server, tool, field paths — never a value) and metered (R-3). A WRITE's
    answer is returned unchanged, so it stays strictly checked (R-2)."""
    if policy.is_write:
        return output
    pruned, dropped = prune_undeclared(output, policy.output_schema)
    if dropped:
        fields = sorted({"/".join("*" if part.isdigit() else part[:64]
                                  for part in path.split("/")) for path in dropped})
        logger.warning(
            "mcp output undeclared fields dropped server=%s tool=%s count=%d fields=%s",
            policy.server_key, policy.tool_name, len(dropped),
            ",".join(fields[:_LOG_FIELDS_MAX]) + (",…" if len(fields) > _LOG_FIELDS_MAX else ""))
        OUTPUT_DROPPED_FIELDS.labels(policy.server_key, policy.tool_name).inc(len(dropped))
    return pruned
