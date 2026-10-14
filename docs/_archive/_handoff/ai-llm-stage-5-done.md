# AI Agentic Integration — Stage 5 (Phase 2B) DONE

> Date: 2026-05-22
> Stage: D2.2 (Builder Copilot panel) + D2.3 (POST /api/ai/suggest-config) + D2.4 (Inspector "Gợi ý config")
> Verdict: ✅ Exit gate PASS

## Files created

### D2.2 — Builder Copilot panel (FE)
- `services/ui/src/components/builder/CopilotPanel.tsx` — NL prompt → /api/ai/draft-workflow → setNodes/setEdges with `_ai_generated: true` marker; success/error toasts; validation result panel
- `services/ui/src/__tests__/CopilotPanel.test.tsx` — 5 RTL tests (all pass)

### D2.3 — POST /api/ai/suggest-config (Backend)
- `services/tests/test_ai_suggest_config.py` — 6 tests

## Files modified

### Backend
- `services/api/app.py`:
  - `POST /api/ai/suggest-config`: redact (`finance/r2_sample`) → tool-use with `agent_types.get_config_schema(step_type)` as input_schema → validate via `dsl_bridge.validate_node_config` → drop invalid keys → return patch + explanation
  - Server RBAC via `_BUILDER_PUBLISH_ROLES`
  - Unknown step_type → 400; LLM unavailable → fallback=True with empty patch

### Frontend
- `services/ui/src/lib/api.ts` — added `aiDraftWorkflow`, `aiExplainValidation`, `aiSuggestConfig`
- `services/ui/src/pages-next/Builder.v2.tsx` — wired CopilotPanel into left rail above AgentPicker
- `services/ui/src/components/builder/AgentPicker.tsx` — `<aside>` → `<div>` (parent wraps now)
- `services/ui/src/components/builder/StepNode.tsx` — "AI" badge overlay for `_ai_generated` nodes
- `services/ui/src/components/builder/AgentConfigPanel.tsx` — "Gợi ý config" button (Sparkles icon) + useMutation → applies config_patch + AI badge per field; new optional props `sampleMetadata` / `sampleRows`
- `services/ui/src/i18n/vi.json` + `en.json` — 14 keys (11 copilot + 3 suggest)

### Docs
- `docs/design/ai-agentic-llm-integration-sdd.html` — appended D2.2 + D2.3 + D2.4 sections

## API contract — POST /api/ai/suggest-config

```
Auth: require_role(workflow.publish, builder.finance, builder.tax, platform.admin)

Request:
{
  "step_type": "transform" | "reconcile" | ...,
  "sample_metadata": {"columns": [...], "encoding": "utf-16"},
  "sample_rows": [{...}],   // optional, max 10 (server bounds)
  "user_hint": "..."         // optional VN intent
}

Response:
{
  "config_patch": {"group_columns": ["TEN_NNT"], ...},
  "explanation": "AI đề xuất N fields cho transform.",
  "fallback": false,
  "redaction_applied": true
}

503: LLM unavailable (returns fallback response 200 with fallback=true; never 503)
400: unknown step_type
```

## i18n keys added (14)

- `builder.copilot.title`, `.helper`, `.placeholder`, `.generate`, `.generating`, `.input.aria`
- `builder.copilot.toast.applied`, `.invalid`, `.unavailable`, `.failed`
- `builder.node.aiGenerated`
- `builder.suggest.button`, `.failed`, `.applied`

All in vi.json + en.json (parallel translations).

## RBAC degradation

- `CopilotPanel`: returns `null` when `canEdit=false` (uses `useBuilderRBAC()`)
- AI off / unavailable: 
  - Builder works without Copilot panel hidden when `canEdit=false`
  - Explicit Generate click with LLM down → 503 → user sees "AI tạm thời không khả dụng" toast
  - `/api/ai/suggest-config` returns 200 fallback (empty patch + explanation) — does not break Inspector

## Test counts

| File | Pass | Notes |
|------|------|-------|
| test_ai_suggest_config.py | 6 | NEW — auth, success, invalid drop, LLM unavailable, redaction |
| Earlier AI tests | 100 | unchanged |
| **Backend Stage 5 cumulative** | **106** | + 1 skipped (presidio) |
| FE: CopilotPanel.test.tsx | 5 | NEW — RTL render/disabled/click/success/503 |
| FE: full vitest suite | 133 | passing |

## Exit gate verification

- [x] User gõ mô tả VN → thấy nodes trên canvas + badge "do AI đề xuất" (StepNode badge + _ai_generated marker)
- [x] Sửa được nodes; save như draft thường (no special path needed; node remains regular Builder node)
- [x] Upload sample → config đề xuất hiển thị trong inspector form (AgentConfigPanel "Gợi ý config" button)
- [x] User accept/sửa từng field config (patch merged into config; AI badge marks suggested fields, user can edit)
- [x] i18n đầy đủ (vi + en, 14 keys)
- [x] AI off → core Builder UX intact (panel hidden / fallback returns 200 with empty patch)
- [x] Server RBAC: unauthorized → 403 (test verified)
- [x] All tests pass (backend 106 + FE 133)
- [x] Scope completeness: D2.2 + D2.3 + D2.4 = ✅

## Notes for Stage 6

- All deliverables (D0.0–D2.5) implemented except D0.5 control plane (deferred to Phase 3 production per plan).
- M1 demo path: ✅ R4/R5 narratives + R6 approval assist working on synthetic data
- Phase 2 path: ✅ NL→canvas→validate→save draft works end-to-end via CopilotPanel
- Stage 6 must:
  1. Run full pytest + vitest suite
  2. Spawn senior reviewer (claude-opus-4) with plan + SDD + all changed files
  3. Spawn security scanner for diff
  4. Verify M1 + Phase 2 paths E2E
  5. Confirm scope completeness against plan (D0.0–D2.5)
- Pre-existing FE TS errors (DataTable, admin/Departments.v2.tsx, etc.) are UNRELATED to Stage 5; flag for separate triage.
- Toast `MISSING_TRANSLATION` warning in CopilotPanel.test.tsx error path is non-blocking (test setup uses partial messages); production has full i18n.
