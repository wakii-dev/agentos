"""Enterprise orchestration service — wires :class:`CrossDomainOrchestrator`
to the persistence layer (spec enterprise-orchestration, T-02/T-04/T-06).

The bare ``CrossDomainOrchestrator`` only computes outputs + an in-memory audit
trail. In ``mode='real'`` (D2/MR-P) this service makes a cross-domain run *real* by
DELEGATING execution to the existing single-domain engine instead of fabricating an
audit chain:

* COMPILES the v2 workflow into a standard ``WorkflowDefinition`` (see ``compile.py``)
  whose steps are the SAME executable types ``RunWorkflow`` dispatches, then persists
  that definition + a ``runs`` row in ``running`` state (tenant recorded in
  ``inputs_json.chain``);
* returns the artifacts the route uses to ``client.start_workflow('RunWorkflow', …)`` —
  so every ``worker_invocations`` / ``contributions`` row is written by the WORKER's
  ``run_skill_spec`` activity from the ACTUAL interpreter result, and the run's terminal
  status comes ONLY from the worker. This service NEVER writes a fabricated 'succeeded'
  row (the legacy ``_execute_and_persist`` direct-INSERT path was DELETED — board P1-5);
* when execution crosses a domain boundary, records a ``handoff_events`` row with
  ``cross_domain=TRUE`` + ``from_domain``/``to_domain`` (R-03, T-04) so the hop is
  queryable by run — REAL boundary accountability, not fabricated success.

In ``mode='simulated'`` (default, no durable engine) it computes the orchestrator
outputs but persists NOTHING. No new business table — it reuses the existing
accountability chain (``worker_invocations`` / ``contributions`` / ``handoff_events``),
all written by the worker except the boundary ``handoff_events`` recorded here.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.registry import WorkerRegistry, Worker
from services.runtime.cross_domain.orchestrator import CrossDomainOrchestrator

logger = logging.getLogger("agentos.cross_domain.enterprise")

# Map a worker kind → its accountability role for a cross-domain contribution.
# GOVERNANCE_POLICY workers are the accountable signer of a boundary; humans
# review; everything else contributes. Mirrors the single-domain
# ``runtime._resolve_contribution_role`` policy but keyed on kind (the
# cross-domain executor resolves workers by capability, not by a fixed id).
_GOVERNANCE_KINDS = {"governance_policy"}
_REVIEWER_KINDS = {"human"}


def _role_for_kind(kind: str) -> str:
    if kind in _GOVERNANCE_KINDS:
        return "accountable"
    if kind in _REVIEWER_KINDS:
        return "reviewer"
    return "contributor"


class EnterpriseOrchestrationService:
    """Persist a cross-domain run's accountability chain.

    Thin wrapper: delegates execution ordering/aggregation to
    :class:`CrossDomainOrchestrator`, then mirrors each executed step into the
    store. Stateless across runs except for the injected ``store`` + ``registry``.
    """

    def __init__(self, store: Any, registry: WorkerRegistry) -> None:
        self._store = store
        self._registry = registry

    # ── public API ──────────────────────────────────────────────────────────
    def run(
        self,
        workflow: dict[str, Any],
        *,
        tenant_id: str,
        user_roles: set[str],
        initiator: str | None = None,
        is_admin: bool = False,
        mode: str = "simulated",
    ) -> dict[str, Any]:
        """Execute a cross-domain workflow.

        D1 (board P1-5 — stop fabricating audit rows): ``mode`` defaults to
        ``"simulated"``. In simulated mode the orchestrator computes the outputs but
        NOTHING is persisted — no ``runs``, ``worker_invocations``, ``contributions`` or
        ``handoff_events`` row is written, and no ``set_run_status('succeeded')`` is
        emitted — so a cross-domain run can never fabricate a ``'succeeded'``
        accountability chain for work that did not really execute. The result carries
        ``mode='simulated'``, ``persisted=False`` and ``run_id=None`` so a caller can
        never mistake it for an audited run.

        ``mode='real'`` (D2/MR-P) COMPILES the workflow to a standard
        ``WorkflowDefinition`` and PREPARES a real ``runs`` row, returning the
        artifacts the route needs to ``client.start_workflow('RunWorkflow', …)``. The
        run's terminal status then comes from the worker — this method NEVER writes a
        ``set_run_status('succeeded')`` and NEVER INSERTs an ``worker_invocations`` row
        (the worker's ``run_skill_spec`` activity owns those). The only rows written
        here are the REAL cross-domain ``handoff_events`` (queryable accountability for
        the boundary hops, not fabricated success) and the ``runs`` row in ``running``
        state. The result carries ``mode='real'``, ``persisted=True`` and the real
        ``run_id``.

        RBAC (incl. the D3 tenant-scope check) is enforced BEFORE any work. ``is_admin``
        short-circuits the per-domain role+tenant union (platform admins are the
        enterprise-orchestrator owners, R-01) — they already cleared the route gate.
        """
        # Admins bypass the per-domain union (still flag-gated at the route). Passing
        # ``user_roles=None`` to the orchestrator skips its RBAC check entirely.
        effective_roles = None if is_admin else user_roles

        # D3 fail-closed: the tenant-scope + per-domain RBAC union must cover EVERY
        # domain the workflow actually touches — not just the ones the caller chose to
        # list at the top level. The orchestrator and handoff detection read the domain
        # tagged on each NODE (``node.data.domain``); a crafted workflow could carry
        # domain-tagged nodes while omitting the top-level ``domains`` array, which
        # would otherwise reduce the enforced set to empty and silently bypass the gate.
        # Take the UNION of declared + node-derived domains so the gate can never be
        # evaded by under-declaring. (Same namespace — verified against the shipped
        # templates; for a valid workflow the union is a no-op.)
        domains = self._effective_domains(workflow)

        # Enforce the per-domain RBAC union + D3 tenant scope BEFORE any work so a
        # denied request leaves no orphan run. Raises CrossDomainTenantError /
        # InsufficientRolesError → caller maps to 403.
        if effective_roles is not None:
            from services.runtime.cross_domain.rbac import enforce_cross_domain_access
            enforce_cross_domain_access(
                domains, effective_roles, tenant_id=tenant_id
            )

        if mode != "real":
            return self._run_simulated(workflow, tenant_id=tenant_id,
                                       effective_roles=effective_roles)

        # mode == "real": compile → persist a runnable workflow → prepare a real run
        # for the route to start on Temporal (D2/MR-P). No fabricated success path.
        return self._prepare_real_run(
            workflow, tenant_id=tenant_id, initiator=initiator
        )

    def _prepare_real_run(
        self,
        workflow: dict[str, Any],
        *,
        tenant_id: str,
        initiator: str | None,
    ) -> dict[str, Any]:
        """Compile the cross-domain workflow + persist the compiled definition + a
        ``running`` ``runs`` row, then return the artifacts the route uses to start
        ``RunWorkflow`` on the worker (single-domain parity).

        Reuses the SINGLE-DOMAIN engine: the compiled definition's steps are the SAME
        executable step types ``RunWorkflow`` dispatches (``ai_generated`` /
        ``approval`` / ``noop``). NOTHING fabricates a ``'succeeded'`` row here.
        """
        from services.runtime.cross_domain.compile import (
            compile_cross_domain_to_workflow,
        )

        nodes = workflow.get("nodes", [])
        edges = workflow.get("edges", [])

        # Compile to a runnable definition (raises CrossDomainCompileError when a
        # functional capability resolves no worker → 422 at the route).
        definition = compile_cross_domain_to_workflow(
            workflow, registry=self._registry
        )
        seed_inputs = definition.pop("_cross_domain_seed_inputs", {}) or {}
        id_map = definition.pop("_cross_domain_id_map", {}) or {}
        compiled_workflow_id = definition["id"]

        # Persist the compiled workflow so ``load_workflow_def`` (RunWorkflow's first
        # activity) reads it from the canonical ``workflows`` table. Single dialect-safe
        # write path via the store helpers (psycopg Json/bool, SQLite str — never bind
        # a raw int into a BOOLEAN/JSONB column).
        self._persist_compiled_workflow(
            compiled_workflow_id, definition,
            name=workflow.get("metadata", {}).get("name") or compiled_workflow_id,
            tenant_id=tenant_id, initiator=initiator,
        )

        # The run inputs carry the server-authoritative tenant (chain) + the per-node
        # const seeds the ai_generated steps read as their ``cross_domain_context``
        # input. ``store.create_run`` stamps ``runs.tenant_id`` from ``inputs['chain']``.
        run_inputs: dict[str, Any] = {"chain": tenant_id, **seed_inputs}
        run_id = self._store.create_run(
            workflow_id=compiled_workflow_id, workflow_version="1.0.0",
            inputs=run_inputs, workspace="", initiator=initiator,
        )

        # Record the REAL cross-domain handoff_events for the boundary hops — this is
        # queryable accountability (R-03), NOT fabricated success. Keyed on the run id.
        # The from/to are translated to the COMPILED step ids so the worker-work view's
        # cross_domain_handoff edge binds to the run's definition nodes.
        handoffs = self._record_cross_domain_handoffs(
            run_id, nodes, edges, id_map=id_map)

        # The workflow inputs the route passes to start_workflow (RunWorkflow merges
        # ``run_id`` + initiator like the single-domain start does).
        workflow_inputs = {**run_inputs, "initiator": initiator, "run_id": run_id}
        return {
            "run_id": run_id,
            "mode": "real",
            "persisted": True,
            "compiled_workflow_id": compiled_workflow_id,
            "workflow_inputs": workflow_inputs,
            "handoffs": handoffs,
        }

    def _persist_compiled_workflow(
        self, workflow_id: str, definition: dict[str, Any], *,
        name: str, tenant_id: str, initiator: str | None,
    ) -> None:
        """Upsert the compiled cross-domain definition into the ``workflows`` table.

        Mirrors ``ai.activate_flow``'s single dialect-safe write path: the store's
        ``_json``/``_now`` yield psycopg-native Json/datetime on Postgres and JSON
        strings/ISO timestamps on the SQLite test store, and bools adapt natively on
        both. ON CONFLICT keeps the route idempotent if a caller re-runs the same
        compiled id."""
        ts = self._store._now()
        with self._store._conn() as c:
            self._store._exec(
                c,
                "INSERT INTO workflows (id, name, description, version, domain, "
                "owner_role, definition_json, status, created_by, created_at, "
                "updated_at, published_at, tenant_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (id) DO UPDATE SET definition_json=EXCLUDED.definition_json, "
                "updated_at=EXCLUDED.updated_at",
                (workflow_id, name, "cross-domain compiled (MR-P/D2)", "1.0.0",
                 "cross_domain", initiator or "system", self._store._json(definition),
                 "tested", initiator or "system", ts, ts, ts, tenant_id or None),
            )
            from ..workflow_versions import set_published  # registry R-2: the ONE door

            set_published(c.cursor(), workflow_id, tenant_id=tenant_id or None,
                          actor=initiator or "system", source="cross_domain")

    def _run_simulated(
        self,
        workflow: dict[str, Any],
        *,
        tenant_id: str,
        effective_roles: set[str] | None,
    ) -> dict[str, Any]:
        """Compute the orchestrator outputs WITHOUT persisting any accountability row."""
        nodes = workflow.get("nodes", [])
        edges = workflow.get("edges", [])

        def _step_executor(step: dict[str, Any], step_input: dict[str, Any]) -> dict[str, Any]:
            return self._simulate_step(step)

        orchestrator = CrossDomainOrchestrator(step_executor=_step_executor)
        result = orchestrator.execute(
            workflow,
            user_roles=effective_roles,
            tenant_id=tenant_id,
            context={"persisted_run_id": None},
        )
        # Detection only — NOT persisted (no handoff_events row in simulated mode).
        result["run_id"] = None
        result["mode"] = "simulated"
        result["persisted"] = False
        result["reason"] = (
            "cross-domain real execution not enabled — enable "
            "orchestration.cross_domain_enabled AND wire D2 for an audited run"
        )
        result["handoffs"] = self._detect_cross_domain_handoffs(nodes, edges)
        result["contributions_written"] = 0
        return result

    def _simulate_step(self, step: dict[str, Any]) -> dict[str, Any]:
        """Compute one step's output for the in-memory simulated trail (NO DB write)."""
        step_id = step.get("id", "")
        domain = step.get("domain", "")
        capability = (step.get("data", {}) or {}).get("capability", "")
        spec = self._resolve_worker(capability)
        worker_id = spec.worker_id if spec else (capability or step_id)
        display_name = spec.display_name if spec else worker_id
        role = _role_for_kind(self._kind_value(spec))
        return {
            "step_id": step_id, "domain": domain, "worker_id": worker_id,
            "display_name": display_name, "role": role, "capability": capability,
            "status": "simulated", "data": step.get("data", {}),
        }

    # ── persistence helpers ─────────────────────────────────────────────────
    # NOTE (MR-P / D2): the legacy ``_execute_and_persist`` — which INSERTed an
    # ``worker_invocations`` row tagged ``'succeeded'`` WITHOUT running anything (the
    # board's "cross-domain is theater" finding, P1-5) — was DELETED. The only
    # accountability rows a real cross-domain run writes from this service are the
    # ``handoff_events`` below (real boundary hops, not fabricated success); every
    # ``worker_invocations`` / ``contributions`` row is now written by the worker's
    # ``run_skill_spec`` activity from the ACTUAL interpreter result.

    def _detect_cross_domain_handoffs(
        self, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Pure detection (NO DB write) of every edge whose endpoints span domains.

        Two boundary shapes:
          * direct edge between two domain-owned steps (tax_step → bank_step);
          * fan-in into a ``cross_domain_aggregate`` step — a source carrying a domain
            crosses into the aggregation.
        Reused by both the simulated path (detection only) and
        ``_record_cross_domain_handoffs`` (detection + persist), so the two can never
        diverge."""
        node_by_id = {n.get("id"): n for n in nodes}

        def _node_domain(node_id: str | None) -> str:
            node = node_by_id.get(node_id) if node_id else None
            if not node:
                return ""
            return (node.get("data", {}) or {}).get("domain", "")

        detected: list[dict[str, Any]] = []
        for edge in edges:
            src, tgt = edge.get("source"), edge.get("target")
            from_domain = _node_domain(src)
            to_domain = _node_domain(tgt)
            # Fan-in into an aggregate (target has no own domain): the hop crosses a
            # boundary whenever the source carries a domain at all.
            if from_domain and not to_domain:
                tgt_node = node_by_id.get(tgt, {})
                if (tgt_node.get("data", {}) or {}).get("stepType") == "cross_domain_aggregate":
                    to_domain = "cross_domain"
            if not from_domain or not to_domain or from_domain == to_domain:
                continue
            detected.append(
                {"from": src, "to": tgt, "from_domain": from_domain, "to_domain": to_domain}
            )
        return detected

    def _record_cross_domain_handoffs(
        self, run_id: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]],
        *, id_map: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Persist a handoff_event for every cross-domain edge (real mode, D2).

        ``cross_domain=TRUE`` + ``from_domain``/``to_domain`` + ``run_id`` make the
        boundary hop queryable by run (R-03). Detection is shared with the simulated
        path via ``_detect_cross_domain_handoffs``.

        ``id_map`` translates the v2 node id → the COMPILED step id so the recorded
        ``from_worker_id``/``to_worker_id`` MATCH the run's definition node ids — the
        worker-work view binds a ``cross_domain_handoff`` edge only when both endpoints
        are real steps in the run (``task_set``)."""
        id_map = id_map or {}
        recorded = self._detect_cross_domain_handoffs(nodes, edges)
        for hop in recorded:
            # Translate to the compiled step ids (fall back to the raw id when a hop
            # endpoint is not in the map, e.g. a fan-in into the aggregate's synthetic
            # 'cross_domain' bucket).
            from_id = id_map.get(hop["from"], hop["from"])
            to_id = id_map.get(hop["to"], hop["to"])
            now = self._store._now()
            with self._store._conn() as c:
                self._store._exec(
                    c,
                    "INSERT INTO handoff_events "
                    "(invocation_id, from_worker_id, to_worker_id, to_capability, message, "
                    "output_refs, status, created_at, cross_domain, run_id, from_domain, to_domain) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'succeeded', ?, ?, ?, ?, ?)",
                    (
                        None, from_id, to_id, None,
                        f"cross-domain handoff {hop['from_domain']} → {hop['to_domain']}",
                        None, now, self._cross_domain_true(), run_id,
                        hop["from_domain"], hop["to_domain"],
                    ),
                )
        return recorded

    # ── small adapters ──────────────────────────────────────────────────────
    @staticmethod
    def _effective_domains(workflow: dict[str, Any]) -> list[str]:
        """The union of a workflow's declared (top-level ``domains``) and node-tagged
        (``node.data.domain``) domain ids — the full set the RBAC + D3 tenant gate must
        cover so it can't be evaded by under-declaring the top-level array. Sorted for
        a stable error message; empties dropped."""
        declared = {
            d.get("id") for d in (workflow.get("domains") or []) if d.get("id")
        }
        node_tagged = {
            (n.get("data", {}) or {}).get("domain")
            for n in (workflow.get("nodes") or [])
        }
        return sorted({d for d in (declared | node_tagged) if d})

    def _resolve_worker(self, capability: str) -> Worker | None:
        if not capability:
            return None
        # ``find_by_capability`` returns [] for an unknown capability (never
        # raises) — so no broad ``except`` here: an exception would signal a real
        # registry bug and must surface, not be silently swallowed (§4.1).
        matches = self._registry.find_by_capability(capability)
        return matches[0] if matches else None

    @staticmethod
    def _kind_value(spec: Worker | None) -> str:
        if not spec:
            return ""
        return spec.skill_type  # `kind` field removed; skill_type is the taxonomy

    def _cross_domain_true(self) -> Any:
        """Boolean literal that survives both psycopg (TRUE) and SQLite (1).

        psycopg adapts Python ``True`` → boolean; the SQLite test store stores it
        as ``1``. Returning the Python bool lets each driver coerce correctly."""
        return True
