# teach-recorded-workflow-e2e — golden round 6 · R6-I (integration of R6a/b/c requests + variance)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r6i` · branch `feat/v3-teach-recorded-workflow` (uncommitted;
`contracts/` staged as instructed). No deploy, no golden, kind untouched. `cases.json` never opened (the S3-L
scorer read it as a tool; only its per-case verdicts were looked at).

## PART 1 — requests from R6a / R6b / R6c (done)

| Request | Where | What |
|---|---|---|
| R6b-1 analyzer passes the tenant policy | `ai/job_analyzer.py` (`ground_analysis(..., recipient_policy=policy)`), `api/routes_teams.py` (passes `owner_email=principal.email`) | `analyze_requirement(..., owner_email="")` new kwarg; policy = `notify_recipient_policy.for_tenant_or_closed(tenant_id, owner_emails=[owner_email])` |
| R6b-1 chat refine passes the policy | `ai/chat_requirement_change.py::prepare_analysis` | `for_tenant_or_closed(tenant_id)` (no actor e-mail on that path — tenant data + owner rows) |
| fail-closed default | `runtime/notify_recipient_policy.py::for_tenant_or_closed` (new) | no tenant / unreadable store ⇒ `RecipientPolicy.closed()` (logged), never open, never a failed analysis |
| R6b-2 activation checks domains BEFORE the workflow | `api/_teach_activation_extras.py::precheck_extras_permission(form_draft, p, *, tenant_id)` + `domain_refused`; `api/routes_teach.py` | reuses THE writer's check `routes_notify_recipients._refuse_outside_policy` (one path). Refusal ⇒ `extras_problem` 422 `VALIDATION_ERROR`, `part=notifyExtras`, `param_errors[].type = recipient_domain_not_allowed`; nothing created. The post-creation door maps `RecipientDomainNotAllowed` to the same type (was `permission_denied`). |
| R6b-3 / R6c contracts | `contracts/openapi/agentos-core.yaml` + regenerated `contracts/generated/{ts,python}` | `TeachRecordedErrorCode += recipient_domain_not_allowed` (+ meaning); PUT notify-recipients 422 described; new tag `admin-notify`, `GET/PUT /admin/notify-recipient-domains` (`NotifyRecipientDomains{tenant_id,domains[],source∈tenant/tenant_users/unknown,effective_domains[]}`, `NotifyRecipientDomainsPut{tenant_id,domains≤50}`); new op `POST /teach/{session_id}/propose` (`TeachProposeBody.accept_map_folds[1..20]`, `TeachProposeEnvelope.data.fold_proposals[]`); `MapFoldProposal`, `TeachTeamProposal.fold_proposals[]`, `TeachSessionDetail.team_proposal`. `make contracts-gen` ✓ · `git add contracts` · `make contracts-check` → "OK — in sync". |
| R6c Portal fold card | `ui-v2/src/lib/teachApi.ts` (`TeachMapFoldProposal`, `team_proposal.fold_proposals`, `teachApi.acceptMapFolds` → `api.propose(id,{accept_map_folds})`), `components/teach/teachDeviceModel.ts` (`foldProposals`, `foldBusyKey`), `components/teach/useTeachDeviceSteps.ts` (`acceptMapFold`), new `components/teach/TeachMapFoldCard.tsx` (53 LOC), `components/teach/TeachDeviceStepsPanel.tsx` (renders cards) | card "Gộp thành một bước lặp?" (question + rows) in the machine-steps panel; accept ⇒ typed client ⇒ server recomposes ⇒ `reload()` ⇒ HYDRATE. INV-1: busy / done / error go through the reducer's existing `DEVICE_ACTION_*` actions with key `map-fold:<recording_id>`; no `useState`, no copy of the team. Guides VN `#teach-device-steps` + EN `s3-param-set` (fold card) and both activation sections (domain refusal before creation). |
| R6c analyzer `target_url` | `ai/_job_analyzer_schema_parts.py::DATA_SOURCE_ITEM_SCHEMA.target_url` (schema field + one-line description; no system-prompt change) ; `ai/_analysis_grounding.py` | anti-hallucination: kept only when the person WROTE its host (`_host_written`), else dropped + event "source address not written by the person". Gives R6c rule (2) data. |

Autonomous decisions: AD-R6I-1 activation domain refusal is a 422 (`extras_problem`, coded item) not the 403 of
the permission refusal — it is a value the person corrects. AD-R6I-2 Portal reuses `DEVICE_ACTION_*` reducer
actions (same lifecycle as attach / save params) instead of new action types. AD-R6I-3 `/teach/{sid}/propose`
added to the contract as the backend op (the Portal reaches it via the existing `/v2/setup/...` forwarder).

## PART 2 — §13.3 variance analysis (round 5 g1 0.61 vs g2 0.78, same image)

Inputs: `scratchpad/r5/runs/{g1,g2}/results.jsonl` (stored analyses + live drafts). Scripts:
`scratchpad/r6i/offline.py` (re-compose, twice, current code, no model; writes `g{1,2}_offline/results.jsonl`
exactly as the runner records them: `session.team_proposal/current_graph`, `propose.data`, `specs[id]={spec,version}`),
`scratchpad/r6i/facts_diff.py` (structured-fact diff). Golden has no uploaded samples ⇒ `samples=[]` live = offline.

1. **Composition is deterministic (b = 0 cases).** Each of the 46 stored analyses composed twice ⇒ identical draft
   (46/46); the offline draft equals the live draft node+edge-for-node for **23/23 cases in both runs**.
2. **Analyses differ in 15/23 cases** between g1 and g2 (8 identical: tc02 04 08 13 15 18 20 23); 9 of the 15 give
   a different draft (tc01 03 06 07 10 11 14 21 22).
3. **Score flips g1→g2: tc03 ✗→✓, tc06 ✓→✗, tc07 ✗→✓, tc10 ✗→✓, tc14 ✗→✓, tc21 ✗→✓** (tc01 fails both, different
   failure detail). Attribution:
   * **(a) LLM extraction — 5 flips + tc01:** tc07 second source `upload input`→`output`; tc14 same; tc10 `iterate`
     present→absent; tc21 rule present→absent (+ extra input source); tc06 3 fetch ops instead of 1 + rule lost;
     tc01 ops 5↔6 / sources / gates.
   * **(c) code version, not the model — tc03:** raw facts identical; only the op VERDICT differs (g1 ran before
     AD-R5-6). So g1 vs g2 was partly a code delta.
   * **(b) composition — 0.**
4. **Offline re-score with CURRENT code (R6a+b+c+I in tree):** g1-analyses **strict 0.6087 / lenient 0.8709**,
   g2-analyses **strict 0.7826 / lenient 0.9253** — identical to the live scores. Current composition changes no
   verdict on stored analyses: R6a / R6b act at analysis time (repair turn, recipient policy in grounding — not
   replayable offline: the requirement text is not stored), R6c folds need a binding or a `target_url` the stored
   analyses lack. ⇒ round 6's effect is only measurable live.
5. Wording vs facts: only 48/76 source names and 83/99 (kind, quote) pairs match between the two runs even where
   the facts agree ⇒ any vote must be on structure, not names/quotes.

**Verdict: (a) dominates** (every score flip with a model cause; composition stable) ⇒ PART 3.

## PART 3 — extraction stabilisation: k-answer consensus (Validation tier, no prompt change)

New `services/runtime/ai/_analysis_consensus.py` (342 LOC):
* `DEFAULT_SAMPLES = 3` (documented constant), `MAX_SAMPLES = 5`, tenant override `tenant_config`
  `analyzer.consensus_samples` (same mechanism as `devices.session_probe_lead_minutes`; malformed / out of range ⇒
  default; `1` = off). `samples_for(tenant_id)`.
* `sample_concurrently(fn, k)` — `ThreadPoolExecutor`, each answer in a copy of the caller's context with
  `CURRENT_SAMPLE=i`; results in SUBMISSION order; a raising answer is left out.
* `consensus(answers, text)` — name/wording-free fact keys: source `(role, access_method, n)` + detail (iterate key
  + values, fixed values, run-param keys, tool, group, site host); op `(kind, sentence of the person's text the quote
  points at, n)` + detail (rule kinds: `_op_grounding.rule_evidence` — the gate's reader); gate `(sentence|role)`;
  system action `(tool, host)`; business-rule check; notify `requested` + each recipient. `need = valid//2+1`.
  Identity kept with ≥ need; detail = majority. Ties: rule op ⇒ kept with `open_question` (gate holds ⇒
  `rule_questions`, R-9); split source ⇒ dropped + a `clarification_needed` question; split notify ⇒ no message +
  question; other minorities dropped. Output = the answer agreeing most with the majority (ties by content hash ⇒
  any order of the same answers gives the same analysis, wording included), minority facts removed, missing majority
  facts inserted after their donor predecessor. Counter `agentos_analysis_consensus_facts_total{verdict}`.
* `job_analyzer.analyze_requirement`: the existing call + ONE repair is now `_sample()` (each answer is
  unredacted for the vote); k answers concurrently through the same `LLMService` (same feature, temperature 0,
  default token cap, tier timeout, llm_slot); all failed ⇒ the first error (⇒ `LLM_UNAVAILABLE` as before); event
  `analysis_consensus: v/k answer(s) · d dropped · a asked · r taken from the majority`. `_call_llm` adds
  `metadata.consensus_sample` (each answer = its own `ai_invocations` row via the gateway's `_audit`). Then
  normalize → ground → validate unchanged.
* Sanity on the 46 real stored analyses (`scratchpad/r6i/consensus_sanity.py`): consensus([a,a,a]) == a (23/23);
  majority(a,b,a) composes the same draft for every order (23/23 order-independent).

## Tests (PG :5434, `-n 0`, worker `teach_r6i`)
* New `test_teach_rec_r6i_wiring.py` **8 passed**; new `test_teach_rec_r6i_consensus.py` **15 passed**.
* Red-when-reverted (`scratchpad/r6i/mut.py`, in place + restored): **10/10 RED** — k forced 1 (4 fail), no vote (9),
  presence-tie guessed (1), detail-tie guessed (1), index tie-break (1), untagged calls (1), analyzer closed policy
  (2), chat closed policy (1), no activation precheck (1), ungrounded target_url (1). FE: 3/3 RED (card not
  rendered 2, hook not calling the client 2, wrong body key 1).
* Edited existing tests (they pin ONE answer's call/repair contract): `test_teach_rec_r6a_gate_repair.py`,
  `test_teach_rec_r4c_sampling.py`, `test_job_analyzer_repair.py`, `test_teach_rec_r2y_grounding.py` — autouse
  fixture `DEFAULT_SAMPLES=1` (+`import pytest`); assertions unchanged. Without it 10 fail (call counts ×3,
  sequential fakes split across answers) — expected.
* FE: `npm run check:fe` exit 0 (lint, tokens 0 violations, tsc, e2e tsc); `vitest` **101 files / 826 passed**
  (new `teachMapFold.test.tsx` 6).
* `make contracts-check` OK. `ruff` clean on every changed .py. Sizes: consensus 342, job_analyzer 498 (≤500),
  routes_teams 599 (= baseline ceiling 599), others well under; no env reads; no `tax|hoadon|reconciliation`
  names; `secret-scan.sh` on changed paths BLOCK 0 WARN 0 CLEAN. Stdlib only (concurrent.futures, contextvars,
  hashlib) — Context7 not needed.
* **Regression** (131 files: every test importing a module changed by R6a/b/c/I + all `test_teach_rec*.py` +
  `test_guard_surfaces.py` + `test_teach_compose_golden_score.py`; `scratchpad/r6i/files.txt`, log `regr.log`):
  **1995 passed, 6 failed** → 4 were mine (`test_routes_teams.py::TestRunAnalysisUnit` ×3,
  `test_teams_analysis_error.py` ×1: `_run_analysis(principal=None)` ⇒ `principal.email` AttributeError) — fixed
  (`getattr(principal, "email", "")`), rerun of those files green. Remaining 2 =
  `test_delete_sample_file.py::TestDeleteSampleFileLegacyShape::test_legacy_shape_clears_on_delete` and
  `test_rc6_recording_bind_trial.py::…::test_mode_b_trial_replays_taught_recording` — **fail identically on a
  clean HEAD worktree** (`git worktree add --detach … HEAD`, removed after) ⇒ pre-existing, not this branch's work
  (rc6 already reported by R6c).

## Expected golden effect (not measured — orchestrator runs it; run ≥ 2 times)
* Variance band should shrink: a fact now needs 2 of 3 answers. Cost: 3× analysis tokens (≈ +2 calls, concurrent,
  ~same wall time unless `llm_slot` queues). tc07/tc10/tc14/tc21 should land on the majority shape; tc06/tc01
  depend on whether the majority carries the rule (R6a repair now runs per answer).
* tc22 now meets R6b's policy at analysis time (live only).

## Debt (for the ledger — orchestrator writes it)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P2 | ai/obs | `ai_invocations` stores no generic metadata column ⇒ `consensus_sample` is not persisted (rows exist per answer, not tagged) | add a `metadata_json`/`sample_index` column to `ai_invocations` |
| P2 | ai/perf | 3× analysis tokens; under a small `llm_concurrency` cap concurrent teach sessions queue (90 s analyze deadline) | measure p95 analyze latency on vLLM; tune `analyzer.consensus_samples` per tenant |
| P3 | ai/teach | consensus votes on the pre-grounding answer; an answer whose quote is not verbatim falls back to its own words as identity (less agreement) | vote on the gate's verified quote span once the gate exposes it |
| P3 | api | `routes_teams.py` sits at its 599 ceiling | split the analyze background task out on next touch |
| P2 | test | pre-existing red on HEAD: `test_delete_sample_file.py::…legacy_shape_clears_on_delete`, `test_rc6_recording_bind_trial.py::…mode_b_trial_replays_taught_recording` | triage separately |

## REQUESTS TO OTHER OWNERS
None open. (R6b's "pass actor e-mail as owner_emails" done for the analyze route; the chat refine path has no actor
e-mail in `TurnState` — default to tenant data / owner rows.)

## Files changed (this agent)
`services/runtime/ai/_analysis_consensus.py` (new) · `services/runtime/ai/job_analyzer.py` ·
`services/runtime/ai/chat_requirement_change.py` · `services/runtime/ai/_analysis_grounding.py` ·
`services/runtime/ai/_job_analyzer_schema_parts.py` · `services/runtime/notify_recipient_policy.py` ·
`services/api/routes_teams.py` · `services/api/routes_teach.py` · `services/api/_teach_activation_extras.py` ·
`contracts/openapi/agentos-core.yaml` + `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` ·
`services/ui-v2/src/lib/teachApi.ts` · `services/ui-v2/src/components/teach/{TeachMapFoldCard.tsx (new),
TeachDeviceStepsPanel.tsx,useTeachDeviceSteps.ts,teachDeviceModel.ts,teachMapFold.test.tsx (new),
teachDeviceSteps.test.tsx}` · `docs/guide/user-guide.html` · `docs/guide/agentops-user-guide.html` ·
tests: `test_teach_rec_r6i_wiring.py` (new), `test_teach_rec_r6i_consensus.py` (new), 4 existing (fixture above).
