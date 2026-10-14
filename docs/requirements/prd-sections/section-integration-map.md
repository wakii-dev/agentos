# Integration Map — AI-Native Workflow Creation

## Dependency Graph (Build Order)

```
G9 (Localized Display) ─────────────────────────────────┐
G1 (Document Parser) → G2 (AI Analyzer) → G3 (Team Composer) → G4 (Orchestration)
                                                              ↓
G5 (Directive Interface) ← depends on G4 output              │
G6 (Agent Profile) ← depends on G5 UI                        │
G7 (Trial Run) ← depends on G4 + existing dry-run            │
G8 (Activate) ← depends on G4 + existing publish             │
G10 (New Type) ← depends on G3                               │
```

## Per-Gap Integration

### G1: Document Parser
- **New file**: `services/runtime/onboarding/doc_parser.py`
- **Calls**: python-docx, PyPDF2 (new deps)
- **Called by**: G2 AI Analyzer
- **No existing module modified**

### G2: AI Job Analyzer
- **New file**: `services/runtime/ai/job_analyzer.py`
- **Calls**: `services/runtime/ai/llm_service.py` (feature="analyze_requirement", tier=standard)
- **Extends**: `services/runtime/onboarding/data_analyzer.py` pattern (but for docs, not CSV)
- **Called by**: API route

### G3: AI Team Composer
- **New file**: `services/runtime/ai/team_composer.py`
- **Calls**: `llm_service.py` + `services/runtime/agent_types/__init__.py` (list_types, get_config_schema)
- **Extends**: `services/runtime/onboarding/pack_suggester.py` pattern
- **Called by**: API route

### G4: Orchestration Designer
- **New file**: `services/runtime/ai/orchestration_designer.py`
- **Calls**: `llm_service.py` + `services/runtime/dsl.py` (WorkflowStep model)
- **Validates via**: `services/runtime/builder_dsl.py` (validate_dsl)
- **Extends**: `services/runtime/onboarding/workflow_draft_generator.py`

### G5: Directive Interface
- **New file**: `services/runtime/ai/directive_parser.py`
- **New file**: `services/api/routes_teams.py` (all /api/v1/teams/* endpoints)
- **Calls**: `llm_service.py` (feature="parse_directive", tier=light|standard)
- **Calls**: `services/runtime/ai/dsl_bridge.py` (validate_graph_with_configs)
- **UI new file**: `services/ui/src/pages-next/TeamCreation.tsx`
- **UI new file**: `services/ui/src/components/builder/DirectivePanel.tsx`

### G6: Agent Profile Panel
- **New file**: `services/ui/src/components/builder/AgentProfilePanel.tsx`
- **Calls**: `services/runtime/agent_types/__init__.py` (get_config_schema)
- **Calls**: `services/runtime/ai/dsl_bridge.py` (validate_node_config)
- **Extends**: existing Builder.v3.tsx (add side panel on node click)

### G7: Trial Run
- **New file**: `services/runtime/ai/sample_data_generator.py`
- **Calls**: `llm_service.py` (feature="generate_sample", tier=light)
- **Calls**: `services/runtime/builder_dsl.py` (dry_run)
- **Extends**: existing dry-run engine with AI-generated fixtures

### G8: Activate
- **Extends**: `services/api/routes_builder_v3.py` (publish mutation)
- **Calls**: Temporal schedule API (existing `services/runtime/worker.py`)
- **Calls**: `services/api/auth.py` (RBAC scope assignment)

### G9: Localized Display
- **New file**: `services/runtime/agent_types/locale.py`
- **Extends**: `services/runtime/agent_types/__init__.py` (add display_name_i18n field)
- **UI**: Uses existing react-intl infrastructure

### G10: New Type Suggestion
- **Extends**: `services/runtime/agent_types/__init__.py` (add propose_type + review queue)
- **Extends**: `services/api/routes_onboarding.py` (add review/approve endpoints)

## New Dependencies (pyproject.toml)
- `python-docx>=1.1.0` (G1)
- `PyPDF2>=3.0.0` (G1)

## Breaking Changes
- **None** — all new functionality, existing APIs unchanged
- G9 adds optional `display_name_i18n` field to agent type registry (backward compatible)

## API Route Registration
New router in `services/api/app.py`:
```python
from .routes_teams import router as teams_router
app.include_router(teams_router)
```
