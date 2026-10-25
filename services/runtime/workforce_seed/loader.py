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
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..ai.mcp_step import compile_mcp_steps
from ..specs.run_terminal import DECLARE_KEY as DEGRADE_DECLARE_KEY
from ..tools.mcp_gate import MCP_ACTIVITY, assert_mcp_gate

logger = logging.getLogger("agentos.runtime.workforce_seed.loader")

PACK_DIR = Path(__file__).parent / "packs"

_REQUIRED_TOP_LEVEL = ("pack_id", "pack_version", "worker", "workflow")


class PackValidationError(Exception):
    """A pack that must not be installed (malformed, or would break an invariant)."""


def pack_path(name: str) -> Path:
    """Resolve a pack name or path to a file, refusing directory traversal.

    Accepts either a bare pack id (``hr-leave-request``) or an explicit path. A
    bare id is resolved inside ``packs/`` via ``Path.name``, so ``../../secrets``
    can never become a read.
    """
    candidate = Path(name)
    if candidate.suffix == ".json" and candidate.exists():
        return candidate
    resolved = PACK_DIR / Path(f"{Path(name).stem}.json").name
    if not resolved.is_file():
        raise PackValidationError(f"no pack {name!r} in {PACK_DIR}")
    return resolved


def load_pack(name: str) -> dict[str, Any]:
    """Read + structurally validate a pack. Raises :class:`PackValidationError`."""
    path = pack_path(name)
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PackValidationError(f"pack {path} is not valid JSON: {exc}") from exc
    if not isinstance(pack, dict):
        raise PackValidationError(f"pack {path} must be a JSON object")
    missing = [k for k in _REQUIRED_TOP_LEVEL if k not in pack]
    if missing:
        raise PackValidationError(f"pack {path} is missing {missing}")
    _validate_worker_name(pack, str(path))
    _validate_workflow(pack)
    return pack


def _validate_worker_name(pack: dict, source: str) -> None:
    """The pack's worker must pass the SAME naming rule the registry enforces on load.

    Otherwise the seed writes a row that ``workers.registry`` then SKIPS with only a
    WARNING — the worker exists in the DB (and in pickers) but never in the runtime
    registry. Observed: ``wk_device_sample_v1`` "Trợ lý lấy dữ liệu trên máy". Reuses
    ``registry._validate_display_name`` so the two can never disagree. ``source`` names
    the pack in the error (a file path, or that it arrived as a dict).
    """
    from services.runtime.workers.persona_name import validate_persona_name as _validate_display_name

    name = str((pack.get("worker") or {}).get("display_name") or "")
    try:
        _validate_display_name(name)
    except ValueError as exc:
        raise PackValidationError(f"pack {source}: worker {exc}") from exc


def definition_hash(definition: dict) -> str:
    """``sha256`` of the canonical JSON — the same shape ``workflow_versions.
    definition_hash`` stores, so "did the definition change?" is one comparison."""
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _tool_index(pack: dict) -> dict[tuple[str, str], dict]:
    """``(server_key, tool_name)`` → tool declaration, for the gate below."""
    index: dict[tuple[str, str], dict] = {}
    for server in pack.get("mcp_servers") or []:
        for tool in server.get("tools") or []:
            index[(str(server.get("server_key")), str(tool.get("name")))] = tool
    return index


def published_definition(pack: dict) -> dict:
    """The definition this pack publishes: its steps with every MCP skill step
    compiled to ``mcp_call`` (pure; a pack without skill steps is returned as is)."""
    definition = (pack.get("workflow") or {}).get("definition") or {}
    steps = definition.get("steps")
    if not isinstance(steps, list) or not steps:
        raise PackValidationError(
            f"pack {pack.get('pack_id')!r}: workflow.definition.steps must be a "
            "non-empty array (a stepless process is a silent no-op)")
    try:
        compiled = compile_mcp_steps(steps)
    except ValueError as exc:
        raise PackValidationError(f"pack {pack.get('pack_id')!r}: {exc}") from exc
    return {**definition, "steps": compiled}


def _validate_skill_steps(definition: dict) -> None:
    """A skill step's spec passes the common skill-spec gate (schema + I-op + I-tool)."""
    from ..specs.validator import validate_skill_spec

    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("skill_spec")
        if step.get("type") != "ai_generated" or not isinstance(spec, dict):
            continue
        result = validate_skill_spec(spec)
        if not result.ok:
            raise PackValidationError(
                f"step {step.get('id')!r}: skill_spec invalid: "
                + "; ".join(f"{e.path}: {e.message}" for e in result.errors))


def _validate_workflow(pack: dict) -> None:
    """Structural + governance validation of the pack's process definition."""
    _validate_skill_steps((pack.get("workflow") or {}).get("definition") or {})
    definition = published_definition(pack)
    tools = _tool_index(pack)
    for step in definition["steps"]:
        # DATA contract of the degrade writer (specs/run_terminal.py, gap F-2):
        # a step may declare that SKIPPING it means the run did not achieve its
        # purpose. Validated HERE because a workflow body cannot fail loud on a
        # malformed definition (a non-FailureError would retry the task forever),
        # so the only safe gate is the seam where definitions enter the platform.
        declared = step.get(DEGRADE_DECLARE_KEY)
        if declared is not None:
            if not isinstance(declared, dict):
                raise PackValidationError(
                    f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} must be an "
                    "object like {\"reason\": \"<one sentence>\"}")
            if not str(declared.get("reason") or "").strip():
                raise PackValidationError(
                    f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY}.reason must be "
                    "a non-empty sentence — a degraded run has to say why")
            if not str(step.get("guard") or "").strip():
                raise PackValidationError(
                    f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} is meaningless "
                    "without a `guard` — nothing would ever skip the step")
        if step.get("activity") != MCP_ACTIVITY:
            continue
        step_inputs = step.get("inputs") or {}
        ref = (str(step_inputs.get("server")), str(step_inputs.get("tool")))
        if ref not in tools:
            # Fail loud: a step naming a tool the pack does not install would
            # resolve to nothing at run time and fail mid-process.
            raise PackValidationError(
                f"step {step.get('id')!r} calls {ref[0]}.{ref[1]} which this pack "
                "does not declare")

    def _pack_tool(server: str, tool: str) -> dict:
        # An undeclared effect/level resolves STRICT (write, L3), as it always has.
        decl = tools[(server, tool)]
        return {"effects": decl.get("effects") or "write",
                "delegation_level": decl.get("delegation_level") or "L3"}

    # Raises (ValueError) naming the offending step when an L3+ call has no approval
    # ancestor; re-raised as a pack error so the CLI reports one type.
    try:
        assert_mcp_gate(definition, tool_lookup=_pack_tool)
    except ValueError as exc:
        raise PackValidationError(str(exc)) from exc


# ── writers (FK order) ───────────────────────────────────────────────────────


def _seed_worker(store, conn, pack: dict, tenant_id: str) -> str:
    worker = pack["worker"]
    worker_id = str(worker["worker_id"])
    store._exec(
        conn,
        "INSERT INTO workers (worker_id, tenant_id, display_name, description, "
        " visibility, workplace, delegation_level, status, owner_role, version, "
        " risk_level) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT (worker_id) DO UPDATE SET "
        " tenant_id = EXCLUDED.tenant_id, display_name = EXCLUDED.display_name, "
        " description = EXCLUDED.description, visibility = EXCLUDED.visibility, "
        " workplace = EXCLUDED.workplace, "
        " delegation_level = EXCLUDED.delegation_level, status = EXCLUDED.status, "
        " owner_role = EXCLUDED.owner_role, version = EXCLUDED.version, "
        " risk_level = EXCLUDED.risk_level, updated_at = NOW()",
        (worker_id, tenant_id, worker.get("display_name") or "",
         worker.get("description") or "", worker.get("visibility") or "tenant",
         worker.get("workplace") or "cluster",
         int(worker.get("delegation_level") or 1),
         worker.get("status") or "active", worker.get("owner_role") or "",
         worker.get("version") or "1.0.0", worker.get("risk_level") or "normal"),
    )
    return worker_id


def _server_base_url(server: dict) -> str:
    """The pack's ``base_url``, except a ``transport='aegis'`` server when
    ``AGENTOS_MCP_AEGIS_BASE_URL`` is set: then ``<base>/mcp/<server_key>`` (spec
    mcp-aegis-inside R-6 — kind keeps the pack's mock URL, CI/prod point at aegis)."""
    from services.api.config_integrations import get_mcp_aegis_base_url

    aegis = get_mcp_aegis_base_url() if server.get("transport") == "aegis" else None
    return f"{aegis}/mcp/{server['server_key']}" if aegis else str(server["base_url"])


def _seed_servers(store, conn, pack: dict, tenant_id: str) -> tuple[int, int]:
    servers = pack.get("mcp_servers") or []
    tool_count = 0
    for server in servers:
        server_key = str(server["server_key"])
        store._exec(
            conn,
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, "
            " base_url, token_strategy, delegation_level, allow_tools, timeout_s, "
            " transport, enabled, updated_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,TRUE,'seed') "
            "ON CONFLICT (tenant_id, server_key) DO UPDATE SET "
            " display_name = EXCLUDED.display_name, base_url = EXCLUDED.base_url, "
            " token_strategy = EXCLUDED.token_strategy, "
            " delegation_level = EXCLUDED.delegation_level, "
            " allow_tools = EXCLUDED.allow_tools, timeout_s = EXCLUDED.timeout_s, "
            " transport = EXCLUDED.transport, "
            " enabled = TRUE, updated_by = 'seed', updated_at = NOW()",
            (f"mcps_{uuid4().hex[:12]}", tenant_id, server_key,
             server.get("display_name") or "", _server_base_url(server),
             server.get("token_strategy") or "user",
             server.get("delegation_level") or "L3",
             store._json(server.get("allow_tools")) if server.get("allow_tools")
             is not None else None,
             int(server.get("timeout_s") or 30), server.get("transport")),
        )
        for tool in server.get("tools") or []:
            _seed_tool(store, conn, tenant_id, server_key, tool)
            tool_count += 1
    return len(servers), tool_count


def _seed_tool(store, conn, tenant_id: str, server_key: str, tool: dict) -> None:
    input_schema = tool.get("input_schema")
    output_schema = tool.get("output_schema")
    if not isinstance(input_schema, dict) or not input_schema:
        # An empty input_schema would make the hub's validation vacuous, so a
        # tool without one is never installed.
        raise PackValidationError(
            f"tool {server_key}.{tool.get('name')} has no input_schema")
    if not isinstance(output_schema, dict) or not output_schema:
        raise PackValidationError(
            f"tool {server_key}.{tool.get('name')} has no output_schema")
    schemas = json.dumps([input_schema, output_schema], sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False)
    store._exec(
        conn,
        "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
        " description, input_schema, output_schema, effects, delegation_level, "
        " idempotency, enabled, schema_hash, updated_by) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,TRUE,?,'seed') "
        "ON CONFLICT (tenant_id, server_key, tool_name) DO UPDATE SET "
        " description = EXCLUDED.description, "
        " input_schema = EXCLUDED.input_schema, "
        " output_schema = EXCLUDED.output_schema, effects = EXCLUDED.effects, "
        " delegation_level = EXCLUDED.delegation_level, "
        " idempotency = EXCLUDED.idempotency, enabled = TRUE, "
        " schema_hash = EXCLUDED.schema_hash, updated_by = 'seed', "
        " updated_at = NOW()",
        (f"mcpt_{uuid4().hex[:12]}", tenant_id, server_key, str(tool["name"]),
         tool.get("description") or "", store._json(input_schema),
         store._json(output_schema), tool.get("effects") or "read",
         tool.get("delegation_level") or "L3",
         tool.get("idempotency") or "run_step",
         hashlib.sha256(schemas.encode("utf-8")).hexdigest()),
    )


def _seed_manager_overrides(store, conn, pack: dict, tenant_id: str) -> int:
    rows = pack.get("manager_overrides") or []
    for row in rows:
        store._exec(
            conn,
            "INSERT INTO user_manager_override (id, tenant_id, user_username, "
            " manager_username, manager_email, manager_display_name, enabled, "
            " updated_by) "
            "VALUES (?,?,?,?,?,?,TRUE,'seed') "
            "ON CONFLICT (tenant_id, user_username) DO UPDATE SET "
            " manager_username = EXCLUDED.manager_username, "
            " manager_email = EXCLUDED.manager_email, "
            " manager_display_name = EXCLUDED.manager_display_name, "
            " enabled = TRUE, updated_by = 'seed', updated_at = NOW()",
            (f"umo_{uuid4().hex[:12]}", tenant_id, str(row["user_username"]),
             str(row["manager_username"]), row.get("manager_email"),
             row.get("manager_display_name")),
        )
    return len(rows)


def _seed_workflow(store, conn, pack: dict, tenant_id: str, worker_id: str) -> str:
    workflow = pack["workflow"]
    definition = published_definition(pack)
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

    store._exec(
        conn,
        "INSERT INTO workflows (id, tenant_id, name, description, domain, "
        " worker_id, visibility, status, version, owner_role, definition_json, "
        " created_by, published_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,'seed',NOW()) "
        "ON CONFLICT (id) DO UPDATE SET "
        " tenant_id = EXCLUDED.tenant_id, name = EXCLUDED.name, "
        " description = EXCLUDED.description, domain = EXCLUDED.domain, "
        " worker_id = EXCLUDED.worker_id, visibility = EXCLUDED.visibility, "
        " status = EXCLUDED.status, version = EXCLUDED.version, "
        " owner_role = EXCLUDED.owner_role, "
        " definition_json = EXCLUDED.definition_json, updated_at = NOW()",
        (wf_id, tenant_id, workflow.get("name") or wf_id,
         workflow.get("description") or "", workflow.get("domain") or "",
         worker_id, workflow.get("visibility") or "tenant",
         workflow.get("status") or "published", version,
         workflow.get("owner_role") or "", store._json(definition)),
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
            tenant_id=tenant_id, version=version,
        )["version_id"]
    else:
        version_id = str(existing["id"])
    store._exec(
        conn, "UPDATE workflows SET current_version_id = ? WHERE id = ?",
        (version_id, wf_id))
    return wf_id


def seed_worker_pack(store, pack: dict | str, *, tenant_id: str | None = None) -> dict:
    """Install ``pack`` (a loaded document, a pack id, or a path). Idempotent.

    ``tenant_id`` overrides the pack's own, so one pack installs into several
    tenants without being copied. Returns a summary of what was written.

    Writes inside ONE transaction: a half-installed pack (tools without a server,
    a process whose worker is missing) would be a broken registry that fails at
    run time, so it either all lands or none of it does.
    """
    document = pack if isinstance(pack, dict) else load_pack(pack)
    if isinstance(pack, dict):
        _validate_worker_name(document, "<in-memory dict>")  # a dict arrives unvalidated
        _validate_workflow(document)
    tenant = tenant_id or document.get("tenant_id")
    if not tenant:
        raise PackValidationError(
            f"pack {document.get('pack_id')!r} has no tenant_id and none was given")

    with store._conn() as conn:
        worker_id = _seed_worker(store, conn, document, tenant)
        server_count, tool_count = _seed_servers(store, conn, document, tenant)
        manager_count = _seed_manager_overrides(store, conn, document, tenant)
        workflow_id = _seed_workflow(store, conn, document, tenant, worker_id)
        conn.commit()

    summary = {
        "pack_id": document["pack_id"],
        "pack_version": document["pack_version"],
        "tenant_id": tenant,
        "worker_id": worker_id,
        "workflow_id": workflow_id,
        "mcp_servers": server_count,
        "mcp_server_tools": tool_count,
        "manager_overrides": manager_count,
    }
    logger.info("seeded workforce pack %s", summary)
    return summary


def available_packs() -> tuple[str, ...]:
    """Pack ids shipped in ``packs/`` (sorted, stable)."""
    return tuple(sorted(p.stem for p in PACK_DIR.glob("*.json")))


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
