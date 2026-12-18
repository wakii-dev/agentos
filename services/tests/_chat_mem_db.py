"""An in-memory stand-in for the tables the chat writes and reads (``kb_message``,
``kb_conversation``, ``workflows``), for :mod:`services.tests.test_chat_chain_golden`.

It reads the STRUCTURE of a statement (verb, table, columns, ``WHERE`` predicates, ``ORDER BY``),
so re-wording a query keeps the test meaningful; a statement it cannot read raises
:class:`UnknownStatement` (never a silent empty answer). The ``pg`` variant of the same test runs
the real SQL on PostgreSQL and is what proves this double reads it right.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

#: Columns PostgreSQL returns already decoded (JSONB).
_JSON_COLUMNS = frozenset({"citations", "next_step", "clarify_options", "turn_state",
                           "definition_json"})
_LOCK = "pg_advisory_xact_lock"
_SELECT = re.compile(
    r"^SELECT (?P<cols>.+?) FROM (?P<table>\w+)(?: (?!WHERE|LEFT|ORDER|LIMIT)(?P<alias>\w+))?"
    r"(?: LEFT JOIN .+?)?(?: WHERE (?P<where>.+?))?(?: ORDER BY (?P<order>.+?))?"
    r"(?: LIMIT (?P<limit>%s|\d+))?$", re.I)
_INSERT = re.compile(r"^INSERT INTO (?P<table>\w+) \((?P<cols>[^)]*)\) VALUES \((?P<values>.*)\)$",
                     re.I)
_UPDATE = re.compile(r"^UPDATE (?P<table>\w+) SET (?P<sets>.+?) WHERE (?P<where>.+)$", re.I)
_PREDICATE = re.compile(
    r"^(?:\w+\.)?(?P<col>\w+)(?: ->> '(?P<key>\w+)')? = "
    r"(?P<value>%s|ANY\(%s\)|'(?P<lit>[^']*)')$", re.I)
_TITLE_IF_EMPTY = re.compile(r"^CASE WHEN title = '' THEN %s ELSE title END$", re.I)


class UnknownStatement(AssertionError):
    """The double does not understand this SQL; teach it, never guess."""


class MemDb:
    """The tables; :meth:`connect` gives a connection over them."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "kb_conversation": [], "kb_message": [], "workflows": []}
        self._clock = 0

    def tick(self) -> int:
        self._clock += 1
        return self._clock

    def connect(self) -> "_Conn":
        return _Conn(self)

    def insert(self, table: str, row: dict[str, Any]) -> None:
        for key in _JSON_COLUMNS & row.keys():
            if isinstance(row[key], str):
                row[key] = json.loads(row[key])
        row.setdefault("created_at", self.tick())
        if table == "kb_conversation":
            row.setdefault("updated_at", row["created_at"])
            row.setdefault("status", "active")
        self.tables[table].append(row)


class _Conn:
    def __init__(self, db: MemDb) -> None:
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self) -> None:
        return None

    def cursor(self) -> "_Cursor":
        return _Cursor(self.db)


class _Cursor:
    def __init__(self, db: MemDb) -> None:
        self.db, self.rows = db, []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)

    def execute(self, sql: str, params: Any = ()) -> None:
        text = " ".join(str(sql).split()).rstrip(";")
        args = iter(params or ())
        self.rows, self.rowcount = [], 0
        if _LOCK in text:
            return
        if text.upper().startswith("SELECT "):
            self._select(text, args)
        elif text.upper().startswith("INSERT "):
            self._insert(text, args)
        elif text.upper().startswith("UPDATE "):
            self._update(text, args)
        else:
            raise UnknownStatement(text)

    def _table(self, name: str, text: str) -> list[dict[str, Any]]:
        if name not in self.db.tables:
            raise UnknownStatement(f"unknown table {name}: {text}")
        return self.db.tables[name]

    def _where(self, clause: str | None, args: Any, text: str) -> list[Callable[[dict], bool]]:
        tests = []
        for part in re.split(r" AND ", clause or "", flags=re.I):
            if not part:
                continue
            found = _PREDICATE.match(part.strip())
            if not found:
                raise UnknownStatement(f"predicate {part!r}: {text}")
            col, key, value = found["col"], found["key"], found["value"]
            wanted = found["lit"] if value.startswith("'") else next(args)
            many = value.upper().startswith("ANY")

            def test(row, col=col, key=key, wanted=wanted, many=many):
                have = row.get(col)
                if key:
                    have = (have or {}).get(key)
                return have in wanted if many else have == wanted
            tests.append(test)
        return tests

    def _select(self, text: str, args: Any) -> None:
        found = _SELECT.match(text)
        if not found:
            raise UnknownStatement(text)
        table = self._table(found["table"], text)
        tests = self._where(found["where"], args, text)
        order = []
        for term in (found["order"] or "").split(","):
            term = term.strip()
            if not term:
                continue
            first = re.match(r"^\((?:\w+\.)?(\w+) = %s\)( DESC)?$", term, re.I)
            plain = re.match(r"^(?:\w+\.)?(\w+)( ASC| DESC)?$", term, re.I)
            if first:
                col, wanted = first[1], next(args)
                order.append((lambda r, c=col, w=wanted: r.get(c) == w, bool(first[2])))
            elif plain:
                order.append((lambda r, c=plain[1]: r.get(c),
                              (plain[2] or "").strip().upper() == "DESC"))
            else:
                raise UnknownStatement(f"order {term!r}: {text}")
        rows = [r for r in table if all(test(r) for test in tests)]
        for key, descending in reversed(order):
            rows.sort(key=key, reverse=descending)
        if found["limit"]:
            rows = rows[:next(args) if found["limit"] == "%s" else int(found["limit"])]
        self.rows = [dict(r) for r in rows]

    def _insert(self, text: str, args: Any) -> None:
        found = _INSERT.match(text)
        if not found:
            raise UnknownStatement(text)
        self._table(found["table"], text)
        row = {}
        for col, value in zip(found["cols"].split(","), found["values"].split(",")):
            col, value = col.strip(), value.strip()
            if value.startswith("%s"):
                row[col] = next(args)
            elif value.upper() in ("NOW()", "CLOCK_TIMESTAMP()"):
                row[col] = self.db.tick()
            else:
                raise UnknownStatement(f"value {value!r}: {text}")
        self.db.insert(found["table"], row)
        self.rowcount = 1

    def _update(self, text: str, args: Any) -> None:
        found = _UPDATE.match(text)
        if not found:
            raise UnknownStatement(text)
        table = self._table(found["table"], text)
        sets: list[tuple[str, Callable[[dict], Any]]] = []
        for part in re.split(r", (?=\w+ = )", found["sets"]):
            col, _eq, expr = part.partition(" = ")
            if expr == "%s":
                value = next(args)
                if col in _JSON_COLUMNS and isinstance(value, str):
                    value = json.loads(value)
                sets.append((col, lambda row, v=value: v))
            elif expr.upper() in ("NOW()", "CLOCK_TIMESTAMP()"):
                stamp = self.db.tick()
                sets.append((col, lambda row, v=stamp: v))
            elif _TITLE_IF_EMPTY.match(expr):
                value = next(args)
                sets.append((col, lambda row, v=value: v if row["title"] == "" else row["title"]))
            else:
                raise UnknownStatement(f"set {part!r}: {text}")
        tests = self._where(found["where"], args, text)
        for row in table:
            if all(test(row) for test in tests):
                for col, value in sets:
                    row[col] = value(row)
                self.rowcount += 1
