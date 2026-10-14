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
