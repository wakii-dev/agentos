# Tech-Debt Burndown — Progress / Handoff (durable memory)

> Plan: `docs/plans/techdebt-burndown.html` · Ledger: `docs/techdebt/TECHDEBT.md`
> Started 2026-08-14. Autonomous execution by Kiro. Update after every batch.

## Base state
- Branch: `chore/khoipd-techdebt-burndown` off `ci` @ `b87ce60c`.
- User's prior WIP (structured-error-contract, 146 files) parked at `git stash@{0}`
  on `feat/khoipd-harness-northstar-t2`. Restore: `git checkout feat/khoipd-harness-northstar-t2 && git stash pop`.
- Ledger @ ci: 164 items → **61 Open + 2 In-progress + 7 Deferred = 70 unresolved** (11 P1 / 31 P2 / 21 P3 active).

## Verification lane (how to run tests)
- Backend real PG (REQUIRED by PG-only harness): throwaway container
  `docker run -d --name agentops-testpg -e POSTGRES_USER=agentops -e POSTGRES_PASSWORD=agentops -e POSTGRES_DB=agentops -p 15432:5432 postgres:16`
  then `export AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@localhost:15432/agentops`.
  Run: `.venv/bin/python -m pytest -p no:cacheprovider -o addopts='' <files> -q -ra`.
  Sanity confirmed: `test_fresh_db_migrate_pg.py` 3/3 green.
- FE: `cd services/ui && npx vitest run <files>` (node_modules present, node v26).
- E2E-on-cluster: kind `ho-agentops` up, but full record-from-UI/portal/Keycloak flow
  can't be driven autonomously → E2E-only closure is BLOCKED (document, don't fake-close).
- Cleanup at end: `docker rm -f agentops-testpg`.

## Triage (all 63 active items)

### AUTO — code-burnable now, verifiable here
Security/config: TD-0110(P1 dev-auth allowlist), TD-0112(P2 env normalize, same code as 0110),
  TD-0149(P1 redact raw exceptions), TD-0148(P1 WS bearer→short ticket; FE+API).
Tenant/isolation: TD-0083(P1 write-door tenant predicate+CAS), TD-0085(P2 raw-SQL via store),
  TD-0075(P2 revoke audit event), TD-0076(P3 double vault read).
AgentOps: TD-0154(P1 invocation FK/registry identity — generic boundary fix).
DB/migration: TD-0122(P2 narrow migration excepts), TD-0123(P2 _write_meta COALESCE),
  TD-0160(P2 seed fail-per-record+rename), TD-0161(P2 phase4 DDL schema-aware guard),
  TD-0124(P3 sync DB off event loop).
File-splits: TD-0035(replay_engine), TD-0058(routes_runs_views/_runs_helpers), TD-0082(api.ts),
  TD-0092(P1 TeamCreation.tsx — big), TD-0091(draftReducer), TD-0094(frontierBatchIndex),
  TD-0114(config.py split + bi_client pool).
FE arch: TD-0067(queryKeys SoT), TD-0080(producers via adapter), TD-0069(SessionsTile probe lift),
  TD-0071(authToken/tenantId accessors).
Misc backend: TD-0078(lowercase source_system+migration), TD-0079(login_url validation on write),
  TD-0077(re-probe rate-limit bypass), TD-0044(analysis_error_canonical SSE+FE),
  TD-0051(browser_pool fail-fast; alert=devops), TD-0053(Mode A sample→agent match+fail-loud),
  TD-0158(REDACTION_FAILED status), TD-0141(suppression shared-state, optional).
Code part only (E2E verify blocked): TD-0163(wire probe into record-confirm),
  TD-0162(surface replay status=='failed' fail-loud — safe default; B-confirm for exact semantics),
  TD-0034(generic settle-wait after nav click).

### DECISION-needed (product/arch/UX/B) — document, don't code blind
TD-0027(readiness gate+copy), TD-0068(offline payload transport), TD-0139(browser-worker /metrics arch),
TD-0140(portal_catalog tenant scope), TD-0104(dangling trial_run_id release UX), TD-0159(& concat vs boolean),
TD-0144(TLS reason vocab; couples dashboard), TD-0151/0152(column_formats registry/parity), TD-0145(probe DOM signal).

### STAGE-OWNED (trial wire contract, Stage 18/3B) — coordinated FE+BE contract change
TD-0090, TD-0100, TD-0101, TD-0102, TD-0103, TD-0105. (Do safe subset: declare types / boundary-shape only.)

### DEVOPS-blocked (no Vault/GitOps/CI access)
TD-0001(secrets→Vault+rotate), TD-0054(proxy CA into image), TD-0089(rotate kind pw),
TD-0111(CI env in GitOps), TD-0142(render-helm G4 prod default), TD-0055(bridge retire when 0054).

### E2E-cluster-blocked (full closure)
TD-0164(multi-replica record E2E), + E2E-verify parts of TD-0034/0162/0163.

### Deferred-by-design (leave as-is)
TD-0008, TD-0009, TD-0012, TD-0021, TD-0037, TD-0150, TD-0153.

## Batch plan + status
- [x] B1  DONE ecc949b0: TD-0110(already-done), TD-0149, TD-0122, TD-0123, TD-0161. TD-0112→deferred(coupled TD-0114). [moved 0122/0123/0161 up from B3]
- [x] B2  DONE 582424b5: TD-0083(already), TD-0140(already), TD-0085, TD-0075, TD-0076
- [x] B3  DONE 7d3273e3: TD-0154, TD-0160, TD-0124, TD-0051
- [ ] B4  E5/AgentOps P1: TD-0154
- [ ] B5  E3 reliability code: TD-0163, TD-0162(safe), TD-0034 (+E2E blocked note)
- [ ] B6  E1 file-splits backend: TD-0035, TD-0058, TD-0114(config.py)
- [x] B4  DONE 77f7aa72: TD-0053, TD-0078, TD-0079(already), TD-0077, TD-0158  | remaining misc: TD-0044, TD-0141, TD-0144
- [ ] B8  E2 WS ticket: TD-0148
- [ ] B9  E1/E6 FE: TD-0082, TD-0092, TD-0091, TD-0094, TD-0067, TD-0080, TD-0069, TD-0071
- [ ] B10 Document blocked (DevOps/E2E/DECISION/STAGE-OWNED) into ledger + escalation notes
- [ ] B11 Consolidate: full test run, security scan, ledger status updates, final report

Each batch: implement → tests green → senior-review (self or sub-agent) → security-scan → commit `fix(td): … (TD-xxxx)` → update ledger Status=Done(<commit>) → tick here.

## Execution log
- 2026-08-14 B1 → commit ecc949b0. 5 items Done, 1 deferred. Pre-commit gate green. Pattern proven: audit→fix→real-PG test→scan→ratchet→commit→ledger.
- 2026-08-14 B2 → commit 582424b5. 5 items Done (2 already-done verified). Noted: routes_recording.py has 7 pre-existing bare-except (candidate future TD).
- 2026-08-14 B3 → commit 7d3273e3. 4 items Done (incl P1 TD-0154 invocation-FK decouple + migration). 14 items total closed. Ratchet caught routes_runs_views +3→net-zeroed.
- 2026-08-14 B4 → commit 77f7aa72. 5 items Done. 19 total closed (TD-0110/0149/0122/0123/0161/0083/0140/0085/0075/0076/0160/0124/0154/0051/0078/0079/0077/0158/0053). Ratchet caught conftest.py +6→inlined net-zero. Note: conftest.py 1232 & routes_intake 438 at ceiling (candidate splits).

## FINAL DISPOSITION (session 2026-08-14) — 5 commits on chore/khoipd-techdebt-burndown
Commits: ecc949b0 · 582424b5 · 7d3273e3 · 77f7aa72 · 2714d066

### DONE — verified real-PG + committed (19)
TD-0110, TD-0149, TD-0122, TD-0123, TD-0161 (B1) · TD-0083, TD-0140, TD-0085, TD-0075, TD-0076 (B2) ·
TD-0154, TD-0160, TD-0124, TD-0051 (B3) · TD-0053, TD-0078, TD-0079, TD-0077, TD-0158 (B4)
(TD-0110/0083/0140/0079 were verified ALREADY-DONE on ci — status corrected, not re-implemented.)

### CODE LANDED, E2E-on-cluster PENDING human verify (1)
TD-0163 (probe wired into record-confirm; +5 unit tests committed in B5)

### CODE-READY (spike, unit-tested) but BLOCKED on file-split ratchet — NOT landed (2)
TD-0162 → needs browser_worker.py split (610 ceiling) then land fail-loud replay surface
TD-0034 → needs TD-0035 replay_engine.py split (1292 ceiling) then wire the bounded settle helper
TD-0112 → needs TD-0114 config.py split (1284 ceiling) then apply the env field_validator

### REMAINING code-burnable (not started; safe follow-up, do file-splits FIRST)
File-splits (E1): TD-0035, TD-0058, TD-0114, TD-0092, TD-0082, TD-0091, TD-0094, TD-0041
FE arch (E6): TD-0067, TD-0069, TD-0071, TD-0080, TD-0148
Misc/obs: TD-0044, TD-0141
Trial-contract (STAGE-18-coupled, needs coordinated FE+BE wire change): TD-0090, TD-0100, TD-0101, TD-0102, TD-0103, TD-0105

### BLOCKED — cannot close autonomously (route to owner)
DevOps (Vault/GitOps/CI, no access): TD-0001, TD-0054, TD-0089, TD-0111, TD-0142 (+ TD-0055 retire when 0054)
E2E-on-cluster (multi-replica record, real portal): TD-0164
Human/product DECISION: TD-0027, TD-0068, TD-0139, TD-0104, TD-0159, TD-0144, TD-0151, TD-0152, TD-0145
Deferred-by-design (leave): TD-0008, TD-0009, TD-0012, TD-0021, TD-0037, TD-0150, TD-0153

### Test lane cleanup
`docker rm -f agentops-testpg` when done (kept running for resume).

## B6 (session 2026-08-15) — worker-side file-split unlock
- replay_engine.py 1292→732 (split → replay/resolve|reveal|dates|diagnose.py); browser_worker.py 610→568 (→ browser_worker_artifacts.py). baseline TSV lowered.
- LANDED: TD-0035 (split, Done), TD-0034 (settle-wait, Done), TD-0162 (fail-loud replay, code landed → In-progress E2E-pending). 94 tests green; ratchet PASS.
- Still blocked-on-split: TD-0112 (needs TD-0114 config.py split — next).

## B7 (2026-08-15) — config split unlock (commit afaba9e0)
- config.py 1284→1171 (_Fallback → config_fallback.py verbatim + re-export; 117 names/242 sites preserved; app import OK). TD-0114 size-portion DONE (AST sub-items a/b still Open). TD-0112 env field_validator LANDED → Done.
- Fully Done now: 22. Code-landed E2E-pending: TD-0162, TD-0163. Commits: ecc949b0,582424b5,7d3273e3,77f7aa72,2714d066,b34dd53a(docs),37a357d9,afaba9e0.
- Next: TD-0058 (/runs split), then FE (TD-0092/0082/0091/0094/0067/0069/0071/0080/0148), trial-contract (0090/0100-0105), misc (0044/0141). Blocked: DevOps/E2E/DECISION per disposition above.

## B8 (2026-08-15) — /runs split (commit a216faaf)
- TD-0058 Done: routes_runs_views 512→246 (+routes_runs_reports 297) / _runs_helpers 721→139 (+_runs_step_io/_runs_dag_builders/_runs_dag_edges). Both removed from baseline. Ledger: Done 115, Open 37, In-progress 3 (0162/0163 code-landed E2E-pending; +1 pre-existing), Deferred 7.
- Pre-existing red tests on ci (NOT mine, proven at clean HEAD): test_run_step_io_log::test_step_io_log_persisted_and_handoff_chain + test_temporal_ai_generated frame-envelope. Candidate follow-up TD.
- Next FE: arch cluster TD-0067/0080/0071/0069/0094 (this stage) then big splits TD-0092(TeamCreation 3449)/0082(api.ts) + TD-0091, then trial-contract 0090/0100-0105, misc 0044/0141.

## B9 (2026-08-15) — FE arch consolidation (commit 8d36fdbd)
- TD-0067/0080/0071/0094 Done, TD-0069 already-done. lib/queryKeys.ts + lib/authToken.ts + telemetry.tenantId() + teamCreation/trialBatch.ts. tsc clean, vitest 1825 green. Ratchet caught api.ts/RecordingReview/RecordingStudio +1 → folded imports net-zero.
- REMAINING code-burnable (next session, fresh context): big FE splits TD-0092(TeamCreation 3449 — respect teams-wizard INV-1/INV-2)/TD-0082(api.ts 1797)/TD-0091(draftReducer)/TD-0041(routes_workflows+FE test); trial-contract STAGE-18 TD-0090/0100/0101/0102/0103/0105 (coupled wire change); misc TD-0044/0141; TD-0114 AST sub-items a/b.
- BLOCKED (owner): DevOps 0001/0054/0089/0111/0142/0055; E2E 0164 + E2E-verify 0162/0163/0034; DECISION 0027/0068/0139/0104/0159/0144/0151/0152/0145.

## B10 (2026-08-15) — api.ts split (commit d534047c)
- TD-0082 Done: api.ts 1797→45 barrel + 14 lib/api/ domain modules; 181 methods + 43 exports preserved (tsc clean gate); error-contract baseline regenerated for 1 verbatim-moved line. api.ts removed from baseline.
- TOTAL FULLY DONE THIS BURNDOWN: 29 (+ TD-0162/0163 code-landed E2E-pending). Ledger Done 92→121, Open 61→31.
- REMAINING CODE-ABLE: big/risky (fresh context) TD-0092(TeamCreation 3449, respect wizard INV), TD-0041(routes_workflows 1003 + test split), TD-0091(draftReducer); boundary/medium TD-0044(analysis SSE canonical), TD-0100/0102(trial typing), TD-0114b(bi_client pool); low/optional TD-0141.
- BLOCKED (owner): DevOps 0001/0054/0089/0111/0142/0055; E2E 0164 (+E2E-verify 0162/0163/0034); DECISION 0027/0068/0139/0104/0159/0144/0151/0152/0145; STAGE-18 lifecycle 0090/0103/0105.

## B11 (session 2026-08-15) — trial-contract boundary/typing cluster (commit dda58239)
- TD-0044/0100/0101/0102 all DONE (4 items). One commit, 18 files (+2 new: `_teams_analysis_error.py`, `test_teams_analysis_error.py`).
- **TD-0044** (P3, SSE canonical analyze error): `_fail_analysis` builds+persists+emits `analysis_error_canonical` (RFC-9457) on the `analysis_failed` SSE event + GET team-detail; new `error_handlers.build_problem_dict` (extracted from `_problem_response`, behavior-preserving); registered `ANALYSIS_TIMEOUT`(504)/`ANALYSIS_FAILED`(503). FE `resolveAnalysis` → `ApiError`→`setPhaseError` persistent banner (SSE + resume via teamGet projection). **Code-health**: extracted `_analysis_error_canonical`+`_fail_analysis` into `_teams_analysis_error.py` (re-exported) → routes_teams.py 611→599; routes_teams_drafts.py net-zeroed at 411; TD-0044 BE tests moved to new cohesive file so test_routes_teams.py stays at 2111 ceiling.
- **TD-0100** (P2): declared `TrialWireCanonicalIssue` + `canonical_issues` on `TrialRunWireData`; dropped the structural cast in `useTrialOrchestration`.
- **TD-0101** (P2): ratified `TeamDetailTrialWire.trial_status` NON-nullable (`get_draft` = `or {}`/`or []`/bool → wire never null); `WireValue<T>` tolerance is JSONB defense-in-depth; (b) via TD-0098. No wire/type change.
- **TD-0102** (P3): dropped dead `sample_data_mode` from request (BaseModel ignores extra → older clients OK); declared producer-only `duration_ms`/`blocking[].severity`/mode-summary `agents`/`had_sample`/`not_ready`. Contract-test pins updated deliberately (`CurrentTrialRunData`/`CurrentBlocking`/`CurrentModeSummary` + `RUN_DATA_DELTA_VS_PRE_EXTRACTION`).
- VERIFIED: FE tsc clean + 198 focused vitest (trialApiContract 23, api 66, apiErrors 19, TeamCreation 66, TeamCreationErrors 7, trialLifecycleHydration 17); BE real-PG 157 (test_teams_analysis_error 4, routes_teams 96, lifecycle/tenant/e2e, error-contract-departments 18) + error-contract suites 100 earlier; code-health ratchet PASS; security scan CLEAN (sub-agent). Senior-review sub-agent ran (no patches needed). Ledger: TD-0044/0100/0101/0102 → Done.
- TOTAL FULLY DONE THIS BURNDOWN: 33 (+ TD-0162/0163 code-landed E2E-pending). NEXT: TD-0114b (bi_client browser-pool), then TD-0041 (routes_workflows split), then TD-0148 (P1 WS ticket).

## B12 (session 2026-08-15 cont.) — TD-0114 a+b (commit 7618fd08 + ledger 2636d03e)
- **TD-0114 (a)+(b) DONE** → TD-0114 now fully closed (c was already done). `services/domain/tax_reconciliation/bi_client.py` acquires its browser via `browser_pool_client.acquire_browser` (in-process `chromium.launch()` removed; +`self._pooled`; pooling ON → off-pod Chromium; fail-safe fallback kept). Policy-applied `new_context(**apply_tls_opts())` unchanged (still pinned by TLS inventory). Added a shared-matcher dynamic-getattr guard to `test_browser_tls_inventory_4a.py` forbidding `getattr(...,'new_context'|'launch_persistent_context'|'new_page')` in production + anti-vacuity proof (0 offenders).
- VERIFIED: import smoke (acquire_browser wired, launch removed); TLS inventory 30; bi_client + live_fetch 15 (1 MinIO skip); ruff clean; both files under budget; guardrail PASS; self secret-scan clean.

## SESSION SUMMARY (2026-08-15) — 5 items closed, 4 commits
- Commits (on chore/khoipd-techdebt-burndown): `dda58239` (T1 code), `569ac537` (T1 docs), `7618fd08` (T2 code), `2636d03e` (T2 ledger). Tree clean; nothing pushed. stash@{0} (user WIP) untouched.
- Closed: **TD-0044, TD-0100, TD-0101, TD-0102** (trial-contract boundary/typing cluster) + **TD-0114** (all sub-items). Ledger Done 121→126, Open 31→26.
- Test PG container agentops-testpg kept running for resume.
- **NEXT (fresh budget)** — audit done, ready to delegate/implement:
  - **TD-0041 (P2)**: split `routes_workflows.py` (1188 LOC). Two clean clusters — CRUD (helpers `_get_store`/`_get_temporal_client`/`_validate_cron`/`_workflow_definition`/`_recording_steps_loader`/`_recording_bindings_for_session`/`_load_owned_workflow`/`_assert_owned` + models `WorkflowCreate/UpdateBody` + routes list/get/create/update/clone/publish/versions/delete, lines ~41–628) and SCHEDULE (models `ScheduleCreate/Update/PreviewBody` + error helpers `_invalid_schedule_error`/`_invalid_natural_language_schedule_error`/`_schedule_engine_unavailable_error` + `_reconcile_temporal_mode_change` + routes create/preview/get/update/delete `_schedule`, lines ~633–1188 ≈ 555 LOC). Extract SCHEDULE → new `routes_workflows_schedule.py` (own `APIRouter`, SAME prefix, included in app.py alongside), import shared helpers from routes_workflows (or a `_workflows_helpers.py`). Verbatim-move + re-export + route-inventory byte-identity diff (like TD-0058). Lower baseline 1188→~633 (still >400 grandfathered). Then FE `TeamCreation.test.tsx` (2139) split by phase (test budget 800; ratchet baseline exists). Verify: real-PG workflow+schedule tests, tsc + vitest.
  - **TD-0148 (P1 sec)**: RecordingStudio WS bearer JWT in query-string → short-lived single-use WS ticket minted via authed endpoint + strip query from access logs. FE+API; full E2E needs cluster (verify unit-level here, document E2E-blocked part).


## B13 (session 2026-08-15 cont.) — TD-0041 done + TD-0148 audited
- **TD-0041 DONE** (commit 61019911 code + e17a5cf2 ledger): delegated the 2 splits to parallel sub-agents, verified independently. BE routes_workflows.py 1188→584 + routes_workflows_schedule.py 664 (schedule half, byte-identical 13-route surface; delegating wrappers for shared helpers = monkeypatch-safe + no import cycle; bottom re-export). FE TeamCreation.test.tsx 2139 → 6 per-phase specs + teamCreationTestKit (66 tests verbatim, old file deleted). Senior review caught+fixed a [P2] guard-vacuity (added routes_workflows_schedule raw-HTTPException guard). Verified: route inventory identical, BE real-PG 61 + departments 19, FE tsc + 66, ruff, ratchet PASS, scan CLEAN. NOTE: API-client split = TD-0082 (done); TeamCreation.tsx COMPONENT split = separate P1 TD-0092.
- **TD-0148 AUDITED, not implemented** — it is a WS **auth-mechanism** change (safety guardrail: high-risk auth modification → confirm approach + needs cluster E2E; do NOT rush). Full audit written into the ledger TD-0148 row. Key blockers: (a) owner-proxy re-validates the credential on a 2nd pod (`_owner_proxy` `?token=…&_proxied=1`) → strict single-use conflicts with the multi-replica hop (TD-0164 E2E-blocked); (b) needs a NEW signing secret (`AGENTOPS_WS_TICKET_SECRET`, DevOps prod-set) or Redis store; (c) same vuln on 2 WS endpoints (recording stream + /sessions/{id}/browser); (d) nginx access-log strip = infra; (e) recording flow only E2E-verifiable on cluster. Recommended: short-TTL(~60s) recording-scoped SIGNED ticket (stateless → owner-proxy-safe, multi-use-within-TTL), additive WS accept (JWT path kept), FE prefer-ticket-fallback-JWT, land as In-progress/E2E-pending. **Awaiting B confirm on the auth-change design before implementing.**

## SESSION SUMMARY 2 (2026-08-15 cont.) — 6 items closed
- Commits: dda58239 (T1 code) · 569ac537 (T1 docs) · 7618fd08 (T2 code) · 2636d03e (T2 ledger) · 9db473c1 (session docs) · 61019911 (T3 code) · e17a5cf2 (T3 ledger) · + this docs commit. Tree clean; nothing pushed. stash@{0} untouched.
- Closed this continuation: **TD-0044, TD-0100, TD-0101, TD-0102** (trial-contract) · **TD-0114** (all sub-items) · **TD-0041** (routes_workflows + TeamCreation.test splits). Ledger Done 121→127, Open 31→25.
- **TD-0148** audited (design-ready) but awaiting B confirm (auth change + cluster E2E). It + TD-0092 (TeamCreation.tsx component split) are the remaining code-able items; the rest are DevOps/E2E/DECISION-blocked per the HANDOFF §5d.


## B14 (session 2026-08-15 cont.) — TD-0148 implemented (commit b8a07cb2)
- **TD-0148 IMPLEMENTED** (design confirmed by B "ok"): short-lived (60s) resource-scoped HMAC-SIGNED WS ticket replacing the bearer-JWT-in-query. Delegated the build to a sub-agent (full spec), then independently reviewed the auth-critical code + fixed the ratchet myself.
  - `services/api/_ws_ticket.py` (new): `mint_ws_ticket`/`verify_ws_ticket` + `resolve_ws_principal`. HMAC key DERIVED from the shared vault key (domain-separated `agentops-ws-ticket-v1`; dev-fallback JWT_DEV_SECRET) → no new config/secret (config.py at ceiling), same on every pod → owner-proxy re-verify works. Sig covers full payload; scope-bound (`rec:{a}:{r}` / `sess:{id}`); 60s exp; `hmac.compare_digest`; never logs; verify NEVER raises (senior review hardened it vs a type-malformed signed payload).
  - `services/api/routes_ws_tickets.py` (new, single parent router): mint endpoints for BOTH WS (authed, bearer in HEADER). Extracted here so routes_recording.py stays @919.
  - WS handlers (`recording_stream_ws`, `browser_ws`) accept `?ticket=` ADDITIVELY via `resolve_ws_principal` (no ticket → legacy `?token=` JWT unchanged; same authorize() + close codes). `_owner_proxy` forwards the ticket. FE RecordingStudio mints+uses ticket (fallback JWT).
  - Ratchet net-zeroed: routes_recording.py 919, app.py 500, RecordingStudio.tsx 311 (all == ceiling). Guardrail PASS.
  - VERIFIED: BE real-PG 28 (ws_ticket 7 + browser_ws + recording-stream), FE tsc + 31, ruff + guardrail PASS, security scan CLEAN, senior review APPROVED (+hardening patch).
  - **In-progress → E2E-pending** (per TD-0162/0163): full recording + owner-proxy ticket-forward = cluster (TD-0164); nginx access-log query-strip = DevOps; sessions-FE (LiveBrowserCapture parent-mint) deferred (BE ready + api.sessionBrowserTicket added).

## SESSION SUMMARY 3 (2026-08-15 cont.) — all code-able items addressed
- Commits this continuation: dda58239·569ac537 (T1) · 7618fd08·2636d03e (T2) · 9db473c1 (docs) · 61019911·e17a5cf2 (T3) · c0a01ea2 (TD-0148 audit) · b8a07cb2 (TD-0148 impl) · + this docs commit.
- Closed: **TD-0044, TD-0100, TD-0101, TD-0102** (trial-contract) · **TD-0114** · **TD-0041** (routes_workflows + TeamCreation.test splits). Code-landed E2E-pending: **TD-0148** (WS ticket).
- Remaining code-able: **TD-0092** (TeamCreation.tsx component split, P1, Stage-34-owned, wizard-invariant care — needs a dedicated fresh-context effort). Everything else = DevOps/E2E/DECISION-blocked per HANDOFF §5d, or user-deferred dep bumps (TD-0042/0072).