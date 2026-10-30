"""Evidence sources of ``scripts/wf_readiness.py`` (spec wf-readiness §Design, R-3, R-4).

Every source a layer reads is loaded HERE, once, from the repo's own files or from the
registry snapshot — never restated, never guessed. A source that is absent is ``None``
and the layer reports ``unknown`` (R-3); a source that is present but malformed raises
(a broken export must not read as "ready").

* workflow lookup — the shipped worker packs through the loader's own discovery
  (``workforce_seed.pack_files.available_packs`` / ``pack_path``), or one ``--pack`` file;
* registry snapshot — ``scripts/import_mcp_endpoints.py --export`` JSON (keys
  schema-checked here) or the same dict built live from the DB (``--db``) through that
  script's ``export_registry`` — ONE shape after this point (R-4, AD-2: no URL/secret);
* env.ci asks — ``docs/devops-deployment/ci-factory-config-diffs/*.env.ci.add.yaml``
  (``KEY: 'value'`` documents, read with PyYAML which ``services/requirements.txt`` pins);
* the keys a transport needs — the small table :data:`ENV_KEYS_BY_TRANSPORT` /
  :data:`ENV_KEYS_ALWAYS`, whose names are the constants ``services/api/
  config_integrations.py`` reads (``get_mcp_aegis_base_url``, ``get_platform_environment``;
  OQ-2: a test pins the names against that module);
* mock fixtures — ``tools/mcp_mock/fixtures/<server>.json`` validated by the mock's own
  ``contract.validate_fixture``; a tool's ``verified_against`` through
  ``contract.tool_verified_against`` (the mock's one rule);
* e2e lanes — the workflow id's presence in ``scripts/e2e/**/*.py`` and
  ``scripts/e2e/fixtures/**``;
* drafts — ``workforce_seed/packs/drafts/<pack_id>.json`` (structure layer).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
DRAFT_DIR = PACK_DIR / "drafts"
FIXTURE_DIR = ROOT / "tools" / "mcp_mock" / "fixtures"
ENV_CI_DIFF_DIR = ROOT / "docs" / "devops-deployment" / "ci-factory-config-diffs"
E2E_DIR = ROOT / "scripts" / "e2e"
E2E_FIXTURE_DIR = E2E_DIR / "fixtures"

#: ``built_by`` of a pack generated from the xlsx template (``scripts/pack_from_template.py``
#: writes it); such a pack is regenerated from ``drafts/<pack_id>.json``, never hand-edited.
TEMPLATE_BUILDER = "scripts/pack_from_template.py"

#: Keys a deployment needs before a server of that transport can be dialled (OQ-2).
#: ``aegis`` → the seed builds ``<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<server_key>``
#: (``config_integrations.get_mcp_aegis_base_url``).
ENV_KEYS_BY_TRANSPORT: dict[str, tuple[str, ...]] = {"aegis": ("AGENTOS_MCP_AEGIS_BASE_URL",)}
#: Always needed: picks each server's active registry row
#: (``config_integrations.get_platform_environment``).
ENV_KEYS_ALWAYS: tuple[str, ...] = ("AGENTOS_PLATFORM_ENVIRONMENT",)

#: Registry environment the readiness question is asked for when the snapshot carries none.
DEFAULT_ENVIRONMENT = "ci"

_EXPORT_KEYS = ("generated_at", "environment", "endpoints", "servers", "credentials")
_ENDPOINT_KEYS = ("server_key", "environment", "status")
_SERVER_KEYS = ("tenant_id", "server_key", "transport", "enabled")
_CREDENTIAL_KEYS = ("tenant_id", "server_key")


class SourceError(ValueError):
    """A source file exists but is not the shape the tool reads (fail loud)."""


@dataclass
class Sources:
    """Everything the layers read besides the pack itself. ``None`` = source absent."""

    #: ``file`` | ``db`` | ``none`` — where the registry snapshot came from.
    endpoints_origin: str = "none"
    #: Registry environment the endpoint rows are judged in (snapshot's, else ``ci``).
    environment: str = DEFAULT_ENVIRONMENT
    #: ``(server_key, environment)`` → endpoint row (``status``, ``base_url_set``, …).
    endpoints: dict[tuple[str, str], dict] | None = None
    #: ``(tenant_id, server_key)`` → server row (``transport``, ``enabled``).
    servers: dict[tuple[str, str], dict] | None = None
    #: ``(tenant_id, server_key)`` pairs that hold a credential.
    credentials: frozenset[tuple[str, str]] | None = None
    #: env.ci diff file name → ``{KEY: value}``; ``None`` when no diff file exists.
    env_ci: dict[str, dict[str, str]] | None = None
    #: repo-relative path → text of every e2e script / fixture file.
    e2e_texts: dict[str, str] = field(default_factory=dict)
    repo_root: Path = ROOT

    def describe(self) -> dict[str, Any]:
        """The ``sources`` block of the JSON report."""
        return {"endpoints": self.endpoints_origin, "environment": self.environment,
                "env_ci_diffs": self.env_ci is not None,
                "env_ci_files": sorted(self.env_ci or {}),
                "e2e_files": len(self.e2e_texts)}


# ── workflow lookup ──────────────────────────────────────────────────────────


def load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def shipped_pack_paths() -> list[Path]:
    """Every shipped worker/library pack file, by the loader's own discovery."""
    from services.runtime.workforce_seed.pack_files import available_packs, pack_path

    return [pack_path(pack_id) for pack_id in available_packs()]


def worker_packs(paths: list[Path]) -> list[tuple[Path, dict]]:
    """``(path, pack)`` of every WORKER pack among ``paths`` (library packs skipped;
    an unreadable file raises — a shipped pack must parse)."""
    from services.runtime.workforce_seed import pack_v2

    out = []
    for path in paths:
        doc = load_json(path)
        if isinstance(doc, dict) and pack_v2.pack_kind(doc) == pack_v2.KIND_WORKER:
            out.append((path, doc))
    return out


def find_workflow(wf_id: str, paths: list[Path]) -> tuple[Path, dict, dict] | None:
    """``(pack path, pack, workflow)`` of the workflow ``wf_id`` among ``paths``."""
    from services.runtime.workforce_seed import pack_v2

    for path, pack in worker_packs(paths):
        try:
            workflows = pack_v2.pack_workflows(pack)
        except pack_v2.PackShapeError:
            continue  # pack_lint reports the shape; it cannot hold a usable workflow
        for workflow in workflows:
            if str(workflow.get("id")) == wf_id:
                return path, pack, workflow
    return None


def draft_path(pack_id: str) -> Path:
    return DRAFT_DIR / f"{Path(str(pack_id)).name}.json"


# ── registry snapshot (export file | DB) ─────────────────────────────────────


def _require_keys(obj: Any, keys: tuple[str, ...], where: str) -> dict:
    if not isinstance(obj, dict):
        raise SourceError(f"{where}: expected an object")
    missing = [k for k in keys if k not in obj]
    if missing:
        raise SourceError(f"{where}: missing key(s) {missing}")
    return obj


def sources_from_export(doc: Any, *, origin: str) -> Sources:
    """A ``Sources`` from the export document shape (``import_mcp_endpoints.export_registry``).
    Every key the layers read is checked here; a wrong shape raises :class:`SourceError`."""
    doc = _require_keys(doc, _EXPORT_KEYS, "export")
    for name in ("endpoints", "servers", "credentials"):
        if not isinstance(doc[name], list):
            raise SourceError(f"export.{name}: expected a list")
    endpoints = {}
    for i, row in enumerate(doc["endpoints"]):
        row = _require_keys(row, _ENDPOINT_KEYS, f"export.endpoints[{i}]")
        endpoints[(str(row["server_key"]), str(row["environment"]))] = row
    servers = {}
    for i, row in enumerate(doc["servers"]):
        row = _require_keys(row, _SERVER_KEYS, f"export.servers[{i}]")
        servers[(str(row["tenant_id"]), str(row["server_key"]))] = row
    credentials = set()
    for i, row in enumerate(doc["credentials"]):
        row = _require_keys(row, _CREDENTIAL_KEYS, f"export.credentials[{i}]")
        credentials.add((str(row["tenant_id"]), str(row["server_key"])))
    environment = doc.get("environment")
    return Sources(endpoints_origin=origin,
                   environment=str(environment) if environment else DEFAULT_ENVIRONMENT,
                   endpoints=endpoints, servers=servers, credentials=frozenset(credentials))


def sources_from_file(path: Path) -> Sources:
    return sources_from_export(load_json(path), origin="file")


def sources_from_db() -> Sources:
    """The same snapshot, built live through ``import_mcp_endpoints`` (one code path) on a
    READ ONLY session — never ``Store()``, which migrates the target DB (AD-4)."""
    from import_mcp_endpoints import export_registry, read_only_conn

    with read_only_conn() as conn:
        doc = export_registry(conn)
    return sources_from_export(doc, origin="db")


# ── env.ci asks ──────────────────────────────────────────────────────────────


def read_env_ci_diffs(directory: Path = ENV_CI_DIFF_DIR) -> dict[str, dict[str, str]] | None:
    """``file name → {KEY: value}`` over ``*.env.ci.add.yaml``; ``None`` when none exists.
    A file that is not a flat mapping raises (the DevOps ask must stay machine-readable)."""
    files = sorted(Path(directory).glob("*.env.ci.add.yaml"))
    if not files:
        return None
    out: dict[str, dict[str, str]] = {}
    for path in files:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(doc, dict) or not all(isinstance(k, str) for k in doc):
            raise SourceError(f"{path.name}: expected a flat KEY: value mapping")
        out[path.name] = {k: str(v) for k, v in doc.items()}
    return out


def env_keys_for(transport: str | None) -> tuple[str, ...]:
    """Every env key a server of ``transport`` needs (always-keys first, no duplicates)."""
    keys = list(ENV_KEYS_ALWAYS) + list(ENV_KEYS_BY_TRANSPORT.get(str(transport or ""), ()))
    return tuple(dict.fromkeys(keys))


# ── mock fixtures ────────────────────────────────────────────────────────────


def load_fixture(server_key: str) -> tuple[dict | None, str | None]:
    """``(fixture, None)`` when ``tools/mcp_mock/fixtures/<server>.json`` exists and passes
    the mock's own contract; ``(None, reason)`` when absent or invalid."""
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    path = FIXTURE_DIR / f"{Path(server_key).name}.json"
    if not path.is_file():
        return None, f"không có fixture {path.relative_to(ROOT)}"
    try:
        doc = load_json(path)
        validate_fixture(doc, expected_key=server_key)
    except (json.JSONDecodeError, FixtureContractError, KeyError, TypeError) as exc:
        return None, f"fixture {path.name} vi phạm hợp đồng mock: {exc}"
    return doc, None


def fixture_tool(fixture: dict, tool: str) -> dict | None:
    return next((t for t in fixture.get("tools") or [] if t.get("name") == tool), None)


def tool_verified_against(tool: dict) -> tuple[bool, str | None]:
    """``(declared, date)``: ``declared`` is False when the fixture tool carries no
    ``verified_against`` key at all (⇒ unknown); ``date`` is the ISO day or ``None``
    (declared, not yet compared ⇒ missing). The date is read through the mock's own
    contract helper (one rule for the fixture and for this tool)."""
    from tools.mcp_mock.contract import VERIFIED_AGAINST_KEY, tool_verified_against as helper

    return VERIFIED_AGAINST_KEY in tool, helper(tool)


# ── e2e lanes ────────────────────────────────────────────────────────────────


def read_e2e_texts(e2e_dir: Path = E2E_DIR, fixture_dir: Path = E2E_FIXTURE_DIR) -> dict[str, str]:
    """repo-relative path → text of every ``scripts/e2e/**/*.py`` and fixture file."""
    files = set(Path(e2e_dir).rglob("*.py"))
    files |= {p for p in Path(fixture_dir).rglob("*") if p.is_file()}
    out = {}
    for path in sorted(files):
        if "__pycache__" in path.parts:
            continue
        key = str(path.relative_to(ROOT)) if path.is_absolute() and path.is_relative_to(ROOT) \
            else str(path)
        try:
            out[key] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # a binary fixture cannot name a workflow
    return out


def e2e_mentions(sources: Sources, wf_id: str) -> list[str]:
    return sorted(p for p, text in sources.e2e_texts.items() if wf_id in text)


def build_sources(*, endpoints_file: Path | None = None, use_db: bool = False,
                  env_ci_dir: Path | None = None, e2e_dir: Path | None = None,
                  e2e_fixture_dir: Path | None = None) -> Sources:
    """The full ``Sources`` of one CLI run (registry per the flags; repo files always).
    The ``*_dir`` overrides exist for tests (default: the repo directories)."""
    if endpoints_file is not None and use_db:
        raise ValueError("--endpoints and --db are mutually exclusive")
    if endpoints_file is not None:
        sources = sources_from_file(endpoints_file)
    elif use_db:
        sources = sources_from_db()
    else:
        sources = Sources()
    sources.env_ci = read_env_ci_diffs(env_ci_dir) if env_ci_dir else read_env_ci_diffs()
    sources.e2e_texts = read_e2e_texts(e2e_dir or E2E_DIR, e2e_fixture_dir or E2E_FIXTURE_DIR)
    return sources


__all__ = [
    "DEFAULT_ENVIRONMENT", "ENV_KEYS_ALWAYS", "ENV_KEYS_BY_TRANSPORT", "SourceError",
    "Sources", "TEMPLATE_BUILDER", "build_sources", "draft_path", "e2e_mentions",
    "env_keys_for", "find_workflow", "fixture_tool", "load_fixture", "load_json",
    "read_e2e_texts", "read_env_ci_diffs", "shipped_pack_paths", "sources_from_db",
    "sources_from_export", "sources_from_file", "tool_verified_against", "worker_packs",
]
