"""``repeat`` on an approval card's ``editable_inputs`` entry (#2610, spec ams-sr-05-1-go-live
R-17, AD-31 to AD-33).

    {"name": "district", "repeat": {"over": "${shops.rows_derived.0.list}", "key": "code",
                                    "start": 1, "max": 50, "into": "shop_edits"}}

The entry keeps its own field (row 0, shop 1, exactly as before). For each element of the list
``over`` points at, from position ``start``, the card opens one more field of the SAME input
contract: ``<name>_<k>`` with ``k`` = position + 1 (the shop number), labelled with the element's
``key``. ``{i}`` (position), ``{k}`` (shop number) and ``{s}`` (the name suffix: empty for the
entry's own field, ``_<k>`` for an opened one) in any string of the entry are replaced before the
entry is read, so a suggestion or a list argument follows its own shop
(``${shops.rows_derived.0.list.{i}.sug}``, ``${district{s}}``). Opened fields are never
``required``. A card without ``repeat`` is untouched: no list is read, no byte changes.
Every opened field carries ``group`` = ``"Shop <key>"`` for the card to title its shop; the own
field carries the group of element 0 only when at least one field is opened (#3034, AD-44), so
a one-shop card is unchanged.

``into`` names an optional ``object`` input. When the approver's amendments are applied to the
run, :func:`fold_repeats` adds ``{into: {"<k>": {"<name>": value}}}`` beside the flat names so a
``for_each`` reads ``${shop_edits.2.district?}`` (a name with brackets is not a readable ref).
"""
from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

REPEAT_KEY = "repeat"
DEFAULT_START = 1
DEFAULT_MAX = 50
MAX_ITEMS = 200  # the ceiling of ``for_each`` (step_for_each.MAX_ITEMS_CEILING)
#: the most amendments one decision may carry on a card that repeats a field per list element
MAX_AMENDMENTS_PER_ITEM = 40
_REF = re.compile(r"^\$\{([^}]+)\}$")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def repeat_of(entry: Any) -> dict[str, Any] | None:
    """The normalised ``repeat`` of an entry, ``None`` when it declares none or it is
    malformed (:func:`repeat_problems` names why; a malformed one opens nothing)."""
    raw = entry.get(REPEAT_KEY) if isinstance(entry, Mapping) else None
    if not isinstance(raw, Mapping):
        return None
    over = raw.get("over")
    start = raw.get("start", DEFAULT_START)
    limit = raw.get("max", DEFAULT_MAX)
    into = raw.get("into")
    if not (isinstance(over, str) and _REF.match(over.strip())):
        return None
    if not (isinstance(start, int) and not isinstance(start, bool) and start >= 1):
        return None
    if not (isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= MAX_ITEMS):
        return None
    if into is not None and not (isinstance(into, str) and _NAME.match(into)):
        return None
    key = raw.get("key")
    return {"over": over.strip(), "key": key if isinstance(key, str) and key else None,
            "start": start, "max": limit, "into": into}


def has_repeat(entries: Iterable[Any]) -> bool:
    return any(repeat_of(e) is not None for e in entries)


def field_name(name: str, k: int) -> str:
    return f"{name}_{k}"


def _entries(step: Mapping[str, Any] | None) -> list[Any]:
    return list((step or {}).get("editable_inputs") or ())


def _named(entry: Any) -> tuple[str, dict[str, Any]] | None:
    item = {"name": entry} if isinstance(entry, str) else entry
    if isinstance(item, Mapping) and isinstance(item.get("name"), str) and item["name"].strip():
        return item["name"].strip(), dict(item)
    return None


def _step(definition: Mapping[str, Any] | None, step_id: str) -> Mapping[str, Any] | None:
    for step in (definition or {}).get("steps") or ():
        if isinstance(step, Mapping) and step.get("id") == step_id:
            return step
    return None


def step_has_repeat(definition: Mapping[str, Any] | None, step_id: str) -> bool:
    named = (_named(e) for e in _entries(_step(definition, step_id)))
    return has_repeat(n[1] for n in named if n)


def _substitute(entry: dict[str, Any], i: int, k: int, suffix: str) -> dict[str, Any]:
    """``entry`` with ``{i}`` / ``{k}`` / ``{s}`` replaced in every string (names and refs alike)."""
    text = (json.dumps(entry, ensure_ascii=False).replace("{i}", str(i)).replace("{k}", str(k))
            .replace("{s}", suffix))
    return json.loads(text)


def _items(cfg: Mapping[str, Any], board: Mapping[str, Any]) -> list[Any]:
    """The list ``over`` points at on the blackboard; ``[]`` when it is missing or not a list."""
    from .refs import walk_path
    ref = _REF.match(cfg["over"]).group(1).strip()  # type: ignore[union-attr]
    items = walk_path(dict(board), ref.split("."))
    return list(items) if isinstance(items, (list, tuple)) else []


def _elements(cfg: Mapping[str, Any], board: Mapping[str, Any]) -> list[tuple[int, Any]]:
    """``[(position, element)]`` the card opens fields for: from ``start``, at most ``max``."""
    items = _items(cfg, board)
    start = cfg["start"]
    return [(i, items[i]) for i in range(start, min(len(items), start + cfg["max"]))]


def _label_of(element: Any, cfg: Mapping[str, Any], k: int) -> str:
    key = cfg.get("key")
    if isinstance(element, Mapping) and key and str(element.get(key) or "").strip():
        return str(element[key]).strip()
    if isinstance(element, (str, int)) and not isinstance(element, bool) and str(element).strip():
        return str(element).strip()
    return str(k)


def _own(raw: Any) -> Any:
    """An entry that repeats, as the first shop reads it: ``{i}`` = 0, ``{k}`` = 1, ``{s}`` empty."""
    named = _named(raw)
    if named is None or repeat_of(named[1]) is None:
        return raw
    return _substitute(named[1], 0, 1, "")


def expand_definition(definition: Mapping[str, Any], step_id: str,
                      board: Mapping[str, Any]) -> dict[str, Any]:
    """``definition`` with the approval step ``step_id`` listing the opened fields too (and the
    inputs they take their contract from), so every function that reads the declared entries
    (``editable_fields``, ``amendment_problems``, the option pickers) sees them. A step without
    ``repeat`` returns ``definition`` itself."""
    step = _step(definition, step_id)
    if step is None or not step_has_repeat(definition, step_id):
        return definition  # type: ignore[return-value]
    specs = {str(i.get("name")): i for i in definition.get("inputs") or ()
             if isinstance(i, Mapping) and i.get("name")}
    original = _entries(step)
    base = [_own(raw) for raw in original]
    opened: dict[int, list[dict[str, Any]]] = {}
    new_inputs: list[dict[str, Any]] = []
    for pos, raw in enumerate(original):
        named = _named(raw)
        cfg = repeat_of(named[1]) if named else None
        if named is None or cfg is None or named[0] not in specs:
            continue
        name, entry = named
        elements = _elements(cfg, board)
        if elements:  # #3034 (AD-44): shop 1 is titled too, only when the card has another shop
            first = _items(cfg, board)[0]  # non-empty: an element was opened from start >= 1
            base[pos] = {**base[pos], "group": f"Shop {_label_of(first, cfg, 1)}"}
        for i, element in elements:
            k = i + 1
            shop = _label_of(element, cfg, k)
            item = _substitute({a: b for a, b in entry.items() if a not in (REPEAT_KEY, "required")},
                               i, k, f"_{k}")
            item["name"] = field_name(name, k)
            item["group"] = f"Shop {shop}"
            spec = copy.deepcopy(specs[name])
            spec["name"] = item["name"]
            spec["required"] = False
            spec["label"] = f"{spec.get('label') or name} \u2014 shop {shop}"
            opened.setdefault(k, []).append(item)
            new_inputs.append(spec)
    entries = list(base) + [e for k in sorted(opened) for e in opened[k]]
    steps = [dict(s, editable_inputs=entries) if s is step else s for s in definition.get("steps") or ()]
    return {**definition, "inputs": list(definition.get("inputs") or ()) + new_inputs, "steps": steps}


def fold_repeats(amended: Mapping[str, Any], step: Mapping[str, Any] | None) -> dict[str, Any]:
    """``{into: {"<k>": {"<name>": value}}}`` of the opened fields among ``amended``; ``{}`` when
    the step declares no ``repeat`` with an ``into``. Shop 1's own field is not folded."""
    out: dict[str, Any] = {}
    for raw in _entries(step):
        named = _named(raw)
        cfg = repeat_of(named[1]) if named else None
        if named is None or cfg is None or not cfg["into"]:
            continue
        name = named[0]
        pattern = re.compile(rf"^{re.escape(name)}_(\d+)$")
        for key, value in amended.items():
            found = pattern.match(str(key))
            if found:
                out.setdefault(cfg["into"], {}).setdefault(found.group(1), {})[name] = value
    return out


def amendment_cap(definition: Mapping[str, Any] | None, step_id: str, plain_cap: int) -> int:
    """How many amendments one decision may carry: ``plain_cap`` for a card without ``repeat``
    (unchanged), more for one that opens a field per list element."""
    return max(plain_cap, MAX_ITEMS * MAX_AMENDMENTS_PER_ITEM) if step_has_repeat(
        definition, step_id) else plain_cap


def repeat_problems(definition: Mapping[str, Any] | None) -> list[str]:
    """Why a ``repeat`` declaration is wrong (for ``pack_lint``): not one ``${ref}``, ``start`` below 1,
    ``max`` outside 1 to 200, a bad ``into``, a ``required`` flag in ``repeat``, a ``suggested``
    that does not read its own element (no ``{i}`` / ``{k}`` / ``{s}``), or a declared input
    already named like an opened field."""
    out: list[str] = []
    declared = {str(i.get("name")) for i in (definition or {}).get("inputs") or ()
                if isinstance(i, Mapping) and i.get("name")}
    for step in (definition or {}).get("steps") or ():
        if not isinstance(step, Mapping) or step.get("type") != "approval":
            continue
        for raw in _entries(step):
            named = _named(raw)
            if named is None or REPEAT_KEY not in named[1]:
                continue
            name, entry = named
            where = f"{step.get('id')}.{name}"
            if repeat_of(entry) is None:
                out.append(f"{where}: repeat needs over (one ${{ref}}), start >= 1, 1 <= max <= "
                           f"{MAX_ITEMS}, into (an identifier, optional)")
            if isinstance(entry.get(REPEAT_KEY), Mapping) and entry[REPEAT_KEY].get("required"):
                out.append(f"{where}: the fields repeat opens are never required")
            # #2648 (TADS-68012): a suggestion that names no position is the FIRST element's for every
            # opened field; the card prefills it and an approval sends it as that shop's value
            sug = entry.get("suggested")
            if isinstance(sug, str) and not any(p in sug for p in ("{i}", "{k}", "{s}")):
                out.append(f"{where}: the suggestion {sug!r} is the same for every element — read it "
                           "per element with {i} / {k} / {s}")
            clash = sorted(n for n in declared if re.fullmatch(rf"{re.escape(name)}_\d+", n))
            if clash:
                out.append(f"{where}: the declared input {clash[0]!r} has the name of an opened field")
    return out


__all__ = ["MAX_AMENDMENTS_PER_ITEM", "REPEAT_KEY", "amendment_cap", "expand_definition",
           "field_name", "fold_repeats", "has_repeat", "repeat_of", "repeat_problems",
           "step_has_repeat"]
