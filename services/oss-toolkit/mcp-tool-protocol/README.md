# AgentOps MCP Tool Protocol

Model Context Protocol (MCP) tool schema and reference implementation for AI agent tool discovery and invocation.

## Features
- JSON Schema for tool definitions (input/output contracts)
- Tool registry with versioning and deprecation
- Sandboxed execution environment specification
- Multi-agent tool sharing protocol
- Tool composition patterns (chaining, parallel, conditional)

## Schema

See `schema/mcp-tool.v1.json` for the full tool definition schema.

## Usage

```python
from agentops_mcp import ToolRegistry, ToolInvocation

registry = ToolRegistry.from_schema("tools/")
result = registry.invoke("search_context", {"query": "reconciliation", "top_k": 5})
```

## License
Apache 2.0
