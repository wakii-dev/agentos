"""Approval card amendments, API side (spec access-request-chat-self-service R-10).

Harness components: **Governance** (only the inputs the approval step declares in
``editable_inputs``; the gates of ``routes_approvals`` run first) + **Validation** (a
new value passes the workflow's own input contract — ``runtime/approval_amendments``,
which calls the ONE value check ``chat_card_form.value_problems``; a fixed ``values``/``enum`` list still refuses
anything outside it) + **Context**
(the card's pickers list the system's own choices, fetched AS THE APPROVER: their
bearer — or the workflow OWNER's bound credential when the source server's strategy is
``skill_owner_secret`` (spec approver-executor-split R-3) — read tools only — the rule ``tools/mcp_options.source_tool_problem`` applies
inside ``load_options``).

A choices source is ``x-agentos-options-from`` on the ``editable_inputs`` entry, else on
the workflow input. It may add ``"search": "<tool argument>"``: the search text is sent
to that argument (server-side search); without it the loaded list is filtered here.

A choices list is a SUGGESTION (owner decision, spec R-11 / T-22): the approver may
set a value the system did not list, or set one while the list cannot be loaded — the
value is then accepted on its own contract and the trail flags it (``outside_choices``,
``choices_unavailable``). The run's re-check and the write's own read-back stay the real
validation (a value the system does not know fails there, loudly).

An ``exclude`` on the source (GitLab #2052) is stricter than a suggestion: a value that
matches it is REFUSED (``excluded_problems``), whether or not the list can be loaded.

Generic for every workflow; knows no use case (rules §3.2).
"""
from __future__ import annotations

import asyncio
from datetime import date
from typing import Any, Iterable, Mapping

from fastapi import HTTPException

from services.runtime.db_async import options_connection
from services.runtime.tools.mcp_options import MAX_OPTIONS, Choice

SEARCH_KEY = "search"
MAX_QUERY_LEN = 100
DEFAULT_LIMIT = 20


def _definition(store: Any, run: Mapping[str, Any]) -> dict:
    """The definition THIS run executes (its pinned version, else the live row)."""
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    defn, _source = definition_for_activity(
        store, str(run.get("workflow_id") or ""), run_id=str(run.get("run_id") or ""))
    return defn or {}


def _context(store: Any, appr: Mapping[str, Any]) -> tuple[dict, dict]:
    run = store.get_run(str(appr.get("run_id") or "")) or {}
    if not run:
        raise HTTPException(404, "run not found")
    definition = _definition(store, run)
    step_id = str(appr.get("step_id") or "")
    from services.runtime.approval_repeat import expand_definition, step_has_repeat
    if step_has_repeat(definition, step_id):  # #2610 R-17: a card that repeats a field per list row
        from services.runtime.approval_amendments import effective_inputs
        board = _card_board(store, definition, run, effective_inputs(store, run))
        definition = expand_definition(definition, step_id, board)
    return run, definition


def _source_of(entry: Mapping[str, Any], spec: Mapping[str, Any]) -> Any:
    from services.runtime.tools.option_exclusions import options_source

    return options_source(entry, spec)  # the one entry-else-input resolution


def refused(fields: dict[str, str]) -> Exception:
    from .errors import workflow_problem

    return workflow_problem(
        "VALIDATION_ERROR",
        detail="Giá trị sửa trên phiếu chưa hợp lệ — xem lý do ở từng ô.",
        detail_en="Some amended values are not valid — see each field.",
        resolution="Sửa lại các ô được đánh dấu rồi gửi lại.",
        resolution_en="Fix the marked fields and send again.",
        scope="approvals", phase="approval",
        extensions={"fields": fields, "reason": "amendment_refused"})


def _card_board(store: Any, definition: Any, run: Mapping[str, Any],
                current: Mapping[str, Any]) -> dict[str, Any]:
    """The run's blackboard as the card sees it now (step results + effective inputs)."""
    from services.runtime.ai.chat_run_followup import blackboard

    return {**blackboard(definition, run, store.list_steps(
        str(run.get("run_id") or "")))[0], **current}


def editable_fields(store: Any, appr: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The card's editable fields (chat form field shape + ``has_options``), prefilled
    with the values the run uses NOW (the request + earlier amendments). Sync DB reads:
    an ``async def`` caller runs it through ``asyncio.to_thread`` (#2711)."""
    from services.runtime.ai.chat_card_form import _build_field
    from services.runtime.approval_amendments import editable_inputs, effective_inputs

    from services.runtime.approval_amendments import (
        SUGGESTED_FROM_KEY, SUGGESTED_KEY, entry_multiple, suggested_values)

    run, definition = _context(store, appr)
    allowed = editable_inputs(definition, str(appr["step_id"]))
    current = effective_inputs(store, run) if allowed else {}
    board = None  # the run's blackboard, read only when an entry declares suggestions
    from services.runtime.approval_show_when import entry_shown, has_show_when

    if has_show_when(e for e, _s in allowed.values()):  # opt-in: only such a card reads it
        board = _card_board(store, definition, run, current)
    fields = []
    for _name, (entry, spec) in allowed.items():
        if not entry_shown(entry, board):  # show_when cleanly false: not on this card
            continue
        # R-20: an entry ``"required": true`` makes the field required even when the
        # workflow input is optional (the entry wins over the input spec).
        require = True if (isinstance(entry, Mapping) and entry.get("required") is True
                           ) else None
        field = _build_field(spec, params=current, text="", today=date.today(),
                             required=require)
        if entry_multiple(entry):  # R-26: a list, one value per line (chips on the card)
            field["multiple"] = True
        # a picker also when the run suggests values (R-11: suggestions are its first options)
        field["has_options"] = _source_of(entry, spec) is not None or any(
            entry.get(k) is not None for k in (SUGGESTED_KEY, SUGGESTED_FROM_KEY))
        # #2760: only a real list can name a code; suggestions only (an address) = free text
        field["has_source"] = _source_of(entry, spec) is not None or entry.get(SUGGESTED_FROM_KEY) is not None
        if entry.get(SUGGESTED_KEY) is not None:  # R-11: the run's own candidates
            if board is None:
                board = _card_board(store, definition, run, current)
            from services.runtime.tools.option_exclusions import shown_suggestions

            suggested = shown_suggestions(entry, suggested_values(entry, board), definition)
            if suggested is not None:
                field["suggested"] = suggested
            from services.runtime.approval_prefill import prefill_value

            shown = prefill_value(entry, field.get("value"), suggested)  # approval-card-prefill R-1
            if shown is not None:
                field["value"], field["prefilled"] = shown, True
        if entry.get("group"):  # a field the card opened for one list row (R-17): its shop
            field["group"] = str(entry["group"])
        fields.append(field)
    return fields


def prefilled_values(store: Any, appr: Mapping[str, Any]) -> dict[str, str]:
    """``{input: value}`` of the fields the card shows PREFILLED (approval-card-prefill) — what
    a list filtered by such a field must read before the approver saves anything."""
    return {str(f["name"]): str(f["value"]) for f in editable_fields(store, appr)
            if f.get("prefilled") is True and str(f.get("value") or "").strip()}


def with_editable_inputs(store: Any, rows: list[dict]) -> list[dict]:
    """``GET /approvals`` rows: a PENDING row of a run gets ``editable_inputs`` (only
    when its step declares some — every other row is returned unchanged)."""
    for row in rows:
        if row.get("status") == "pending" and row.get("step_id") and (
                row.get("run_id") and store.get_run(str(row["run_id"]))):
            fields = editable_fields(store, row)
            if fields:
                row["editable_inputs"] = fields
    return rows


async def _tool_choices(store: Any, raw: Any, *, tenant_id: str, query: str,
                        token: str | None, sub: str, worker_id: str | None = None,
                        bound: dict[str, str] | None = None,
                        owner_of: Mapping[str, Any] | None = None) -> list[Choice]:
    """``owner_of`` = ``{run, definition, approval_step}``: a ``skill_owner_secret``
    source is read with the workflow OWNER's bound credential, through the usage the
    approval gates (``tools/mcp_options.owner_usage``, spec approver-executor-split R-3)."""
    from services.runtime.intent.slot_values import fold
    from services.runtime.tools.mcp_client_hub import call_tool
    from services.runtime.tools.mcp_options import load_options, owner_usage, parse_source

    source = parse_source(raw, default_server=None,
                          definition=owner_of["definition"] if owner_of else None)
    search = raw.get(SEARCH_KEY) if isinstance(raw.get(SEARCH_KEY), str) else ""
    arguments = {**(bound or {}), **({search: query} if (search and query) else {})}

    keep = raw.get("keep_items") if isinstance(raw, Mapping) else None

    async def _call(conn: Any, **kw: Any) -> Any:  # same door, the search argument added
        # + the source's keep_items: the hub minimises the answer before it is stored
        return await call_tool(conn, **{**kw, "arguments": kw["arguments"] if source.paging else arguments,
                                        **({"keep_items": keep} if keep is not None else {})})

    # the acquire/release run off the loop and the load shares one limit (#2711)
    async with options_connection(store) as conn:
        usage = None
        if owner_of is not None:
            run = owner_of["run"]
            usage = owner_usage(
                conn, tenant_id=tenant_id, workflow_id=str(run.get("workflow_id") or ""),
                run_id=str(run.get("run_id") or ""), definition=owner_of["definition"],
                approval_step=str(owner_of["approval_step"]), server=source.server)
        if source.paging is not None:
            from services.runtime.tools.mcp_options import load_paged_options

            return await load_paged_options(
                conn, tenant_id=tenant_id, source=source, query=query,
                arguments=bound, principal_token=token, principal_sub=sub,
                worker_id=worker_id, call=_call, usage=usage)
        pairs = await load_options(conn, tenant_id=tenant_id, source=source,
                                   principal_token=token, principal_sub=sub,
                                   worker_id=worker_id, call=_call, usage=usage)
    if query and not search:
        needle = fold(query)
        pairs = [c for c in pairs if needle in fold(c.value) or needle in fold(c.label)]
    return pairs


def card_edits(raw: str, allowed: Mapping[str, Any]) -> dict[str, str]:
    """The card's unsaved edits (``values`` JSON of the options route), kept only for the
    inputs this step lets the approver edit, as non-empty texts. Malformed ⇒ ``{}``: a
    list just falls back to the run's saved values (nothing is ever written from here)."""
    import json

    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(data, Mapping):
        return {}
    return {k: v.strip()[:MAX_QUERY_LEN] for k, v in data.items()
            if k in allowed and isinstance(v, str) and v.strip()}


def _bound(store: Any, raw: Any, run: Mapping[str, Any], definition: dict,
           edits: Mapping[str, str] | None = None) -> tuple[dict[str, str], list[str]]:
    """The source's ``arguments`` (``tools/mcp_options.bound_arguments``) read on the run's
    CURRENT values: its blackboard under the effective inputs (request + amendments) under
    the card's unsaved ``edits`` (the project just typed must drive its roles, #1831)."""
    from services.runtime.tools.mcp_options import ARGUMENTS_KEY, bound_arguments

    if not isinstance(raw, Mapping) or raw.get(ARGUMENTS_KEY) is None:
        return {}, []
    return bound_arguments(raw, _board(store, run, definition, edits))


def _board(store: Any, run: Mapping[str, Any], definition: dict,
           edits: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The run's blackboard under its effective inputs under the card's unsaved edits."""
    from services.runtime.ai.chat_run_followup import blackboard
    from services.runtime.approval_amendments import effective_inputs

    return {**blackboard(definition, run, store.list_steps(str(run.get("run_id") or "")))[0],
            **effective_inputs(store, run), **dict(edits or {})}


async def _suggested(store: Any, entry: Mapping[str, Any], run: Mapping[str, Any],
                     definition: dict, edits: Mapping[str, str], *, query: str,
                     load: Any) -> tuple[list[Choice], str | None]:
    """R-11: the run's suggestions as choices. ``suggested_from`` (an options-source shape
    whose ``arguments`` read the card's CURRENT values — an edited input re-computes it)
    wins; else / when it yields nothing, the static ``suggested`` ref. A source that cannot
    be read gives the static list (or none) plus its reason — never a 500."""
    from services.runtime.approval_amendments import (
        SUGGESTED_FROM_KEY, SUGGESTED_KEY, suggested_values)
    from services.runtime.intent.slot_values import fold

    pairs: list[Choice] = []
    reason = None
    raw = entry.get(SUGGESTED_FROM_KEY)
    if raw is not None:
        from services.runtime.tools.mcp_client_hub import McpCallError
        from services.runtime.tools.mcp_options import OptionsSourceError, bound_arguments

        from ._approval_suggest_fanout import EACH_KEY, fan_out

        try:
            board = await asyncio.to_thread(_board, store, run, definition, edits)
            bound, missing = bound_arguments(raw, board)
            if not missing:  # R-17: ``each`` = one call per listed entry, unioned
                pairs = await (fan_out(raw, bound, board, load) if isinstance(
                    raw, Mapping) and raw.get(EACH_KEY) is not None else load(raw, bound))
        except (OptionsSourceError, McpCallError) as exc:
            reason = f"Không tải được danh sách đề xuất: {exc}"
    if not pairs and entry.get(SUGGESTED_KEY) is not None:
        board = await asyncio.to_thread(_board, store, run, definition, edits)
        pairs = [Choice(v, v) for v in suggested_values(entry, board) or []]
    if query:
        needle = fold(query)
        pairs = [c for c in pairs if needle in fold(c.value) or needle in fold(c.label)]
    return pairs, reason


def merge_suggested(suggested: list[Choice], others: list[Choice]
                    ) -> list[tuple[Choice, bool]]:
    """Suggestions first (marked ``True``), then the other choices not already listed. A
    suggestion that is only a code (label == value, e.g. a ``suggested`` ``${ref}``) takes the
    name the source gives the same value (#2672: «80002» ⇒ «Kho tổng Hà Nội»): the source row
    was dropped as a duplicate, so its name never reached the card."""
    named = {c.value: c for c in others if c.label and c.label != c.value}
    seen = {c.value for c in suggested}
    out = [(named.get(c.value, c) if c.label == c.value else c, True) for c in suggested]
    return out + [(c, False) for c in others if c.value not in seen]


async def choices(store: Any, appr: Mapping[str, Any], name: str, *, query: str,
                  token: str | None, sub: str, limit: int = DEFAULT_LIMIT,
                  edits: str = "") -> dict[str, Any]:
    """``{items:[{value,label,hint}], has_more, reason}`` for one editable input (at most
    ``limit`` items; ``hint`` is ``None`` unless the source declares one). A source that cannot be loaded gives no items and the reason
    (never a 500)."""
    from services.runtime.approval_amendments import editable_inputs
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError
    from ._approval_table_options import is_table_source, table_choices

    run, definition = await asyncio.to_thread(_context, store, appr)  # sync DB: off the loop
    allowed = editable_inputs(definition, str(appr["step_id"]))
    if name not in allowed:
        raise refused({name: "Ô này không sửa được trên phiếu duyệt."})
    query = (query or "").strip()[:MAX_QUERY_LEN]
    entry, spec = allowed[name]
    raw = _source_of(entry, spec)
    reason = None
    edited = card_edits(edits, allowed)
    from services.runtime.tools.mcp_options import ARGUMENTS_KEY

    # TADS-68327: a list filtered by another card field (district ← province) reads that field
    # as the card SHOWS it (prefilled, not yet saved on the run); the approver's edits win.
    # #2799: the same for the suggestions read from a card field (old ward ← new ward).
    filtered = [s for s in (raw, entry.get("suggested_from"))
                if isinstance(s, Mapping) and s.get(ARGUMENTS_KEY) is not None]
    if any(_bound(store, s, run, definition, edited)[1] for s in filtered):
        edited = {**prefilled_values(store, appr), **edited}
    tenant = str(run.get("tenant_id") or "")
    owner_of = {"run": run, "definition": definition, "approval_step": appr["step_id"]}

    async def _load(source: Any, bound: dict[str, str]) -> list[Choice]:
        from services.runtime.workers.membership import worker_of_run

        worker = await asyncio.to_thread(worker_of_run, store, str(run.get("run_id") or ""))
        return await _tool_choices(
            store, source, tenant_id=tenant, query="", token=token, sub=sub,
            worker_id=worker or None, bound=bound, owner_of=owner_of)

    suggested, suggest_reason = await _suggested(
        store, entry, run, definition, edited, query=query, load=_load)
    if raw is None:  # a fixed list on the input (or none)
        from services.runtime.intent.slot_values import fold
        values = [str(v) for v in (spec.get("values") or spec.get("enum") or [])]
        pairs = [Choice(v, v) for v in values if not query or fold(query) in fold(v)]
    elif is_table_source(raw):  # R-20: rows of a pack table (run tenant, newest active)
        pairs, reason = await asyncio.to_thread(
            table_choices, store, raw, tenant_id=tenant, query=query)
    else:
        from services.runtime.workers.membership import worker_of_run

        # read as the approver — or, for a skill_owner_secret source, with the owner's
        # bound credential (R-3) — for the run's own worker (the vault binds it)
        run_id = str(run.get("run_id") or "")
        worker = await asyncio.to_thread(worker_of_run, store, run_id) or None
        try:
            bound, missing = await asyncio.to_thread(_bound, store, raw, run, definition, edited)
            if missing:  # a list that depends on another value: ask for it first, by label
                labels = [str(allowed[m][1].get("label") or m) if m in allowed else m
                          for m in missing]
                pairs, reason = [], f"Chọn «{'», «'.join(labels)}» trước để xem danh sách."
            else:
                pairs = await _tool_choices(
                    store, raw, tenant_id=tenant, query=query, token=token, sub=sub,
                    worker_id=worker, bound=bound, owner_of=owner_of)
        except (OptionsSourceError, McpCallError) as exc:
            pairs, reason = [], f"Không tải được danh sách: {exc}"
    if isinstance(raw, Mapping) and "exclude_policy" in raw:
        from services.runtime.tools.mcp_options import excluded, parse_source

        try:
            policy_source = parse_source(raw, default_server=None, definition=definition)
            suggested = [c for c in suggested if not excluded(policy_source, c.value)]
        except OptionsSourceError as exc:
            suggested, pairs, reason = [], [], str(exc)
    more = getattr(pairs, "has_more", False)
    if more:
        reason = getattr(pairs, "reason", None)
    merged = merge_suggested(suggested, pairs)
    if suggested and not more:  # the run's own suggestions stand: a failed search is not "no list"
        reason = None
    elif not merged and reason is None:
        reason = suggest_reason
    # ``suggested`` only when the run suggests something (FE contract: absent = no
    # suggestions; ``false`` = outside them, which the card flags).
    return {"items": [{"value": c.value, "label": c.label, "hint": c.hint,
                       **({"suggested": mark} if suggested else {})}
                      for c, mark in merged[:limit]],
            "has_more": more or len(merged) > limit, "reason": reason}


def excluded_problems(allowed: Mapping[str, Any],
                      changes: Mapping[str, tuple[str | None, str]],
                      definition: Mapping[str, Any] | None = None) -> dict[str, str]:
    """``{input: reason}`` for each changed input whose new value matches the ``exclude`` of
    its choices source (GitLab #2052) — the SAME rule ``mcp_options.pick`` applies to the
    list, so a typed value cannot get round it, and it holds when the list cannot be loaded.
    A source without ``exclude`` (or a table source) bans nothing. A multi-value input is
    checked per value. A source that declares ``exclude`` but cannot be parsed is refused
    with its own message (fail-loud, never a skipped rule)."""
    from services.runtime.approval_amendments import multi_items
    from services.runtime.tools.mcp_options import (
        EXCLUDE_KEY, OptionsSourceError, excluded, parse_source)

    from ._approval_table_options import is_table_source

    out: dict[str, str] = {}
    for name, (_old, new) in changes.items():
        if not new or name not in allowed:
            continue
        entry, spec = allowed[name]
        raw = _source_of(entry, spec)
        if not isinstance(raw, Mapping) or is_table_source(raw) \
                or (raw.get(EXCLUDE_KEY) is None and "exclude_policy" not in raw):
            continue
        try:
            source = parse_source(raw, default_server=None, definition=definition)
        except OptionsSourceError as exc:
            out[name] = f"Không kiểm được danh sách loại trừ của ô này: {exc}"
            continue
        hit = next((v for v in multi_items(new) if excluded(source, v)), None)
        if hit is not None:
            out[name] = (f"Không được chọn «{hit}»: group quản trị / group hệ thống "
                         "không cấp qua quy trình này.")
    return out


async def take_amendments(store: Any, appr: Mapping[str, Any], amendments: Mapping[str, Any],
                          *, actor: str, token: str | None,
                          prefilled: Iterable[str] = ()) -> list[str]:
    """Validate the approver's changes and record them (append-only) BEFORE the
    decision is written. Raises the 422 problem (``fields``) — nothing recorded — when
    any value is refused. Returns the changed input names. ``prefilled`` = the names the
    card showed prefilled and the approver left as shown (approval-card-prefill R-8): those the
    server confirms are flagged ``prefilled`` in the audit event; every change carries the
    card ``label`` (OQ-4)."""
    from services.runtime.approval_amendments import (
        amendment_problems, editable_inputs, effective_inputs, record)

    run, definition = await asyncio.to_thread(_context, store, appr)  # sync DB: off the loop
    step_id = str(appr["step_id"])
    from services.runtime.approval_amendments import MAX_AMENDMENTS
    from services.runtime.approval_repeat import amendment_cap
    cap = amendment_cap(definition, step_id, MAX_AMENDMENTS)
    if len(amendments) > cap:
        raise refused({"amendments": f"Tối đa {cap} ô sửa trong một lần duyệt."})
    current = await asyncio.to_thread(effective_inputs, store, run)
    changes, problems = amendment_problems(definition, step_id, amendments, current=current)
    if problems:
        raise refused(problems)
    allowed = editable_inputs(definition, step_id)
    from services.runtime.approval_show_when import entry_shown, has_show_when

    if has_show_when(e for e, _s in allowed.values()):  # a hidden field is not on this card
        board = await asyncio.to_thread(_card_board, store, definition, run, current)
        hidden = {n: "Ô này không có trên phiếu duyệt." for n in changes
                  if n in allowed and not entry_shown(allowed[n][0], board)}
        if hidden:
            raise refused(hidden)
    banned = excluded_problems(allowed, changes, definition)  # before any list is fetched
    if banned:
        raise refused(banned)
    from services.runtime.approval_prefill import verified_prefilled

    # the card as the approver saw it: labels + prefilled
    card = await asyncio.to_thread(editable_fields, store, appr)
    flags: dict[str, dict[str, Any]] = {
        str(f["name"]): {"label": str(f["label"])} for f in card if f.get("name") in changes}
    kept = verified_prefilled(card, prefilled, amendments)
    for name, (_old, new) in changes.items():
        if name in kept:  # the run's own single suggestion: never outside the choices
            flags.setdefault(name, {})["prefilled"] = True
            continue
        if not new or name not in allowed:
            continue
        entry, spec = allowed[name]
        from services.runtime.approval_amendments import SUGGESTED_FROM_KEY, SUGGESTED_KEY

        if _source_of(entry, spec) is None and not any(
                entry.get(k) is not None for k in (SUGGESTED_KEY, SUGGESTED_FROM_KEY)):
            continue
        # The list only suggests (R-11): a value outside it, or a list that cannot be
        # loaded, is accepted on the input's own contract (checked above) and flagged.
        found = await choices(store, appr, name, query=new, token=token, sub=actor,
                              limit=MAX_OPTIONS)
        if found["reason"]:
            flags.setdefault(name, {}).update(outside_choices=True, choices_unavailable=True)
        elif new not in {o["value"] for o in found["items"]}:
            flags.setdefault(name, {})["outside_choices"] = True
    await asyncio.to_thread(record, store, approval=appr, run=run, changes=changes,
                            actor=actor, flags=flags)
    return list(changes)


__all__ = ["DEFAULT_LIMIT", "MAX_QUERY_LEN", "SEARCH_KEY", "choices", "editable_fields",
           "excluded_problems", "merge_suggested",
           "refused", "take_amendments", "with_editable_inputs"]
