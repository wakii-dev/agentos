"""The workflow-level parts a row gains (factory S1d) — ``_pack_from_template_build``.

``extend`` takes the row's capability parts (``_pack_from_template_steps.cover``) and
applies, in order, the rules of ``_pack_from_template_flow``: part order (G-e), the
evidence rule for attachment parts (G-a), the dispatch route lookup before a handoff
with no named target (G-g), the comparison part after the read phase (W3 G-2) or after
a comparison row's own read (S2a) and the
hand-back handoff of a row naming a workflow (G-f), plus (S1e) the N-way comparison
(pairwise totals + unions) and the duplicate-count part of a "double?" read row, plus (S2b)
the interval-continuity part of a "continuous?" comparison row, (Wave L) the short-return
part of a row leaving out short stays that came back and, last, the ref reader
between an MCP read that returns an object-store ref and the data part needing it (which
may be the first part of the NEXT row: ``wf_ctx["pending_ref"]``), and (S2-H4) the union
parts folding the workflow's findings before a report part, and (Stage 3) the follow-up parts a
definition DECLARES (``spec.provenance.follow_up``, ``_pack_from_template_library``) right after
every usage of it. ``fill`` then writes the params a
generated part already knows (route keys, bound target, hand-back target); everything
else stays ``TODO_AUTHOR`` for the author. A part is ``(status, definition, keys,
special)``; ``special`` is ``None`` or ``(kind, arg)``.
"""
from __future__ import annotations

import copy
import json
import re

import _pack_from_template_flow as FLOW
from _pack_from_template_library import SELF_PARAMS, follow_up_guard

DISPATCH = "dispatch"
DISPATCH_DERIVE = "dispatch_derive"
FOLLOW_UP = "follow_up"
#: Reviewed-binding key: library parts added right after a tool's usage (:func:`after_parts`).
AFTER = "after"
#: ``after`` key prefix: the row's part of that library definition (a row calling no tool).
AFTER_DEFINITION = "definition:"
LIST_TABLE, PROJECTION = "list_to_table", "projection"  # S3i-gen


def _definition(library: list, skill_id: str, error: type[Exception]):
    found = [d for d in library if d.skill_id == skill_id]
    if not found:
        raise error(f"config names definition {skill_id!r}, not a published library "
                    "definition")
    return sorted(found, key=lambda d: tuple(int(x) for x in d.version.split(".")))[-1]


def extend(parts: list, row: dict, flow: FLOW.Flow, wf_ctx: dict, library: list,
           statuses: tuple, error: type[Exception]) -> list:
    mapped, new = statuses
    FLOW.note_own_data(flow, row, wf_ctx)
    out = [(s, d, k, None) for s, d, k in FLOW.order_parts(parts, flow)]
    # G-a: an attachment part only after an evidence producer (never the row's only part)
    kept = []
    for part in out:
        if (FLOW.is_attachment(part[2], flow) and not wf_ctx.get("evidence")
                and len(out) > 1):
            wf_ctx.setdefault("dropped", []).append(part[2])
            continue
        kept.append(part)
        if FLOW.produces_evidence(part[0], part[1], new, flow):
            wf_ctx["evidence"] = True
    out = kept
    tt = int(row["tt"])
    if wf_ctx.get("compare_tt") is not None and tt <= wf_ctx["compare_tt"]:
        wf_ctx["sources"] = wf_ctx.get("sources", 0) + sum(
            FLOW.is_table_source(p[1], flow) for p in out)
    # S1e TD-1972: a read row asking "is a line duplicated?" counts rows per key
    if FLOW.asks_duplicates(flow, row):
        at = max((i for i, p in enumerate(out) if FLOW.is_table_source(p[1], flow)),
                 default=None)
        if at is not None:
            dup = _definition(library, flow.section(FLOW.DUPLICATES)["definition"], error)
            out.insert(at + 1, (mapped, dup, [], (FLOW.DUPLICATES, None)))
    dispatch = flow.section(DISPATCH)
    handback = flow.section("handback")
    target = FLOW.handback_target(row, flow)
    handoff_id = handback.get("definition") or dispatch.get("definition")
    # G-g: a handoff naming no workflow routes through the use-case table
    if dispatch and target is None:
        at = next((i for i, p in enumerate(out)
                   if p[1] is not None and p[1].skill_id == dispatch["definition"]), None)
        if at is not None:
            route = _definition(library, dispatch["route_definition"], error)
            out[at] = (*out[at][:3], (DISPATCH, None))
            out.insert(at, (mapped, route, [], (FLOW.ROUTE, None)))
            # config ``dispatch.derive``: values every target needs that no read returns
            # (e.g. a project key = the ticket key's prefix), computed deterministically
            # by a derive part before the route — data in config, not code.
            if dispatch.get("derive"):
                spec = dispatch["derive"]
                out.insert(at, (mapped, _definition(library, spec["definition"], error), [],
                                (DISPATCH_DERIVE, None)))
    # comparison after the read phase
    if wf_ctx.get("compare_tt") == tt:
        for kind, skill_id, index in FLOW.comparison_plan(wf_ctx.get("sources", 0), flow):
            out.append((mapped, _definition(library, skill_id, error), [], (kind, index)))
    # S2a: a comparison row after the read phase compares the workflow's own data with
    # the system it just read
    elif FLOW.compares_after_read(flow, row, wf_ctx, out):
        compare = _definition(library, flow.section(FLOW.COMPARE)["definition"], error)
        out.append((mapped, compare, [], (FLOW.COMPARE, 0)))
    # S2b: "continuous or broken?" — the continuity part right after the row's table source
    if FLOW.asks_continuity(flow, row):
        at = max((i for i, p in enumerate(out)
                  if p[3] is None and FLOW.is_table_source(p[1], flow)), default=None)
        if at is not None:
            spec = flow.section(FLOW.CONTINUITY)
            out.insert(at + 1, (mapped, _definition(library, spec["definition"], error), [],
                                (FLOW.CONTINUITY, None)))
    # Wave L: "leave out short stays that came back" — after the part keeping the rows
    if FLOW.asks_short_return(flow, row):
        spec = flow.section(FLOW.SHORT_RETURN)
        at = max((i for i, p in enumerate(out) if p[3] is None and p[1] is not None
                  and spec["source_output"] in p[1].outputs), default=None)
        if at is not None:
            out.insert(at + 1, (mapped, _definition(library, spec["definition"], error), [],
                                (FLOW.SHORT_RETURN, spec["source_output"])))
    # S2c: "is the category right?" — the code lookup right before the row's comparison
    if FLOW.asks_code_map(flow, row):
        at = next((i for i, p in enumerate(out)
                   if p[3] is not None and p[3][0] == FLOW.COMPARE), None)
        if at is not None:
            spec = flow.section(FLOW.CODE_MAP)
            out.insert(at, (mapped, _definition(library, spec["definition"], error), [],
                            (FLOW.CODE_MAP, None)))
    # G-f: a row naming a workflow hands back to it
    if target is not None and handoff_id:
        at = next((i for i, p in enumerate(out)
                   if p[1] is not None and p[1].skill_id == handoff_id), None)
        if at is not None:
            out[at] = (*out[at][:3], (FLOW.HANDBACK, target))
        else:
            out.append((mapped, _definition(library, handoff_id, error), [],
                        (FLOW.HANDBACK, target)))
            at = len(out) - 1
        # S1e TD-1977: a use case with stated conclusions hands back PL code + labels
        spec = flow.section(FLOW.CONCLUSION + "s")
        if spec and flow.conclusions.get(row["wf"]):
            out.insert(at, (mapped, _definition(library, spec["definition"], error), [],
                            (FLOW.CONCLUSION, row["wf"])))
        # S3i-gen: a use case concluding "reply to the requester" also hands back there
        reply = FLOW.reply_target(row, flow, target)
        if reply:
            out.append((mapped, _definition(library, handoff_id, error), [],
                        (FLOW.HANDBACK, reply)))
    out = _follow_ups(out, library, mapped, error)
    out = _list_to_table(_projections(out, flow, library, mapped, error), flow, wf_ctx,
                         library, mapped, error)
    return _materialise(_fold(out, flow, wf_ctx, library, mapped, error), flow, wf_ctx,
                        library, mapped, error)


def _follow_ups(parts: list, library: list, mapped: str, error: type[Exception]) -> list:
    """Stage 3: after each usage of a definition declaring a follow-up, its declared parts
    (in order) — the rule reads the library DATA, it knows no definition."""
    out: list = []
    for part in parts:
        out.append(part)
        if part[1] is None or not part[1].follow_up:
            continue
        for i, spec in enumerate(json.loads(part[1].follow_up)["steps"]):
            out.append((mapped, _definition(library, spec["definition"], error), [],
                        (FOLLOW_UP, (i, part[1].follow_up))))
    return out


def _follow_up_value(ref: str, own: str, prev: str, own_params: dict):
    """A declared follow-up input: ``ref`` with ``@self`` / ``@prev`` named, or — for
    ``${@self.params.<name>}`` — a copy of the declaring step's own parameter value
    (``TODO_AUTHOR`` while that step has none yet)."""
    m = SELF_PARAMS.match(ref)
    if m is None:
        return ref.replace("@self", own).replace("@prev", prev)
    value = own_params.get(m.group(1))
    return FLOW.TODO_AUTHOR if value is None or value == "" else copy.deepcopy(value)


def _follow_up_guard(own_guard, condition: str) -> str:
    """``(<declaring guard>) and (<condition>)`` — the shape lint ``follow_up`` compares by
    conjuncts (``guard_algebra``); the condition alone when the declaring step has none."""
    own_guard = str(own_guard or "").strip()
    return f"({own_guard}) and ({condition})" if own_guard else condition


_SUFFIX_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _after_spec(raw, where: str, error: type[Exception]) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise error(f"{where}: a non-empty list of {{definition, suffix, title}}")
    for entry in raw:
        if (not isinstance(entry, dict) or set(entry) != {"definition", "suffix", "title"}
                or not isinstance(entry["definition"], str)
                or not _SUFFIX_RE.match(str(entry["suffix"]))
                or not isinstance(entry["title"], str) or not entry["title"].strip()):
            raise error(f"{where}: every part is exactly {{definition, suffix (snake_case), "
                        f"title}} (got {entry!r})")
    return raw


def after_parts(parts: list, reviewed: dict | None, library: list, mapped: str, mcp_key,
                error: type[Exception]) -> list:
    """The reviewed binding's ``after`` (access-request-chat-self-service T-8):
    ``{"<server>.<tool>": [{"definition", "suffix", "title"}, …]}`` — right after the part
    answering exactly that tool (and the follow-ups its definition declares), the named
    library definitions in order; the author binds their params/inputs (overlay). The
    same idea as a library ``follow_up``, but chosen by the reviewer for ONE row (e.g. a
    read the row needs only for this use case). A row with no tool (a rule table) names
    its part as ``definition:<skill id>`` instead. A key no part answers, or a malformed
    entry, fails loud."""
    spec = (reviewed or {}).get(AFTER)
    if spec is None:
        return parts
    if not isinstance(spec, dict) or not spec:
        raise error(f"binding {AFTER!r} must be {{'<server>.<tool>': [parts]}}")
    out = list(parts)
    for tool_key, raw in spec.items():
        named = str(tool_key).removeprefix(AFTER_DEFINITION)
        if named != str(tool_key):
            at = next((i for i, p in enumerate(out) if p[3] is None and p[1] is not None
                       and p[1].skill_id == named), None)
        else:
            server, _, tool = str(tool_key).partition(".")
            key = mcp_key(server, tool) if tool else ""
            at = next((i for i, p in enumerate(out)
                       if p[3] is None and list(p[2]) == [key]), None)
        if at is None:
            raise error(f"binding {AFTER!r}: no part of the row answers {tool_key!r}")
        at += 1
        while at < len(out) and out[at][3] is not None and out[at][3][0] == FOLLOW_UP:
            at += 1
        for entry in _after_spec(raw, f"binding {AFTER}[{tool_key!r}]", error):
            out.insert(at, (mapped, _definition(library, entry["definition"], error), [],
                            (AFTER, json.dumps(entry, ensure_ascii=False, sort_keys=True))))
            at += 1
    return out


def _projections(parts: list, flow: FLOW.Flow, library: list, mapped: str,
                 error: type[Exception]) -> list:
    """S3i-gen: before a usage of a definition declaring ``input_projection`` (library
    DATA), the column-select part with the declared columns."""
    spec = flow.section(LIST_TABLE)
    out: list = []
    for part in parts:
        if spec and part[1] is not None and part[1].projection:
            out.append((mapped, _definition(library, spec["definition"], error), [],
                        (PROJECTION, part[1].projection)))
        out.append(part)
    return out


def _is_item_producer(part, prev, flow: FLOW.Flow) -> bool:
    """A part that yields ONE object per item (a per-document extraction, or a get-one read
    right after a list read in the same row) — a later table step cannot read a list of
    such objects without a select."""
    d, spec = part[1], flow.section(LIST_TABLE)
    types = set(flow.section(FLOW.COMPARE).get("source_output_types") or ("array", "table"))
    # the part's PRIMARY output is one object (a get-one read may also list attachments)
    if d is None or part[3] is not None or not d.output_types or d.output_types[0] in types:
        return False
    if d.skill_id in set(spec.get("item_definitions") or []):
        return True
    return (FLOW._is_mcp_read(d) and prev is not None and prev[1] is not None
            and prev[3] is None and FLOW._is_mcp_read(prev[1])
            and FLOW.is_table_source(prev[1], flow))


def _list_to_table(parts: list, flow: FLOW.Flow, wf_ctx: dict, library: list, mapped: str,
                   error: type[Exception]) -> list:
    """S3i-gen (config ``list_to_table``): a per-item producer followed (here or as the
    next row's first part) by a part that reads a TABLE gets the column-select part in
    between — list of objects → table; the select's columns are the author's."""
    spec = flow.section(LIST_TABLE)
    if not spec:
        return parts
    out: list = []
    pending, prev = wf_ctx.pop("pending_items", False), None
    for part in parts:
        if pending and part[3] is None and FLOW.consumes(part[1], "table"):
            out.append((mapped, _definition(library, spec["definition"], error), [],
                        (LIST_TABLE, None)))
        out.append(part)
        pending, prev = _is_item_producer(part, prev, flow), part
    if pending:
        wf_ctx["pending_items"] = True
    return out


def _fold(parts: list, flow: FLOW.Flow, wf_ctx: dict, library: list, mapped: str,
          error: type[Exception]) -> list:
    """S2-H4: union parts before a report part, folding the workflow's ≥ 2 findings."""
    sources = list(wf_ctx.get("findings") or [])
    at = next((i for i, p in enumerate(parts)
               if p[3] is None and FLOW.is_report(p[1], flow)), None)
    if at is None or len(sources) < 2:
        return parts
    union = _definition(library, flow.section(FLOW.FOLD_SECTION)["definition"], error)
    wf_ctx["fold_sources"], wf_ctx["folds"] = sources, []
    spec = FLOW.finding_filter(flow)
    filters = [(mapped, _definition(library, spec["definition"], error), [],
                (FLOW.FINDINGS, i)) for i, src in enumerate(sources)
               if spec and FLOW.needs_finding_filter(src, flow)]
    folds = [(mapped, union, [], (FLOW.FOLD, i)) for i in range(len(sources) - 1)]
    return [*parts[:at], *filters, *folds, (*parts[at][:3], (FLOW.FOLD_TARGET, None)),
            *parts[at + 1:]]


def _materialise(parts: list, flow: FLOW.Flow, wf_ctx: dict, library: list, mapped: str,
                 error: type[Exception]) -> list:
    """S2b: a reader part between a ref-returning MCP read and the part consuming it."""
    out: list = []
    pending = wf_ctx.pop("pending_ref", None)  # the previous row ended on a ref producer
    for part in parts:
        if pending and FLOW.consumes(part[1], pending[0]):
            spec = flow.section(FLOW.MATERIALISE)[pending[0]]
            out.append((mapped, _definition(library, spec["definition"], error), [],
                        (FLOW.MATERIALISE, pending)))
        out.append(part)
        # S3i-gen: a machine step leaves its downloaded file as an object key — the same
        # table reader materialises it for the part that needs a table
        pending = (FLOW.ref_output(part[1], flow)
                   or (("table", FLOW.DEVICE_REF) if part[0] == FLOW.DEVICE else None))
    if pending:
        wf_ctx["pending_ref"] = pending
    return out


def forget_ref(wf_ctx: dict) -> None:
    """A person step between a ref producer and the next row: nothing is materialised."""
    wf_ctx.pop("pending_ref", None)
    wf_ctx.pop("pending_items", None)


def after_step(step: dict, d, flow: FLOW.Flow, wf_ctx: dict) -> None:
    """S2b, after a part's step is built: bind the consumer of a reader just built, then
    remember the last table source (the continuity part's input)."""
    # a follow-up copies from the declaring step: ``${@self.params.<name>}``, guard, for_each
    wf_ctx.setdefault("steps_seen", {})[step["id"]] = {
        k: step[k] for k in ("params", "guard", "for_each") if step.get(k)}
    projected = wf_ctx.pop("projected", None)
    if projected is not None and projected[2] == step["id"]:
        wf_ctx["projected"] = projected  # the select itself: bind the NEXT step
    elif projected is not None and d is not None and d.projection:
        step.setdefault("params", {})[projected[0]] = projected[1]
    reader = wf_ctx.pop("materialised", None)
    if reader is not None and reader[2] == step["id"]:  # the reader itself: keep it pending
        wf_ctx["materialised"] = reader
    elif reader is not None and d is not None and step.get("inputs") is None:
        name = FLOW.consumer_input(d, reader[0], flow)
        if name:
            step["inputs"] = {name: reader[1]}
    finding = FLOW.finding_output(d, flow)
    if finding and step["id"] not in wf_ctx.get("finding_filters", ()):
        wf_ctx.setdefault("findings", []).append(f"${{{step['id']}.{finding}}}")
    if FLOW.is_table_source(d, flow):
        types = set(flow.section(FLOW.COMPARE).get("source_output_types")
                    or ("array", "table"))  # the is_table_source default
        out = next(n for n, t in zip(d.outputs, d.output_types, strict=True) if t in types)
        wf_ctx["last_table"] = f"${{{step['id']}.{out}}}"



def suffix(special, flow: FLOW.Flow) -> str | None:
    if special is None or special[0] in (DISPATCH, FLOW.FOLD_TARGET):
        return None
    if special[0] == DISPATCH_DERIVE:
        return str(flow.section(DISPATCH)["derive"]["suffix"])
    if special[0] == FOLLOW_UP:
        return str(json.loads(special[1][1])["steps"][special[1][0]]["suffix"])
    if special[0] == AFTER:
        return str(json.loads(special[1])["suffix"])
    if special[0] == FLOW.FOLD:
        return str(flow.section(FLOW.FOLD_SECTION).get("suffix") or FLOW.FOLD)
    if special[0] == FLOW.FINDINGS:
        return str(FLOW.finding_filter(flow).get("suffix") or FLOW.FINDINGS)
    if special[0] == FLOW.CONCLUSION:
        return str(flow.section(FLOW.CONCLUSION + "s").get("suffix") or FLOW.CONCLUSION)
    if special[0] in (LIST_TABLE, PROJECTION):
        return str(flow.section(LIST_TABLE).get("suffix") or LIST_TABLE)
    if special[0] == FLOW.MATERIALISE:
        return str(flow.section(FLOW.MATERIALISE)[special[1][0]]["suffix"])
    if special[0] == FLOW.UNION:
        return str(flow.section(FLOW.COMPARE).get("union_suffix") or FLOW.UNION)
    section = {FLOW.ROUTE: DISPATCH}.get(special[0], special[0])
    return str(flow.section(section).get("suffix") or special[0])


def fill(step: dict, special, flow: FLOW.Flow, wf_ctx: dict) -> None:
    """Write what the generator knows for a generated part (the rest is authored)."""
    if special is None:
        return
    kind, arg = special
    params = step.setdefault("params", {})
    if kind == FLOW.ROUTE:
        key = flow.section("dispatch")["key_column"]
        params.update(left_on=[key], right_on=[key])
        step["inputs"] = {"reference": f"${{table.{FLOW.route_table_name(flow)}}}"}
        wf_ctx["route_id"] = step["id"]
        wf_ctx["uses_routes"] = True
    elif kind == DISPATCH:
        params["target_workflow"] = FLOW.route_binding(flow, wf_ctx["route_id"])
    elif kind == DISPATCH_DERIVE:
        spec = flow.section(DISPATCH)["derive"]
        step["inputs"] = {"rows": [dict(spec["row"])]}
        params.update(derivations=[dict(d) for d in spec["derivations"]],
                      column_formats=dict(spec.get("column_formats") or {}))
    elif kind == FLOW.CONCLUSION:
        keys = list(flow.section(FLOW.CONCLUSION + "s").get("key_columns") or [])
        params.update(left_on=keys, right_on=keys)
        table = FLOW.conclusion_table_name(flow, wf_ctx["worker_code"])
        step["inputs"] = {"reference": f"${{table.{table}}}",
                          "rows": [{keys[0]: arg, keys[1]: FLOW.TODO_AUTHOR}]}
        wf_ctx["uses_conclusions"] = True
    elif kind == FLOW.COMPARE:
        wf_ctx.setdefault("compares", []).append(step["id"])
    elif kind == FLOW.UNION:
        step["inputs"] = FLOW.union_inputs(flow, wf_ctx["compares"],
                                           wf_ctx.setdefault("unions", []), arg)
        wf_ctx["unions"].append(step["id"])
    elif kind == FLOW.HANDBACK:
        target = wf_ctx["workflow_id"](arg)
        params.update(target_workflow=target, allowed_targets=[target])
    elif kind == FLOW.MATERIALISE:
        spec = flow.section(FLOW.MATERIALISE)[arg[0]]
        ref = f"${{{step['depends_on'][0]}.{arg[1]}}}"
        wrapped = arg[1] in set(spec.get("wrapped_refs") or [])
        step["inputs"] = {spec["input"]: [{"ref": ref}] if wrapped else ref}
        wf_ctx["materialised"] = (arg[0], f"${{{step['id']}.{spec['output']}}}", step["id"])
    elif kind == FLOW.FINDINGS:  # S2c: the whole comparison → its findings (authored checks)
        spec = FLOW.finding_filter(flow)
        step["inputs"] = {spec["input"]: wf_ctx["fold_sources"][arg]}
        wf_ctx["fold_sources"][arg] = f"${{{step['id']}.{spec['output']}}}"
        wf_ctx.setdefault("finding_filters", set()).add(step["id"])
    elif kind == FLOW.FOLD:
        step["inputs"] = FLOW.fold_inputs(flow, wf_ctx["fold_sources"], wf_ctx["folds"], arg)
        wf_ctx["folds"].append(step["id"])
    elif kind == FLOW.FOLD_TARGET:
        spec = flow.section(FLOW.FOLD_SECTION)
        step["inputs"] = {spec.get("report_input") or "rows":
                          f"${{{wf_ctx['folds'][-1]}.{spec.get('output') or 'rows'}}}"}
    elif kind == FLOW.SHORT_RETURN:  # the part right before it keeps the rows (``arg``)
        step["inputs"] = {flow.section(FLOW.SHORT_RETURN)["input"]:
                          f"${{{step['depends_on'][0]}.{arg}}}"}
    elif kind == FOLLOW_UP:  # declared inputs: @self = the declaring usage, @prev = before
        index, raw = arg
        spec = json.loads(raw)["steps"][index]
        prev = step["depends_on"][0]
        if index == 0:
            wf_ctx["follow_up_self"] = prev
        own = wf_ctx["follow_up_self"]
        own_step = (wf_ctx.get("steps_seen") or {}).get(own) or {}
        values = {name: _follow_up_value(ref, own, prev, own_step.get("params") or {})
                  for name, ref in spec["inputs"].items()}
        values.update(dict.fromkeys(spec.get("author_inputs") or [], FLOW.TODO_AUTHOR))
        if any(name not in params for name in values):
            step["inputs"] = {}
        for name, value in values.items():  # a parameter of the definition → params (D-4)
            (params if name in params else step["inputs"])[name] = value
        if spec.get("guard"):  # AD-2: the declaring step's guard AND the declared condition
            step["guard"] = _follow_up_guard(own_step.get("guard"),
                                             follow_up_guard(spec["guard"], own, prev))
        if spec.get("inherit_for_each") and own_step.get("for_each"):  # AD-3: same items/actor
            step["for_each"] = copy.deepcopy(own_step["for_each"])
        step["title"] = str(spec["title"])
    elif kind == AFTER:  # the reviewer's title; params / inputs stay the author's
        step["title"] = str(json.loads(arg)["title"])
    elif kind == LIST_TABLE:  # rows = the author's (which list of objects), output → consumer
        step["inputs"] = {"rows": FLOW.TODO_AUTHOR}
        out = flow.section(LIST_TABLE).get("output") or "rows_templated"
        wf_ctx["materialised"] = ("table", f"${{{step['id']}.{out}}}", step["id"])
    elif kind == PROJECTION:  # the declared columns; the consumer's array input reads it
        decl = json.loads(arg)
        params["columns"] = decl["columns"]
        step["inputs"] = {"rows": FLOW.TODO_AUTHOR}
        out = flow.section(LIST_TABLE).get("output") or "rows_templated"
        wf_ctx["projected"] = (decl["input"], f"${{{step['id']}.{out}}}", step["id"])
    elif kind == FLOW.CONTINUITY and wf_ctx.get("last_table"):
        step["inputs"] = {flow.section(FLOW.CONTINUITY)["input"]: wf_ctx["last_table"]}


__all__ = ["AFTER", "DISPATCH", "DISPATCH_DERIVE", "FOLLOW_UP", "LIST_TABLE", "PROJECTION", "after_parts", "after_step", "extend", "fill", "forget_ref", "suffix"]
