"""Workflow-level generation rules of ``scripts/pack_from_template.py`` (factory S1d).

The row → step mapping (``_pack_from_template_build`` / ``_steps``) knows one row at a
time. What a WORKFLOW needs beyond its rows is decided here, from template data and
the config tables only (rules §3.2 — no use case, no team in code):

* **inputs** (G-b) — the workflow's ``definition.inputs`` from its use-case cell
  "đầu vào cần có" (config ``workflow_inputs``): the ticket envelope (a ticket-started
  workflow) + one input per mapped phrase; a phrase the config does not map becomes a
  ``TODO_AUTHOR`` input (reviewed data, never guessed);
* **notify channel** (G-d) — a ``notify`` row whose system names a chat channel
  (config ``notify_systems``) also gets the platform notify step;
* **part order** (G-e) — config ``part_order`` pairs: a discovery tool runs before the
  write that needs its answer;
* **evidence** (G-a) — an attachment part (config ``evidence.attach_keys``) only after
  a step that produces an evidence file (an output named in ``evidence.producer_outputs``,
  or a NEW part whose outputs are still to be designed);
* **comparison** (W3 G-2) — a workflow whose leading read rows span ≥ 2 systems (servers
  of one system — ``compare.server_systems`` — count once) and
  ask for a match (a ``reconcile`` row, or a step condition with a configured word)
  gets ONE comparison part (config ``compare.definition``) after its last read row;
  when the read phase has ≥ 3 TABLE sources (parts whose definition outputs a table /
  list), it is an N-way comparison (S1e TD-1971): one per-key TOTALS comparison per
  consecutive pair of sources (``compare.multi_definition`` — sources of different grain
  only agree on per-key sums) folded into one table by ``compare.union_definition``;
* **comparison after a read** (S2a) — a comparison row (config ``compare.after_read_rows``)
  OUTSIDE the leading read phase checks the workflow's OWN data (an upload, an extraction)
  against one system: once its read is mapped (every part an MCP READ definition), the
  comparison part (``compare.definition``) follows the read in the same row;
* **duplicates** (S1e TD-1972) — a read row whose step condition carries a configured
  word ("double", "trùng") gets a duplicate-count part (``duplicates.definition``) after
  its table source;
* **hand-back** (G-f) — a row naming a workflow (``→ WF-…``, config ``handback``)
  gets a handoff part to it;
* **conclusion** (S1e TD-1977) — a hand-back from a use case whose template states its
  conclusions ("Kết quả cuối có thể có") first looks the decision up in the team table
  ``<team>_<worker>_conclusions`` (config ``conclusions``): the hand-back then carries the
  masterdata PL code and the label LIST of that conclusion, not a rule id;
* **dispatch** (G-g) — a handoff part with no named target routes through a pack table
  "use case → workflow" generated from the template's use-case ids (config
  ``dispatch``): a lookup part first, the handoff target bound to its result;
* **materialise a ref** (S2b) — an MCP READ part whose definition outputs an object-store
  REF (config ``materialise.<kind>.refs``: ``rows_ref`` …, ``attachments`` …) followed by a
  data part that needs that kind (a definition input of type ``table`` / ``document``) gets
  the reader part in between (``materialise.<kind>.definition``), its input bound to the
  ref; the consumer's single input of that kind (or ``materialise.consumer_inputs``) is
  bound to the reader's output. The next part may sit in the next row;
* **short return** (Wave L, OQ-WLhr-3) — a row whose own text asks to leave out short stays
  that came back (config ``short_return.text_words``) gets ``short_return.definition`` after
  its part that outputs ``source_output`` (the kept rows), input bound to it;
* **continuity** (S2b, OQ-S2a-2) — a comparison row whose step condition asks whether
  date ranges are continuous (config ``continuity.condition_words``: "đứt quãng" …) gets
  the interval-continuity part (``continuity.definition``) after its table source;
* **report fold** (S2-H4) — a report part (config ``report_fold.report_definitions``) in a
  workflow whose earlier steps produced ≥ 2 finding tables (outputs named in
  ``report_fold.finding_outputs``) gets the union parts folding them first, and reports the
  fold — one result file lists every finding, none silently left out; a finding source
  that is a whole COMPARISON (``report_fold.finding_filter.sources``: every bucket) first
  goes through the rule-check part (``finding_filter.definition``) — the author's checks
  name which buckets are findings — so the file holds findings only (S2c);
* **code map** (S2c, OQ-H6-1) — a comparison row whose condition asks whether a CATEGORY
  is right (config ``code_map.condition_words``: "sai loại") gets a lookup part
  (``code_map.definition``) right before its comparison: a label read from a document is
  mapped to the system's code through a reviewed pack TABLE (authored), an unmapped label
  is marked for a person — the comparison then compares codes, never free text;
* **audience** (S2c) — a ``notify`` row whose text names an audience of config
  ``notify_audiences`` (e.g. "CBNV") also messages that audience directly through the
  mapped tool key; the platform notify step (the run owner, HR) stays — HR is CC'd.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

TODO_AUTHOR = "TODO_AUTHOR"
COMPARE, ROUTE, HANDBACK = "compare", "route", "handback"
UNION, DUPLICATES, CONCLUSION = "union", "duplicates", "conclusion"
MATERIALISE, CONTINUITY = "materialise", "continuity"
SHORT_RETURN = "short_return"
FOLD, FOLD_TARGET = "fold", "fold_target"
FOLD_SECTION = "report_fold"
FINDINGS, CODE_MAP = "findings", "code_map"
DATA_SOURCES = ("skill", "user", "upload", "fetch")  # data inputs (S1c data_flow)
OWN_DATA = "own_data"  # wf_ctx flag: the leading read phase is over (S2a)
DEVICE, DEVICE_REF = "device", "object_key"  # S3i-gen: a machine step part + its output


@dataclass(frozen=True)
class Flow:
    """Everything one template's workflows need beyond their rows (built by
    ``build_all``; an empty Flow = the pre-S1d behaviour)."""

    team: str = ""
    cfg: dict = field(default_factory=dict)          # the generator config (global tables)
    wf_inputs: dict = field(default_factory=dict)    # workflow code -> "đầu vào" cell
    wf_conditions: dict = field(default_factory=dict)  # workflow code -> {tt: condition}
    routes: tuple = ()                                # ((use-case code, workflow id), …)
    conclusions: dict = field(default_factory=dict)   # workflow code -> table rows (S1e)
    replies: frozenset = frozenset()  # workflow codes concluding "reply to requester" (S3i)
    hitl: dict = field(default_factory=dict)          # workflow code -> HITL cell (S3i)

    def section(self, name: str) -> dict:
        return dict(self.cfg.get(name) or {})


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


# ── inputs (G-b) ─────────────────────────────────────────────────────────────


#: Input-contract keys a ``workflow_inputs.phrases`` entry may declare beside name/type/
#: label (the ``ticket_envelope`` items are copied whole). ``pattern`` is what lets chat
#: read the value out of a sentence (``intent/slots``: a code that fullmatches it) and
#: check a typed one; the reason is the sentence shown when a typed value misses it.
#: ``x-agentos-derive`` fills the input from a link / another input / a read (``intent.
#: slot_derive``; spec access-request-chat-self-service R-21).
_CONTRACT_KEYS = ("pattern", "x-agentos-pattern-reason", "max_length", "x-agentos-derive")


def _phrases(cell: str, separator: str) -> list[str]:
    return [p.strip() for p in str(cell or "").split(separator) if p.strip()]


def _todo_input(phrase: str) -> dict:
    digest = hashlib.sha1(_norm(phrase).encode("utf-8")).hexdigest()[:8]
    return {"name": f"todo_input_{digest}", "type": "string", "label": phrase,
            "required": True,
            "note": f"{TODO_AUTHOR}: ánh xạ cụm '{phrase}' trong config workflow_inputs.phrases"}


def is_ticket_started(flow: Flow, wf: str) -> bool:
    """A use-case workflow whose input cell is not marked "not a ticket"."""
    cell = flow.wf_inputs.get(wf)
    if cell is None:
        return False
    spec = flow.section("workflow_inputs")
    table = {_norm(k): v for k, v in (spec.get("phrases") or {}).items()}
    return not any((table.get(_norm(p)) or {}).get("not_ticket")
                   for p in _phrases(cell, spec.get("separator") or ";"))


def workflow_inputs(flow: Flow, wf: str) -> list[dict] | None:
    """``definition.inputs`` of workflow ``wf`` (``None`` = the template says nothing)."""
    cell = flow.wf_inputs.get(wf)
    spec = flow.section("workflow_inputs")
    if cell is None or not spec:
        return None
    table = {_norm(k): v for k, v in (spec.get("phrases") or {}).items()}
    out: list[dict] = []
    if is_ticket_started(flow, wf):
        out += [dict(i, required=True) for i in spec.get("ticket_envelope") or []]
    for phrase in _phrases(cell, spec.get("separator") or ";"):
        entry = table.get(_norm(phrase))
        if entry is None:
            out.append(_todo_input(phrase))
        else:  # one input, or several (``inputs``: a phrase naming a pair, "2 mã KH")
            for item in ([entry] if entry.get("name") else entry.get("inputs") or []):
                out.append({"name": item["name"], "type": item.get("type") or "string",
                            "label": item.get("label") or phrase, "required": True,
                            **{k: item[k] for k in _CONTRACT_KEYS if k in item}})
    seen: set[str] = set()
    return [i for i in out if not (i["name"] in seen or seen.add(i["name"]))]


# ── per-row rules (G-d, G-e, G-a) ────────────────────────────────────────────


def with_notify_key(row: dict, keys: list[str], flow: Flow, notify_channels: dict) -> list[str]:
    """G-d: a ``notify`` row whose system names a configured chat channel and whose keys
    carry no notify key yet also notifies on that channel."""
    if row.get("type") != "notify" or any(k in notify_channels for k in keys):
        return keys
    system = _norm(row.get("system"))
    for token, key in sorted(flow.section("notify_systems").items()):
        if _norm(token) in system and key not in keys:
            return [*keys, key]
    return keys


def with_audience_key(row: dict, keys: list[str], flow: Flow) -> list[str]:
    """S2c: a ``notify`` row whose text names a configured audience (``notify_audiences``:
    token → tool key) also sends to that audience directly; keys keep their order."""
    if row.get("type") != "notify":
        return keys
    text = _norm(row.get("skill"))
    out = list(keys)
    for token, key in sorted((flow.cfg.get("notify_audiences") or {}).items()):
        if re.search(rf"(?<!\w){re.escape(_norm(token))}(?!\w)", text) and key not in out:
            out.append(key)
    return out


def order_parts(parts: list, flow: Flow) -> list:
    """G-e: config ``part_order`` = ``[[before key, after key], …]`` — stable reorder so
    a part holding ``before`` runs ahead of the part holding ``after``."""
    pairs = [tuple(p) for p in flow.cfg.get("part_order") or []]
    out = list(parts)
    for before, after in pairs:
        i = next((n for n, p in enumerate(out) if before in p[2]), None)
        j = next((n for n, p in enumerate(out) if after in p[2]), None)
        if i is not None and j is not None and i > j:
            out.insert(j, out.pop(i))
    return out


def is_attachment(part_keys: list[str], flow: Flow) -> bool:
    keys = set(flow.section("evidence").get("attach_keys") or [])
    return bool(part_keys) and set(part_keys) <= keys


def produces_evidence(status: str, d, new_status: str, flow: Flow) -> bool:
    if status == new_status:
        return True  # outputs not designed yet — the author decides with the skill
    names = set(flow.section("evidence").get("producer_outputs") or [])
    return bool(d is not None and names & set(getattr(d, "outputs", ()) or ()))


# ── workflow rules (comparison, hand-back, dispatch) ─────────────────────────


def _system(key: str, server_systems: dict) -> str | None:
    """The upstream SYSTEM an ``mcp:<server>.<tool>`` key reads: one system may be served
    by several MCP servers (read / files / write / admin — config
    ``compare.server_systems``); an unlisted server is its own system."""
    if not key.startswith("mcp:"):
        return None
    server = key[4:].split(".", 1)[0]
    return server_systems.get(server, server)


def compare_row(flow: Flow, wf: str, rows: list[dict], keys_of) -> int | None:
    """TT of the row the comparison part follows, or ``None``. Leading rows whose type is
    a read type form the read phase; it must read ≥ 2 systems and ask for a match."""
    spec = flow.section("compare")
    if not spec:
        return None
    read_types = set(spec.get("read_types") or [])
    phase = []
    for r in rows:
        if r["type"] not in read_types:
            break
        phase.append(r)
    server_systems = spec.get("server_systems") or {}
    systems = {f for r in phase for k in keys_of(r) if (f := _system(k, server_systems))}
    if len(systems) < 2:
        return None
    words = [_norm(w) for w in spec.get("condition_words") or []]
    conditions = flow.wf_conditions.get(wf) or {}
    asks = any(r["type"] in set(spec.get("row_types") or []) for r in phase) or any(
        any(w in _norm(conditions.get(int(r["tt"]), "")) for w in words) for r in phase)
    return int(phase[-1]["tt"]) if asks else None


def _is_mcp_read(d) -> bool:
    from _pack_from_template_source import CATALOG

    server = getattr(d, "mcp_server", "") or ""
    tools = getattr(d, "tools", ()) or ()
    return bool(server and tools) and all(
        CATALOG.TOOL_EFFECT.get((server, t)) == CATALOG.R for t in tools)


def compares_after_read(flow: Flow, row: dict, wf_ctx: dict, parts: list) -> bool:
    """S2a: does this comparison row (``compare.after_read_rows``), AFTER the leading read
    phase (an earlier non-read row — :func:`note_own_data`), get the comparison part after
    its read? Only when every part is a mapped MCP read — an unmapped read stays "cần
    skill mới" (nothing to compare yet)."""
    spec = flow.section(COMPARE)
    if row["type"] not in set(spec.get("after_read_rows") or []):
        return False
    if not wf_ctx.get(OWN_DATA):  # still the leading read phase (the read-phase rule's)
        return False
    return bool(parts) and all(p[1] is not None and _is_mcp_read(p[1]) for p in parts)


def note_own_data(flow: Flow, row: dict, wf_ctx: dict) -> None:
    """A row that is not a read (``compare.read_types``) ends the leading read phase:
    later comparison rows check the workflow's own data."""
    if row["type"] not in set(flow.section(COMPARE).get("read_types") or []):
        wf_ctx[OWN_DATA] = True


def is_table_source(d, flow: Flow) -> bool:
    """A part whose definition outputs a table / list (a source a comparison can read)."""
    types = set(flow.section(COMPARE).get("source_output_types") or ("array", "table"))
    return d is not None and bool(types & set(getattr(d, "output_types", ()) or ()))


def asks_duplicates(flow: Flow, row: dict) -> bool:
    """A read row whose Bước condition asks whether a line is duplicated (config words)."""
    spec = flow.section(DUPLICATES)
    if not spec or row["type"] not in set(spec.get("row_types") or []):
        return False
    condition = _norm((flow.wf_conditions.get(row["wf"]) or {}).get(int(row["tt"]), ""))
    return any(_norm(w) in condition for w in spec.get("condition_words") or [])


def asks_continuity(flow: Flow, row: dict) -> bool:
    """S2b: a comparison row whose Bước condition asks "continuous or broken?" (config)."""
    spec = flow.section(CONTINUITY)
    if not spec or row["type"] not in set(spec.get("row_types") or []):
        return False
    condition = _norm((flow.wf_conditions.get(row["wf"]) or {}).get(int(row["tt"]), ""))
    return any(_norm(w) in condition for w in spec.get("condition_words") or [])


def asks_short_return(flow: Flow, row: dict) -> bool:
    """Wave L (OQ-WLhr-3): a row whose own text asks to leave out short stays that came
    back (config ``short_return.text_words``) gets the short-return part after it."""
    spec = flow.section(SHORT_RETURN)
    if not spec or row["type"] not in set(spec.get("row_types") or []):
        return False
    return any(_norm(w) in _norm(row["skill"]) for w in spec.get("text_words") or [])


def asks_code_map(flow: Flow, row: dict) -> bool:
    """S2c: a comparison row whose Bước condition asks "is the category right?" (config)."""
    spec = flow.section(CODE_MAP)
    if not spec or row["type"] not in set(spec.get("row_types") or []):
        return False
    condition = _norm((flow.wf_conditions.get(row["wf"]) or {}).get(int(row["tt"]), ""))
    return any(_norm(w) in condition for w in spec.get("condition_words") or [])


# ── materialise a ref (S2b) ──────────────────────────────────────────────────


def ref_output(d, flow: Flow) -> tuple[str, str] | None:
    """``(kind, output name)`` when ``d`` is an MCP read whose output is a configured ref."""
    if d is None or not _is_mcp_read(d):
        return None
    spec = flow.section(MATERIALISE)
    for kind in ("table", "document"):
        refs = list((spec.get(kind) or {}).get("refs") or [])
        hit = next((o for o in getattr(d, "outputs", ()) or () if o in refs), None)
        if hit:
            return kind, hit
    return None


def data_inputs(d, family: str) -> list[str]:
    """Names of ``d``'s DATA inputs (not parameters) whose declared type is ``family``."""
    return [n for n, t, src in getattr(d, "inputs", ()) or ()
            if t == family and src in DATA_SOURCES]


def consumes(d, kind: str) -> bool:
    """A non-MCP data part that takes a ``kind`` (table / document) input."""
    return d is not None and not getattr(d, "mcp_server", "") and bool(data_inputs(d, kind))


def consumer_input(d, kind: str, flow: Flow) -> str | None:
    """The input of consumer ``d`` the reader's output binds to (single one, or config)."""
    named = (flow.section(MATERIALISE).get("consumer_inputs") or {}).get(d.skill_id)
    if named:
        return named
    names = data_inputs(d, kind)
    return names[0] if len(names) == 1 else None


def comparison_plan(sources: int, flow: Flow) -> list[tuple[str, str, int]]:
    """``[(special kind, definition id, index)]`` of the comparison parts for a read phase
    with ``sources`` table sources: 1 pairwise comparison, or (N-way, N ≥ 3) N-1 per-key
    totals comparisons of consecutive sources + N-2 unions folding them into one table."""
    spec = flow.section(COMPARE)
    multi, union = spec.get("multi_definition"), spec.get("union_definition")
    if sources < 3 or not (multi and union):
        return [(COMPARE, spec["definition"], 0)]
    return ([(COMPARE, multi, i) for i in range(sources - 1)]
            + [(UNION, union, i) for i in range(sources - 2)])


def union_inputs(flow: Flow, compares: list[str], unions: list[str], index: int) -> dict:
    """The generated inputs of union ``index``: the previous fold (or the first
    comparison) + the next comparison — structure the generator knows, not authored."""
    spec = flow.section(COMPARE)
    out, union_out = spec.get("output") or "reconciled", spec.get("union_output") or "rows"
    first = f"${{{compares[0]}.{out}}}" if index == 0 else f"${{{unions[index - 1]}.{union_out}}}"
    return {"first": first, "second": f"${{{compares[index + 1]}.{out}}}"}


def finding_output(d, flow: Flow) -> str | None:
    """S2-H4: the output of ``d`` that is a finding table (config ``report_fold``)."""
    names = list(flow.section(FOLD_SECTION).get("finding_outputs") or [])
    return next((o for o in getattr(d, "outputs", ()) or () if o in names), None) \
        if d is not None else None


def finding_filter(flow: Flow) -> dict:
    """``report_fold.finding_filter`` (S2c): ``{definition, suffix, sources, input,
    output}`` — empty = no filter."""
    return dict(flow.section(FOLD_SECTION).get("finding_filter") or {})


def needs_finding_filter(source_ref: str, flow: Flow) -> bool:
    """A fold source ``${step.<output>}`` whose output is a whole comparison."""
    m = re.search(r"\.(\w+)\}$", source_ref)
    return bool(m) and m.group(1) in set(finding_filter(flow).get("sources") or [])


def is_report(d, flow: Flow) -> bool:
    reports = set(flow.section(FOLD_SECTION).get("report_definitions") or [])
    return d is not None and d.skill_id in reports


def fold_inputs(flow: Flow, sources: list[str], folds: list[str], index: int) -> dict:
    """Union ``index`` folds the previous fold (or the first finding) with the next one."""
    out = flow.section(FOLD_SECTION).get("output") or "rows"
    first = sources[0] if index == 0 else f"${{{folds[index - 1]}.{out}}}"
    return {"first": first, "second": sources[index + 1]}


def reply_target(row: dict, flow: Flow, target: str | None) -> str | None:
    """S3i-gen (config ``reply_handback``): the use case's conclusions include the step
    "reply to the requester" (an item starting with ``step_marker``, "Bước 8") but the row
    hands back elsewhere ⇒ the reply workflow too — the author guards the two branches."""
    spec = flow.section("reply_handback")
    if not spec or target is None or row["wf"] not in flow.replies or target == spec["target"]:
        return None
    return str(spec["target"])


def concludes_with_reply(cell: str, flow: Flow) -> bool:
    spec = flow.section("reply_handback")
    sep = flow.section("conclusions").get("separator") or ";"
    return bool(spec) and any(_norm(item).startswith(_norm(spec["step_marker"]))
                              for item in str(cell or "").split(sep))


def handback_target(row: dict, flow: Flow) -> str | None:
    """The workflow code a row hands back to (``… → WF-…`` in its text), else ``None``."""
    spec = flow.section("handback")
    if not spec:
        return None
    m = re.search(spec["marker"], str(row.get("skill") or ""))
    return m.group(1) if m else None


def conclusion_table_name(flow: Flow, worker_code: str) -> str:
    """``<team>_<worker>_conclusions``: ONE table per worker pack. A team-wide name split
    across packs cannot install — the loader gives a table name to one pack per tenant
    (``pack_tables._install``; E2E-4: W2/W4 refused behind W3's ``ams_conclusions``)."""
    return f"{flow.team.lower()}_{worker_code.lower()}_{flow.section('conclusions')['table']}"


def conclusion_table(flow: Flow, wfs: list[str], worker_code: str) -> dict:
    """The worker's table ``<team>_<worker>_conclusions``: the rows of its workflows."""
    from _pack_from_template_conclusions import table

    rows = [r for wf in wfs for r in flow.conclusions.get(wf) or []]
    return table(conclusion_table_name(flow, worker_code), rows, flow.section("conclusions"))


def route_table_name(flow: Flow) -> str:
    return f"{flow.team.lower()}_{flow.section('dispatch')['table']}"


def route_table(flow: Flow) -> dict:
    spec = flow.section("dispatch")
    key, value = spec["key_column"], spec["value_column"]
    return {"name": route_table_name(flow), "version": "1.0.0",
            "description": spec.get("description") or "",
            "columns": [{"name": key, "type": "string"}, {"name": value, "type": "string"}],
            "rows": [{key: code, value: wf_id} for code, wf_id in flow.routes]}


def route_binding(flow: Flow, route_step_id: str) -> str:
    return f"${{{route_step_id}.rows_mapped.0.{flow.section('dispatch')['value_column']}}}"


__all__ = ["CODE_MAP", "COMPARE", "CONCLUSION", "CONTINUITY", "DUPLICATES", "FINDINGS",
           "SHORT_RETURN", "asks_short_return",
           "FOLD", "FOLD_SECTION", "FOLD_TARGET", "asks_code_map", "finding_filter",
           "needs_finding_filter", "with_audience_key", "MATERIALISE", "finding_output", "fold_inputs", "is_report",
           "asks_continuity", "consumer_input", "consumes", "data_inputs", "ref_output", "conclusion_table", "conclusion_table_name", "Flow", "HANDBACK", "ROUTE", "TODO_AUTHOR", "UNION",
           "asks_duplicates", "compare_row", "compares_after_read", "note_own_data",
           "comparison_plan", "is_table_source",
           "union_inputs",
           "handback_target", "reply_target", "concludes_with_reply", "is_attachment", "is_ticket_started", "order_parts",
           "produces_evidence", "route_binding", "route_table", "route_table_name",
           "with_notify_key", "workflow_inputs"]
