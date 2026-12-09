"""Read-only inputs of ``scripts/pack_lint.py`` (factory T-3) — offline, no DB.

Everything the lint judges a pack against is loaded HERE, once, from the repo's own
sources of truth (never restated):

* the pack contract — ``contracts/schemas/worker-pack.schema.json`` (+ ``skill-spec``);
* the MCP catalog — ``docs/specs/_tools/dwf_catalog.py`` (effect + level per tool,
  the approval rule ``gated_writes``);
* the MCP tool contracts — read through the loader's ``workforce_seed.pack_tools``;
* the skill library — every library pack (``skills[]``) in ``workforce_seed/packs`` plus
  any ``--library`` file;
* the worker packs on disk — workflow ids a cross-worker handoff may name;
* the tenant registry seed (``tenant_registry``) — known tenant slugs;
* the template use-case ids — keys of ``docs/specs/_tools/dwf-tool-bindings.json``.

Knows no use case (rules §3.2): use-case ids are READ from the binding table, never
written in code.
"""
from __future__ import annotations

import importlib.util
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from _pack_lint_rai import load_rai_records

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "contracts" / "schemas"
TOOLS_DIR = ROOT / "docs" / "specs" / "_tools"
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"

#: Catalog token text of a server whose tools only a person may run (R-11). The catalog
#: (``dwf_catalog.SERVERS``) records it in the token column; no structured flag exists yet.
_HUMAN_ONLY_MARK = "người làm"


def load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_catalog() -> Any:
    """``dwf_catalog`` as a module (it lives with the spec tools, not in a package)."""
    spec = importlib.util.spec_from_file_location("dwf_catalog", TOOLS_DIR / "dwf_catalog.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def schema_validator() -> Any:
    """Draft 2020-12 validator of the pack contract, ``skill-spec`` resolvable by ``$id``."""
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    pack = load_json(SCHEMA_DIR / "worker-pack.schema.json")
    skill = load_json(SCHEMA_DIR / "skill-spec.schema.json")
    registry = Registry().with_resources(
        (doc["$id"], Resource.from_contents(doc)) for doc in (pack, skill))
    return Draft202012Validator(pack, registry=registry)


def library_index(paths: list[Path]) -> dict[tuple[str, str], dict]:
    """``(skill_id, version)`` → library entry, over every library pack in ``paths``."""
    from services.runtime.workforce_seed import pack_v2

    index: dict[tuple[str, str], dict] = {}
    for path in paths:
        try:
            doc = load_json(path)
        except (OSError, json.JSONDecodeError):
            continue  # a broken library pack is reported when it is linted itself
        if not isinstance(doc, dict) or pack_v2.pack_kind(doc) != pack_v2.KIND_LIBRARY:
            continue
        for entry in doc.get("skills") or []:
            if isinstance(entry, dict):
                key = (str(entry.get("skill_id")), str(entry.get("version")))
                index[key] = {**entry, "_pack": str(path)}
    return index


def _worker_docs(paths: list[Path]):
    from services.runtime.workforce_seed import pack_v2

    for path in paths:
        try:
            doc = load_json(path)
            if not isinstance(doc, dict) or pack_v2.pack_kind(doc) != pack_v2.KIND_WORKER:
                continue
            yield doc, pack_v2.pack_workflows(doc)
        except (OSError, json.JSONDecodeError, pack_v2.PackShapeError):
            continue  # a broken pack is reported when it is linted itself


def worker_workflows(paths: list[Path]) -> dict[str, frozenset[str]]:
    """``workflow id`` → tenants it installs into (its ``deployment.workflow_tenants``
    scope, else its pack's tenants), over every worker pack in ``paths`` — the known
    handoff targets of a cross-worker handoff (``check_handoffs``)."""
    from services.runtime.workforce_seed import pack_v2

    index: dict[str, frozenset[str]] = {}
    for doc, workflows in _worker_docs(paths):
        for wf in workflows:
            try:
                scope = frozenset(pack_v2.workflow_scope(doc, str(wf.get("id"))))
            except pack_v2.PackShapeError:
                continue
            index[str(wf.get("id"))] = index.get(str(wf.get("id")), frozenset()) | scope
    return index


def table_owners(paths: list[Path]) -> dict[str, dict[str, frozenset[str]]]:
    """``table name`` → ``{pack_id: tenants}`` over every worker pack in ``paths``. The
    loader gives a pack table name to ONE pack per tenant (``pack_tables._install``), so
    two packs sharing a name and a tenant cannot both install (E2E-4: W2/W4 refused
    behind W3's ``ams_conclusions``) — a per-pack lint never saw it."""
    from services.runtime.workforce_seed import pack_v2

    owners: dict[str, dict[str, frozenset[str]]] = {}
    for doc, _workflows in _worker_docs(paths):
        try:
            tenants = frozenset(pack_v2.deployment_tenants(doc, None))
        except pack_v2.PackShapeError:
            tenants = frozenset({"*"})  # unknown scope: clashes with every tenant
        for table in doc.get("tables") or []:
            if isinstance(table, dict) and table.get("name"):
                owners.setdefault(str(table["name"]), {})[str(doc.get("pack_id"))] = tenants
    return owners


def workflow_inputs(paths: list[Path]) -> dict[str, list[dict]]:
    """``workflow id`` → its declared ``definition.inputs`` (handoff input contract)."""
    return {str(wf.get("id")): list((wf.get("definition") or {}).get("inputs") or [])
            for _doc, workflows in _worker_docs(paths) for wf in workflows}


def default_library_paths() -> list[Path]:
    return sorted(PACK_DIR.glob("*.json"))


def known_tenants() -> frozenset[str]:
    """Slugs of the canonical tenant registry seed (same set the migration seeds)."""
    from services.runtime import tenant_registry

    return frozenset(str(t["slug"]) for t in tenant_registry._SEED)


def use_case_tokens(catalog: Any) -> frozenset[str]:
    """Template use-case ids (``<CODE>-01.1`` → ``<code>_01_1``) read from the reviewed binding
    table — a SHARED definition id must not carry one (it would name a use case)."""
    rows = load_json(catalog.BINDINGS)["rows"]
    return frozenset(re.sub(r"[^a-z0-9]+", "_", k.split("#")[0].lower()).strip("_")
                     for k in rows)


@dataclass
class LintContext:
    """Everything a check reads. Built once per CLI run (or per test)."""

    catalog: Any
    validator: Any
    library: dict[tuple[str, str], dict]
    tenants: frozenset[str]
    use_cases: frozenset[str]
    rai_checklist: dict | None = None
    #: pack_id → signed RAI record (``docs/governance/rai``, ``_pack_lint_rai``)
    rai_records: dict[str, dict] = field(default_factory=dict)
    repo_root: Path = ROOT
    human_only_servers: frozenset[str] = field(default_factory=frozenset)
    #: workflow id → tenants of its worker pack (``worker_workflows``)
    workflows: dict[str, frozenset[str]] = field(default_factory=dict)
    #: workflow id → declared inputs (``workflow_inputs``)
    workflow_inputs: dict[str, list] = field(default_factory=dict)
    #: table name → {pack_id: tenants} (``table_owners``)
    table_owners: dict[str, dict] = field(default_factory=dict)

    #: pack id → position in the auto-sync manifest
    sync_order: dict[str, int] = field(default_factory=dict)

    def catalog_tool(self, server: str, tool: str) -> tuple[str, str] | None:
        """``(effects, level "Lx")`` from the catalog row, else the external-zone tool
        contract (``dwf_catalog.tool_row`` — one source), or ``None`` when unknown."""
        return self.catalog.tool_row(server, tool)


def build_context(*, library_paths: list[Path] | None = None,
                  rai_checklist: dict | None = None) -> LintContext:
    catalog = load_catalog()
    from services.runtime.workforce_seed.pack_sync import load_manifest
    from services.runtime.workforce_seed.pack_tools import human_only_servers

    human = frozenset(s[0] for s in catalog.SERVERS
                      if _HUMAN_ONLY_MARK in str(s[3])) | human_only_servers()
    paths = default_library_paths() + list(library_paths or [])
    manifest = load_manifest()
    order = {pack: i for i, pack in enumerate(manifest["libraries"] + manifest["workers"])}
    return LintContext(
        catalog=catalog, validator=schema_validator(), library=library_index(paths),
        tenants=known_tenants(), use_cases=use_case_tokens(catalog),
        rai_checklist=rai_checklist, rai_records=load_rai_records(), human_only_servers=human,
        workflows=worker_workflows(paths), workflow_inputs=workflow_inputs(paths),
        table_owners=table_owners(paths), sync_order=order)


__all__ = ["LintContext", "PACK_DIR", "ROOT", "build_context", "load_json"]
