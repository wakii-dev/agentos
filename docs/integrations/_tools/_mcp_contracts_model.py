"""Model of the per-system MCP tool contract spec (``build_mcp_tool_contracts.py``).

Everything is DERIVED from repo data; nothing is typed per system or per tool here:
  * systems, tools, levels, auth hint, tenant hint, data classes, alias expansion:
    ``build_mcp_requirements.build_model()`` (one loader set, not a second one);
  * the contract of each tool (schemas, examples, idempotency, file refs):
    ``tools/mcp_mock/fixtures/<server>.json``;
  * which step of which workflow calls a tool, with what params, and which output fields
    later steps read (``${step.field}``, guards, ``for_each``): the AMS / HR worker packs;
  * the date a system is needed: the published plan ``docs/project/factory-onboarding-plan.html``;
  * the open data items: ``docs/integrations/open-questions-hr-ams.md``.

Volume is an ESTIMATE from the triggers; its assumptions are the documented constants below.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import build_mcp_requirements as req
from mcp_endpoint_sheet import _ROOT  # noqa: F401 — puts the repo root on sys.path

from services.runtime.tools.mcp_targets import call_targets  # noqa: E402
from _mcp_contracts_sources import (
    _mentions,
    open_items,
    plan_schedule,
    workflow_code,
    working_days_before,
)

ROOT = req.ROOT
PACK_DIR = req.PACK_DIR
#: The AMS / HR digital-worker packs this spec serves (``library-*`` are definitions).
WORKER_PACK_GLOBS = ("ams-*.json", "hr-*.json")

#: Volume assumptions (estimate, stated in the document): runs per day of a chat-started
#: workflow, tickets per day per tenant reaching a ticket-triggered workflow, and the poll
#: of a ticket trigger running around the clock.
CHAT_RUNS_PER_DAY = 10
TICKET_RUNS_PER_DAY = 20
FOR_EACH_TYPICAL = 1
SECONDS_PER_DAY = 86400

UNATTENDED = ("lịch", "poll ticket", "sau duyệt")
REF_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)")


@dataclass
class Use:
    """One workflow step that calls the tool."""
    workflow: str
    pack: str
    step: str
    title: str
    params: dict
    after_approval: bool
    for_each_max: int = 0


@dataclass
class ToolDoc:
    tool: req.Tool
    contract: dict
    uses: list[Use] = field(default_factory=list)
    #: dotted output field (``issues``, ``issues[].key``) → ["<workflow>/<step>", ...]
    used_fields: dict[str, list[str]] = field(default_factory=dict)
    modes: list[str] = field(default_factory=list)
    calls_day: float = 0.0
    calls_day_max: float = 0.0
    implicit: str = ""          #: why AgentOS calls it without a step (download / poll)
    on_aegis: str = ""          #: already registered on aegis (pack transport)

    @property
    def key(self) -> tuple[str, str]:
        return self.tool.server, self.tool.name


@dataclass
class Workflow:
    id: str
    pack: str
    name: str
    worker: str
    triggers: list[dict]
    tenants: list[str]
    data_classes: list[str]
    steps: list[dict]
    code: str = ""
    dw: str = ""
    date: str = ""
    blocked: str = ""


@dataclass
class SysDoc:
    system: req.System
    tools: list[ToolDoc]
    workflows: list[Workflow]
    date: str
    deadline: str
    tenants: list[str]
    data_items: list[str]
    legal_items: list[str]
    calls_day: float
    calls_day_max: float


# ── packs ────────────────────────────────────────────────────────────────────────────
def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def worker_packs() -> list[tuple[str, dict]]:
    paths = sorted({p for g in WORKER_PACK_GLOBS for p in PACK_DIR.glob(g)})
    return [(p.stem, _load(p)) for p in paths]


def _library_skills() -> dict[str, dict]:
    return {s["skill_id"]: s for p in sorted(PACK_DIR.glob("library-*.json"))
            for s in _load(p).get("skills", [])}


def step_tools(step: dict, lib: dict[str, dict]) -> list[tuple[str, str]]:
    """(server, tool) a step calls: the MCP operations of its skill spec (library or inline)."""
    skill = lib.get((step.get("skill_ref") or {}).get("skill_id"))
    spec = (skill or {}).get("spec") or (step.get("config") or {}).get("skill_spec") or {}
    # A bound op (``${server}``/``${tool}`` + allowed_targets, spec ams-log-trace-multi-chain
    # AD-4) calls each listed pair; a literal op its one pair (the shared reader rule).
    out = [pair for op in spec.get("operations", [])
           if (op.get("params") or {}).get("source") == "mcp"
           for pair in call_targets(op["params"])]
    if not out and skill and skill.get("mcp_server"):
        out = [(skill["mcp_server"], t) for t in skill.get("tools") or []]
    return sorted(set(out))


def _flows(pack: dict) -> list[dict]:
    return pack.get("workflows") or ([pack["workflow"]] if pack.get("workflow") else [])


def _after_approval(steps: dict[str, dict], sid: str) -> bool:
    seen, todo = set(), list(steps[sid].get("depends_on") or [])
    while todo:
        cur = todo.pop()
        if cur in seen or cur not in steps:
            continue
        seen.add(cur)
        if steps[cur].get("type") == "approval":
            return True
        todo.extend(steps[cur].get("depends_on") or [])
    return False


def _field_refs(flow: dict, producer: str) -> dict[str, set[str]]:
    """Output fields of step ``producer`` that OTHER steps read → {field: {reader step}}."""
    out: dict[str, set[str]] = defaultdict(set)
    for step in flow["definition"]["steps"]:
        if step["id"] == producer:
            continue
        text = json.dumps(step, ensure_ascii=False)
        for sid, fld in REF_RE.findall(text):
            if sid == producer:
                out[fld].add(step["id"])
    return out


def _loop_refs(flow: dict, producer: str) -> dict[str, set[str]]:
    """``for_each`` over a list of ``producer``: ``item.X`` reads ``<list>[].X`` (or, over a
    looped producer's ``items``, the producer's own field ``X``)."""
    by_id = {s["id"]: s for s in flow["definition"]["steps"]}
    out: dict[str, set[str]] = defaultdict(set)
    for step in flow["definition"]["steps"]:
        loop = step.get("for_each") or {}
        m = re.fullmatch(r"\$\{([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\}", str(loop.get("over", "")))
        if not m or m.group(1) != producer:
            continue
        var, lst = loop.get("as") or "item", m.group(2)
        looped = bool(by_id[producer].get("for_each")) and lst == "items"
        body = json.dumps({k: v for k, v in step.items() if k != "for_each"}, ensure_ascii=False)
        for sub in set(re.findall(r"\b" + re.escape(var) + r"\.([A-Za-z_][A-Za-z0-9_]*)", body)):
            out[sub if looped else f"{lst}[].{sub}"].add(step["id"])
    return out


def output_fields(schema: dict, prefix: str = "") -> list[tuple[str, dict, bool]]:
    """(dotted name, schema, required) of every output property, nested arrays/objects too."""
    rows = []
    req_set = set(schema.get("required") or [])
    for name, prop in sorted((schema.get("properties") or {}).items()):
        dotted = f"{prefix}{name}"
        rows.append((dotted, prop, name in req_set))
        item = prop.get("items") if prop.get("type") == "array" else None
        if isinstance(item, dict) and item.get("properties"):
            rows.extend(output_fields(item, dotted + "[]."))
        elif prop.get("properties"):
            rows.extend(output_fields(prop, dotted + "."))
    return rows


# ── volume ───────────────────────────────────────────────────────────────────────────
def _cron_count(part: str, lo: int, hi: int) -> int:
    if part == "*":
        return hi - lo + 1
    n = 0
    for piece in part.split(","):
        rng, _, step = piece.partition("/")
        a, _, b = (f"{lo}-{hi}" if rng == "*" else rng).partition("-")
        n += len(range(int(a), int(b or a) + 1, int(step or 1)))
    return n


def cron_runs_per_day(cron: str) -> float:
    minute, hour, dom, _month, dow = cron.split()
    days = 1.0 if dom == "*" else _cron_count(dom, 1, 31) / 30.0
    if dow != "*":
        days *= _cron_count(dow, 0, 6) / 7.0
    return _cron_count(minute, 0, 59) * _cron_count(hour, 0, 23) * days


def runs_per_day(flow: Workflow) -> float:
    total = 0.0
    for trig in flow.triggers:
        kind = trig.get("kind")
        if kind == "schedule":
            total += cron_runs_per_day(trig["cron"]) * max(len(flow.tenants), 1)
        elif kind == "ticket":
            total += TICKET_RUNS_PER_DAY * max(len(flow.tenants), 1)
        else:
            total += CHAT_RUNS_PER_DAY
    return total


def trigger_modes(flow: Workflow) -> set[str]:
    kinds = {t.get("kind") for t in flow.triggers}
    return ({"chat (có người)"} if "chat" in kinds else set()) | (
        {"lịch"} if "schedule" in kinds else set()) | (
        {"poll ticket"} if "ticket" in kinds else set())


# ── assembly ─────────────────────────────────────────────────────────────────────────
@dataclass
class Model:
    systems: list[SysDoc]
    flows: dict[str, Workflow]
    external: list[ToolDoc]
    deferred: list[dict]
    direct_tools: list[tuple[str, str, str | None]]
    totals: dict


def _flow_index(lib: dict) -> tuple[dict, dict, dict, dict, list]:
    """Walk the worker packs: workflows, step uses, read fields, poll calls, direct servers."""
    ready, blocked = plan_schedule()
    flows: dict[str, Workflow] = {}
    uses: dict[tuple[str, str], list[Use]] = defaultdict(list)
    fields: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    polls: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    direct = []
    for name, pack in worker_packs():
        dep = pack.get("deployment") or {}
        direct += [(s["server_key"], sorted(s.get("allow_tools") or []))
                   for s in pack.get("mcp_servers", []) if s.get("transport")]
        for f in _flows(pack):
            wid = f["id"]
            tenants = ((dep.get("workflow_tenants") or {}).get(wid) or dep.get("tenants")
                       or ([pack["tenant_id"]] if pack.get("tenant_id") else []))
            code = workflow_code(wid)
            date, dw = ready.get(wid, ("", ""))
            reason, bdw = blocked.get(code, ("", ""))
            worker = (pack.get("worker") or {}).get("display_name") or name
            flow = Workflow(wid, name, f.get("name") or f.get("title") or wid, worker,
                            f.get("triggers") or [], sorted(tenants), f.get("data_classes") or [],
                            f["definition"]["steps"], code,
                            _dw_label(dw or bdw, name, worker), date, reason)
            flows[wid] = flow
            by_id = {s["id"]: s for s in flow.steps}
            for step in flow.steps:
                for key in step_tools(step, lib):
                    loop = step.get("for_each") or {}
                    uses[key].append(Use(wid, name, step["id"], step.get("title", ""),
                                         step.get("params") or {},
                                         _after_approval(by_id, step["id"]),
                                         int(loop.get("max_items") or 0) if loop else 0))
                    refs = _field_refs(f, step["id"])
                    for fld, readers in _loop_refs(f, step["id"]).items():
                        refs[fld] |= readers
                    for fld, readers in refs.items():
                        fields[key][fld] |= {f"{wid}/{r}" for r in readers}
            for trig in flow.triggers:
                if trig.get("kind") == "ticket" and trig.get("tool"):
                    per_day = SECONDS_PER_DAY / float(trig["interval_s"]) * max(len(tenants), 1)
                    polls[(trig["server"], trig["tool"])].append((wid, per_day))
    return flows, uses, fields, polls, sorted(set((s, tuple(t)) for s, t in direct))


def _dw_label(plan_label: str, pack: str, worker: str) -> str:
    """The plan's DW label; when the plan only knows the pack id, the worker's own name."""
    return plan_label if plan_label and plan_label != pack else f"{worker} ({pack})"


def _tool_doc(tool: req.Tool, contract: dict, keys: list, flows, uses, fields, polls,
              share: int) -> ToolDoc:
    doc = ToolDoc(tool=tool, contract=contract)
    known = {name for name, _p, _r in output_fields(contract.get("output_schema") or {})}
    modes: set[str] = set()
    for key in keys:
        for use in uses.get(key, []):
            doc.uses.append(use)
            flow = flows[use.workflow]
            modes |= trigger_modes(flow)
            if use.after_approval:
                modes.add("sau duyệt")
            per_run = runs_per_day(flow) / share
            doc.calls_day += per_run * FOR_EACH_TYPICAL
            doc.calls_day_max += per_run * (use.for_each_max or 1)
        for fld, readers in fields.get(key, {}).items():
            if fld in known:
                doc.used_fields.setdefault(fld, [])
                doc.used_fields[fld] = sorted(set(doc.used_fields[fld]) | readers)
        for wid, per_day in polls.get(key, []):
            modes.add("poll ticket")
            doc.implicit = f"Trigger ticket của {wid} gọi tool này định kỳ để tìm việc mới."
            doc.calls_day += per_day / share
            doc.calls_day_max += per_day / share
    doc.uses.sort(key=lambda u: (u.workflow, u.step))
    doc.modes = sorted(modes)
    return doc


def _download_docs(sysdocs: list[ToolDoc], server: str, contracts: dict) -> list[ToolDoc]:
    """The download tool a needed tool's file-ref output names (``x-agentos-download-tool``):
    the platform calls it by itself, so the system must serve it."""
    have = {d.tool.name for d in sysdocs}
    out = []
    for doc in sysdocs:
        for name in sorted(_download_tools(doc.contract.get("output_schema") or {})):
            if name in have or (server, name) not in contracts:
                continue
            contract = contracts[(server, name)]
            inputs = req._inputs(contract, [])
            tool = req.Tool(server=server, name=name, effect=contract.get("effects", "read"),
                            level=req._level(contract.get("delegation_level", "")),
                            idempotency=contract.get("idempotency", "none"), inputs=inputs,
                            outputs=req._outputs(contract), outputs_detail="",
                            dry_run=False, workflows=[], example=req._example(contract, inputs))
            dl = ToolDoc(tool=tool, contract=contract,
                         implicit=f"Nền tảng tự gọi khi {doc.tool.name} trả về ref tệp.")
            dl.used_fields = {f: ["nền tảng (nạp tệp)"] for f, _p, _r in
                              output_fields(contract.get("output_schema") or {})}
            out.append(dl)
            have.add(name)
    for dl in out:   # inherits the workflows of every tool that returns refs
        dl.tool.workflows = sorted({w for d in sysdocs for w in d.tool.workflows
                                    if dl.tool.name in _download_tools(
                                        d.contract.get("output_schema") or {})})
    return out


_download_tools = req.download_tools


def build() -> Model:
    base = req.build_model()
    contracts, lib = req._contracts(), _library_skills()
    flows, uses, fields, polls, direct = _flow_index(lib)
    aliases = req.aliases()
    items = open_items()

    def doc_for(tool: req.Tool) -> ToolDoc:
        keys = [(tool.server, tool.name)] + ([(tool.via_alias, tool.name)]
                                             if tool.via_alias else [])
        contract = contracts.get(keys[0]) or contracts[keys[-1]]
        share = len(aliases.get(tool.via_alias, [])) if tool.via_alias else 1
        return _tool_doc(tool, contract, keys, flows, uses, fields, polls, max(share, 1))

    systems = []
    for system in base.systems:
        docs = [doc_for(t) for t in system.tools if not t.implicit_of]
        docs += _download_docs(docs, system.key, contracts)
        wf_ids = sorted({w for d in docs for w in d.tool.workflows})
        wfs = [flows[w] for w in wf_ids if w in flows]
        dates = sorted(w.date for w in wfs if w.date)
        codes = {w.code for w in wfs}
        mention = [(sec, line) for sec, line in items if _mentions(line, system.key, codes)]
        systems.append(SysDoc(
            system=system, tools=docs, workflows=wfs, date=dates[0] if dates else "",
            deadline=working_days_before(dates[0], 2) if dates else "",
            tenants=sorted({t for w in wfs for t in w.tenants}),
            data_items=[line for sec, line in mention if not sec.startswith("6.")],
            legal_items=[line for sec, line in mention if sec.startswith("6.")],
            calls_day=sum(d.calls_day for d in docs),
            calls_day_max=sum(d.calls_day_max for d in docs)))
    systems.sort(key=lambda s: (s.date or "9999", s.system.key))
    external = [doc_for(t) for t in base.external]

    covered = {k for s in systems for d in s.tools
               for k in [d.key] + ([(d.tool.via_alias, d.tool.name)] if d.tool.via_alias else [])}
    covered |= {d.key for d in external}
    covered |= {(srv, t) for srv, tools in direct for t in tools}
    missing = sorted(set(uses) - covered)
    if missing:
        raise SystemExit(f"tools used by a worker pack but absent from the spec: {missing}")
    tools = [d for s in systems for d in s.tools]
    totals = {"systems": len(systems), "tools": len(tools),
              "reads": sum(d.tool.effect == "read" for d in tools),
              "writes": sum(d.tool.effect == "write" for d in tools),
              "workflows": len({w for d in tools for w in d.tool.workflows})}
    return Model(systems=systems, flows=flows, external=external, deferred=base.deferred,
                 direct_tools=[(server, tool, contracts.get((server, tool), {}).get("verified_against"))
                               for server, tool in sorted({(s, t) for s, ts in direct for t in ts})],
                 totals=totals)
