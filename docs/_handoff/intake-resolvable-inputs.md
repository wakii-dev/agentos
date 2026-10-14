# Intake — Degrade-to-editable-draft — Execution Prompt

> Auto-generated from plan: `docs/specs/intake-resolvable-inputs.html`
> Stages: 3 (+ close-out) | Deliverables: T-1..T-8 | Mode: AUTONOMOUS (execute all)
> Platform: Kiro CLI (Variant A — `subagent` tool available)

## TASK
Stop the "make-the-LLM-perfect" whack-a-mole: make the intake build **degrade to an editable draft** with explicit, activation-blocking **resolvable inputs** instead of a hard-refuse dead-end, and make the `union` / asymmetric-join op shapes **picker-editable** so the user can resolve them in the wizard.

## WORKING DIR
`<repo-root>` (the frt-aix-bo workspace root)

## CONTEXT (≤5 lines)
- Real stuck session `ts_c2fb248f8803` (tenant fptshop, BRD_DoisoatTTOL_V4) refuses at `readiness.ok=false` with 4 `from_ref` issues + a bare `{"mode":"union"}`.
- Refuse logic: `intake_builder.py` capacity guard (~:300, `multi_source_join_issue`) does `continue`+issue → 422 dead-end (`routes_teams_propose.py:225`, intake build routes).
- FE cannot fix it: `agentOpAdapter.ts` makes `union` + asymmetric-join read-only (`canEditJoin :99-104`, merge `:107-120`).
- MR #359 fixed the builder for paired-on join (works) but from_ref + union params are prompt-only (need re-extraction) — proven by live probes (TEST 1 refuse / TEST 2 corrected build = 13 steps).

## CONSTRAINTS (hard — from steering)
- **architecture-conformance §2**: generic tier ONLY. The resolvable-input mechanism is generic (source_choice / op_param); NO per-usecase/per-BRD code, NO `build_reconciliation_*`, NO `if usecase ==`.
- **teams-wizard-architecture INV-1/INV-2**: `DraftState` (`draftReducer.ts`) is the SINGLE SoT (no sidecar useState); op-chain edits go through the SHARED `OpChainEditorCore` + `agentOpAdapter` (round-trip-safe deepEqual), NEVER a new per-step editor.
- **frontend.md P0/P1**: semantic tokens only (no raw palette); router nav; typed `lib/api.js` + TanStack Query (no raw fetch); a11y labels + focus trap on any new control.
- **infrastructure.md**: PostgreSQL only (no SQLite/mock); tests run on real PG (local kind PG via port-forward for the pytest harness).
- **Fail-loud preserved**: a draft with unresolved items MUST block Activate; genuinely-unbuildable ops (no engine op) STILL map-or-refuse. Degrade ≠ ship-silently-wrong.
- **Determinism**: an intake that builds cleanly today builds byte-identically (no spurious `unresolved`).
- Backward-compat: this is pre-golive; still, don't break the clean-build path or existing tests.

## AUTONOMOUS DECISIONS (OQ defaults — recorded per PROMPT_TEMPLATE autonomous mode)
- **OQ-1** → resolve `from_ref` **per-step** (one source dropdown per ambiguous step). Simplest, no branch-inference dependency.
- **OQ-2** → ship explicit-resolve (P1+P2); deterministic inference (P3/T-7) is **deferred** (optional follow-up), not in this run.
- **OQ-3** → op_param column pickers use `sample_columns`; **fallback to free-text** entry when samples absent (the traced session had `sample_columns=null`).
- **OQ-4** → **rescue stuck drafts**: the degrade lives in the build path, so a re-build (propose/refresh) of an already-stuck intake yields a resolvable draft. Keep deterministic; no destructive migration.
- **OQ-5** → **intake-lane only** (`build_from_mapped`); the classic lane (`compose_team_from_analysis`) degrade is a follow-up.

---

## EXECUTION — 3-STAGE CHAIN

> Orchestrator prompt. Run each stage as a blocking `subagent` DAG; verify the exit gate by command before proceeding; write a handoff file per stage. Inject W1 (Context7 — N/A here, internal-only; record so in SDD), W2 (SDD = update the spec HTML Reviewer Log + a design note), W3 (scope check), W6 (re-read spec before each stage).

### Stage 1: Backend — degrade-not-refuse + resolvable model
**Sub-agents**: 1 (backend). Deliverables T-1, T-2, T-3.
- Convert the capacity-ambiguity refuse + `multi_source_join_issue` (`intake_builder.py`) → a typed `source_choice` `unresolved` entry + a DRAFT node (placeholder ref), NOT `continue`+refuse.
- `_intake_build_transforms.py::_build_transform_op`: an incomplete-but-buildable op (e.g. `union` with empty `union_columns`) → `op_param` `unresolved` + draft node (also closes the MR#359 [P3] empty-union-fails-only-at-runtime).
- Build contract → `{ok:true, definition, unresolved:[...]}`; thread through `_intake_definition.py`, `routes_intake.py`, `routes_teams_propose.py` (draft = 200 with `unresolved`, not 422). Keep genuinely-unbuildable → refuse.
- `unresolved` item shape (generic): `{step_id, kind:"source_choice"|"op_param", label, candidates, writes}` (see spec Design §"Resolvable-input shape").

**Key files to read**: `services/runtime/ai/intake_builder.py` (Pass-2 wiring ~:265-395, capacity guard ~:300, `multi_source_join_issue`), `services/runtime/ai/_intake_build_transforms.py` (`_build_transform_op`, union branch), `services/api/_intake_definition.py`, `services/api/routes_intake.py`, `services/api/routes_teams_propose.py:150-240`, `services/runtime/ai/contract_validator.py`.

**Exit gate** (verify ALL by command):
- [ ] `build_from_mapped` on the traced intake (no from_ref, bare union) returns `ok=True` + `unresolved` with 4 source_choice + 1 op_param (NOT a refuse). Verify via standalone probe (deterministic, no PG needed): load the traced intake fixture, assert `res["ok"] and len(res["unresolved"])>=5 and res["definition"]`.
- [ ] A clean single-source intake still builds byte-identically (determinism) with `unresolved==[]`.
- [ ] A genuinely-unbuildable op (`teleport`) still refuses (`ok=False`).
- [ ] `.venv/bin/python -m pytest services/tests/test_intake_builder.py services/tests/test_contract_validator.py -q` green (PG harness).

**Handoff**: `docs/_handoff/intake-resolvable-inputs.stage-1.md` — the exact `unresolved` item schema (field names + types), build-result contract, the routes returning it, test count.

### Stage 2: Frontend — surface + resolve via shared edit surface
**Reads**: `docs/_handoff/intake-resolvable-inputs.stage-1.md`
**Assumes done**: build returns `{ok, definition, unresolved[]}`; item shape fixed.
**Sub-agents**: 1 (frontend). Deliverables T-4, T-5, T-6.
- `draftReducer.ts`: `DraftState` gains `unresolved[]` (from build) + `resolutions{}` (user input); action sets a resolution → triggers re-build; persisted + re-hydrated. NO sidecar useState.
- `agentOpAdapter.ts` + `OpChainEditorCore.tsx`: make `union` (union_columns/as) + asymmetric-join (left_on/right_on) **picker-editable**, round-trip-safe (edit→lower→raise == original). Pickers use `sample_columns`; free-text fallback.
- `TeamCreation.tsx`: a "Cần bạn xác nhận" panel listing `unresolved[]` — `source_choice`→source `<select>` (a11y label), `op_param`→mount `OpChainEditorCore`; **block "Kích hoạt"** while `unresolved` non-empty.

**Key files to read**: `services/ui/src/pages-next/teamCreation/draftReducer.ts`, `OpChainEditorCore.tsx`, `IntakeOpChainContainer.tsx`, `services/ui/src/components/builder/agentOpAdapter.ts` (+ `AgentOpChainContainer.tsx`), `services/ui/src/pages-next/TeamCreation.tsx`, `services/ui/src/lib/api.*`.

**Exit gate**:
- [ ] `cd services/ui && npx vitest run` green; new tests: adapter round-trip for union + asymmetric-join; reducer resolution → rebuild; panel renders unresolved; Activate disabled while unresolved.
- [ ] `cd services/ui && npx eslint --quiet <changed files>` clean (frontend P0/P1: no raw palette, no raw fetch, a11y labels present).
- [ ] i18n `en`/`vi` balanced for any new strings.

**Handoff**: `docs/_handoff/intake-resolvable-inputs.stage-2.md` — reducer actions added, adapter functions changed, panel component, vitest count.

### Stage 3: Verify (real session round-trip) + Senior Review + Security Scan
**Reads**: both stage handoffs.
**Sub-agents**: up to 2 (1 verify/e2e + 1 senior reviewer) then 1 security-scan.

**Resolution round-trip (deterministic E2E proxy — the definitive proof)**:
- Take the traced `ts_c2fb248f8803` intake (no from_ref, bare union). Simulate the wizard resolutions: from_ref BC_113_BRAVO / Report FRT on the branch steps + union_columns `["PaymentRequestCode","Mã đối soát"]`/as `Ma_Doi_soat` + left/right_ref on union+joins. Assert the resolved build == the hand-corrected TEST-2 result (`ok=True`, 13 steps, union op with union_columns+as). This proves the resolve loop yields a correct build on the ACTUAL failing case.
- (Optional) local-kind E2E per deploy.md §11 if LLM + the docx are reachable; else the round-trip proxy suffices.

**Senior Review** (W4 — spawn 1 sub-agent, model highest available):
```
TASK: Senior review + patch + scope completeness + tech freshness + boundary shape
ROLE: Senior architect
FILES: all changed across Stage 1+2
SPEC: docs/specs/intake-resolvable-inputs.html
REQUIREMENTS: read spec → list every R-1..R-6 deliverable; verify each exists+wired+tested+user-usable;
  fix issues directly (tag [P0]-[P3]); boundary shape check on the BE→FE contract
  (build `unresolved[]` producer ↔ draftReducer consumer: field names/case/types/nullable/enum
  coverage of `kind`); trace 1 unresolved item E2E; rerun tests after fixes (loop until 0 P0-P1).
  Verdict APPROVED only when 0 P0-P1 + 100% scope.
```

**Security Scan** (W5 — spawn 1 sub-agent before commit): scan the full diff (Stage 1+2) for secrets/PII/credentials/internal-infra; pattern + semantic; [BLOCK]/[WARN]/[INFO]; report-only. No commit if [BLOCK].

**Exit gate**:
- [ ] Round-trip: resolved traced intake builds `ok=True`, 13 steps, union correct.
- [ ] All backend + frontend tests green after review patches.
- [ ] Senior review: 0 P0-P1 remaining; scope 100%; boundary shape OK.
- [ ] Security scan: CLEAN or NEEDS_CONFIRMATION (no BLOCK).
- [ ] Spec Reviewer Log updated (Pass 1 implementation + Pass 2 review).

---

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Re-read `docs/specs/intake-resolvable-inputs.html` before each stage (W6 stay-on-track).
2. Run Stage 1 via `subagent` (blocking, role kiro_default) with the files + contract above. Sub-agent must read the exact files (not guess), keep generic-tier, write tests.
3. Verify Stage 1 exit gate by command (standalone probe + pytest with local-kind PG). Scope check (W3): each of T-1/T-2/T-3 = code+test+wired. FAIL → fix in context, re-verify, no skip.
4. Write stage-1 handoff → run Stage 2 (blocking) → verify (vitest+eslint) → scope check → stage-2 handoff.
5. Stage 3: run the round-trip proxy; spawn senior-review sub-agent (loop until 0 P0-P1); spawn security-scan sub-agent.
6. Commit LOCALLY to the isolated feature branch (NO push — branch/MR is the user's call). Report.

## VERIFICATION HARNESS
- PG for pytest: port-forward the local kind PG (`ho-agentops-infra/postgres-postgresql-0`) → set `AGENTOPS_TEST_PG_URL` (postgresql://). Deterministic build behavior verifiable via standalone `.venv/bin/python` probe (no PG) as a fast pre-check.
- Traced intake fixture: saved from CI session `ts_c2fb248f8803` (`team_sessions.data->'intake_spec'`), tenant fptshop.

## ERROR RECOVERY
- Sub-agent partial/failed → read output, identify missing items, re-run with narrowed scope.
- Context near limit → write progress to the stage handoff, note resume point.
- Test fail after a stage → fix in that stage before proceeding.
- Senior review P0/P1 → fix immediately, rerun tests, rerun review (loop).

## FINAL EXIT CRITERIA (source of truth = spec R-1..R-6)
- [ ] R-1 build degrades (draft + unresolved, no dead-end); genuinely-unbuildable still refuses.
- [ ] R-2 generic typed resolvable-input model (no per-case).
- [ ] R-3 resolve via shared OpChainEditorCore; union + asymmetric-join picker-editable.
- [ ] R-4 DraftState single SoT for resolutions (no sidecar).
- [ ] R-5 Activate blocked while unresolved; dry-run/golden-gate intact.
- [ ] R-6 determinism holds; resolved traced session == TEST-2 13-step build.
- [ ] SDD/spec Reviewer Log complete; senior review APPROVED; security scan CLEAN (no BLOCK); tests green.
