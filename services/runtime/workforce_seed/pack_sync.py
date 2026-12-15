"""Pack sync after deploy — install ONLY the shipped packs whose content changed
(spec pack-sync-after-deploy R-1..R-5, R-7; T-1/T-2).

Harness (rules §0): **Orchestration** (the definitions an image ships reach the database
without a manual runbook) + **Governance** (``approve`` stops a library before publish, a
person publishes) + **observability** (a ``pack_sync_state`` row, an audit row and a metric per
pack outcome).

A pack is DATA; this module knows no use case (rules §3.2). It reuses the runbook's own
code paths — ``loader.seed_worker_pack`` (install / publish a library, install a worker)
and ``skills.contract_trial.trial_library_pack`` (contract trial on ``tools.mcp_mock``) —
there is no second install path.

* :func:`fingerprint` — sha256 over the canonical pack JSON + the tool contracts of every
  server it uses + the trial cases of its library entries. No version number involved.
* :func:`plan` — per pack of the manifest (libraries first, then workers, in order):
  ``skip`` (stored fingerprint equal AND ``synced``), ``recheck`` (``pending_publish`` with
  the same fingerprint: only "was it published meanwhile?"), else ``sync``.
* :func:`run` — one pass under a session advisory lock (one runner across replicas).
  ``auto``: library install → trial → publish, worker install. ``approve``: library install
  → trial → ``pending_publish``; a worker whose library definitions are not published yet
  is ``waiting_library``. One failing pack never stops another (R-4). A worker pack is
  installed with ``on_older='skip'`` (spec pack-sync-skip-older): an item the database
  is ahead of is skipped and reported (detail, WARNING, metric, audit), the pack ``synced``.

Mode and maintainer are PARAMETERS (the api reads ``config_flags``; runtime never imports
api config). The manifest lives in ``packs/sync/`` so ``available_packs`` (``packs/*.json``)
never reads it as a pack.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterator

from . import pack_sync_db as db
from .pack_refs import skill_refs, tenant_skill_refs  # noqa: F401 — skill_refs re-exported
from . import pack_retire, pack_tools, pack_v2
from .pack_tables import ON_OLDER_SKIP
from .pack_sync_db import (  # noqa: F401  (re-exported: the status vocabulary)
    FAILED, PENDING_PUBLISH, SKIPPED, SYNCED, SYSTEM_ACTOR, WAITING_LIBRARY,
)
from .skill_library import spec_targets

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_sync")

MODE_OFF, MODE_AUTO, MODE_APPROVE = "off", "auto", "approve"
MODES = (MODE_OFF, MODE_AUTO, MODE_APPROVE)
#: ``pg_try_advisory_lock(hashtext(LOCK_NAME))`` — one pass at a time across replicas (R-5).
LOCK_NAME = "agentos-pack-sync"
MANIFEST_PATH = Path(__file__).parent / "packs" / "sync" / "manifest.json"
MANIFEST_LISTS = ("libraries", "workers", "excluded")
NO_MAINTAINER = "AGENTOS_PACK_SYNC_MAINTAINER chưa đặt"
ACTION_SKIP, ACTION_RECHECK, ACTION_SYNC = "skip", "recheck", "sync"
_DETAIL_MAX = 1000

#: ``trial(store, document, maintainer_sub)`` — records ``mark_tested`` for every entry.
Trial = Callable[[Any, dict, str], Any]


class PackSyncError(ValueError):
    """A manifest or pack file the sync cannot read."""


# ── fingerprint (R-1) ───────────────────────────────────────────────────────


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _file_part(path: Path) -> bytes:
    """A JSON file canonicalised (key order / whitespace never count); raw bytes else."""
    raw = path.read_bytes()
    try:
        return _canonical(json.loads(raw))
    except ValueError:
        return raw


def contract_servers(document: dict) -> list[str]:
    """Server keys whose tool contract the pack's install or trial reads: a worker's
    ``mcp_servers[].server_key``, a library entry's ``mcp_server`` + its spec targets."""
    keys = {str(s.get("server_key") or "") for s in document.get("mcp_servers") or []
            if isinstance(s, dict)}
    for entry in (e for e in document.get("skills") or [] if isinstance(e, dict)):
        keys |= {str(entry.get("mcp_server") or "")} | {  # + a bound op's allowed_targets
            server for server, _ in spec_targets(entry.get("spec"))}
    return sorted(k for k in keys if k)


def fingerprint_document(document: dict) -> str:
    """sha256 of the pack's canonical JSON + every contract file its servers use
    (``pack_tools.CONTRACT_DIR/<server>.json``) + the shipped trial case of each library
    entry (``packs/trials``) + the URL the deployment gives each ``transport='aegis'``
    server (``AGENTOS_MCP_AEGIS_BASE_URL``): the install writes it onto the row, so a new
    base re-installs the pack. Pack tables are inline in the pack, so already covered."""
    from ..skills.contract_trial_cases import case_for
    from ..tools.mcp_aegis_result import aegis_endpoint

    digest = hashlib.sha256()

    def part(name: str, data: bytes) -> None:
        digest.update(name.encode("utf-8") + b"\0" + data + b"\0")

    part("pack", _canonical(document))
    for key in contract_servers(document):
        path = pack_tools.CONTRACT_DIR / f"{Path(key).name}.json"
        if path.is_file():
            part(f"contract:{key}", _file_part(path))
    for server in document.get("mcp_servers") or []:
        if isinstance(server, dict) and server.get("transport") == "aegis":
            key = str(server.get("server_key") or "")
            part(f"aegis:{key}", aegis_endpoint(key, None).encode("utf-8"))
    for entry in document.get("skills") or []:
        case = case_for(entry) if isinstance(entry, dict) else None
        if case is not None:
            part(f"trial:{entry.get('skill_id')}@{entry.get('version')}", _canonical(case))
    return digest.hexdigest()


def _pack_dir(pack_dir: Path | None) -> Path:
    from . import loader

    return pack_dir if pack_dir is not None else loader.PACK_DIR


def read_pack(pack_id: str, *, pack_dir: Path | None = None) -> dict:
    """The raw pack document (unvalidated — the install validates it, loud)."""
    path = _pack_dir(pack_dir) / f"{Path(pack_id).name}.json"
    if not path.is_file():
        raise PackSyncError(f"không có pack {pack_id!r} trong {path.parent}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise PackSyncError(f"pack {pack_id!r} không phải JSON hợp lệ: {exc}") from exc
    if not isinstance(document, dict):
        raise PackSyncError(f"pack {pack_id!r} phải là một JSON object")
    return document


def fingerprint(pack_id: str, *, pack_dir: Path | None = None) -> str:
    """The fingerprint of a shipped pack file (see :func:`fingerprint_document`)."""
    return fingerprint_document(read_pack(pack_id, pack_dir=pack_dir))


# ── manifest ────────────────────────────────────────────────────────────────


def load_manifest(path: Path | None = None) -> dict[str, Any]:
    """``{libraries, workers, excluded}`` — ordered pack ids, each in ONE list — and
    ``retired`` (``{pack_id: {worker_id, successor}}``, optional; ``pack_retire``)."""
    path = path or MANIFEST_PATH
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PackSyncError(f"manifest {path}: {exc}") from exc
    out: dict[str, list[str]] = {}
    for key in MANIFEST_LISTS:
        items = doc.get(key) if isinstance(doc, dict) else None
        if not isinstance(items, list) or not all(isinstance(i, str) and i for i in items):
            raise PackSyncError(f"manifest {path}: {key!r} must be a list of pack ids")
        out[key] = list(items)
    seen = [p for key in MANIFEST_LISTS for p in out[key]]
    twice = sorted({p for p in seen if seen.count(p) > 1})
    if twice:
        raise PackSyncError(f"manifest {path}: listed more than once: {twice}")
    out[pack_retire.RETIRED_KEY], problems = pack_retire.parse_retired(doc)
    problems += pack_retire.manifest_retired_problems(out)
    if problems:
        raise PackSyncError(f"manifest {path}: {'; '.join(problems)}")
    return out


def manifest_problems(manifest: dict[str, Any], shipped: tuple[str, ...]) -> list[str]:
    """Why the manifest and ``packs/`` disagree (``[]`` = complete). A retired pack must
    no longer ship (its file would install it again)."""
    listed = {p for key in MANIFEST_LISTS for p in manifest[key]}
    retired = manifest.get(pack_retire.RETIRED_KEY, {})
    problems = [f"pack {p!r} ships in packs/ but is in no manifest list"
                for p in shipped if p not in listed and p not in retired]
    problems += pack_retire.shipped_retired(manifest, shipped)
    problems += [f"manifest lists {p!r}, which is not a shipped pack"
                 for p in sorted(listed - set(shipped))]
    return problems


# ── plan ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PlanItem:
    pack_id: str
    kind: str  # pack_v2.KIND_LIBRARY | KIND_WORKER (the manifest list it is in)
    fingerprint: str
    action: str  # ACTION_SKIP | ACTION_RECHECK | ACTION_SYNC
    document: dict | None = None
    error: str | None = None


def _plan_item(pack_id: str, kind: str, state: dict, pack_dir: Path | None) -> PlanItem:
    try:
        document = read_pack(pack_id, pack_dir=pack_dir)
        fp = fingerprint_document(document)
    except Exception as exc:  # noqa: BLE001 - an unreadable pack is a recorded state (R-4)
        return PlanItem(pack_id, kind, "unreadable", ACTION_SYNC, None, str(exc))
    if pack_v2.pack_kind(document) != kind:
        return PlanItem(pack_id, kind, fp, ACTION_SYNC, None,
                        f"manifest liệt kê {pack_id!r} là {kind}, pack là "
                        f"{pack_v2.pack_kind(document)}")
    stored = state.get(pack_id) or {}
    action = ACTION_SYNC
    if stored.get("fingerprint") == fp and stored.get("status") == SYNCED:
        action = ACTION_SKIP
    elif stored.get("fingerprint") == fp and stored.get("status") == PENDING_PUBLISH:
        action = ACTION_RECHECK
    return PlanItem(pack_id, kind, fp, action, document)


def plan(manifest: dict[str, list[str]], state: dict[str, dict], *,
         pack_dir: Path | None = None) -> list[PlanItem]:
    """Libraries (manifest order), then workers (manifest order). Pure — no DB."""
    return ([_plan_item(p, pack_v2.KIND_LIBRARY, state, pack_dir)
             for p in manifest["libraries"]]
            + [_plan_item(p, pack_v2.KIND_WORKER, state, pack_dir)
               for p in manifest["workers"]])


# ── dependencies (R-3) ──────────────────────────────────────────────────────


def providers(items: list[PlanItem]) -> dict[str, str]:
    """``skill_id`` → the manifest library pack that ships it (from the pack files)."""
    out: dict[str, str] = {}
    for item in items:
        if item.kind == pack_v2.KIND_LIBRARY and item.document is not None:
            for entry in item.document.get("skills") or []:
                if isinstance(entry, dict) and entry.get("skill_id"):
                    out.setdefault(str(entry["skill_id"]), item.pack_id)
    return out


def dependencies(document: dict, provided_by: dict[str, str]) -> list[str]:
    """The library packs a worker pack depends on (one of its ``skill_ref``s is theirs)."""
    return sorted({provided_by[s] for refs in tenant_skill_refs(document).values()
                   for s, _ in refs if s in provided_by})


# ── one pass ────────────────────────────────────────────────────────────────


def _contract_trial(store, document: dict, maintainer_sub: str) -> list[dict]:
    """The runbook's ``maintainer_cli trial``: every entry on the MCP mock → mark_tested."""
    import tools.mcp_mock as mock

    from ..skills.contract_trial import trial_library_pack

    return trial_library_pack(store, document, tenants=pack_v2.deployment_tenants(document, None),
                              maintainer_sub=maintainer_sub, mock=mock)


def _install(store, document: dict, **kw) -> dict:
    from .loader import seed_worker_pack

    if pack_v2.pack_kind(document) == pack_v2.KIND_WORKER:
        # spec pack-sync-skip-older: the database may be AHEAD of the image (a Portal
        # publish / table edit) — such an item is skipped and reported, never a failure.
        kw.setdefault("on_older", ON_OLDER_SKIP)
    return seed_worker_pack(store, copy.deepcopy(document), **kw)


def _sync_library(store, item: PlanItem, mode: str, maintainer: str,
                  trial: Trial) -> tuple[str, str | None]:
    if item.action == ACTION_RECHECK:  # trialled earlier: only "published meanwhile?"
        missing = db.unpublished_entries(store, item.document)
        return (SYNCED, None) if not missing else (PENDING_PUBLISH, _pending(missing))
    _install(store, item.document, owner_sub=maintainer)
    trial(store, item.document, maintainer)
    if mode == MODE_AUTO:
        _install(store, item.document, maintainer_sub=maintainer)
    missing = db.unpublished_entries(store, item.document)
    if not missing:
        return SYNCED, None
    if mode == MODE_AUTO:
        return FAILED, f"phát hành chưa hoàn tất: {', '.join(missing[:10])}"
    return PENDING_PUBLISH, _pending(missing)


def _pending(missing: list[str]) -> str:
    return (f"đã cài + chạy thử; chờ người duyệt phát hành {len(missing)} định nghĩa "
            f"({', '.join(missing[:10])})")


def _sync_worker(store, item: PlanItem, outcomes: dict[str, dict],
                 provided_by: dict[str, str]) -> tuple[str, str | None, list[dict]]:
    """``(status, detail, skipped items)`` — the last only after a real install."""
    deps = dependencies(item.document, provided_by)
    broken = [f"{d}: {outcomes[d]['detail']}" for d in deps
              if outcomes.get(d, {}).get("status") == FAILED]
    if broken:
        return WAITING_LIBRARY, "thư viện lỗi — " + "; ".join(broken)[:_DETAIL_MAX], []
    missing = [ref for tenant, refs in tenant_skill_refs(item.document).items()
               for ref in db.unpublished_refs(store, sorted(refs), [tenant])]
    if missing:
        by_pack: dict[str, list[str]] = {}
        for ref in missing:
            by_pack.setdefault(provided_by.get(ref.split("@")[0], "?"), []).append(ref)
        return WAITING_LIBRARY, "chờ thư viện phát hành — " + "; ".join(
            f"{p}: {', '.join(sorted(set(r))[:5])}" for p, r in sorted(by_pack.items())), []
    summary = _install(store, item.document)
    held = [w for inst in summary.get("instances") or [summary]
            for w in (inst.get("unpublished") or {})]
    skipped = db.skipped_items(summary)  # R-3: still ``synced``; the items are visible
    merged = db.merge_items(summary)  # #3191 R-9/R-10: cells the pack overwrote, no-A tables
    db.count_merge(item.pack_id, merged)
    parts = [f"{len(held)} quy trình ở tested (chờ chủ sở hữu)" if held else None,
             db.skipped_detail(skipped), db.merge_detail(merged)]
    return SYNCED, "; ".join(p for p in parts if p) or None, skipped


def _finish(store, item: PlanItem, stored: dict | None, status: str, detail: str | None,
            *, attempted: bool, actor: str, skipped: list[dict] | None = None) -> dict:
    """Record one outcome: state row + audit when anything changed or work was done
    (an unchanged waiting/pending re-check writes nothing), metric always. ``skipped``:
    the items the install left as the database has them (audit + WARNING + metric)."""
    detail = (detail or None) and detail[:_DETAIL_MAX]
    changed = (stored or {}).get("fingerprint") != item.fingerprint \
        or (stored or {}).get("status") != status or (stored or {}).get("detail") != detail
    if attempted or changed:
        db.record(store, item.pack_id, fingerprint=item.fingerprint, status=status,
                  detail=detail, actor=actor, skipped=skipped)
    db.count_skipped(item.pack_id, skipped or [])
    log = logger.error if status == FAILED else logger.info
    log("pack sync %s: %s%s", item.pack_id, status, f" — {detail}" if detail else "")
    db.count(item.pack_id, status)
    return {"pack_id": item.pack_id, "kind": item.kind, "status": status,
            "fingerprint": item.fingerprint, "detail": detail}


def _skipped(item: PlanItem) -> dict:
    """Unchanged + already synced: metric only, no row, no audit."""
    db.count(item.pack_id, SKIPPED)
    return {"pack_id": item.pack_id, "kind": item.kind, "status": SKIPPED,
            "fingerprint": item.fingerprint, "detail": None}


def _retire(store, pack_id: str, entry: dict, stored: dict | None, outcomes: dict,
            documents: dict, pack_dir: Path | None) -> dict:
    """One ``retired`` manifest entry, after every pack of the pass (its successor's
    workflows are re-pointed by then). Same state/audit/metric as a pack; unchanged +
    ``synced`` ⇒ skipped."""
    item = PlanItem(pack_id, pack_retire.KIND_RETIRED, pack_retire.fingerprint(pack_id, entry),
                    ACTION_SYNC)
    if (stored or {}).get("fingerprint") == item.fingerprint and stored["status"] == SYNCED:
        return _skipped(item)
    status, detail = pack_retire.retire(store, pack_id, entry, outcomes, documents,
                                        _pack_dir(pack_dir))
    return _finish(store, item, stored, status, detail, attempted=status != WAITING_LIBRARY,
                   actor=SYSTEM_ACTOR)


def _pass(store, mode: str, maintainer: str, manifest: dict, pack_dir: Path | None,
          trial: Trial) -> list[dict]:
    state = db.load_state(store)
    items = plan(manifest, state, pack_dir=pack_dir)
    outcomes: dict[str, dict] = {}
    if not maintainer:  # R-2: never silent, never an ownerless library row
        logger.error("pack sync (%s): %s — nothing installed, every changed pack failed",
                     mode, NO_MAINTAINER)  # an unchanged synced pack IS installed: stays so
        outcomes = {i.pack_id: _skipped(i) if i.action == ACTION_SKIP else
                    _finish(store, i, state.get(i.pack_id), FAILED, NO_MAINTAINER,
                            attempted=False, actor=SYSTEM_ACTOR) for i in items}
    provided_by = providers(items)
    documents = {i.pack_id: i.document for i in items}  # R-8a: tables move before installs
    pack_retire.hand_over_tables(store, manifest.get(pack_retire.RETIRED_KEY, {}), documents)
    for item in items if maintainer else ():
        stored = state.get(item.pack_id)
        if item.action == ACTION_SKIP:
            outcomes[item.pack_id] = _skipped(item)
            continue
        if item.action == ACTION_RECHECK and mode == MODE_AUTO:
            # ``pending_publish`` came from ``approve`` or a manual ``--owner-sub`` install;
            # ``auto`` has no person to wait for — it trials + publishes (R-2).
            item = replace(item, action=ACTION_SYNC)
        attempted, skipped = item.error is None and item.action == ACTION_SYNC, []
        try:
            if item.error is not None:
                status, detail = FAILED, item.error
            elif item.kind == pack_v2.KIND_LIBRARY:
                status, detail = _sync_library(store, item, mode, maintainer, trial)
            else:
                status, detail, skipped = _sync_worker(store, item, outcomes, provided_by)
                attempted = attempted and status != WAITING_LIBRARY
        except Exception as exc:  # noqa: BLE001 - one bad pack never stops the next (R-4)
            status, detail = FAILED, f"{type(exc).__name__}: {exc}"
        actor = maintainer if item.kind == pack_v2.KIND_LIBRARY else SYSTEM_ACTOR
        outcomes[item.pack_id] = _finish(store, item, stored, status, detail,
                                         attempted=attempted, actor=actor, skipped=skipped)
    for pack_id, entry in manifest.get(pack_retire.RETIRED_KEY, {}).items():  # R-8a, last
        outcomes[pack_id] = _retire(store, pack_id, entry, state.get(pack_id), outcomes,
                                    documents, pack_dir)
    results = list(outcomes.values())
    tally = {s: sum(1 for r in results if r["status"] == s)
             for s in (SYNCED, PENDING_PUBLISH, WAITING_LIBRARY, FAILED, SKIPPED)}
    logger.info("pack sync (%s) done: %s", mode, tally)
    return results


@contextmanager
def _single_runner(store) -> Iterator[bool]:
    """Session advisory lock on ONE dedicated connection held for the pass (R-5)."""
    with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        row = store._fetchone(conn, "SELECT pg_try_advisory_lock(hashtext(%s)) AS ok",
                              (LOCK_NAME,))
        conn.commit()
        if not row["ok"]:
            yield False
            return
        try:
            yield True
        finally:
            try:
                store._fetchone(conn, "SELECT pg_advisory_unlock(hashtext(%s)) AS ok",
                                (LOCK_NAME,))
                conn.commit()
            except Exception as exc:  # noqa: BLE001 - closing the session frees it
                # A pooled connection goes BACK to the pool: still holding the session
                # lock, every later pass (every replica) would skip. Close it — the pool
                # discards a closed connection.
                logger.warning("pack sync: advisory unlock failed (%s) — closing the "
                               "session to free the lock", exc)
                conn.close()


def run(store, *, mode: str, maintainer_sub: str | None,
        manifest_path: Path | None = None, pack_dir: Path | None = None,
        trial: Trial | None = None) -> list[dict]:
    """One pass. Returns ``[{pack_id, kind, status, fingerprint, detail}]`` (status
    ``synced|pending_publish|waiting_library|failed|skipped``); ``[]`` when ``off`` or
    when another runner holds the lock. ``trial`` defaults to the contract trial."""
    if mode not in MODES:
        raise ValueError(f"pack sync mode {mode!r} — expected one of {MODES}")
    if mode == MODE_OFF:
        return []
    manifest = load_manifest(manifest_path)
    with _single_runner(store) as acquired:
        if not acquired:
            logger.info("pack sync: another runner holds %r — this pass skipped", LOCK_NAME)
            return []
        return _pass(store, mode, (maintainer_sub or "").strip(), manifest, pack_dir,
                     trial or _contract_trial)


def start_background(store, *, mode: str, maintainer_sub: str | None,
                     after: threading.Thread | None = None) -> threading.Thread:
    """Run :func:`run` in a daemon thread (minutes: intent re-embedding per pack), after
    ``after`` (the demo seed, so the two never install the same pack at once)."""
    def target() -> None:
        if after is not None:
            after.join()
        try:
            run(store, mode=mode, maintainer_sub=maintainer_sub)
        except Exception:  # noqa: BLE001 - the api keeps serving; the reason is logged
            logger.exception("pack sync pass FAILED (api keeps serving)")

    thread = threading.Thread(target=target, name="pack-sync", daemon=True)
    thread.start()
    return thread


def record_manual_install(store, document: dict, *, actor: str) -> str:
    """R-8: ``scripts/seed_worker_pack.py`` records the SAME fingerprint after a real
    install, so the next boot does not re-install it. Worker ⇒ ``synced``; library ⇒
    ``synced`` when every wanted definition is published, else ``pending_publish``."""
    status = SYNCED
    if pack_v2.pack_kind(document) == pack_v2.KIND_LIBRARY:
        missing = db.unpublished_entries(store, document)
        status = PENDING_PUBLISH if missing else SYNCED
    db.record(store, str(document["pack_id"]), fingerprint=fingerprint_document(document),
              status=status, detail="nạp tay (scripts/seed_worker_pack.py)", actor=actor)
    db.count(str(document["pack_id"]), status)
    return status


__all__ = [
    "FAILED", "LOCK_NAME", "MANIFEST_PATH", "MODES", "MODE_APPROVE", "MODE_AUTO", "MODE_OFF",
    "NO_MAINTAINER", "PENDING_PUBLISH", "PackSyncError", "PlanItem", "SKIPPED", "SYNCED",
    "WAITING_LIBRARY", "contract_servers", "dependencies", "fingerprint",
    "fingerprint_document", "load_manifest", "manifest_problems", "plan", "providers",
    "read_pack", "record_manual_install", "run", "skill_refs", "start_background",
]
