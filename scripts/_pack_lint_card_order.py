"""Card-order check of ``scripts/pack_lint.py`` (GitLab #3104).

An approval card lists its ``editable_inputs`` in the order the pack declares them. A field
whose choice list is read from another card field (``x-agentos-options-from.arguments``
carrying ``${<field>}`` / ``${<field>{s}}``) is empty until that parent is picked, so the
parent has to be listed BEFORE it: otherwise the approver opens the child first, sees
"pick <parent> first", and scrolls down and back up (SR-05.1: Tỉnh Thành / Quận Huyện /
Phường Xã above Vùng Miền Địa Chính).

The order is pack DATA, not something the runtime sorts: lint refuses a card whose child
comes first. Generic for every approval in every pack - it knows no workflow or field name.
"""
from __future__ import annotations

import re
from typing import Any, Iterator

from _pack_lint_checks import Finding

CHECK = "card_order"
#: ``${region}`` / ``${region{s}}`` (the per-shop suffix of a repeated field); a ``.`` in the
#: reference (``${s01c_lookup.rows_derived.0.x}``) is a step output, not a card field.
_FIELD_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:\{s\})?\}")


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def parents_of(entry: dict) -> list[str]:
    """Card fields the choice list of ``entry`` is read from, in first-seen order."""
    source = entry.get("x-agentos-options-from")
    arguments = source.get("arguments") if isinstance(source, dict) else None
    return list(dict.fromkeys(m for s in _strings(arguments) for m in _FIELD_REF.findall(s)))


def check_card_order(definition: dict, where: str) -> list[Finding]:
    out: list[Finding] = []
    for step in definition.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "approval":
            continue
        entries = [e for e in step.get("editable_inputs") or [] if isinstance(e, dict)]
        position = {e.get("name"): i for i, e in enumerate(entries)}
        for i, entry in enumerate(entries):
            for parent in parents_of(entry):
                if parent in position and position[parent] > i:
                    out.append(Finding(
                        CHECK, f"{where}.step[{step.get('id')}].editable_inputs[{entry.get('name')}]",
                        f"'{entry.get('name')}' reads its choices from '{parent}' but is listed "
                        f"before it (position {i + 1} vs {position[parent] + 1}): list the parent "
                        "field first, so the approver fills the card top to bottom"))
    return out
