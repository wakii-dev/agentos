"""Agent-spec path editing for chat directives (G5).

Lets a chat directive edit a *generated agent_spec* (not just a graph node's
``config_draft``). The ``update_config`` operation's ``path`` addresses a key
inside the spec, with list items addressable by **numeric index** or by **id**:

    operations[op_merge].params.dedupe_key   # list item by op id
    operations[1].params.rules[0].predicate  # list item by numeric index
    acceptance_criteria[AC-3].expect         # list item by criterion id
    inputs[0].constraint                     # list item by numeric index

Edits are applied to a deep copy, then re-validated with ``validate_agent_spec``
(fail-closed): an edit that makes the spec invalid is REJECTED — the broken spec
is never returned or persisted. Pure functions, no I/O, no LLM calls.
"""
from __future__ import annotations

import copy
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# A path segment is `key` optionally followed by one or more `[selector]` parts.
_SPEC_SEG_RE = re.compile(r"([^.\[\]]+)((?:\[[^\]]*\])*)")
_SPEC_SELECTOR_RE = re.compile(r"\[([^\]]*)\]")
_INT_RE = re.compile(r"-?\d+")


class SpecPathError(ValueError):
    """Raised when an agent_spec path cannot be resolved against the spec."""


_MISSING = object()


def _tokenize_spec_path(path: str) -> list[str | int]:
    """Tokenize a spec path into key strings and list selectors.

    A numeric selector (``[0]``) yields an int (index addressing). A non-numeric
    selector (``[op_merge]``) yields a string (id addressing). Bare keys yield
    strings.
    """
    if not path or not path.strip():
        raise SpecPathError("empty spec path")
    tokens: list[str | int] = []
    for seg in path.strip().split("."):
        seg = seg.strip()
        if not seg:
            raise SpecPathError(f"malformed spec path (empty segment): {path!r}")
        m = _SPEC_SEG_RE.fullmatch(seg)
        if not m:
            raise SpecPathError(f"malformed spec path segment: {seg!r}")
        key, selectors = m.group(1), m.group(2)
        tokens.append(key)
        for sel in _SPEC_SELECTOR_RE.findall(selectors):
            sel = sel.strip()
            if sel == "":
                raise SpecPathError(f"empty selector in spec path: {seg!r}")
            tokens.append(int(sel) if _INT_RE.fullmatch(sel) else sel)
    return tokens


# The id field used to address a list item depends on the list. For the known
# agent_spec collections we know the id key; otherwise we fall back to id/name.
_LIST_ID_KEYS: dict[str, str] = {
    "inputs": "name",
    "outputs": "name",
    "operations": "id",
    "acceptance_criteria": "id",
    "rules": "type",
    "checks": "id",
}


def _resolve_list_index(container: list, selector: str | int, list_key: str | None) -> int:
    """Resolve a list selector (int index or string id) to a concrete index."""
    if isinstance(selector, int):
        idx = selector if selector >= 0 else len(container) + selector
        if not 0 <= idx < len(container):
            raise SpecPathError(f"list index {selector} out of range (len={len(container)})")
        return idx
    # String selector → match by the list's id field (known key first, then id/name).
    id_keys: list[str] = []
    if list_key and list_key in _LIST_ID_KEYS:
        id_keys.append(_LIST_ID_KEYS[list_key])
    id_keys += ["id", "name"]
    for i, item in enumerate(container):
        if isinstance(item, dict):
            for k in id_keys:
                if item.get(k) == selector:
                    return i
    raise SpecPathError(f"no list item with id {selector!r} (searched {id_keys})")


def _set_spec_path(spec: dict, tokens: list[str | int], value: Any) -> Any:
    """Set ``value`` at the location addressed by ``tokens`` in ``spec`` (mutates).

    Returns the previous value (or the ``_MISSING`` sentinel if the leaf did not
    exist). Raises :class:`SpecPathError` for any unresolvable segment — we never
    auto-create intermediate containers on a spec (unlike graph config), because
    a typo'd path must fail loudly rather than silently corrupt the spec shape.
    """
    if not tokens:
        raise SpecPathError("empty spec path tokens")

    cursor: Any = spec
    last_list_key: str | None = None
    # Walk all but the final token to reach the parent container.
    for depth, tok in enumerate(tokens[:-1]):
        if isinstance(tok, int) or isinstance(cursor, list):
            if not isinstance(cursor, list):
                raise SpecPathError(f"selector [{tok}] applied to non-list at depth {depth}")
            cursor = cursor[_resolve_list_index(cursor, tok, last_list_key)]
        else:
            if not isinstance(cursor, dict):
                raise SpecPathError(f"key {tok!r} applied to non-dict at depth {depth}")
            if tok not in cursor:
                raise SpecPathError(f"key {tok!r} not found at depth {depth}")
            last_list_key = tok if isinstance(cursor[tok], list) else None
            cursor = cursor[tok]

    leaf = tokens[-1]
    if isinstance(leaf, int) or isinstance(cursor, list):
        if not isinstance(cursor, list):
            raise SpecPathError(f"selector [{leaf}] applied to non-list leaf")
        idx = _resolve_list_index(cursor, leaf, last_list_key)
        prev = cursor[idx]
        cursor[idx] = value
        return prev
    if not isinstance(cursor, dict):
        raise SpecPathError(f"key {leaf!r} applied to non-dict leaf")
    prev = cursor.get(leaf, _MISSING)
    cursor[leaf] = value
    return prev


def apply_spec_operations(spec: dict, operations: list[dict]) -> tuple[dict, list[dict], list[str]]:
    """Apply ``update_config`` operations to a copy of an agent_spec, fail-closed.

    Each operation must be ``{type: "update_config", path: "<spec path>", value}``
    where ``path`` addresses a key inside the spec (list items by index or id).

    After all edits the result is re-validated with ``validate_agent_spec``. If
    the result is invalid, the edit is REJECTED: returns the ORIGINAL spec
    unchanged plus the validator error strings. A broken spec is never returned.

    Returns ``(new_spec_or_original, changes, validation_errors)``.
    """
    new_spec = copy.deepcopy(spec)
    changes: list[dict] = []
    for op in operations:
        if op.get("type") != "update_config":
            # Spec edits only support targeted path-set; ignore graph-only ops.
            continue
        path = op.get("path")
        if not path:
            logger.warning("spec update_config missing path; skipping")
            continue
        try:
            tokens = _tokenize_spec_path(path)
            prev = _set_spec_path(new_spec, tokens, op.get("value"))
        except SpecPathError as exc:
            return spec, [], [f"bad_path at {path}: {exc}"]
        changes.append({
            "type": "spec_update",
            "path": path,
            "before": None if prev is _MISSING else prev,
            "after": op.get("value"),
        })

    # Fail-closed re-validation. Imported here to avoid a heavy import at module
    # load and a circular dependency through services.runtime.specs.
    from services.runtime.specs.validator import validate_agent_spec

    result = validate_agent_spec(new_spec)
    if not result.ok:
        return spec, [], [str(e) for e in result.errors]
    return new_spec, changes, []


def compute_spec_preview(current_spec: dict, operations: list[dict]) -> dict:
    """Compute a non-destructive preview of spec edits, fail-closed.

    Returns ``{preview_spec, changes, validation_errors}``. When the edit would
    make the spec invalid, ``preview_spec`` is the UNCHANGED original and
    ``validation_errors`` is populated (the caller must reject the directive).
    """
    new_spec, changes, validation_errors = apply_spec_operations(current_spec, operations)
    return {
        "preview_spec": new_spec,
        "changes": changes,
        "validation_errors": validation_errors,
    }
