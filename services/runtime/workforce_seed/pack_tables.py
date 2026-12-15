"""Pack tables — small, named, versioned reference tables a worker pack ships as DATA.

Factory S1c-data. Harness: **Context** (masterdata such as "PL → assignee role",
"use case → workflow id" grounds a deterministic lookup instead of a model guess) and
**Security** (a table holds role / group names, never a person: every text cell goes
through the redactor's person recognisers and the install refuses a hit).

Pack shape (``tables[]`` of a v2 worker pack, contract ``WorkerPackTable``)::

    {"name": "pl_label_by_decision", "version": "1.0.0", "description": "…",
     "columns": [{"name": "decision", "type": "string"}, …],
     "edit_roles": ["ams.lead"],  # optional tenant roles allowed to edit
     "rows": [{"decision": "…", …}, …]}

* :func:`table_problems` — offline checks (lint + loader, one rule);
* :func:`install_tables` — writes ``pack_tables`` rows for ONE tenant instance inside
  the pack transaction (idempotent by hash; a changed table needs a new version; a
  name belongs to one pack per tenant). ``on_older='skip'`` (the boot pack sync, spec
  pack-sync-skip-older R-2): a table that is not newer than the database is reported
  and left alone instead of refused;
* :func:`read_table` — the installed rows BY NAME (latest active version of the
  pack that owns it) — what ``${table.<name>}`` binds at install
  (``skill_library.resolve_step``).

No use case is known here (rules §3.2): names and values are the pack author's data.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

#: Name of a table — also the ``${table.<name>}`` segment.
TABLE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
#: Root of a binding that names a pack table (resolved at install, never at run).
TABLE_REF_ROOT = "table"
COLUMN_TYPES = ("string", "number", "integer", "boolean", "array", "account_list")
#: An ``array`` cell (S1e TD-1977) is a list of short texts (e.g. Jira labels) — the shape a
#: list-typed workflow input expects, never a nested table.
MAX_ARRAY_ITEMS = 20
#: An ``account_list`` cell (spec ams-w7-mail-send R-4, ADR adr-pack-table-account-list) is a
#: list (≤ MAX_ARRAY_ITEMS, may be empty) of company ACCOUNT names used as mail To/CC — never
#: an address: the workflow joins ``<account>@<company domain>`` later. Each item must match
#: ACCOUNT_NAME_RE; these cells are the ONLY ones exempt from :func:`person_like`.
ACCOUNT_NAME_RE = re.compile(r"^[a-z0-9._-]{1,64}$")
#: "Small" is part of the contract: a reference table, not a dataset.
MAX_ROWS = 500
MAX_COLUMNS = 30
MAX_CELL_CHARS = 500
MAX_EDIT_ROLES = 8
MAX_EDIT_ROLE_CHARS = 64

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_EDIT_ROLE_RE = re.compile(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+")
# Contact data a reference table must never carry (same shapes as scripts/secret-scan.sh
# Phụ lục A: personal mail, VN mobile, 12-digit citizen id).
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)[35789]\d{8}(?!\d)")
_CITIZEN_ID_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")


#: ``on_older`` of an install (spec pack-sync-skip-older): a pack item whose version is not
#: newer than the database's is refused (manual install, the default) or skipped (pack sync).
ON_OLDER_REFUSE, ON_OLDER_SKIP = "refuse", "skip"
ON_OLDER = (ON_OLDER_REFUSE, ON_OLDER_SKIP)


class PackTableError(ValueError):
    """A table that must not be installed or bound."""


def skipped_item(kind: str, item_id: str, pack_version: str, db_version: str) -> dict:
    """One pack item an ``on_older='skip'`` install left as the database has it."""
    return {"kind": kind, "id": item_id, "pack_version": pack_version,
            "db_version": db_version}


#: ``merge_notes`` kinds: a cell both sides changed (pack won) / no stored pack rows (A = B).
NOTE_OVERWRITTEN, NOTE_NO_BASE = "overwritten", "no_base"

def merge_note(kind: str, table: str, key: str = "", column: str = "") -> dict:
    """One thing a three-way table merge reports (spec pack-sync-skip-older R-9, R-10)."""
    return {"kind": kind, "table": table, "key": key, "column": column}

def pack_tables(pack: dict) -> list[dict]:
    tables = pack.get("tables")
    return tables if isinstance(tables, list) else []


def person_like(text: str) -> list[str]:
    """Spans of ``text`` that look like a person or their contact data (the redactor's
    own recognisers: a Title-Case full name starting with a Vietnamese surname, minus
    its place/religion/brand allowlist), or an e-mail / phone / citizen id."""
    from ..ai.redactor import _RE_VN_NAME, _is_place_or_religion, _starts_with_vn_surname

    hits = [m.group(0) for m in _RE_VN_NAME.finditer(text)
            if _starts_with_vn_surname(m.group(0)) and not _is_place_or_religion(m.group(0))]
    for rx in (_EMAIL_RE, _PHONE_RE, _CITIZEN_ID_RE):
        hits += rx.findall(text)
    return hits


def _type_ok(kind: str, value: Any) -> bool:
    if value is None:
        return True
    if kind == "boolean":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == "integer":
        return isinstance(value, int)
    if kind == "number":
        return isinstance(value, (int, float))
    if kind == "account_list":
        return (isinstance(value, list) and len(value) <= MAX_ARRAY_ITEMS
                and all(isinstance(v, str) and ACCOUNT_NAME_RE.match(v) for v in value))
    if kind == "array":
        return (isinstance(value, list) and len(value) <= MAX_ARRAY_ITEMS
                and all(isinstance(v, str) for v in value))
    return isinstance(value, str)


def _one_table(table: Any, i: int) -> list[str]:
    if not isinstance(table, dict):
        return [f"tables[{i}] must be an object"]
    name = str(table.get("name") or "")
    where = f"table {name or f'#{i}'}"
    out = []
    if not TABLE_NAME_RE.match(name):
        out.append(f"{where}: name must match {TABLE_NAME_RE.pattern}")
    if not _SEMVER_RE.match(str(table.get("version") or "")):
        out.append(f"{where}: version must be major.minor.patch")
    edit_roles = table.get("edit_roles", [])
    if (
        not isinstance(edit_roles, list)
        or len(edit_roles) > MAX_EDIT_ROLES
        or any(not isinstance(role, str) or len(role) > MAX_EDIT_ROLE_CHARS
               or not _EDIT_ROLE_RE.fullmatch(role) for role in edit_roles)
    ):
        out.append(f"{where}: edit_roles must be an array of up to {MAX_EDIT_ROLES} role names")
    columns = table.get("columns")
    if not isinstance(columns, list) or not columns or len(columns) > MAX_COLUMNS:
        return out + [f"{where}: columns must be a non-empty array (≤ {MAX_COLUMNS})"]
    kinds: dict[str, str] = {}
    for col in columns:
        cname = str((col or {}).get("name") or "") if isinstance(col, dict) else ""
        kind = (col or {}).get("type") if isinstance(col, dict) else None
        if not TABLE_NAME_RE.match(cname) or kind not in COLUMN_TYPES or cname in kinds:
            out.append(f"{where}: column {col!r} needs a unique name and a type in "
                       f"{COLUMN_TYPES}")
            continue
        kinds[cname] = str(kind)
    out += _row_key_problems(table.get("row_key"), kinds, where)
    rows = table.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_ROWS:
        return out + [f"{where}: rows must be a non-empty array (≤ {MAX_ROWS})"]
    for r, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != set(kinds):
            out.append(f"{where}: row {r} must have exactly the columns {sorted(kinds)}")
            continue
        for cname, value in row.items():
            if not _type_ok(kinds[cname], value):
                want = {"array": "list of ≤ %d texts" % MAX_ARRAY_ITEMS,
                        "account_list": "list of ≤ %d account names (%s)"
                        % (MAX_ARRAY_ITEMS, ACCOUNT_NAME_RE.pattern)}.get(kinds[cname],
                                                                          kinds[cname])
                out.append(f"{where}: row {r}.{cname} = {value!r} is not a {want}")
            elif isinstance(value, (str, list)):
                text = value if isinstance(value, str) else "\n".join(value)
                if len(text) > MAX_CELL_CHARS:
                    out.append(f"{where}: row {r}.{cname} is longer than {MAX_CELL_CHARS}")
                if kinds[cname] == "account_list":
                    continue  # account names are allowed identifiers; the regex already held
                hits = [h for v in ([value] if isinstance(value, str) else value)
                        for h in person_like(v)]
                if hits:
                    out.append(f"{where}: row {r}.{cname} looks like a person or contact "
                               f"({len(hits)} span(s)) — a table holds roles / groups only")
    return out


def _row_key_problems(row_key: Any, kinds: dict[str, str], where: str) -> list[str]:
    """``row_key`` (optional, AD-8): unique names of existing scalar columns."""
    if row_key is None:
        return []
    from .pack_tables_merge import SCALAR_TYPES

    if (not isinstance(row_key, list) or not row_key
            or any(not isinstance(c, str) for c in row_key) or len(set(row_key)) != len(row_key)):
        return [f"{where}: row_key must be a non-empty list of unique column names"]
    bad = [c for c in row_key if kinds.get(c) not in SCALAR_TYPES]
    return [f"{where}: row_key column(s) {bad} must be existing columns of type "
            f"{SCALAR_TYPES}"] if bad else []

def table_problems(pack: dict) -> list[str]:
    """Every offline problem of ``pack['tables']`` (empty = valid / absent)."""
    raw = pack.get("tables")
    if raw is None:
        return []
    if not isinstance(raw, list):
        return ["tables must be an array"]
    out: list[str] = []
    seen: set[str] = set()
    for i, table in enumerate(raw):
        out += _one_table(table, i)
        name = str((table or {}).get("name") or "") if isinstance(table, dict) else ""
        if name in seen:
            out.append(f"table {name}: listed twice")
        seen.add(name)
    from .pack_tables_owner import owner_problems  # #3213 AD-6: checked at pack level

    return out + owner_problems(pack)


def content_hash(table: dict) -> str:
    body = {"columns": table["columns"], "rows": table["rows"]}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def assert_tables(pack: dict, where: str, error: type[Exception] = PackTableError) -> None:
    """Raise ``error`` naming every problem of the pack's tables (loader door)."""
    problems = table_problems(pack)
    if problems:
        raise error(f"{where}: " + "; ".join(problems))


def install_tables(store, conn, pack: dict, tenant_id: str,
                   error: type[Exception] = PackTableError, *,
                   on_older: str = ON_OLDER_REFUSE,
                   skipped: list[dict] | None = None,
                   merge_notes: list[dict] | None = None) -> list[str]:
    """Write the pack's tables for ``tenant_id`` (no commit). Returns ``name@version`` of
    the tables the pack and the database now agree on. A refusal raises ``error`` (the
    loader passes its own ``PackValidationError``). ``on_older='skip'``: a table whose
    version is not newer than the database's and whose rows differ is NOT written — its
    :func:`skipped_item` is appended to ``skipped`` and the install goes on.

    A NEWER version of a table already in the database is a three-way merge
    (``pack_tables_merge.merge3``, spec R-7…R-10): ``merge_notes`` receives one
    :func:`merge_note` per cell where pack and Portal both changed (pack won) and per
    table that had no stored pack rows (the database kept as it is)."""
    if on_older not in ON_OLDER:
        raise ValueError(f"on_older {on_older!r} — expected one of {ON_OLDER}")
    try:
        return _install(store, conn, pack, tenant_id, on_older,
                        skipped if skipped is not None else [],
                        merge_notes if merge_notes is not None else [])
    except PackTableError as exc:
        if error is PackTableError:
            raise
        raise error(f"pack {pack.get('pack_id')!r}: {exc}") from exc


def pinned_versions(store, conn, workflow: dict, pack_version: str | None = None) -> dict:
    """``{table name: version}`` an ALREADY-installed workflow version was bound to
    (``config.tables`` of its published definition) — ``{}`` for a new version. Keeps a
    re-install idempotent after a Portal edit created a newer table version (TD-1976)."""
    version = str(workflow.get("version") or pack_version or "")
    row = store._fetchone(
        conn, "SELECT definition_json FROM workflow_versions WHERE workflow_id = %s "
              "AND version = %s", (str(workflow.get("id") or ""), version))
    definition = (row or {}).get("definition_json") if row else None
    if isinstance(definition, str):
        definition = json.loads(definition)
    out: dict[str, str] = {}
    for step in (definition or {}).get("steps") or []:
        for t in ((step or {}).get("config") or {}).get("tables") or []:
            if isinstance(t, dict) and t.get("name"):
                out[str(t["name"])] = str(t.get("version") or "")
    return out


def _install(store, conn, pack: dict, tenant_id: str, on_older: str,
             skipped: list[dict], notes: list[dict]) -> list[str]:
    assert_tables(pack, f"pack {pack.get('pack_id')!r}")
    pack_id = str(pack["pack_id"])
    done = []
    for table in pack_tables(pack):
        name, version, digest = table["name"], table["version"], content_hash(table)
        owner_tenant = table.get("owner_tenant")
        edit_roles = sorted(set(table.get("edit_roles", [])))
        owner = store._fetchone(
            conn, "SELECT pack_id FROM pack_tables WHERE tenant_id = %s AND name = %s "
                  "AND pack_id <> %s LIMIT 1", (tenant_id, name, pack_id))
        if owner is not None:
            raise PackTableError(f"table {name}: already installed in tenant {tenant_id} by "
                                 f"pack {owner['pack_id']!r} — a name belongs to one pack")
        versions = [str(r["version"]) for r in store._fetchall(
            conn, "SELECT version FROM pack_tables WHERE tenant_id = %s AND name = %s",
            (tenant_id, name))]
        newest = max(versions, key=_semver_key) if versions else None
        if owner_tenant and owner_tenant != tenant_id and newest:
            # #3213 AD-4: a held copy is written by pack_tables_owner.sync_owned_copies; a
            # tenant without one gets the pack rows so its workflows bind, then the sync
            # aligns it with the owner's newest version.
            continue
        row = store._fetchone(
            conn, "SELECT content_hash, edit_roles_json, columns_json, pack_rows_json "
                  "FROM pack_tables WHERE tenant_id = %s AND name = %s "
                  "AND version = %s", (tenant_id, name, version))
        refusal = None
        if row is None and newest and _semver_key(version) < _semver_key(newest):
            # read_table binds the NEWEST version: an older NEW one would never be read.
            # (An already-installed identical version — e.g. re-seeding after a Portal
            # edit made a newer one, TD-1976 — is idempotent, checked below.)
            refusal = f"{newest} is already installed — a table version only moves forward"
        elif row is not None and _pack_hash(row) != digest:
            refusal = "already installed with DIFFERENT rows — bump the table version"
        elif row is not None and row["edit_roles_json"] != edit_roles:
            # Never "the database is ahead": a Portal edit mints a NEW version and copies
            # edit_roles, so this is a repo change without a bump — refused in both modes.
            raise PackTableError(f"table {name}@{version}: already installed with "
                                 "different edit_roles — bump the table version")
        if refusal and on_older == ON_OLDER_SKIP:
            # The database is ahead of the pack (a Portal edit): its rows stay as they
            # are, nothing of this table is written, the caller reports the item.
            skipped.append(skipped_item("table", name, version, str(newest)))
            continue
        if refusal:
            raise PackTableError(f"table {name}@{version}: {refusal}")
        if row is None:
            rows = _merged_rows(store, conn, tenant_id, table, newest, notes)
            merged = {"columns": table["columns"], "rows": rows}
            store._exec(
                conn, "INSERT INTO pack_tables (tenant_id, name, version, pack_id, "
                      "description, columns_json, rows_json, content_hash, edit_roles_json, "
                      "pack_rows_json, owner_tenant) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (tenant_id, name, version, pack_id, str(table.get("description") or ""),
                 store._json(table["columns"]), store._json(rows), content_hash(merged),
                 store._json(edit_roles), store._json(table["rows"]), owner_tenant))
        done.append(f"{name}@{version}")
    return done

def _pack_hash(row: dict) -> str:
    """Hash of the PACK's rows of an installed version (its ``content_hash`` when the
    rows were never merged / stored apart) — what a re-seed of the same pack compares."""
    base = _loads(row.get("pack_rows_json"))
    if base is None:
        return str(row["content_hash"])
    return content_hash({"columns": _loads(row["columns_json"]), "rows": base})

def _merged_rows(store, conn, tenant_id: str, table: dict, newest: str | None,
                 notes: list[dict]) -> list[dict]:
    """Rows of a NEW version: the pack's when the table is new or was never Portal-edited
    (:func:`portal_edited`), else merge3(A, B, C) with C = the newest version in the
    database (validated by the table rule)."""
    from .pack_tables_merge import merge3

    if newest is None or not portal_edited(store, conn, tenant_id, [table["name"]]):
        # a new table, or one no Portal edit ever versioned: no hand edit to protect, so the
        # new version is the pack's rows verbatim — merge3 would keep a stale seed (#3232)
        return table["rows"]
    top = store._fetchone(
        conn, "SELECT columns_json, rows_json, pack_rows_json FROM pack_tables "
              "WHERE tenant_id = %s AND name = %s AND version = %s",
        (tenant_id, table["name"], newest))
    result = merge3(table, base=_loads(top["pack_rows_json"]),
                    current=_loads(top["rows_json"]), current_columns=_loads(top["columns_json"]))
    if result["no_base"]:
        notes.append(merge_note(NOTE_NO_BASE, table["name"]))
    notes += [merge_note(NOTE_OVERWRITTEN, o["table"], o["key"], o["column"])
              for o in result["overwritten"]]
    problems = table_problems({"tables": [{**table, "rows": result["rows"]}]})
    if problems:
        raise PackTableError(f"table {table['name']}@{table['version']}: the merge with "
                             f"{newest} is invalid — " + "; ".join(problems))
    return result["rows"]

def portal_edited(store, conn, tenant_id: str, names: list[str]) -> set[str]:
    """The ``names`` a Portal edit ever versioned in ``tenant_id`` — the ONE evidence that a
    table holds a hand edit: an audit row ``pack_table.version_created`` of the tenant, written
    by ``pack_tables_admin.save_version`` (one per tenant a Portal save reaches). The rows the
    owner copy of the sync writes (``pack_tables_owner.sync_owned_copies``: actor
    ``pack-sync``, payload ``source`` = ``OWNER_COPY_SOURCE``) are NOT a Portal edit and do
    not count. No row ⇒ every cell of the table is the pack's (#3232)."""
    from .pack_tables_admin import AUDIT_EVENT
    from .pack_tables_owner import OWNER_COPY_SOURCE

    return {str(r["name"]) for r in store._fetchall(
        conn, "SELECT DISTINCT payload_json->>'name' AS name FROM audit_events "
              "WHERE event_type = %s AND tenant_id = %s AND payload_json->>'name' = ANY(%s) "
              "AND COALESCE(payload_json->>'source', '') <> %s",
        (AUDIT_EVENT, tenant_id, sorted(set(names)), OWNER_COPY_SOURCE))}


def _loads(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value

def _semver_key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def read_table(store, conn, tenant_id: str, name: str, version: str | None = None) -> dict:
    """``{name, version, content_hash, rows}`` of ``name`` in ``tenant_id``: that
    ``version`` (the one the installing pack ships), else the newest active one.
    Unknown name / version ⇒ :class:`PackTableError` (fail loud)."""
    rows = store._fetchall(
        conn, "SELECT version, content_hash, rows_json FROM pack_tables "
              "WHERE tenant_id = %s AND name = %s AND status = 'active'", (tenant_id, name))
    if version is not None:
        rows = [r for r in rows if str(r["version"]) == version]
    if not rows:
        raise PackTableError(f"table {name!r}{'@' + version if version else ''} is not "
                             f"installed in tenant {tenant_id} — declare it in the pack's "
                             "tables[]")
    newest = max(rows, key=lambda r: _semver_key(str(r["version"])))
    data = newest["rows_json"]
    if isinstance(data, str):
        data = json.loads(data)
    return {"name": name, "version": str(newest["version"]),
            "content_hash": str(newest["content_hash"]), "rows": data}


__all__ = [
    "COLUMN_TYPES", "MAX_ROWS", "ON_OLDER", "ON_OLDER_REFUSE", "ON_OLDER_SKIP",
    "PackTableError", "TABLE_NAME_RE", "TABLE_REF_ROOT",
    "NOTE_NO_BASE", "NOTE_OVERWRITTEN",
    "assert_tables", "content_hash", "install_tables", "merge_note", "pack_tables",
    "person_like", "portal_edited",
    "pinned_versions", "read_table", "skipped_item",
    "table_problems",
]
