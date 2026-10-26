"""Maintainer CLI — contract-trial a shared-library pack, then ``mark_tested`` (TD-1956).

The maintainer flow of a library pack (factory T-0c), each step its own command:

1. install the rows as their owner::

       python scripts/seed_worker_pack.py --pack library-rsa --owner-sub <maintainer>

2. trial every definition on the MCP mock (the contract the real server honours) and
   record the verdict — opens the publish gate (``draft → tested``)::

       python -m services.runtime.skills.maintainer_cli trial --pack library-rsa \\
           --maintainer-sub <maintainer> [--tenant fptshop] [--dry-run]

3. publish through the maintainer review::

       python scripts/seed_worker_pack.py --pack library-rsa --maintainer-sub <maintainer>

4. deprecate a SUPERSEDED version once no published workflow pins it (S1e TD-1975; the
   pins are verified by ``skills.lifecycle.deprecate_version``, never assumed)::

       python -m services.runtime.skills.maintainer_cli deprecate-version --pack library-rules \\
           --skill rule_table_decision --version 1.0.0 --reason "…" --maintainer-sub <maintainer>

``--dry-run`` runs the trial only (no DB, nothing recorded). Run from a repo checkout:
the mock contract is ``tools/mcp_mock/fixtures`` (the same files ``pack_tools`` reads at
seed time). Exit codes: 0 ok · 1 bad config/DB/refused · 2 invalid pack or trial failed.
"""
from __future__ import annotations

import argparse
import json
import sys


def _trial(args: argparse.Namespace) -> int:
    from ..workforce_seed import PackValidationError, load_pack
    from ..workforce_seed.pack_v2 import KIND_LIBRARY, PackShapeError, deployment_tenants, \
        pack_kind
    from .contract_trial import ContractTrialError, trial_library_pack

    try:
        pack = load_pack(args.pack)
        if pack_kind(pack) != KIND_LIBRARY:
            raise PackValidationError(f"pack {pack['pack_id']!r} is not a library pack")
        tenants = deployment_tenants(pack, args.tenant)
    except (PackValidationError, PackShapeError) as exc:
        print(f"[maintainer_cli] INVALID PACK: {exc}", file=sys.stderr)
        return 2
    import tools.mcp_mock as mock

    store = None
    if not args.dry_run:
        store = _store_or_none()
        if store is None:
            return 1
    try:
        results = trial_library_pack(store, pack, tenants=tenants,
                                     maintainer_sub=args.maintainer_sub, mock=mock,
                                     record=not args.dry_run)
    except ContractTrialError as exc:
        print(f"[maintainer_cli] TRIAL FAILED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - refused write (owner/signature/state): report
        print(f"[maintainer_cli] REFUSED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for item in results:
        print("[maintainer_cli] " + json.dumps(item, ensure_ascii=False))
    print(f"[maintainer_cli] {len(results)} definition(s) trialled"
          + (" (dry-run: nothing recorded)" if args.dry_run else
             f", marked tested in {tenants}"))
    return 0


def _store_or_none():
    from services.api.config import get_db_url

    url = get_db_url()
    if not url or not url.startswith(("postgresql://", "postgres://")):
        print("[maintainer_cli] ERROR: AGENTOS_DB_URL must be a postgresql:// URL",
              file=sys.stderr)
        return None
    from ..store import Store

    return Store()


def _deprecate_version(args: argparse.Namespace) -> int:
    from ..workforce_seed import PackValidationError, load_pack
    from ..workforce_seed.pack_v2 import PackShapeError, deployment_tenants
    from ..workforce_seed.skill_library import library_row_id
    from . import SkillConflict, SkillNotFound, SkillValidationError
    from .lifecycle import deprecate_version

    try:
        pack = load_pack(args.pack)
        tenants = deployment_tenants(pack, args.tenant)
    except (PackValidationError, PackShapeError) as exc:
        print(f"[maintainer_cli] INVALID PACK: {exc}", file=sys.stderr)
        return 2
    if not any(e.get("skill_id") == args.skill and e.get("version") == args.version
               for e in pack.get("skills") or []):
        print(f"[maintainer_cli] {args.skill}@{args.version} is not in pack "
              f"{pack['pack_id']!r}", file=sys.stderr)
        return 2
    store = _store_or_none()
    if store is None:
        return 1
    try:
        for tenant in tenants:
            out = deprecate_version(store, tenant, library_row_id(args.skill, tenant),
                                    version=args.version, reason=args.reason,
                                    actor_sub=args.maintainer_sub)
            print("[maintainer_cli] " + json.dumps(out, ensure_ascii=False))
    except (SkillConflict, SkillNotFound, SkillValidationError) as exc:
        print(f"[maintainer_cli] REFUSED: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    trial = sub.add_parser("trial", help="contract-trial a library pack → mark_tested")
    trial.add_argument("--pack", required=True, help="library pack id or .json path")
    trial.add_argument("--maintainer-sub", required=True,
                       help="the maintainer subject that owns the installed rows")
    trial.add_argument("--tenant", help="one tenant of the pack's deployment (default: all)")
    trial.add_argument("--dry-run", action="store_true", help="trial only; write nothing")
    dep = sub.add_parser("deprecate-version",
                         help="deprecate one superseded version no published workflow pins")
    dep.add_argument("--pack", required=True, help="library pack id or .json path")
    dep.add_argument("--skill", required=True, help="definition skill_id")
    dep.add_argument("--version", required=True, help="the superseded version")
    dep.add_argument("--reason", required=True, help="why (audited)")
    dep.add_argument("--maintainer-sub", required=True,
                     help="the maintainer subject that owns the installed rows")
    dep.add_argument("--tenant", help="one tenant of the pack's deployment (default: all)")
    args = parser.parse_args(argv)
    return _deprecate_version(args) if args.command == "deprecate-version" else _trial(args)


if __name__ == "__main__":
    sys.exit(main())
