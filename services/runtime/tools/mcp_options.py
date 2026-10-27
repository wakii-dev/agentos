"""Choices of an input taken from a READ tool (spec leave-request-aegis R-4).

Harness components: **Context** (the choices a person picks from are the system of
record's own list, fetched with THEIR token) and **Validation** (the source must be a
read that needs no approval; an output that does not match the declared pointer/fields
fails loud — a code is never guessed).

The contract is DATA on a tool ``input_schema`` property or a workflow input item::

    "x-agentos-options-from": {"server": "<server_key>", "tool": "<read tool>",
                               "items": "/<json pointer to the array>",
                               "value": "<field sent>", "label": "<field shown>"}

``server`` may be omitted on a tool property (= the tool's own server). Knows no use
case (rules §3.2). The one call door is :func:`.mcp_client_hub.call_tool`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping

#: The schema keyword (an ``x-agentos-*`` contract key: kept across a catalog refresh,
#: ``mcp_contract_keys.merge_contract_keys``).
OPTIONS_FROM_KEY = "x-agentos-options-from"

#: Most choices one source may return. More is an error, never a silent truncation —
#: a dropped choice would be a value the person could not pick and nobody would know.
MAX_OPTIONS = 100

_FIELDS = ("tool", "items", "value", "label")


class OptionsSourceError(ValueError):
    """A source that cannot give choices: malformed, not a no-approval read, or an
    output that does not match its declaration. The message is Vietnamese (shown)."""


@dataclass(frozen=True)
class OptionsSource:
    server: str
    tool: str
    items: str
    value: str
    label: str


def parse_source(raw: Any, *, default_server: str | None) -> OptionsSource:
    """The declared source, or :class:`OptionsSourceError` naming what is missing."""
    if not isinstance(raw, Mapping):
        raise OptionsSourceError(f"{OPTIONS_FROM_KEY} phải là một đối tượng.")
    missing = [k for k in _FIELDS if not isinstance(raw.get(k), str) or not raw.get(k)]
    if missing:
        raise OptionsSourceError(f"{OPTIONS_FROM_KEY} thiếu {', '.join(missing)}.")
    items = str(raw["items"])
    if items and not items.startswith("/"):
        raise OptionsSourceError(f"{OPTIONS_FROM_KEY}.items phải là JSON pointer (/…).")
    server = str(raw.get("server") or default_server or "")
    if not server:
        raise OptionsSourceError(f"{OPTIONS_FROM_KEY} thiếu server.")
    return OptionsSource(server, str(raw["tool"]), items, str(raw["value"]),
                         str(raw["label"]))


def source_tool_problem(effects: str, level: str) -> str | None:
    """Why a tool may NOT be a source (``None`` = it may). ``level`` is the EFFECTIVE
    level. One rule for seed time (``pack_checks``) and call time (:func:`load_options`):
    a read whose level needs no human approval (``mcp_policy.requires_approval``)."""
    from .mcp_policy import requires_approval

    if effects != "read":
        return "không phải công cụ đọc"
    if requires_approval(level):
        return f"công cụ đọc ở mức {level} cần duyệt"
    return None


def _pointer(doc: Any, pointer: str) -> Any:
    """RFC 6901, strict: a missing key or index is an error (never ``None``)."""
    node = doc
    for raw in pointer.split("/")[1:] if pointer else ():
        part = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        elif isinstance(node, Mapping) and part in node:
            node = node[part]
        else:
            raise OptionsSourceError(f"kết quả không có {pointer!r}.")
    return node


def _scalar(item: Mapping[str, Any], key: str) -> str:
    value = item.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value).strip():
        raise OptionsSourceError(f"một mục của kết quả thiếu trường {key!r}.")
    return str(value).strip()


def pick(output: Any, source: OptionsSource) -> list[tuple[str, str]]:
    """``[(value, label)]`` in the system's order. Pure; fails loud on any mismatch."""
    from services.runtime.intent.slot_values import fold

    rows = _pointer(output, source.items)
    rows = [] if rows is None else rows  # a nullable array the system left empty
    if not isinstance(rows, list):
        raise OptionsSourceError(f"{source.items!r} trong kết quả không phải danh sách.")
    if len(rows) > MAX_OPTIONS:
        raise OptionsSourceError(f"có {len(rows)} lựa chọn, vượt giới hạn {MAX_OPTIONS}.")
    pairs: list[tuple[str, str]] = []
    values: set[str] = set()
    labels: set[str] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise OptionsSourceError("một mục của kết quả không phải đối tượng.")
        value, label = _scalar(row, source.value), _scalar(row, source.label)
        if value in values or fold(label) in labels:  # a label must name ONE code
            raise OptionsSourceError(f"lựa chọn «{label}» bị trùng.")
        values.add(value)
        labels.add(fold(label))
        pairs.append((value, label))
    if not pairs:
        raise OptionsSourceError("hệ thống không trả về lựa chọn nào.")
    return pairs


async def load_options(
    conn: Any, *, tenant_id: str, source: OptionsSource, principal_token: str | None,
    principal_sub: str | None = None, resolve: Callable[..., Any] | None = None,
    call: Callable[..., Awaitable[Any]] | None = None,
) -> list[tuple[str, str]]:
    """Call the source tool as the requesting person and return its choices.

    Refused BEFORE any call when the tenant's policy says the tool is not a
    no-approval read (:func:`source_tool_problem`). Raises :class:`OptionsSourceError`
    (policy / output) or ``McpCallError`` (the hub's own call failure)."""
    from .mcp_client_hub import call_tool
    from .mcp_policy import McpPolicyDenied, resolve_tool_policy

    try:
        policy = (resolve or resolve_tool_policy)(
            conn, tenant_id=tenant_id, server_key=source.server, tool_name=source.tool)
    except McpPolicyDenied as exc:
        raise OptionsSourceError(str(exc)) from exc
    problem = source_tool_problem(policy.effects, policy.delegation_level)
    if problem:
        raise OptionsSourceError(f"{source.server}.{source.tool} {problem}.")
    # No arguments: a source is a plain list. A tool that needs one fails the hub's own
    # input-schema check (fail-loud), never a call with an invented value.
    outcome = await (call or call_tool)(
        conn, tenant_id=tenant_id, server_key=source.server, tool_name=source.tool,
        arguments={}, principal_token=principal_token, principal_sub=principal_sub,
        compiled_effects="read")
    return pick(outcome.output, source)


__all__ = ["MAX_OPTIONS", "OPTIONS_FROM_KEY", "OptionsSource", "OptionsSourceError",
           "load_options", "parse_source", "pick", "source_tool_problem"]
