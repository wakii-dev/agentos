"""Durable ER-3 scoped-resolution workflow and persistence contracts."""
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any, Protocol

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError


class ResolutionBackend(Protocol):
    def load_plan(self, resolution_id: str) -> dict[str, Any]: ...
    async def execute_step(self, resolution_id: str, step: dict[str, Any],
                           variables: dict[str, Any]) -> dict[str, Any]: ...
    def publish(self, resolution_id: str, outputs: dict[str, Any]) -> None: ...
    def fail_resolution(self, resolution_id: str, error_code: str) -> None: ...


_backend: ResolutionBackend | None = None


def configure_resolution_backend(backend: ResolutionBackend) -> None:
    global _backend
    _backend = backend


def _require_backend() -> ResolutionBackend:
    if _backend is None:
        raise RuntimeError("resolution backend is not configured")
    return _backend


@activity.defn(name="load_resolution_plan")
async def load_resolution_plan(resolution_id: str) -> dict[str, Any]:
    return _require_backend().load_plan(resolution_id)


@activity.defn(name="execute_resolution_step")
async def execute_resolution_step(payload: dict[str, Any]) -> dict[str, Any]:
    return await _require_backend().execute_step(
        payload["resolution_id"], payload["step"], payload["variables"]
    )


@activity.defn(name="publish_resolution")
async def publish_resolution(payload: dict[str, Any]) -> None:
    _require_backend().publish(payload["resolution_id"], payload["outputs"])


@activity.defn(name="fail_resolution")
async def fail_resolution(payload: dict[str, str]) -> None:
    _require_backend().fail_resolution(payload["resolution_id"], payload["error_code"])


@workflow.defn(name="ResolutionWorkflow")
class ResolutionWorkflow:
    """Execute a frozen closure and publish it only after every node succeeds."""

    @workflow.run
    async def run(self, resolution_id: str) -> dict[str, Any]:
        try:
            plan = await workflow.execute_activity(
                "load_resolution_plan", resolution_id,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(maximum_attempts=3),
            )
            steps = plan.get("steps") or []
            dependencies = plan.get("dependencies") or {}
            variables = dict(plan.get("snapshot_variables") or {})
            outputs: dict[str, Any] = {}
            remaining = [str(step["id"]) for step in steps]
            by_id = {str(step["id"]): step for step in steps}
            done: set[str] = set()
            while remaining:
                ready = [step_id for step_id in remaining
                         if all(dep in done for dep in dependencies.get(step_id, []))]
                if not ready:
                    raise ApplicationError(
                        "resolution closure has unsatisfied dependencies",
                        type="InvalidResolutionPlan", non_retryable=True,
                    )
                concurrency = max(1, int(plan.get("max_concurrency") or 1))
                for offset in range(0, len(ready), concurrency):
                    batch = ready[offset:offset + concurrency]
                    tasks = [workflow.execute_activity(
                        "execute_resolution_step",
                        {"resolution_id": resolution_id, "step": by_id[step_id],
                         "variables": variables},
                        start_to_close_timeout=timedelta(minutes=30),
                        retry_policy=RetryPolicy(
                            maximum_attempts=int(plan.get("max_attempts") or 3),
                            non_retryable_error_types=[
                                "UnsupportedResolutionStep", "InvalidResolutionInput",
                            ],
                        ),
                    ) for step_id in batch]
                    results = await asyncio.gather(*tasks)
                    # Merge in deterministic definition order, independent of completion.
                    for step_id, result in zip(batch, results):
                        outputs[step_id] = result
                        variables[step_id] = result
                        if isinstance(result, dict):
                            for key, value in result.items():
                                variables.setdefault(key, value)
                        done.add(step_id)
                        remaining.remove(step_id)
            await workflow.execute_activity(
                "publish_resolution",
                {"resolution_id": resolution_id, "outputs": outputs},
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(maximum_attempts=3),
            )
            return {"resolution_id": resolution_id, "status": "resolved"}
        except Exception as exc:
            await workflow.execute_activity(
                "fail_resolution",
                {"resolution_id": resolution_id, "error_code": type(exc).__name__},
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(maximum_attempts=3),
            )
            raise


RESOLUTION_WORKFLOWS = [ResolutionWorkflow]
RESOLUTION_ACTIVITIES = [
    load_resolution_plan, execute_resolution_step, publish_resolution, fail_resolution,
]
