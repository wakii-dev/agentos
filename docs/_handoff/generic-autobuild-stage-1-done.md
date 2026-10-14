# Stage 1 done — Investigate generic auto-build (gap list)

> Reads: stage-0-done. Branch `harden/uc10-succeed`. Next: Stage 2 (patch generic tier).

## What the generic flow auto-builds (mock, deterministic) for a CQT description
Canonical chain (NO per-case branch):
```
analysis → team_composer.propose_team → _fallback_graph (proposal→graph)
         → spec_generator.generate_agent_specs (skips approval/notify/human/orchestrate)
         → spec_workflow.build_workflow_definition → runnable WorkflowDefinition
```
For the CQT analysis (BI + CQT, finance, reconcile rules, Kế toán trưởng gate) the flow built a **9-persona DAG**:
`fetch×3 → transform → reconcile(2 sources) → detect → approval → report → notify`,
edges fully connected. Each agent = 1 archetype = 1 job, names `An …`. This matches the
`builtin_usecase*_team` shape. **The team-composer tier is architecturally sound — no fix needed there.**

## Verified by test `services/tests/test_generic_autobuild_reconciliation.py` (5 passed, PG)
- `test_generic_flow_builds_multi_agent_reconciliation_team[cqt|ewallet]` — ≥4 personas, valid archetypes ∈ 13-type, reconcile+fetch+report present, reconcile binds 2 sources, connected DAG. **Runs for CQT AND e-wallet → proves tier-2 generality (no CQT hardcode).**
- `test_generic_flow_compiles_runnable_definition[cqt|ewallet]` — proposal→graph→specs→build_workflow_definition compiles a runnable def; fetch/reconcile/report core personas specced with ops.
- `test_reconcile_op_is_editable_placeholder_scaffold` — reconcile op is two-sided (left≠right) with generic key/compare placeholders.

## GAPS (to address generically — CQT is only a test)
- **GAP-2 (reconcile scaffold fidelity) — Stage 2 target.** `operation_synthesizer._mock_synthesize` reconcile emits generic `key=["id"], compare_fields=["amount"], tolerance=0`. When the business rules / mission name a join key ("số hóa đơn"/"mã giao dịch"/"invoice") and a compare field ("số tiền"/"amount"), the scaffold should derive those generically (still user-editable) instead of the misleading `id`/`amount`. **Generic heuristic only — NO `if CQT` branch.**
- **GAP-1 (mock analyzer fidelity) — NOT a production bug.** The mock `analyze_requirement` extracts generic finance sources ("Hệ thống kế toán (Bravo/SAP)"…), not BI+CQT specifically. The real LLM analyzer extracts the named sources. Mock-only; the real-UI Stage 4 uses the real analyze/intake path. No fix.
- **GAP-3 (approval/notify ops) — NOT a bug.** `generate_agent_specs` SKIPS `_NON_OP_ARCHETYPES={human,approval,notify,orchestrate,governance_gate}` — they correctly get no data-op chain (a direct synthesize call would wrongly give them transform ops, but the product never does that).
- **Stage 3 is the key enabler:** the user reaches 10108/1 by EDITING the scaffold via the Đặc tả form. Stage 3 must ensure every synthesized op-kind (merge/transform/derive/aggregate/reconcile/report) is editable there (round-trip-safe) or has a clear advanced fallback.

## Stage 2 plan (generic, no hardcode)
1. `operation_synthesizer`: derive reconcile `key`/`compare_fields` from BR/mission NL hints (generic column-name extraction); keep tolerance/key_normalize; stay placeholder-quality + user-editable. Benefits every reconciliation UC.
2. Re-run `test_generic_autobuild_reconciliation` + composer/synthesizer/spec_generator regression; conformance §3 = YES (no use-case-named production composition).

## Canonical refs
- `team_composer.propose_team` / `team_composer_mock.mock_compose` (finance → fetch-per-source→transform→reconcile→detect; +approval/report/notify).
- `operation_synthesizer.synthesize_operations` / `_mock_synthesize` (per-archetype ops).
- `spec_generator.generate_agent_specs` / `_assemble_spec_from_analysis` (skips _NON_OP_ARCHETYPES).
- `spec_workflow.build_workflow_definition`; `chat_agent_tools._fallback_graph` (proposal→graph contract).
- SoT shape: `builtin_usecase1_team.py`.
