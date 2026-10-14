"""Recognise a "every remaining column" placeholder where a column NAME is expected.

An extractor (or a picker) sometimes writes the INTENT instead of names — ``"*"``,
``"<tất cả cột ngày từ cột D trở đi>"``, ``"all"`` — for an unpivot's ``value_vars``. The
op's own default for an omitted ``value_vars`` IS "every non-id column", so the honest
lowering is to drop the placeholder, not to ship it as a phantom column name that the
column gate rejects (or the runtime refuses as ``value_vars columns absent: ['*']``).
"""

from __future__ import annotations

import re

_WILDCARD = re.compile(
    r"^\s*(?:\*|all|all columns|tất cả|tat ca|<[^<>]*>|\[[^\[\]]*\]|\{[^{}]*\})\s*$",
    re.IGNORECASE,
)


def is_wildcard_column(name: object) -> bool:
    """True when ``name`` is a placeholder for "all (remaining) columns", not a column."""
    return isinstance(name, str) and bool(_WILDCARD.match(name))


__all__ = ["is_wildcard_column"]
