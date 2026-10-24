#!/usr/bin/env python3
"""Install a workforce pack (digital worker + tools + published process) into the DB.

Generic: the pack is DATA, this script is the installer. Adding a process means
adding a JSON file under ``services/runtime/workforce_seed/packs/``, not editing
this file (rules.md §3.2).

Usage:
    AGENTOS_DB_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos \\
      python scripts/seed_worker_pack.py --pack hr-leave-request --tenant fptshop

    # validate + show exactly what WOULD be written, touching nothing:
    python scripts/seed_worker_pack.py --pack <id|path> --dry-run

    # list the packs that ship in the repo:
    python scripts/seed_worker_pack.py --list

Idempotent: re-running re-syncs the worker / servers / tools / manager rows and
leaves an already-published workflow version untouched. Editing a PUBLISHED
definition without bumping ``workflow.version`` is refused (published versions are
immutable — see the loader docstring), so this is safe to run on every boot.

Exit codes: 0 ok · 1 bad config/DB · 2 invalid pack.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure repo root is importable (same prelude as scripts/seed_db.py).
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _print_plan(pack: dict, tenants: list[str]) -> None:
    """What a real run would write — enough to eyeball before touching a DB.

    Reads the pack through ``pack_v2`` (the loader's own view), so a v1 worker pack,
    a v2 multi-workflow pack and a v2 LIBRARY pack (no worker, no workflow) all print.
    """
    from services.runtime.workforce_seed import pack_v2

    print(f"[seed_worker_pack] pack      : {pack['pack_id']} {pack['pack_version']} "
          f"kind={pack_v2.pack_kind(pack)}")
    print(f"[seed_worker_pack] tenants   : {', '.join(tenants)}")
    if pack_v2.pack_kind(pack) == pack_v2.KIND_LIBRARY:
        for skill in pack.get("skills") or []:
            print(f"[seed_worker_pack] skill     : {skill.get('skill_id')}@"
                  f"{skill.get('version')} [{skill.get('mcp_server') or '-'}] "
                  f"status={skill.get('status')}")
        return
    worker = pack.get("worker") or {}
    print(f"[seed_worker_pack] worker    : {worker.get('worker_id')} "
          f"({worker.get('display_name')})")
    for server in pack.get("mcp_servers") or []:
        tools = ", ".join(t["name"] for t in server.get("tools") or [])
        print(f"[seed_worker_pack] server    : {server['server_key']} "
              f"→ {server.get('base_url') or '(platform gateway)'} [{tools}]")
    for row in pack.get("manager_overrides") or []:
        print(f"[seed_worker_pack] manager   : {row['user_username']} "
              f"→ {row['manager_username']}")
    for workflow in pack_v2.pack_workflows(pack):
        definition = workflow.get("definition") or {}
        print(f"[seed_worker_pack] workflow  : {workflow['id']} v{workflow.get('version')} "
              f"status={workflow.get('status')} visibility={workflow.get('visibility')}")
        for step in definition.get("steps") or []:
            detail = (step.get("activity") or step.get("approver_role")
                      or step.get("skill_ref") or "")
            guard = f" guard={step.get('guard')!r}" if step.get("guard") else ""
            print(f"[seed_worker_pack] step      : {step.get('id')} "
                  f"[{step.get('type')}] {detail}{guard}")


def main(argv: list[str] | None = None) -> int:
    from services.runtime.workforce_seed import (
        PackValidationError,
        available_packs,
        load_pack,
        seed_worker_pack,
    )

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pack", help="pack id (e.g. hr-leave-request) or a .json path")
    parser.add_argument("--tenant", help="override the pack's tenant_id")
    parser.add_argument("--dry-run", action="store_true",
                        help="validate + print the plan; write nothing")
    parser.add_argument("--list", action="store_true", dest="list_packs",
                        help="list the packs shipped in the repo")
    parser.add_argument("--owner-sub", help="library packs: owner of the installed rows "
                        "(the actor id the API uses — a username, e.g. admin.platform; packs carry no owner)")
    parser.add_argument("--maintainer-sub", help="library packs: publish the tested "
                        "definitions through this maintainer's review")
    args = parser.parse_args(argv)

    if args.list_packs:
        for name in available_packs():
            print(name)
        return 0
    if not args.pack:
        parser.error("--pack is required (or use --list)")

    # Validation happens BEFORE any DB work, so --dry-run is a genuine check and a
    # malformed pack never opens a connection.
    try:
        pack = load_pack(args.pack)
    except PackValidationError as exc:
        print(f"[seed_worker_pack] INVALID PACK: {exc}", file=sys.stderr)
        return 2

    # The loader's own tenant rule (override → deployment → tenant_id), fail loud.
    from services.runtime.workforce_seed import pack_v2

    try:
        tenants = pack_v2.deployment_tenants(pack, args.tenant)
    except pack_v2.PackShapeError as exc:
        print(f"[seed_worker_pack] ERROR: {exc}; pass --tenant", file=sys.stderr)
        return 2
    if pack_v2.pack_kind(pack) == pack_v2.KIND_LIBRARY and not (
            args.owner_sub or args.maintainer_sub):
        print("[seed_worker_pack] ERROR: a library pack needs --owner-sub or "
              "--maintainer-sub", file=sys.stderr)
        return 2

    _print_plan(pack, tenants)
    if args.dry_run:
        print("[seed_worker_pack] dry-run: nothing written")
        return 0

    # DB URL via the central config getter (no scattered env reads). Postgres-only.
    from services.api.config import get_db_url

    url = get_db_url()
    if not url or not url.startswith(("postgresql://", "postgres://")):
        print("[seed_worker_pack] ERROR: AGENTOS_DB_URL must be a postgresql:// URL",
              file=sys.stderr)
        return 1

    from services.runtime.store import Store

    try:
        store = Store()
    except Exception as exc:  # noqa: BLE001 - a boot failure must print, not traceback
        print(f"[seed_worker_pack] ERROR: cannot open the store: {exc}", file=sys.stderr)
        return 1

    try:
        summary = seed_worker_pack(store, pack, tenant_id=args.tenant,
                                   owner_sub=args.owner_sub,
                                   maintainer_sub=args.maintainer_sub)
    except PackValidationError as exc:
        print(f"[seed_worker_pack] REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - report, don't traceback at a CLI edge
        print(f"[seed_worker_pack] ERROR: seed failed: {exc}", file=sys.stderr)
        return 1

    print("[seed_worker_pack] " + json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
