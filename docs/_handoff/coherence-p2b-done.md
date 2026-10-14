# Coherence P2b — DONE (classic `analysis` unified onto the ONE op→agent composer)

> Stage P2b of teams/new coherence (Option A — full unify). The classic `/propose` lane now
> composes op-first through the SAME op→agent factory the structured intake uses; `propose_team`
> (LLM decomposition + random naming) + `synthesize_operations`' per-agent op-attachment are
> RETIRED for `/propose`. Branch `harden/uc10-succeed`. SDD: `docs/design/teams-wizard-coherence.html`
> (Stage P2b appended). **No commit** (orchestrator commits).

## 0. NOT a HARD STOP — buildability was never the blocker
The synthesize param-gen ALREADY produces BUILDABLE params for every op kind (incl. `detect`).
The only blocker was that `build_from_mapped` (the intake DAG composer) has no builder for
`detect`/gates and its transform-VERB vocabulary ≠ analysis op KINDS. Resolution: a generic
op→agent composer reusing the SAME factories + naming SoT + param-gen — no per-case shortcut,
no refusal of a normal classic team.

## 1. The analysis → BUILDABLE canonical mapping (`team_compose.compose_team_from_analysis`)
| Analysis input | → canonical | → agent (op→agent) |
|---|---|---|
| `data_sources` role=input | source descriptor (`_source_adapter.source_descriptor`): `access_method∈{portal,web_ui,browser}`/name~portal → **portal**; `type=api` → **api**; else (file/database) → **file** | intake SOURCE factories (`build_portal_agent`/`build_api_agent`/`build_ingest_agent`) — role-named (An Tải Xuất / An Nhận Tệp) |
| `detailed_operations` transform kinds (merge/transform/reconcile/detect/aggregate); **else** heuristic (reconciliation→`reconcile`+`detect`, else `transform`+`detect`) | normalized chain (`_chain_kinds`): reconcile = fan-in head (reads 2 sources; >2 → pre-merge the rest); else leading `merge` when ≥2 sources; never empty | `op_to_agent` per op — BUILDABLE params via `synthesize_op_params(kind,…)` (reuses `_reconcile_key_compare`); role-named via `resolve_persona`; `provenance={intake_idx:<chain pos>, entry_mode:'analysis'}` |
| `data_sources` role=output (`_is_generated_source`) / default | deliverables | intake REPORT factory (`build_report_agents`) — An Báo Cáo |
| `human_gates` | gates | approval card per gate (An Phê Duyệt) + 1 notify (An Thông Báo) — NON_OP (no spec), control-flow after report |

Wiring (coherent, linear): sources → fan-in → chain → report → approval(s) → notify. Edges carry
`id="e_{src}_{tgt}"` (the FE/`directive_engine`/graph-ops contract). **Runnability GATED** by
`build_workflow_definition` (the SAME builder + contract gate intake uses) — refuse → `{ok:False, issues}`.

## 2. Retired / repurposed
- **`team_composer.propose_team`** → THIN wrapper delegating to `compose_team_from_analysis` (signature kept for the conversational `build_team` + tests; LLM decomposition + random "An Quang" naming GONE). `routes_teams./propose` calls the composer directly (no `propose_team(`).
- **`team_composer_mock.py`** → DELETED (the heuristic decomposition; orphaned after the rewrite).
- **`synthesize_operations` per-agent attachment** → not on the `/propose` path (the composer embeds op-derived specs). The PARAM-GEN is REUSED: `synthesize_op_params` extracted to `_synth_params.py` (shared by `_mock_synthesize` AND the composer; DRY). `synthesize_operations`/`generate_agent_specs` remain only as a defensive spec-backfill for the cache short-circuit (`_ensure_and_attach_specs`) — never the primary path, never a 2nd composition path.
- **`build_transform_agent`** (intake) → delegates op→agent wrapping to the shared `_agent_factory.op_to_agent` (byte-identical intake output, verified).
- **`persona_registry`** → added `approval`→"An Phê Duyệt", `notify`→"An Thông Báo" (governance teammates via the ONE SoT).
- **`chat_agent_tools._exec_build_team`** (conversational) → persists embedded `agent_specs` (spec-complete; converges via the delegating `propose_team`).

## 3. The ONE composer entry + no-branch
- ONE op→agent wrapper: `_agent_factory.op_to_agent` (used by BOTH `build_transform_agent` and the classic chain). ONE naming SoT: `resolve_persona`. ONE param-gen: `_synth_params.synthesize_op_params`. ONE runnable builder + gate: `build_workflow_definition`.
- **Exit gate #2** grep `services/api/routes_teams.py services/runtime/ai/intake_builder.py`:
  - `routes_teams.py:632 if _is_intake_built or _hash_cache_hit:` — ingestion cache short-circuit (op-SOURCE selection), `664` comment, `1092 _intake_dry_run_gate_satisfies` (publish gate).
  - `intake_builder.py:129/134/135/136` — `isinstance(intake,…)` + `intake.get(...)` input parsing (ingestion).
  - **0 `propose_team(` calls; 0 downstream `if intake else classic` composition branch.** The only branch is op-source at ingestion.

## 4. Golden / test changes (updated to the unified shape — not weakened)
- `test_generic_autobuild_reconciliation.py`: `_build_full` now calls `compose_team_from_analysis` (the actual `/propose` composer); ADDED assertions — reconcile role-named `"An Đối Soát"` + reconcile op `provenance.entry_mode=='analysis'`. `_reconcile_key_compare` imported from its new home `_synth_params`.
- `test_team_composer.py`: REWRITTEN — kept the generic team-contract tests (≥4 personas, archetype validity, output schema, human-gate inclusion); RETIRED the LLM redact-before-LLM tests + the `_mock_compose` new-type-wiring test (the LLM/heuristic decomposition is retired — justified); ADDED `TestUnifiedComposer` (op-derived, role-named "An Đối Soát", embedded spec, provenance, runnable params, build refusal).
- `test_coherence_p2a.py`: the classic CONTROL test `test_classic_team_with_hash_drift_still_recomposes` now patches `team_compose.compose_team_from_analysis` (the classic lane composer) — intent unchanged; the 8 intake provenance tests + 2 intake guard tests UNCHANGED.
- `test_routes_teams.py` `TestProposeIdempotency` (3) — patch target `team_compose.compose_team_from_analysis` (was `team_composer.propose_team`).
- NEW `test_coherence_p2b.py` (11) — exit gate #1.

## 5. Exit-gate evidence (PG harness via `tmp/.test_pg_url`)
1. **#1** `pytest test_coherence_p2b.py` → **11 passed** (classic `/propose` op-derived, role-named via resolve_persona NOT random, RUNNABLE buildable params, provenance `entry_mode='analysis'`, via the SAME composer — incl. spec-key parity with `build_transform_agent`).
2. **#2** grep → **0 `propose_team(`**, matches are ingestion-only (see §3).
3. **#3** `pytest services/tests/ -k "golden or propose or compose or team or build or intake or synth"` → **1018 passed, 4 skipped, 0 failed**.
4. **#4** `pytest test_coherence_p2a.py` → **11 passed** (structured/intake intact).
5. Boundary: `test_activate_flow + test_routes_intake + test_routes_teams` → **191 passed, 1 skipped**.
6. LOC guardrail: team_compose 432, _agent_factory 102, _source_adapter 89, _synth_params 104, operation_synthesizer 436 — all <500. ruff: new modules CLEAN; the 10 whole-file findings are PRE-EXISTING re-export/unused-import patterns in UNCHANGED lines (repo pre-commit is diff-based; my changed lines are clean).

## 6. architecture-conformance §3 — verdict: YES (all 6)
1. **Generic pipeline?** YES — `compose_team_from_analysis` → intake source/report factories + `op_to_agent` + `spec_workflow`; no per-case file/branch; no new endpoint.
2. **Team of personas?** YES — 1 op = 1 agent, role-named, 1 archetype/1 job; no mega-agent, no hardcoded chain.
3. **Use-case-named production symbol?** NONE — `team_compose`/`op_to_agent`/`synthesize_op_params`/`_source_adapter` generic; reconciliation/CQT/e-wallet only in tests/fixtures.
4. **Correct via editing the auto-proposed team?** YES — provenance + scaffold params editable in Đặc tả; golden-gate verifies; no hardcoded answer.
5. **Structurally compared to canonical refs?** YES — reuses `resolve_persona` (ONE SoT) + intake source/report factories + `build_workflow_definition`; no 2nd persona table, no 2nd composer.
6. **Fix generic tier, use-case as test?** YES — composer + param-gen at the generic tier; use cases are tests.

`teams-wizard-architecture.md`: provenance (`entry_mode='analysis'`) is the lineage contract the ONE shared op-chain editor (P3/P4) renders; no per-step editor; not violated.

## 7. Structured path UNCHANGED + green (confirm)
`build_from_mapped` byte-identical (`build_transform_agent` delegation verified by `test_intake_builder` + `test_coherence_p2a` provenance tests, 61 passed); intake goldens green in exit #3; the P2a convergence guard intact (intake team authoritative on hash drift).

## 8. P3 note — FE picker coverage (next stage)
- P3 (FE) is unaffected by P2b (BE-only). The classic team now produces op-derived agents with the SAME `agent_spec` shape + `provenance.entry_mode='analysis'` the P3 pickers (`agentOpAdapter` raise/lower) + P4 lineage ("← từ Phân tích") consume — so P3/P4 work on classic teams identically to intake teams (one op-chain editor, one lineage contract). The classic chain emits run-time op kinds (merge/transform/reconcile/detect/aggregate); P3's `AGENT_EDITABLE_VERBS`/round-trip pickers must cover `detect` (analysis-only kind) + the `merge`/`transform`(clean) shapes the composer emits — verify in P3 round-trip tests.

## Scope checklist
- [x] (1) Classic `analysis` → BUILDABLE canonical op-chain → SAME composer (`op_to_agent`/`resolve_persona`/`build_workflow_definition`); op-derived, role-named, provenance `entry_mode='analysis'`; no downstream `if intake else classic`.
- [x] (2) `propose_team` LLM decomposition + `synthesize` agent-attachment RETIRED for `/propose`; param-gen REUSED (`synthesize_op_params`); `team_composer_mock` removed; idempotency hash keys on analysis (chain derived deterministically).
- [x] (3) Classic goldens updated to the unified op-derived role-named shape (+ justification).
- [x] Generic tier; no per-case symbol; no new endpoint; ONE naming SoT; files <500 LOC.
- [x] Structured/intake (P2a) UNCHANGED + green. W2 SDD Stage P2b appended.

## STOP — no commit (orchestrator commits P2b).
