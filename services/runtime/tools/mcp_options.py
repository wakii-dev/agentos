"""Choices of an input taken from a READ tool (spec leave-request-aegis R-4).

Harness components: **Context** (the choices a person picks from are the system of
record's own list, fetched with THEIR token) and **Validation** (the source must be a
read that needs no approval; an output that does not match the declared pointer/fields
fails loud — a code is never guessed).

The contract is DATA on a tool ``input_schema`` property or a workflow input item::

    "x-agentos-options-from": {"server": "<server_key>", "tool": "<read tool>",
                               "items": "/<json pointer to the array>",
                               "value": "<field sent>", "label": "<field shown>"}

``value`` and ``label`` both :data:`ITSELF` (``"."``) read a list of TEXTS (e.g. aegis
``jira_list_groups`` → ``{"groups": ["bo-fptshop", …]}``): each text is its own value and
label (access-request-chat-self-service T-8 — group lists are plain names on the wire).

It may add ``"hint": {"field": "<item field>", "format": "… {value} …"}`` (spec
run-form-options-datepicker R-2): a note shown beside a choice's label (display only —
never matched, never sent). An item without the field has no hint; the format holds
exactly one ``{value}`` and nothing else is interpolated.

It may add ``"exclude": ["<regex>", …]`` (GitLab #2052): the choices whose ``value``
matches ANY pattern (``re.search``, case-insensitive) are never offered, and the approval
card refuses them when typed (``api/_approval_options.take_amendments``). The rule is DATA
of the pack (e.g. administrator / system groups a flow does not grant), never a name in code.

``server`` may be omitted on a tool property (= the tool's own server). Knows no use
case (rules §3.2). The one call door is :func:`.mcp_client_hub.call_tool`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping, NamedTuple

#: The schema keyword (an ``x-agentos-*`` contract key: kept across a catalog refresh,
#: ``mcp_contract_keys.merge_contract_keys``).
OPTIONS_FROM_KEY = "x-agentos-options-from"

#: Most choices one source may return. More is an error, never a silent truncation —
#: a dropped choice would be a value the person could not pick and nobody would know.
#: It bounds the tool answer, not what a screen shows: a real system list (Confluence
#: has ~180 groups, GitLab #2027) must load whole so search and slot matching see it all.
MAX_SOURCE_ROWS = 1000

#: Most choices ONE answer shows (a page). A longer list is cut here with ``has_more`` —
#: the person types to narrow it (``api/_approval_options.choices``), never an error.
MAX_OPTIONS = 100

_FIELDS = ("tool", "items", "value", "label")
#: ``value`` / ``label`` of a list whose items are the texts themselves.
ITSELF = "."
#: The one placeholder of a ``hint.format``.
HINT_PLACEHOLDER = "{value}"


class OptionsSourceError(ValueError):
    """A source that cannot give choices: malformed, not a no-approval read, or an
    output that does not match its declaration. The message is Vietnamese (shown)."""


@dataclass(frozen=True)
class OptionsHint:
    """``hint`` of a source: the item ``field`` read into ``format``'s ``{value}``."""

    field: str
    format: str

    def render(self, item: Any) -> str | None:
        """The hint of one item, ``None`` when it lacks the field (never an error)."""
        if not isinstance(item, Mapping):
            return None
        raw = item.get(self.field)
        if isinstance(raw, bool) or not isinstance(raw, (str, int, float)) \
                or not str(raw).strip():
            return None
        return self.format.replace(HINT_PLACEHOLDER, str(raw).strip())

@dataclass(frozen=True)
class OptionsPaging:
    start: str
    limit: str
    results: str
    size: str


@dataclass(frozen=True)
class OptionsSource:
    server: str
    tool: str
    items: str
    value: str
    label: str
    hint: OptionsHint | None = None
    exclude: tuple[str, ...] = ()
    policy_patterns: tuple[str, ...] = ()
    paging: OptionsPaging | None = None
    label_fields: tuple[str, ...] = ()

class Choice(NamedTuple):
    """One loaded choice: the ``value`` sent, the ``label`` shown, an optional ``hint``."""

    value: str
    label: str
    hint: str | None = None

def _parse_hint(raw: Any) -> OptionsHint | None:
    if raw is None:
        return None
    where = f"{OPTIONS_FROM_KEY}.hint"
    if not isinstance(raw, Mapping):
        raise OptionsSourceError(f"{where} phải là một đối tượng.")
    missing = [k for k in ("field", "format")
               if not isinstance(raw.get(k), str) or not raw.get(k).strip()]
    if missing:
        raise OptionsSourceError(f"{where} thiếu {', '.join(missing)}.")
    fmt = str(raw["format"])
    if fmt.count(HINT_PLACEHOLDER) != 1:
        raise OptionsSourceError(
            f"{where}.format phải chứa đúng một {HINT_PLACEHOLDER} "
            f"(đang có {fmt.count(HINT_PLACEHOLDER)}).")
    return OptionsHint(str(raw["field"]).strip(), fmt)


#: Optional source key (GitLab #2052): regexes of the values a source never offers.
EXCLUDE_KEY = "exclude"


def _parse_exclude(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    where = f"{OPTIONS_FROM_KEY}.{EXCLUDE_KEY}"
    # an empty pattern would match (and so ban) every value: refused, not accepted
    if not isinstance(raw, list) or not all(isinstance(p, str) and p for p in raw):
        raise OptionsSourceError(f"{where} phải là danh sách các chuỗi regex (không rỗng).")
    for pattern in raw:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise OptionsSourceError(
                f"{where}: regex «{pattern}» sai cú pháp ({exc}).") from exc
    return tuple(raw)


def excluded(source: OptionsSource, value: str) -> bool:
    """``True`` when ``value`` matches a pattern of the source's ``exclude`` (``re.search``,
    case-insensitive). Pure; a source with no ``exclude`` excludes nothing."""
    from .option_exclusions import matches

    return (matches(source.policy_patterns, value) or
            any(re.search(p, value, re.IGNORECASE) for p in source.exclude))


def parse_source(raw: Any, *, default_server: str | None,
                 definition: Mapping[str, Any] | None = None) -> OptionsSource:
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
    from .option_exclusions import ExclusionError, resolve_policy

    try:
        patterns = resolve_policy(definition, raw["exclude_policy"]) if "exclude_policy" in raw else ()
    except ExclusionError as exc:
        raise OptionsSourceError(str(exc)) from exc
    paging = raw.get("paging")
    if paging is not None:
        if not isinstance(paging, Mapping) or any(
                not isinstance(paging.get(k), str) or not paging[k]
                for k in ("start", "limit", "results", "size")):
            raise OptionsSourceError("paging requires start/limit/results/size")
        if not paging["results"].startswith("/") or not paging["size"].startswith("/"):
            raise OptionsSourceError("paging results/size must be JSON pointers")
    fields = raw.get("label_fields", [])
    if not isinstance(fields, list) or (fields and (
            len(fields) != 2 or not all(isinstance(f, str) and f for f in fields))):
        raise OptionsSourceError("label_fields must contain two field names")
    return OptionsSource(server, str(raw["tool"]), items, str(raw["value"]),
                         str(raw["label"]), _parse_hint(raw.get("hint")),
                         _parse_exclude(raw.get(EXCLUDE_KEY)), patterns, OptionsPaging(**{k: paging[k] for k in
                             ("start", "limit", "results", "size")}) if paging is not None
                             else None, tuple(fields))


#: Optional source key (GitLab #1831): ``{"<tool argument>": "${<input or step path>}"}`` —
#: a list that depends on another value of the same card (the roles OF the chosen project).
ARGUMENTS_KEY = "arguments"
_ONE_REF = re.compile(r"^\$\{([^}]+)\}$")


def bound_arguments(raw: Any, values: Mapping[str, Any]) -> tuple[dict[str, str], list[str]]:
    """``(arguments, missing)`` for a source's :data:`ARGUMENTS_KEY`, each ``${ref}`` read
    on ``values`` (the card's current inputs + the run's blackboard). ``missing`` names the
    refs with no value yet — the caller then asks for them instead of calling the tool with
    an invented one. A declaration that is not ``{str: "${ref}"}`` raises
    :class:`OptionsSourceError` (fail-loud, never a silent empty list)."""
    from ..refs import walk_path

    declared = raw.get(ARGUMENTS_KEY) if isinstance(raw, Mapping) else None
    if declared is None:
        return {}, []
    if not isinstance(declared, Mapping):
        raise OptionsSourceError(f"{OPTIONS_FROM_KEY}.{ARGUMENTS_KEY} phải là một đối tượng.")
    out: dict[str, str] = {}
    missing: list[str] = []
    for arg, ref in declared.items():
        found = _ONE_REF.match(ref.strip()) if isinstance(ref, str) else None
        if not isinstance(arg, str) or not arg or found is None:
            raise OptionsSourceError(
                f"{OPTIONS_FROM_KEY}.{ARGUMENTS_KEY}.{arg} phải là đúng một ${{…}}.")
        path = found.group(1).strip()
        value = walk_path(dict(values), path.split("."))
        text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(
            value, bool) else ""
        if text:
            out[arg] = text
        else:
            missing.append(path)
    return out, missing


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


_SELECT = re.compile(r"^\[([^=\]]+)=([^\]]*)\]$")


def _pointer(doc: Any, pointer: str) -> Any:
    """RFC 6901, strict: a missing key or index is an error (never ``None``).

    One extension (spec ams-w1-auto-access-monitor R-25): a segment ``[key=value]`` on an
    array selects its FIRST object whose ``key`` equals ``value`` — e.g.
    ``/items/[id=customfield_10530]/allowed_values`` (the allowed values of one field in a
    list of fields). No match is the same loud error as a missing key."""
    node = doc
    for raw in pointer.split("/")[1:] if pointer else ():
        part = raw.replace("~1", "/").replace("~0", "~")
        sel = _SELECT.match(part) if isinstance(node, list) else None
        if sel is not None:
            key, want = sel.group(1), sel.group(2)
            hit = next((n for n in node if isinstance(n, Mapping)
                        and str(n.get(key, "")) == want), None)
            if hit is None:
                raise OptionsSourceError(f"kết quả không có {pointer!r}.")
            node = hit
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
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


def pick(output: Any, source: OptionsSource, *, allow_empty: bool = False) -> list[Choice]:
    """``[Choice(value, label, hint)]`` in the system's order. Pure; fails loud on any
    mismatch of value/label (a missing hint field is only no hint)."""
    from services.runtime.intent.slot_values import fold

    rows = _pointer(output, source.items)
    rows = [] if rows is None else rows  # a nullable array the system left empty
    if not isinstance(rows, list):
        raise OptionsSourceError(f"{source.items!r} trong kết quả không phải danh sách.")
    if len(rows) > MAX_SOURCE_ROWS:
        raise OptionsSourceError(f"có {len(rows)} lựa chọn, vượt giới hạn {MAX_SOURCE_ROWS}.")
    pairs: list[Choice] = []
    values: set[str] = set()
    labels: set[str] = set()
    texts = source.value == ITSELF and source.label == ITSELF
    for row in rows:
        if texts:  # a list of texts: the text is the value and the label
            value = label = _scalar({ITSELF: row}, ITSELF)
        elif not isinstance(row, Mapping):
            raise OptionsSourceError("một mục của kết quả không phải đối tượng.")
        else:
            value, label = _scalar(row, source.value), _scalar(row, source.label)
            if source.label_fields:
                first, second = (_scalar(row, f) for f in source.label_fields)
                label = f"{first} ({second})"
        if excluded(source, value):  # #2052: a banned value is never a choice
            continue
        if value in values or fold(label) in labels:  # a label must name ONE code
            raise OptionsSourceError(f"lựa chọn «{label}» bị trùng.")
        values.add(value)
        labels.add(fold(label))
        hint = source.hint.render(row) if source.hint is not None else None
        pairs.append(Choice(value, label, hint))
    if not pairs and not allow_empty:
        raise OptionsSourceError("hệ thống không trả về lựa chọn nào.")
    return pairs


#: The strategy whose source is read with the workflow OWNER's bound credential.
OWNER_STRATEGY = "skill_owner_secret"


def owner_usage(conn: Any, *, tenant_id: str, workflow_id: str, run_id: str,
                definition: Mapping[str, Any], approval_step: str,
                server: str) -> dict[str, str] | None:
    """The skill usage whose OWNER credential reads ``server`` for an approval card
    (spec approver-executor-split D-3 / R-3) — ``{run_id, workflow_id, usage_id, usage_server}`` — or
    ``None`` when the source's strategy (as this workflow's usages see it) is not
    :data:`OWNER_STRATEGY` (the caller keeps the approver's own identity).

    Deterministic: the MCP usages the approval GATES (``mcp_gate._gating_approvals``, the
    reading ``mcp_person_pat.gates_approver_step`` uses), in definition order, whose server
    serves the source (``mcp_credentials_resolve.credential_serves`` — same server or same
    non-null ``credential_system``); a usage on the source server itself comes first (its
    binding is keyed by that server). None gated ⇒ :class:`OptionsSourceError` with the
    reason — never the approver's bearer, never another person's credential. Whether the
    chosen usage is bound is the hub's own owner door (``resolve_owner_credential``)."""
    from .mcp_credentials_resolve import credential_serves, definition_usages, usage_strategy
    from .mcp_gate import _gating_approvals

    strategy = usage_strategy(conn, tenant_id=tenant_id, server_key=server,
                              workflow_id=workflow_id or None)
    if strategy != OWNER_STRATEGY:
        return None
    steps = list(definition.get("steps") or [])
    gated = [u for u in definition_usages(dict(definition))
             if approval_step in {str(a.get("id"))
                                  for a in _gating_approvals(steps, str(u["usage_id"]))}]
    serving = [u for u in gated if credential_serves(
        conn, tenant_id=tenant_id, credential_server=str(u["server_key"]), server_key=server)]
    serving.sort(key=lambda u: str(u["server_key"]) != server)  # stable: definition order
    if not serving:
        raise OptionsSourceError(
            f"không tìm được kết nối của chủ sở hữu quy trình cho {server} (phiếu duyệt "
            "không gác bước nào dùng hệ thống này).")
    return {"run_id": run_id, "workflow_id": workflow_id, "usage_id": str(serving[0]["usage_id"]),
            "usage_server": str(serving[0]["server_key"])}  # #2511: server its binding is keyed by


_TOOL_SERVER_SQL = (
    "SELECT s.server_key FROM {servers} s JOIN {tools} t "
    "ON t.tenant_id = s.tenant_id AND t.server_key = s.server_key "
    "WHERE s.tenant_id = %s AND s.enabled AND t.enabled AND t.tool_name = %s "
    "AND t.effects = 'read' AND (s.server_key = %s OR s.credential_system = %s) "
    "ORDER BY (s.server_key = %s) DESC, length(s.server_key), s.server_key LIMIT 1")


def server_serving_read(conn: Any, *, tenant_id: str, write_server: str, tool: str) -> str:
    """The ``server_key`` that serves READ ``tool`` for ``write_server``'s system: an enabled
    server of the same connection system (:func:`.mcp_person_pat.system_of`) listing the
    enabled read tool, ``write_server`` itself first, else the shortest key. Raises
    :class:`OptionsSourceError` when none does (never a guessed server)."""
    from .mcp_person_pat import system_of
    from .mcp_schema_ddl import TABLE_SERVER_TOOLS, TABLE_SERVERS

    system = system_of(conn, tenant_id=tenant_id, server_key=write_server)
    sql = _TOOL_SERVER_SQL.format(servers=TABLE_SERVERS, tools=TABLE_SERVER_TOOLS)
    with conn.cursor() as cur:
        cur.execute(sql, (tenant_id, tool, write_server, system, write_server))
        found = cur.fetchone()
    if found is None:
        raise OptionsSourceError(f"không có máy chủ nào có {tool} cho {write_server}.")
    return str(dict(found)["server_key"])


async def call_read(
    conn: Any, *, tenant_id: str, server: str, tool: str, arguments: dict[str, Any],
    principal_token: str | None, principal_sub: str | None = None,
    worker_id: str | None = None, vault: Any = None, resolve: Callable[..., Any] | None = None,
    call: Callable[..., Awaitable[Any]] | None = None,
    usage: Mapping[str, str] | None = None,
) -> Any:
    """ONE no-approval READ made before or beside a run (a choices source, a link read):
    refused BEFORE any call when the tenant's policy says the tool is not a no-approval
    read (:func:`source_tool_problem`), else one hub call as the person.

    The hub's identity doors need what the tool activity gives them: the runtime vault
    (a person PAT / owner secret is read through it — ``None`` made every ``runner_pat``
    source fail "không có vault", T-20) and the digital worker the read is made for (the
    vault's service read is bound to a worker). Returns the hub outcome; raises
    :class:`OptionsSourceError` (policy) or ``McpCallError`` (the hub's own refusal).

    ``usage`` (:func:`owner_usage`) names the skill usage whose owner credential the hub
    presents for a ``skill_owner_secret`` source; absent ⇒ the call is unchanged."""
    from .mcp_client_hub import call_tool
    from .mcp_policy import McpPolicyDenied, resolve_tool_policy

    try:
        policy = (resolve or resolve_tool_policy)(
            conn, tenant_id=tenant_id, server_key=server, tool_name=tool)
    except McpPolicyDenied as exc:
        raise OptionsSourceError(str(exc)) from exc
    problem = source_tool_problem(policy.effects, policy.delegation_level)
    if problem:
        raise OptionsSourceError(f"{server}.{tool} {problem}.")
    if vault is None:
        from ..session_vault import runtime_vault

        vault = runtime_vault()
    return await (call or call_tool)(
        conn, tenant_id=tenant_id, server_key=server, tool_name=tool,
        arguments=arguments, principal_token=principal_token, principal_sub=principal_sub,
        worker_id=worker_id, vault=vault, compiled_effects="read",
        **({k: usage[k] for k in ("run_id", "usage_id", "workflow_id", "usage_server")
            if k in usage} if usage else {}))


async def load_options(
    conn: Any, *, tenant_id: str, source: OptionsSource, principal_token: str | None,
    principal_sub: str | None = None, worker_id: str | None = None, vault: Any = None,
    resolve: Callable[..., Any] | None = None,
    call: Callable[..., Awaitable[Any]] | None = None,
    usage: Mapping[str, str] | None = None,
) -> list[Choice]:
    """Call the source tool as the requesting person (:func:`call_read`) and return its
    choices. Raises :class:`OptionsSourceError` (policy / output) or ``McpCallError``."""
    if source.paging is not None:
        return await load_paged_options(
            conn, tenant_id=tenant_id, source=source, principal_token=principal_token,
            principal_sub=principal_sub, worker_id=worker_id, vault=vault,
            resolve=resolve, call=call, usage=usage)
    # No arguments: a source is a plain list. A tool that needs one fails the hub's own
    # input-schema check (fail-loud), never a call with an invented value.
    outcome = await call_read(
        conn, tenant_id=tenant_id, server=source.server, tool=source.tool, arguments={},
        principal_token=principal_token, principal_sub=principal_sub, worker_id=worker_id,
        vault=vault, resolve=resolve, call=call, usage=usage)
    return pick(outcome.output, source)


class OptionPage(list[Choice]):
    """List-compatible result carrying incomplete-scan information to the API."""

    has_more = False
    reason: str | None = None


async def load_paged_options(conn: Any, *, source: OptionsSource, query: str = "",
                             arguments: Mapping[str, Any] | None = None,
                             target: int = MAX_OPTIONS + 1, **kwargs: Any) -> OptionPage:
    """Opt-in list+filter; bounded scans expose incompleteness, never absence."""
    from dataclasses import replace

    paging = source.paging
    if paging is None:
        raise OptionsSourceError("paging is required")
    result = OptionPage()
    start, page_size = 0, 25
    rows: list[Any] = []
    needle = query.casefold()
    for _ in range(MAX_SOURCE_ROWS // page_size):
        outcome = await call_read(
            conn, server=source.server, tool=source.tool,
            arguments={**(arguments or {}), paging.start: start,
                       paging.limit: page_size}, **kwargs)
        batch = _pointer(outcome.output, paging.results)
        size = _pointer(outcome.output, paging.size)
        if not isinstance(batch, list) or type(size) is not int or size != len(batch) \
                or size > page_size:
            raise OptionsSourceError("Malformed paginated result/size")
        rows.extend(batch)
        if rows:
            pairs = pick({"rows": rows}, replace(source, items="/rows"), allow_empty=True)
            result[:] = [c for c in pairs if not needle or
                         needle in c.value.casefold() or needle in c.label.casefold()]
        if size < page_size:
            return result
        start += size
        if len(result) >= target:
            break
    result.has_more = True
    result.reason = "More results / refine query — Còn kết quả, hãy thu hẹp tìm kiếm."
    return result


__all__ = ["ARGUMENTS_KEY", "EXCLUDE_KEY", "HINT_PLACEHOLDER", "ITSELF", "MAX_OPTIONS",
           "MAX_SOURCE_ROWS", "OPTIONS_FROM_KEY",
           "OWNER_STRATEGY", "Choice", "OptionsHint", "OptionsSource", "OptionsSourceError",
           "bound_arguments", "call_read", "excluded", "load_options", "owner_usage",
           "parse_source", "pick", "server_serving_read", "source_tool_problem"]
