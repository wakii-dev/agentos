"""S4 choices from a read tool, loaded once per turn (spec leave-request-aegis R-4).

Harness components: **Context** (a slot declared ``x-agentos-options-from`` gets the
system of record's own list, fetched as the requesting person) and **Validation** (a
caller answer is accepted only when it names one loaded choice — by value or by label —
and is replaced by that choice's VALUE; anything else is dropped with a reason).

A source that cannot be loaded (no token, policy refusal, tool error, output not
matching the declaration) leaves the slot UNLOADED: :class:`.slots.SlotSpec` then reads
it as ``KIND_NONE`` (never taken from the text) and any caller value for it is dropped,
so the turn asks again with the reason — a code is never guessed nor forwarded unchecked.

A source may also be a pack table (``{"table","value","label"}``, ``tools.table_options``,
spec ams-inc-15-1-aegis R-24): its rows are the choices, read for the turn's tenant; an
unreadable table is a load failure like any other (``TableSourceError``).
"""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from .slots import SlotSpec

if TYPE_CHECKING:
    from services.runtime.tools.mcp_options import Choice

logger = logging.getLogger("agentos.runtime.intent.slot_options")

#: ``plan.context_refs`` keys: the Vietnamese reason per slot, and the loaded
#: ``[value, label]`` pairs per slot (the form offers the labels; a label sent back is
#: mapped to its value here; the confirm card shows the label of the value it sends).
REASONS_KEY = "slot_reasons"
CHOICES_KEY = "slot_choices"
#: ``{slot: {label: hint}}`` of the loaded choices that carry a hint (spec
#: run-form-options-datepicker R-2) — display only; absent when no choice has one.
CHOICE_HINTS_KEY = "slot_choice_hints"

QUESTION = "Em cần thêm thông tin để chạy việc này."


def _default_server(label: str) -> str | None:
    """A tool target's own server (``action:mcp:<server>.<tool>``), else ``None``."""
    from services.runtime.ai.mcp_tool_choice import split_catalog_name

    if not label.startswith("action:"):
        return None
    split = split_catalog_name(label.split(":", 1)[1])
    return split[0] if split else None


def _run(coro: Any) -> Any:
    """Run one coroutine from this sync stage (the gateway runs in a worker thread)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as pool:  # a loop is running in this thread
        return pool.submit(asyncio.run, coro).result()


def workflow_worker(conn: Any, label: str, *, tenant_id: str) -> str | None:
    """The digital worker that owns a workflow target (``workflow:<id>``), else
    ``None``. A read made for that workflow before its run exists is made for THIS worker
    (the vault binds a person's PAT to the worker that reads it — ``mcp_person_pat``)."""
    from .labels import ref_of, split

    if conn is None or split(label)[0] != "run_workflow":
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT worker_id FROM workflows WHERE id = %s AND tenant_id = %s",
                    (ref_of(label), tenant_id))
        row = cur.fetchone()
    worker = (row or {}).get("worker_id") if isinstance(row, Mapping) else (
        row[0] if row else None)
    return str(worker) if worker else None


def _load(conn: Any, raw: Mapping[str, Any], *, label: str, tenant_id: str,
          principal_token: str | None, principal_sub: str | None,
          cache: dict[Any, Any]) -> list[Choice]:
    from services.runtime.tools.mcp_options import load_options, parse_source
    from services.runtime.tools.table_options import (
        is_table_source, load_table_choices, parse_table_source)

    if is_table_source(raw):  # R-24: rows of a pack table of THIS tenant (no hub call)
        key = parse_table_source(raw)
        if key not in cache:  # one read per table source per turn
            cache[key] = load_table_choices(conn, raw, tenant_id=tenant_id)
        return cache[key]
    definition = None
    if "exclude_policy" in raw:
        from .labels import ref_of, split

        if "definition" not in cache:
            definition = {}
            if conn is not None and split(label)[0] == "run_workflow":
                with conn.cursor() as cur:
                    cur.execute("SELECT definition_json FROM workflows "
                                "WHERE id = %s AND tenant_id = %s", (ref_of(label), tenant_id))
                    definition = (cur.fetchone() or {}).get("definition_json") or {}
            cache["definition"] = definition
        definition = cache["definition"]
    source = parse_source(raw, default_server=_default_server(label), definition=definition)
    if source not in cache:  # one call per source per turn
        if "worker" not in cache:
            cache["worker"] = workflow_worker(conn, label, tenant_id=tenant_id)
        cache[source] = _run(load_options(
            conn, tenant_id=tenant_id, source=source, principal_token=principal_token,
            principal_sub=principal_sub, worker_id=cache["worker"]))
    return cache[source]


def load_failure_reason(exc: Exception, title: str) -> str:
    """User-facing copy shared by chat and the run form.

    The sign-in cases already provide a public system name and sign-in guidance.
    For every other failure use the bounded reason; exception details can include
    internal server or tool identifiers.
    """
    from ..tools.mcp_requester_identity import SIGN_IN_REASONS

    reason = getattr(exc, "reason", None)
    if reason in SIGN_IN_REASONS:
        return str(exc)

    prefix = f"Em chưa lấy được danh sách «{title}»."
    if reason in ("timeout", "http"):
        return f"{prefix} Hệ thống chưa trả được dữ liệu, anh chị thử lại sau giúp em."
    if reason in ("auth", "not_permitted"):
        return f"{prefix} Anh chị nhờ quản trị viên kiểm tra quyền truy cập giúp em."
    return f"{prefix} Anh chị nhờ quản trị viên kiểm tra nguồn danh sách giúp em."


def prepare(
    conn: Any, specs: Sequence[SlotSpec], *, label: str, tenant_id: str,
    given: Mapping[str, Any] | None, principal_token: str | None,
    principal_sub: str | None = None,
) -> tuple[tuple[SlotSpec, ...], dict[str, Any], dict[str, Any]]:
    """``(specs with choices loaded, caller values mapped to choice values, context
    refs)``. Never raises into the turn: every failure becomes a reason (metered)."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError

    from .metrics import INTENT_SLOT_FILL, count

    out: list[SlotSpec] = []
    values = {k: v for k, v in dict(given or {}).items() if v is not None}
    reasons: dict[str, str] = {}
    choices: dict[str, list[list[str]]] = {}
    hints: dict[str, dict[str, str]] = {}
    cache: dict[Any, Any] = {}
    for spec in specs:
        if spec.options_from is None:
            out.append(spec)
            continue
        title = spec.description or spec.name
        try:
            loaded_choices = _load(conn, spec.options_from, label=label, tenant_id=tenant_id,
                          principal_token=principal_token, principal_sub=principal_sub,
                          cache=cache)
        except (OptionsSourceError, McpCallError) as exc:
            logger.warning("slot options: %s not loaded (%s)", spec.name,
                           getattr(exc, "reason", type(exc).__name__))
            count(INTENT_SLOT_FILL, source="options", outcome="load_failed")
            out.append(spec)
            values.pop(spec.name, None)  # cannot be checked ⇒ never forwarded
            reasons[spec.name] = load_failure_reason(exc, title)
            continue
        loaded = spec.with_options([(c.value, c.label) for c in loaded_choices])
        out.append(loaded)
        choices[spec.name] = [[c.value, c.label] for c in loaded_choices]
        hinted = {c.label: c.hint for c in loaded_choices if c.hint is not None}
        if hinted:
            hints[spec.name] = hinted
        if spec.name in values:
            picked = loaded.choice_for(values[spec.name])
            if picked is None:
                count(INTENT_SLOT_FILL, source="options", outcome="refused")
                reasons[spec.name] = (f"«{values.pop(spec.name)}» không có trong danh "
                                      f"sách «{title}», anh chị chọn lại giúp em.")
            else:
                values[spec.name] = picked
    refs: dict[str, Any] = {}
    if reasons:
        refs[REASONS_KEY] = reasons
    if choices:
        refs[CHOICES_KEY] = choices
    if hints:
        refs[CHOICE_HINTS_KEY] = hints
    return tuple(out), values, refs


def question(plan: Any) -> str:
    """The missing-params question, with the reason of each slot that has one."""
    reasons = (getattr(plan, "context_refs", None) or {}).get(REASONS_KEY) or {}
    notes = [str(reasons[n]) for n in getattr(plan, "missing", ()) if n in reasons]
    return " ".join([QUESTION, *notes])


def _loaded(plan: Any) -> dict[str, list[list[str]]]:
    return dict((getattr(plan, "context_refs", None) or {}).get(CHOICES_KEY) or {})


def _offered(pairs: Sequence[Sequence[str]], hints: Mapping[str, Any]) -> dict[str, Any]:
    """``values`` (the labels) + ``value_hints`` (same length, ``None`` = no hint) — the
    latter only when at least one choice has a hint (an old client reads ``values``)."""
    labels = [lbl for _, lbl in pairs]
    out: dict[str, Any] = {"values": labels}
    if any(lbl in hints for lbl in labels):
        out["value_hints"] = [hints.get(lbl) for lbl in labels]
    return out

def with_choices(definition: Mapping[str, Any], plan: Any) -> dict[str, Any]:
    """``definition`` whose inputs offer the loaded labels (the form's picker): the
    person picks a label, the next turn maps it back to its value (:func:`prepare`).
    A hint rides beside each label in ``value_hints`` — never inside the label, so the
    label the person sends back still names its choice."""
    loaded = _loaded(plan)
    if not loaded:
        return dict(definition)
    hints = dict((getattr(plan, "context_refs", None) or {}).get(CHOICE_HINTS_KEY) or {})
    inputs = []
    for item in definition.get("inputs") or ():
        name = (item.get("name") or item.get("key")) if isinstance(item, Mapping) else None
        inputs.append({**item, **_offered(loaded[name], dict(hints.get(name) or {}))}
                      if name in loaded else item)
    return {**definition, "inputs": inputs}


def shown_params(plan: Any) -> dict[str, Any]:
    """``plan.params`` with each loaded choice VALUE shown as its label (form / card).
    Display only: the plan, its hash and the call keep the value."""
    loaded = _loaded(plan)
    params = dict(getattr(plan, "params", None) or {})
    for name, pairs in loaded.items():
        named = {str(v): str(lbl) for v, lbl in pairs}
        if name in params and str(params[name]) in named:
            params[name] = named[str(params[name])]
    return params


__all__ = ["CHOICE_HINTS_KEY", "CHOICES_KEY", "QUESTION", "REASONS_KEY", "load_failure_reason",
           "prepare", "question", "shown_params", "with_choices", "workflow_worker"]
