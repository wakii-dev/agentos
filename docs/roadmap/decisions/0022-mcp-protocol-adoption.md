# ADR-0022: MCP-like Tool Description Protocol

## Status
**Accepted** — 2026-05-23

## Context
Agents invoke tools (HTTP calls, DB queries, redaction, file ops) without standardized
descriptions. This makes tool discovery, versioning, risk assessment, and sandbox
decisions ad-hoc. The Model Context Protocol (MCP) provides a proven schema for
tool descriptions that LLMs can consume.

## Decision
Adopt an MCP-inspired tool description protocol with extensions for our delegation
level system (L0–L5 from ADR-0010).

Each tool descriptor includes:
- `name`: unique identifier (snake_case)
- `description`: human+LLM readable purpose
- `version`: semver string
- `input_schema`: JSON Schema for parameters
- `output_schema`: JSON Schema for return value
- `risk_level`: `low` | `medium` | `high` | `critical`
- `delegation_level`: L0–L5 (maps to ADR-0010 delegation framework)

## Consequences
- All new tools MUST register via `ToolRegistry` with MCP descriptor
- Existing tools migrated incrementally (≥3 in Phase 2, remainder in Phase 3)
- High-risk tools (`risk_level=high|critical`) execute in subprocess sandbox
- Tool registry emits JSON descriptors for LLM tool-use prompts
- Version field enables safe tool upgrades without breaking running agents

## Schema Location
`services/runtime/tools/mcp_schema.json`

## Convention Doc
`docs/conventions/tool-mcp-protocol.md`
