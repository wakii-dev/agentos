# Acceptance Criteria — AI-Native Workflow Creation

## G1: Document Parser
- **Given** a .docx or .pdf file (≤10MB, ≤50 pages), **When** uploaded, **Then** returns structured text + tables in <5s
- **Given** Vietnamese content, **Then** preserves original text without garbling
- **Given** unsupported format, **Then** returns PARSE_FAILED error
- **DoD**: Unit tests for .docx + .pdf, Vietnamese content test, size limit test

## G2: AI Job Analyzer
- **Given** finance requirement, **Then** correctly identifies data_sources, rules, gates
- **Given** HR requirement (e.g. payroll), **Then** same schema works, domain_detected=hr
- **Given** ambiguous requirement, **Then** returns clarification_needed questions
- **DoD**: Pass on all 5 Long Châu requirement files + 1 HR sample + 1 ops sample

## G3: AI Team Composer
- **Given** analysis output, **Then** maps ≥80% of needs to existing archetypes
- **Given** capability gap, **Then** suggests new type with schema proposal
- **Given** any proposal, **Then** all agent names start with "An "
- **DoD**: Integration test with G2 output, validates against agent_types registry

## G4: Orchestration Designer
- **Given** team proposal, **Then** generates valid DSL v2 (no cycles, valid edges)
- **Given** independent steps, **Then** marks as parallel
- **Given** output, **Then** passes builder_dsl.validate_dsl()
- **DoD**: Generated graph passes existing validation suite

## G5: Directive Interface
- **Given** any of 6 directive types, **Then** responds in <2s with preview
- **Given** approve action, **Then** applies changes to graph
- **Given** undo action, **Then** reverts to previous state exactly
- **Given** ambiguous directive, **Then** asks clarification instead of guessing
- **DoD**: E2E test covering reorder, add, remove, config change, branch, schedule

## G6: Agent Profile Panel
- **Given** click on agent node, **Then** shows mission, rules, KPI, retry config
- **Given** directive targeting agent config, **Then** updates and validates against schema
- **Given** invalid config, **Then** shows validation error before apply
- **DoD**: UI component test + integration with dsl_bridge.validate_node_config()

## G7: Trial Run
- **Given** session with proposed team, **Then** AI generates realistic sample data
- **Given** trial execution, **Then** shows per-agent status (pass/warning/fail) + duration
- **Given** agent failure, **Then** shows error detail + suggestion
- **DoD**: Trial completes for finance + non-finance scenarios

## G8: Activate + RBAC
- **Given** natural language schedule ("every weekday 7am"), **Then** converts to valid cron
- **Given** department scope, **Then** only scoped users see the workflow
- **Given** activation, **Then** creates Temporal schedule
- **DoD**: Schedule creation + RBAC filter verified

## G9: Localized Display
- **Given** any agent archetype, **Then** has display_name in EN + VI
- **Given** locale switch, **Then** UI updates all labels
- **DoD**: All registered types have both locale entries

## G10: New Type Suggestion
- **Given** AI detects capability gap, **Then** proposes type with config_schema draft
- **Given** proposal, **Then** routes to platform team review queue
- **Given** approval, **Then** type registered and available for use
- **DoD**: Full flow from detection → proposal → review → registration
