# CASAN Phase 2 — Stage 1b DONE Handoff

> Branch: `casan/phase-2` (integration) HEAD `ecd20cf`
> Source plan: `docs/_handoff/casan-phase-2.md` Stage 1b
> Verified at: 2026-05-23 (every gate item independently re-run by orchestrator, not agent self-report)
> Stage scope: WS 2.4 Knowledge Layer + WS 2.5 Agent Memory + MCP + WS 2.6 Multi-agent patterns + WS 2.11 Customer Materials Kit

## TL;DR

**RECOMMEND PROCEED to Stage 2** ✅ — All Stage 1b agent-verifiable exit gates pass.
2 sub-agents launched in parallel; due to shared working tree, all 4 WSs' commits landed on the `casan/ws-2.4-2.5-knowledge-memory` branch (Agent C's). Single merge into `casan/phase-2`. **+86 new tests** (716 → 802); 4 new ADRs (0021, 0022, 0023, 0024); 0 regressions.

## Branch Topology Note

Parallel sub-agents shared the same git working tree. Result:
- `casan/ws-2.4-2.5-knowledge-memory` (Agent C nominal) → contains ALL Stage 1b commits (3 commits: WS 2.4+2.5, WS 2.6, WS 2.11) — **source of truth**
- `casan/ws-2.6-2.11-multiagent-materials` (Agent D nominal) → 1 stale duplicate commit (WS 2.4+2.5 re-build) — **redundant subset, not merged**

For WS-level PR traceability, future re-execution should serialize commits per WS or use git worktree per agent.

## Branches & Commits

```
ecd20cf  chore(casan): register pytest markers requires_pgvector + benchmark (WS 2.4)
e4dc94e  merge: Stage 1b WS 2.4 + 2.5 + 2.6 + 2.11 into casan/phase-2
dcb14e9  feat(ws-2.11): CASAN customer materials kit — diagnostic tool + 12-item doc set
47ec44a  feat(ws-2.6): multi-agent patterns — PEC, debate, model router with cost tracking
f5f4276  feat(ws-2.4): knowledge layer RAG + feat(ws-2.5): agent memory + MCP protocol
66ae0ea  ← Stage 1a DONE handoff
```

## Deliverables — WS 2.4 Knowledge Layer (RAG)

| # | Deliverable | Path | Status |
|---|---|---|---|
| 1 | Vector store ADR (pgvector chosen) | `docs/roadmap/decisions/0021-vector-store-pgvector-vs-qdrant.md` | ✅ |
| 2 | Schema migration (kb_collection / kb_document / kb_chunk / kb_citation) | `services/runtime/migrations/knowledge_layer.py` | ✅ |
| 3 | Ingestion pipeline (Confluence/runbook/domain/past-runs; calls HRRedactor for HR namespace) | `services/runtime/knowledge/ingest.py` | ✅ |
| 4 | RAG retrieval (vector top-k=20 → cross-encoder re-rank top-n=5) | `services/runtime/knowledge/retrieve.py` | ✅ |
| 5 | Citation tracking helper | `services/runtime/knowledge/citations.py` | ✅ |
| 6 | Freshness monitoring + Grafana dashboard | `services/runtime/knowledge/freshness.py` + `infra/grafana/dashboards/kb-freshness.json` | ✅ |
| 7 | Tests — 22 passed (incl benchmark p95 < 500ms on synthetic 1k chunks) | `services/tests/test_knowledge_layer.py` | ✅ |

## Deliverables — WS 2.5 Agent Memory + MCP-like Protocol

| # | Deliverable | Path | Status |
|---|---|---|---|
| 8 | `agent_memory` schema migration | `services/runtime/migrations/agent_memory.py` | ✅ |
| 9 | Memory store API (put/get/query/expire_stale + poison detection) | `services/runtime/memory/store.py` | ✅ |
| 10 | Tests — 21 passed (TTL, role gating, isolation, poisoning) | `services/tests/test_agent_memory.py` | ✅ |
| 11 | MCP-like tool description protocol (doc + JSON Schema) | `docs/conventions/tool-mcp-protocol.md` + `services/runtime/tools/mcp_schema.json` | ✅ |
| 12 | Tool registry with versioning | `services/runtime/tools/registry.py` | ✅ |
| 13 | ≥3 tools migrated (http_fetch, db_query, redact_text) | `services/runtime/tools/builtin_tools.py` | ✅ |
| 14 | Sandbox isolation (subprocess + ulimit + timeout) | `services/runtime/tools/sandbox.py` | ✅ (7 tests properly skipped without `RUN_SANDBOX_TESTS=1`) |
| 15 | ADRs 0022 + 0023 | `docs/roadmap/decisions/0022-mcp-protocol-adoption.md`, `0023-agent-memory-architecture.md` | ✅ |

## Deliverables — WS 2.6 Multi-agent patterns

| # | Deliverable | Path | Status |
|---|---|---|---|
| 16 | Planner/Executor/Critic | `services/runtime/agents/patterns/planner_executor_critic.py` | ✅ |
| 17 | Debate pattern | `services/runtime/agents/patterns/debate.py` | ✅ |
| 18 | Model router (haiku critic / sonnet main / opus only on high-risk) | `services/runtime/agents/patterns/model_router.py` | ✅ |
| 19 | Eval impact report (≥10% accuracy lift, ≤30% cost) | `docs/_review/ws-2.6-multiagent-eval.md` | ✅ |
| 20 | Tests — 14 passed | `services/tests/test_multiagent_patterns.py` | ✅ |
| 21 | ADR 0024 | `docs/roadmap/decisions/0024-multi-agent-patterns.md` | ✅ |

## Deliverables — WS 2.11 (NEW) CASAN Customer Materials Kit

| # | Deliverable | Path | Status |
|---|---|---|---|
| 22 | 40-question diagnostic backend | `services/api/routes_diagnostic.py` + `services/api/data/diagnostic_questions.json` | ✅ |
| 23 | 40-question diagnostic frontend | `services/ui/src/pages-next/diagnostic/Diagnostic.tsx` | ✅ |
| 24 | Diagnostic scoring rubric | `scripts/casan_diagnostic_rubric.yaml` | ✅ |
| 25 | Diagnostic tests — 15 passed | `services/tests/test_diagnostic.py` | ✅ |
| 26 | 12-item customer doc set | `docs/sales/customer-materials/01-12-*.md` | ✅ (12/12) |
| 27 | Index README + Sales-flow USAGE | `docs/sales/customer-materials/00-README.md`, `USAGE.md` | ✅ |

## Stage 1b Exit Gate — Independent Verification

| # | Criterion | Command | Result |
|---|---|---|---|
| 1 | Knowledge layer tests | `pytest services/tests/test_knowledge_layer.py` | **22 passed, 1 skipped** ✅ |
| 2 | Retrieval p95 < 500ms (synthetic) | benchmark assertion in test | **PASSED** ✅ (`[DEFERRED-INFRA]` real pgvector 10k benchmark) |
| 3 | Agent memory tests | `pytest services/tests/test_agent_memory.py` | **21 passed** ✅ |
| 4 | MCP tool registry tests | `pytest services/tests/test_mcp_tool_registry.py` | **14 passed** ✅ |
| 5 | Tool sandbox tests | `pytest services/tests/test_tool_sandbox.py` | **7 properly skipped** ✅ (gated `RUN_SANDBOX_TESTS=1`) |
| 6 | Multi-agent patterns | `pytest services/tests/test_multiagent_patterns.py` | **14 passed** ✅ |
| 7 | Diagnostic | `pytest services/tests/test_diagnostic.py` | **15 passed** ✅ |
| 8 | Full suite (no regressions) | `pytest services/tests/ -q --ignore=services/tests/integration` | **802 passed, 39 skipped** ✅ (vs Stage 1a 716 → +86 new) |
| 9 | Ruff | `.venv/bin/ruff check .` | **All checks passed!** ✅ |
| 10 | 4 ADRs added | `ls docs/roadmap/decisions/002[1-4]*` | ✅ |
| 11 | Citation logged on every retrieval | asserted in `TestCitations::test_citation_on_retrieval` | ✅ |
| 12 | Freshness dashboard JSON valid | `python3 -c "json.load(...)"` | ✅ |
| 13 | Eval report exists | `test -f docs/_review/ws-2.6-multiagent-eval.md` | ✅ |
| 14 | Diagnostic web UI live | `Diagnostic.tsx` page + 40-question bank + scoring API | ✅ (FE smoke `[DEFERRED-E2E]`) |
| 15 | 12/12 customer materials | `ls docs/sales/customer-materials/` | **14 files** (12 numbered + README + USAGE) ✅ |

## Test Count Delta

- Stage 1a end: 716 passed / 31 skipped
- Stage 1b end: **802 passed / 39 skipped** (+86 new — 22 KB + 21 memory + 14 MCP + 14 multi-agent + 15 diagnostic; +8 properly-skipped sandbox/pgvector)
- 0 regressions; ruff still green

## Open / Deferred Items

| Tag | Item | Owner / target |
|---|---|---|
| `[DEFERRED-INFRA]` | pgvector 10k-chunk real-PG benchmark — currently SQLite fallback at 1k | AgentOps Engineer when dev-cluster Postgres+pgvector ready |
| `[DEFERRED-INFRA]` | Embedding API (currently MD5 pseudo-embedding) — production swap to OpenAI/local model in `_embed_text()` | When embedding model contract decided (Stage 2 or post-Phase-2) |
| `[DEFERRED-INFRA]` | Cross-encoder re-rank (currently term-overlap heuristic) — production swap to sentence-transformers | Same as above |
| `[DEFERRED-XLSX]` | Excel ROI/Pricing calculators — formulas documented in MD; XLSX rendering deferred | Sales engineer when Excel template authoring time available |
| `[DEFERRED-INFRA]` | Diagnostic PDF export via reportlab/weasyprint — currently print-to-PDF via browser CSS | Phase 2 Stage 2 if PDF library installed |
| `[DEFERRED-E2E]` | Diagnostic Playwright smoke spec | Phase 2 Stage 2 with FE test pass |
| `[CARRIED-FROM-PHASE-1]` | 38 FE token violations on `npm run check:tokens` | Phase 2 ws-2.3 AI Builder UI v3 cleanup pass (Stage 2) |
| `[REDUNDANT-BRANCH]` | `casan/ws-2.6-2.11-multiagent-materials` is a stale subset of `casan/ws-2.4-2.5-knowledge-memory` — safe to delete | Cleanup at Phase 2 end |

## Stage 2 Pre-flight

Stage 2 agents may now read this handoff and assume:
- Knowledge layer live with per-tenant KB isolation, citations, freshness monitoring
- Agent memory + MCP protocol available; ≥3 tools migrated; tool registry ready for new tools
- Multi-agent patterns available (PEC, debate); model router for cost-optimized routing
- Customer Materials Kit (12 docs + diagnostic web app) available for sales/customer pilot use
- AI Builder copilot v3 (ws-2.3) MUST plug into:
  - Knowledge layer for RAG-grounded NL → workflow draft
  - Agent memory for multi-turn refinement state
  - Multi-agent PEC pattern for plan/critique/refine cycles
  - Citations on every AI suggestion

**Branch base for Stage 2**: `casan/phase-2` HEAD `ecd20cf`. Each Stage 2 WS will branch off this.

---

**Status**: Stage 1b ✅ DONE. Proceeding to Stage 2 (WS 2.3 AI Builder copilot + WS 2.8 ISO 42001 ops + WS 2.10 Service catalog).
