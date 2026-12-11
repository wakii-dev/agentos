"""Edit the DISPLAY TEXT of a workflow definition, and nothing else (spec
``workflow-text-edit`` R-1, R-3, R-4).

Harness component: **Validation**. Pure — no DB, no I/O beyond reading the allowlist
file once. The route (``services/api/_workflows_text_edit.py``) owns permissions,
locking and the publish; this module owns "which strings may change, and is the new
string safe".

The allowlist is DATA: ``workflow_text_fields.json`` next to this file. ``collections``
maps a top-level list of the definition to the key that names an item
(``steps`` → ``id``, ``inputs`` → ``name``); ``fields`` lists patterns
``<collection>.*.<key>[.<key>…]`` where ``*`` stands for that item name. Adding an
editable field is one line there.

Paths
-----
A path is the pattern with ``*`` replaced by the item name, e.g.
``steps.<step_id>.payload.summary`` or ``inputs.<name>.label``. Paths are never
parsed by splitting on dots: the definition is walked with the allowlist and every
string field found gets its path, and an edit is valid only when its path is one of
those. So an item name that contains a dot is addressable like any other.

Two locations can produce the same path (two steps with the same ``id``; or a step
named ``a.payload`` with a ``title`` next to a step ``a`` with ``payload.title``).
Such a path is AMBIGUOUS: :func:`list_texts` leaves it out and :func:`apply_edits`
refuses it — an edit must never land on a location the caller did not mean.

Items with no usable name (missing, empty or not a string) cannot be addressed and are
skipped by :func:`list_texts`.

Placeholders
------------
``${...}`` and ``{{...}}`` are filled in at run time. The multiset of placeholder
occurrences (exact text) must be the same before and after an edit: they may move
inside the sentence, they may not appear, disappear or change.
"""
from __future__ import annotations

import copy
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

#: Longest text accepted for one field, in characters.
MAX_TEXT_LENGTH = 2000
#: Most edits accepted in one call.
MAX_EDITS = 100

_FIELDS_FILE = Path(__file__).with_name("workflow_text_fields.json")
_PLACEHOLDER = re.compile(r"\{\{.*?\}\}|\$\{[^}]*\}", re.DOTALL)
_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# NUL and lone surrogates fail the JSONB insert (checked on PG 17: "unsupported Unicode
# escape sequence" / "invalid input syntax for type json"), so they are refused here
# instead of a 500. The other control characters (tab and line breaks excepted) DO
# store, but have no place in a display text and are refused with them.
_UNSTORABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")

# Problem codes (stable, machine-read).
PATH_NOT_ALLOWED = "path_not_allowed"
UNKNOWN_ITEM = "unknown_item"
FIELD_MISSING = "field_missing"
AMBIGUOUS_PATH = "ambiguous_path"
DUPLICATE_PATH = "duplicate_path"
INVALID_EDIT = "invalid_edit"
EMPTY_TEXT = "empty_text"
TEXT_TOO_LONG = "text_too_long"
INVALID_CHARACTERS = "invalid_characters"
PLACEHOLDERS_CHANGED = "placeholders_changed"
TOO_MANY_EDITS = "too_many_edits"
NO_EDITS = "no_edits"


class TextEditError(ValueError):
    """The edits were refused. ``problems`` lists EVERY problem found, each
    ``{"path", "code", "message"}`` (``placeholders_changed`` adds ``missing`` and
    ``extra``). Nothing was changed."""

    def __init__(self, problems: list[dict]):
        self.problems = list(problems)
        super().__init__("; ".join(f"{p['path'] or '-'}: {p['message']}" for p in self.problems))


class _Field:
    """One allowlist pattern: ``collection.*.key[.key…]``."""

    __slots__ = ("collection", "name_key", "keys", "pattern")

    def __init__(self, pattern: str, collections: dict[str, str]):
        parts = pattern.split(".")
        if len(parts) < 3 or parts[1] != "*" or parts[0] not in collections \
                or not all(_KEY.match(k) for k in parts[2:]):
            raise ValueError(f"workflow_text_fields.json: bad field pattern {pattern!r}")
        self.pattern = pattern
        self.collection = parts[0]
        self.name_key = collections[parts[0]]
        self.keys = tuple(parts[2:])

    def path(self, name: str) -> str:
        return ".".join((self.collection, name, *self.keys))

    def name_in(self, path: str) -> str | None:
        """The item name ``path`` would address under this pattern, else ``None``."""
        head, tail = self.collection + ".", "." + ".".join(self.keys)
        if path.startswith(head) and path.endswith(tail) and len(path) > len(head) + len(tail):
            return path[len(head):len(path) - len(tail)]
        return None


@lru_cache(maxsize=1)
def allowed_fields() -> tuple[_Field, ...]:
    """The allowlist, read once. A malformed file raises (fail loud, never "allow all"
    or "allow none" by accident)."""
    data = json.loads(_FIELDS_FILE.read_text(encoding="utf-8"))
    collections = data.get("collections")
    fields = data.get("fields")
    if not isinstance(collections, dict) or not collections \
            or not all(isinstance(k, str) and isinstance(v, str) and _KEY.match(k)
                       and _KEY.match(v) for k, v in collections.items()):
        raise ValueError("workflow_text_fields.json: 'collections' must map list → name key")
    if not isinstance(fields, list) or not fields \
            or not all(isinstance(f, str) for f in fields) or len(set(fields)) != len(fields):
        raise ValueError("workflow_text_fields.json: 'fields' must be a list of unique patterns")
    return tuple(_Field(f, collections) for f in fields)


def allowed_patterns() -> list[str]:
    """The allowlist patterns as written in the data file."""
    return [f.pattern for f in allowed_fields()]


def placeholders(text: str) -> list[str]:
    """Every ``${...}`` / ``{{...}}`` occurrence in ``text``, in order."""
    return _PLACEHOLDER.findall(text)


def _items(definition: Any, collection: str) -> list:
    items = definition.get(collection) if isinstance(definition, dict) else None
    return items if isinstance(items, list) else []


def _item_name(item: Any, name_key: str) -> str | None:
    name = item.get(name_key) if isinstance(item, dict) else None
    return name if isinstance(name, str) and name else None


def _locate(definition: Any) -> tuple[dict[str, tuple[str, int, tuple[str, ...]]], set[str]]:
    """``({path: (collection, index, keys)}, ambiguous paths)`` for every allowlisted
    field that exists and is a string, in definition order (collections in allowlist
    order, then items, then fields)."""
    found: dict[str, tuple[str, int, tuple[str, ...]]] = {}
    ambiguous: set[str] = set()
    fields = allowed_fields()
    for collection in dict.fromkeys(f.collection for f in fields):
        for index, item in enumerate(_items(definition, collection)):
            for field in (f for f in fields if f.collection == collection):
                name = _item_name(item, field.name_key)
                if name is None:
                    continue
                node: Any = item
                for key in field.keys:
                    node = node.get(key) if isinstance(node, dict) else None
                if not isinstance(node, str):
                    continue
                path = field.path(name)
                if path in found or path in ambiguous:
                    found.pop(path, None)
                    ambiguous.add(path)
                else:
                    found[path] = (collection, index, field.keys)
    return found, ambiguous


def _read(definition: Any, where: tuple[str, int, tuple[str, ...]]) -> str:
    collection, index, keys = where
    node = definition[collection][index]
    for key in keys:
        node = node[key]
    return node


def list_texts(definition: Any) -> list[dict]:
    """``[{"path", "text"}]`` for every editable text of ``definition``.

    Only fields that EXIST and are strings (an edit never creates a field). Items with
    no usable name and ambiguous paths are left out — see the module docstring.
    """
    found, _ambiguous = _locate(definition)
    return [{"path": path, "text": _read(definition, where)} for path, where in found.items()]


def _unknown_path_problem(definition: Any, path: str, ambiguous: set[str]) -> dict:
    if path in ambiguous:
        return _problem(path, AMBIGUOUS_PATH,
                        "đường dẫn này trỏ tới nhiều hơn một chỗ trong định nghĩa")
    candidates = [(f, name) for f in allowed_fields()
                  if (name := f.name_in(path)) is not None]
    if not candidates:
        return _problem(path, PATH_NOT_ALLOWED,
                        "không phải trường câu chữ sửa được (cho phép: "
                        + ", ".join(allowed_patterns()) + ")")
    for field, name in candidates:
        if any(_item_name(item, field.name_key) == name
               for item in _items(definition, field.collection)):
            return _problem(path, FIELD_MISSING,
                            "trường này chưa có hoặc không phải câu chữ trong định nghĩa hiện tại")
    # A name with a dot that matches nothing is far more likely a deeper, non-allowed
    # field (``steps.s1.params.title``) than a missing item called ``s1.params``.
    plain = [(f, n) for f, n in candidates if "." not in n]
    if not plain:
        return _problem(path, PATH_NOT_ALLOWED,
                        "không phải trường câu chữ sửa được (cho phép: "
                        + ", ".join(allowed_patterns()) + ")")
    field, name = plain[0]
    return _problem(path, UNKNOWN_ITEM,
                    f"không có mục {name!r} trong '{field.collection}'")


def _problem(path: str, code: str, message: str, **extra: Any) -> dict:
    return {"path": path, "code": code, "message": message, **extra}


def _text_problem(path: str, before: str, text: str) -> dict | None:
    if not text.strip():
        return _problem(path, EMPTY_TEXT, "câu chữ rỗng")
    if len(text) > MAX_TEXT_LENGTH:
        return _problem(path, TEXT_TOO_LONG,
                        f"câu chữ dài {len(text)} ký tự (giới hạn {MAX_TEXT_LENGTH})")
    if _UNSTORABLE.search(text):
        return _problem(path, INVALID_CHARACTERS,
                        "câu chữ chứa ký tự điều khiển, không dùng được trong câu hiển thị")
    was, now = Counter(placeholders(before)), Counter(placeholders(text))
    if was != now:
        missing = sorted((was - now).elements())
        extra = sorted((now - was).elements())
        parts = ([f"thiếu {', '.join(missing)}"] if missing else []) \
            + ([f"thừa {', '.join(extra)}"] if extra else [])
        return _problem(path, PLACEHOLDERS_CHANGED,
                        "chỗ điền giá trị phải giữ nguyên: " + "; ".join(parts),
                        missing=missing, extra=extra)
    return None


def apply_edits(definition: Any, edits: Any) -> tuple[dict, list[dict]]:
    """Apply ``edits`` (``[{"path", "text"}]``) to a COPY of ``definition``.

    Returns ``(new_definition, changes)`` where ``changes`` is
    ``[{"path", "before", "after"}]`` for the edits whose text actually differs, in
    request order; an edit equal to the current text is valid and changes nothing, so
    ``changes == []`` means "nothing to publish". The input is never mutated, and the
    new definition differs from it only at the changed paths.

    Raises :class:`TextEditError` carrying every problem when ANY edit is refused —
    then nothing is applied.
    """
    if not isinstance(definition, dict):
        raise TextEditError([_problem("", FIELD_MISSING, "định nghĩa không có câu chữ sửa được")])
    if not isinstance(edits, (list, tuple)) or not edits:
        raise TextEditError([_problem("", NO_EDITS, "không có câu sửa nào")])
    if len(edits) > MAX_EDITS:
        raise TextEditError([_problem(
            "", TOO_MANY_EDITS, f"{len(edits)} câu sửa trong một lần gọi (giới hạn {MAX_EDITS})")])
    found, ambiguous = _locate(definition)
    problems: list[dict] = []
    accepted: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for index, edit in enumerate(edits):
        path = edit.get("path") if isinstance(edit, dict) else None
        text = edit.get("text") if isinstance(edit, dict) else None
        if not isinstance(path, str) or not path or not isinstance(text, str):
            problems.append(_problem(path if isinstance(path, str) else "", INVALID_EDIT,
                                     f"câu sửa thứ {index + 1} cần 'path' và 'text' là chuỗi"))
            continue
        if path in seen:
            problems.append(_problem(path, DUPLICATE_PATH,
                                     "đường dẫn này xuất hiện nhiều hơn một lần trong yêu cầu"))
            continue
        seen.add(path)
        where = found.get(path)
        if where is None:
            problems.append(_unknown_path_problem(definition, path, ambiguous))
            continue
        before = _read(definition, where)
        problem = _text_problem(path, before, text)
        if problem:
            problems.append(problem)
        else:
            accepted.append((path, before, text))
    if problems:
        raise TextEditError(problems)
    updated = copy.deepcopy(definition)
    changes: list[dict] = []
    for path, before, text in accepted:
        if text == before:
            continue
        collection, index, keys = found[path]
        node = updated[collection][index]
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] = text
        changes.append({"path": path, "before": before, "after": text})
    return updated, changes


__all__ = [
    "AMBIGUOUS_PATH", "DUPLICATE_PATH", "EMPTY_TEXT", "FIELD_MISSING",
    "INVALID_CHARACTERS", "INVALID_EDIT",
    "MAX_EDITS", "MAX_TEXT_LENGTH", "NO_EDITS", "PATH_NOT_ALLOWED", "PLACEHOLDERS_CHANGED",
    "TEXT_TOO_LONG", "TOO_MANY_EDITS", "TextEditError", "UNKNOWN_ITEM", "allowed_patterns",
    "apply_edits", "list_texts", "placeholders",
]
