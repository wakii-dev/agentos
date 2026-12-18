"""Fan-out suggestions for an approval card (spec ams-w1-auto-access-monitor R-17, #1946).

Harness components: **Context** (the card's suggestions are re-read from the system on
the card's CURRENT values) + **Tool** (every call goes through the ONE options door —
``_approval_options._tool_choices`` → ``tools/mcp_options.load_options`` → the hub — with
its read-only rule, credentials and the source's own ``keep_items`` minimisation).

Some systems have no single "list X of Y" endpoint (aegis forwards a REST API 1:1, one
call = one endpoint), so a ``suggested_from`` may declare ``each``: the FIRST call lists
entries, then ONE call per kept entry; the answers are unioned (first seen wins, order
kept). Shape (data in the pack; generic, knows no system)::

    "suggested_from": {"server", "tool", "items", "value", "label", "arguments",
      "each": {"as": "entry",                      # name of one listed entry in refs
               "exclude": ["Name", ...],           # optional: drop entries by label
               "derive": {"id": "<expr on col>"},  # optional: expr_engine, col = {value,
                                                   #   label} of the entry (the language
                                                   #   of a library-table derive rule)
               "tool", "server"?, "items", "value", "label", "hint"?,
               "arguments": {"arg": "${entry.id}" | "${<input>}"},
               "keep_items": {...},                # optional: the hub keeps only these
               "max": 50}}                         # more entries ⇒ fail loud

Fail loud: a bad declaration, more entries than ``max``, any sub-call failing or the
whole fan-out exceeding :data:`FANOUT_TIMEOUT_S` raise :class:`OptionsSourceError` /
``McpCallError`` — the caller then shows the static ``suggested`` with the reason, never
a partial (silently wrong) list.
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Mapping

from services.runtime.tools.mcp_options import Choice, OptionsSourceError

EACH_KEY = "each"
#: Hard ceiling of one fan-out (also the default ``max``): the cap of a step for_each.
MAX_FANOUT = 50
#: Wall clock of the whole fan-out (every sub-call), seconds — a card list never hangs.
FANOUT_TIMEOUT_S = 30.0
_SOURCE_KEYS = ("server", "tool", "items", "value", "label", "hint", "keep_items")

Load = Callable[[Any, dict[str, str]], Awaitable[list[Choice]]]


def _spec(raw: Mapping[str, Any]) -> dict[str, Any]:
    each = raw.get(EACH_KEY)
    where = f"suggested_from.{EACH_KEY}"
    if not isinstance(each, Mapping):
        raise OptionsSourceError(f"{where} phải là một đối tượng.")
    alias = each.get("as")
    if not isinstance(alias, str) or not alias.isidentifier():
        raise OptionsSourceError(f"{where}.as phải là một tên (vd entry).")
    limit = each.get("max", MAX_FANOUT)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_FANOUT:
        raise OptionsSourceError(f"{where}.max phải là số nguyên 1..{MAX_FANOUT}.")
    exclude = each.get("exclude") or []
    derive = each.get("derive") or {}
    if not isinstance(exclude, list) or not all(isinstance(x, str) for x in exclude):
        raise OptionsSourceError(f"{where}.exclude phải là danh sách tên.")
    if not isinstance(derive, Mapping) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in derive.items()):
        raise OptionsSourceError(f"{where}.derive phải là {{tên: biểu thức}}.")
    return {"each": each, "as": alias, "max": limit, "derive": dict(derive),
            "exclude": {x.casefold() for x in exclude}}


def _entry(choice: Choice, derive: Mapping[str, str]) -> dict[str, Any]:
    from services.runtime.specs.expr_engine import ExprError, evaluate

    entry: dict[str, Any] = {"value": choice.value, "label": choice.label}
    col = dict(entry)
    for name, expr in derive.items():
        try:
            entry[name] = evaluate(expr, {"col": col})
        except ExprError as exc:
            raise OptionsSourceError(f"suggested_from.each.derive.{name}: {exc}") from exc
    return entry


async def _fan_out(raw: Mapping[str, Any], bound: dict[str, str],
                   board: Mapping[str, Any], load: Load) -> list[Choice]:
    from services.runtime.tools.mcp_options import bound_arguments

    spec = _spec(raw)
    each = spec["each"]
    listed = await load({k: v for k, v in raw.items() if k != EACH_KEY}, bound)
    entries = [_entry(c, spec["derive"]) for c in listed
               if c.label.casefold() not in spec["exclude"]]
    if len(entries) > spec["max"]:
        raise OptionsSourceError(
            f"có {len(entries)} mục cần đọc, quá giới hạn {spec['max']} — chọn trên danh "
            "sách đầy đủ hoặc gõ giá trị.")
    sub = {k: each[k] for k in _SOURCE_KEYS if each.get(k) is not None}
    sub.setdefault("server", raw.get("server"))
    out: list[Choice] = []
    seen: set[str] = set()
    for entry in entries:
        args, missing = bound_arguments(
            {"arguments": each.get("arguments") or {}}, {**board, spec["as"]: entry})
        if missing:
            raise OptionsSourceError(f"thiếu giá trị cho {', '.join(missing)}.")
        for choice in await load(sub, args):
            if choice.value not in seen:
                seen.add(choice.value)
                out.append(choice)
    return out


async def fan_out(raw: Mapping[str, Any], bound: dict[str, str],
                  board: Mapping[str, Any], load: Load) -> list[Choice]:
    """The union of the per-entry answers (module doc), bounded by
    :data:`FANOUT_TIMEOUT_S`; any failure raises (never a partial list)."""
    try:
        return await asyncio.wait_for(_fan_out(raw, bound, board, load), FANOUT_TIMEOUT_S)
    except asyncio.TimeoutError as exc:
        raise OptionsSourceError(
            f"đọc danh sách đề xuất quá {int(FANOUT_TIMEOUT_S)} giây.") from exc


def merge_suggested(suggested: list[Choice], others: list[Choice]
                    ) -> list[tuple[Choice, bool]]:
    """Suggestions first (marked ``True``), then the other choices not already listed. A
    suggestion that is only a code (label == value, e.g. a ``suggested`` ``${ref}``) takes the
    name the source gives the same value (#2672: «80002» ⇒ «Kho tổng Hà Nội»): the source row
    was dropped as a duplicate, so its name never reached the card."""
    named = {c.value: c for c in others if c.label and c.label != c.value}
    seen = {c.value for c in suggested}
    out = [(named.get(c.value, c) if c.label == c.value else c, True) for c in suggested]
    return out + [(c, False) for c in others if c.value not in seen]


__all__ = ["merge_suggested", "EACH_KEY", "FANOUT_TIMEOUT_S", "MAX_FANOUT", "fan_out"]
