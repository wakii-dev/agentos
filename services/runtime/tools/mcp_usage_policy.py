"""The token strategy of ONE skill usage, applied to a resolved tool policy (AD-S5-1).

Harness component (rules.md §0): **Governance** + **Security**. ``mcp_policy`` resolves
and caches the (tenant, server, tool) decision; WHICH credential a call presents depends
on the usage — the strategy the workflow's pack declared for that server
(``mcp_usage_strategies``), else the server default — so it is read per call here and
never cached with the policy. Split out of ``mcp_client_hub`` (§6.2 size budget).
"""
from __future__ import annotations

import dataclasses
from typing import Any


def with_usage_strategy(conn: Any, policy: Any, *, workflow_id: str | None,
                        run_id: str | None) -> Any:
    """``policy`` with the token strategy of the usage named by ``workflow_id`` (or the
    run's workflow); neither given ⇒ ``policy`` unchanged (server default). Fail-closed: an unreadable strategy refuses the call
    (``McpCallError(reason="policy")``) instead of guessing an identity."""
    if not workflow_id and not run_id:
        return policy
    from .mcp_client_hub import MCP_CALL_ERRORS, McpCallError
    from .mcp_credentials_resolve import usage_strategy

    try:
        strategy = usage_strategy(conn, tenant_id=policy.tenant_id,
                                  server_key=policy.server_key, workflow_id=workflow_id,
                                  run_id=run_id)
    except Exception as exc:  # noqa: BLE001 - re-raised as a bounded refusal
        MCP_CALL_ERRORS.labels(policy.server_key, policy.tool_name, "policy").inc()
        raise McpCallError(
            f"Không đọc được cách xác thực của {policy.server_key} cho quy trình này.",
            reason="policy") from exc
    if not strategy or strategy == policy.token_strategy:
        return policy
    return dataclasses.replace(policy, token_strategy=strategy)


__all__ = ["with_usage_strategy"]
