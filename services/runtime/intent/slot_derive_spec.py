"""The ``x-agentos-derive`` declaration grammar (spec access-request-chat-self-service
R-4, R-5, R-21) — pure, no I/O. Parsed at seed / admin time (``pack_checks``,
``intent_admin_settings``) and per turn (:mod:`.slot_derive`), by this ONE parser.

Harness component: **Validation** — a malformed declaration fails loud
(:class:`DeriveSpecError`) instead of deriving a wrong value. The turn-time passes
are :func:`.slot_derive.prepare` (links) and :func:`.slot_derive.prepare_from_slots`.

The contract is DATA on a workflow ``definition.inputs`` item (code knows no use case)::

    "x-agentos-derive": {
      "on_handoff": false,                            # strict boolean; default false
      "from_url":  {"hosts_config": "<name>",          # intent.derive_hosts.<name>
                    "path":  ["/browse/{value}-{_}", "/display/{value}/"],  # optional
                    "decoder": "confluence_tiny",     # optional; /x/code → query.pageId
                    "query": "<param>"},                # optional: value = ?param=…
      "from_tool": [{"server": "<server_key>", "tool": "<read tool>",   # optional,
                     "args": {"<arg>": "{query.pageId}"},              # in order
                     "take": "/space",                  # JSON pointer(s), one ``*`` allowed
                     "pattern": "(?P<value>…)",         # optional: read the value(s) IN the text
                     "verify": false}],                 # true: value must be IN take
      "from_slot": {"slot": "<input>",                  # optional (R-21)
                    "pattern": "^(?P<value>[A-Z][A-Z0-9_]*)-"},
      "into": "<field>",                                # optional: an OBJECT input (#2201)
      "projects": "FADS, TADS"}                         # optional, with ``into`` only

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
  ``take`` may list several pointers (their texts read in order). With ``pattern`` the
  values are every ``value`` group the pattern finds IN those texts (a ticket's summary +
  description): one is the slot's value, none / several leave it asked with the reason —
  except an array input with ``items.pattern``, which takes them all (#2074).
* R-21 — ``from_slot`` (value = the ``value`` group of the pattern on another input's
  value) and the ``{slot.<input>}`` placeholder in ``from_tool.args`` read from the
  values the turn already has. They run in a SECOND pass (:func:`prepare_from_slots`)
  AFTER :func:`.slots.fill`, so a code typed in the sentence or read from a link is a
  source; ``from_url`` is then optional. A step's placeholders come from ONE source (link
  parts or ``{slot.x}`` + ``{value}``); one tier only — a source that is itself read
  from an input is refused (grammar + seed check: :mod:`.slot_derive_spec`).
* ``into`` (#2201, spec ams-use-case-contract R-8) — the input is an OBJECT and the value
  is its field ``<field>``: read from ``given[<input>][<field>]`` (a turn's context, e.g.
  a pasted ticket key) or from a link (``from_url``, required with ``into``), checked by
  the link steps (``{value}``; a ``verify`` read as the requester), and set as
  ``{<field>: value}`` (:mod:`.slot_derive_into`). A read that fails leaves the input
  asked with the reason. ``projects`` (comma/space separated ``[A-Z][A-Z0-9_]*``
  prefixes; an install-time ``${tenant.<name>}`` is bound per instance before a turn)
  names the key prefixes a BARE value typed in chat may carry (:mod:`.ticket_ref`).
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

#: The input keyword (an ``x-agentos-*`` contract key).
DERIVE_KEY = "x-agentos-derive"
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_PLACEHOLDER = re.compile(r"\{(" + _NAME + r"(?:\." + _NAME + r")?)\}")
#: ``{slot.<input>}`` — a placeholder bound from another input of the same workflow (R-21).
SLOT_PREFIX = "slot."


class DeriveSpecError(ValueError):
    """A malformed ``x-agentos-derive`` declaration (fail-loud at seed and turn time)."""


@dataclass(frozen=True)
class ToolStep:
    server: str
    tool: str
    args: tuple[tuple[str, str], ...]
    take: str
    verify: bool = False
    #: More pointers read after ``take`` (``"take": [..]``) and the ``(?P<value>…)`` pattern
    #: searched in the texts taken (#2074); none ⇒ each scalar taken is a value.
    also_take: tuple[str, ...] = ()
    pattern: re.Pattern[str] | None = None


@dataclass(frozen=True)
class FromSlot:
    slot: str
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class Derive:
    hosts_config: str = ""  # "" = no ``from_url`` (the link pass reads nothing)
    paths: tuple[re.Pattern[str], ...] = ()
    query: str = ""
    steps: tuple[ToolStep, ...] = ()  # link steps (first pass)
    from_slot: FromSlot | None = None  # R-21 (second pass: slot_derive.prepare_from_slots)
    slot_steps: tuple[ToolStep, ...] = ()
    on_handoff: bool = False
    decoder: str = ""
    into: str = ""  # #2201: the object input's field the value is (``""`` = a scalar input)
    projects: tuple[str, ...] = ()  # #2201: key prefixes a bare value may carry

    @property
    def sources(self) -> tuple[str, ...]:
        """The inputs this declaration reads a value from (R-21), in order."""
        names = [self.from_slot.slot] if self.from_slot else []
        names += [n[len(SLOT_PREFIX):] for s in self.slot_steps
                  for n in sorted(_placeholders(s)) if n.startswith(SLOT_PREFIX)]
        return tuple(dict.fromkeys(names))

    @property
    def all_steps(self) -> tuple[ToolStep, ...]:
        return self.steps + self.slot_steps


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


def _step(raw: Any) -> ToolStep:
    if not isinstance(raw, Mapping):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool phải là đối tượng.")
    takes = raw.get("take")
    takes = [takes] if isinstance(takes, str) else takes
    missing = [k for k in ("server", "tool") if not isinstance(raw.get(k), str)
               or not raw.get(k)] + ([] if takes else ["take"])
    if missing:
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool thiếu {', '.join(missing)}.")
    if not isinstance(takes, list) or not all(isinstance(t, str) and t.startswith("/")
                                              for t in takes):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool.take phải là JSON pointer (/…).")
    args = raw.get("args") or {}
    if not isinstance(args, Mapping) or not all(isinstance(v, str) for v in args.values()):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_tool.args phải là {{tên: chuỗi}}.")
    pattern = _value_pattern(raw["pattern"], "from_tool") if "pattern" in raw else None
    return ToolStep(str(raw["server"]), str(raw["tool"]),
                    tuple((str(k), v) for k, v in args.items()), takes[0],
                    raw.get("verify") is True, tuple(takes[1:]), pattern)


def _value_pattern(raw: Any, where: str) -> re.Pattern[str]:
    """A ``pattern`` with a ``(?P<value>…)`` group, or :class:`DeriveSpecError`."""
    if not isinstance(raw, str):
        raise DeriveSpecError(f"{DERIVE_KEY}.{where}.pattern phải là chuỗi.")
    try:
        rx = re.compile(raw)
    except re.error as exc:
        raise DeriveSpecError(f"{DERIVE_KEY}.{where}.pattern sai: {exc}.") from exc
    if "value" not in rx.groupindex:
        raise DeriveSpecError(f"{DERIVE_KEY}.{where}.pattern thiếu nhóm (?P<value>…).")
    return rx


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


def step_values(step: ToolStep, output: Any) -> list[str]:
    """The distinct values ``step`` reads from a tool ``output``, in order: the scalars at
    its pointers, or — with ``pattern`` — every ``value`` group found in them (#2074)."""
    texts = [t for pointer in (step.take, *step.also_take) for t in taken(output, pointer)]
    if step.pattern is not None:
        texts = [m.group("value") for t in texts for m in step.pattern.finditer(t)
                 if m.group("value")]
    return list(dict.fromkeys(texts))


def _placeholders(step: ToolStep) -> set[str]:
    return {n for _, t in step.args for n in _PLACEHOLDER.findall(t)}


def _from_slot(raw: Any) -> FromSlot:
    """R-21: ``{"slot": "<input>", "pattern": "<regex with (?P<value>…)>"}``."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("slot"), str) \
            or not re.fullmatch(_NAME, raw["slot"]) or not isinstance(raw.get("pattern"), str):
        raise DeriveSpecError(f"{DERIVE_KEY}.from_slot phải là {{slot, pattern}}.")
    return FromSlot(raw["slot"], _value_pattern(raw["pattern"], "from_slot"))


def _split_steps(raw_steps: Sequence[Any], *, link: set[str] | None, from_slot: bool
                 ) -> tuple[list[ToolStep], list[ToolStep]]:
    """``(link steps, slot steps)``. A step naming ``{slot.x}`` is a slot step (it may
    also name ``{value}``); one naming a link part is a link step; mixing the two, a
    ``{value}``-only step when BOTH sources are declared, or a name neither source
    binds (the login, …) is refused — never a guess which pass runs it."""
    link_steps: list[ToolStep] = []
    slot_steps: list[ToolStep] = []
    for raw in raw_steps:
        step = _step(raw)
        names = _placeholders(step)
        slot_names = {n for n in names if n.startswith(SLOT_PREFIX)}
        others = names - slot_names - {"value"}
        if slot_names and others:
            raise DeriveSpecError(f"{DERIVE_KEY}: một bước không lấy cả từ link lẫn từ ô.")
        for name in others:
            if link is None or (name not in link and not name.startswith("query.")):
                raise DeriveSpecError(f"{DERIVE_KEY}: {{{name}}} không lấy từ link.")
        if slot_names or (from_slot and link is None):
            slot_steps.append(step)
        elif link is not None and (others or not from_slot):
            link_steps.append(step)
        else:
            raise DeriveSpecError(f"{DERIVE_KEY}: bước {step.tool} không rõ lấy {{value}} "
                                  "từ link hay từ ô.")
    return link_steps, slot_steps


def _check_slot_value(slot_steps: Sequence[ToolStep], has_value: bool) -> None:
    """A slot step naming ``{value}`` (or a ``verify`` step) needs a value set before it:
    by ``from_slot`` or an earlier slot step — else it can never run (refused)."""
    for step in slot_steps:
        if not has_value and ("value" in _placeholders(step) or step.verify):
            raise DeriveSpecError(f"{DERIVE_KEY}: bước {step.tool} cần {{value}} nhưng "
                                  "chưa có from_slot hay bước nào trước nó cho giá trị.")
        has_value = True


def parse(raw: Any) -> Derive:
    """The declaration, or :class:`DeriveSpecError` naming what is wrong."""
    if not isinstance(raw, Mapping):
        raise DeriveSpecError(f"{DERIVE_KEY} phải là đối tượng.")
    if type(raw.get("on_handoff", False)) is not bool:
        raise DeriveSpecError(f"{DERIVE_KEY}.on_handoff must be boolean.")
    decoder = ""
    url, hosts, compiled, query, link = raw.get("from_url"), "", [], "", None
    if url is not None:
        if not isinstance(url, Mapping):
            raise DeriveSpecError(f"{DERIVE_KEY}.from_url phải là đối tượng.")
        hosts = url.get("hosts_config")
        if not isinstance(hosts, str) or not hosts:
            raise DeriveSpecError(f"{DERIVE_KEY}.from_url thiếu hosts_config.")
        decoder = url.get("decoder", "")
        if decoder not in ("", "confluence_tiny"):
            raise DeriveSpecError(f"{DERIVE_KEY}.from_url.decoder is unknown.")
        templates = url.get("path") or ()
        templates = [templates] if isinstance(templates, str) else list(templates)
        compiled = [_path_rx(t) for t in templates]
        link = {"value"}.union(*(names for _, names in compiled))
        query = url.get("query") or ""
        if not isinstance(query, str):
            raise DeriveSpecError(f"{DERIVE_KEY}.from_url.query phải là chuỗi.")
    from_slot = _from_slot(raw["from_slot"]) if raw.get("from_slot") is not None else None
    steps = raw.get("from_tool") or ()
    steps = [steps] if isinstance(steps, Mapping) else list(steps)
    link_steps, slot_steps = _split_steps(steps, link=link, from_slot=from_slot is not None)
    _check_slot_value(slot_steps, from_slot is not None)
    if url is not None and not compiled and not query and not link_steps:
        raise DeriveSpecError(f"{DERIVE_KEY} không khai cách lấy giá trị nào từ link.")
    if url is None and from_slot is None and not slot_steps:
        raise DeriveSpecError(f"{DERIVE_KEY} không khai cách lấy giá trị nào "
                              "(from_url, from_slot hoặc {slot.<ô>}).")
    into, projects = _into(raw, url is not None, from_slot is not None or bool(slot_steps),
                           link_steps)
    return Derive(hosts, tuple(rx for rx, _ in compiled), query, tuple(link_steps),
                  from_slot, tuple(slot_steps), raw.get("on_handoff", False), decoder,
                  into, projects)


_PROJECT = re.compile(r"[A-Z][A-Z0-9_]*")


def verify_steps(steps: Sequence[ToolStep]) -> list[ToolStep]:
    """The steps that run on ``{value}`` ALONE (every placeholder is ``{value}``), in order —
    what checks a value given without a link (``into``, #2201)."""
    return [s for s in steps if _placeholders(s) <= {"value"}]


def _into(raw: Mapping[str, Any], has_url: bool, slot_based_: bool,
          link_steps: Sequence[ToolStep]) -> tuple[str, tuple[str, ...]]:
    """``(into, projects)`` (#2201): ``into`` names a field of an OBJECT input, read from a
    link only (one tier: never from another input) and CHECKED on the system — at least one
    ``verify`` step whose args name only ``{value}`` (a value given by the turn's context is
    never kept unread); ``projects`` goes with ``into``."""
    into, projects = raw.get("into", ""), raw.get("projects")
    if not isinstance(into, str) or (into and not re.fullmatch(_NAME, into)):
        raise DeriveSpecError(f"{DERIVE_KEY}.into phải là tên một trường.")
    if into and (not has_url or slot_based_):
        raise DeriveSpecError(f"{DERIVE_KEY}.into chỉ đi với from_url (không from_slot).")
    if into and not any(s.verify and "value" in _placeholders(s)
                        for s in verify_steps(link_steps)):
        raise DeriveSpecError(f"{DERIVE_KEY}.into cần một bước from_tool verify chỉ dùng "
                              "{value}.")
    if projects is None:
        return into, ()
    if not into or not isinstance(projects, str) or not projects.strip():
        raise DeriveSpecError(f"{DERIVE_KEY}.projects là chuỗi tiền tố, đi kèm into.")
    from services.runtime.workforce_seed.pack_v2 import TENANT_REF  # install-time ref

    tokens = [t for t in re.split(r"[\s,]+", TENANT_REF.sub("", projects)) if t]
    bad = [t for t in tokens if not _PROJECT.fullmatch(t)]
    if bad:
        raise DeriveSpecError(f"{DERIVE_KEY}.projects có tiền tố sai: {', '.join(bad)}.")
    return into, tuple(dict.fromkeys(tokens))


# ── the reason a person reads when a value could not be read (wording, R-21 review) ──
#: Kinds of failure: not readable with the person's account / the source value cannot be
#: looked up (its shape, or the tool refused it) / anything else (try later) / the source
#: WAS read but holds no usable value for this input (#2113: never "không tra được" then).
READ_ACCOUNT, READ_LOOKUP, READ_LATER, READ_MISSING = "account", "lookup", "later", "missing"
#: ``McpCallError.reason`` values that mean "not with this person's account" (a missing
#: or expired personal access token is ``auth``; ``no_credential_headers`` is mapped to
#: ``policy`` by the call paths today, listed so a raise site that keeps it is covered).
_ACCOUNT_REASONS = frozenset({"auth", "not_permitted", "sso_required", "sso_relogin",
                              "no_credential_headers"})


def failure_kind(exc: BaseException) -> str:
    """The :data:`READ_*` kind of a read fault, by its bounded ``reason`` (generic —
    never by tool): account ⇒ :data:`READ_ACCOUNT`; ``schema`` (the tool's input
    refused the value) ⇒ :data:`READ_LOOKUP`; anything else ⇒ :data:`READ_LATER`."""
    reason = getattr(exc, "reason", "")
    if reason in _ACCOUNT_REASONS:
        return READ_ACCOUNT
    return READ_LOOKUP if reason == "schema" else READ_LATER


#: :func:`read_fault` kinds: a fault a repeat may heal / a permanent answer (#2167).
FAULT_TRANSIENT, FAULT_REFUSED = "transient", "refused"


def read_fault(exc: BaseException) -> str:
    """Whether a raised read may heal by retrying — the hub's own classification, never a
    new list: ``McpCallError`` with a ``mcp_soft_read.TRANSIENT_REASONS`` reason (``http``,
    ``timeout``) or the server's ``retryable`` verdict ⇒ :data:`FAULT_TRANSIENT`; any other
    ``McpCallError`` (account, policy, schema, ssrf) or an ``OptionsSourceError`` (the
    tenant's policy) ⇒ :data:`FAULT_REFUSED`; any other fault (vault, worker, DB) ⇒
    transient."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError
    from services.runtime.tools.mcp_soft_read import TRANSIENT_REASONS

    if isinstance(exc, McpCallError):
        transient = exc.retryable or exc.reason in TRANSIENT_REASONS
        return FAULT_TRANSIENT if transient else FAULT_REFUSED
    return FAULT_REFUSED if isinstance(exc, OptionsSourceError) else FAULT_TRANSIENT


#: Severity of a field's fault: none < refused < transient (#2167 delta review 3).
_FAULT_RANK = {FAULT_REFUSED: 1, FAULT_TRANSIENT: 2}


def note_fault(faults: dict[str, str], name: str, exc: BaseException) -> None:
    """THE one writer of a field's fault: ``faults[name]`` becomes the MAX severity over
    every raised read of that input, across links and both passes (transient > refused >
    none) — a later, weaker answer never erases an earlier transient fault."""
    kind = read_fault(exc)
    if _FAULT_RANK[kind] > _FAULT_RANK.get(faults.get(name, ""), 0):
        faults[name] = kind


def ask_reason(kind: str, *, source: str, title: str) -> str:
    """Short, plain words for the person (no system text — that goes to the log only).
    ``source`` is already quoted (``«FADS-1»``) or a phrase (``link anh chị gửi``)."""
    if kind == READ_ACCOUNT:
        return (f"Em chưa đọc được {source} bằng tài khoản của anh chị nên chưa biết "
                f"«{title}» — anh chị nhập giúp em. (Lưu kết nối ở «Kết nối của tôi» thì "
                "lần sau em tự điền.)")
    if kind == READ_LOOKUP:
        return f"Em không tra được {source} nên chưa biết «{title}» — anh chị nhập giúp em."
    if kind == READ_MISSING:
        return (f"Em đã đọc {source} nhưng chưa thấy «{title}» trong đó — anh chị nhập "
                "giúp em.")
    return (f"Em chưa đọc được {source} lúc này nên chưa biết «{title}» — anh chị nhập "
            "giúp em.")


#: ``why`` of a read that answered with no value (``slot_derive.run_steps``): the source
#: WAS read, the value is not in it ⇒ :data:`READ_MISSING` on the slot pass.
NO_VALUE = "hệ thống không trả về giá trị"


def not_derived(*, title: str, source: str, why: str) -> str:
    """A read that answered, but not with one usable value (several values, not found on
    the system, a value the input refuses): the answer's own words, never "không tra
    được". Shared by both passes (``source`` = ``link`` or ``«FADS-1»``)."""
    return f"Em chưa suy ra được «{title}» từ {source} ({why})."


def slot_based(derive: Derive) -> bool:
    """The declaration reads another input's value (R-21: the second pass)."""
    return derive.from_slot is not None or bool(derive.slot_steps)


def check_slot_sources(inputs: Sequence[Any]) -> None:
    """Every input a declaration reads from (``from_slot.slot``, ``{slot.<name>}``) is
    an input of the SAME workflow, not itself read from another input (one tier, no
    chain, no loop) — else :class:`DeriveSpecError`. A login is never an input name a
    declaration can reach here (QĐ-1): only ``definition.inputs`` names are accepted."""
    items = [i for i in inputs if isinstance(i, Mapping)]
    names = {str(i.get("name") or i.get("key") or "") for i in items}
    parsed = {str(i.get("name") or i.get("key") or ""): parse(i[DERIVE_KEY])
              for i in items if DERIVE_KEY in i}
    from_slots = {n for n, d in parsed.items() if slot_based(d)}
    for name, derive in parsed.items():
        for source in derive.sources:
            if source not in names:
                raise DeriveSpecError(f"{DERIVE_KEY} của «{name}»: «{source}» không phải "
                                      "đầu vào của quy trình.")
            if source in from_slots:
                raise DeriveSpecError(f"{DERIVE_KEY} của «{name}»: «{source}» cũng suy từ "
                                      "ô khác (không suy dây chuyền).")


__all__ = ["DERIVE_KEY", "FAULT_REFUSED", "FAULT_TRANSIENT", "READ_ACCOUNT", "READ_LATER", "READ_LOOKUP", "READ_MISSING",
           "SLOT_PREFIX", "Derive",
           "DeriveSpecError", "FromSlot", "NO_VALUE", "ToolStep", "ask_reason",
           "check_slot_sources", "failure_kind", "not_derived", "note_fault", "parse", "read_fault",
           "slot_based",
           "step_values", "taken", "verify_steps"]


def decode_url(parts: Any, derive: Derive, bound: dict[str, str]) -> dict[str, str] | None:
    """Opt-in Confluence tiny codec: 32-bit little endian, omitted zero symbols.

    Declare ``from_url.decoder = "confluence_tiny"`` alongside the ordinary paths.
    Only /x/<code> is decoded; other URLs retain the existing bindings.
    Noncanonical codes and conflicting page IDs are refused before any read.
    """
    if derive.decoder != "confluence_tiny" or not parts.path.startswith("/x/"):
        return bound
    code = parts.path[3:]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,6}", code):
        return None
    data = base64.urlsafe_b64decode(code.ljust(8, "A"))
    page = int.from_bytes(data[:4], "little")
    canonical = base64.urlsafe_b64encode(data[:4]).decode().rstrip("=A")
    if not page or canonical != code or parts.query:
        return None
    return {**bound, "query.pageId": str(page)}
