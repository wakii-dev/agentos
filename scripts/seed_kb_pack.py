#!/usr/bin/env python3
"""Seed one KB pack into PostgreSQL (Golden 2 · G-13).

Runs the generic loader :mod:`services.runtime.knowledge.kb_pack` — the same
calls the Temporal ingest/derive activities make — so a seeded corpus is
indistinguishable from an uploaded one. Idempotent: a repeated run reports
``duplicate`` and republishes nothing.

Usage::

    # validate only — no database needed, prints what WOULD be written
    python scripts/seed_kb_pack.py --pack services/runtime/knowledge/packs/hr-leave-2026.json --dry-run

    # seed (AGENTOS_DB_URL must be a postgresql:// URL — PG-only, rules.md §5.1)
    AGENTOS_DB_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos \\
      python scripts/seed_kb_pack.py \\
      --pack services/runtime/knowledge/packs/hr-leave-2026.json --tenant fptshop

``--audience`` overrides EVERY document's audience with one JSON list, e.g.
``'[{"kind":"all"}]'`` (tenant-wide) or ``'[{"kind":"role","value":"hr.staff"}]'``.
Zero audience rows would make a document unreadable by design (fail-closed,
R-03), so an empty list is refused here rather than seeded.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="seed_kb_pack",
        description="Seed a KB pack through the production ingest path.")
    parser.add_argument("--pack", required=True,
                        help="path to the pack JSON file")
    parser.add_argument("--tenant", default="",
                        help="tenant id (default: the pack's own tenant_id)")
    parser.add_argument("--audience", default="",
                        help='JSON list overriding every document audience, '
                             'e.g. \'[{"kind":"all"}]\'')
    parser.add_argument("--dry-run", action="store_true",
                        help="validate + print the plan, touch no database")
    return parser.parse_args(argv)


def _override_audience(pack, raw: str):
    """Return ``pack`` with every document's audience replaced by ``raw`` JSON."""
    from services.runtime.knowledge.doc_ingest import normalize_audience

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--audience không phải JSON hợp lệ: {exc}") from exc
    if not isinstance(parsed, list) or not parsed:
        raise ValueError(
            "--audience phải là danh sách JSON không rỗng — không có dòng "
            "audience nào nghĩa là KHÔNG AI đọc được tài liệu (fail-closed, R-03)")
    pairs = normalize_audience(parsed)
    audience = tuple({"kind": kind, "value": value} if value else {"kind": kind}
                     for kind, value in pairs)
    return dataclasses.replace(pack, documents=tuple(
        dataclasses.replace(doc, audience=audience) for doc in pack.documents))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="[seed_kb_pack] %(message)s")
    args = _parse_args(argv)

    from services.runtime.knowledge.kb_pack import (
        PackError, load_pack, plan_pack, seed_kb_pack,
    )

    try:
        pack = load_pack(args.pack)
        if args.audience.strip():
            pack = _override_audience(pack, args.audience)
    except (PackError, ValueError) as exc:
        print(f"[seed_kb_pack] ERROR: {exc}", file=sys.stderr)
        return 2

    tenant = args.tenant.strip() or pack.tenant_id
    if args.dry_run:
        print(json.dumps(plan_pack(pack, tenant_id=tenant), ensure_ascii=False,
                         indent=2))
        print(f"[seed_kb_pack] DRY-RUN ok: pack={pack.pack_id} tenant={tenant} "
              f"(không ghi gì vào DB)")
        return 0

    from services.api.config import get_db_url

    url = get_db_url()
    if not url or not url.startswith(("postgresql://", "postgres://")):
        print("[seed_kb_pack] ERROR: AGENTOS_DB_URL phải là URL postgresql:// "
              "(PG-only, không có đường SQLite)", file=sys.stderr)
        return 1

    import psycopg
    from psycopg.rows import dict_row

    try:
        conn = psycopg.connect(url, row_factory=dict_row)
    except psycopg.Error as exc:
        print(f"[seed_kb_pack] ERROR: không kết nối được DB: {exc}",
              file=sys.stderr)
        return 1
    try:
        report = seed_kb_pack(conn, pack, tenant_id=tenant)
    except (PackError, psycopg.Error) as exc:
        print(f"[seed_kb_pack] ERROR: seed thất bại: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
