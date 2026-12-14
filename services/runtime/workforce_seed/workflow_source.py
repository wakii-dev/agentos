"""The authoring source of an installed pack workflow, and its compile (spec
``workflow-source-edit``; harness **Validation**).

A published definition is COMPILED: a ``skill_ref`` step carries the embedded library
spec, ``${table.<name>}`` is replaced by the table rows, an MCP step is ``mcp_call``.
What an author edits is the SOURCE — the pack workflow's ``definition`` (``skill_ref`` +
``params``, ``${table.*}``) as ONE tenant instance sees it. This module

* finds that source (:func:`locate_pack` + :func:`find_source`): the newest of the
  version an API edit stored (``workflow_versions.source_json``) and the workflow of the
  image's pack, and
* compiles an edited source (:func:`compile_source`) through the SAME functions the pack
  install runs (``workflow_seed._seed_workflow``): library resolution with the newest
  tables, the data-flow door, every pack check and the MCP gate. There is no second
  validator — a source the pack install would refuse is refused here with its sentence.

Nothing here writes. The route owns the transaction and the publish
(``services/api/_workflows_source_edit.py``).
"""
from __future__ import annotations

import copy
import json
import logging
from typing import Any

from . import data_flow, pack_v2
from ..dataset_read_access import AUTHORIZATION_GRANTS_KEY
from ..triggers.pack_triggers import DEFINITION_KEY as TRIGGERS_KEY
from .pack_deploy import DEPLOY_REF, current_deploy_params, deploy_view
from ..workflow_versions.semver import parse as parse_semver
from ..workflow_versions.store import SNAPSHOT_PUBLISHED_BY

logger = logging.getLogger("agentos.runtime.workforce_seed.workflow_source")

ORIGIN_PACK = "pack"
ORIGIN_API = "api"

#: Key of ``definition`` on a workflow created from source (``POST
#: /workflows/source-creates``, spec ``workflow-create-api``): ``{"pack_id": …}``, the
#: installed worker pack whose servers and tools it is compiled against. Not the
#: instance ``_pack_ref``, so the pack sync never takes it for a workflow the pack
#: dropped (``pack_retire.archive_stale_workflows``) and the seed never overwrites it
#: (``workflow_seed._seed_workflow``). Server-owned: stamped by the create route only.
SOURCE_PACK_KEY = "_source_pack"

#: Keys of ``definition`` an edit must leave exactly as the source has them (absent stays
#: absent): the pack identity, the triggers the publish hook arms (out of scope, and they
#: fire as the worker owner), the per-server credential strategy (a reviewed pack
#: decision), the server-owned authorization stamp and the source-pack stamp.
FROZEN_KEYS = ("_pack_ref", "workflow_id", TRIGGERS_KEY, "mcp_server_strategies",
               AUTHORIZATION_GRANTS_KEY, SOURCE_PACK_KEY)


class SourceError(ValueError):
    """The source cannot be found or does not compile. ``code`` is ``no_source``
    (nothing to edit from) or ``invalid`` (the pack checks refuse it)."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def locate_pack(tenant_id: str, wf_id: str, worker_id: str | None = None
                ) -> tuple[dict, dict] | None:
    """``(pack as this tenant's instance, its workflow wf_id)`` from the image's packs.

    No database: call it BEFORE opening the transaction. A pack file is parsed only when
    its text names the workflow id; ``worker_id`` (the workflow row's owner worker), when
    given, must be the instance's worker — two packs shipping one id never cross."""
    from . import loader

    suffix = f".{tenant_id}"
    canonical = {wf_id, wf_id[:-len(suffix)] if wf_id.endswith(suffix) else wf_id}
    for name in loader.available_packs():
        try:
            text = loader.pack_path(name).read_text(encoding="utf-8")
            if not any(f'"{i}"' in text for i in canonical):
                continue
            pack = loader.load_pack(name)
            if pack_v2.pack_kind(pack) != pack_v2.KIND_WORKER:
                continue
            if not canonical & {str(wf.get("id")) for wf in pack_v2.pack_workflows(pack)}:
                continue
            if tenant_id not in pack_v2.deployment_tenants(pack, None):
                continue
            view = pack_v2.instance_view(deploy_view(pack, current_deploy_params()), tenant_id)
            workflows = pack_v2.pack_workflows(view)
        except (OSError, loader.PackValidationError, pack_v2.PackShapeError) as exc:
            # A broken pack file is the pack install's failure to report; here it only
            # means "this file is not the source".
            logger.warning("pack %s skipped while looking for %s: %s", name, wf_id, exc)
            continue
        if worker_id and str(view["worker"]["worker_id"]) != str(worker_id):
            continue
        for workflow in workflows:
            if str(workflow.get("id")) == wf_id:
                return view, workflow
    return None


def _packs_naming(needles: set[str]):
    """``(file name, pack)`` of every WORKER pack file of the image whose text names one
    of ``needles`` (the text test of :func:`locate_pack`, so a file is parsed only when
    it can match). A broken file is skipped with a warning, as there."""
    from . import loader

    for name in loader.available_packs():
        try:
            text = loader.pack_path(name).read_text(encoding="utf-8")
            if not any(f'"{i}"' in text for i in needles):
                continue
            pack = loader.load_pack(name)
            if pack_v2.pack_kind(pack) != pack_v2.KIND_WORKER:
                continue
        except (OSError, loader.PackValidationError, pack_v2.PackShapeError) as exc:
            logger.warning("pack %s skipped while looking for %s: %s", name,
                           sorted(needles), exc)
            continue
        yield name, pack


def source_pack_view(tenant_id: str, pack_id: str) -> tuple[dict, dict] | None:
    """``(pack, the pack as this tenant's instance)`` for the worker pack ``pack_id``
    of the image, deployed to ``tenant_id`` (the view :func:`locate_pack` builds);
    ``None`` when the image has no such pack for that tenant. No database."""
    for _name, pack in _packs_naming({pack_id}):
        if str(pack.get("pack_id")) != pack_id:
            continue
        try:
            if tenant_id not in pack_v2.deployment_tenants(pack, None):
                return None
            return pack, pack_v2.instance_view(deploy_view(pack, current_deploy_params()),
                                               tenant_id)
        except pack_v2.PackShapeError as exc:
            logger.warning("pack %s has no instance for %s: %s", pack_id, tenant_id, exc)
            return None
    return None


def source_entry(wf_id: str, source_pack: dict, **fields: Any) -> dict:
    """The pack-workflow-shaped entry :func:`compile_source` / :func:`find_source` take
    for a workflow created from source: its ``definition`` holds only the stamp, which
    marks it (and which every edit must carry unchanged — ``FROZEN_KEYS``)."""
    return {**fields, "id": wf_id, "definition": {SOURCE_PACK_KEY: dict(source_pack)}}


def locate_source_pack(tenant_id: str, wf_id: str, definition: Any,
                       worker_id: str | None = None) -> tuple[dict, dict] | None:
    """:func:`locate_pack` for a workflow created from source: ``(the tenant instance
    of the pack named by definition._source_pack, its entry)`` — ``None`` when the
    definition carries no stamp or the image no longer ships that pack for the tenant.
    ``worker_id`` (the row's worker), when given, must be the instance's worker."""
    ref = _json(definition).get(SOURCE_PACK_KEY) if definition else None
    if not isinstance(ref, dict) or not ref.get("pack_id"):
        return None
    found = source_pack_view(tenant_id, str(ref["pack_id"]))
    if found is None:
        return None
    view = found[1]
    if worker_id and str(view["worker"]["worker_id"]) != str(worker_id):
        return None
    return view, source_entry(wf_id, ref)


def shipped_by_a_pack(ids: set[str]) -> str | None:
    """The pack file of the image that ships a workflow whose (pack-defined) id is one
    of ``ids`` — any tenant, any deployment — else ``None``. A workflow created from
    source may not take such an id (spec OQ-3: free id, only duplicates refused)."""
    for name, pack in _packs_naming(ids):
        try:
            shipped = {str(wf.get("id")) for wf in pack_v2.pack_workflows(pack)}
        except pack_v2.PackShapeError:
            continue
        if shipped & ids:
            return name
    return None


def _stored_source(store, conn, wf_id: str, pack: dict, workflow: dict) -> dict:
    """The source of a workflow created from source: only the database holds it. The
    newest published version that stored one; before the first publish, the newest
    draft (a snapshot row with a source)."""
    rows = store._fetchall(
        conn, "SELECT version, source_json, published_by FROM workflow_versions "
              "WHERE workflow_id = %s AND source_json IS NOT NULL "
              "ORDER BY published_at, id", (wf_id,))
    real = [r for r in rows if r["published_by"] != SNAPSHOT_PUBLISHED_BY]
    best = max(real, key=lambda r: parse_semver(r["version"]), default=None) \
        if real else (rows[-1] if rows else None)
    if best is None:
        raise SourceError("no_source", f"workflow {wf_id!r} was created from source but "
                                       "no version stored it")
    entry = {**workflow, "definition": _json(best["source_json"])}
    return {"pack": pack, "workflow": entry, "source_version": str(best["version"]),
            "origin": ORIGIN_API}


def find_source(store, conn, tenant_id: str, wf_id: str,
                found: tuple[dict, dict] | None) -> dict:
    """``{pack, workflow, source_version, origin}`` — the source to edit from.

    ``found`` is :func:`locate_pack`'s answer. The pack (the tenant instance of the
    image's pack) is always needed: it declares the servers and tools the compile checks
    against. ``workflow`` is the pack's entry, with its ``definition`` replaced by the
    stored one when an API edit is at or above the pack's version (at the same number
    the stored row IS that version — the pack sync skipped the pack's). A draft (a
    snapshot row, spec ``workflow-create-api``) is never the source of a pack workflow:
    it is not what runs. A workflow created from source (``found`` from
    :func:`locate_source_pack`) has its source in the database only
    (:func:`_stored_source`).
    """
    if found is None:
        raise SourceError("no_source", f"workflow {wf_id!r} is not a workflow of any pack "
                                       f"in this image for tenant {tenant_id!r}")
    pack, workflow = found
    if SOURCE_PACK_KEY in (workflow.get("definition") or {}):
        return _stored_source(store, conn, wf_id, pack, workflow)
    pack_version = str(workflow.get("version") or pack["pack_version"])
    rows = store._fetchall(
        conn, "SELECT version, source_json FROM workflow_versions WHERE workflow_id = %s "
              "AND (source_json IS NOT NULL OR version = %s) "
              "AND published_by IS DISTINCT FROM %s",
        (wf_id, pack_version, SNAPSHOT_PUBLISHED_BY))
    stored = [r for r in rows if r["source_json"] is not None]
    installed = any(r["version"] == pack_version for r in rows)
    best = max(stored, key=lambda r: parse_semver(r["version"]), default=None)
    if best is not None and (not installed or
                             parse_semver(best["version"]) >= parse_semver(pack_version)):
        entry = {**workflow, "definition": _json(best["source_json"])}
        return {"pack": pack, "workflow": entry, "source_version": str(best["version"]),
                "origin": ORIGIN_API}
    if not installed:
        raise SourceError("no_source", f"pack {pack['pack_id']!r} ships {wf_id!r} version "
                                       f"{pack_version}, which is not installed here yet")
    return {"pack": pack, "workflow": copy.deepcopy(workflow),
            "source_version": pack_version, "origin": ORIGIN_PACK}


def _shape_problems(before: dict, definition: dict) -> list[str]:
    """What an edit may not carry, checked before the compile (each is certain)."""
    problems = [f"definition.{k} cannot change through a source edit"
                for k in FROZEN_KEYS if definition.get(k) != before.get(k)]
    text = json.dumps(definition, ensure_ascii=False)
    unbound = sorted({m.group(0) for ref in (pack_v2.TENANT_REF, DEPLOY_REF)
                      for m in ref.finditer(text)})
    if unbound:  # the install binds these from the pack file; nothing binds them here
        problems.append(f"{', '.join(unbound)} is bound when a pack is installed; write the "
                        "value itself")
    known = {str(s.get("id")): s for s in before.get("steps") or [] if isinstance(s, dict)}
    for step in definition.get("steps") or []:
        if isinstance(step, dict) and (step.get("config") or {}).get("skill_spec") is not None \
                and step != known.get(str(step.get("id"))):
            problems.append(f"step {step.get('id')!r} embeds a skill (config.skill_spec): a "
                            "new or changed step uses a library skill (skill_ref)")
    return problems


def compile_source(store, conn, pack: dict, workflow: dict, tenant_id: str, *,
                   definition: dict, version: str) -> tuple[dict, list[dict]]:
    """``(compiled definition, skill_refs)`` of ``workflow`` with ``definition`` as its
    source, to be published as ``version`` (a version with no row yet, so every
    ``${table.*}`` binds the NEWEST table — ``pack_tables.pinned_versions``).

    Raises :class:`SourceError` ``invalid`` with the pack install's own sentence. Like
    the install of a new version, a deprecated library definition is refused.
    """
    from . import loader
    from .pack_tools import catalog_lookup

    problems = _shape_problems(workflow.get("definition") or {}, definition)
    if problems:
        raise SourceError("invalid", "; ".join(problems))
    entry = {**workflow, "definition": definition, "version": version}
    try:
        steps, refs, deprecated = loader._resolve_steps(store, conn, entry, tenant_id)
        data_flow.assert_installable(entry, steps, loader.PackValidationError)
        tools = loader._tool_index(pack, catalog_lookup(store, conn, tenant_id))
        loader._validate_workflow(pack, entry, steps, tools)
        compiled = loader.published_definition(pack, entry, steps)
    except loader.PackValidationError as exc:
        raise SourceError("invalid", str(exc)) from exc
    if deprecated:
        raise SourceError("invalid", f"workflow {entry.get('id')!r} uses deprecated "
                                     f"definition(s) {sorted(deprecated)} — point the step "
                                     "at the replacement")
    return compiled, refs


def bound_tables(compiled: dict) -> list[dict]:
    """``[{name, version}]`` the compiled definition is bound to (``config.tables``)."""
    seen: dict[str, str] = {}
    for step in compiled.get("steps") or []:
        for table in ((step or {}).get("config") or {}).get("tables") or []:
            if isinstance(table, dict) and table.get("name"):
                seen[str(table["name"])] = str(table.get("version") or "")
    return [{"name": name, "version": seen[name]} for name in sorted(seen)]


__all__ = ["FROZEN_KEYS", "ORIGIN_API", "ORIGIN_PACK", "SOURCE_PACK_KEY", "SourceError",
           "bound_tables", "compile_source", "find_source", "locate_pack",
           "locate_source_pack", "shipped_by_a_pack", "source_entry", "source_pack_view"]
