"""Canonical execution adapter for ER-3 resolution activities.

The persistence repository is injected through a narrow protocol.  It owns row
locking, immutable attempt writes, correction decryption/overlay and the final
all-or-none projection publication transaction.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Mapping, Protocol

from temporalio.exceptions import ApplicationError

from .resolution_dag import plan_scoped_closure

logger = logging.getLogger("agentos.resolution.backend")


class ResolutionRepository(Protocol):
    def load_plan_seed(self, resolution_id: str) -> Mapping[str, Any]: ...
    def start_attempt(self, resolution_id: str, step_id: str) -> Mapping[str, Any]: ...
    def complete_attempt(self, resolution_id: str, step_id: str, attempt: int,
                         outputs: Mapping[str, Any]) -> None: ...
    def fail_attempt(self, resolution_id: str, step_id: str, attempt: int,
                     error_code: str) -> None: ...
    def stage_step_projection(self, resolution_id: str, step_id: str, attempt: int,
                              operations: tuple[dict[str, Any], ...],
                              op_outputs: Mapping[str, Any]) -> None: ...
    def load_step_corrections(self, resolution_id: str, step_id: str) -> list[dict[str, Any]]: ...
    def publish(self, resolution_id: str, outputs: Mapping[str, Any]) -> Mapping[str, Any]: ...
    def fail_resolution(self, resolution_id: str, error_code: str) -> Mapping[str, Any] | None: ...


class CanonicalResolutionBackend:
    def __init__(self, repository: ResolutionRepository, store: Any) -> None:
        self.repository = repository
        self.store = store

    def load_plan(self, resolution_id: str) -> dict[str, Any]:
        seed = dict(self.repository.load_plan_seed(resolution_id))
        plan = plan_scoped_closure(
            seed["workflow_definition"], seed["producing_step_ids"]
        )
        snapshot_variables = dict(seed.get("snapshot_variables") or {})
        # Decrypted corrections must never cross the activity boundary into
        # Temporal history. They are loaded only inside execute_step below.
        snapshot_variables.pop("_unverified_corrections", None)
        self._audit(seed, resolution_id, "running")
        return {
            "steps": [dict(step) for step in plan.steps],
            "dependencies": {key: list(value) for key, value in plan.dependencies.items()},
            "snapshot_variables": snapshot_variables,
            "max_attempts": int(seed.get("max_attempts") or 3),
            "max_concurrency": int(seed.get("max_concurrency") or 1),
        }

    async def execute_step(
        self, resolution_id: str, step: dict[str, Any], variables: dict[str, Any]
    ) -> dict[str, Any]:
        step_id = str(step.get("id") or "")
        if step.get("type") != "ai_generated" or step.get("risky_action"):
            raise ApplicationError(
                "unsupported step in resolution closure",
                type="UnsupportedResolutionStep", non_retryable=True,
            )
        attempt_row = dict(self.repository.start_attempt(resolution_id, step_id))
        attempt = int(attempt_row["attempt"])
        started = time.perf_counter()
        try:
            # Reuse the same fail-loud input resolver and interpreter entrypoint as
            # the production RunWorkflow. Persistence is disabled here because the
            # resolution repository owns revision-aware immutable attempts and must
            # not overwrite the original run_steps/ER-2 projection rows.
            from .workflow import _resolve
            from .specs.run_skill_spec_exec import execute_skill_spec_step_detailed

            from .activities.table_cells import blackboard_with_table_cells
            resolved = _resolve(step.get("inputs") or {},
                                await blackboard_with_table_cells(step, variables), fail_loud=True)
            detailed = await execute_skill_spec_step_detailed(
                (step.get("config") or {}).get("skill_spec"), resolved,
                run_id=str(attempt_row["run_id"]),
                step_id=f"{resolution_id}:{step_id}", attempt=attempt,
                store=self.store, workspace=Path(str(attempt_row["workspace"])),
                tenant_id=str(attempt_row["tenant_id"]),
                fetch=(step.get("config") or {}).get("fetch") or {},
                persist=False,
            )
            from .resolution_corrections import apply_step_corrections
            correction_result = apply_step_corrections(
                step_id=step_id, outputs=detailed.outputs,
                op_outputs=detailed.op_outputs, operations=detailed.operations,
                corrections=self.repository.load_step_corrections(resolution_id, step_id),
            )
            self.repository.stage_step_projection(
                resolution_id, step_id, attempt,
                detailed.operations, correction_result.op_outputs,
            )
            public = {key: value for key, value in correction_result.outputs.items()
                      if key not in {"_trace", "_inputs"}}
            self.repository.complete_attempt(
                resolution_id, step_id, attempt, public
            )
            from .resolution_metrics import STEP_SECONDS
            STEP_SECONDS.labels(outcome="succeeded").observe(time.perf_counter() - started)
            return public
        except Exception as exc:
            self.repository.fail_attempt(
                resolution_id, step_id, attempt, type(exc).__name__
            )
            from .resolution_metrics import STEP_SECONDS
            STEP_SECONDS.labels(outcome="failed").observe(time.perf_counter() - started)
            raise

    def publish(self, resolution_id: str, outputs: dict[str, Any]) -> None:
        scope = self.repository.publish(resolution_id, outputs)
        self._audit(scope, resolution_id, "resolved")

    def fail_resolution(self, resolution_id: str, error_code: str) -> None:
        scope = self.repository.fail_resolution(resolution_id, error_code)
        if scope:
            self._audit(scope, resolution_id, "failed", error_code=error_code)

    def _audit(self, scope: Mapping[str, Any], resolution_id: str, status: str,
               *, error_code: str | None = None) -> None:
        from .resolution_metrics import lifecycle
        lifecycle(status)
        payload = {"resolution_id": resolution_id, "status": status}
        if error_code:
            payload["error_code"] = error_code
        try:
            self.store.audit(
                run_id=scope.get("run_id"), tenant_id=str(scope.get("tenant_id") or ""),
                actor=None, event_type=f"resolution.{status}", payload=payload,
            )
        except Exception as exc:  # noqa: BLE001 - lifecycle remains authoritative
            logger.warning("resolution lifecycle audit failed: %s", type(exc).__name__)
