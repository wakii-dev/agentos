"""The workflow writer of a worker pack: ``workflows`` + ``workflow_versions`` + usage
strategies + the publish attempt, for ONE workflow inside the pack transaction.

Split out of ``loader.py`` (size budget, spec pack-sync-skip-older T-2; a pure move plus
the ``on_older`` branch). ``loader`` owns validation, step resolution and the
transaction, and re-exports ``_seed_workflow`` / ``_newer_current``.

``on_older`` (spec pack-sync-skip-older R-1, R-6): what to do when the pack's workflow
version already exists in the database with a DIFFERENT definition — ``refuse`` (the
default: raise, a person installing by hand must bump the version) or ``skip`` (the
boot pack sync: the database is ahead, return before any write and report the item).
"""
from __future__ import annotations

from . import data_flow
from .pack_tables import ON_OLDER_REFUSE, ON_OLDER_SKIP, skipped_item
from .writers import _seed_usage_strategies


def _current_version(store, conn, wf_id: str) -> str:
    """The version ``current_version_id`` points at (``''`` when there is none)."""
    row = store._fetchone(
        conn, "SELECT wv.version FROM workflows w JOIN workflow_versions wv "
              "ON wv.id = w.current_version_id WHERE w.id = ?", (wf_id,))
    return str(row["version"]) if row is not None else ""


def _newer_current(store, conn, wf_id: str, version: str) -> str | None:
    """The version ``current_version_id`` points at when it is NEWER (semver order, build
    metadata ignored) than the pack's ``version``; else ``None`` (install as usual)."""
    from ..workflow_versions import semver

    current = _current_version(store, conn, wf_id)
    return current if semver.parse(current) > semver.parse(version) else None


def _created_from_source(store, conn, wf_id: str) -> dict | None:
    """The row of ``wf_id`` when it is a workflow created from source (its definition
    carries ``_source_pack``, spec ``workflow-create-api`` OQ-3); else ``None``."""
    from .workflow_source import SOURCE_PACK_KEY

    row = store._fetchone(
        conn, "SELECT version FROM workflows WHERE id = ? "
              "AND jsonb_exists(definition_json::jsonb, ?)",
        (wf_id, SOURCE_PACK_KEY))
    return dict(row) if row is not None else None


def _seed_workflow(store, conn, pack: dict, workflow: dict, tenant_id: str,
                   worker_id: str, tools: dict, on_older: str = ON_OLDER_REFUSE) -> dict:
    from . import loader  # at call time: loader imports this module (no cycle)

    created = _created_from_source(store, conn, str(workflow["id"]))
    if created is not None:
        # A workflow a person created from source holds this id (it was free when they
        # did): the pack never overwrites it — return BEFORE any write and report it,
        # whatever ``on_older`` says (spec workflow-create-api R-11, OQ-3).
        version = str(workflow.get("version") or pack["pack_version"])
        return {"workflow_id": str(workflow["id"]), "published": False, "reason": "",
                "skill_refs": 0, "skipped": skipped_item(
                    "workflow", str(workflow["id"]), version, str(created["version"] or ""))}
    PackValidationError = loader.PackValidationError
    steps, skill_refs, deprecated = loader._resolve_steps(store, conn, workflow, tenant_id)
    data_flow.assert_installable(workflow, steps, PackValidationError)  # S1c-data
    loader._validate_workflow(pack, workflow, steps, tools)
    definition = loader.published_definition(pack, workflow, steps)
    wf_id = str(workflow["id"])
    version = str(workflow.get("version") or pack["pack_version"])
    new_hash = loader.definition_hash(definition)

    existing = store._fetchone(
        conn,
        "SELECT id, definition_hash FROM workflow_versions "
        "WHERE workflow_id = ? AND version = ?",
        (wf_id, version),
    )
    if existing is not None and existing["definition_hash"] != new_hash \
            and on_older == ON_OLDER_SKIP:
        # The database is ahead (a Portal publish): return BEFORE any write — workflows,
        # workflow_versions, usage strategies and the publish attempt all stay untouched.
        # db_version = the database version that stands in the way: the current one when
        # it is higher, else the colliding row itself (never a number below the pack's).
        return {"workflow_id": wf_id, "published": False, "reason": "", "skill_refs": 0,
                "skipped": skipped_item("workflow", wf_id, version,
                                        _newer_current(store, conn, wf_id, version) or version)}
    if existing is not None and existing["definition_hash"] != new_hash:
        raise PackValidationError(
            f"workflow {wf_id!r} version {version!r} is already published with a "
            "DIFFERENT definition. Published versions are immutable "
            "(trg_workflow_versions_immutable) — bump workflow.version / "
            "pack_version instead of editing a published one."
        )
    if existing is None and deprecated:
        # R-20: a deprecated definition blocks NEW use; an already-installed identical
        # version (existing is not None) keeps running.
        raise PackValidationError(
            f"workflow {wf_id!r} uses deprecated definition(s) {deprecated} — point the "
            "step at the replacement")
    # TD-2219: a current version NEWER than the pack's (a table republish, the Publish
    # button) is kept — the pack version is only recorded in workflow_versions; the
    # version / definition / status / current_version_id of the row are never lowered.
    newer = _newer_current(store, conn, wf_id, version)

    store._exec(
        conn,
        "INSERT INTO workflows (id, tenant_id, name, description, domain, "
        " worker_id, visibility, status, version, owner_role, definition_json, "
        " created_by, owner_sub, published_at, data_classes) "
        "VALUES (?,?,?,?,?,?,?,'tested',?,?,?,'seed',"
        " COALESCE((SELECT NULLIF(owner_sub, '') FROM workers WHERE worker_id = ?), ?),"
        " NOW(),?) "
        "ON CONFLICT (id) DO UPDATE SET "
        " tenant_id = EXCLUDED.tenant_id, name = EXCLUDED.name, "
        " description = EXCLUDED.description, domain = EXCLUDED.domain, "
        " worker_id = EXCLUDED.worker_id, visibility = EXCLUDED.visibility, "
        # same-version re-install (every api boot) keeps the owner's lifecycle state
        # (E2E-3: restarts unpublished the AMS pilots); a new version re-enters as tested
        " status = CASE WHEN ? OR workflows.version = EXCLUDED.version "
        "          THEN workflows.status ELSE EXCLUDED.status END, "
        " version = CASE WHEN ? THEN workflows.version ELSE EXCLUDED.version END, "
        " owner_role = EXCLUDED.owner_role, "
        # a person re-assigned in the Portal keeps it; only an unowned row takes the pack's
        " owner_sub = COALESCE(NULLIF(workflows.owner_sub, ''), EXCLUDED.owner_sub), "
        " definition_json = CASE WHEN ? THEN workflows.definition_json "
        "                   ELSE EXCLUDED.definition_json END, "
        " data_classes = EXCLUDED.data_classes, updated_at = NOW()",
        (wf_id, tenant_id, workflow.get("name") or wf_id,
         workflow.get("description") or "", workflow.get("domain") or "",
         worker_id, workflow.get("visibility") or "tenant", version,
         workflow.get("owner_role") or "", store._json(definition),
         # The worker owner owns its pack workflows — the SAME person every factory door
         # already resolves (triggers.targets.OWNER_SQL: worker owner first). Without it
         # the run/lifecycle rules (run_owner, owner_of) fell back to created_by='seed',
         # so the owner could neither open a ticket-poll run nor retire the workflow.
         # It is the worker ROW's owner (written just before), so a workflow a later pack
         # version adds follows a Portal re-assign; the pack's owner only for a new row
         # (E2E-4: new W6 workflows went to the pack owner of a re-assigned worker).
         worker_id,
         str((pack.get("worker") or {}).get("owner_sub") or "").strip(),
         # GOV2: the declared classes the LLM guard + retention read (not in the hash)
         store._json(sorted(set(workflow.get("data_classes") or []))),
         newer is not None, newer is not None, newer is not None),
    )
    if existing is None:
        # TD-0441: the ONE writer of workflow_versions (§13.1.3) — same id shape,
        # hash and immutable-row rules as every other publish. A racing install of
        # the same pack now fails loud on uq_workflow_versions (the whole pack
        # transaction rolls back) instead of pointing current_version_id at an id
        # that ON CONFLICT DO NOTHING never wrote.
        from ..workflow_versions import publish_version

        version_id = publish_version(
            conn.cursor(), wf_id, definition, published_by="seed",
            changelog=f"seeded from pack {pack['pack_id']} {pack['pack_version']}",
            tenant_id=tenant_id, version=version, skill_refs=skill_refs,
        )["version_id"]
    else:
        version_id = str(existing["id"])
    if newer is None:
        store._exec(
            conn, "UPDATE workflows SET current_version_id = ? WHERE id = ?",
            (version_id, wf_id))
        # AD-S5-1 / #2359: the usage strategies follow the CURRENT version's definition;
        # an install that does not become current never writes them.
        _seed_usage_strategies(store, conn, pack, tenant_id, wf_id, definition)
    else:
        loader.logger.info("workflow %s keeps newer version %s; pack %s %s recorded only",
                           wf_id, newer, pack["pack_id"], version)
    result = {"workflow_id": wf_id, "published": False, "reason": "", "skill_refs": len(skill_refs)}
    kept = store._fetchone(conn, "SELECT status FROM workflows WHERE id = ?", (wf_id,))["status"]
    wants = (workflow.get("status") or "published") == "published"
    if wants and newer is not None and kept != "published":  # never publish the older one
        result["reason"] = f"kept: newer version {newer} ({kept})"
    elif wants and kept != "tested":  # owner's state kept: never re-publish a deprecated one
        result.update(published=kept == "published", reason=f"kept: {kept}" * (kept != "published"))
    elif wants:
        from ..workflow_versions import PublishRefused, set_published

        cur = conn.cursor()
        # SAVEPOINT: a refusing hook may have written nothing or something — either way
        # the workflow stays exactly 'tested' (no half-publish), and the pack goes on.
        cur.execute("SAVEPOINT dwf_pre_publish")
        try:  # registry R-2 / factory R-13: the ONE door; its hooks may keep it 'tested'
            set_published(cur, wf_id, tenant_id=tenant_id, version_id=version_id,
                          actor="seed", source=f"pack:{pack['pack_id']}")
            result["published"] = True
        except PublishRefused as exc:
            cur.execute("ROLLBACK TO SAVEPOINT dwf_pre_publish")
            result["reason"] = f"{exc.reason}: {exc}"
        cur.execute("RELEASE SAVEPOINT dwf_pre_publish")
    return result


__all__ = ["_newer_current", "_seed_workflow"]
