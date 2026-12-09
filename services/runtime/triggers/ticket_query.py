"""Poll arguments and ticket items, derived from the TOOL's own schemas (T-5).

No server is special-cased: the ticket trigger names a server + search tool + query
(pack schema ``WorkerPackTriggerTicket``) and the stored ``mcp_server_tools`` row
says how that tool takes them. The rules, all read off ``input_schema`` /
``output_schema``:

Arguments
  * the query goes to ``jql`` if the tool has it, else ``query``, else the ONLY other
    required property (e.g. a ``category`` enum) — anything else is ambiguous ⇒ fail;
  * a tool with NEITHER ``jql`` nor ``query`` may instead take a query of named
    arguments ``name=value; name=value`` (S2c — e.g. ``category=bhxh;
    company_code=${tenant.ssc_company}``): every name is an input of the tool (not the
    watermark), no name twice, no empty value, and every required input except the
    watermark is given — else fail. This is how a filter the tool needs (a tenant scope,
    ``x-agentos-tenant-scope``) travels in the ONE stored ``query`` text;
  * the watermark goes to ``updated_since`` (ISO-8601) if the tool has it; else, for a
    ``jql`` tool, into the JQL as ``AND updated >= "yyyy-MM-dd HH:mm" ORDER BY updated
    ASC`` (minute floor, inclusive — re-fetched tickets are absorbed by the ledger);
    a tool with neither cannot be polled incrementally ⇒ fail;
  * ``top_k`` (when present) is set to its schema ``maximum``.

Items
  * the ONLY array-of-objects property of the output is the ticket list;
  * a ticket's key is ``key`` else ``id``; its version is ``updated`` else
    ``updated_at`` else ``created_at`` (``''`` ⇒ the ticket starts one run, ever).

Pure functions — no I/O, no clock (the caller passes the initial watermark).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .targets import SpawnRefused

_ORDER_BY = re.compile(r"\border\s+by\b", re.IGNORECASE)
KEY_FIELDS = ("key", "id")
VERSION_FIELDS = ("updated", "updated_at", "created_at")
WATERMARK_ARG = "updated_since"


@dataclass(frozen=True)
class TicketItem:
    key: str
    version: str
    item: dict[str, Any]


def parse_ts(value: Any) -> datetime | None:
    """ISO-8601 (incl. Jira's ``+0700`` offset) → aware datetime; ``None`` if not one."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _jql_with_watermark(jql: str, since: datetime) -> str:
    """``(<jql>) AND updated >= "<minute>" ORDER BY updated ASC`` (user ORDER BY dropped)."""
    head = _ORDER_BY.split(jql, maxsplit=1)[0].strip()
    stamp = since.strftime("%Y-%m-%d %H:%M")
    return f'({head}) AND updated >= "{stamp}" ORDER BY updated ASC'


def _query_arg(props: dict[str, Any], required: list[str]) -> str:
    for name in ("jql", "query"):
        if name in props:
            return name
    others = [r for r in required if r != WATERMARK_ARG]
    if len(others) == 1:
        return others[0]
    raise SpawnRefused(
        "công cụ quét ticket không có tham số truy vấn rõ ràng (jql/query hoặc đúng một "
        f"tham số bắt buộc) — có: {sorted(props)}", code="TicketToolUnsupported")


#: ``name=value`` of a named-argument query (S2c); pairs are ``;``-separated.
_PAIR = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", re.DOTALL)


def _refuse(message: str) -> SpawnRefused:
    return SpawnRefused(message, code="TicketToolUnsupported")


def named_arguments(input_schema: dict[str, Any], query: str) -> dict[str, str] | None:
    """The query as named arguments (``name=value; …``), or ``None`` when it is a plain
    query value (no ``=`` pair, or the tool takes ``jql`` / ``query``). Fails loud on a
    malformed pair list — never a half-parsed query."""
    props = dict((input_schema or {}).get("properties") or {})
    if "jql" in props or "query" in props or "=" not in str(query or ""):
        return None
    pairs: dict[str, str] = {}
    for chunk in str(query).split(";"):
        if not chunk.strip():
            continue
        m = _PAIR.match(chunk)
        if not m:
            raise _refuse(f"truy vấn quét ticket: {chunk.strip()!r} không phải tên=giá trị")
        name, value = m.group(1), m.group(2).strip()
        if name in pairs:
            raise _refuse(f"truy vấn quét ticket: tham số {name!r} xuất hiện hai lần")
        if name == WATERMARK_ARG or name not in props:
            raise _refuse(f"truy vấn quét ticket: {name!r} không phải tham số của công cụ "
                          f"(có: {sorted(set(props) - {WATERMARK_ARG})})")
        if not value:
            raise _refuse(f"truy vấn quét ticket: tham số {name!r} rỗng")
        pairs[name] = value
    required = [str(r) for r in (input_schema or {}).get("required") or []]
    missing = [r for r in required if r != WATERMARK_ARG and r not in pairs]
    if missing:
        raise _refuse(f"truy vấn quét ticket thiếu tham số bắt buộc {missing}")
    return pairs


def build_poll_arguments(input_schema: dict[str, Any], *, query: str, since: datetime,
                         test_prefixes: tuple[str, ...] = ()) -> dict[str, Any]:
    """The arguments for one poll call. ``since`` = watermark (or the arm time);
    ``test_prefixes`` narrows a JQL query to test tickets (:func:`narrow_jql_to_test`)."""
    props = dict((input_schema or {}).get("properties") or {})
    named = named_arguments(input_schema, query)
    if named is not None:
        if WATERMARK_ARG not in props:
            raise _refuse(f"công cụ quét ticket không nhận mốc thời gian ({WATERMARK_ARG}) "
                          "— không quét gia tăng được")
        return {**named, WATERMARK_ARG: since.isoformat()}
    required = [str(r) for r in (input_schema or {}).get("required") or []]
    arg = _query_arg(props, required)
    args: dict[str, Any] = {}
    if WATERMARK_ARG in props:
        args[arg] = query
        args[WATERMARK_ARG] = since.isoformat()
    elif arg == "jql":
        args[arg] = narrow_jql_to_test(_jql_with_watermark(query, since), test_prefixes)
    else:
        raise SpawnRefused(
            f"công cụ quét ticket không nhận mốc thời gian ({WATERMARK_ARG}/jql) — "
            "không quét gia tăng được", code="TicketToolUnsupported")
    top = props.get("top_k")
    if isinstance(top, dict) and isinstance(top.get("maximum"), int):
        args["top_k"] = top["maximum"]
    return args


_ISSUE_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]*-\d+$")


def can_read_by_key(input_schema: dict[str, Any]) -> bool:
    """Can the trigger's tool be asked for named tickets? Only a ``jql`` tool can (#2947)."""
    return "jql" in dict((input_schema or {}).get("properties") or {})


def build_key_arguments(input_schema: dict[str, Any], *, query: str, keys: list[str],
                        test_prefixes: tuple[str, ...] = ()) -> dict[str, Any]:
    """Arguments to read ``keys`` AGAIN with the trigger's own condition: ``(<jql>) AND key in
    (…) ORDER BY updated ASC`` — no watermark (the ticket is older than it). A ticket that no
    longer matches the query is simply not returned. Keys are checked against the issue-key
    shape before they reach the JQL; anything else is refused."""
    props = dict((input_schema or {}).get("properties") or {})
    if "jql" not in props:
        raise _refuse("công cụ quét ticket không nhận jql — "
                      "không đọc lại theo mã ticket được")
    bad = [k for k in keys if not _ISSUE_KEY.match(str(k))]
    if bad or not keys:
        raise _refuse(f"mã ticket không hợp lệ để đọc lại: {bad or 'trống'}")
    head = _ORDER_BY.split(query, maxsplit=1)[0].strip()
    listed = ", ".join(sorted({str(k) for k in keys}))
    args: dict[str, Any] = {"jql": narrow_jql_to_test(
        f"({head}) AND key in ({listed}) ORDER BY updated ASC", test_prefixes)}
    top = props.get("top_k")
    if isinstance(top, dict) and isinstance(top.get("maximum"), int):
        args["top_k"] = top["maximum"]
    return args


def _ticket_list(output: dict[str, Any]) -> list[Any]:
    lists = [v for v in (output or {}).values()
             if isinstance(v, list) and all(isinstance(x, dict) for x in v)]
    if len(lists) != 1:
        raise SpawnRefused(
            f"kết quả quét ticket phải có đúng một danh sách ticket (có {len(lists)})",
            code="TicketOutputUnsupported")
    return lists[0]


def split_items(output: dict[str, Any]) -> tuple[list[TicketItem], list[dict[str, Any]]]:
    """``(items, skipped)`` of one poll. ``items`` = tickets with a key, oldest version
    first. A ticket without a key/id is one bad ticket, not a bad poll: it is skipped and
    described in ``skipped`` (``{"position", "missing"}`` — no ticket payload, so nothing
    sensitive reaches logs/audit) for the caller to count and audit. A list that is not
    exactly one ticket list is a schema problem and still raises — and so does a list in
    which NO ticket has a key: that is the tool's answer changing shape (a renamed key
    field), not bad tickets, and skipping them all would stop the trigger without a sound."""
    items: list[TicketItem] = []
    skipped: list[dict[str, Any]] = []
    for pos, raw in enumerate(_ticket_list(output)):
        key = next((str(raw[f]) for f in KEY_FIELDS if raw.get(f)), "")
        if not key:
            skipped.append({"position": pos, "missing": list(KEY_FIELDS)})
            continue
        version = next((str(raw[f]) for f in VERSION_FIELDS if raw.get(f)), "")
        items.append(TicketItem(key=key, version=version, item=dict(raw)))
    if skipped and not items:
        raise SpawnRefused("không ticket nào trong kết quả quét có key/id",
                           code="TicketOutputUnsupported")
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(items, key=lambda t: (parse_ts(t.version) or epoch, t.key)), skipped


def extract_items(output: dict[str, Any]) -> list[TicketItem]:
    """Tickets with a key, oldest version first (keyless ones: see :func:`split_items`)."""
    return split_items(output)[0]


def next_watermark(current: str | None, items: list[TicketItem]) -> str | None:
    """The newest parseable version of the batch, never moving backwards."""
    best_raw, best = current, parse_ts(current)
    for item in items:
        ts = parse_ts(item.version)
        if ts is not None and (best is None or ts > best):
            best_raw, best = item.version, ts
    return best_raw


_PREFIX_SEP = r"[\s\-_.]*"


def summary_prefix_matcher(prefixes: tuple[str, ...] | list[str]):
    """``ticket -> bool``: does the ticket's ``summary`` START with one of ``prefixes``?

    Lenient on purpose (a test ticket typed by hand must not be missed): case-insensitive,
    an optional opening bracket, and between the prefix's words any run of space / ``-`` /
    ``_`` / ``.`` or nothing — ``AI TEST`` matches ``[AI TEST]``, ``[ai-test]``,
    ``AITEST:``, ``(Ai_Test)``. The prefix must end at a word boundary (``AI TESTER``
    does not match). No prefixes ⇒ ``None`` (no filter)."""
    patterns = []
    for prefix in prefixes:
        words = re.findall(r"[0-9a-z]+", prefix.lower())
        if words:
            patterns.append(re.compile(
                r"^\s*[\[\(\{]?\s*" + _PREFIX_SEP.join(map(re.escape, words))
                + r"(?![0-9a-z])", re.IGNORECASE))
    if not patterns:
        return None

    def matches(ticket: dict[str, Any]) -> bool:
        summary = ticket.get("summary")
        return isinstance(summary, str) and any(p.match(summary) for p in patterns)

    return matches


def narrow_jql_to_test(jql: str, prefixes: tuple[str, ...] | list[str]) -> str:
    """``jql`` AND-ed with a summary phrase search per test prefix (GitLab #1822).

    A TEST environment (prefixes configured) must ask Jira for its test tickets, not cut
    a page of real ones and filter it afterwards: a search capped at N tickets
    (``max_results`` / ``top_k``) otherwise never reaches a fresh test ticket. The phrase
    search is a SUPERSET (``[phân quyền] [AI TEST]`` also matches); the exact "starts
    with" rule stays :func:`summary_prefix_matcher`, applied after. No prefixes ⇒
    ``jql`` unchanged (prod)."""
    phrases: list[str] = []
    for prefix in prefixes:  # the matcher's lenient forms: "ai test" and the joined "aitest"
        words = re.findall(r"[0-9a-z]+", prefix.lower())
        for form in (" ".join(words), "".join(words)):
            if form and form not in phrases:
                phrases.append(form)
    if not phrases or not isinstance(jql, str) or not jql.strip():
        return jql
    parts = _ORDER_BY.split(jql, maxsplit=1)
    order = jql[len(parts[0]):]
    test = " OR ".join(f'summary ~ "\\"{p}\\""' for p in phrases)
    return f"({parts[0].strip()}) AND ({test}){' ' + order.strip() if order else ''}"


def test_scoped_arguments(arguments: dict[str, Any], *, effects: Any) -> dict[str, Any]:
    """A READ call's ``arguments`` with its ``jql`` narrowed to the configured test
    tickets (``AGENTOS_TICKET_POLL_SUMMARY_PREFIXES``); a write, a call without ``jql`` or
    an env without prefixes (prod) gets ``arguments`` unchanged."""
    if effects != "read" or not isinstance(arguments.get("jql"), str):
        return arguments
    from services.api.config_tunables import get_ticket_poll_summary_prefixes

    prefixes = get_ticket_poll_summary_prefixes()
    return {**arguments, "jql": narrow_jql_to_test(arguments["jql"], prefixes)}


__all__ = ["TicketItem", "build_poll_arguments", "extract_items", "named_arguments",
           "narrow_jql_to_test", "next_watermark", "parse_ts", "summary_prefix_matcher",
           "split_items", "test_scoped_arguments"]
