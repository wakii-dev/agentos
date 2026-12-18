"""The skill library as the pack generator sees it (``scripts/pack_from_template.py``).

Split out of ``_pack_from_template_build`` (size budget): the published, keyed
definitions of every ``library-*.json`` (``load_library``), the key sets a definition
answers (``entry_keys``) and the deterministic pick among candidates (``_pick``).

Follow-up declaration (Stage 3, H2 — data, never a skill id in code)
====================================================================
A definition may declare in ``spec.provenance.follow_up`` that EVERY usage of it must be
followed by other library definitions (e.g. a scorer of people → a disparity check on a
group column the scorer never sees)::

    {"id": "<name>", "reason": "<why, shown by lint>",
     "steps": [{"definition": "<skill_id>", "suffix": "<step id suffix>",
                "title": "<step title>",
                "inputs": {"<input>": "${@self.<output>[.<path>]}"
                                      | "${@prev.<output>[.<path>]}"
                                      | "${@self.params.<parameter>}"},
                "author_inputs": ["<input the author binds>", …],
                "guard": "<condition reading only @self / @prev>",    # optional
                "inherit_for_each": true}, …]}                         # optional

``@self`` is the declaring usage's step, ``@prev`` the step right before (the declaring
one for the first follow-up); ``.<path>`` reaches into an output (``rows_derived.0.fields``).
``${@self.params.<parameter>}`` is the VALUE the declaring step gives its own parameter
(e.g. the ticket a write tool that answers nothing acted on — spec
jira-transition-start-date D-4), copied, never a reference to that step. A step may have
no generated input when the author binds it (``author_inputs``); it then follows by
``depends_on`` (lint). ``guard`` (AD-2): the follow-up runs only when the declaring step's
guard AND this condition hold (e.g. a write skipped when there is nothing to write);
without it the follow-up has no guard of its own. ``inherit_for_each`` (AD-3): the step
runs per item exactly like the declaring step (same ``for_each`` — the same actor and
items). The generator
(``_pack_from_template_parts``) inserts the
follow-ups after ANY usage of a declaring definition — a write (L3) one included: it sits
after the declaring step, so the approval that gates the declaring step gates it too — and
binds each value where the definition takes it (a parameter of the definition → ``params``,
else ``inputs``); ``pack_lint`` (``follow_up``)
refuses a usage whose declared follow-ups are missing or not wired. A malformed
declaration fails loud here.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from _pack_from_template_source import INVENTORY

_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_SUFFIX = re.compile(r"^[a-z][a-z0-9_]*$")
_REF = re.compile(r"^\$\{@(self|prev)\.[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*\}$")
#: ``${@self.params.<parameter>}`` — the declaring step's own parameter value
SELF_PARAMS = re.compile(r"^\$\{@self\.params\.([A-Za-z_][A-Za-z0-9_]*)\}$")
FOLLOW_UP = "follow_up"


class BuildError(ValueError):
    """Template + library cannot be turned into packs deterministically."""


@dataclass(frozen=True)
class LibDef:
    skill_id: str
    version: str
    keys: frozenset
    credential: str
    required_params: tuple
    pack_id: str
    mcp_server: str = ""
    tools: tuple = ()
    outputs: tuple = ()
    output_types: tuple = ()
    inputs: tuple = ()  # ((name, type, source), …) of the spec inputs (S2b)
    #: the declared follow-up (``spec.provenance.follow_up``) as canonical JSON, or ""
    follow_up: str = ""
    #: the declared input projection (``spec.provenance.input_projection``, S3i-gen) as
    #: canonical JSON, or "" — ``{"input": <array input>, "columns": [{field, as}, …]}``
    projection: str = ""


def _semver_key(v: str) -> tuple:
    m = _SEMVER.match(v)
    if not m:
        raise BuildError(f"library version {v!r} is not major.minor.patch")
    return tuple(int(x) for x in m.groups())


def mcp_key(server: str, tool: str) -> str:
    return f"mcp:{INVENTORY.FAMILY.get(server, server)}.{tool}"


def entry_keys(entry: dict) -> list[frozenset]:
    """The key sets a definition ANSWERS. Declared ``provenance.library_key(s)`` are
    alternatives (one definition implementing several clustered phrases), so each is its
    own answer; an undeclared MCP definition answers the COMPOSITE of its tools' keys."""
    prov = (entry.get("spec") or {}).get("provenance") or {}
    declared = list(prov.get("library_keys") or [])
    if prov.get("library_key"):
        declared.append(prov["library_key"])
    if declared:
        return [frozenset({str(k)}) for k in sorted(set(map(str, declared)))]
    if entry.get("mcp_server") and entry.get("tools"):
        return [frozenset(mcp_key(entry["mcp_server"], t) for t in entry["tools"])]
    return []


def load_library(lib_dir: Path) -> list[LibDef]:
    """Published, keyed definitions of every ``library-*.json`` in ``lib_dir`` (sorted),
    validated by the ONE loader (an invalid library pack fails loud here)."""
    from services.runtime.workforce_seed.loader import load_pack

    out = []
    for path in sorted(lib_dir.glob("library-*.json")):
        pack = load_pack(str(path))
        for entry in pack.get("skills") or []:
            if entry.get("status", "published") != "published":
                continue
            answers, spec = entry_keys(entry), entry.get("spec") or {}
            required = tuple(sorted(str(p["name"]) for p in entry.get("parameters") or []
                                    if p.get("required") and "default" not in p))
            out += [LibDef(entry["skill_id"], entry["version"], keys,
                           str(entry.get("credential") or "none"), required,
                           str(pack["pack_id"]), str(entry.get("mcp_server") or ""),
                           tuple(sorted(entry.get("tools") or ())),
                           tuple(str(o.get("name")) for o in spec.get("outputs") or []),
                           tuple(str(o.get("type")) for o in spec.get("outputs") or []),
                           tuple((str(i.get("name")), str(i.get("type")), str(i.get("source")))
                                 for i in spec.get("inputs") or []),
                           follow_up_json(entry, BuildError),
                           projection_json(entry, BuildError))
                    for keys in answers]
    return out


def _pick(cands: list[LibDef]) -> LibDef:
    # most keys, then lowest skill_id, then newest version — total order, deterministic
    return sorted(cands, key=lambda d: (-len(d.keys), d.skill_id,
                                        tuple(-x for x in _semver_key(d.version))))[0]


def follow_up_declaration(entry: dict) -> dict | None:
    """The entry's ``spec.provenance.follow_up`` (or ``None``) — not validated."""
    decl = ((entry.get("spec") or {}).get("provenance") or {}).get(FOLLOW_UP)
    return decl if decl is not None else None


def follow_up_problem(decl) -> str | None:
    """Why a follow-up declaration is malformed (``None`` = well-formed)."""
    if not isinstance(decl, dict) or not decl.get("id") or not decl.get("reason"):
        return "follow_up needs id + reason"
    steps = decl.get("steps")
    if not isinstance(steps, list) or not steps:
        return "follow_up.steps must be a non-empty list"
    for i, step in enumerate(steps):
        where = f"follow_up.steps[{i}]"
        if not isinstance(step, dict) or not isinstance(step.get("definition"), str):
            return f"{where} needs a definition"
        if not _SUFFIX.match(str(step.get("suffix") or "")) or not step.get("title"):
            return f"{where} needs a snake_case suffix + a title"
        inputs, author = step.get("inputs") or {}, step.get("author_inputs") or []
        if not isinstance(inputs, dict) or not isinstance(author, list):
            return f"{where}: inputs is an object, author_inputs a list"
        if not inputs and not author:
            return f"{where}: needs a generated input or an author input"
        if not all(isinstance(v, str) and _REF.match(v) for v in inputs.values()):
            return (f"{where}: every input is ${{@self.<output>}}, ${{@prev.<output>}} (each "
                    "may add .<path>) or ${@self.params.<parameter>}")
        if any(v.startswith("${@prev.params.") for v in inputs.values()):
            return f"{where}: only the declaring step's parameters are named (@self.params)"
        if set(inputs) & set(author):
            return f"{where}: an input is either generated or authored, not both"
        if "inherit_for_each" in step and not isinstance(step["inherit_for_each"], bool):
            return f"{where}: inherit_for_each is true or false"
        problem = guard_problem(step.get("guard"))
        if problem:
            return f"{where}: {problem}"
    return None


#: what ``@self`` / ``@prev`` stand for while a declared guard is checked (never a step id)
_GUARD_ROOTS = ("fu_self", "fu_prev")


def follow_up_guard(guard: str, own: str, prev: str) -> str:
    """A declared follow-up ``guard`` with ``@self`` / ``@prev`` named (D-4, AD-2)."""
    return str(guard).replace("@self", own).replace("@prev", prev)


def guard_problem(guard) -> str | None:
    """Why a declared follow-up ``guard`` is malformed: it must parse and read ONLY the
    cluster (``@self`` / ``@prev``) — the condition is added to the declaring step's guard,
    so the follow-up is skipped on its own only by what the cluster itself computed (AD-2)."""
    if guard is None:
        return None
    from services.runtime.specs.guard_algebra import guard_conjuncts, referenced_roots

    text = follow_up_guard(guard, *_GUARD_ROOTS) if isinstance(guard, str) else ""
    roots = referenced_roots(text)
    if guard_conjuncts(text) is None or not roots or not roots <= set(_GUARD_ROOTS):
        return "guard is an expression reading only @self / @prev"
    return None


def follow_up_json(entry: dict, error: type[Exception]) -> str:
    decl = follow_up_declaration(entry)
    if decl is None:
        return ""
    problem = follow_up_problem(decl)
    if problem:
        raise error(f"library {entry.get('skill_id')}@{entry.get('version')}: {problem}")
    return json.dumps(decl, ensure_ascii=False, sort_keys=True)


def projection_json(entry: dict, error: type[Exception]) -> str:
    """S3i-gen: ``spec.provenance.input_projection`` — an array input of an MCP tool whose
    contract item is NARROWER than the rows a workflow reads (``additionalProperties:
    false``): every usage gets a column-select part first, its columns DECLARED here (data,
    never inferred). Malformed ⇒ fail loud."""
    decl = ((entry.get("spec") or {}).get("provenance") or {}).get("input_projection")
    if decl is None:
        return ""
    names = {str(i.get("name")) for i in (entry.get("spec") or {}).get("inputs") or []}
    cols = decl.get("columns") if isinstance(decl, dict) else None
    if (not isinstance(decl, dict) or decl.get("input") not in names or not isinstance(cols, list)
            or not cols or not all(isinstance(c, dict) and c.get("field") and c.get("as")
                                   for c in cols)):
        raise error(f"library {entry.get('skill_id')}@{entry.get('version')}: input_projection "
                    "needs an existing input + columns [{field, as}]")
    return json.dumps(decl, ensure_ascii=False, sort_keys=True)


__all__ = ["BuildError", "projection_json", "FOLLOW_UP", "LibDef", "SELF_PARAMS", "entry_keys",
           "follow_up_declaration", "follow_up_guard", "guard_problem",
           "follow_up_json", "follow_up_problem", "load_library", "mcp_key"]
