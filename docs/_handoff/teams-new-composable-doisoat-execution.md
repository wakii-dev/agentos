# Teams/new — Composable Đối-soát (base ops, no workaround) — Execution Prompt

> Auto-generated from plan: `docs/plans/teams-new-composable-doisoat-2026-06-20.html`
> Stages: 3 | Goal: a user DESCRIBES a BI↔CQT đối-soát in teams/new → AI composes a chain of EXISTING base ops → runs → produces the CORRECT result (golden 10108 matched / 1 lệch), verified on the REAL UI. No hand-built team, no bespoke domain op, no hotfix/workaround.
> Rules: `.kiro/steering/PROMPT_TEMPLATE.md` (W1–W6) + `workflow.md` + `infrastructure.md` (PG-only) + `deploy.md` (kind cluster E2E).

## TASK
Make teams/new genuinely capable of composing a CORRECT tax đối-soát from the EXISTING generic base ops (transform / merge / derive_column / reconcile / aggregate / filter / report) — fixing only the real gaps (recording-bind RC-6, extractor fidelity, golden-gate, composition ergonomics). The seeded `finance.tax_reconciliation.v2` (TaxReconciler) is the GOLDEN REFERENCE (10108/1) to validate against — NOT modified, NOT the answer.

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`  (branch `harden/uc10-succeed`, MR #261 → `ci`)

## CONTEXT (≤5 lines)
- Double-checked: base ops ALREADY express the đối-soát — `reconcile` has composite key + key_normalize + outer-join 4-case (match/mismatch/missing_left/missing_right = Phan_loai) + compare_fields + tolerance; `merge mode=concat` was built for "gộp 6 file CQT" (pd.concat union + expected_parts + dedupe); `derive_column` makes the composite MAP; `transform`/filter + `aggregate` do the rest.
- The composing chain: `transform(rename per CQT→canonical)→merge(concat+dedupe)→derive(MAP on BI+CQT)→reconcile(key=[MAP],key_normalize,compare_fields,tolerance=100)→filter→report`.
- Real gaps only: (W-A) prove + minimally-config-enrich the existing chain to hit 10108/1 on real FAF001; (W-B) a composable "đối-soát" preset in OpChainEditor; (W-C) RC-6 recording-bind (taught recording not bound into the op → trial simulates); (W-D) extractor composes the right chain; + golden-gate.
- Data: `docs/requirements/af/fptshop/cqt/{bi_faf001_17052026.csv, cqt_hddt_0..2, cqt_mtt_0..2}.xlsx`; golden `…/DS_HD_Lech.xlsx`. Real-UI on kind (`https://agentops.test`, finance.lead/demo). PG harness: `tmp/.test_pg_url` (pf 5433).

## CONSTRAINTS (respect the codebase — do NOT drift)
- **Build from architecture, NO new domain/bespoke op, NO hotfix/workaround.** Leverage existing ops (`services/runtime/operations/*`). Enrich an existing op's CONFIG only if the composition genuinely cannot express a step — prove why first. NEVER a tax-specific op; the đối-soát must be a CONFIGURED chain of generic ops reusable for cash/ewallet.
- **No silent-green AND no silent-wrong.** The golden-gate (v2 = 10108/1, via the R-10 `expected` diff in `routes_intake` dry-run) is the correctness gate: a composed chain that doesn't match the golden FAILS LOUD (actual vs expected). A missing/empty source fails loud.
- **Do NOT touch** `services/domain/tax_reconciliation/*` (golden reference) or the seeded v2 team.
- **PG-only**; psycopg; no SQLite. No scattered `os.environ` outside `services/api/config.py`. Files <500 LOC.
- **Verification is REAL-UI Playwright** on the kind cluster (`deploy.md §11`), as an end-user (interact with elements, enter data, confirm displayed results) — not pytest/API alone. Redeploy before testing (`./scripts/deploy-fast.sh --helm api ui` + rollout-restart to pick up the `:dev` image).
- **Commit hygiene:** small commits, `.githooks/pre-commit` CLEAN (no `--no-verify`); branch `harden/uc10-succeed`; W5 security-scan sub-agent before push; MR → `ci`.

## EXECUTION — 3-STAGE CHAIN
> ⚠️ Orchestrator prompt. Run each stage as a blocking `subagent` DAG (Variant A). Each sub-agent: W1 Context7 (pandas merge/indicator/tolerance idioms) before coding; W2 write the SDD section alongside code at `docs/design/teams-new-composable-doisoat.html`. Verify each exit gate BY COMMAND (W3) before proceeding.

---

### Stage 1 — Foundation: prove the chain on existing ops + RC-6 recording-bind
**Sub-agents (2 parallel):**
- Agent A (runtime, W-A): PG/integration test running the chain on the REAL FAF001 files via EXISTING ops only — `transform`(rename 6 CQT hddt/mtt → canonical) → `merge`(mode=concat, expected_parts=6, dedupe_key) → `derive_column`(MAP composite) on BI+CQT → `reconcile`(key=[MAP], key_normalize, compare_fields, tolerance=100) → `filter` → `report` — assert it reproduces golden **10108 matched / 1 lệch**. If a step genuinely can't express a behavior, ENRICH that op's CONFIG minimally (config-driven, reusable) — document why; NO new op. Compare vs `services/domain/tax_reconciliation/reconciler.py` (reference only).
- Agent B (runtime, W-C / RC-6): make a TAUGHT recording bind into the op + the Mode-B trial replay it. Root cause: op keeps `recording_id='rec_pending_*'` (`recording_bindings={}`, `config_draft.recording_id=None`) → `trial_recording._replay_recording_fetch` → simulated. Fix teach→session write-back (`routes_recording`/`routes_teams`) + make the trial resolve `rec_pending`→real via the SAME BUG-v3 mechanism build/activate uses (`spec_workflow._apply_recording_binding` / `routes_teams._hydrate_recording_bindings` / `spec_inputs._REC_PENDING_PREFIX`). Reuse, don't duplicate.

**Context7 (W1):** pandas (`merge(how='outer', indicator=True)`, `concat`, numeric tolerance).
**SDD:** `docs/design/teams-new-composable-doisoat.html` (Stage-1 section).
**Key files:** `services/runtime/operations/{merge,reconcile,derive_column,transform,aggregate}.py`, `services/runtime/specs/interpreter.py`; `services/runtime/ai/{trial_runner,trial_recording,spec_inputs,spec_workflow}.py`, `services/api/{routes_recording,routes_teams}.py`; `services/domain/tax_reconciliation/` (READ-ONLY).
**Exit gate (verify ALL by command):**
- [ ] PG test: existing-ops chain on real FAF001 → **10108 matched / 1 lệch** (matches golden).
- [ ] Any op change is a CONFIG enrichment on an existing op (no new op); each touched file <500 LOC.
- [ ] On a taught session, `POST /api/v1/teams/{sid}/trial mode=real` → fetch agent = `executed` (NOT simulated), data flows downstream.
- [ ] New + existing operations/interpreter/trial tests pass on PG.
**Handoff:** `docs/_handoff/composable-doisoat-stage-1-done.md` (the exact op-chain + config that hits 10108/1; the RC-6 fix points; evidence).

---

### Stage 2 — Compose + ergonomics: extractor builds the chain + golden-gate + preset
**Reads:** `docs/_handoff/composable-doisoat-stage-1-done.md`. **Assumes done:** the existing-ops chain hits 10108/1; taught recording replays.
**Sub-agents (2 parallel):**
- Agent A (runtime/AI, W-D): make `intake_extractor` (+ `_intake_extractor_prompt`) compose the Stage-1 op-chain from a multi-source đối-soát doc. Wire the golden-gate: the `routes_intake` dry-run R-10 `expected` diff vs `DS_HD_Lech.xlsx` FAILS LOUD on a non-matching composition (never fake-green).
- Agent B (FE, W-B): add a composable "đối-soát" preset in `OpChainEditor` (the Stage-1 chain shape) so a user fills only columns/keys/tolerance — reusable for tax/cash/ewallet by config.

**Exit gate:**
- [ ] Driving teams/new (API) with a đối-soát doc → extractor proposes the existing-ops chain; dry-run on real FAF001 **matches golden 10108/1** (or fails loud actual-vs-expected).
- [ ] The preset lets a user assemble the chain by config (verified by composing a SECOND đối-soát shape, e.g. cash/ewallet, from the same ops).
- [ ] Tests pass on PG; intake regression green.
**Handoff:** `docs/_handoff/composable-doisoat-stage-2-done.md`.

---

### Stage 3 — Real-UI proof + Senior Review + Security Scan
**Reads:** both prior handoffs.
**Orchestrator drives directly (re-diagnose), then spawns review + scan:**
1. `./scripts/deploy-fast.sh --helm api ui` + rollout-restart (pick up `:dev` images). Verify pods Ready + routing 200.
2. Real-UI Playwright (real browser, finance.lead, end-user — interact, enter data, confirm displayed results): `/teams/new` → describe the đối-soát + upload the FAF001 sample (+ teach the portal fetch if proposed, now that RC-6 replays) → dry-run GREEN matching golden → activate → run → verify the result **= 10108/1** (or blocked@approval with the correct DS_HD_Lech report). Spec in `services/ui/e2e/usecases/`. Screenshot each screen; OPEN the screenshots to confirm displayed results.
3. Prove tier-2: assemble a SECOND đối-soát (different sources/config) from the SAME base ops on the real UI (no new op, no bespoke team).
4. If anything breaks: read worker/api logs + run state, name the NEW root cause, fix at the SEAM (existing-op config / extractor / RC-6) — root-cause, no workaround — redeploy, re-run. LOOP to the gate.

**Senior Review (W4 — spawn 1 sub-agent, opus):** review all changed files + the plan; correctness, boundary-shape (op config↔interpreter↔FE preset; recording-bind producer↔consumer; extractor chain↔op params), error-handling (fail-loud, no masking), tech-freshness (Context7), scope, AND the no-bespoke-op / no-workaround invariant. Fix findings [P0]–[P3]; rerun tests on PG + the real run; loop until 0 P0/P1.
**Security Scan (W5):** scan the full diff (secrets/PII/internal-infra) before push — BLOCK on any finding.

**Exit gate (FINAL):**
- [ ] REAL UI: user describes đối-soát → teams/new composes the existing-ops chain → runs → **= golden 10108/1** (or blocked@approval with the correct report), verified on run-detail + `GET /api/runs/{id}` + artifact + screenshots. No silent-wrong.
- [ ] A SECOND đối-soát shape composed from the SAME base ops by config (tier-2 proof).
- [ ] No new domain/bespoke op; all changes are existing-op config enrichments / extractor / RC-6 / FE preset.
- [ ] RC-6: a taught portal-fetch team trials-replays → activates → runs.
- [ ] Tests pass on PG; senior review APPROVED (0 P0/P1); security CLEAN; SDD complete; pushed to MR → `ci`.
- [ ] Cluster restored (no throwaway env/kubectl-set; port-forwards stopped; tmp cleaned).
**Handoff:** `docs/_handoff/composable-doisoat-done.md`.

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Re-read the plan (W6).
2. Run Stage 1 via `subagent` (blocking, opus, 2 parallel). Each sub-agent prompt MUST say: "Context7-verify pandas before coding; build from EXISTING ops — NO new/bespoke op; no hotfix/workaround; PG-only; golden-gate fail-loud; no silent-wrong."
3. Verify each exit gate BY COMMAND + scope check (W3). PASS → handoff → next. FAIL → fix in-context, re-verify, never skip.
4. Stage 3 is an iteration loop: deploy → real-UI Playwright → if not at gate, diagnose the NEXT root cause → fix at the seam → redeploy → re-run. Same hard blocker ≥3× despite distinct attempts → write it up (evidence + unblock) + stop that lane; else continue to green.
5. Stage 3 ends with senior review (W4) + security scan (W5) before push.

## ERROR RECOVERY
- Chain misses 10108/1 → diff vs `reconciler.py` (reference) for the missing CONFIG (key_normalize / tolerance / dedupe / MAP composition) — enrich the op CONFIG, not a new op.
- Trial still simulates after RC-6 → re-check teach→session write-back + the trial binding resolution; verify the recording has a green test-run download or in-process replay.
- Extractor composes a wrong chain → non-deterministic; the golden-gate must catch it (fail-loud) + the OpChainEditor preset lets the user fix — do NOT loosen the golden-gate.
- Context near limit → write progress to the current handoff + resume point, continue.

## FINAL EXIT CRITERIA (source of truth = plan §7)
A real user, on the real UI, describes a BI↔CQT đối-soát → teams/new composes a chain of EXISTING generic base ops → runs → produces the CORRECT result (golden 10108/1) or fails loud; the same base ops compose a second đối-soát by config; no new bespoke op, no hand-built team, no workaround; RC-6 fixed; SDD done; senior review APPROVED; security CLEAN; MR → `ci`; cluster restored.
