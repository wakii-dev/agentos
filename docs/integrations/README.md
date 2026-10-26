# docs/integrations

The MCP requirements that go to the internal system teams. The teams fill them in, and
AgentOS imports the filled file.

**ADR-0095 (B, 2026-10-26):** at FRT every MCP call to an internal system goes through
**aegis**, the platform team's AI gateway. The ask to each system owner is: register the
system on aegis (aegis process: a `kong-routes` MR, or an MCP server on Nacos) exposing the
tools in sheet **Tools**, then give AgentOS the aegis URL for `ci` / `uat` / `prod` (sheet
**Môi trường**, `base_url` = the aegis URL). AgentOS never calls the system directly; until a
system is on aegis, its workflows run on mock. `agentos-mcp-gateway` stays AgentOS's own
execution gateway (per-tool authz, L0–L5, approvals, audit); its upstream is this registry.
What AgentOS needs from the platform team: [`aegis-platform-checklist.md`](aegis-platform-checklist.md).
Decision: [`docs/roadmap/decisions/0095-frt-internal-mcp-via-aegis.md`](../roadmap/decisions/0095-frt-internal-mcp-via-aegis.md).

| File | What it is |
|---|---|
| `mcp-requirements.xlsx` | The workbook to fill (VN). Sheets: Tổng quan · Hệ thống · Tools · Môi trường · Không làm đợt này · Câu hỏi mở. Grey cells = the team fills. |
| `mcp-requirements.html` | The same content, read-only, self-contained (light/dark). |
| `aegis-platform-checklist.md` | What AgentOS needs from the aegis platform team (ADR-0095), each item with an acceptance check. |
| `_tools/build_mcp_requirements.py` | The generator (+ `_mcp_req_xlsx.py`, `_mcp_req_html.py`). |
| `_tools/mcp_requirements_content.json` | The wording, open questions and deferral reasons (data). |
| `_tools/mcp_endpoint_sheet.py` | Contract of the sheet "Môi trường", shared with the importer. |

## Regenerate

```bash
.venv/bin/python docs/integrations/_tools/build_mcp_requirements.py   # writes both files here
```

Everything is derived: systems, tools and levels from `docs/specs/_tools/dwf_catalog.py`;
which tools are needed from the library definitions `services/runtime/workforce_seed/packs/library-*.json`
(plus `allow_tools` of the shipped worker packs); which workflows use them from the worker packs
and drafts; schemas, read/write, idempotency and tenant scope from `tools/mcp_mock/fixtures/`.
Deferred: systems AgentOS provides itself (`dwf_catalog.PROVIDERS`), L4 tools (a person does
them), catalog tools no definition calls, and external systems (Cowork device steps). The run is
deterministic (same inputs ⇒ byte-identical files). Regenerate after any catalog, library or
pack change and commit both outputs. Test: `services/tests/test_mcp_requirements_doc.py`.

## Import the filled file

The teams fill sheet **Môi trường**: one row per system × environment (`ci` / `uat` / `prod`).
Kind and the CI cluster call `ci`, UAT calls `uat`, PROD calls `prod`. A system without an
environment leaves `base_url` empty, puts the environment it borrows in `cross_env_of`, and says
why in `notes`. No passwords or tokens: a credential-shaped cell is refused.

```bash
# dry-run (default): validate + diff against the registry, write nothing
AGENTOS_DB_URL=postgresql://… .venv/bin/python scripts/import_mcp_endpoints.py filled.xlsx
# write (one transaction) + one audit event per changed row
AGENTOS_DB_URL=postgresql://… .venv/bin/python scripts/import_mcp_endpoints.py filled.xlsx \
    --apply --actor <your-username>
```

Exit codes: 0 ok · 1 config/DB · 2 workbook refused (nothing written). Then follow the
environment-swap runbook in `docs/_handoff/digital-worker-factory-env.md`.
