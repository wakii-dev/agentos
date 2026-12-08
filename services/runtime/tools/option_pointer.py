"""The strict JSON pointer an options source reads its rows and fields with (split out of
``mcp_options`` to keep that module inside its size budget).
"""
from __future__ import annotations

import re
from typing import Any, Mapping

_SELECT = re.compile(r"^\[([^=\]]+)=([^\]]*)\]$")


def pointer(doc: Any, pointer: str) -> Any:
    """RFC 6901, strict: a missing key or index is an error (never ``None``).

    One extension (spec ams-w1-auto-access-monitor R-25): a segment ``[key=value]`` on an
    array selects its FIRST object whose ``key`` equals ``value`` — e.g.
    ``/items/[id=customfield_10530]/allowed_values`` (the allowed values of one field in a
    list of fields). No match is the same loud error as a missing key."""
    from .mcp_options import OptionsSourceError  # defined there: imported here to avoid a cycle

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

__all__ = ["pointer"]
