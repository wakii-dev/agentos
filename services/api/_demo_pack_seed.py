"""Boot seeding of the tracked DEMO packs — extracted from ``_app_bootstrap`` (#2660).

A worker pack reaches the database through ONE installer at boot. Pack sync
(``runtime.workforce_seed.pack_sync``) installs the packs of its manifest; the demo seed
installs only the packs sync will NOT: the ``excluded`` ones (e.g. a sample worker the E2E
suites use) and any pack the manifest does not list. "Sync will install" is read from the
same two sources the sync itself uses — ``config_flags_extra.pack_sync_mode()`` /
``pack_sync_maintainer()`` and ``pack_sync.load_manifest()`` — never a list kept here.
"""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger("agentos.api")


def packs_left_to_sync() -> frozenset[str]:
    """Pack ids the pack sync WILL install at this boot; empty when it will not: mode off
    or invalid (``start_pack_sync`` logs ERROR), no maintainer (``pack_sync._pass`` installs
    nothing then), or an unreadable manifest (logged here)."""
    from ..runtime.workforce_seed import pack_sync
    from .config_flags_extra import pack_sync_maintainer, pack_sync_mode

    try:
        if pack_sync_mode() == pack_sync.MODE_OFF or not pack_sync_maintainer():
            return frozenset()
    except ValueError:
        return frozenset()
    try:
        manifest = pack_sync.load_manifest()
    except pack_sync.PackSyncError as exc:
        logger.warning("demo seed: pack sync manifest unreadable, installing every worker "
                       "pack here: %s", exc)
        return frozenset()
    return frozenset(manifest["libraries"]) | frozenset(manifest["workers"])


def seed_demo_packs(store) -> int:
    """Install every tracked demo WORKER pack that pack sync will not install (a bad pack
    logs, the next still installs; library packs are skipped, T-14) and load the KB demo
    packs. Returns the failures."""
    from ..runtime.knowledge import kb_pack as _kb_pack
    from ..runtime.workforce_seed import available_packs, load_pack, pack_v2
    from ..runtime.workforce_seed import seed_worker_pack

    left = packs_left_to_sync()
    failed = skipped = 0
    for pack_id in available_packs():
        if pack_id in left:
            skipped += 1
            continue
        try:
            if pack_v2.pack_kind(load_pack(pack_id)) == pack_v2.KIND_LIBRARY:
                continue
            seed_worker_pack(store, pack_id)
        except Exception as exc:  # noqa: BLE001 — boot must survive a bad demo pack
            failed += 1
            logger.warning("demo pack %s seeding failed (non-fatal): %s", pack_id, exc)
    if skipped:
        logger.info("demo seed: %d worker packs left to pack sync", skipped)
    for path in sorted(_kb_pack.PACK_DIR.glob("*.json")):
        try:
            with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
                _kb_pack.seed_kb_pack(conn, _kb_pack.load_pack(path))
        except Exception as exc:  # noqa: BLE001 — same rule for the KB demo packs
            failed += 1
            logger.warning("demo kb pack %s seeding failed (non-fatal): %s", path.name, exc)
    logger.info("demo pack seeding done (%d failed)", failed)
    return failed


def start_demo_pack_seed(store) -> threading.Thread:
    """Run :func:`seed_demo_packs` OFF the startup path. With the factory packs it takes
    minutes (intent re-embedding per pack) and the liveness probe killed the api in a loop
    on kind (E2E-4); the seed is idempotent, so serving while it runs is safe."""
    thread = threading.Thread(target=seed_demo_packs, args=(store,), name="demo-pack-seed",
                              daemon=True)
    thread.start()
    return thread
