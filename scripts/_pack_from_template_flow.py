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
* **comparison** (W3 G-2) — a workflow whose leading read rows span ≥ 2 systems and
  ask for a match (a ``reconcile`` row, or a step condition with a configured word)
  gets ONE comparison part (config ``compare.definition``) after its last read row;
  when the read phase has ≥ 3 TABLE sources (parts whose definition outputs a table /
  list), it is an N-way comparison (S1e TD-1971): one per-key TOTALS comparison per
  consecutive pair of sources (``compare.multi_definition`` — sources of different grain
  only agree on per-key sums) folded into one table by ``compare.union_definition``;
* **duplicates** (S1e TD-1972) — a read row whose step condition carries a configured
  word ("double", "trùng") gets a duplicate-count part (``duplicates.definition``) after
  its table source;
* **hand-back** (G-f) — a row naming a workflow (``→ WF-…``, config ``handback``)
  gets a handoff part to it;
* **conclusion** (S1e TD-1977) — a hand-back from a use case whose template states its
  conclusions ("Kết quả cuối có thể có") first looks the decision up in the team table
  ``<team>_conclusions`` (config ``conclusions``): the hand-back then carries the
  masterdata PL code and the label LIST of that conclusion, not a rule id;
* **dispatch** (G-g) — a handoff part with no named target routes through a pack table
  "use case → workflow" generated from the template's use-case ids (config
  ``dispatch``): a lookup part first, the handoff target bound to its result.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

TODO_AUTHOR = "TODO_AUTHOR"
COMPARE, ROUTE, HANDBACK = "compare", "route", "handback"
UNION, DUPLICATES, CONCLUSION = "union", "duplicates", "conclusion"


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

    def section(self, name: str) -> dict:
        return dict(self.cfg.get(name) or {})


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


# ── inputs (G-b) ─────────────────────────────────────────────────────────────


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
        elif entry.get("name"):
            out.append({"name": entry["name"], "type": entry.get("type") or "string",
                        "label": entry.get("label") or phrase, "required": True})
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


def _family(key: str) -> str | None:
    return key[4:].split(".", 1)[0] if key.startswith("mcp:") else None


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
    systems = {f for r in phase for f in map(_family, keys_of(r)) if f}
    if len(systems) < 2:
        return None
    words = [_norm(w) for w in spec.get("condition_words") or []]
    conditions = flow.wf_conditions.get(wf) or {}
    asks = any(r["type"] in set(spec.get("row_types") or []) for r in phase) or any(
        any(w in _norm(conditions.get(int(r["tt"]), "")) for w in words) for r in phase)
    return int(phase[-1]["tt"]) if asks else None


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


def handback_target(row: dict, flow: Flow) -> str | None:
    """The workflow code a row hands back to (``… → WF-…`` in its text), else ``None``."""
    spec = flow.section("handback")
    if not spec:
        return None
    m = re.search(spec["marker"], str(row.get("skill") or ""))
    return m.group(1) if m else None


def conclusion_table_name(flow: Flow) -> str:
    return f"{flow.team.lower()}_{flow.section('conclusions')['table']}"


def conclusion_table(flow: Flow, wfs: list[str]) -> dict:
    """The team table ``<team>_conclusions`` restricted to the pack's workflows ``wfs``."""
    from _pack_from_template_conclusions import table

    rows = [r for wf in wfs for r in flow.conclusions.get(wf) or []]
    return table(conclusion_table_name(flow), rows, flow.section("conclusions"))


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


__all__ = ["COMPARE", "CONCLUSION", "DUPLICATES", "conclusion_table", "conclusion_table_name", "Flow", "HANDBACK", "ROUTE", "TODO_AUTHOR", "UNION",
           "asks_duplicates", "compare_row", "comparison_plan", "is_table_source",
           "union_inputs",
           "handback_target", "is_attachment", "is_ticket_started", "order_parts",
           "produces_evidence", "route_binding", "route_table", "route_table_name",
           "with_notify_key", "workflow_inputs"]
