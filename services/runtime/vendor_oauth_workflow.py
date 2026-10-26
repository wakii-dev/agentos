"""Workflows of the external-zone calls the api may not make itself (spec
mcp-external-gateway AD-ORCH-1, R-4).

R-4 keeps every api pod off the external MCP gateway: only worker pods reach it. So a
vendor "Kết nối" step (authorize URL, code exchange, disconnect) and the external catalog
refresh run as ONE worker activity each, started by the api and awaited
(``services/api/_vendor_oauth_dispatch.py``). The vendor token refresh runs on its own
schedule in the worker (``VendorRefreshWorkflow``).

Determinism: no clock, no randomness, no I/O; activities are referenced BY NAME so the
sandbox never imports the activity module (same rule as ``kb_sync_workflow``);
``test_ext_t10_oauth_worker`` pins the literals to the registered names.

Nothing secret crosses these workflows: the op payload carries ids, a state, a label and
a consent version; the result carries connection METADATA. Tokens and codes move only
between the vault and the gateway inside the activity.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

#: Registered names (``services.runtime.tools.vendor_oauth_worker``).
OP_ACTIVITY = "vendor_oauth_op"
REFRESH_ACTIVITY = "vendor_oauth_refresh_tick"
OP_WORKFLOW = "VendorOAuthOpWorkflow"
REFRESH_WORKFLOW = "VendorRefreshWorkflow"
TASK_QUEUE = "agentos-default"
#: The refusal type of every flow step that must not be repeated.
REFUSED_TYPE = "VendorOAuthRefused"

#: ONE attempt: a code exchange or a vendor revoke is not repeatable (a code is single-
#: use; the state is consumed on the first try), and a refusal is final.
OP_RETRY = RetryPolicy(maximum_attempts=1, non_retryable_error_types=[REFUSED_TYPE])
OP_TIMEOUT = timedelta(seconds=45)
#: The refresh tick isolates rows itself; a crashed tick is simply the next tick.
REFRESH_RETRY = RetryPolicy(maximum_attempts=1)
REFRESH_TIMEOUT = timedelta(minutes=5)


@workflow.defn(name=OP_WORKFLOW)
class VendorOAuthOpWorkflow:
    """One external-zone step for the api: ``{op, tenant_id, …}`` → metadata."""

    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await workflow.execute_activity(
            OP_ACTIVITY, payload, start_to_close_timeout=OP_TIMEOUT, retry_policy=OP_RETRY)


@workflow.defn(name=REFRESH_WORKFLOW)
class VendorRefreshWorkflow:
    """One refresh tick (fired every few minutes by its Schedule)."""

    @workflow.run
    async def run(self) -> dict[str, Any]:
        return await workflow.execute_activity(
            REFRESH_ACTIVITY, start_to_close_timeout=REFRESH_TIMEOUT,
            retry_policy=REFRESH_RETRY)


VENDOR_OAUTH_WORKFLOWS = [VendorOAuthOpWorkflow, VendorRefreshWorkflow]

__all__ = ["OP_ACTIVITY", "OP_WORKFLOW", "REFRESH_ACTIVITY", "REFRESH_WORKFLOW",
           "REFUSED_TYPE", "TASK_QUEUE", "VENDOR_OAUTH_WORKFLOWS", "VendorOAuthOpWorkflow",
           "VendorRefreshWorkflow"]
