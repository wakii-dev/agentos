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

logger = logging.getLogger("agentos.runtime.workforce_seed.workflow_source")

ORIGIN_PACK = "pack"
ORIGIN_API = "api"

#: Keys of ``definition`` an edit must leave exactly as the source has them (absent stays
#: absent): the pack identity, the triggers the publish hook arms (out of scope, and they
#: fire as the worker owner), the per-server credential strategy (a reviewed pack
#: decision) and the server-owned authorization stamp.
FROZEN_KEYS = ("_pack_ref", "workflow_id", TRIGGERS_KEY, "mcp_server_strategies",
               AUTHORIZATION_GRANTS_KEY)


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


def find_source(store, conn, tenant_id: str, wf_id: str,
                found: tuple[dict, dict] | None) -> dict:
    """``{pack, workflow, source_version, origin}`` — the source to edit from.

    ``found`` is :func:`locate_pack`'s answer. The pack (the tenant instance of the
    image's pack) is always needed: it declares the servers and tools the compile checks
    against. ``workflow`` is the pack's entry, with its ``definition`` replaced by the
    stored one when an API edit is at or above the pack's version (at the same number
    the stored row IS that version — the pack sync skipped the pack's).
    """
    if found is None:
        raise SourceError("no_source", f"workflow {wf_id!r} is not a workflow of any pack "
                                       f"in this image for tenant {tenant_id!r}")
    pack, workflow = found
    pack_version = str(workflow.get("version") or pack["pack_version"])
    rows = store._fetchall(
        conn, "SELECT version, source_json FROM workflow_versions WHERE workflow_id = %s "
              "AND (source_json IS NOT NULL OR version = %s)", (wf_id, pack_version))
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


__all__ = ["FROZEN_KEYS", "ORIGIN_API", "ORIGIN_PACK", "SourceError", "bound_tables",
           "compile_source", "find_source", "locate_pack"]
