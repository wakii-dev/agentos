"""``include_blocks`` of ``--finish``: a reusable block of steps inserted into ONE workflow
of a finished pack (issue #2275 T-4, AD-7).

A block is ``packs/authoring/blocks/<name>.json`` (a sub-directory, so neither the pack
manifest nor ``load_overlays`` takes it for a pack or an overlay)::

    {"_comment"?: [...],
     "params"?: {"<p>": {"description": str, "required": bool, "default"?: <value>}},
     "requires_inputs"?: ["<workflow input the host must declare>", …],
     "requires_steps"?: ["<host step id a block step may name in depends_on / read>", …],
     "steps": [<steps exactly like pack workflow steps; every id starts with "ib_">],
     "exit_step": "<id of the block's gate step>",
     "tables"?: [<pack tables it reads, merged like a fragment's>],
     "external_tables"?: ["<table owned by another pack installed earlier>", …],
     "mcp_servers"?: [<server entries it calls, merged like a fragment's>]}

An overlay workflow names it: ``workflows.<id>.include_blocks: [{"block": "<name>",
"params": {…}, "before": "<host step id>"}]``; a hand-written fragment the same way at its
top level (``include_blocks``, #2303 — ``_pack_from_template_include``). On the workflow
AFTER the overlay steps are applied (so before the notice gate, ``derive_dispatch`` and
every pack check): each
``{{param}}`` in a string of the block steps is replaced (a whole-string token takes the
value as-is, an embedded one its text), the steps go right before ``before`` and
``exit_step`` joins ``before``'s ``depends_on``; block steps with no ``depends_on`` stay
roots. Fail loud (``FinishError``): an unknown key, a name that is not a plain file stem,
a missing file, a left author marker, a step id without ``ib_`` or a duplicate one, a
``depends_on`` outside the block, an ``exit_step`` that is no block step; an unknown
param, a required one not given, a ``{{…}}`` left after substitution; a ``requires_inputs``
the host does not declare; a block step id already in the host; a ``before`` that is no
host step; a ``${table.<name>}`` the pack does not declare unless ``<name>`` is in
``external_tables`` (AD-2: one table, one owning pack); a server/tool the steps call that
the finished pack does not declare (:func:`check_servers`, after the servers are cut).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from _pack_from_template_finish import FinishError, _markers, _unknown
from _pack_from_template_include import _NAME, _calls, _merge_by

from services.runtime.workforce_seed.data_flow import table_refs

#: Overlay workflow key: the blocks inserted into that workflow, in order.
BLOCKS_KEY = "include_blocks"
BLOCK_KEYS = {"_comment", "params", "requires_inputs", "requires_steps", "steps", "exit_step", "tables",
              "external_tables", "mcp_servers"}
ENTRY_KEYS = {"block", "params", "before"}
PARAM_KEYS = {"description", "required", "default"}
STEP_PREFIX = "ib_"
BLOCK_DIR = (Path(__file__).resolve().parents[1]
             / "services/runtime/workforce_seed/packs/authoring/blocks")
_TOKEN = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_LEFT = re.compile(r"\{\{.*?\}\}")


def _strings(value: list, where: str) -> list[str]:
    if not (isinstance(value, list) and all(isinstance(v, str) and v for v in value)
            and len(set(value)) == len(value)):
        raise FinishError(f"{where} must be an array of distinct non-empty names")
    return value


def load_block(name, where: str) -> dict:
    """The validated block file ``name`` (module doc); read from :data:`BLOCK_DIR`."""
    if not (isinstance(name, str) and _NAME.match(name)):
        raise FinishError(f"{where}: a block name is a file stem [a-z0-9_-]")
    path = BLOCK_DIR / f"{name}.json"
    if not path.is_file():
        raise FinishError(f"{where}: no block file {BLOCK_DIR.name}/{path.name}")
    try:
        block = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FinishError(f"{where}: {path.name} is not JSON ({exc})") from exc
    if not isinstance(block, dict):
        raise FinishError(f"{where}: a block is a JSON object")
    _unknown(block, BLOCK_KEYS, where)
    left = _markers(block, where)
    if left:
        raise FinishError(f"{where}: author marker(s) left at {left[:5]}")
    params = block.get("params", {})
    if not isinstance(params, dict):
        raise FinishError(f"{where}.params must be an object")
    for p, spec in params.items():
        if not isinstance(spec, dict):
            raise FinishError(f"{where}.params.{p} must be an object")
        _unknown(spec, PARAM_KEYS, f"{where}.params.{p}")
        if not (isinstance(spec.get("description"), str) and spec["description"].strip()
                and isinstance(spec.get("required"), bool)):
            raise FinishError(f"{where}.params.{p}: needs a description and required "
                              "true/false")
    _strings(block.get("requires_inputs", []), f"{where}.requires_inputs")
    _strings(block.get("external_tables", []), f"{where}.external_tables")
    steps = block.get("steps")
    if not (isinstance(steps, list) and steps and all(isinstance(s, dict) for s in steps)):
        raise FinishError(f"{where}.steps must be a non-empty array of steps")
    ids = [s.get("id") for s in steps]
    bad = [i for i in ids if not (isinstance(i, str) and i.startswith(STEP_PREFIX))]
    if bad or len(set(ids)) != len(ids):
        raise FinishError(f"{where}.steps: every id is distinct and starts with "
                          f"{STEP_PREFIX!r} ({bad or 'duplicate'})")
    for step in steps:
        outside = sorted(set(step.get("depends_on") or []) - set(ids)
                         - set(block.get("requires_steps", [])))
        if outside:
            raise FinishError(f"{where}.{step['id']}: depends_on {outside} outside the block")
    if block.get("exit_step") not in ids:
        raise FinishError(f"{where}.exit_step must be one of the block's steps")
    return block


def _fill(value, values: dict):
    """``value`` with every ``{{param}}`` replaced (module doc)."""
    if isinstance(value, dict):
        return {k: _fill(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, values) for v in value]
    if not isinstance(value, str):
        return value
    whole = _TOKEN.fullmatch(value)
    if whole and whole.group(1) in values:
        return copy.deepcopy(values[whole.group(1)])

    def text(m: re.Match) -> str:
        v = values.get(m.group(1))
        if isinstance(v, str) or (isinstance(v, (int, float)) and not isinstance(v, bool)):
            return str(v)
        return m.group(0)  # left for the leftover check (missing or not text)
    return _TOKEN.sub(text, value)


def _left(value) -> list[str]:
    """Every ``{{…}}`` still in a string of ``value``."""
    if isinstance(value, dict):
        return [t for v in value.values() for t in _left(v)]
    if isinstance(value, list):
        return [t for v in value for t in _left(v)]
    return _LEFT.findall(value) if isinstance(value, str) else []


def _params(block: dict, given, where: str) -> dict:
    if not isinstance(given, dict):
        raise FinishError(f"{where}.params must be an object")
    spec = block.get("params", {})
    unknown = sorted(set(given) - set(spec))
    if unknown:
        raise FinishError(f"{where}.params: {unknown} are not params of the block")
    missing = sorted(p for p, s in spec.items() if s["required"] and p not in given)
    if missing:
        raise FinishError(f"{where}.params: required param(s) {missing} not given")
    return {**{p: s["default"] for p, s in spec.items() if "default" in s}, **given}


def insert_blocks(pack: dict, wf: dict, entries, where: str) -> list[tuple[str, list]]:
    """Insert every block ``entries`` names into ``wf`` (in place, module doc); merges the
    blocks' tables / servers into ``pack``. Returns ``[(where, inserted steps)]`` for
    :func:`check_servers`."""
    if not isinstance(entries, list):
        raise FinishError(f"{where}.{BLOCKS_KEY} must be an array")
    out = []
    for n, entry in enumerate(entries):
        at = f"{where}.{BLOCKS_KEY}[{n}]"
        if not isinstance(entry, dict):
            raise FinishError(f"{at} must be an object")
        _unknown(entry, ENTRY_KEYS, at)
        block = load_block(entry.get("block"), f"{at}.{entry.get('block')}")
        at = f"{at}.{entry['block']}"
        steps = _fill(copy.deepcopy(block["steps"]), _params(block, entry.get("params", {}),
                                                             at))
        left = sorted(set(_left(steps)))
        if left:
            raise FinishError(f"{at}: token(s) {left} left after the params")
        declared = {i.get("name") for i in wf["definition"].get("inputs") or []}
        need = [i for i in block.get("requires_inputs", []) if i not in declared]
        if need:
            raise FinishError(f"{at}: the workflow does not declare input(s) {need}")
        host = wf["definition"]["steps"]
        no_step = [i for i in block.get("requires_steps", []) if i not in {s["id"] for s in host}]
        if no_step:
            raise FinishError(f"{at}: the workflow has no step(s) {no_step} the block needs")
        clash = sorted({s["id"] for s in steps} & {s["id"] for s in host})
        if clash:
            raise FinishError(f"{at}: step id(s) {clash} are already steps of the workflow")
        before = entry.get("before")
        index = next((k for k, s in enumerate(host) if s["id"] == before), None)
        if index is None:
            raise FinishError(f"{at}: before {before!r} is not a step of the workflow")
        if "tables" in block:
            pack["tables"] = _merge_by(pack.get("tables") or [], block["tables"], "name",
                                       f"{at}.tables")
        tables = {t["name"] for t in pack.get("tables") or []}
        tables |= set(block.get("external_tables", []))
        missing = [t for t in table_refs(steps) if t not in tables]
        if missing:
            raise FinishError(f"{at}: binds table(s) {missing} the pack does not declare "
                              "(nor the block's external_tables)")
        pack["mcp_servers"] = _merge_by(pack.get("mcp_servers") or [],
                                        block.get("mcp_servers", []), "server_key",
                                        f"{at}.mcp_servers")
        host[index:index] = steps
        deps = host[index + len(steps)].setdefault("depends_on", [])
        if block["exit_step"] not in deps:
            deps.append(block["exit_step"])
        out.append((at, steps))
    return out


def check_servers(pack: dict, inserted: list[tuple[str, list]], library: list) -> None:
    """Every server/tool the inserted steps call is declared by the finished pack (the
    same rule as a fragment's, ``_pack_from_template_include._check_declared``)."""
    servers = {s["server_key"]: set(s.get("allow_tools") or []) for s in pack["mcp_servers"]}
    for at, steps in inserted:
        calls = _calls({"definition": {"steps": steps, "inputs": []}}, library)
        for server, tools in sorted(calls.items()):
            if server not in servers:
                raise FinishError(f"{at}: calls server {server!r} the pack does not declare")
            extra = sorted(tools - servers[server])
            if extra:
                raise FinishError(f"{at}: calls {server}.{extra} outside its allow_tools")


__all__ = ["BLOCKS_KEY", "BLOCK_DIR", "check_servers", "insert_blocks", "load_block"]
