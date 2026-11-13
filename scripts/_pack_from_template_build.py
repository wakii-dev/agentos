"""Pure build side of ``scripts/pack_from_template.py``: template rows -> pack v2 drafts.

No I/O but the library packs, no DB, no LLM (spec T-2, R-21). Same input ⇒ byte-identical
output: template order, steps by TT (parts by key order), JSON keys sorted.

Mapping rule (R-21 — reuse first)
=================================
A template row has one or more definition keys (``gen-dwf-inventory.definition_keys``:
MCP family + tool, or skill type + verb phrase). A library definition answers EACH key it
declares in ``spec.provenance.library_key(s)`` (alternatives); an MCP definition without
that declaration answers the composite ``mcp:<family>.<tool>`` of the tools it calls. A
row becomes one step, or — when no single definition answers all its keys — consecutive
PARTS (``_pack_from_template_steps.cover``: one MCP op per skill), each:

* **mapped** — a published definition answering exactly the part's keys;
* **new** — nothing matches the key: ``skill_ref`` is the placeholder
  ``todo_new_skill@0.0.0`` and ``params.TODO_NEW_SKILL`` describes the definition to
  build ("cần skill mới");
* **notify** — a ``notify:<channel>`` key (config ``notify_channels``): the platform
  ``notify_send`` activity step, never a definition;
* **approval** / **human** — a platform ``approval`` step; a human-done row ("Người
  (agent chuẩn bị)…") is an approval with ``degrade_when_skipped`` (spec Design §T-2);
* **platform** / **dropped** — ``_pack_from_template_steps.platform_steps`` (Wave L).

Parts keep ``source_ref …#<TT>.<n>`` and ids ``s<TT>a…``, chained by ``depends_on`` in
order (the row's place in the chain — and every approval ancestor — is unchanged).
Markers ``TODO_AUTHOR`` / ``TODO_NEW_SKILL`` are what the author fills and lint (T-3,
check 8) refuses — a draft is never seedable (``drafts/`` is not discovered).
"""
from __future__ import annotations

import collections
import copy
import json
import re

import _pack_from_template_flow as FLOW
import _pack_from_template_parts as PARTS
import _pack_from_template_rows as ROWS
import _pack_from_template_steps as STEPS
from _pack_from_template_library import (  # noqa: F401 — re-exported (tests, report)
    BuildError, LibDef, _pick, _semver_key, entry_keys, load_library, mcp_key,
)
from _pack_from_template_source import CATALOG, INVENTORY

from services.runtime.tools.mcp_gate import ENFORCED_APPROVAL_GUARD

TODO_AUTHOR = "TODO_AUTHOR"
TODO_NEW_SKILL = "TODO_NEW_SKILL"
PLACEHOLDER_REF = {"skill_id": "todo_new_skill", "version": "0.0.0"}
TOKEN_STRATEGY = "skill_owner_secret"
PACK_VERSION = "0.1.0"
HUMAN_PREFIX = "Người ("  # "Người (agent chuẩn bị)": a person does it, the agent prepares
MAPPED, PARTIAL, NEW, APPROVAL, HUMAN = "mapped", "partial", "new", "approval", "human"

_ID = re.compile(r"[^a-z0-9]+")
_LEVEL = re.compile(r"^L([0-5])")
_HUMP = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _snake(text: str) -> str:
    return _ID.sub("_", text.lower()).strip("_")


def _tool_suffix(tool: str) -> str:
    """A step-id suffix from an MCP tool name: ``jira_get_issue`` as is, an aegis camelCase
    name split at its humps (``getOrderByOrderCode`` → ``get_order_by_order_code``) — a
    step id is ``^[a-z][a-z0-9_]*$`` (worker-pack schema), never the raw tool name."""
    return _snake(_HUMP.sub("_", tool))


def match(keys: list[str], library: list[LibDef]) -> tuple[str, LibDef | None, list[str]]:
    """``(status, definition, uncovered keys)`` for one row's definition keys."""
    wanted = frozenset(keys)
    exact = [d for d in library if d.keys == wanted]
    if exact:
        return MAPPED, _pick(exact), []
    sub = [d for d in library if d.keys < wanted]
    if sub:
        best = _pick(sub)
        return PARTIAL, best, [k for k in keys if k not in best.keys]
    return NEW, None, list(keys)


def _level(text: str) -> str:
    m = _LEVEL.match(text or "")
    if not m:
        raise BuildError(f"delegation level {text!r} does not start with L0..L5")
    return f"L{m.group(1)}"


def _proposed_id(key: str) -> str:
    if key.startswith("mcp:"):
        fam, tool = key[4:].split(".", 1)
        return "sk_" + _snake(f"{fam}_{tool}")
    import hashlib

    kind = key.split(":", 1)[0]
    return f"sk_{_snake(kind)}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}"


def _row_kind(row: dict) -> str:
    if row["type"] == "approval":
        return APPROVAL
    if row["who"].startswith(HUMAN_PREFIX):
        return HUMAN
    return "skill"


def _approver_hint(who: str, hints: dict) -> str:
    """The template's free-text "Ai làm" → the pack's approver hint, through the config
    table (one place; keeps legacy tokens of the template out of pack data). Unmapped ⇒
    fail loud so a new value in the template is reviewed, not copied."""
    if who not in hints:
        raise BuildError(f"'Ai làm' value {who!r} has no entry in config approver_hints")
    return hints[who]


def _steps(row: dict, prev: str | None, library: list[LibDef], src: str, hints: dict,
           channels: dict, flow: FLOW.Flow | None = None,
           wf_ctx: dict | None = None) -> list[tuple[dict, dict]]:
    """``[(step | None, mapping record)]`` for one template row: one step, or the parts of
    ``_pack_from_template_steps.cover`` + ``_pack_from_template_parts`` (S1d)."""
    flow = flow or FLOW.Flow()
    wf_ctx = wf_ctx if wf_ctx is not None else {}
    kind = _row_kind(row)
    keys = FLOW.with_audience_key(row, FLOW.with_notify_key(
        row, [k for k, _ in INVENTORY.definition_keys(row)], flow, channels), flow)
    keys = ROWS.with_reviewed_notify(keys, CATALOG.reviewed(row), channels, BuildError)
    binding = CATALOG.bind(row)
    tt = int(row["tt"])
    rec0 = {"wf": row["wf"], "tt": tt, "worker": row["worker"], "row_keys": keys,
            "mcp": sorted(binding), "type": row["type"]}
    if kind in (APPROVAL, HUMAN):
        PARTS.forget_ref(wf_ctx)  # a person step between: no ref flows past it (S2b)
        base = {"title": row["skill"], "depends_on": [prev] if prev else [],
                "source_ref": f"{src}#{tt}"}
        step = {**base, "id": f"s{tt:02d}_{'approval' if kind == APPROVAL else 'human_task'}",
                "type": "approval", "approver_role": TODO_AUTHOR,
                "payload": {"summary": row["skill"],
                            "approver_hint": _approver_hint(row["who"], hints)}}
        # The gate only counts a GUARDED approval for an L3+ write (pre-TD-1216 auto-
        # approved guardless ones) — the build seam's guard (mcp_gate.govern_mcp_writes).
        step["guard"] = ENFORCED_APPROVAL_GUARD
        if kind == HUMAN:
            step["guard"] = TODO_AUTHOR
            step["degrade_when_skipped"] = {
                "reason": f"{TODO_AUTHOR}: một câu cho người dùng khi bước người làm bị bỏ qua"}
        return [(step, {**rec0, "keys": keys, "part": None, "status": kind, "ref": None,
                        "uncovered": [], "servers": {}})]
    done = STEPS.platform_steps(row, CATALOG, match(keys, library)[0] != NEW, flow.cfg, prev,
                                src, rec0, BuildError, TODO_AUTHOR)
    if done is not None:  # Wave L: a row the platform handles itself (or none at all)
        PARTS.forget_ref(wf_ctx)
        return done
    parts = STEPS.cover(keys, library, match, (MAPPED, PARTIAL, NEW), channels, BuildError)
    parts = ROWS.pin_definitions(parts, CATALOG.reviewed(row),
                                 lambda sid: PARTS._definition(library, sid, BuildError), mcp_key)
    parts = ROWS.logic_parts(parts, row, flow.cfg, flow.team, library,
                             lambda sid: PARTS._definition(library, sid, BuildError),
                             (MAPPED, NEW))
    parts = ROWS.split_writes(parts, row, flow.cfg)
    parts = ROWS.file_parts(parts, row, flow.cfg,
                            lambda sid: PARTS._definition(library, sid, BuildError), MAPPED)
    channel = ROWS.device_channel(row, CATALOG, flow.cfg, binding)
    if channel:
        parts = ROWS.device_parts(parts, row, flow.cfg, NEW)
    parts = PARTS.extend(parts, row, flow, wf_ctx, library, (MAPPED, NEW), BuildError)
    parts = PARTS.after_parts(parts, CATALOG.reviewed(row), library, MAPPED, mcp_key, BuildError)
    out: list[tuple[dict, dict]] = []
    for (status, d, part, special), (prefix, ref_tt) in zip(
            parts, STEPS.part_ids(tt, len(parts)), strict=True):
        title = row["skill"] if len(parts) == 1 else f"{row['skill']} ({ref_tt})"
        base = {"title": title, "depends_on": [prev] if prev else [],
                "source_ref": f"{src}#{ref_tt}"}
        rec = {**rec0, "keys": part, "part": None if len(parts) == 1 else ref_tt,
               "status": status, "ref": None, "uncovered": [], "servers": {}}
        if status == STEPS.NOTIFY:
            step = STEPS.notify_step(base, f"{prefix}_notify",
                                     STEPS.notify_channel(part[0], channels, BuildError))
        elif status == ROWS.DEVICE:
            step = ROWS.device_step(base, prefix, row, channel, flow.cfg)
            rec.update(status=ROWS.DEVICE, reason=step["recording"]["reason"])
            PARTS.after_step(step, None, flow, wf_ctx)
        elif status == NEW and flow.cfg.get(ROWS.PLACEHOLDER_ROWS):
            # S3i-gen: a person does it, with the stated reason (report keeps the backlog key)
            reason = ROWS.placeholder_reason(row, part, rec0.get("pending"), flow.cfg)
            step = ROWS.placeholder_step(base, prefix, row, reason, flow.cfg, TODO_AUTHOR,
                                         TODO_AUTHOR)
            rec.update(placeholder=reason)
            PARTS.forget_ref(wf_ctx)
        else:
            step, servers = _skill_step(base, prefix, row, part, d, binding,
                                        PARTS.suffix(special, flow))
            rec.update(ref=None if d is None else f"{d.skill_id}@{d.version}", servers=servers)
            PARTS.fill(step, special, flow, wf_ctx)
            PARTS.after_step(step, d, flow, wf_ctx)
        out.append((step, rec))
        prev = step["id"]
    return out


def _hitl_approval(flow: FLOW.Flow, wf: str, steps: list[dict], tt: int, src: str) -> list[dict]:
    """S3i-gen (config ``hitl_approval``): the use case names a person's check (column
    "HITL") but no row of the workflow is an approval ⇒ one approval at the end, its title
    the template's text — the check is a step, not a sentence in a sheet."""
    spec, cell = flow.section("hitl_approval"), _clean_cell(flow.hitl.get(wf, ""))
    if not spec or not cell or any(s["type"] == "approval" and not s["id"].endswith("_human_task")
                                   for s in steps):
        return []
    return [{"id": f"s{tt:02d}_approval", "type": "approval", "title": cell,
             "depends_on": [steps[-1]["id"]], "source_ref": f"{src}#HITL",
             "approver_role": TODO_AUTHOR, "guard": ENFORCED_APPROVAL_GUARD,
             "payload": {"summary": cell, "approver_hint": str(spec["approver_hint"])}}]


def _skill_step(base: dict, prefix: str, row: dict, keys: list[str], d: LibDef | None,
                binding: dict, suffix: str | None = None) -> tuple[dict, dict]:
    """``(step, servers it calls)``: a usage of ``d``, or the "cần skill mới" placeholder."""
    first = keys[0] if keys else ""
    if suffix is None:
        suffix = (_tool_suffix(first[4:].split(".", 1)[1]) if first.startswith("mcp:")
                  else _snake(row["type"]))
    step = {**base, "id": f"{prefix}_{suffix}", "type": "ai_generated"}
    # the reviewed binding, narrowed to the tools of THIS part's keys
    calls = {srv: sorted(t for t in tls if mcp_key(srv, t) in keys)
             for srv, tls in sorted(binding.items())}
    calls = {srv: tls for srv, tls in calls.items() if tls}
    if d is None:
        step["skill_ref"] = dict(PLACEHOLDER_REF)
        step["params"] = {TODO_NEW_SKILL: {
            "definition_keys": keys, "proposed_skill_id": _proposed_id(first),
            "skill_type": row["type"], "mcp": calls,
            "credential": "required" if calls else "none",
            **({"token_strategy": TOKEN_STRATEGY} if calls else {})}}
    else:
        if (calls or d.mcp_server) and d.credential != "required":
            raise BuildError(f"{row['wf']}#{row['tt']}: library {d.skill_id}@{d.version} "
                             "calls MCP but does not declare credential: required")
        step["skill_ref"] = {"skill_id": d.skill_id, "version": d.version}
        step["params"] = {p: TODO_AUTHOR for p in d.required_params}
    # Servers really called: the definition's own (an RSA one may sit on the alias
    # server), else the reviewed binding of a new part.
    servers: dict[str, set] = collections.defaultdict(set)
    if d is not None and d.mcp_server:
        servers[d.mcp_server].update(d.tools)
    elif d is None:
        for srv, tls in calls.items():
            servers[srv].update(tls)
    return step, {k: sorted(v) for k, v in servers.items() if v}


def _servers(records: list[dict], declared: dict | None = None) -> list[dict]:
    """Servers the steps call; one declared in ``workflow_inputs.read_servers`` keeps its
    declared wire + identity (one server, one identity); the level stays the tools' own."""
    declared = declared or {}
    tools: dict[str, set] = collections.defaultdict(set)
    for r in records:
        for srv, tls in r["servers"].items():
            tools[srv].update(tls)
    out = []
    for srv in sorted(tools):
        levels = [_level(CATALOG.TOOL_LEVEL[(srv, t)]) for t in tools[srv]]
        entry = {"server_key": srv, "display_name": CATALOG.SERVER_INDEX[srv][1],
                 "token_strategy": TOKEN_STRATEGY, "delegation_level": max(levels),
                 "allow_tools": sorted(tools[srv])}
        own = {k: v for k, v in declared.get(srv, {}).items() if k != "delegation_level"}
        out.append({**entry, **copy.deepcopy(own)})
    return out


def _read_servers(pack: dict, cfg: dict) -> list[dict]:
    """The READ-ONLY servers (config ``workflow_inputs.read_servers``) the generated input
    data reads with no step of its own (an ``x-agentos-derive`` read, spec access-request-
    chat-self-service R-21), each with exactly the tools read — so a draft passes the
    loader's derive check on its own; the finish keeps them (``_pack_from_template_finish``)."""
    from _pack_from_template_finish import authored_reads

    declared = (cfg.get("workflow_inputs") or {}).get("read_servers") or {}
    called = {s["server_key"] for s in pack["mcp_servers"]}
    return [{"server_key": key, **copy.deepcopy(declared[key]), "allow_tools": sorted(tools)}
            for key, tools in sorted(authored_reads(pack).items())
            if key in declared and key not in called]


def workflow_id(team: str, wf: str) -> str:
    body = _snake(wf.removeprefix("WF-"))
    return f"wf_{body}" if body.startswith(team.lower()) else f"wf_{team.lower()}_{body}"


#: A list bullet inside a (whitespace-collapsed) template cell: " - x", " -x", " • x".
_BULLET = re.compile(r"\s[-•*]\s?(?=\S)")


def _clean_cell(text: str) -> str:
    """One template cell as one line: list bullets → ", " (none right after a ":" or at
    the start), spaces collapsed, an empty cell ("None") → ""."""
    out = " ".join(str(text or "").split())
    if out == "None":
        return ""
    out = re.sub(r"^[-•*]\s*", "", out)
    out = _BULLET.sub(", ", out).replace(" :", ":").replace(":,", ":")
    return out.strip(" ,")


def describe_workflow(wf_name: str, rows: list[dict], text: dict | None,
                      trigger: str = "") -> str:
    """The workflow description, from TEMPLATE data only (the config says which columns).

    First sentence = what distinguishes this workflow — the use-case row's ``summary``
    columns (it becomes a generated intent example, ``intent.examples``), else — no
    use-case row, or one that only repeats the name — the workflow name and its own
    steps. Then the
    ``details`` columns (``label: text.``) and the trigger text. Never a constant: two
    workflows sharing a description is a :class:`BuildError` (``build_all``)."""
    # ";" inside a summary cell is a list separator, not a sentence end
    summary = " – ".join(p for p in (_clean_cell(x).replace(";", ",").rstrip(".;:, ")
                                     for x in (text or {}).get("summary") or []) if p)
    name = _clean_cell(wf_name).rstrip(".;:, ")
    if not summary or summary.casefold() == name.casefold():
        # nothing beyond the name ⇒ the name + its own steps (the name alone would add
        # no example beyond the name templates)
        steps = ", ".join(_clean_cell(r["skill"]) for r in rows if _clean_cell(r["skill"]))
        summary = f"{name}: {steps}" if steps else name
    parts = [summary.rstrip(".;:, ") + "."]
    for label, value in (text or {}).get("details") or []:
        value = _clean_cell(value)
        if value:
            parts.append(f"{label}: {value.rstrip('.;:, ')}.")
    if _clean_cell(trigger):
        parts.append(f"Kích hoạt: {_clean_cell(trigger).rstrip('.;:, ')}.")
    return " ".join(parts)


def build_pack(worker: dict, rows: list[dict], wf_tenants: dict, wf_trigger: dict,
               library: list[LibDef], slug: str, label: str,
               hints: dict, wf_text: dict | None = None,
               notify_channels: dict | None = None,
               flow: FLOW.Flow | None = None) -> tuple[str, dict, list[dict]]:
    """``(file stem, pack, mapping records)`` for one worker (``flow``: S1d rules)."""
    from services.runtime.workers.persona_name import normalise_persona_name

    team, code = worker["team"], worker["code"]
    pack_id = f"{team.lower()}-{code.lower()}-{slug}"
    by_wf: dict[str, list[dict]] = collections.OrderedDict()
    for r in rows:
        by_wf.setdefault(r["wf"], []).append(r)
    flow = flow or FLOW.Flow(team=team)
    workflows, records, tenants, uses_routes = [], [], set(), False
    concluding: list[str] = []
    for wf, wf_rows in by_wf.items():
        wf_rows = ROWS.order_rows(sorted(wf_rows, key=lambda r: int(r["tt"])), flow.cfg)
        tts = [int(r["tt"]) for r in wf_rows]
        if len(set(tts)) != len(tts):
            raise BuildError(f"{wf}: duplicate TT {tts}")
        steps, prev = [], None
        src = f"{label}!Worker-Workflow-Skill:{wf}"
        wf_ctx = {"workflow_id": lambda code: workflow_id(team, code), "worker_code": code,
                  "compare_tt": FLOW.compare_row(
                      flow, wf, wf_rows, lambda r: [k for k, _ in INVENTORY.definition_keys(r)])}
        for r in wf_rows:
            for step, rec in _steps(r, prev, library, src, hints, notify_channels or {},
                                    flow, wf_ctx):
                records.append(rec)
                if step is not None:  # None = a dropped platform row (report only)
                    steps.append(step)
                    prev = step["id"]
        if not steps:  # every row handled outside a workflow (platform_rows): report only
            continue
        steps += _hitl_approval(flow, wf, steps, max(tts) + 1, src)
        uses_routes = uses_routes or bool(wf_ctx.get("uses_routes"))
        concluding += [wf] if wf_ctx.get("uses_conclusions") else []
        tenants.update(wf_tenants[wf])
        desc = describe_workflow(wf_rows[0]["wf_name"], wf_rows, (wf_text or {}).get(wf),
                                 wf_trigger.get(wf, ""))
        definition = {"workflow_id": workflow_id(team, wf), "name": wf_rows[0]["wf_name"],
                      "domain": team.lower(), "tenant_timezone": "Asia/Ho_Chi_Minh",
                      "steps": steps}
        inputs = FLOW.workflow_inputs(flow, wf)
        if inputs is not None:
            definition["inputs"] = inputs
        workflows.append({
            "id": workflow_id(team, wf), "name": wf_rows[0]["wf_name"], "description": desc,
            "domain": team.lower(), "version": "1.0.0", "status": "tested",
            "source_ref": src, "data_purpose": f"{TODO_AUTHOR}: mục đích xử lý dữ liệu (R-15)",
            "data_classes": [], "triggers": [{"kind": "chat"}], "definition": definition})
    pack = {
        "pack_id": pack_id, "pack_version": PACK_VERSION, "schema": 2,
        "requested_by": TODO_AUTHOR, "built_by": "scripts/pack_from_template.py",
        "_comment": [
            f"DRAFT generated from {label} by scripts/pack_from_template.py — do not "
            "hand-edit; regenerate. Not seeded (drafts/ is outside the loader's discovery).",
            f"{TODO_AUTHOR}: worker.owner_sub, approver_role, params, guards, data_purpose, "
            "intent (>=8/>=3), golden, schedule/ticket triggers — then lint (T-3).",
            f"{TODO_NEW_SKILL}: steps on todo_new_skill@0.0.0 need a library definition first.",
        ],
        "worker": {"worker_id": f"wk_{team.lower()}_{code.lower()}",
                   "display_name": normalise_persona_name(worker["name"]),
                   "description": worker["scope"] or worker["name"],
                   "owner_sub": TODO_AUTHOR, "visibility": "tenant", "workplace": "cluster",
                   "delegation_level": int(_level(worker["level"])[1]), "status": "active",
                   "version": "1.0.0"},
        "mcp_servers": _servers(records, (flow.cfg.get("workflow_inputs") or {}).get(
            "read_servers")),
        "workflows": workflows,
        "intent_labels": [f"workflow:{w['id']}" for w in workflows],
    }
    pack["mcp_servers"] = sorted(pack["mcp_servers"] + _read_servers(pack, flow.cfg),
                                 key=lambda s: s["server_key"])
    if uses_routes:
        pack["tables"] = [FLOW.route_table(flow)]
    if concluding:
        pack["tables"] = [*(pack.get("tables") or []), FLOW.conclusion_table(flow, concluding, code)]
    tenants = sorted(tenants)
    if len(tenants) > 1:
        pack["deployment"] = {"kind": "ho_shared", "tenants": tenants}
        # G-c: a workflow the template scopes to fewer tenants installs only there
        scoped = {workflow_id(team, wf): sorted(wf_tenants[wf]) for wf in by_wf
                  if sorted(wf_tenants[wf]) != tenants}
        if scoped:
            pack["deployment"]["workflow_tenants"] = scoped
    else:
        pack["tenant_id"] = tenants[0]
        pack["deployment"] = {"kind": "tenant"}
    return pack_id, pack, records


def build_all(data: dict, library: list[LibDef], cfg: dict) -> tuple[dict, list[dict]]:
    """``({stem: pack}, records)`` for every worker of every configured template."""
    slugs = cfg["slugs"]
    labels = {t["team"]: t["label"] for t in cfg["templates"]}
    by_worker = collections.defaultdict(list)
    for s in data["skills"]:
        by_worker[s["worker"]].append(s)
    packs, records = {}, []
    flows = {team: _flow(team, data, cfg) for team in labels}
    for w in data["workers"]:
        if w["code"] not in slugs:
            raise BuildError(f"worker {w['code']} has no English slug in config slugs")
        if not by_worker.get(w["code"]):
            raise BuildError(f"worker {w['code']} has no skill rows")
        stem, pack, recs = build_pack(w, by_worker[w["code"]], data["wf_tenants"],
                                      data["wf_trigger"], library, slugs[w["code"]],
                                      labels[w["team"]], cfg["approver_hints"],
                                      data.get("wf_text") or {},
                                      cfg.get("notify_channels") or {}, flows[w["team"]])
        packs[stem] = pack
        for r in recs:
            r["pack"] = stem
        records += recs
    _check_distinct_descriptions(packs)
    return packs, records


def _flow(team: str, data: dict, cfg: dict) -> FLOW.Flow:
    """The S1d workflow rules of one template: its input cells, step conditions and the
    dispatch routes (every ticket-started use-case workflow, template order)."""
    codes = list(dict.fromkeys(s["wf"] for s in data["skills"] if s["team"] == team))
    codes_set = set(codes)
    base = FLOW.Flow(team=team, cfg=cfg, wf_inputs=dict(data.get("wf_inputs") or {}),
                     wf_conditions=dict(data.get("wf_conditions") or {}))
    routes = tuple((c, workflow_id(team, c)) for c in codes if FLOW.is_ticket_started(base, c))
    import _pack_from_template_conclusions as CONC

    spec = cfg.get("conclusions") or {}
    codes = (data.get("pl_codes") or {}).get(team) or {}
    conclusions = {wf: CONC.rows(wf, project, cell, codes, spec)
                   for wf, (project, cell) in (data.get("wf_conclusions") or {}).items()
                   if wf in codes_set} if spec else {}
    replies = frozenset(wf for wf, (_p, cell) in (data.get("wf_conclusions") or {}).items()
                        if wf in codes_set and FLOW.concludes_with_reply(cell, base))
    return FLOW.Flow(team=team, cfg=cfg, wf_inputs=base.wf_inputs,
                     wf_conditions=base.wf_conditions, routes=routes,
                     conclusions={wf: r for wf, r in conclusions.items() if r},
                     replies=replies, hitl={wf: c for wf, c in (data.get("wf_hitl") or {}).items()
                                            if wf in codes_set})


def _check_distinct_descriptions(packs: dict) -> None:
    """Every generated workflow is described differently (its first sentence is an
    intent example — identical text routes nowhere). Fail loud, naming both."""
    seen: dict[str, str] = {}
    for stem, pack in sorted(packs.items()):
        for wf in pack["workflows"]:
            other = seen.setdefault(wf["description"], wf["id"])
            if other != wf["id"]:
                raise BuildError(f"workflows {other} and {wf['id']} ({stem}) share the "
                                 f"description {wf['description']!r} — add a distinguishing "
                                 "column to the template config 'description'")


def dump(pack: dict) -> str:
    return json.dumps(pack, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


__all__ = ["APPROVAL", "BuildError", "HUMAN", "LibDef", "MAPPED", "NEW", "PARTIAL",
           "PLACEHOLDER_REF", "TODO_AUTHOR", "TODO_NEW_SKILL", "build_all", "build_pack",
           "describe_workflow", "dump", "entry_keys", "load_library", "match",
           "workflow_id"]
