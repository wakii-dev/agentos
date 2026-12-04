"""Reflected writes of the mock (spec mcp-aegis-jira-confluence R-21; split from ``__init__``).

A READ tool may declare, as fixture DATA, which WRITES of the same platform run it reflects
(a workflow reads a grant back after making it, so the mock must answer like the system
AFTER the write)::

    "reflects": [{"write": "<server>.<tool>",
                  "match": {"<read argument>": "<write argument>", …},
                  "append": {"<list field of the answer>": <value template>},
                  "set": {"<non-list field of the answer>": <value template>}}]

Every write of ``write`` made under the SAME run (``X-AgentOS-Run``) whose arguments equal
the read's on every ``match`` pair appends the template — ``${<write argument>}`` filled
from that write's arguments, a string or an object — to the named list field of the answer
(once; an answer that is a bare JSON array, the aegis list shape, names its list ``items``,
the hub's name for it); ``set`` replaces a non-list field with the filled template (a status the write changes, #2465) — at least one of the two. Applied on top of whatever base answer was chosen (mode / record /
override / default). No run on the call ⇒ nothing is reflected.

A WRITE tool may declare fixture modes (:data:`UNREFLECTED_MODES_KEY`) under which the write
is ACCEPTED (answered, counted, ledgered, audit_ref) but NOT reflected into any later read —
the "written but not visible" branch a verifying workflow must stop on. Declared, never
inferred.

Structural contract of both keys: ``contract.check_reflects`` / ``check_unreflected_modes``;
the cross-fixture half (the named write exists, the arguments are its own) is
:func:`check_reflect_targets`. Pure stdlib like the rest of the pure half; ``tools.mcp_mock``
re-exports every public name.
"""
from __future__ import annotations

import json
import re
from typing import Any

from . import MockFixtureError, _lock  # defined before ``__init__`` imports this module
from .contract import REFLECTS_KEY, UNREFLECTED_MODES_KEY, tool_error_text

#: Writes per platform run, across EVERY server of this process — what ``reflects`` reads.
#: Keyed by run so two runs never see each other's writes; a server's ``reset`` drops its
#: own entries (per-server controls stay per-server); bounded so a long-lived pod cannot
#: grow without end.
_RUN_WRITES: dict[str, list[dict[str, Any]]] = {}
_MAX_RUNS = 2000
_TEMPLATE_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\}")


def remember_write(run_id: str, qualified_tool: str, arguments: dict[str, Any] | None) -> None:
    """Remember one reflectable write of ``run_id`` (``MockState.record_write``)."""
    with _lock:
        if run_id not in _RUN_WRITES and len(_RUN_WRITES) >= _MAX_RUNS:
            del _RUN_WRITES[next(iter(_RUN_WRITES))]  # oldest run goes
        _RUN_WRITES.setdefault(run_id, []).append(
            {"server": qualified_tool.partition(".")[0], "tool": qualified_tool,
             "arguments": dict(arguments or {})})


def forget_servers(servers: set[str]) -> None:
    """Drop the reflected writes of ``servers`` from every run (``MockState.reset``); the
    other servers' writes stay."""
    with _lock:
        for run, writes in list(_RUN_WRITES.items()):
            kept = [w for w in writes if w["server"] not in servers]
            if kept:
                _RUN_WRITES[run] = kept
            else:
                del _RUN_WRITES[run]


def run_writes(run_id: str | None) -> list[dict[str, Any]]:
    """The reflectable writes made under ``run_id`` so far, across every server of this
    process (``[]`` without a run — nothing is ever reflected across runs)."""
    if not run_id:
        return []
    with _lock:
        return [dict(w) for w in _RUN_WRITES.get(run_id, ())]


def _fill(template: Any, arguments: dict[str, Any]) -> Any:
    """``${<write argument>}`` in a string template (the whole string ⇒ the raw value) or
    recursively in an object/list; a name that is not an argument of the write fails loud."""
    if isinstance(template, str):
        whole = _TEMPLATE_RE.fullmatch(template)
        if whole:
            return _argument(whole.group(1), arguments)
        return _TEMPLATE_RE.sub(lambda m: str(_argument(m.group(1), arguments)), template)
    if isinstance(template, dict):
        return {k: _fill(v, arguments) for k, v in template.items()}
    if isinstance(template, list):
        return [_fill(v, arguments) for v in template]
    return template


def _argument(name: str, arguments: dict[str, Any]) -> Any:
    """``name`` is an argument of the write, or a dotted path into an object argument
    (``changes.tcqg_code``, #2724); a missing key (a present null is fine) fails loud."""
    value: Any = arguments
    for part in name.split("."):
        if not isinstance(value, dict) or part not in value:
            raise MockFixtureError(f"{REFLECTS_KEY}: the write carries no argument {name!r}")
        value = value[part]
    return value


def _carries(template: Any, arguments: dict[str, Any]) -> bool:
    """Does the write carry every argument / dotted key the ``set`` template reads? A write that does not
    mention the field (``changes`` without ``tcqg_code``) leaves it as it was; a present null is a value
    (#2724). A name that is no argument of the tool at all is caught by :func:`check_reflect_targets`."""
    for name in _TEMPLATE_RE.findall(json.dumps(template, ensure_ascii=False)):
        value: Any = arguments
        for part in name.split("."):
            if not isinstance(value, dict) or part not in value:
                return False
            value = value[part]
    return True


def apply_reflects(entry: dict[str, Any], arguments: dict[str, Any], output: Any,
                   writes: list[dict[str, Any]] | None) -> Any:
    """``output`` with every declared, matching write of the run appended (module doc).
    Pure over its inputs; the answer object is the one returned."""
    declared = entry.get(REFLECTS_KEY) or []
    if not declared or not writes or tool_error_text(output) is not None:
        return output
    for decl in declared:
        for write in writes:
            if write["tool"] != decl["write"]:
                continue
            if any(str(arguments.get(mine)) != str(write["arguments"].get(theirs))
                   for mine, theirs in decl["match"].items()):
                continue
            for field, template in (decl.get("set") or {}).items():  # #2465: a changed field
                if isinstance(output, dict) and _carries(template, write["arguments"]):
                    output[field] = _fill(template, write["arguments"])
            for field, template in (decl.get("append") or {}).items():
                value = _fill(template, write["arguments"])
                if isinstance(output, list):  # a bare-array answer: its one list
                    target = output
                else:
                    if not isinstance(output.get(field), list):
                        output[field] = []
                    target = output[field]
                if not any(_same_item(value, item) for item in target):
                    target.append(value)
    return output


def _same_item(value: Any, item: Any) -> bool:
    """Is ``item`` already the reflected ``value``? A scalar by equality; an object when
    every NON-null field of the filled template matches (the mock cannot know the fields
    the real system would fill in — a display name — so those are left null and ignored),
    so a member the base answer already lists is never listed twice."""
    if isinstance(value, dict) and isinstance(item, dict):
        return all(item.get(k) == v for k, v in value.items() if v is not None)
    return value == item


def check_reflect_targets(server_key: str) -> None:
    """Cross-fixture half of the :data:`REFLECTS_KEY` contract (the structural half is
    ``contract.validate_fixture``): every declared write names a served WRITE tool, every
    ``match`` value and every ``${…}`` of a template is an argument of that tool."""
    from . import _tool_entry, load_fixture  # late: defined after this module is imported

    for tool in load_fixture(server_key)["tools"]:
        for i, decl in enumerate(tool.get(REFLECTS_KEY) or []):
            where = f"{server_key}.{tool['name']}.{REFLECTS_KEY}[{i}]"
            other_key, _, other_tool = str(decl["write"]).partition(".")
            try:
                other = _tool_entry(other_key, other_tool)
            except MockFixtureError as exc:
                raise MockFixtureError(f"{where}: {exc}") from exc
            if other.get("effects") != "write":
                raise MockFixtureError(f"{where}: {decl['write']} is not a write tool")
            inputs = set((other.get("input_schema") or {}).get("properties") or {})
            used = set(decl["match"].values()) | {  # a dotted path names its root argument
                name.split(".")[0] for name in _TEMPLATE_RE.findall(
                    json.dumps([decl.get("append"), decl.get("set")], ensure_ascii=False))}
            unknown = sorted(used - inputs)
            if unknown:
                raise MockFixtureError(f"{where}: {unknown} are not arguments of "
                                       f"{decl['write']}")


__all__ = ["REFLECTS_KEY", "UNREFLECTED_MODES_KEY", "apply_reflects", "check_reflect_targets",
           "forget_servers", "remember_write", "run_writes"]
