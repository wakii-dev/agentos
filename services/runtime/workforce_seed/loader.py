"""Install a workforce pack (DATA) into the platform tables — generic loader.

Knows nothing about any use case: it reads a pack document and writes
``workers`` → ``mcp_servers`` → ``mcp_server_tools`` → ``user_manager_override`` →
``workflows`` → ``workflow_versions``, in that FK order.

IDEMPOTENCY, AND WHY THE WORKFLOW VERSION IS NOT UPSERTED
=========================================================
Everything is ``ON CONFLICT DO UPDATE`` except ``workflow_versions``, which the
schema makes append-only: a BEFORE-UPDATE trigger
(``trg_workflow_versions_immutable``) RAISES if ``definition_json`` changes, so a
published definition cannot be rewritten under a run that already references it
(fact-fix #3 — v2 allowed exactly that and a run could not prove which definition
it executed).

So re-seeding compares hashes:

* same ``pack_version`` + byte-identical definition → no-op (true idempotency,
  which is what the seed-twice test asserts);
* same ``pack_version`` + CHANGED definition → :class:`PackValidationError`
  telling the author to bump the version. Deleting and re-inserting the row
  (what ``builtin_usecase_teams`` does) would silently break lineage for any run
  pointing at it, so the loader refuses instead of working around the invariant.

SKILL STEPS (spec mcp-enablement R-1)
=====================================
A pack step may be a SKILL — ``{"type": "ai_generated", "config": {"skill_spec": …}}``,
the same shape ``spec_workflow.build_workflow_definition`` emits — instead of a
hand-written activity. A skill whose op is an MCP read (``fetch`` + ``source="mcp"``)
or write (``tool_call``) is compiled to its ``mcp_call`` step by the ONE compiler
(``ai/mcp_step.compile_mcp_steps``) before validation, and the COMPILED definition is
what gets published. Hand-written ``mcp_call`` steps still load unchanged (backward
compatible); they simply carry no skill provenance.

SEED-TIME GOVERNANCE GATE
=========================
Before writing anything, the shared gate (``tools/mcp_gate.assert_mcp_gate``, the
same one every activate path runs) resolves each ``mcp_call`` step against the
pack's own tool declarations and proves an ``approval`` step precedes each L3+ one.
A pack that would let a write-tool run without a human in front of it fails HERE —
at install, offline — rather than at run time when the side effect is one line away
(ADR-0053). ``publish_version`` re-runs the gate against the rows just written.

PACK V2 (factory R-2, R-7, R-13, R-19)
======================================
* ``workflows[]`` — several workflows per pack, each through the SAME
  ``_seed_workflow`` in ONE transaction (v1 ``workflow`` is read as a 1-item list,
  ``pack_v2.pack_workflows``);
* a step may REFERENCE a library definition (``skill_ref`` + ``params``) instead of
  embedding one; it is resolved (``skill_library.resolve_step``), compiled and
  gated like an embedded skill, and recorded in ``workflow_versions.skill_refs``;
* LIBRARY packs (``skills[]``, no worker) install definitions into every tenant of
  ``deployment`` with the same id@version + hash;
* status: rows are written ``tested``; a workflow the pack declares ``published``
  is promoted through ``workflow_versions.set_published`` — the ONE writer of that
  status, whose pre-publish hooks (credential readiness, Stage 0B) may keep it
  ``tested`` — inside the same transaction. After commit: the generated corpus
  (``refresh_published_examples``) and the pack's authored examples
  (``pack_intent``) are written, degrade-to-resolvable.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from ..activities.handoff_compile import compile_handoff_steps
from ..ai.mcp_step import compile_mcp_steps
from ..tools.mcp_catalog_levels import is_destructive
from ..tools.mcp_gate import MCP_ACTIVITY, assert_mcp_gate
from ..tools.mcp_targets import call_targets
from . import data_flow, pack_checks, pack_tables, pack_v2
from .pack_deploy import current_deploy_params, deploy_view
from .skill_library import LibraryError
from ..triggers.pack_triggers import DEFINITION_KEY as TRIGGERS_KEY
from ..specs.run_form import run_form_layout
from ..triggers.pack_triggers import armable as armable_triggers
from .writers import (
    _seed_manager_overrides,
    _seed_servers,
    _seed_usage_strategies,
    _seed_worker,
)

logger = logging.getLogger("agentos.runtime.workforce_seed.loader")

PACK_DIR = Path(__file__).parent / "packs"

from .pack_files import (  # noqa: E402  (file loading + offline document checks)
    PackValidationError,
    _validate_document,
    _validate_worker_name,  # noqa: F401  (re-exported; tests + writers import it here)
    available_packs,
    load_pack,
    pack_path,
)


def definition_hash(definition: dict) -> str:
    """``sha256`` of the canonical JSON — the same shape ``workflow_versions.
    definition_hash`` stores, so "did the definition change?" is one comparison."""
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _tool_index(pack: dict, catalog=None) -> dict[tuple[str, str], dict]:
    """``(server, tool)`` → declaration for the gate; v2: from the platform (pack_tools)."""
    from .pack_tools import PackToolsError, tool_index

    try:
        return tool_index(pack, catalog)
    except PackToolsError as exc:
        raise PackValidationError(f"pack {pack.get('pack_id')!r}: {exc}") from exc


def published_definition(pack: dict, workflow: dict | None = None,
                         steps: list | None = None) -> dict:
    """The definition a workflow of this pack publishes: its steps (``steps`` when the
    caller resolved ``skill_ref`` usages) with every MCP skill step compiled to
    ``mcp_call``. ``workflow`` defaults to the pack's first (v1: its only) workflow."""
    if workflow is None:
        try:
            workflow = pack_v2.pack_workflows(pack)[0]
        except pack_v2.PackShapeError as exc:
            raise PackValidationError(f"pack {pack.get('pack_id')!r}: {exc}") from exc
    definition = workflow.get("definition") or {}
    steps = definition.get("steps") if steps is None else steps
    if not isinstance(steps, list) or not steps:
        raise PackValidationError(
            f"pack {pack.get('pack_id')!r}: workflow {workflow.get('id')!r} definition."
            "steps must be a non-empty array (a stepless process is a silent no-op)")
    try:  # MCP op → mcp_call; workflow_call op → handoff (T-6, ADR-0093)
        compiled = compile_handoff_steps(compile_mcp_steps(steps))
    except ValueError as exc:
        raise PackValidationError(f"pack {pack.get('pack_id')!r}: {exc}") from exc
    out = {**definition, "steps": compiled}
    armable = armable_triggers(workflow.get("triggers"))
    if armable:  # durable, versioned home of schedule/ticket triggers (triggers.arming)
        out[TRIGGERS_KEY] = armable
    return out


def _validate_workflow(pack: dict, workflow: dict, steps: list | None = None,
                       tools: dict | None = None) -> None:
    """Structural + governance validation of one workflow's definition. Offline, a
    ``skill_ref`` step is not resolvable yet; the seed re-runs this with ``steps``
    resolved, so the MCP gate always sees the compiled usage."""
    raw = steps if steps is not None else (workflow.get("definition") or {}).get("steps")
    try:
        pack_checks.check_skill_steps(raw)
    except ValueError as exc:
        raise PackValidationError(str(exc)) from exc
    definition = published_definition(pack, workflow, steps)
    tools = _tool_index(pack) if tools is None else tools
    try:
        for step in definition["steps"]:
            pack_checks.check_degrade_declaration(step)
        pack_checks.check_ticket_triggers(definition, tools)
        pack_checks.check_option_sources(definition, tools)  # R-4
        pack_checks.check_input_flags(definition)  # access-request-chat-self-service R-3
        pack_checks.check_derive_declarations(definition, tools)  # ditto R-4/R-5
        pack_checks.check_result_refs(definition, tools)  # ditto T-20: no silent skip
        pack_checks.check_result_steps(definition)  # ams-inc-08-1-aegis T-15
        run_form_layout(definition)  # hr-bhxh-worker-consolidation R-9: bad `form` fails install
    except ValueError as exc:
        raise PackValidationError(str(exc)) from exc
    for step in definition["steps"]:
        if step.get("activity") != MCP_ACTIVITY:
            continue
        for ref in call_targets(step.get("inputs") or {}):  # bound ⇒ each allowed pair
            if ref not in tools:  # fail loud: it would resolve to nothing at run time
                raise PackValidationError(
                    f"step {step.get('id')!r} calls {ref[0]}.{ref[1]} which this pack "
                    "does not declare")

    def _pack_tool(server: str, tool: str) -> dict:
        # Undeclared effect/level/hints resolve STRICT (write, L3, destructive).
        decl = tools[(server, tool)]
        return {"effects": decl.get("effects") or "write",
                "delegation_level": decl.get("delegation_level") or "L3",
                "destructive": is_destructive(decl.get("annotations"))}

    # Raises (ValueError) naming the offending step when an L3+ call has no approval
    # ancestor; re-raised as a pack error so the CLI reports one type.
    try:
        assert_mcp_gate(definition, tool_lookup=_pack_tool)
    except ValueError as exc:
        raise PackValidationError(str(exc)) from exc
    # mcp-external-gateway R-7: a write fed by external data needs a person after the read.
    from ..tools.mcp_provenance import untrusted_write_findings
    from .pack_tools import contract_zone

    untrusted = untrusted_write_findings(definition, contract_zone)
    if untrusted:
        raise PackValidationError("; ".join(f.message for f in untrusted))


def _resolve_steps(store, conn, workflow: dict, tenant_id: str) -> tuple[list, list, list]:
    """``(steps, skill_refs, deprecated refs)``: every ``skill_ref`` usage resolved."""
    from .pack_tables import pinned_versions
    from .skill_library import resolve_step

    pins = pinned_versions(store, conn, workflow, pack_version=None)  # S1e TD-1976
    steps, refs, deprecated = [], [], []
    for step in (workflow.get("definition") or {}).get("steps") or []:
        if not (isinstance(step, dict) and "skill_ref" in step):
            steps.append(step)
            continue
        try:
            embedded, ref, status = resolve_step(store, conn, step, tenant_id, pins)
        except LibraryError as exc:
            raise PackValidationError(f"workflow {workflow.get('id')!r}: {exc}") from exc
        steps.append(embedded)
        refs.append(ref)
        if status != "published":
            deprecated.append(ref["ref"])
    return steps, refs, deprecated


def _newer_current(store, conn, wf_id: str, version: str) -> str | None:
    """The version ``current_version_id`` points at when it is NEWER (semver order, build
    metadata ignored) than the pack's ``version``; else ``None`` (install as usual)."""
    from ..workflow_versions import semver

    row = store._fetchone(
        conn, "SELECT wv.version FROM workflows w JOIN workflow_versions wv "
              "ON wv.id = w.current_version_id WHERE w.id = ?", (wf_id,))
    current = str(row["version"]) if row is not None else ""
    return current if semver.parse(current) > semver.parse(version) else None


def _seed_workflow(store, conn, pack: dict, workflow: dict, tenant_id: str,
                   worker_id: str, tools: dict) -> dict:
    steps, skill_refs, deprecated = _resolve_steps(store, conn, workflow, tenant_id)
    data_flow.assert_installable(workflow, steps, PackValidationError)  # S1c-data
    _validate_workflow(pack, workflow, steps, tools)
    definition = published_definition(pack, workflow, steps)
    wf_id = str(workflow["id"])
    version = str(workflow.get("version") or pack["pack_version"])
    new_hash = definition_hash(definition)

    existing = store._fetchone(
        conn,
        "SELECT id, definition_hash FROM workflow_versions "
        "WHERE workflow_id = ? AND version = ?",
        (wf_id, version),
    )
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
        logger.info("workflow %s keeps newer version %s; pack %s %s recorded only",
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


def _seed_library(store, document: dict, tenants: list[str],
                  maintainer_sub: str | None, owner_sub: str | None) -> dict:
    """Install a library pack into every tenant (one transaction each).

    The rows' owner is the installing maintainer (``owner_sub``, else ``maintainer_sub``)
    — from the call, never from the pack; none given ⇒ refused before any write."""
    from .skill_library import publish_library_entries, seed_library_entries

    owner = owner_sub or maintainer_sub
    if not owner:
        raise PackValidationError(
            f"pack {document['pack_id']!r}: a library pack needs owner_sub or "
            "maintainer_sub from the install call (packs carry no owner)")
    instances = []
    for tenant in tenants:
        try:
            with store._conn() as conn:
                installed = seed_library_entries(store, conn, document, tenant, owner)
                conn.commit()
        except LibraryError as exc:
            raise PackValidationError(f"pack {document['pack_id']!r}: {exc}") from exc
        published = publish_library_entries(store, tenant, installed, maintainer_sub)
        instances.append({"tenant_id": tenant,
                          "skills": sorted(f"{i['row_id']}@{i['version']}" for i in installed),
                          "published": published})
    return {"pack_id": document["pack_id"], "pack_version": document["pack_version"],
            "kind": pack_v2.KIND_LIBRARY, "instances": instances}


def seed_worker_pack(store, pack: dict | str, *, tenant_id: str | None = None,
                     maintainer_sub: str | None = None,
                     owner_sub: str | None = None) -> dict:
    """Install ``pack`` (a loaded document, a pack id, or a path). Idempotent.

    ``tenant_id`` overrides the pack's own (or its ``deployment``), so one pack
    installs into several tenants without being copied. ``maintainer_sub`` (library
    packs only) publishes the tested definitions through the maintainer review.
    ``owner_sub`` (library packs only) owns the installed rows; it defaults to
    ``maintainer_sub``, and a library pack with neither is refused.

    A worker pack writes inside ONE transaction: a half-installed pack (tools without
    a server, a process whose worker is missing) would be a broken registry that
    fails at run time, so it either all lands or none of it does.
    """
    document = pack if isinstance(pack, dict) else load_pack(pack)
    if isinstance(pack, dict):
        _validate_document(document, "<in-memory dict>")  # a dict arrives unvalidated
    try:
        tenants = pack_v2.deployment_tenants(document, tenant_id)
        document = deploy_view(document, current_deploy_params())  # ${deploy.*} (#1852)
    except pack_v2.PackShapeError as exc:
        raise PackValidationError(str(exc)) from exc
    if pack_v2.pack_kind(document) == pack_v2.KIND_LIBRARY:
        return _seed_library(store, document, tenants, maintainer_sub, owner_sub)
    if not pack_v2.is_shared(document):
        return _seed_instance(store, document, tenants[0])
    # R-14 worker shared by HO: one definition, one instance per tenant, each in its
    # own transaction, ids ``<pack id>.<tenant>`` (pack_v2.instance_view); then every
    # instance this pack no longer has is archived (pack_retire, R-8b).
    instances = [_seed_instance(store, pack_v2.instance_view(document, t), t)
                 for t in tenants]
    from .pack_retire import archive_stale_workflows  # R-8b: instances the pack dropped

    return {"pack_id": document["pack_id"], "pack_version": document["pack_version"],
            "kind": pack_v2.KIND_WORKER, "instances": instances,
            "archived_workflows": archive_stale_workflows(store, document, tenant_id)}


def _seed_instance(store, document: dict, tenant: str) -> dict:
    """Install ONE tenant instance of a worker pack in ONE transaction."""
    workflows = pack_v2.pack_workflows(document)
    from .pack_portals import audit_portal_writes, seed_portals
    from .pack_tools import audit_reseeds, catalog_lookup

    with store._conn() as conn:
        # before any write: a tenant catalog row is the authority (pack_tools)
        tools = _tool_index(document, catalog_lookup(store, conn, tenant))
        worker_id = _seed_worker(store, conn, document, tenant)
        server_count, tool_count = _seed_servers(store, conn, document, tenant, tools)
        manager_count = _seed_manager_overrides(store, conn, document, tenant)
        portal_count, portals = seed_portals(store, conn, document, tenant, PackValidationError)
        pack_tables.install_tables(store, conn, document, tenant, PackValidationError)
        results = [_seed_workflow(store, conn, document, wf, tenant, worker_id, tools)
                   for wf in workflows]
        conn.commit()
    _after_commit(store, document, tenant, workflows, results)
    audit_reseeds(store, tenant, tools)  # #1800: committed seed rows that followed the contract
    audit_portal_writes(store, tenant, portals)  # hr-07b R-21: only the rows the pack wrote
    summary = {
        "pack_id": document["pack_id"],
        "pack_version": document["pack_version"],
        "tenant_id": tenant,
        "worker_id": worker_id,
        "workflow_id": results[0]["workflow_id"],
        "workflow_ids": [r["workflow_id"] for r in results],
        "published": [r["workflow_id"] for r in results if r["published"]],
        "unpublished": {r["workflow_id"]: r["reason"] for r in results
                        if not r["published"]},
        "skill_refs": sum(r["skill_refs"] for r in results),
        "mcp_servers": server_count,
        "mcp_server_tools": tool_count,
        "manager_overrides": manager_count,
        "portals": portal_count,
    }
    logger.info("seeded workforce pack %s", summary)
    return summary


def _after_commit(store, document: dict, tenant: str, workflows: list[dict],
                  results: list[dict]) -> None:
    """Post-commit corpus writes (all degrade-to-resolvable, never undo the install)."""
    from ..ai.mcp_tool_examples import refresh_tool_examples_safely
    from ..workflow_versions import Published, refresh_published_examples
    from .pack_intent import write_pack_examples_safely

    for r in results:
        if r["reason"]:  # a refused publish is a state, not an error — but auditable
            store.audit(event_type="workflow.publish_refused", actor="seed",
                        tenant_id=tenant,
                        payload={"workflow_id": r["workflow_id"], "status": "tested",
                                 "pack_id": document["pack_id"], "reason": r["reason"]})
    refresh_published_examples(
        [Published(workflow_id=r["workflow_id"], tenant_id=tenant, version_id=None)
         for r in results if r["published"]], store._conn)
    if any(pack_v2.intent_examples(w) for w in workflows):
        write_pack_examples_safely(store._conn, pack_id=str(document["pack_id"]),
                                   tenant_id=tenant, workflows=workflows)
    if document.get("mcp_servers"):
        # The pack wrote catalog rows like an admin write does: the same post-write hook
        # (mcp_server_admin.after_admin_write) makes its tools reachable from chat —
        # without it a pack-synced server had no ``action:mcp:*`` examples (CI 2026-10-27).
        refresh_tool_examples_safely(tenant_id=tenant, connection=store._conn)


__all__ = [
    "MCP_ACTIVITY",
    "PACK_DIR",
    "PackValidationError",
    "available_packs",
    "definition_hash",
    "load_pack",
    "published_definition",
    "pack_path",
    "seed_worker_pack",
]
