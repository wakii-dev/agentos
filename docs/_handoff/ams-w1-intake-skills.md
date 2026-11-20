# ams-w1-intake-skills — Execution Prompt
> Plan: docs/specs/ams-w1-intake-skills.html (approved 2026-11-18, B "approve") · Stages: 3 · Deliverables: T-2…T-6, T-8 (T-7 deferred, AD-6)

## TASK
Extract W1-01's intake logic into one-job AMS library skills + a reusable step block; pilot it in
`wf_ams_inc_15_1` so a KB-Chat / manual run gets use-case check, data-driven completeness check and
early Monitor/fields hand-off to W1-02.

## WORKING DIR
`tmp/wt-2275`, branch `feat/2275-ams-w1-intake-skills` (cut from `origin/ci`). Issue #2275.

## CONTEXT
- Finished packs `services/runtime/workforce_seed/packs/<stem>.json` are GENERATED = draft + overlay
  `packs/authoring/<stem>.json` by `scripts/pack_from_template.py --finish` — never hand-edit a finished pack.
- Library definitions: `packs/library-*.json` (`skills[]`), resolved by `workforce_seed/skill_library.py`.
- Golden fixtures: `services/tests/fixtures/workflow_golden/wf_ams_{w1_01,inc_15_1}.jsonl`.
- Tests run on EKS: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <paths> -n 4`.

## OWNER DECISIONS
Spec §Design AD-1…AD-7 + OQ-1…OQ-5 (defaults accepted). Key: tables stay in W1 (AD-2); completeness
via `ams_ticket_required_fields` + new `source` column (AD-3); completeness runs AUTO+MANUAL, use-case
check + early fields MANUAL-only (AD-4); missing info ⇒ existing W1-04 hand-off (AD-5); no title
normalisation (AD-6); block format (AD-7).

## CONSTRAINTS
G0, G4 (read module + callers + one example first; no hallucinated symbols), P1.2 (one skill = one job,
no use-case names in production code — use-case names only in pack data/tests), G5 sizes. Every pack
workflow change bumps its version (the local gate refuses a changed definition under the same version).
No commit inside a stage.

## STAGES (DAG)
### Stage 1 (parallel)
| Agent | T | FILES TO WRITE | Template |
|---|---|---|---|
| lib | T-3 (+ skill half of T-2) | `packs/library-ams-intake.json`, `services/tests/test_library_ams_intake.py` | `packs/library-table.json`, W1-01 steps `s02_detect`, `s07a_project_key`, `s07d_fields`, `s05a_ask_text`; SR-23 `s00b_ticket_facts`; 15.1 `s00c_requester_info` |
| fin | T-4 (mechanism) | `scripts/_pack_from_template_include.py`, `scripts/_pack_from_template_finish.py` (wiring only), new test `services/tests/test_pack_include_blocks.py` | `include_workflows` in the same file |
- Exit gate: `python -c` load + `validate_library_entries` on the new pack; new tests green on EKS; `pack_from_template.py --check` unchanged (no block used yet).
- Handoff: `docs/_handoff/ams-w1-intake-skills-stage-1-done.md`

### Stage 2 (parallel) — Reads stage-1-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| w1 | T-5 | `packs/authoring/ams-w1-ticket-coordination.json` |
| w2 | T-2 (table data), T-4 (block file), T-6 | `packs/authoring/blocks/ams_ticket_intake.json`, `packs/authoring/ams-w2-order-payment-investigation.json`, 15.1 tests |
- Exit gate: orchestrator runs `--finish` then `--check` once; W1 + 15.1 + library + include tests green; golden (offline fake engine) unchanged.
- Handoff: `docs/_handoff/ams-w1-intake-skills-stage-2-done.md`

### Final stage
Deploy CI (`deploy-fast.sh worker api`) → pack sync → E2E (KB Chat + manual, 3 ticket states) → golden via
ingress → senior review (G8) → security scan (G9) → user tests → commit.

## ORCHESTRATOR
Re-read spec each stage · verify gates by command · FAIL ⇒ G4.3 · write handoff · next stage.
## ERROR RECOVERY
Short agent ⇒ rerun the missing slice · infra down ⇒ restart, no mock · long job ⇒ background.
## FINAL EXIT
R/T ✅ (except T-7 deferred) · golden no regression · E2E pass · review 0 P0–P1 · scan CLEAN · commit after user confirms.
