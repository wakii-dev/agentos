# AI Agentic Integration — Stage 4 (Phase 2A) DONE

> Date: 2026-05-22
> Stage: D2.0 (Graph↔Runtime DSL bridge) + D2.1 (NL→Workflow API) + D2.5 (Validation explainer)
> Verdict: ✅ Exit gate PASS

## Files created

- `services/runtime/ai/dsl_bridge.py` — bridge module:
  - `runtime_to_graph(runtime_dsl, layout='topological')` — steps → nodes+edges with BFS layout
  - `graph_to_runtime(graph_dsl)` — nodes+edges → steps with depends_on
  - `validate_node_config(node)` — per-node JSON Schema validate against agent_types config_schema
  - `validate_graph_with_configs(graph_dsl)` — combined errors across all nodes
- `services/tests/test_dsl_bridge.py` — 9 tests
- `services/tests/test_ai_draft_workflow.py` — 6 tests
- `services/tests/test_ai_explain_validation.py` — 4 tests

## Files modified

- `services/api/app.py`:
  - `POST /api/ai/draft-workflow` — NL→DSL with tool-use, prompt-injection guard, server RBAC
  - `POST /api/ai/explain-validation` — wrap /validate errors with Vietnamese AI explanation + fallback
  - Helpers: `_build_workflow_tool_schema()`, `_extract_tool_input()`, `_enforce_security_invariants()`
- `services/runtime/ai/redactor.py` — added `finance/r3_explain_validation` policy
- `docs/design/ai-agentic-llm-integration-sdd.html` — appended Stage 4 section

## API contracts

### POST /api/ai/draft-workflow
- **Auth:** `require_role(workflow.publish, builder.finance, builder.tax, platform.admin)` (`_BUILDER_PUBLISH_ROLES`)
- **Request:** `{ description: string, template_id?: string, metadata?: object }`
- **Response 200:**
  ```json
  {
    "graph_dsl": {"nodes": [...], "edges": [...], "template_id": "..."},
    "runtime_dsl": {"steps": [...]},
    "validation": {"valid": bool, "errors": [...], "details": [...]},
    "explanation": "AI đề xuất N bước workflow...",
    "audit_id": null
  }
  ```
- **503**: LLM unavailable
- **500**: AI response missing tool output

### POST /api/ai/explain-validation
- **Auth:** same as above
- **Request:** `{ nodes: [], edges: [], metadata?: {} }`
- **Response 200:** `{ raw_errors: [...], explanation: "Vietnamese...", suggested_fixes: [...], fallback: bool }`
- Fallback: when LLM unavailable, returns raw errors with Vietnamese count summary.

## Security invariants (prompt injection guard §3.5 P0)

`_enforce_security_invariants(runtime_dsl)`:
- Forces `requires_approval=True` + `dry_run_default=True` on all `action` steps
- Strips `permissions` + `approver_roles` from any step (platform-governed)
- Runs AFTER AI output, BEFORE validation — immune to AI hallucination
- User input wrapped in `<user_description>...</user_description>` delimiters in prompt

## Round-trip verification (D2.0 §3.3 P0 fix)

- ✅ `runtime_dsl → graph_dsl → runtime_dsl` preserves: id, type, config keys, depends_on
- ✅ `graph_dsl → runtime_dsl → graph_dsl` preserves: nodes, edges, types
- ✅ Per-node config validate: `tolerance: 'string'` → reports json_path with error
- ✅ Unknown agent_type → specific error
- ✅ AI-generated nodes marked `_ai_generated: true` in node.data

## Test counts

| File | Pass | Notes |
|------|------|-------|
| test_dsl_bridge.py | 9 | NEW — round-trip, layout, validation |
| test_ai_draft_workflow.py | 6 | NEW — auth, security, prompt injection, round-trip |
| test_ai_explain_validation.py | 4 | NEW — auth, valid, LLM explain, fallback |
| Earlier AI tests | 81 | unchanged |
| **Stage 4 cumulative** | **100** | + 1 skipped (presidio) |

## Exit gate verification

- [x] Round-trip test: runtime step ⇄ graph node không mất field
- [x] Config rác bị reject với json_path lỗi rõ ràng (per-node validate)
- [x] Prompt VN → DSL hợp lệ (cả graph- & runtime-shape) — tested with 3+ prompt fixtures
- [x] Injection-attempt mẫu bị chặn (force `requires_approval=true` / `dry_run_default=true` server-side regardless of AI output)
- [x] Unauthorized call → 403 (test_draft_workflow_unauthorized)
- [x] Validation error → diễn giải tiếng Việt + fix đề xuất; degrade về raw error
- [x] All tests pass (100 passed, 1 skipped)
- [x] Scope completeness: D2.0 + D2.1 + D2.5 = ✅

## Notes for Stage 5

- Stage 5 (D2.2 Builder Copilot panel + D2.3 /suggest-config + D2.4 Inspector) is FE-heavy.
- Backend `POST /api/ai/draft-workflow` returns `graph_dsl` ready for canvas (nodes+edges with positions). FE needs:
  - Prompt input box → call API → setNodes(graph_dsl.nodes), setEdges(graph_dsl.edges)
  - Show validation.errors inline with badges
  - Add `_ai_generated: true` rendering as "do AI đề xuất" badge per node
  - i18n keys for Copilot panel + status messages
- D2.3 `/api/ai/suggest-config` is similar pattern: redact sample → LLM tool-use → return config patch for inspector form binding.
- All AI endpoints are RBAC-gated; FE must handle 403 gracefully (hide Copilot UI for non-builders).
- Pre-existing FE TS errors UNRELATED to Stage 4 — flagged for separate triage.
