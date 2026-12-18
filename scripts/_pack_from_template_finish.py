"""``--finish`` of ``scripts/pack_from_template.py``: draft + authoring overlay → finished pack.

A finished worker pack is NEVER hand-edited: it is the generated draft with the author's
values merged in, deterministically (factory S1d). The overlay
``packs/authoring/<stem>.json`` holds ONLY authored values; a structural need (a step,
an id, a skill) goes to the generator. Shape::

    {"_comment": [...],
     "include_workflows": ["<fragment>", …] (appended workflows: ``_pack_from_template_include``),
     "pack": {"pack_version", "requested_by", "_comment", "portals" (hr-07b R-21, as-is),
              "worker": {"owner_sub", "display_name", "description",
                         "org_unit" (department slug, resolved by the loader)},
              "tenant_params", "tables" (each may carry "provenance" / "owner",
                                         spec wf-readiness R-5; passed through as-is; a
                                         generated table only with "extends": true —
                                         ``_pack_from_template_tables``),
              "mcp_servers": {"<server_key>": {how the server is reached + whose token:
                              "display_name", "token_strategy", "transport", "base_url",
                              "credential_system", "credential_headers"}}},
     "workflows": {"<id>": {"deploy": false | absent, "status", "data_purpose",
                            "name" (the author's wording; also ``definition.name``),
                            "tenants" (→ ``deployment.workflow_tenants.<id>``: an
                                       ``ho_shared`` pack only, a non-empty subset of
                                       ``deployment.tenants``),
                            "data_classes", "intent", "golden", "triggers",
                            "declared_gaps" (wf-readiness R-5: gaps the pack cannot
                                             infer — copied onto the workflow as-is),
                            "next_steps" (into ``definition``: chips after a confirm),
                            "result_steps" (into ``definition``: the steps whose table the
                                            run page shows, run_result_tables — a step id
                                            or {"step", "columns": display order,
                                            "labels", "value_labels", and on the first
                                            item "headline" + "key_columns"}),
                            "approver_role" (of the generated notice approvals),
                            "include_blocks" (reusable steps: ``_pack_from_template_blocks``),
                            "inputs": [{"name", …attrs}],          # merged by name
                                       (a file input may carry "provenance" / "owner")
                            "steps": {"<step id>": {"params" (merged by key),
                                      "config" (merged by key, an activity step's
                                      config), "approver_role", "guard",
                                      "degrade_when_skipped", "inputs", "for_each", "skill_ref",
                                      "payload" (merged by key, an approval card),
                                      "editable_inputs" (an approval: inputs the approver may
                                      change, R-10), "amend_recheck_guard" (false: no own-guard re-check),
                                      "title" (the author's wording when the template cell is stale;
                                      the step stays generated), "approval_text" / "approval_condition",
                                      "omit": true (drop a generated step the owner does
                                      not want; refused while another step needs it)}}}}}

Rules (all fail loud, ``FinishError``): an unknown key, workflow or step id is refused;
a ``TODO_AUTHOR`` / ``TODO_NEW_SKILL`` left anywhere is refused. Generic consequences
of ``deploy: false``: the workflow, its intent label and the MCP tools only it used go;
the pack must still deploy at least one workflow — a draft one or an included fragment
(``include_workflows``; spec hr-07a-econtract-import-prep AD-1), none ⇒ refused;
an ``ho_shared`` deployment narrows to the tenants of the deployed workflows
(``deployment.workflow_tenants``, authored ``tenants`` included; a scope equal to the
narrowed tenants is dropped). Across ALL finished packs (``widen_contracts``): a
dispatcher handoff (target bound at run time, ``allowed_targets``) must hand every
target the SAME inputs, so each target declares the union of the targets' required
inputs — its own stay required, the others are added optional (advanced) and flagged
``handoff_only: true`` (only the hand-off passes them: chat never asks for, reads nor
shows one — ``intent.slots.spec_from_input``; spec access-request-chat-self-service
R-3). A templated notice in a workflow declaring personal data gets an approval before
it (``_pack_from_template_notice``, TD-2035).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import _pack_from_template_names as NAMES
import _pack_from_template_notice as NOTICE
import _pack_from_template_tables as TABLES
from _pack_from_template_overlays import load_overlays

from services.runtime.intent.slots import HANDOFF_ONLY_KEY
from services.runtime.workforce_seed.pack_portals import check_portals

PACK_KEYS = {"pack_version", "requested_by", "_comment", "worker", "tenant_params", "tables",
             "mcp_servers", "portals", NAMES.FLAG_KEY}
#: Authored values of a generated server entry (merged by ``server_key``; the tools and the
#: level stay the generator's): identity + wire (spec mcp-aegis-jira-confluence R-1).
SERVER_KEYS = {"display_name", "token_strategy", "transport", "base_url", "credential_system",
               "credential_headers"}
WORKER_KEYS = {"owner_sub", "display_name", "description", "org_unit"}
#: Authored worker values that must be non-empty text (spec hr-bhxh-worker-consolidation R-6).
WORKER_TEXT_KEYS = {"display_name", "description", "org_unit"}
WF_KEYS = {"deploy", "status", "name", "data_purpose", "data_classes", "intent", "golden",
           "triggers", "inputs", "steps", "version", "next_steps", "result_steps", "include_blocks",
           "declared_gaps", "tenants", "option_exclusions", NOTICE.APPROVER_ROLE}
#: Workflow keys whose authored value belongs INSIDE ``definition`` (the definition
#: compiler owns them: ``next_steps`` = the chips the chat offers after a confirm,
#: ``ai/chat_cards.next_steps_from_definition``; ``result_steps`` = the steps whose first
#: table the run page shows, ``run_result_tables`` — checked by ``pack_checks``).
DEFINITION_KEYS = {"next_steps", "result_steps", "option_exclusions"}
STEP_KEYS = {"params", "config", "approver_role", "approver_from", "guard", "degrade_when_skipped",
             "inputs", "for_each", "derive", "payload", "editable_inputs", "omit", "title", "skill_ref",
             "amend_recheck_guard", "approval_text", "approval_condition", "approval_values"}
#: ``derive.allowed_targets`` value: every PUBLISHED finished workflow of the dispatcher's
#: own route table (S3i-gen) — the list follows the packs, never hand-typed.
PUBLISHED_ROUTES = "published_routes"
_DERIVE = "_derive"
#: Authored input flag (bool): an OPTIONAL input every hand-off to this workflow must be
#: able to carry (``widen_contracts``) — spec access-request-chat-self-service T-8: an
#: input that stopped being ``required_with`` its partner (the approver picks it on the
#: card) is still handed over when a ticket names it.
HANDOFF_CARRIED_KEY = "handoff_carried"
MARKERS = ("TODO_AUTHOR", "TODO_NEW_SKILL")
_DYNAMIC = re.compile(r"^\$\{[^}]+\}$")


class FinishError(ValueError):
    """An overlay cannot be merged into its draft without a human decision."""


def _unknown(got: dict, allowed: set, where: str) -> None:
    extra = sorted(set(got) - allowed)
    if extra:
        raise FinishError(f"{where}: {extra} is not an authored value (structure belongs "
                          f"to the generator); allowed {sorted(allowed)}")


def _merge_inputs(generated: list, authored: list, where: str) -> list:
    """Generated inputs + authored ones, merged by name. An authored ``null`` value REMOVES
    that generated key (e.g. ``"x-agentos-derive": null`` — this workflow's input must not
    be filled the generated way, spec access-request-chat-self-service OQ-7), so no
    ``null`` contract value ever reaches the loader. Only the keys an authored entry sets
    to ``null`` are removed — a generated ``null`` stays for the loader to judge."""
    out = [dict(i) for i in generated or []]
    by_name = {i["name"]: i for i in out}
    for entry in authored or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            raise FinishError(f"{where}: every authored input needs a name")
        if entry["name"] not in by_name:
            out.append({})
            by_name[entry["name"]] = out[-1]
        item = by_name[entry["name"]]
        item.update(copy.deepcopy(entry))
        for key in [k for k, v in entry.items() if v is None]:
            del item[key]
    untyped = [i["name"] for i in out if not i.get("type")]
    if untyped:
        raise FinishError(f"{where}: input(s) {untyped} have no type")
    bad = [i["name"] for i in out
           if HANDOFF_CARRIED_KEY in i and not isinstance(i[HANDOFF_CARRIED_KEY], bool)]
    if bad:
        raise FinishError(f"{where}: input(s) {bad}: {HANDOFF_CARRIED_KEY} must be true/false")
    return out


def _omit_steps(steps: list, omit: set, where: str) -> None:
    """Drop the authored ``omit`` steps — refused while a kept step depends on one or
    reads its result (``${<id>.…}`` / ``<id>.`` in a guard), so nothing dangles."""
    kept = [s for s in steps if s["id"] not in omit]
    for step in kept:
        text = json.dumps(step, ensure_ascii=False)
        needs = sorted(o for o in omit if o in (step.get("depends_on") or [])
                       or re.search(rf"\b{re.escape(o)}\.", text))
        if needs:
            raise FinishError(f"{where}: cannot omit {needs} — step {step['id']!r} needs it")
    steps[:] = kept


def _apply_steps(steps: list, authored: dict, where: str) -> None:
    by_id = {s["id"]: s for s in steps}
    omit = set()
    for sid, values in sorted((authored or {}).items()):
        if sid not in by_id:
            raise FinishError(f"{where}: step {sid!r} is not a step of the draft")
        _unknown(values, STEP_KEYS, f"{where}.{sid}")
        if "omit" in values:
            if values != {"omit": True}:
                raise FinishError(f"{where}.{sid}: `omit` must be `true` and stand alone")
            omit.add(sid)
            continue
        step = by_id[sid]
        for key, value in values.items():
            # merged by key (config: an activity step; payload: an approval card's text)
            if key in ("params", "config", "payload"):
                step.setdefault(key, {}).update(copy.deepcopy(value))
            elif key == "inputs":
                step["inputs"] = {**(step.get("inputs") or {}), **copy.deepcopy(value)}
            elif key == "derive":  # resolved across every finished pack (derive_dispatch)
                step[_DERIVE] = copy.deepcopy(value)
            else:
                step[key] = copy.deepcopy(value)
    _omit_steps(steps, omit, where)


def authored_reads(pack: dict) -> dict[str, set]:
    """``{server: tools}`` the AUTHORED data of the deployed workflows reads with no step of
    its own: ``x-agentos-derive.from_tool`` and ``x-agentos-options-from`` on an input, and
    ``x-agentos-options-from`` / ``suggested_from`` (#2799) on an approval's ``editable_inputs`` entry (access-request-
    chat-self-service T-8). The pack must declare them (``pack_checks`` refuses a derive
    tool it does not declare; a picker's tool must be installed to be called)."""
    from services.runtime.intent.slot_derive import DERIVE_KEY
    from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY

    out: dict[str, set] = {}

    def add(server, tool) -> None:
        if isinstance(server, str) and isinstance(tool, str) and server and tool:
            out.setdefault(server, set()).add(tool)

    for wf in pack["workflows"]:
        items = list(wf["definition"].get("inputs") or [])
        for step in wf["definition"]["steps"]:
            if step.get("type") == "approval":
                items += [e for e in step.get("editable_inputs") or [] if isinstance(e, dict)]
        for item in items:
            for source in [item.get(k) for k in (OPTIONS_FROM_KEY, "suggested_from")] if isinstance(item, dict) else []:
                if isinstance(source, dict):
                    add(source.get("server"), source.get("tool"))
            derive = item.get(DERIVE_KEY) if isinstance(item, dict) else None
            steps = (derive or {}).get("from_tool") if isinstance(derive, dict) else None
            for read in ([steps] if isinstance(steps, dict) else steps or []):
                if isinstance(read, dict):
                    add(read.get("server"), read.get("tool"))
    return out


def step_tools(workflows: list, library: list) -> dict[str, set]:
    """``{server: tools}`` the steps of ``workflows`` call: each ``skill_ref``'s library
    definition (``mcp_server`` / ``tools``)."""
    defs = {(d.skill_id, d.version): d for d in library}
    used: dict[str, set] = {}
    for wf in workflows:
        for step in wf["definition"]["steps"]:
            ref = step.get("skill_ref") or {}
            d = defs.get((ref.get("skill_id"), ref.get("version")))
            if d is not None and d.mcp_server:
                used.setdefault(d.mcp_server, set()).update(d.tools)
    return used


def _servers(pack: dict, library: list, level_of, read_servers=None, scopes=None) -> list:
    """The draft's servers cut to the tools the deployed steps still call, plus the reads
    the authored data makes on a server a step already calls (:func:`authored_reads` — a
    read never raises the server's level, which stays the steps' own). A read on a server
    no step calls is allowed only on a READ-ONLY server the generator config declares
    (``workflow_inputs.read_servers``: ``{server_key: wire + identity + level}``, spec
    access-request-chat-self-service R-21 — e.g. a ticket read with the asker's own PAT);
    it is installed with exactly the tools the data reads (``pack_checks`` then refuses a
    tool that is not a no-approval read). A step MAY also call such a server (a ticket read
    in the middle of a flow): it is then ONE server with the declared identity and the union
    of the tools."""
    import _pack_from_template_include as INCLUDE  # tenant binding (lazy: import cycle)
    used = step_tools(INCLUDE.tenant_bound(pack["workflows"], pack.get("deployment"), library,
                                           "servers", scopes), library)
    reads = authored_reads(pack)
    declared = read_servers or {}
    stray = sorted(set(reads) - set(used) - set(declared))
    if stray:
        raise FinishError(f"authored reads on server(s) {stray} that no deployed step calls")
    out = []
    for server in pack.get("mcp_servers") or []:
        key = server["server_key"]
        tools = sorted(set(server["allow_tools"]) & used.get(key, set()))
        if tools:
            entry = {**server, "allow_tools": sorted(set(tools) | reads.get(key, set())),
                     "delegation_level": max(level_of(key, t) for t in tools)}
            if key in declared:  # one server, one identity: the declared one, step or derive read
                entry.update(copy.deepcopy({k: v for k, v in declared[key].items()
                                            if k != "delegation_level"}))
            out.append(entry)
    for key in sorted(set(reads) - set(used)):
        out.append({"server_key": key, **copy.deepcopy(declared[key]),
                    "allow_tools": sorted(reads[key])})
    return sorted(out, key=lambda s: s["server_key"])


def _narrow_deployment(pack: dict) -> None:
    dep = pack.get("deployment") or {}
    if dep.get("kind") != "ho_shared":
        return
    scoped = dep.get("workflow_tenants") or {}
    ids = [wf["id"] for wf in pack["workflows"]]
    tenants = sorted({t for i in ids for t in scoped.get(i, dep["tenants"])})
    dep["tenants"] = tenants
    narrowed = {i: scoped[i] for i in ids if i in scoped and sorted(scoped[i]) != tenants}
    if narrowed:
        dep["workflow_tenants"] = narrowed
    else:
        dep.pop("workflow_tenants", None)


def _markers(value, path: str) -> list[str]:
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _markers(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _markers(v, f"{path}[{i}]")]
    return [path] if isinstance(value, str) and any(m in value for m in MARKERS) else []


def finish(draft: dict, overlay: dict, library: list, level_of, stem: str,
           fragments: Path | None = None) -> dict:
    """The finished pack of one overlay (module doc). Pure over the repo's catalog,
    generator config and fragment files (``fragments``: their directory, default
    ``packs/authoring/fragments``)."""
    import _pack_from_template_blocks as BLOCKS
    import _pack_from_template_include as INCLUDE
    from _pack_from_template_source import CATALOG as catalog, load_config

    cfg = load_config()
    _unknown(overlay, {"_comment", "pack", "workflows", INCLUDE.INCLUDE_KEY}, stem)
    included = INCLUDE.load_fragments(overlay.get(INCLUDE.INCLUDE_KEY, []),
                                      fragments or INCLUDE.FRAGMENT_DIR, stem)
    pack = copy.deepcopy(draft)
    top = overlay.get("pack") or {}
    _unknown(top, PACK_KEYS, f"{stem}.pack")
    check_portals(top.get("portals"), f"{stem}.pack.portals", FinishError)  # the loader's check
    for key, value in top.items():
        if key == "worker":
            _unknown(value, WORKER_KEYS, f"{stem}.pack.worker")
            bad = sorted(k for k in WORKER_TEXT_KEYS & set(value)
                         if not (isinstance(value[k], str) and value[k].strip()))
            if bad:
                raise FinishError(f"{stem}.pack.worker: {bad} must be non-empty text")
            pack["worker"].update(copy.deepcopy(value))
        elif key == "tenant_params":
            pack.setdefault("deployment", {})["tenant_params"] = copy.deepcopy(value)
        elif key == "tables":
            pack["tables"] = TABLES.author_tables(pack.get("tables") or [], value, stem,
                                                  FinishError)
        elif key not in ("mcp_servers", NAMES.FLAG_KEY):  # both applied below
            pack[key] = copy.deepcopy(value)
    authored = overlay.get("workflows") or {}
    known = {wf["id"] for wf in pack["workflows"]}
    missing = sorted(set(authored) - known)
    if missing:
        raise FinishError(f"{stem}: workflow(s) {missing} are not in the draft")
    kept, scopes, inserted = [], {}, []
    for wf in pack["workflows"]:
        values = authored.get(wf["id"]) or {}
        where = f"{stem}.workflows.{wf['id']}"
        _unknown(values, WF_KEYS, where)
        if values.get("deploy", True) is False:
            continue
        for key, value in values.items():
            if key == "steps":
                _apply_steps(wf["definition"]["steps"], value, where)
            elif key == "inputs":
                wf["definition"]["inputs"] = _merge_inputs(
                    wf["definition"].get("inputs"), value, where)
            elif key in DEFINITION_KEYS:
                wf["definition"][key] = copy.deepcopy(value)
            elif key == "name":  # the list shows wf.name, the run page definition.name
                if not isinstance(value, str) or not value.strip():
                    raise FinishError(f"{where}.name: must be non-empty text")
                wf["name"] = wf["definition"]["name"] = value
            elif key == "tenants":  # → deployment.workflow_tenants (INCLUDE.scope_tenants)
                scopes[wf["id"]] = copy.deepcopy(value)
            elif key not in ("deploy", BLOCKS.BLOCKS_KEY):
                wf[key] = copy.deepcopy(value)
        inserted += BLOCKS.insert_blocks(pack, wf, values.get(BLOCKS.BLOCKS_KEY, []), where)
        NOTICE.gate_personal_notices(wf, library, catalog, cfg, FinishError)
        kept.append(wf)
    pack["workflows"] = kept
    ids = {wf["id"] for wf in kept}
    pack["intent_labels"] = [lb for lb in pack.get("intent_labels") or []
                             if lb.split(":", 1)[-1] in ids]
    read_servers = (cfg.get("workflow_inputs") or {}).get("read_servers") or {}
    pack["mcp_servers"] = _author_servers(_servers(pack, library, level_of, read_servers, scopes),
                                          top.get("mcp_servers") or {}, stem)
    BLOCKS.check_servers(pack, inserted, library)
    scopes.update(INCLUDE.include(pack, included, library, catalog, cfg, ids, stem))  # ids = deployed drafts: a `deploy: false` draft may be replaced (#2172) / nháp `deploy: false` được thay
    if not pack["workflows"]:  # the included fragments count (spec hr-07a AD-1)
        raise FinishError(f"{stem}: no workflow is deployed")
    NAMES.prefix_names(pack, top.get(NAMES.FLAG_KEY), stem, FinishError)  # after include (D-1)
    INCLUDE.scope_tenants(pack, scopes, stem)
    _narrow_deployment(pack)
    return pack


def _author_servers(servers: list, authored: dict, stem: str) -> list:
    """The generated servers with the author's identity/wire values (``SERVER_KEYS``) merged
    by ``server_key``; a server no deployed step calls, or an unknown key, is refused."""
    by_key = {s["server_key"]: s for s in servers}
    for key, values in sorted(authored.items()):
        where = f"{stem}.pack.mcp_servers.{key}"
        if key not in by_key:
            raise FinishError(f"{where}: no deployed step calls this server")
        _unknown(values, SERVER_KEYS, where)
        by_key[key].update(copy.deepcopy(values))
    return servers


def _required(wf: dict) -> list[dict]:
    """The inputs a hand-off must be able to carry: required (no default), required
    together with another input (``required_with``, spec mcp-aegis-jira-confluence R-15 —
    the run-start gate asks for it whenever its partner is given), or an optional input
    the author flags :data:`HANDOFF_CARRIED_KEY` (a value a ticket may name that is
    otherwise chosen later — e.g. the approver picks it on the card)."""
    return [i for i in wf["definition"].get("inputs") or []
            if (i.get("required") or i.get("required_with") or i.get(HANDOFF_CARRIED_KEY))
            and i.get("default") is None]


def widen_contracts(packs: dict[str, dict]) -> None:
    """Every target of a dispatcher handoff declares the union of the targets' required
    inputs (module doc). In place, deterministic (allowlist order, then input order)."""
    by_id = {wf["id"]: wf for p in packs.values() for wf in p["workflows"]}
    for stem, pack in sorted(packs.items()):
        for wf in pack["workflows"]:
            for step in wf["definition"]["steps"]:
                params = step.get("params") or {}
                target, allowed = params.get("target_workflow"), params.get("allowed_targets")
                if not (isinstance(target, str) and _DYNAMIC.match(target)
                        and isinstance(allowed, list)):
                    continue
                unknown = [t for t in allowed if t not in by_id]
                if unknown:
                    raise FinishError(f"{stem}.{wf['id']}.{step['id']}: allowed target(s) "
                                      f"{unknown} are not finished workflows")
                union: dict[str, dict] = {}
                for t in allowed:
                    for i in _required(by_id[t]):
                        union.setdefault(i["name"], i)
                # #1845: every key the dispatcher hands on must be declared by every
                # target, else check_declared_inputs refuses the hand-off — optional
                # target inputs (jira_project, monitor …) included, not only required.
                for key in (params.get("handoff_inputs") or {}):
                    if key in union or str(key).startswith("_") or key == "chain":
                        continue
                    decl = next((i for t in allowed for i in by_id[t]["definition"]
                                 .get("inputs") or [] if i.get("name") == key), None)
                    union[key] = decl or {"name": key, "type": "string", "label": key}
                for t in allowed:
                    declared = {i["name"] for i in by_id[t]["definition"].get("inputs") or []}
                    extra = [{"name": i["name"], "type": i.get("type") or "string",
                              "label": i.get("label") or i["name"], "required": False,
                              "advanced": True, HANDOFF_ONLY_KEY: True,
                              "note": f"Đầu vào chuyển giao chung từ {wf['id']} — quy "
                                      "trình này không dùng."}
                             for name, i in union.items() if name not in declared]
                    by_id[t]["definition"].setdefault("inputs", []).extend(extra)


def _route_table(pack: dict, wf: dict, step: dict) -> list[str]:
    """Workflow ids of the pack table the dispatcher's route lookup reads (table order)."""
    m = re.match(r"^\$\{(\w+)\.", str((step.get("params") or {}).get("target_workflow")))
    route = next((s for s in wf["definition"]["steps"] if m and s["id"] == m.group(1)), None)
    ref = re.match(r"^\$\{table\.([\w-]+)\}$", str(((route or {}).get("inputs") or {})
                                                     .get("reference")))
    table = next((t for t in pack.get("tables") or [] if ref and t["name"] == ref.group(1)), None)
    if table is None:
        raise FinishError(f"{wf['id']}.{step['id']}: derive needs a route lookup on a pack table")
    col = next(c["name"] for c in table["columns"] if c["name"] != table["columns"][0]["name"])
    return [r[col] for r in table["rows"]]


def derive_dispatch(packs: dict[str, dict]) -> None:
    """S3i-gen: a dispatcher step's authored ``derive`` (``_apply_steps``) — ``allowed_targets:
    published_routes`` = the authored targets + every route-table workflow of the dispatcher
    that is finished AND ``published``; ``handoff_inputs: "<pattern with {name}>"`` fills every required input of
    those targets the authored mapping does not pass yet. In place, deterministic."""
    by_id = {wf["id"]: wf for p in packs.values() for wf in p["workflows"]}
    for stem, pack in sorted(packs.items()):
        for wf in pack["workflows"]:
            for step in wf["definition"]["steps"]:
                spec = step.pop(_DERIVE, None)
                if spec is None:
                    continue
                _unknown(spec, {"allowed_targets", "handoff_inputs"}, f"{stem}.{step['id']}.derive")
                params = step.setdefault("params", {})
                if spec.get("allowed_targets") is not None:
                    if spec["allowed_targets"] != PUBLISHED_ROUTES:
                        raise FinishError(f"{stem}.{step['id']}: derive.allowed_targets must be "
                                          f"{PUBLISHED_ROUTES!r}")
                    # authored targets stay (e.g. pilots still 'tested'); every published
                    # route-table workflow is added, in route-table order
                    authored = list(params.get("allowed_targets") or [])
                    params["allowed_targets"] = authored + [
                        w for w in dict.fromkeys(_route_table(pack, wf, step))
                        if w in by_id and by_id[w].get("status") == "published"
                        and w not in authored]
                pattern = spec.get("handoff_inputs")
                if pattern is not None:
                    if "{name}" not in str(pattern):
                        raise FinishError(f"{stem}.{step['id']}: derive.handoff_inputs needs "
                                          "{name}")
                    passed = params.setdefault("handoff_inputs", {})
                    for t in params.get("allowed_targets") or []:
                        for i in _required(by_id[t]):
                            passed.setdefault(i["name"], str(pattern).replace("{name}", i["name"]))
                    params["handoff_inputs"] = dict(sorted(passed.items()))


def check_markers(packs: dict[str, dict]) -> None:
    for stem, pack in sorted(packs.items()):
        left = _markers(pack, stem)
        if left:
            raise FinishError(f"{stem}: author marker(s) left at {left[:5]}"
                              f"{' …' if len(left) > 5 else ''}")


__all__ = ["FinishError", "check_markers", "derive_dispatch", "finish", "load_overlays",
           "step_tools", "widen_contracts"]
