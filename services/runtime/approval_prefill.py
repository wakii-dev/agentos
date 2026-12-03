"""Prefill an approval-card field with the run's ONE suggestion (spec approval-card-prefill).

Harness component: **Governance** (the HITL card shows what the run will use, the approver can
still change it). Generic for every workflow; opt-in per ``editable_inputs`` entry::

    {"name": "district", "suggested": "${shop_value.rows_derived.{i}.sug_district}",
     "prefill": true}

A field is prefilled only when the entry declares ``"prefill": true``, the field is not a
multi-value field (``multiple``), the run has no value for it yet (empty or blank — a value the
requester or an earlier amendment set is kept) and the run suggests EXACTLY one value (R-1,
R-2). The card then shows that value; approving sends it like any edit (AD-2), and the decision
marks it ``prefilled`` in the ``approval.amended`` audit event when the value is still that one
suggestion (R-8, :func:`verified_prefilled`).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

#: ``editable_inputs`` entry key (bool): show the run's single suggestion as the field's value.
PREFILL_KEY = "prefill"


def prefill_value(entry: Any, value: Any, suggested: list[str] | None) -> str | None:
    """The value a card field shows prefilled, or ``None`` (field unchanged)."""
    if not isinstance(entry, Mapping) or entry.get(PREFILL_KEY) is not True:
        return None
    if entry.get("multiple") is True:
        return None
    if value is not None and str(value).strip():
        return None
    if not suggested or len(suggested) != 1:
        return None
    return suggested[0]


def verified_prefilled(fields: Iterable[Mapping[str, Any]], names: Iterable[str],
                       amendments: Mapping[str, Any]) -> set[str]:
    """The names the client reports as prefilled AND untouched that really are: the field is
    prefilled on the card the server builds NOW and the value sent equals its prefilled value.
    Anything else (a typed value, an unknown name) is an ordinary edit — never refused."""
    shown = {str(f.get("name")): str(f.get("value") or "") for f in fields
             if isinstance(f, Mapping) and f.get("prefilled") is True}
    out: set[str] = set()
    for name in names:
        name = str(name)
        sent = amendments.get(name)
        if name in shown and isinstance(sent, str) and sent.strip() == shown[name].strip():
            out.add(name)
    return out


def prefill_problems(definition: Mapping[str, Any] | None) -> list[str]:
    """Why a ``prefill`` declaration is wrong (``pack_lint``, R-7): not a bool, on a
    multi-value field, or on a field with no suggestion to prefill from."""
    out: list[str] = []
    for step in (definition or {}).get("steps") or ():
        if not isinstance(step, Mapping) or step.get("type") != "approval":
            continue
        for entry in step.get("editable_inputs") or ():
            if not isinstance(entry, Mapping) or PREFILL_KEY not in entry:
                continue
            where = f"{step.get('id')}.{entry.get('name')}"
            if not isinstance(entry[PREFILL_KEY], bool):
                out.append(f"{where}: prefill must be true or false")
            elif entry[PREFILL_KEY] and entry.get("multiple") is True:
                out.append(f"{where}: a multi-value field is never prefilled (prefill + multiple)")
            elif entry[PREFILL_KEY] and entry.get("suggested") is None:
                # suggested_from is resolved per options request, never when the card is built
                out.append(f"{where}: prefill needs a suggested ${{ref}} (suggested_from is not "
                           "read when the card is built)")
    return out


__all__ = ["PREFILL_KEY", "prefill_problems", "prefill_value", "verified_prefilled"]
