"""Pre-registered MCP tool descriptors for existing tools.

Migrates ≥3 existing tools into MCP descriptor format:
1. http_fetch — HTTP tool (from activities/live_fetch.py)
2. db_query — DB read tool (from agents/db.py)
3. redact_text — Redaction-aware tool (from ai/redactor.py)
"""
from __future__ import annotations

from .registry import ToolDescriptor, ToolRegistry


def register_builtin_tools(registry: ToolRegistry | None = None) -> None:
    """Register built-in tools with MCP descriptors."""
    reg = registry or ToolRegistry.get_instance()

    # 1. HTTP Fetch tool
    reg.register(ToolDescriptor(
        name="http_fetch",
        description="Fetch content from an HTTP URL with configurable method, headers, and timeout. "
                    "Used by agents to retrieve external data sources.",
        display_name="Tải dữ liệu từ URL",
        category="data",
        version="1.0.0",
        input_schema={
            "type": "object",
            "required": ["url"],
            "properties": {
                "url": {"type": "string", "description": "Target URL to fetch"},
                "method": {"type": "string", "enum": ["GET", "POST", "PUT"], "default": "GET"},
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "timeout_seconds": {"type": "integer", "default": 30, "minimum": 1, "maximum": 120},
            },
        },
        output_schema={
            "type": "object",
            "properties": {
                "status_code": {"type": "integer"},
                "body": {"type": "string"},
                "headers": {"type": "object"},
            },
        },
        risk_level="medium",
        delegation_level="L1",
    ))

    # 2. DB Query tool (read-only)
    reg.register(ToolDescriptor(
        name="db_query",
        description="Execute a read-only SQL query against the tenant database. "
                    "Enforces per-tenant isolation via mandatory tenant_id filter.",
        display_name="Truy vấn cơ sở dữ liệu",
        category="data",
        version="1.0.0",
        input_schema={
            "type": "object",
            "required": ["query", "tenant_id"],
            "properties": {
                "query": {"type": "string", "description": "SQL SELECT query"},
                "tenant_id": {"type": "string", "description": "Tenant ID for isolation"},
                "params": {"type": "array", "items": {}, "description": "Query parameters"},
            },
        },
        output_schema={
            "type": "object",
            "properties": {
                "rows": {"type": "array", "items": {"type": "object"}},
                "row_count": {"type": "integer"},
            },
        },
        risk_level="medium",
        delegation_level="L1",
    ))

    # 3. Redact Text tool
    reg.register(ToolDescriptor(
        name="redact_text",
        description="Redact PII and sensitive data from text using domain-specific policies. "
                    "Supports finance (r1-r6) and HR (r7-r12) redaction policies.",
        display_name="Ẩn dữ liệu nhạy cảm",
        category="security",
        version="1.0.0",
        input_schema={
            "type": "object",
            "required": ["text", "domain", "feature"],
            "properties": {
                "text": {"type": "string", "description": "Text to redact"},
                "domain": {"type": "string", "enum": ["finance", "hr"], "description": "Domain policy"},
                "feature": {"type": "string", "description": "Specific feature policy (e.g. r7_salary_numeric, hr_full)"},
            },
        },
        output_schema={
            "type": "object",
            "properties": {
                "redacted_text": {"type": "string"},
                "token_count": {"type": "integer", "description": "Number of tokens replaced"},
            },
        },
        risk_level="low",
        delegation_level="L0",
    ))

    # 4. knowledge.search — KB retrieval (spec kb-policy-chatbot R-11, ADR-0047 §7).
    # Declared HERE (not in the knowledge package) so /v1/tools and the
    # tool_catalog seed pick it up through the single registration path. The
    # descriptor + handler live next to the retriever in
    # ``services.runtime.knowledge.search_tool`` (lazy import: the registry must
    # stay importable without the retrieval stack).
    from services.runtime.knowledge.search_tool import knowledge_search_descriptor

    reg.register(knowledge_search_descriptor())
