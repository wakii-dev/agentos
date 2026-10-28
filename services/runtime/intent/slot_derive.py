"""S4 inputs read out of a pasted link (spec access-request-chat-self-service R-4, R-5).

Harness components: **Context** (a slot is grounded in the link the person pasted, and,
where declared, in the system of record read as THAT person) and **Validation** (every
derived value is checked against the slot's own typed contract; a link that does not
give exactly one value leaves the slot to be asked, with the reason — never a guess).

The contract is DATA on a workflow ``definition.inputs`` item (code knows no use case)::

    "x-agentos-derive": {
      "from_url":  {"hosts_config": "<name>",          # intent.derive_hosts.<name>
                    "path":  ["/browse/{value}-{_}", "/display/{value}/"],  # optional
                    "query": "<param>"},                # optional: value = ?param=…
      "from_tool": [{"server": "<server_key>", "tool": "<read tool>",   # optional,
                     "args": {"<arg>": "{query.pageId}"},              # in order
                     "take": "/space",                  # JSON pointer, one ``*`` allowed
                     "verify": false}]}                 # true: value must be IN take

* ``from_url`` — the link must be ``http(s)`` on a host the tenant allows
  (:func:`.config.derive_hosts`). Each ``path`` template is matched from the start of
  the link's path; ``{value}`` is the slot value, any other ``{name}`` binds a part
  (``{_}`` = ignored), and a template that does not end in ``/`` must end on a ``/``,
  ``?``, ``#`` or the end. The first matching template wins; ``query`` names a query
  parameter giving the value when no template matched.
* ``from_tool`` — each step runs only when every placeholder of its ``args`` is bound
  (``{value}``, a path ``{name}``, ``{query.<param>}``), through the one MCP call door
  (``mcp_client_hub.call_tool``) as the requester, and only when the tenant's policy
  says the tool is a no-approval read (same rule as ``x-agentos-options-from``). A plain
  step's ``take`` must give exactly one value (it becomes ``{value}``); a ``verify``
  step keeps the value only when ``take`` lists it (the system's spelling is kept).

A derived value is handed to :func:`.slots.fill` as a given value, so it wins over a
token of the text (a declared link is the precise source; a permissive pattern would
otherwise lose it to any word); the confirm card shows it as read from the link (HITL).

Nothing here reads the person's login: no placeholder can name the principal, so an
account input is filled only by what the person typed (QĐ-1).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import parse_qs, unquote, urlsplit

from .slot_options import REASONS_KEY, _run, workflow_worker
from .slot_values import extract
from .slots import (
    KIND_ENUM, KIND_NUMBER, KIND_PATTERN, KIND_TEXT, SOURCE_MODEL, SOURCE_TEXT, SlotFill,
    SlotSpec, _pattern_ok, tenant_today,
)

logger = logging.getLogger("agentos.runtime.intent.slot_derive")

#: The input keyword (an ``x-agentos-*`` contract key).
DERIVE_KEY = "x-agentos-derive"
#: ``plan.context_refs["slot_sources"]`` value of an input read out of a link.
SOURCE_LINK = "link"
#: Most allowed-host links one turn is read for. More ⇒ nothing is derived (asked).
MAX_LINKS = 5
#: Slot kinds a link may fill (a date / table / file is never read from a link).
_KINDS = (KIND_PATTERN, KIND_ENUM, KIND_NUMBER, KIND_TEXT)
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_PLACEHOLDER = re.compile(r"\{(" + _NAME + r"(?:\." + _NAME + r")?)\}")


class DeriveSpecError(ValueError):
    """A malformed ``x-agentos-derive`` declaration (fail-loud at seed and turn time)."""


@dataclass(frozen=True)
class ToolStep:
    server: str
    tool: str
    args: tuple[tuple[str, str], ...]
    take: str
    verify: bool = False


@dataclass(frozen=True)
class Derive:
    hosts_config: str
    paths: tuple[re.Pattern[str], ...] = ()
    query: str = ""
    steps: tuple[ToolStep, ...] = ()


def _path_rx(template: str) -> tuple[re.Pattern[str], set[str]]:
    if not isinstance(template, str) or not template.startswith("/"):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_url.path phải bắt đầu bằng '/'.")
    out, names, at = "^", set(), 0
    for match in re.finditer(r"\{(" + _NAME + r")\}", template):
        out += re.escape(template[at:match.start()])
        name, at = match.group(1), match.end()
        if name == "_":
            out += r"[^/?#]+?"
        elif name in names:
            raise DeriveSpecError(f"{DERIVE_KEY}: {{{name}}} lặp lại trong {template!r}.")
        else:
            names.add(name)
            out += rf"(?P<{name}>[^/?#]+?)"
    tail = template[at:]
    out += re.escape(tail) + ("" if tail.endswith("/") else r"(?=[/?#]|$)")
    if not names:
        raise DeriveSpecError(f"{DERIVE_KEY}: {template!r} không lấy được phần nào.")
    return re.compile(out), names


def _step(raw: Any, bound: set[str]) -> ToolStep:
    if not isinstance(raw, Mapping):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool phải là đối tượng.")
    missing = [k for k in ("server", "tool", "take") if not isinstance(raw.get(k), str)
               or not raw.get(k)]
    if missing:
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool thiếu {', '.join(missing)}.")
    if not str(raw["take"]).startswith("/"):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool.take phải là JSON pointer (/…).")
    args = raw.get("args") or {}
    if not isinstance(args, Mapping) or not all(isinstance(v, str) for v in args.values()):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool.args phải là {{tên: chuỗi}}.")
    for template in args.values():
        for name in _PLACEHOLDER.findall(template):
            if name not in bound and not name.startswith("query."):
                raise DeriveSpecError(f"{DERIVE_KEY}: {{{name}}} không lấy từ link.")
    return ToolStep(str(raw["server"]), str(raw["tool"]),
                    tuple((str(k), v) for k, v in args.items()), str(raw["take"]),
                    raw.get("verify") is True)


def parse(raw: Any) -> Derive:
    """The declaration, or :class:`DeriveSpecError` naming what is wrong."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("from_url"), Mapping):
        raise DeriveSpecError(f"{DERIVE_KEY} phải có from_url.")
    url = raw["from_url"]
    hosts = url.get("hosts_config")
    if not isinstance(hosts, str) or not hosts:
        raise DeriveSpecError(f"{DERIVE_KEY}.from_url thiếu hosts_config.")
    templates = url.get("path") or ()
    templates = [templates] if isinstance(templates, str) else list(templates)
    compiled = [_path_rx(t) for t in templates]
    bound = {"value"}.union(*(names for _, names in compiled))
    query = url.get("query") or ""
    if not isinstance(query, str):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_url.query phải là chuỗi.")
    steps = raw.get("from_tool") or ()
    steps = [steps] if isinstance(steps, Mapping) else list(steps)
    if not compiled and not query and not steps:
        raise DeriveSpecError(f"{DERIVE_KEY} không khai cách lấy giá trị nào.")
    return Derive(hosts, tuple(rx for rx, _ in compiled), query,
                  tuple(_step(s, bound) for s in steps))


def _has_userinfo(link: str, parts: Any) -> bool:
    """A link naming a user (``user@host``) or holding a ``\\`` is never on a declared
    host: parsers disagree on where its host is (``https://a\\@b/`` — a browser goes to
    ``a``, :func:`urlsplit` says ``b``), so it is not read (review Pass 1)."""
    return "@" in parts.netloc or "\\" in link


def link_bindings(link: str, derive: Derive, hosts: frozenset[str]) -> dict[str, str] | None:
    """What ``link`` binds (``value``, path names, ``query.<param>``) — ``None`` when its
    host is not allowed. Pure."""
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host or _has_userinfo(link, parts):
        return None
    if host not in hosts and f"{host}:{port}" not in hosts:
        return None
    bound = {f"query.{k}": v[0] for k, v in parse_qs(parts.query).items() if v and v[0]}
    for rx in derive.paths:
        match = rx.match(parts.path)
        if match:
            bound.update({k: unquote(v) for k, v in match.groupdict().items()})
            break
    if "value" not in bound and derive.query and bound.get(f"query.{derive.query}"):
        bound["value"] = bound[f"query.{derive.query}"]
    return bound


def taken(output: Any, pointer: str) -> list[str]:
    """Scalar values at ``pointer`` (one ``*`` segment = every element). Missing ⇒ []."""
    nodes = [output]
    for raw in pointer.split("/")[1:]:
        part = raw.replace("~1", "/").replace("~0", "~")
        nxt: list[Any] = []
        for node in nodes:
            if part == "*" and isinstance(node, list):
                nxt.extend(node)
            elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
                nxt.append(node[int(part)])
            elif isinstance(node, Mapping) and part in node:
                nxt.append(node[part])
        nodes = nxt
    return [str(n).strip() for n in nodes
            if isinstance(n, (str, int)) and not isinstance(n, bool) and str(n).strip()]


async def call_read_tool(conn: Any, step: ToolStep, args: dict[str, str], *,
                         tenant_id: str, principal_token: str | None,
                         principal_sub: str | None, worker_id: str | None = None) -> Any:
    """One no-approval READ through the one pre-run read door
    (``mcp_options.call_read`` — policy, runtime vault, worker), as the requester
    (``McpCallError`` / ``OptionsSourceError`` on refusal or failure)."""
    from services.runtime.tools.mcp_options import call_read

    outcome = await call_read(
        conn, tenant_id=tenant_id, server=step.server, tool=step.tool, arguments=args,
        principal_token=principal_token, principal_sub=principal_sub, worker_id=worker_id)
    return outcome.output


def _fill(template: str, bound: Mapping[str, str]) -> str | None:
    names = _PLACEHOLDER.findall(template)
    if any(n not in bound for n in names):
        return None
    return _PLACEHOLDER.sub(lambda m: bound[m.group(1)], template)


def derive_from_link(link: str, derive: Derive, hosts: frozenset[str],
                     call: Callable[[ToolStep, dict[str, str]], Any],
                     ) -> tuple[str | None, str | None]:
    """``(value, None)``, ``(None, reason)`` or ``(None, None)`` (link says nothing)."""
    bound = link_bindings(link, derive, hosts)
    if bound is None:
        return None, None
    for step in derive.steps:
        args = {k: _fill(t, bound) for k, t in step.args}
        if any(v is None for v in args.values()):
            continue  # this link does not carry what the step needs
        values = list(dict.fromkeys(taken(call(step, args), step.take)))  # may raise
        current = bound.get("value")
        if step.verify:
            same = [v for v in values if current and v.casefold() == current.casefold()]
            if not same:
                return None, f"không thấy «{current}» trên hệ thống"
            bound["value"] = same[0]
        elif len(values) != 1:
            return None, ("hệ thống không trả về giá trị" if not values
                          else "hệ thống trả về nhiều giá trị")
        else:
            bound["value"] = values[0]
    return bound.get("value"), None


def _checked(spec: SlotSpec, value: str) -> Any:
    """``value`` as the slot takes it, or ``None`` when its contract refuses it."""
    if spec.max_length is not None and len(value) > spec.max_length:
        return None
    if spec.kind == KIND_ENUM:
        return spec.choice_for(value)
    if spec.kind == KIND_NUMBER:
        return int(value) if value.isdigit() else None
    return value if not spec.effective_pattern or _pattern_ok(spec, value) else None


@dataclass(frozen=True)
class Derived:
    """What the links of one turn gave. ``given`` feeds :func:`.slots.fill`."""

    given: dict[str, Any] = field(default_factory=dict)
    derived: tuple[str, ...] = ()
    reasons: dict[str, str] = field(default_factory=dict)

    def settle(self, filled: SlotFill) -> SlotFill:
        """``filled`` with each derived slot sourced :data:`SOURCE_LINK`; a slot whose
        link could not be read (it has a reason) is never taken from a word of the
        text instead — it is asked, with that reason."""
        params, sources = dict(filled.params), dict(filled.sources)
        for name in self.reasons:
            if sources.get(name) in (SOURCE_TEXT, SOURCE_MODEL):
                params.pop(name, None)
                sources.pop(name, None)
        sources.update({n: SOURCE_LINK for n in self.derived if n in params})
        return SlotFill(params, sources, filled.ambiguous, filled.refused)

    def context_refs(self, filled: SlotFill, option_refs: Mapping[str, Any]
                     ) -> dict[str, Any]:
        """The plan's refs: slot fill + options + link reasons (one reasons map)."""
        refs = {**filled.context_refs(), **option_refs}
        reasons = {**dict(option_refs.get(REASONS_KEY) or {}), **self.reasons}
        if reasons:
            refs[REASONS_KEY] = reasons
        return refs


def declared(conn: Any, label: str, *, tenant_id: str) -> dict[str, Any]:
    """``{input name: raw declaration}`` of a workflow target (``{}`` otherwise)."""
    from .labels import ref_of, split

    if conn is None or split(label)[0] != "run_workflow":
        return {}
    with conn.cursor() as cur:
        cur.execute("SELECT definition_json FROM workflows WHERE id = %s AND tenant_id = %s",
                    (ref_of(label), tenant_id))
        row = cur.fetchone()
    definition = (row or {}).get("definition_json") or {}
    items = definition.get("inputs") if isinstance(definition, Mapping) else None
    return {str(i.get("name") or i.get("key")): i[DERIVE_KEY] for i in items or ()
            if isinstance(i, Mapping) and DERIVE_KEY in i}


def _one_slot(spec: SlotSpec, raw: Any, links: Sequence[str], *, tenant_id: str,
              call: Callable[[ToolStep, dict[str, str]], Any],
              hosts_of: Callable[[str | None, str], frozenset[str]],
              ) -> tuple[Any, str | None]:
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError

    from .metrics import INTENT_SLOT_FILL, count

    title = spec.description or spec.name
    try:
        derive = parse(raw)
    except DeriveSpecError as exc:
        logger.error("slot derive: %s has a malformed declaration (%s)", spec.name, exc)
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="bad_declaration")
        return None, None
    hosts = hosts_of(tenant_id, derive.hosts_config)
    mine = [link for link in links if link_bindings(link, derive, hosts) is not None]
    if not mine:
        return None, None
    if len(mine) > MAX_LINKS:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="too_many_links")
        return None, f"Câu có quá nhiều link, anh chị cho em biết «{title}» giúp em."
    values: list[Any] = []
    failures: list[str] = []
    for link in mine:
        try:
            value, why = derive_from_link(link, derive, hosts, call)
        except (McpCallError, OptionsSourceError) as exc:
            value, why = None, f"chưa đọc được từ hệ thống: {exc}"
        if why:
            failures.append(why)
        elif value is not None:
            checked = _checked(spec, value)
            if checked is None:
                failures.append(f"«{value}» không đúng định dạng")
            elif checked not in values:
                values.append(checked)
    if len(values) == 1:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="filled")
        return values[0], None
    if len(values) > 1:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="ambiguous")
        return None, f"Các link nêu nhiều «{title}» khác nhau, anh chị chọn giúp em."
    if failures:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="not_derived")
        return None, f"Em chưa suy ra được «{title}» từ link ({failures[0]})."
    return None, None


def prepare(
    conn: Any, specs: Sequence[SlotSpec], *, label: str, tenant_id: str, text: str,
    given: Mapping[str, Any] | None, principal_token: str | None,
    principal_sub: str | None = None, declarations: Mapping[str, Any] | None = None,
    hosts_of: Callable[[str | None, str], frozenset[str]] | None = None,
) -> Derived:
    """Fill the slots declared :data:`DERIVE_KEY` from the turn's links. Never raises
    into the turn: a fault becomes the slot's reason (metered); caller values win."""
    values = {k: v for k, v in dict(given or {}).items() if v is not None}
    if "://" not in (text or ""):
        return Derived(values)  # no link: no read, no DB call
    links = [str(f.value) for f in extract(text, today=tenant_today(tenant_id)).urls]
    if not links:
        return Derived(values)
    if declarations is None:
        declarations = declared(conn, label, tenant_id=tenant_id)
    if hosts_of is None:
        from .config import derive_hosts as hosts_of
    cache: dict[Any, Any] = {}

    def call(step: ToolStep, args: dict[str, str]) -> Any:
        key = (step.server, step.tool, tuple(sorted(args.items())))
        if key not in cache:  # one call per (tool, arguments) per turn
            if "worker" not in cache:  # the worker the read is made for (vault binding)
                cache["worker"] = workflow_worker(conn, label, tenant_id=tenant_id)
            cache[key] = _run(call_read_tool(
                conn, step, args, tenant_id=tenant_id, principal_token=principal_token,
                principal_sub=principal_sub, worker_id=cache["worker"]))
        return cache[key]

    derived: list[str] = []
    reasons: dict[str, str] = {}
    for spec in specs:
        raw = declarations.get(spec.name)
        if raw is None or spec.name in values or spec.kind not in _KINDS:
            continue
        value, reason = _one_slot(spec, raw, links, tenant_id=tenant_id, call=call,
                                  hosts_of=hosts_of)
        if reason:
            reasons[spec.name] = reason
        if value is not None:
            values[spec.name] = value
            derived.append(spec.name)
    return Derived(values, tuple(derived), reasons)


__all__ = ["DERIVE_KEY", "MAX_LINKS", "SOURCE_LINK", "Derive", "DeriveSpecError",
           "Derived", "ToolStep", "call_read_tool", "declared", "derive_from_link",
           "link_bindings", "parse", "prepare", "taken"]
