"""Shared, declared option/argument exclusions (AMS SR-10 R-4).

Policies are workflow data, never group names in Python. ``input_constraints`` is
``{argument: {"exclude_policy": name}}`` on step config. For copied permissions,
``value_from`` names a blackboard path retaining the source-group provenance.
The same pure validator is available to workflow prechecks and the hub.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

# pure (the Temporal workflow renders a card's text through :func:`card_text`)
from ..specs.text_render import resolve_display
from ..workflow_resolve import _lookup


class ExclusionError(ValueError):
    """A declared policy is invalid or refuses a value."""


def resolve_policy(definition: Mapping[str, Any] | None, name: Any) -> tuple[str, ...]:
    policies = (definition or {}).get("option_exclusions")
    if not isinstance(name, str) or not name or not isinstance(policies, Mapping) \
            or name not in policies:
        raise ExclusionError(f"Unknown option exclusion policy: {name!r}")
    patterns = policies[name]
    if not isinstance(patterns, list) or not patterns or not all(
            isinstance(p, str) and p.strip() for p in patterns):
        raise ExclusionError(f"Malformed option exclusion policy: {name!r}")
    try:
        for pattern in patterns:
            re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ExclusionError(f"Malformed option exclusion policy {name!r}: {exc}") from exc
    return tuple(patterns)


def matches(patterns: tuple[str, ...], value: str) -> bool:
    """Referenced policies normalize whitespace; legacy literal exclusions do not."""
    return any(re.search(p, " ".join(value.split()), re.IGNORECASE) for p in patterns)


def validate_constraints(definition: Mapping[str, Any], constraints: Any,
                         arguments: Mapping[str, Any], *,
                         values: Mapping[str, Any] | None = None) -> None:
    """Refuse unknown/malformed declarations and missing or excluded values."""
    from ..refs import walk_path

    if constraints is None:
        return
    if not isinstance(constraints, Mapping):
        raise ExclusionError("input_constraints must be an object")
    for argument, rule in constraints.items():
        if not isinstance(argument, str) or not isinstance(rule, Mapping):
            raise ExclusionError("Malformed input constraint")
        patterns = resolve_policy(definition, rule.get("exclude_policy"))
        path = rule.get("value_from")
        if path is not None and (not isinstance(path, str) or not path.strip()):
            raise ExclusionError(f"Malformed value_from for {argument}")
        value = (walk_path(dict(values or {}), path.split(".")) if path is not None
                 else walk_path(dict(arguments), argument.split(".")))
        if not isinstance(value, str) or not value.strip():
            raise ExclusionError(f"Missing constrained value: {argument}")
        if matches(patterns, value):
            raise ExclusionError(f"Excluded system group: {value.strip()}")


def declared_constraints(step_config: Any) -> Any:
    """A usage's ``config.input_constraints`` as the engine dispatched its step config
    (``_step_config``; ``ai/mcp_step`` keeps it on the compiled MCP step) — ``None`` when
    it declares none, so the hub's write path makes no extra query (review P2-4)."""
    return step_config.get("input_constraints") if isinstance(step_config, Mapping) else None


def guard_write(conn: Any, *, run_id: str | None, workflow_id: str | None,
                constraints: Any, arguments: Mapping[str, Any]) -> None:
    """Refuse a write whose step config declares ``input_constraints`` (the engine's
    ``_step_config`` of the compiled usage, A-5). Only then is the pinned definition read,
    for the named policy (never caller-supplied patterns) and ``value_from`` provenance;
    an unresolvable declaration refuses. The caller skips this for undeclared writes."""
    from .mcp_wire import McpCallError
    from ..workflow_versions.runtime_load import live_definition
    from ..workflow_versions.store import pinned_definition_for_run

    if conn is None or not (run_id or workflow_id):
        raise McpCallError("Cannot resolve declared input constraints", reason="not_permitted")
    with conn.cursor() as cur:
        definition = pinned_definition_for_run(cur, run_id)
        if definition is None and workflow_id:
            definition = live_definition(cur, workflow_id)
        definition = definition or {}
        values = {}
        if isinstance(constraints, Mapping) and any(
                isinstance(r, Mapping) and "value_from" in r for r in constraints.values()):
            from ..ai.chat_run_followup import blackboard

            cur.execute("SELECT * FROM runs WHERE run_id=%s", (run_id,))
            run = cur.fetchone() or {}
            cur.execute("SELECT * FROM run_steps WHERE run_id=%s ORDER BY id", (run_id,))
            values, _ = blackboard(definition, run, cur.fetchall())
            from contextlib import nullcontext
            from types import SimpleNamespace
            from ..approval_amendments import amended_values, rows_for

            def fetchall(connection: Any, sql: str, params: tuple) -> list:
                with connection.cursor() as cursor:
                    cursor.execute(sql, params)
                    return cursor.fetchall()

            store = SimpleNamespace(_conn=lambda: nullcontext(conn), _fetchall=fetchall)
            values.update(amended_values(rows_for(store, run_id=run_id)))
        try:
            validate_constraints(definition, constraints, arguments, values=values)
        except ExclusionError as exc:
            raise McpCallError(str(exc), reason="not_permitted") from exc


# ── the card shows a suggestion only through its input's declared policy (R-4/R-7) ──

OPTIONS_FROM_KEY = "x-agentos-options-from"
_TEMPLATE_RE = re.compile(r"\$\{([^}]*)\}")


def options_source(entry: Any, spec: Any) -> Any:
    """THE choices source of an editable input: on its ``editable_inputs`` entry, else on
    the workflow input — the one resolution the picker, the refusal
    (``api/_approval_options``) and both card renderers share (review delta P2)."""
    def of(item: Any) -> Any:
        return item.get(OPTIONS_FROM_KEY) if isinstance(item, Mapping) else None

    return of(entry) or of(spec)


def _entry_source(entry: Any, definition: Mapping[str, Any] | None) -> Any:
    """:func:`options_source` of an entry, its input spec read from ``definition``."""
    from ..approval_amendments import input_specs

    name = entry.get("name") if isinstance(entry, Mapping) else None
    spec = input_specs(definition).get(name.strip()) if isinstance(name, str) else None
    return options_source(entry, spec)


def shown_suggestions(entry: Any, values: Any,
                      definition: Mapping[str, Any] | None) -> Any:
    """``values`` (an editable entry's ``suggested`` list) minus what the input's picker
    ``exclude_policy`` (entry, else workflow input) refuses — the picker's own resolver.
    No policy ⇒ unchanged; a policy that does not resolve ⇒ ``[]`` (never unfiltered)."""
    source = _entry_source(entry, definition)
    if not isinstance(source, Mapping) or "exclude_policy" not in source or values is None:
        return values
    values = list(values) if isinstance(values, (list, tuple)) else [values]
    try:
        patterns = resolve_policy(definition, source["exclude_policy"])
    except ExclusionError:
        return []
    return [v for v in values if not (isinstance(v, str) and matches(patterns, v))]


#: blackboard key the card text reads a shown (policy-filtered) suggestion list from
SHOWN_KEY = "_shown_suggestions"


def _swap(text: str, refs: Mapping[str, str]) -> str:
    """``text`` with each ``${…}`` alternative naming a key of ``refs`` pointed at it."""
    def alt(part: str) -> str:
        base = part.strip().rstrip("?").strip()
        return part.replace(base, f"{SHOWN_KEY}.{refs[base]}", 1) if base in refs else part

    return _TEMPLATE_RE.sub(
        lambda m: "${" + " || ".join(alt(a) for a in m.group(1).split(" || ")) + "}", text)


def _swapped(value: Any, refs: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return _swap(value, refs)
    if isinstance(value, Mapping):
        return {k: _swapped(v, refs) for k, v in value.items()}
    if isinstance(value, list):
        return [_swapped(v, refs) for v in value]
    return value


def card_view(step: Mapping[str, Any], vars_: Mapping[str, Any],
              definition: Mapping[str, Any] | None) -> tuple[Any, Mapping[str, Any]]:
    """``(payload, vars)`` an approval card's TEXT is rendered from: where the payload
    embeds an editable entry's ``suggested`` ref, it reads that list through
    :func:`shown_suggestions` (the picker's policy), read by the engine's own lookup.
    Pure (Temporal sandbox); a step with no policy-bound suggestion gets its payload and
    ``vars_`` unchanged — byte-identical cards for every other workflow."""
    payload = step.get("payload", {})
    refs: dict[str, str] = {}
    shown: dict[str, Any] = {}
    for entry in step.get("editable_inputs") or ():
        raw = entry.get("suggested") if isinstance(entry, Mapping) else None
        found = _TEMPLATE_RE.fullmatch(raw.strip()) if isinstance(raw, str) else None
        source = _entry_source(entry, definition) if found else None
        if not isinstance(source, Mapping) or "exclude_policy" not in source:
            continue
        ref = found.group(1).strip().rstrip("?").strip()
        name = str(entry.get("name") or len(refs))
        refs[ref] = name
        shown[name] = shown_suggestions(entry, _lookup(ref, dict(vars_)), definition)
    if not refs:
        return payload, vars_
    return _swapped(payload, refs), {**vars_, SHOWN_KEY: shown}


def card_text(step: Mapping[str, Any], vars_: Mapping[str, Any],
              definition: Mapping[str, Any] | None, resolve: Callable[[Any, Any], Any]) -> Any:
    """An approval step's payload as the card shows it — ``resolve_display`` of
    :func:`card_view` (both engines' approval text, and the goldens' rendered card)."""
    return resolve_display(*card_view(step, vars_, definition), resolve)
