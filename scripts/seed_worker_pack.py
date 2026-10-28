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

    # a shared-library pack (no owner in the pack — the installing maintainer owns it):
    python scripts/seed_worker_pack.py --pack library-rsa --owner-sub <maintainer>
    #   … trial: python -m services.runtime.skills.maintainer_cli trial --pack library-rsa
    #   --maintainer-sub <maintainer>; then publish through the maintainer review:
    python scripts/seed_worker_pack.py --pack library-rsa --maintainer-sub <maintainer>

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


def _print_workflow(workflow: dict) -> None:
    definition = workflow.get("definition") or {}
    print(f"[seed_worker_pack] workflow  : {workflow['id']} v{workflow.get('version')} "
          f"status={workflow.get('status')} visibility={workflow.get('visibility')}")
    for step in definition.get("steps") or []:
        detail = step.get("activity") or step.get("approver_role") or ""
        guard = f" guard={step.get('guard')!r}" if step.get("guard") else ""
        print(f"[seed_worker_pack] step      : {step.get('id')} "
              f"[{step.get('type')}] {detail}{guard}")
    print(f"[seed_worker_pack] next_steps: "
          f"{[n.get('id') for n in definition.get('next_steps') or []]}")


def _print_plan(pack: dict, tenants: list[str]) -> None:
    """What a real run would write — enough to eyeball before touching a DB.
    Generic over the pack kinds (``pack_v2.pack_kind``): worker v1/v2 and library."""
    from services.runtime.workforce_seed.pack_v2 import KIND_LIBRARY, pack_kind, \
        pack_workflows

    print(f"[seed_worker_pack] pack      : {pack['pack_id']} {pack['pack_version']} "
          f"kind={pack_kind(pack)}")
    print(f"[seed_worker_pack] tenants   : {', '.join(tenants)}")
    if pack_kind(pack) == KIND_LIBRARY:
        for entry in pack.get("skills") or []:
            print(f"[seed_worker_pack] skill     : {entry['skill_id']}@{entry['version']} "
                  f"[{entry.get('mcp_server') or '-'}] {entry.get('delegation_level') or ''}")
        return
    print(f"[seed_worker_pack] worker    : {pack['worker']['worker_id']} "
          f"({pack['worker'].get('display_name')})")
    for server in pack.get("mcp_servers") or []:
        tools = ", ".join(t["name"] for t in server.get("tools") or [])
        print(f"[seed_worker_pack] server    : {server['server_key']} "
              f"→ {server.get('base_url') or 'gateway'} [{tools}]")
    for row in pack.get("manager_overrides") or []:
        print(f"[seed_worker_pack] manager   : {row['user_username']} "
              f"→ {row['manager_username']}")
    for workflow in pack_workflows(pack):
        _print_workflow(workflow)


def main(argv: list[str] | None = None) -> int:
    from services.runtime.workforce_seed import (
        PackValidationError,
        available_packs,
        load_pack,
        seed_worker_pack,
    )
    from services.runtime.workforce_seed.pack_v2 import (
        KIND_LIBRARY,
        PackShapeError,
        deployment_tenants,
        pack_kind,
    )

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pack", help="pack id (e.g. hr-leave-request) or a .json path")
    parser.add_argument("--tenant", help="override the pack's tenant_id / deployment")
    parser.add_argument("--owner-sub", help="library pack: the subject that owns the rows "
                                            "(default: --maintainer-sub)")
    parser.add_argument("--maintainer-sub", help="library pack: the maintainer whose review "
                                                 "publishes the tested definitions")
    parser.add_argument("--dry-run", action="store_true",
                        help="validate + print the plan; write nothing")
    parser.add_argument("--list", action="store_true", dest="list_packs",
                        help="list the packs shipped in the repo")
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

    # Tenants exactly as the loader resolves them (override → deployment → tenant_id).
    try:
        tenants = deployment_tenants(pack, args.tenant)
        library = pack_kind(pack) == KIND_LIBRARY
        if not library and (args.owner_sub or args.maintainer_sub):
            raise PackShapeError("--owner-sub / --maintainer-sub apply to a library pack "
                                 "only (a worker pack names its own owner)")
        if library and not (args.owner_sub or args.maintainer_sub):
            raise PackShapeError("a library pack carries no owner: pass --owner-sub (install)"
                                 " or --maintainer-sub (publish the tested definitions)")
    except PackShapeError as exc:
        print(f"[seed_worker_pack] INVALID PACK: {exc}", file=sys.stderr)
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
    _record_sync_state(store, pack, args)
    return 0


def _record_sync_state(store, pack: dict, args: argparse.Namespace) -> None:
    """Spec pack-sync-after-deploy R-8: record the SAME fingerprint the boot pack sync
    compares (``pack_sync.record_manual_install``), so the next boot does not re-install
    this pack. A ``--tenant`` override installs one tenant only — not the pack's whole
    deployment — so it records nothing. A failed record never fails the install."""
    if args.tenant:
        print("[seed_worker_pack] sync state: not recorded (--tenant installs one tenant)")
        return
    from services.runtime.workforce_seed.pack_sync import record_manual_install

    actor = args.maintainer_sub or args.owner_sub or "manual"
    try:
        status = record_manual_install(store, pack, actor=actor)
    except Exception as exc:  # noqa: BLE001 - the install landed; say loud, keep exit 0
        print(f"[seed_worker_pack] WARNING: installed, but the sync state was not recorded "
              f"(the next boot may re-install it): {exc}", file=sys.stderr)
        return
    print(f"[seed_worker_pack] sync state: {pack['pack_id']} → {status}")


if __name__ == "__main__":
    sys.exit(main())
