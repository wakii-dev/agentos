"""The profile mapping language: tool arguments → vendor request, vendor answer → tool output.

A vendor profile (``vendor_profiles``, spec mcp-external-gateway §Design) describes every
tool as DATA. This module is the one interpreter of that data — no vendor names, no
per-vendor branches. The language is closed and small on purpose:

Request side (``path`` / ``query`` / ``body`` of a profile tool), ``$.`` = the ARGUMENTS:

* ``"$.text"`` / ``"$.recipient.id"`` — an argument value (missing ⇒ the key is dropped);
* ``{"$const": v}`` — a literal (also for a literal string that starts with ``$``);
* ``{"$json": <template>}`` — the rendered template serialised as a JSON string (a vendor
  that takes a JSON document inside one query parameter);
* any other dict / list — rendered element-wise; any other scalar — itself;
* ``path`` placeholders ``{name}``: a profile ``vars`` entry, ``account_ref`` (the
  account header the hub sends), or an argument — each value must be one safe path
  segment and is percent-encoded, so an argument can never change the host or climb
  out of the path.

``$.account_ref`` in ``query`` / ``body`` is the account header (when the profile names
one); it can never be an argument.

Response side (``returns``), ``$.`` = the VENDOR ANSWER (or the current item):

* ``"$.data.id"`` / ``"$.items[0].id"`` — a value at a path (missing ⇒ ``None``);
* ``{"$each": "$.data", "map": {...}}`` — map every element of a list (``$.`` = element);
* ``{"$const": v}`` and nested dict / list templates as above.
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

PLACEHOLDER_RE = re.compile(r"\{([a-z][a-z0-9_]{0,63})\}")
#: One path segment: no "/", no "..", no whitespace/controls, bounded length.
SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.:@~-]{1,256}$")
_STEP_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)?((?:\[\d+\])*)$")
_MISSING = object()

#: Name of the path placeholder filled from the hub's account header.
ACCOUNT_PLACEHOLDER = "account_ref"


class MappingError(ValueError):
    """A request cannot be built from the arguments (bad segment / missing value)."""


class MappingSpecError(ValueError):
    """A profile template is malformed — raised when the profile loads, never per call."""


def _steps(expr: str) -> list[str | int]:
    """``"$.a.b[0].c"`` → ``["a", "b", 0, "c"]``."""
    if expr == "$":
        return []
    if not expr.startswith("$."):
        raise MappingSpecError(f"path {expr!r} must start with '$.'")
    out: list[str | int] = []
    for part in expr[2:].split("."):
        m = _STEP_RE.match(part)
        if not m or (not m.group(1) and not m.group(2)):
            raise MappingSpecError(f"path {expr!r}: bad step {part!r}")
        if m.group(1):
            out.append(m.group(1))
        out.extend(int(i) for i in re.findall(r"\[(\d+)\]", m.group(2)))
    return out


def lookup(doc: Any, expr: str) -> Any:
    """The value at ``expr`` in ``doc``, or ``None`` when any step is absent."""
    cur = doc
    for step in _steps(expr):
        if isinstance(step, int):
            cur = cur[step] if isinstance(cur, list) and step < len(cur) else None
        else:
            cur = cur.get(step) if isinstance(cur, dict) else None
        if cur is None:
            return None
    return cur


def _is_ref(value: Any) -> bool:
    return isinstance(value, str) and (value == "$" or value.startswith("$."))


def check_template(tpl: Any, where: str) -> None:
    """Fail loud at load time on a malformed template (bad path, unknown ``$`` operator)."""
    if _is_ref(tpl):
        _steps(tpl)
    elif isinstance(tpl, str) and tpl.startswith("$"):
        raise MappingSpecError(f"{where}: {tpl!r} — use {{'$const': ...}} for a literal '$'")
    elif isinstance(tpl, dict):
        ops = [k for k in tpl if k.startswith("$")]
        if ops:
            if ops == ["$const"] and len(tpl) == 1:
                return
            if ops == ["$json"] and len(tpl) == 1:
                check_template(tpl["$json"], f"{where}.$json")
                return
            if set(tpl) == {"$each", "map"}:
                _steps(tpl["$each"])
                check_template(tpl["map"], f"{where}.map")
                return
            raise MappingSpecError(f"{where}: unknown operator(s) {ops}")
        for k, v in tpl.items():
            check_template(v, f"{where}.{k}")
    elif isinstance(tpl, list):
        for i, v in enumerate(tpl):
            check_template(v, f"{where}[{i}]")


def render(tpl: Any, doc: Any, *, drop_missing: bool = True) -> Any:
    """Render one template against ``doc`` (arguments or a vendor answer).

    A ref that resolves to nothing is DROPPED from its dict when ``drop_missing`` (request
    side: an optional argument the caller did not give is not sent) and kept as ``None``
    otherwise (response side: the tool output keeps a stable shape, ``null`` = absent).
    At top level and in lists it is always ``None``."""
    out = _render(tpl, doc, drop_missing)
    return None if out is _MISSING else out


def _render(tpl: Any, doc: Any, drop: bool) -> Any:
    if _is_ref(tpl):
        value = lookup(doc, tpl)
        return _MISSING if value is None else value
    if isinstance(tpl, dict):
        if set(tpl) == {"$const"}:
            return tpl["$const"]
        if set(tpl) == {"$json"}:
            return json.dumps(render(tpl["$json"], doc), ensure_ascii=False,
                              separators=(",", ":"))
        if set(tpl) == {"$each", "map"}:
            items = lookup(doc, tpl["$each"])
            if items is not None and not isinstance(items, list):
                return _MISSING
            return [render(tpl["map"], item, drop_missing=drop) for item in (items or [])]
        rendered = {k: _render(v, doc, drop) for k, v in tpl.items()}
        if drop:
            return {k: v for k, v in rendered.items() if v is not _MISSING}
        return {k: (None if v is _MISSING else v) for k, v in rendered.items()}
    if isinstance(tpl, list):
        return [None if v is _MISSING else v for v in (_render(x, doc, drop) for x in tpl)]
    return tpl


def placeholders(path: str) -> list[str]:
    return PLACEHOLDER_RE.findall(path)


def render_path(path: str, *, args: dict[str, Any], variables: dict[str, Any],
                account_ref: str | None) -> str:
    """Fill ``{name}`` placeholders; every value is ONE safe, percent-encoded segment."""

    def value_of(name: str) -> str:
        if name in variables:
            raw: Any = variables[name]
        elif name == ACCOUNT_PLACEHOLDER:
            raw = account_ref
        else:
            raw = args.get(name)
        if raw is None or isinstance(raw, (dict, list, bool)):
            raise MappingError(f"thiếu giá trị cho {{{name}}} trong đường dẫn")
        text = str(raw)
        if not SAFE_SEGMENT_RE.match(text) or text in (".", ".."):
            raise MappingError(f"giá trị cho {{{name}}} không phải một đoạn đường dẫn hợp lệ")
        return quote(text, safe="")

    rendered = PLACEHOLDER_RE.sub(lambda m: value_of(m.group(1)), path)
    if "{" in rendered or "}" in rendered:
        raise MappingError("đường dẫn còn tham số chưa điền")
    return rendered


def query_value(value: Any) -> str:
    """A rendered query value as the string a vendor expects."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


__all__ = ["ACCOUNT_PLACEHOLDER", "MappingError", "MappingSpecError", "check_template",
           "lookup", "placeholders", "query_value", "render", "render_path"]
