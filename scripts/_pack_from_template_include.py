"""``include_workflows`` and per-workflow ``tenants`` of ``--finish`` (spec
hr-bhxh-worker-consolidation R-6).

A hand-written workflow joins a factory pack as a FRAGMENT
``packs/authoring/fragments/<name>.json`` (a sub-directory, so neither the pack manifest
nor ``load_overlays`` takes it for a pack or an overlay)::

    {"_comment"?: [...],
     "workflow": {<one pack workflow, exactly as in a finished pack>},
     "tables"?: [<pack tables it reads>], "mcp_servers"?: [<server entries it calls>],
     "external_tables"?: ["<table owned by another pack installed earlier>", …],
     "intent_labels"?: ["workflow:<its id>", …], "tenants"?: [<tenant>, …],
     "include_blocks"?: [{"block", "params"?, "before"}, …]}

``include_blocks`` (#2303) is the overlay key of ``_pack_from_template_blocks`` for a
hand-written workflow: the blocks' ``ib_*`` steps go into the fragment's workflow at finish
time (right before ``before``, which waits for the block's ``exit_step``), so a shared
step pattern (e.g. ``ams_monitor_chosen``) lives in ONE block file, not copied per fragment.

The generator never sees a fragment, so it is appended as written and checked like the
rest (all fail loud, ``FinishError``): an unknown key, a name that is not a plain file
stem, a missing file, a left author marker; a workflow id that is a deployed draft workflow
or another fragment's (a draft the overlay holds back with ``deploy: false`` may be REPLACED
by the fragment of the same id — fragment spec); a table / server already in the pack that
DIFFERS (an identical one is shared, e.g. two fragments reading the same table); a
``${table.<name>}`` binding (``data_flow.table_refs``) or a server/tool its steps call
(their library ``mcp_server``/``tools`` — the index ``_servers`` cuts the generated
servers with — its authored reads, an ``mcp_call`` step's own server/tool) the finished
pack does not declare (a table another pack owns is listed in ``external_tables`` — the SAME
rule as a block's, ``_pack_from_template_blocks``: AD-2 of #2275, one table one pack; #2333); an intent label naming no workflow of the finished pack. Like a
generated workflow it gets the personal-notice approval (``_pack_from_template_notice``)
and, across packs, ``derive_dispatch`` / ``widen_contracts`` / ``check_markers``.

Tenants (a fragment's ``tenants``, an overlay ``workflows.<id>.tenants``) land in
``deployment.workflow_tenants``, validated by the ONE rule the loader applies
(``pack_v2.workflow_tenants``: ``ho_shared`` only, a non-empty distinct subset of
``deployment.tenants``); the finisher's narrowing then drops a scope equal to the
deployment's tenants.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import _pack_from_template_notice as NOTICE
from _pack_from_template_finish import FinishError, _markers, _unknown, authored_reads, step_tools

from services.runtime.tools.mcp_gate import MCP_ACTIVITY
from services.runtime.tools.mcp_targets import call_targets
from services.runtime.workforce_seed import pack_v2
from services.runtime.workforce_seed.data_flow import table_refs

#: Overlay top-level key: the fragments a finished pack includes, in order.
INCLUDE_KEY = "include_workflows"
FRAGMENT_KEYS = {"_comment", "workflow", "tables", "mcp_servers", "intent_labels", "tenants",
                 "include_blocks",  # #2303
                 "external_tables"}  # #2333: a table another pack owns (as a block's)
FRAGMENT_DIR = (Path(__file__).resolve().parents[1]
                / "services/runtime/workforce_seed/packs/authoring/fragments")
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def load_fragments(names, directory: Path, stem: str) -> list[tuple[str, dict]]:
    """``[(name, fragment)]`` of an overlay's ``include_workflows`` (module doc)."""
    if not isinstance(names, list) or len(set(map(str, names))) != len(names) \
            or not all(isinstance(n, str) for n in names):
        raise FinishError(f"{stem}.{INCLUDE_KEY} must be an array of distinct fragment names")
    out = []
    for name in names:
        where = f"{stem}.{INCLUDE_KEY}.{name}"
        if not _NAME.match(name):
            raise FinishError(f"{where}: a fragment name is a file stem [a-z0-9_-]")
        path = directory / f"{name}.json"
        if not path.is_file():
            raise FinishError(f"{where}: no fragment file {directory.name}/{path.name}")
        try:
            frag = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise FinishError(f"{where}: {path.name} is not JSON ({exc})") from exc
        if not isinstance(frag, dict):
            raise FinishError(f"{where}: a fragment is a JSON object")
        _unknown(frag, FRAGMENT_KEYS, where)
        if "external_tables" in frag:
            import _pack_from_template_blocks as BLOCKS  # imports this module: call-time

            BLOCKS._strings(frag["external_tables"], f"{where}.external_tables")
        left = _markers(frag, where)
        if left:
            raise FinishError(f"{where}: author marker(s) left at {left[:5]}")
        wf = frag.get("workflow")
        if not (isinstance(wf, dict) and isinstance(wf.get("id"), str) and wf["id"]
                and isinstance((wf.get("definition") or {}).get("steps"), list)):
            raise FinishError(f"{where}: `workflow` must be a pack workflow (id + "
                              "definition.steps)")
        out.append((name, frag))
    return out


def _merge_by(existing: list, extra, key: str, where: str) -> list:
    """``existing`` + the entries of ``extra`` not in it yet (by ``key``); an entry with
    the same key must be identical."""
    if not isinstance(extra, list):
        raise FinishError(f"{where} must be an array")
    out, by_key = list(existing), {e[key]: e for e in existing}
    for item in extra:
        if not isinstance(item, dict) or not item.get(key):
            raise FinishError(f"{where}: every entry needs {key!r}")
        if item[key] in by_key:
            if by_key[item[key]] != item:
                raise FinishError(f"{where}: {item[key]!r} differs from the one already in "
                                  "the pack")
            continue
        by_key[item[key]] = copy.deepcopy(item)
        out.append(by_key[item[key]])
    return out


def _merge_servers(existing: list, extra, where: str) -> list:
    """``existing`` + the servers of ``extra`` (a fragment's ``mcp_servers``). A server already
    in the pack is WIDENED, never replaced: the fragment may add tools to ``allow_tools`` (a tool
    only the fragment calls — the draft workflow it replaces was its only caller, #2655) and a
    higher ``delegation_level``; any other difference still fails (as :func:`_merge_by`)."""
    if not isinstance(extra, list):
        raise FinishError(f"{where} must be an array")
    out = [copy.deepcopy(s) for s in existing]
    by_key = {s["server_key"]: s for s in out}
    for item in extra:
        if not isinstance(item, dict) or not item.get("server_key"):
            raise FinishError(f"{where}: every entry needs 'server_key'")
        have = by_key.get(item["server_key"])
        if have is None:
            by_key[item["server_key"]] = copy.deepcopy(item)
            out.append(by_key[item["server_key"]])
            continue
        widen = ("allow_tools", "delegation_level")
        if {k: v for k, v in have.items() if k not in widen} != \
                {k: v for k, v in item.items() if k not in widen}:
            raise FinishError(f"{where}: {item['server_key']!r} differs from the one already "
                              "in the pack")
        have["allow_tools"] = sorted(set(have.get("allow_tools") or []) |
                                     set(item.get("allow_tools") or []))
        if "delegation_level" in item:
            have["delegation_level"] = max(have.get("delegation_level") or "L0",
                                           item["delegation_level"])  # "L0" < … < "L5"
    return out


def tenant_bound(workflows: list, deployment: dict | None, library: list, where: str,
                 scopes: dict | None = None) -> list:
    """``workflows`` with each one that carries ``${tenant.<name>}`` repeated once per tenant
    it installs into (hr-12-fptshop-tenant R-2; scope = ``scopes`` over the deployment's
    ``workflow_tenants``, else every tenant, as ``pack_v2.workflow_scope``), so
    :func:`step_tools` sees the library definition every instance pins. An unbound name, a
    pack without ``tenant_params`` or a bound ``skill_ref`` that is no library definition
    fails loud (never skipped)."""
    dep = deployment or {}
    tenant_params = dep.get("tenant_params") or {}
    scoped = {**(dep.get("workflow_tenants") or {}), **(scopes or {})}
    known = {(d.skill_id, d.version) for d in library}
    out = []
    for wf in workflows:
        if not pack_v2.TENANT_REF.search(json.dumps(wf.get("definition") or {})):
            out.append(wf)
            continue
        if not tenant_params:
            raise FinishError(f"{where}: {wf['id']!r} uses ${{tenant.*}}; no tenant_params")
        for tenant in sorted(scoped.get(wf["id"]) or dep.get("tenants") or tenant_params):
            params = tenant_params.get(tenant) or {}
            try:
                definition = pack_v2.bind_tenant_params(wf["definition"], params,
                                                        f"{where}.{wf['id']} ({tenant})")
            except pack_v2.PackShapeError as exc:
                raise FinishError(str(exc)) from exc
            for raw, step in zip(wf["definition"]["steps"], definition["steps"]):
                ref = step.get("skill_ref") or {}
                if pack_v2.TENANT_REF.search(json.dumps(raw.get("skill_ref") or {})) and (
                        (ref.get("skill_id"), ref.get("version")) not in known):
                    raise FinishError(f"{where}.{wf['id']} ({tenant}): step {step['id']!r} "
                                      f"binds to {ref.get('skill_id')}@{ref.get('version')}, "
                                      "no library definition")
            out.append({**wf, "definition": definition})
    return out


def _calls(wf: dict, library: list, deployment: dict | None = None,
           scopes: dict | None = None) -> dict[str, set]:
    """``{server: tools}`` one workflow calls or reads (module doc), every tenant binding."""
    need = step_tools(tenant_bound([wf], deployment, library, "calls", scopes), library)
    for server, tools in authored_reads({"workflows": [wf]}).items():
        need.setdefault(server, set()).update(tools)
    for step in wf["definition"]["steps"]:
        if step.get("activity") == MCP_ACTIVITY:  # bound: each pair of allowed_targets
            for server, tool in call_targets(step.get("inputs") or {}):
                need.setdefault(server, set()).add(tool)
    return need


def _check_declared(pack: dict, wf: dict, library: list, where: str,
                    external_tables: list | None = None, scopes: dict | None = None) -> None:
    tables = {t["name"] for t in pack.get("tables") or []}
    tables |= set(external_tables or [])  # #2333: the block rule (_pack_from_template_blocks)
    missing = [n for n in table_refs(wf["definition"]["steps"]) if n not in tables]
    if missing:
        raise FinishError(f"{where}: binds table(s) {missing} the pack does not declare "
                          "(nor the fragment's external_tables)")
    servers = {s["server_key"]: set(s.get("allow_tools") or []) for s in pack["mcp_servers"]}
    for server, tools in sorted(_calls(wf, library, pack.get("deployment"), scopes).items()):
        if server not in servers:
            raise FinishError(f"{where}: calls server {server!r} the pack does not declare")
        extra = sorted(tools - servers[server])
        if extra:
            raise FinishError(f"{where}: calls {server}.{extra} outside its allow_tools")


def include(pack: dict, fragments: list[tuple[str, dict]], library: list, catalog, cfg: dict,
            draft_ids: set, stem: str) -> dict[str, list]:
    """Append every fragment to the finished ``pack`` in place (module doc); returns the
    fragments' tenants ``{workflow id: [tenant, …]}``."""
    scopes: dict[str, list] = {}
    for name, frag in fragments:
        where = f"{stem}.{INCLUDE_KEY}.{name}"
        wf = copy.deepcopy(frag["workflow"])
        # A draft id is free only when the overlay un-deployed it (``deploy: false``): the
        # fragment then REPLACES that draft workflow / Chỉ id nháp đã `deploy: false` mới được thay
        if wf["id"] in draft_ids or wf["id"] in {w["id"] for w in pack["workflows"]}:
            raise FinishError(f"{where}: workflow {wf['id']!r} is already a workflow of the "
                              "pack")
        if "tables" in frag:
            pack["tables"] = _merge_by(pack.get("tables") or [], frag["tables"], "name",
                                       f"{where}.tables")
        pack["mcp_servers"] = _merge_servers(pack["mcp_servers"], frag.get("mcp_servers", []),
                                             f"{where}.mcp_servers")
        if "include_blocks" in frag:  # #2303: shared steps of a hand-written workflow
            import _pack_from_template_blocks as BLOCKS  # imports this module: call-time

            BLOCKS.check_servers(pack, BLOCKS.insert_blocks(
                pack, wf, frag["include_blocks"], f"{where}.workflow"), library)
        NOTICE.gate_personal_notices(wf, library, catalog, cfg, FinishError)
        pack["workflows"].append(wf)
        labels = pack.setdefault("intent_labels", [])
        labels += [lb for lb in frag.get("intent_labels") or [] if lb not in labels]
        if "tenants" in frag:
            scopes[wf["id"]] = copy.deepcopy(frag["tenants"])
    ids = {w["id"] for w in pack["workflows"]}
    for name, frag in fragments:
        where = f"{stem}.{INCLUDE_KEY}.{name}"
        stray = [lb for lb in frag.get("intent_labels") or [] if lb.split(":", 1)[-1] not in ids]
        if stray:
            raise FinishError(f"{where}: intent label(s) {stray} name no workflow of the pack")
        external = list(frag.get("external_tables") or [])
        if frag.get("include_blocks"):  # a block's steps keep its own external_tables (#2333)
            import _pack_from_template_blocks as BLOCKS  # imports this module: call-time

            for entry in frag["include_blocks"]:
                external += BLOCKS.load_block(entry.get("block"), where).get(
                    "external_tables", [])
        _check_declared(pack, next(w for w in pack["workflows"]
                                   if w["id"] == frag["workflow"]["id"]), library, where,
                        external, scopes)
    return scopes


def scope_tenants(pack: dict, scopes: dict[str, list], stem: str) -> None:
    """Write the authored per-workflow tenants into ``deployment.workflow_tenants`` (over
    the draft's), checked by ``pack_v2.workflow_tenants`` (module doc)."""
    if not scopes:
        return
    dep = pack.get("deployment") or {}
    probe = {"deployment": {**dep, "workflow_tenants": scopes},
             "workflows": pack["workflows"]}
    try:
        pack_v2.workflow_tenants(probe)
    except pack_v2.PackShapeError as exc:
        raise FinishError(f"{stem}: tenants — {exc}") from exc
    pack["deployment"]["workflow_tenants"] = {**(dep.get("workflow_tenants") or {}),
                                              **copy.deepcopy(scopes)}


__all__ = ["FRAGMENT_DIR", "INCLUDE_KEY", "include", "load_fragments", "scope_tenants"]
