#!/usr/bin/env python3
"""Import the requirements workbook's environment sheet into the MCP endpoint registry.

Usage:
    # dry-run (default): validate + show the diff against the database, write nothing
    AGENTOS_DB_URL=postgresql://… python scripts/import_mcp_endpoints.py filled.xlsx
    # write (one transaction) + one audit event per changed row
    AGENTOS_DB_URL=postgresql://… python scripts/import_mcp_endpoints.py filled.xlsx \\
        --apply --actor <your-username>
    # deploy step: what one environment's rows render to (gateway / server-port values)
    AGENTOS_DB_URL=postgresql://… python scripts/import_mcp_endpoints.py --render-gateway ci
    # readiness snapshot (spec wf-readiness R-4/AD-2): identity + status only, NO URL,
    # host, header, token or note ever lands in the file
    AGENTOS_DB_URL=postgresql://… python scripts/import_mcp_endpoints.py --export tmp/endpoints.json

Sheet contract: ``docs/integrations/_tools/mcp_endpoint_sheet.py`` (shared with the
workbook builder). Every row goes through the registry's ONE rule set
(``services/runtime/tools/mcp_endpoints.normalize``): known ``server_key``, R-12 URL
guard, credential-header rule, no credential-shaped cell anywhere in the row (test
account = a NAME). Any refused cell ⇒ nothing is written; the report names the cell
and the pattern, never the value.

Exit codes: 0 ok · 1 bad config/DB · 2 invalid workbook.
"""
from __future__ import annotations

import argparse
import json
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "docs" / "integrations" / "_tools"))

import mcp_endpoint_sheet as sheet  # noqa: E402

TAG = "[import_mcp_endpoints]"


@dataclass
class SheetRow:
    ref: int                 #: 1-based Excel row number
    server_key: str
    environment: str
    fields: dict
    cells: dict = field(default_factory=dict)   #: column → raw text (for the secret scan)


class WorkbookInvalid(ValueError):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


def _norm_header(value) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


def _cell(value) -> str:
    return "" if value is None else str(value).strip()


def read_sheet(path: Path) -> list[SheetRow]:
    """Rows of the environment sheet. Structural problems ⇒ :class:`WorkbookInvalid`."""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    if sheet.SHEET_NAME not in wb.sheetnames:
        raise WorkbookInvalid([f"thiếu sheet {sheet.SHEET_NAME!r}"])
    rows = list(wb[sheet.SHEET_NAME].iter_rows(values_only=True))
    if not rows:
        raise WorkbookInvalid([f"sheet {sheet.SHEET_NAME!r} trống"])
    header = [_norm_header(h) for h in rows[0]]
    missing = [c for c in sheet.COLUMNS if c not in header]
    if missing:
        raise WorkbookInvalid([f"thiếu cột {missing}"])
    idx = {c: header.index(c) for c in sheet.COLUMNS}
    out: list[SheetRow] = []
    for n, raw in enumerate(rows[1:], start=2):
        cells = {header[i] or f"col{i + 1}": _cell(v) for i, v in enumerate(raw)}
        if not any(cells.values()) or cells.get("server_key") == sheet.HELP["server_key"]:
            continue  # blank row / the builder's help row
        values = {c: _cell(raw[idx[c]]) if idx[c] < len(raw) else "" for c in sheet.COLUMNS}
        out.append(SheetRow(ref=n, server_key=values["server_key"].lower(),
                            environment=values["environment"].lower(),
                            fields={c: values[c] for c in sheet.FIELD_COLUMNS}, cells=cells))
    return out


def plan(conn, rows: list[SheetRow]) -> list[dict]:
    """Validate every row and diff it against the database. All problems are collected
    before raising, so B fixes the sheet once."""
    from services.runtime.tools import mcp_endpoints as reg
    from services.runtime.tools.secret_patterns import secret_pattern_name

    problems: list[str] = []
    known = reg.known_server_keys(conn)
    seen: set[tuple[str, str]] = set()
    items: list[dict] = []
    for row in rows:
        where = f"{sheet.SHEET_NAME}!{row.ref}"
        secret_cells = [(c, secret_pattern_name(v)) for c, v in row.cells.items()
                        if secret_pattern_name(v)]
        if secret_cells:  # anywhere in the row, including columns outside the contract
            problems += [f"{where} cột {c}: trông như thông tin bí mật ({p}) — không nhập"
                         for c, p in secret_cells]
            continue
        key = (row.server_key, row.environment)
        if key in seen:
            problems.append(f"{where}: trùng dòng {row.server_key}/{row.environment}")
            continue
        seen.add(key)
        if row.server_key not in known:
            problems.append(f"{where}: server_key {row.server_key!r} chưa đăng ký")
            continue
        try:
            clean = reg.normalize(row.fields, server_key=row.server_key,
                                  environment=row.environment)
        except reg.EndpointRefused as exc:
            problems.append(f"{where} cột {exc.field or '?'}: {exc} ({exc.code})")
            continue
        before = reg.get_endpoint(conn, row.server_key, row.environment)
        changes = {f: [(before or {}).get(f), v] for f, v in clean.items()
                   if before is None or before.get(f) != v}
        items.append({"server_key": row.server_key, "environment": row.environment,
                      "row": row.ref, "fields": row.fields,
                      "action": "create" if before is None else (
                          "update" if changes else "unchanged"),
                      "changes": changes})
    if problems:
        raise WorkbookInvalid(problems)
    return items


def apply_plan(store, items: list[dict], *, actor: str) -> int:
    """Write every changed row in ONE transaction, then audit each. Returns the count."""
    from services.runtime.tools.mcp_endpoints import upsert_endpoint

    todo = [i for i in items if i["action"] != "unchanged"]
    results = []
    with store._conn() as conn:
        for item in todo:
            results.append((item, upsert_endpoint(
                conn, server_key=item["server_key"], environment=item["environment"],
                fields=item["fields"], actor=actor, source="import", commit=False)))
        conn.commit()
    for item, result in results:
        store.audit(event_type="admin.mcp.endpoint_upsert", actor=actor,
                    payload={"server_key": item["server_key"],
                             "environment": item["environment"],
                             "created": result["before"] is None,
                             "changes": result["changes"], "source": "import",
                             "reason": f"import {sheet.SHEET_NAME} row {item['row']}"})
    return len(results)


# ── export (wf-readiness T-2, read-only) ─────────────────────────────────────

class ExportUnsafe(ValueError):
    """A value that looks like a URL/host reached the export (AD-2 / P7)."""


def assert_no_url_like(value, path: str = "$") -> None:
    """Deterministic AD-2 guard: no string anywhere in the export may contain ``://``.
    Walks dicts/lists; the first offender raises, naming its path, never its value."""
    if isinstance(value, str):
        if "://" in value:
            raise ExportUnsafe(f"{path}: URL-like string refused in the export")
    elif isinstance(value, dict):
        for k, v in value.items():
            assert_no_url_like(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            assert_no_url_like(v, f"{path}[{i}]")


def _platform_environment() -> str | None:
    from services.api.config_integrations import get_platform_environment

    try:
        return get_platform_environment()
    except ValueError:  # unset / unknown: the snapshot records null, it never guesses
        return None


def export_registry(conn) -> dict:
    """Registry snapshot for ``scripts/wf_readiness.py``: ``mcp_endpoints`` (status +
    ``base_url_set`` boolean), ``mcp_servers`` (transport/enabled) and the DISTINCT
    identity pairs of ACTIVE, unexpired ``mcp_credentials``. Reads only; one connection =
    one transaction."""
    from datetime import datetime, timezone

    from services.runtime.tools.mcp_credentials_ddl import TABLE_CREDENTIALS
    from services.runtime.tools.mcp_endpoints import list_endpoints
    from services.runtime.tools.mcp_schema_ddl import TABLE_SERVERS

    endpoints = [{"server_key": r["server_key"], "environment": r["environment"],
                  "status": r["status"], "base_url_set": bool(r.get("base_url")),
                  "cross_env_of": r.get("cross_env_of") or None}
                 for r in list_endpoints(conn)]
    with conn.cursor() as cur:
        cur.execute(f"SELECT tenant_id, server_key, transport, enabled FROM {TABLE_SERVERS} "
                    "ORDER BY tenant_id, server_key")
        servers = [{"tenant_id": r["tenant_id"], "server_key": r["server_key"],
                    "transport": r["transport"] or None, "enabled": bool(r["enabled"])}
                   for r in cur.fetchall()]
        # usable credentials only: a revoked / expired row must not read as "connected"
        cur.execute(f"SELECT DISTINCT tenant_id, server_key FROM {TABLE_CREDENTIALS} "
                    "WHERE status = 'active' AND expires_at > NOW() "
                    "ORDER BY tenant_id, server_key")
        credentials = [{"tenant_id": r["tenant_id"], "server_key": r["server_key"]}
                       for r in cur.fetchall()]
    doc = {"generated_at": datetime.now(timezone.utc).isoformat(),
           "environment": _platform_environment(),
           "endpoints": sorted(endpoints, key=lambda e: (e["server_key"], e["environment"])),
           "servers": sorted(servers, key=lambda s: (s["tenant_id"], s["server_key"])),
           "credentials": sorted(credentials, key=lambda c: (c["tenant_id"], c["server_key"]))}
    assert_no_url_like(doc)
    return doc


@contextmanager
def read_only_conn():
    """A READ ONLY session on ``AGENTOS_DB_URL`` for ``--export`` / ``wf_readiness --db``
    (AD-4). Not ``Store()``: its first construction applies the schema (DDL) to the target
    database. Postgres refuses any write in this session; it is rolled back and closed."""
    from services.api.config import get_db_url
    from services.runtime.db_pool import direct_connect

    url = get_db_url()
    if not url.startswith(("postgresql://", "postgres://")):
        raise RuntimeError("AGENTOS_DB_URL must be a postgresql:// URL")
    import psycopg

    try:
        conn = direct_connect(url)
    except psycopg.Error as exc:  # name the class only: the message may carry the host
        raise RuntimeError(f"cannot connect to AGENTOS_DB_URL ({type(exc).__name__})") from exc
    try:
        conn.read_only = True
        yield conn
    finally:
        conn.rollback()
        conn.close()


def write_export(path: Path) -> dict:
    """Snapshot to ``path`` (byte-stable JSON: sorted keys, indent 2, UTF-8), read on a
    :func:`read_only_conn` session."""
    with read_only_conn() as conn:
        doc = export_registry(conn)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    return doc


def _open_store():
    from services.api.config import get_db_url

    url = get_db_url()
    if not url.startswith(("postgresql://", "postgres://")):
        raise RuntimeError("AGENTOS_DB_URL must be a postgresql:// URL")
    from services.runtime.store import Store
    return Store()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("workbook", nargs="?", type=Path)
    ap.add_argument("--apply", action="store_true", help="write (default: dry-run)")
    ap.add_argument("--actor", default="", help="your username (required with --apply)")
    ap.add_argument("--render-gateway", metavar="ENV", choices=sheet.ENVIRONMENTS)
    ap.add_argument("--export", metavar="PATH.json", type=Path,
                    help="read-only registry snapshot for wf_readiness.py (no URL/secret)")
    args = ap.parse_args(argv)
    modes = [bool(args.workbook), bool(args.render_gateway), bool(args.export)]
    if sum(modes) != 1:
        ap.error("give exactly one of: a workbook, --render-gateway ENV, --export PATH.json")
    if args.export and (args.apply or args.actor):
        ap.error("--export is read-only: no --apply / --actor")
    if args.apply and not args.actor.strip():
        ap.error("--apply needs --actor (recorded in the audit trail)")
    if args.export:
        try:
            doc = write_export(args.export)
        except Exception as exc:  # noqa: BLE001 - a CLI edge prints, never tracebacks
            print(f"{TAG} ERROR: export failed: {exc}", file=sys.stderr)
            return 1
        print(f"{TAG} exported {len(doc['endpoints'])} endpoints, {len(doc['servers'])} "
              f"servers, {len(doc['credentials'])} credential pairs → {args.export}")
        return 0
    try:
        store = _open_store()
    except Exception as exc:  # noqa: BLE001 - a CLI edge prints, never tracebacks
        print(f"{TAG} ERROR: cannot open the store: {exc}", file=sys.stderr)
        return 1
    if args.render_gateway:
        from services.runtime.tools.mcp_endpoints import render_gateway_values
        with store._conn() as conn:
            print(json.dumps(render_gateway_values(conn, args.render_gateway),
                             ensure_ascii=False, indent=2))
        return 0
    try:
        rows = read_sheet(args.workbook)
        with store._conn() as conn:
            items = plan(conn, rows)
    except WorkbookInvalid as exc:
        for p in exc.problems:
            print(f"{TAG} REFUSED: {p}", file=sys.stderr)
        return 2
    for item in items:
        print(f"{TAG} {item['action']:9} {item['server_key']}/{item['environment']} "
              + json.dumps(item["changes"], ensure_ascii=False))
    if not args.apply:
        print(f"{TAG} dry-run: nothing written ({len(items)} rows checked)")
        return 0
    written = apply_plan(store, items, actor=args.actor.strip())
    print(f"{TAG} applied: {written} rows written, audit admin.mcp.endpoint_upsert")
    return 0


if __name__ == "__main__":
    sys.exit(main())
