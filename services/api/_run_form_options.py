"""Run-form choices, API side (spec run-form-options-datepicker R-1 / R-3).

Harness components: **Context** (a run-form input that declares
``x-agentos-options-from`` gets the system of record's own list, fetched AS THE PERSON
about to run — their bearer, read tools only: the rule
``tools/mcp_options.source_tool_problem`` applies inside ``load_options``) and
**Validation** (the loaded list is what the form offers; the run's own input contract
stays the real check — a value the system does not know still fails there, loudly).

The same door the chat turn uses (``intent/slot_options``): one hub call per source per
request, a read made for the workflow's own digital worker (``workflow_worker`` — the
vault binds a person's PAT to that worker), and every failure turned into a Vietnamese
reason on THAT input only — never a 500, never an input hiding another's choices.

Generic for every workflow; knows no use case (rules §3.2).
"""
from __future__ import annotations

from typing import Any, Mapping

from services.runtime.ai.metrics import RUN_FORM_OPTIONS
from services.runtime.db_async import options_connection
from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY, Choice, OptionsSource


def _count(outcome: str) -> None:
    RUN_FORM_OPTIONS.labels(outcome=outcome).inc()


def _sources(inputs: Any) -> dict[str, tuple[Any, str]]:
    """``{input name: (raw source, shown title)}`` — only inputs that declare one."""
    out: dict[str, tuple[Any, str]] = {}
    for item in inputs or ():
        if not isinstance(item, Mapping):
            continue
        name = item.get("name") or item.get("key")
        raw = item.get(OPTIONS_FROM_KEY)
        if name and raw is not None:
            out[str(name)] = (raw, str(item.get("label") or item.get("description") or name))
    return out


def _shape(choices: list[Choice]) -> list[dict[str, Any]]:
    return [{"value": c.value, "label": c.label, "hint": c.hint} for c in choices]


def _reason_code(exc: Exception) -> str:
    """Machine code of a load failure: the hub's ``McpCallError.reason`` (``CALL_REASONS``,
    e.g. ``sso_required``; a pack table's ``TableSourceError.reason`` =
    ``table_unavailable``), or ``source_invalid`` for a source the platform refused
    (``OptionsSourceError``: malformed / not a read / output off its declaration)."""
    return str(getattr(exc, "reason", None) or "source_invalid")


async def _load_once(conn: Any, source: OptionsSource, cache: dict[OptionsSource, Any], *,
                     tenant_id: str, token: str | None, sub: str,
                     worker_id: str | None) -> list[Choice]:
    """The choices of ``source`` — one hub call per source per request; a source that
    failed once fails the same way for every input that shares it (no second call)."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError, load_options

    if source not in cache:
        try:
            cache[source] = await load_options(
                conn, tenant_id=tenant_id, source=source, principal_token=token,
                principal_sub=sub, worker_id=worker_id)
        except (OptionsSourceError, McpCallError) as exc:  # remembered, re-raised below
            cache[source] = exc
    got = cache[source]
    if isinstance(got, Exception):
        raise got
    return got


async def input_options(store: Any, workflow: Mapping[str, Any], *, wf_id: str,
                        tenant_id: str, token: str | None, sub: str) -> dict[str, Any]:
    """``{"options": {<input>: {"choices": [{value,label,hint}], "error": str|None,
    "reason": str|None}}}``
    for every run-form input of ``workflow`` that declares a choices source. An input
    without one is absent; a source that cannot be loaded gives that input no choices
    and the reason — the other inputs keep theirs (never a 500). ``reason`` is the
    machine code of the failure (``sso_required`` = a password sign-in; retrying will not
    help) so the form can act on it without parsing the sentence (#1711). A pack-table
    source (``tools.table_options``, R-24) gives the same shape; its failure codes are
    ``table_unavailable`` (table not installed / unreadable) and ``source_invalid``."""
    from services.runtime.intent.slot_options import load_failure_reason, workflow_worker
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError, parse_source
    from services.runtime.tools.table_options import is_table_source, load_table_choices

    sources = _sources(workflow.get("inputs"))
    if not sources:
        _count("no_source")
        return {"options": {}}
    options: dict[str, dict[str, Any]] = {}
    cache: dict[OptionsSource, Any] = {}
    # #2167 F8: the served definition carries the workflow's option_exclusions, which an
    # ``exclude_policy`` source resolves against (same contract as pack_checks/slot_options).
    definition = workflow.get("definition")
    definition = definition if isinstance(definition, Mapping) else {}
    # off-loop acquire/release + the shared choices limit (#2711)
    async with options_connection(store) as conn:
        worker = workflow_worker(conn, f"workflow:{wf_id}", tenant_id=tenant_id)
        for name, (raw, title) in sources.items():
            if is_table_source(raw):  # R-24: rows of a pack table (tenant, newest active)
                try:
                    choices = load_table_choices(conn, raw, tenant_id=tenant_id, store=store)
                except OptionsSourceError as exc:  # reason: table_unavailable/source_invalid
                    _count("failed")
                    options[name] = {"choices": [], "error": load_failure_reason(exc, title),
                                     "reason": _reason_code(exc)}
                    continue
                _count("loaded")
                options[name] = {"choices": _shape(choices), "error": None, "reason": None}
                continue
            try:
                source = parse_source(raw, default_server=None, definition=definition)
                choices = await _load_once(conn, source, cache, tenant_id=tenant_id,
                                           token=token, sub=sub, worker_id=worker)
            except (OptionsSourceError, McpCallError) as exc:
                _count("failed")
                options[name] = {"choices": [], "error": load_failure_reason(exc, title),
                                 "reason": _reason_code(exc)}
                continue
            _count("loaded")
            options[name] = {"choices": _shape(choices), "error": None, "reason": None}
    return {"options": options}


__all__ = ["input_options"]
