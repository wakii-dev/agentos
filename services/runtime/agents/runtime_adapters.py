"""Adapter implementations for AgentRuntime dispatch (plan §4E step 6).

Each adapter translates the unified (spec, ctx, inputs) → dict contract
into the specific execution mechanism (activity function, class handler,
LangGraph, human task, external HTTP, composite graph).
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from services.runtime.agents.registry import AgentSpec


@runtime_checkable
class AgentHandler(Protocol):
    """Protocol for adapter implementations."""

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]: ...


class ActivityAdapter:
    """Dispatches to Temporal activity functions."""

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        from services.runtime.activities import REGISTRY

        activity_name = inputs.get("_activity_name") or spec.agent_id
        fn = REGISTRY.get(activity_name)
        if fn is None:
            raise RuntimeError(f"Activity '{activity_name}' not found in REGISTRY")
        store = inputs.get("_store")
        result = await fn(
            {"workspace": ctx.workspace, "run_id": ctx.run_id, "task_id": ctx.task_id,
             "inputs": inputs,
             "initiator": ctx.initiator, "store": store,
             "vars": {"chain": ctx.tenant_id}},
            **{k: v for k, v in inputs.items() if not k.startswith("_")},
        )
        return result if isinstance(result, dict) else {}


class ClassAdapter:
    """Dispatches to a class-based agent handler."""

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        handler_cls = inputs.get("_handler_class")
        if handler_cls is None:
            raise RuntimeError("ClassAdapter requires '_handler_class' in inputs")
        handler = handler_cls()
        return await handler.execute(spec, ctx, inputs)


class LanggraphAdapter:
    """Dispatches to a LangGraph compiled graph."""

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        graph = inputs.get("_graph")
        if graph is None:
            raise RuntimeError("LanggraphAdapter requires '_graph' in inputs")
        result = await graph.ainvoke(inputs)
        return result if isinstance(result, dict) else {}


class HumanTaskAdapter:
    """Creates an approval request and returns waiting status."""

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        return {"_awaiting_human": True, "approver_role": spec.owner_role}


class ExternalServiceAdapter:
    """Dispatches to an external HTTP service."""

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        url = inputs.get("_service_url")
        if url is None:
            raise RuntimeError("ExternalServiceAdapter requires '_service_url'")
        return {"_external_call": url}


class CompositeGraphAdapter:
    """Dispatches to a Temporal child workflow (composite agent).

    Per ambiguity C5: no Finance use-case needs this yet.
    """

    async def execute(
        self, spec: AgentSpec, ctx: Any, inputs: dict[str, Any]
    ) -> dict[str, Any]:
        raise NotImplementedError(
            "CompositeGraphAdapter not implemented — no Finance use-case (C5)"
        )


# ── Adapter Registry ────────────────────────────────────────────────────────

ADAPTER_REGISTRY: dict[str, AgentHandler] = {
    "activity": ActivityAdapter(),
    "class": ClassAdapter(),
    "langgraph": LanggraphAdapter(),
    "human_task": HumanTaskAdapter(),
    "external_service": ExternalServiceAdapter(),
    "composite_graph": CompositeGraphAdapter(),
}
