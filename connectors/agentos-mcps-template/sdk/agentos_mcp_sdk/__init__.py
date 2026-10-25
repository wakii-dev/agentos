"""agentos-mcp-sdk — shared core of every MCP server in ``agentos-mcps`` (spec R-10).

``contract`` (catalog file, names, error codes) · ``server`` (stateless MCP app with
bearer requirement, validation, error shape, metrics) · ``upstream`` (the one HTTP
door to the system behind the server) · ``refs`` (object refs under the calling tenant's
prefix — ``tenants/<t>/mcp/<server>/…``, factory S2b). Contract prose:
``docs/conventions/tool-mcp-protocol.md`` in agentos.
"""
from .contract import ERROR_CODES, Catalog, CatalogError, ToolFailure, ToolSpec, load_catalog

__all__ = ["ERROR_CODES", "Catalog", "CatalogError", "ToolFailure", "ToolSpec", "load_catalog"]
