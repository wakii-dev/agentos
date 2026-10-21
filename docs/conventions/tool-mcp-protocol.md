# Tool MCP Protocol Convention

## Overview

All agent tools in the AgentOps platform follow an MCP-inspired (Model Context Protocol)
description format. This enables:
- LLM-consumable tool descriptions for agent planning
- Versioned tool evolution without breaking running agents
- Risk-based execution routing (sandbox for high-risk tools)
- Delegation level enforcement (ADR-0010)

## Descriptor Schema

Every tool MUST have a descriptor conforming to `services/runtime/tools/mcp_schema.json`:

```json
{
  "name": "http_fetch",
  "description": "Fetch content from an HTTP URL with configurable method and headers",
  "version": "1.0.0",
  "input_schema": {
    "type": "object",
    "required": ["url"],
    "properties": {
      "url": {"type": "string", "format": "uri"},
      "method": {"type": "string", "enum": ["GET", "POST"]},
      "headers": {"type": "object"}
    }
  },
  "output_schema": {
    "type": "object",
    "properties": {
      "status_code": {"type": "integer"},
      "body": {"type": "string"}
    }
  },
  "risk_level": "medium",
  "delegation_level": "L1"
}
```

## Risk Levels

| Level | Execution | Examples |
|-------|-----------|----------|
| `low` | Direct in-process | String formatting, JSON parsing |
| `medium` | Direct with audit logging | HTTP GET, DB read queries |
| `high` | Subprocess sandbox | DB writes, file system ops |
| `critical` | Sandbox + human approval | Production deploys, data deletion |

## Delegation Levels (ADR-0010)

- **L0**: Fully autonomous, no human oversight needed
- **L1**: Autonomous with audit trail
- **L2**: Autonomous with post-hoc review
- **L3**: Requires human approval before execution
- **L4**: Human-in-the-loop (agent proposes, human executes)
- **L5**: Human-only (agent cannot invoke)

## Registration

```python
from services.runtime.tools.registry import ToolDescriptor, ToolRegistry

registry = ToolRegistry.get_instance()
registry.register(ToolDescriptor(
    name="http_fetch",
    description="Fetch content from an HTTP URL",
    version="1.0.0",
    input_schema={...},
    output_schema={...},
    risk_level="medium",
    delegation_level="L1",
    handler=my_fetch_function,
))
```

## Versioning

- Use semver: MAJOR.MINOR.PATCH
- MAJOR: breaking input/output schema change
- MINOR: new optional fields, backward compatible
- PATCH: bug fixes, no schema change
- Registry keeps all versions; `lookup(name)` returns latest

## Sandbox Execution

Tools with `risk_level` = `high` or `critical` are executed via
`services/runtime/tools/sandbox.py`:
- Subprocess isolation
- CPU/memory limits (ulimit)
- Timeout enforcement
- No access to parent process memory/secrets

## MCP server contract (company systems — spec `mcp-enablement` R-9)

This section applies to every **external MCP server** AgentOS reaches through agentgateway (ADR-0061): the servers the Connector team builds in `agentos-mcps`, plus type-1 OpenAPI targets. It does not cover in-process tools.

The two mechanical parts of the contract:

- **Checker:** `connectors/agentos-mcps-template/conformance/mcp_conformance.py` (runner and CLI; the pure checks are in `contract_checks.py`). It runs against any URL. Exit code 0 means no FAIL; `--strict` turns every WARN into a FAIL.
- **Template:** `connectors/agentos-mcps-template/`, the skeleton for `agentos-mcps`.

A server built from the template **must** pass `--strict`. A peer we do not own, such as an OpenAPI-generated target or the legacy mock, must have no FAIL.

### How a server tool becomes an AgentOS tool

| Server publishes (`tools/list`) | Gateway (`prefixMode: always`) | AgentOS catalog (`mcp_catalog_sync`) → descriptor (`mcp_schema.json`) |
|---|---|---|
| `name: get_employee` on target `example-hr` | `example-hr_get_employee` | `name: mcp:example-hr.get_employee` |
| `description` | unchanged | `description` (Dạy việc grounds on it) |
| `inputSchema` / `outputSchema` | unchanged | `input_schema` / `output_schema` (validated by the hub on every call) |
| `annotations.readOnlyHint: true` | unchanged | `effects=read`, `delegation_level=L0`, `risk_level=low` |
| `readOnlyHint` false or absent | unchanged | `effects=write`, `delegation_level=L3`, `risk_level=high` (fail-safe) |

The platform treats annotations as **untrusted** (MCP spec). An admin can override a label with a reason (R-2/R-12), but a write can never be set below L3. Governance (approval gate, L-levels) stays in AgentOS (ADR-0053, ADR-0073).

### Rules

1. **Transport.** Streamable HTTP at `/mcp`, MCP **2026-07-28**, **stateless**:
   - Every POST stands alone: no `initialize` and no `Mcp-Session-Id`.
   - Accept the headers `MCP-Protocol-Version`, `Mcp-Method` and `Mcp-Name`.
   - Answer with `application/json` or `text/event-stream`.
   - The checker sends exactly the headers of `services/runtime/tools/mcp_wire.build_request` (this is pinned by a test).
2. **Names.**
   - Server key (= gateway target) matches `^[a-z][a-z0-9-]{0,62}$`, with **no `_`** because `_` is the gateway prefix separator.
   - Tool name matches `^[a-z][a-z0-9_]{1,63}$`: snake_case verb_noun, no `.` or `-`, unique within the server.
3. **Schemas.** `inputSchema` and `outputSchema` are valid Draft 2020-12 schemas with `"type": "object"`. `inputSchema` sets `"additionalProperties": false`. `outputSchema` is required: without it the hub cannot validate the result.
   - **Who is asking: `"x-agentos-bind": "initiator"`.** An argument that names the person the call is for (employee id, requester, …) carries this vendor keyword on its `inputSchema` property, e.g. `"employee_id": {"type": "string", "x-agentos-bind": "initiator"}`. The platform then fills it with `${initiator}` (the user the run acts for) and never asks for it or takes it from the chat turn: Dạy việc binds it in the step (`mcp_tool_choice.bind_arguments`), the chat planner leaves it out of the fields it asks for (`intent/plan._tool_schema`), and the grounding hides it from the model. So "xem số ngày phép còn lại" answers for the asking user straight away.
     - The tool declares it (data); the platform never guesses it from a property name. Without the keyword the user is asked for the value.
     - Allowed only on a **top-level** property with `"type": "string"`; the only value is `initiator`. Anything else is a checker FAIL (`tool.bind`).
     - It is not an authorization control: the upstream still enforces what the user's own token may see (rule 6).
4. **Description.** Vietnamese, at least 10 characters, saying what the tool does for the user. Dạy việc grounds on this text.
5. **Annotations.** All of these are stated explicitly:
   - `readOnlyHint` on every tool.
   - `destructiveHint` and `idempotentHint` on every write.
   - `readOnlyHint: true` together with `destructiveHint: true` is a FAIL.
6. **Auth.**
   - `/mcp` without `Authorization: Bearer` returns **HTTP 401** with `WWW-Authenticate: Bearer`.
   - The bearer is the user's identity, delivered in one of two ways: **passthrough** (`backendAuth.passthrough`, the validated Keycloak JWT is re-sent) or **RFC 8693 exchange** at Keycloak (`backendAuth.oauthTokenExchange`, a token minted for system X's audience).
   - The server forwards it upstream and never logs, caches or swaps it for a service identity.
   - Read-only tools on a service grant use `backendAuth.key` from a Secret.
   - Which token Inside and SSC accept is still the R-6 spike.
7. **Errors.**
   - Unknown method returns JSON-RPC `-32601`.
   - Malformed JSON returns `-32700`.
   - Unknown tool returns JSON-RPC `-32602`. The legacy mock answers `isError` instead, which is a WARN.
   - Every other failure is a **tool error**: `result.isError: true`, one non-empty text block (Vietnamese, no stack trace, no secret), and `result._meta["io.agentos/error"] = {"code": <code>, "retryable": <bool>}`.
   - Arguments that violate `inputSchema` produce `invalid_arguments`, and the server checks this **before** any upstream call.

   | code | when | retryable |
   |---|---|---|
   | `invalid_arguments` | arguments violate `inputSchema` (or upstream 400/422) | no |
   | `not_found` | upstream 404 | no |
   | `conflict` | upstream 409 / duplicate | no |
   | `upstream_unauthorized` | upstream rejected the user's token (401) | no |
   | `upstream_forbidden` | the user may not do this upstream (403) | no |
   | `upstream_rate_limited` | upstream 429 | yes |
   | `upstream_unavailable` | upstream 5xx / unreachable | yes |
   | `upstream_timeout` | upstream did not answer in time | yes |
   | `upstream_bad_response` | upstream answer violates `outputSchema` / not JSON | no |
   | `internal` | a bug in the server (detail only in its log) | no |

   `retryable` applies to reads only. The platform never repeats a write by itself: the `tool_invocations` ledger allows one call per run/step.
   - **7a. Idempotency.** A write call carries its key in `params._meta["io.agentos/idempotency-key"]` (`sha256(run_id, step_id)`; the gateway forwards `_meta`, not custom HTTP headers). A server whose upstream honours idempotency passes it on (e.g. as `Idempotency-Key`); a repeated key must not repeat the side effect.
8. **Results.** A success returns `structuredContent` that validates against `outputSchema`, plus the same JSON as a text block.
9. **Operations.**
   - Expose `GET /healthz` and `GET /metrics` (Prometheus): calls and latency per tool, and upstream latency and outcome.
   - Upstream calls have a timeout, follow no redirects, and retry with full-jitter backoff on GET only.
   - Run as non-root with a read-only root FS, as a ClusterIP Service only. The gateway is the only caller; never add an Ingress.
10. **Mock.**
    - The catalog file uses the same shape as `tools/mcp_mock/fixtures/*.json` and is the single source of the tool contract.
    - `--mock` serves `fixtures.default` (synthetic, no PII), so the platform can build against a system before it is reachable.
11. **Tests.** Each server ships unit tests with a faked upstream, plus the shared `test_conformance.py`, which runs the checker `--strict` in mock and real mode. CI runs both on every change to the server, the SDK or the checker.

### Running the checker

```bash
python connectors/agentos-mcps-template/conformance/mcp_conformance.py \
  --url http://<host>:8000/mcp --server-key <key> --token-file ./dev-token \
  [--strict] [--probe-writes] [--call 'tool={"arg":"v"}'] [--json]
```

The checker checks:
- `401` without a bearer;
- `tools/list`, following `nextCursor` and with unique names;
- names, description, schemas and annotations of every tool;
- `x-agentos-bind` placement and value, when a tool uses it;
- the projected descriptor against `services/runtime/tools/mcp_schema.json`;
- `-32601`, `-32700` and the unknown-tool error;
- an `invalid_arguments` probe per tool (write tools only with `--probe-writes`);
- `--call` samples, whose `structuredContent` must validate against `outputSchema`.

**Never** use `--probe-writes` against a production system.
