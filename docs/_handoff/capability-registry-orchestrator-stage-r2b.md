# capability-registry-orchestrator — Stage R2b (W3-router: R2 failure groups, TD-1962/1963/1964)

> Worktree `tmp/wt-factory-w3`, branch `feat/digital-worker-factory-w3` @ `335051be`. Owner KhoiPD@fpt.com. Nothing committed.
> Harness: **Validation** (eval harness fidelity; deterministic mood rules) · **Orchestration** (Stage-A decision, chip/shortlist selection) · **Context** (card language for Stage B; corpus refresh split) · **Observability** (coverage gauge on a clock).
> The R-7 balance formula (`stage_a.balanced_score`, W_MEAN/W_CENTROID, TOP_M) and the request-mood demotion were **not** touched; the 2-attempt counter for R-7 stays with B.

## Files
| File | Change |
|---|---|
| `services/runtime/intent/router.py` | `EMBED_KIND = "query"` and `embed_many(texts)`: the batch version of `embed`, using the same provider and mode. |
| `services/runtime/ai/eval/intent_golden_run.py` | `_embed_batch` now goes through `router.embed_many`. It used `kind="passage"` before. `factory_scenario_from_packs()`, `refresh_factory_scenario()`, CLI `--refresh-factory-scenario`. `--out` is required only for a run. |
| `services/runtime/intent/mood.py` | `CONTENTLESS_WORDS` (word classes) and `topic_free()`. `request_object()` removes the indefinite frame `có … gì/nào` and the hortative `xem/đi nào`. `asks_how` reads a REQUEST through `request_object`. `TOPIC_NOUNS += "huong dan"`. `imperative_over_topic` also accepts a request-head lead. `REQUEST_HEADS += "ra lai"`. |
| `services/runtime/intent/stage_a.py` | `family_top(scored, family, n)`: the top-n by score, but the family's nearest-evidence label (max `best`) always keeps a slot. `shortlist` applies the per-family cap through it. |
| `services/runtime/intent/stage_a_decide.py` | Topic-free rule runs first: route `smalltalk`, or clarify when smalltalk is not allowed. Never KB, never a run. `chips_for` reads the FULL ranked list through `family_top`, not the shortlist. `asks_about`'s WH branch reads a request through `request_object`. |
| `services/runtime/intent/stage_b.py` | `run` passes `settings.card_language_mode` to `card_titles`. `none_title(mode)` added. |
| `services/runtime/intent/config.py` | `KEY_CARD_LANGUAGE_MODE`, `DEFAULT_CARD_LANGUAGE_MODE="vi"`, `card_language_modes()` (= `card_render.LANGUAGE_MODES`), `IntentSettings.card_language_mode`. A stored value that is not a mode is refused loudly (ERROR log + `agentos_intent_errors_total{stage="config",code="card_language_mode"}`) and the default applies. |
| `services/runtime/intent/card_language.py` (**new**, 74) | The write side of the admin setting: `SettingDef` (enum), `list_settings`, `set_setting`, `describe`. Same contract and row shape as `teach_lesson_settings`. |
| `services/runtime/intent/examples.py` | TD-1962: `write_workflow_examples` (per workflow) + `refresh_tenant_examples` (platform pack + KB mirror). `refresh_workflow_examples` = both; its contract is unchanged for the publish door and the eval. |
| `services/runtime/intent/backfill.py` | Loops `write_workflow_examples`, then `refresh_tenant_examples` ONCE per tenant. A failure there is recorded as `errors["<tenant>"]`, and the exit code is ≠ 0. |
| `services/runtime/intent/coverage_workflow.py` (**new**, sandbox-pure) · `coverage_job.py` (**new**) | TD-1963: `IntentCoverageWorkflow` → activity `refresh_intent_examples_missing` → `refresh_all(conn)`. That calls `backfill.missing_examples` for each tenant that has a published workflow, and resets tenants that are gone to 0. Temporal Schedule `job:intent-examples-coverage`: every 15 min, `overlap=SKIP`; arming is idempotent. |
| `services/runtime/worker.py` (488 LOC) | Registers `COVERAGE_WORKFLOWS` + `COVERAGE_ACTIVITIES`; `arm_coverage_job(client)` at boot (same try/ERROR-log pattern as the daily jobs). |
| `services/tests/fixtures/intent_golden/factory_scenario.json` | **Regenerated** through `--refresh-factory-scenario` (not hand-edited). 16/16 descriptions are now distinct, and 0 are "Tenant theo template". |
| Tests (**new**) | `test_intent_router_r2b.py` (40), `test_intent_card_language.py` (8), `test_capability_coverage_job.py` (5) |
| Tests (adapted) | `test_capability_backfill.py`: the flaky-row test now patches `write_workflow_examples`, and 2 tests were added. `test_intent_router_golden.py`: drift test `test_the_factory_scenario_is_the_packs_text`. `test_intent_router_decide.py`: the short-circuit-bar test now uses a turn that has a topic, because bare "chào em" is decided by `topic_free` (see AD-R2b-2). No assertion was loosened. |

## Design / autonomous decisions (for spec §Design)
- **AD-R2b-1 Harness fidelity.** The corpus is embedded through `router.embed_many`, which uses the same provider and the same `EMBED_KIND` as `router.embed`. The publish door (`examples._write`), confirmed turns and the KB intent seed already used `query`. Only the eval seeding differed.
- **AD-R2b-2 OQ-R2-3 (decided, safest).** A turn is *topic-free* when every folded word is in the closed `CONTENTLESS_WORDS` classes (greeting, ack, address, particle, meta verb, deictic, bare interrogative, degree). A turn that `asks_status` / `asks_to_teach` is excluded. Topic-free ⇒ route `smalltalk`; if smalltalk is not allowed ⇒ clarify. This decision runs before cosine and before the short-circuit bar.
  - Why the bar does not apply: that bar guards against a canned reply that a coin-flip cosine score picked. Here the evidence is lexical and deterministic.
  - Behaviour change: a bare "chào em" now goes straight to smalltalk. It no longer goes through the KB greeting path (`kb_intent_guards.is_greeting_only`).
- **AD-R2b-3 Chips.** The brief proposed "top-N across families with a per-family cap". I simulated it on the dumped Stage-A scores and it was *worse* on all three sets (clarify precision, cap 2: golden 0.69, heldout 0.24, factory 0.89). Root cause: `skill:fetch` has the NEAREST example (best 0.939) but a diffuse centroid, so it is 4th by balanced score, and the cap removed it.
  - Rule: within a family the cap keeps the top (n−1) by score plus the nearest-evidence label. This is applied in both the shortlist and the chips. The score formula is unchanged.
- **AD-R2b-4 Mood conflict (new group, found with the fixed harness).** 9/9 golden `kb_misroute` rows were requests that embed a check, for example "check sao kê xem có lỗi gì ko". The measured `asks_how` set fired on "gì/nào", and the R2 rule then sent the request to the KB.
  - Fix in the mood layer, Vietnamese grammar: "gì/nào" after "có" within 4 words is an indefinite ("any"). A closing "xem nào / đi nào" is a hortative. Inside a REQUEST, both belong to the request's object.
  - A procedure/document noun ("quy trình/thủ tục/hướng dẫn") after a request verb ("tìm/check/kéo…") is that verb's object. Before, only after an imperative verb.
  - The guard tests keep real questions as questions: "…file nào ạ", "làm như thế nào", "hướng dẫn em cách…", "bao nhiêu ngày", "cấp nào duyệt?".
- **AD-R2b-5 card_language_mode.**
  - Read per turn through `intent.config.load`, the one reader of intent tunables.
  - Written only through `card_language.set_setting`: typed enum, validated, resettable with `null`.
  - No env seed: the code default `vi` is the seed. In `en`/`bilingual` mode, a card with no reviewed EN text fails `option_title`, and `card_titles` falls back to the RBAC title with a metered `card_render` error. This is the existing degrade path.
- **AD-R2b-6 Coverage clock.** A Temporal Schedule (the daily-jobs pattern) rather than an asyncio loop: it is durable, and `overlap=SKIP` with a deterministic id. The gauge is exported by the worker's `/metrics`, and the API still refreshes it on `/capabilities/coverage`.

- **AD-R2b-7 Effectful margin (orchestrator decision on OQ-R2b-1, 2026-10-24).** On the final route of an effectful label (`workflow:`/`skill:`/`action:`), the label must beat the best NON-effectful candidate in the pre-mood ranking by `IntentSettings.effectful_margin`. That candidate is a KB scope, an end-turn label, `status`, `teach` or `brain`; the run's own `status:` twin is excluded, because it is the same capability.
  - Closer ⇒ tier off: `clarify(reason="effectful_margin")`, chips = top-2 of the run's family + that non-run label + the KB chip. Tier on: `t1(reason="effectful_margin")`.
  - Threshold: tenant key `intent.effectful_margin`, default 0.02 (= `margin_clarify`, same balanced-score scale), in `intent/config.py` next to the others. It is not on a Portal admin UI yet; it sits with the other intent thresholds (IR-R2b-1 can list it beside `card_language_mode`).
  - The balance formula and the request demotion are unchanged.

## Contracts / shapes
- `router.embed_many(texts: Sequence[str]) -> list[list[float]]` (`kind="query"`).
- `Resolution(reason="topic_free", family="question")`: `route smalltalk` (no chips), or `clarify` with `chips_for(scored,"question")`.
- `stage_a.family_top(scored, family, n) -> tuple[Scored,...]`; `chips_for(scored_full, family, n=3)`.
- `examples.write_workflow_examples → {"removed","workflow","status"}`; `refresh_tenant_examples → {"pack","kb"}`; `refresh_workflow_examples → union` (an unpublished row gives `pack=kb=0`).
- Admin row (`card_language.describe`) = the `teach_lesson_settings` row shape: `kind="enum"`, `choices=["vi","en","bilingual"]`, `env_key=""`, `seed_source="default"`.
- `Resolution(reason="effectful_margin")` (clarify or t1); `IntentSettings.effectful_margin: float` (key `intent.effectful_margin`).
- Schedule `job:intent-examples-coverage` → workflow `IntentCoverageWorkflow` → activity `refresh_intent_examples_missing` → `{"tenants": {tenant: missing}}`.

## Measurements (offline, tier OFF, guard skip, production embedder `multilingual-e5-base` offline, a fresh clone of the migrated test template per set)
"old harness" = HEAD code + the `passage` seeding (it reproduces the R2 numbers exactly). "fixed harness" = HEAD router + `query` seeding. This is the honest baseline for this stage. "after" = this stage.

**Final, with AD-R2b-7 (effectful margin) + the regenerated factory scenario:**

| set | strict | wrong_route (effectful) | kb_misroute | clarify_precision (cards) | family_acc | clarify_rate |
|---|---|---|---|---|---|---|
| golden 330 | **0.9091** | 0.0152 (**0.0000**) | **0.0000** | 0.7200 (25) ❌ | **0.9879** | 0.179 |
| heldout 135 | 0.7852 | 0.0222 (**0.0000**) | 0.0000 | 0.5652 (23) ❌ | 0.9778 | 0.259 |
| factory 192 | 0.5833 | 0.0625 (**0.0000**) | 0.0000 | 0.9265 (68) | 0.9323 | 0.443 |
| chat_routes 70 (real `gateway_turn`) | workflow **1.000**, kb **0.880**, status 0.938, teach 1.000 | false runs **0** | | | | |

- Effectful wrong runs are now 0 on all four sets. g-0221/0222/0224 → clarify `effectful_margin` with `wf_leave_request` + `kb:hr` + KB chip.
- clarify_precision on golden fell 0.808 → 0.720: the new cards are the document-search turns (expected `action:knowledge.search`, which is not among their chips). That is residual group 1 (corpus coverage).
- An intermediate version without the twin exclusion dropped factory to 0.479 strict: `status:X` counted as the run's rival. It was fixed before this run.
- History (before AD-R2b-7, intermediate):

| set | metric | old harness | fixed harness | **after** | gate |
|---|---|---|---|---|---|
| golden 330 | strict | 0.7606 | 0.8606 | **0.8879** | ≥ 0.95 ❌ |
| | kb_misroute | 0.0341 | 0.0511 | **0.0170** | ≤ 0.03 ✅ |
| | family_accuracy | 0.9667 | 0.9606 | **0.9788** | ≥ 0.97 ✅ |
| | clarify_precision | 0.800 | 0.875 | **0.808** (26 cards) | ≥ 0.80 ✅ |
| | wrong_route (effectful) | 0.0727 (0) | 0.0667 (**0.0227**) | 0.0333 (**0.0170**) | effectful = 0 ❌ |
| heldout 135 | strict | 0.7259 | 0.7407 | **0.7852** | |
| | kb_misroute | 0.0278 | 0.0278 | **0.0000** | ✅ |
| | family_accuracy | 0.9704 | 0.9630 | **0.9778** | ✅ |
| | clarify_precision | 0.400 | 0.4545 | **0.5652** (23) | ❌ |
| | wrong_route (effectful) | 0.0889 (0) | 0.0741 (0) | 0.0222 (0) | ✅ eff |
| factory 192 | strict | 0.5677 | 0.5677 (harness n/a) | 0.5677 → **0.5833** with the regenerated scenario | |
| | kb_misroute / family / clarify_prec / eff | 0 / 0.9323 / 0.9155 / 0 | — | 0 / 0.9271 / 0.9104 / 0 | family ❌ |

- **Factory scenario (orchestrator request).** Same code, placeholder descriptions → regenerated descriptions:
  - strict 0.5677 → 0.5833;
  - clarify_rate 0.458 → 0.432;
  - `clarify:ambiguous` 70 → 66;
  - family_accuracy 0.9323 → 0.9271 (wrong_label 11 → 11, fallback_below_tau 1 → 2);
  - effectful 0 → 0.
- **chat_routes, real `gateway_turn`, tier off** (`test_stage_gate_on_the_chat_golden_with_the_tier_off -s`): workflow **1.000**, kb **0.880**, status 0.938, teach 1.000; false runs **0**. No regression. One intermediate version did regress (kb 0.76 + false run cr-004, from a too-wide hortative regex); that was fixed before the final run.
- **Exit gate.** On golden, kb_misroute ≤ 0.03 ✅ and family_accuracy ≥ 0.97 ✅, reached without touching the balance formula.

### Residual groups (not fixed; root cause by layer)
1. (**Safety part CLOSED by AD-R2b-7**: those runs are now clarify; the precision part remains.) **Document-search requests** (`action:knowledge.search`, e.g. "tìm/check/lấy hộ … quyết định/văn bản …"): 9/10 heldout clarify misses + 3 golden clarify misses, **and all 3 golden effectful wrong runs**: g-0221 / g-0222 / g-0224 → `workflow:wf_leave_request`.
   - Layer: Context (corpus coverage of `action:knowledge.search`) + Orchestration. The request-mood demotion removes the near-tied `kb:hr` (0.891 vs 0.892), so a weak workflow wins with a made-up margin.
   - Proposed fix: measure the margin also against the best demoted question label (tie ⇒ clarify). This touches the R-7 demotion rule ⇒ **B decides** (P1, safety: effectful gate = 0).
2. **Redactor false positive (P1, Security layer, not in my files).** Identity NER masks whole un-accented turns: "keo du lieu ve xem nao" / "… cho tui" / "… di nao" → `«NAME_1»`. The gateway then routes the placeholder: g-0188/0191/0197 → KB, 3 of the 3 remaining golden kb_misroutes.
   - Fix at `ai/redactor.py` (identity policy on diacritic-less Vietnamese).
3. `clarify:ambiguous` near-ties between skills/workflows: golden 24, factory 66. These are what Stage B arbitrates. Not a tier-off problem.
4. Out-of-scope topics (weather, politics) and `kb_scope_near_miss` (1 per set). Unchanged.

## Tests (real output, PG :5434 inside the mutex)
- Intent, capability and neighbour suites:
  - Suites: `test_intent_*`, `test_capability_*`, `test_kb_chat_intent_routes`, `test_kb_clarify_intent`, `test_kb_intent_routing`, `test_tb_perm_intent_door`, `test_dwf_lib_intent_origins`, `test_dwf_trigger_daily_jobs`, `test_dwf_gate_runs`, `test_dwf_wire_*`, `test_teach_rec_pi_dispatch`, `test_kb_pack_seed`, `test_dwf_lib_set_published`, `test_mcp_{chat_tool,initiator_bind,gate,user_token,admin_tool_examples}`, `test_chat_*`, `test_dwf_debt_generator`, `test_kb_answer_verify`, `test_sot_guard`, `test_config_sot_p5_clean`, `test_db_pool_routed_sites`, `test_worker_metrics_endpoint`.
  - Result: **`2 failed, 932 passed`**.
- The 2 failures (`test_no_raw_os_environ_outside_config_home` in `test_sot_guard` and in `test_config_sot_p5_clean`) are **pre-existing**.
  - They flag `kb_faq_golden_run.py:339`, `kb_faq_golden_build.py:245` and `workflow_golden_run.py:336`, which are unmodified in this tree (`git status` clean for them).
  - Not re-run on `origin/ci`; this rests on file identity with HEAD.
- Touched tests, final run: **`89 passed in 28.47s`**. After AD-R2b-7, intent + capability + KB-intent + chat gateway/confirm + mcp_chat_tool: **`645 passed`** (`test_intent_router_r2b.py` now has 46 tests). `test_intent_router_decide::test_a_request_is_not_out_voted_by_question_labels` was adapted to the decided behaviour. It now expects a clarify that leads with the run, and still never KB, so it stays RED if the KB takes the turn.
- ruff clean on every changed `.py`. `secret-scan.sh` on all changed/new files → `BLOCK=0 WARN=0 INFO=0 CLEAN`. No `os.getenv`/`os.environ` in `intent/`. Sizes are within budget (largest prod file: `intent_golden_run.py` 437; `worker.py` 488).

## Red-on-revert (scripted: revert → run → restore; all restored, 0 `.bak` left)
| Revert | Result |
|---|---|
| seeding back to `kind="passage"` | 1 failed |
| topic-free rule off | 3 failed |
| `family_top` nearest slot off | 3 failed |
| `asks_how` without `request_object` | 4 failed |
| request-head topic rule off | 1 failed (g-0236) |
| `asks_about` WH without `request_object` | 5 failed |
| backfill back to per-workflow refresh | 1 failed (`…tenant_sync_runs_once…`) |
| worker does not arm the schedule | 1 failed |
| Stage B ignores `card_language_mode` | 1 failed |
| invalid stored mode accepted | 1 failed |
| old `factory_scenario.json` restored | 1 failed (drift test) |
| effectful-margin rule off | 4 failed (g-0221/0222/0224 + tier test) |

## Scope
- (1) harness ✅ · (2) OQ-R2-3 ✅ · (3) chips ✅ (heldout clarify_precision 0.45 → 0.57; the rest is residual group 1) · factory scenario regen + drift test ✅.
- TD-1962 ✅ · TD-1963 ✅. Worker side is wired and tested; the Temporal arming is not run against a live server: no kind in this stage.
- TD-1964 ✅ backend + Stage B use. ❌ **Portal admin UI + API route**: those files are not in my set; see IR-R2b-1.

## Integration requests
- **IR-R2b-1 (C-portal / API owner): `intent.card_language_mode` admin UI.** The memory rule requires a UI for every configurable value.
  - Route: add `services/api/routes_admin_intent_settings.py`, a copy of `routes_admin_teach_lesson_settings.py`.
    - Endpoints: `GET /admin/intent-settings?tenant_id=` → `{tenant_id, settings: card_language.list_settings(store, tenant)}`; `PUT /admin/intent-settings` with body `{tenant_id, key, value: Optional[StrictStr]}` → `card_language.set_setting(...)`.
    - Errors: `KeyError` → 400 `UNKNOWN_FLAG`; `SettingValueError` → 422 `VALIDATION_ERROR`.
    - Auth: `admin_flags.manage`.
    - Audit: `store.audit(event_type="admin.intent_setting.set", actor, tenant_id, payload={key, before, after, before_source, after_source})`.
    - Mount through `routes_admin_flags.router`.
  - UI: `services/ui-v2` panel "Định tuyến ý định" on `/admin/settings`, a copy of `TeachLessonSettingsPanel.tsx` (it reuses `KbSettingRow`; the enum renders as `SelectInput` over `choices`), plus a typed client `lib/adminIntentSettingsApi.ts`.
    - Copy: label "Ngôn ngữ thẻ năng lực cho mô hình quyết định"; hint "vi: chỉ tiếng Việt · en: chỉ tiếng Anh (thẻ chưa duyệt bản EN dùng tên mặc định) · bilingual: cả hai".
  - User guides: update VN + EN.
- **IR-R2b-2 (redactor owner, P1)**: residual group 2 — identity NER on diacritic-less turns ("keo du lieu ve xem nao" → `«NAME_1»`).
- **IR-R2b-3 (spec owner)**: copy AD-R2b-1…6 into §Design. Record OQ-R2-3 as decided by AD-R2b-2. T-10 note: chips/shortlist use `family_top`.

## Open questions (B)
- **OQ-R2b-1 — DECIDED by the orchestrator (AD-R2b-7); bare greetings → smalltalk accepted (OQ-R2b-2 closed).** Original text:: residual group 1. Should the request-mood demotion still measure the margin against the strongest demoted question label (tie ⇒ clarify)? This touches the R-7 rule, so the 2-attempt counter is yours. It is the only remaining source of effectful wrong runs (golden 3/176).
- **OQ-R2b-2**: is `topic_free` superseding the short-circuit bar for bare greetings acceptable (AD-R2b-2)? The alternative is to keep greetings on the KB greeting path and apply `topic_free` only to meta-ask turns.

## New debt (for the ledger)
- P2: two contentless lexicons, `intent.mood.CONTENTLESS_WORDS` and `ai.kb_intent_guards` greeting sets. Fold them into one class table.
- P2: the seed corpus (`fixtures/intent_golden/seed.jsonl`) labels 2 topic-free meta-turns `kb:default` ("mọi người ơi cho em hỏi cái này với"). That is corpus noise the rule now overrides; relabel it when the seed is next curated (not changed here: it would move the measurement).
- P3: `coverage_job._REPORTED` is per process. After a worker restart, a tenant that has no published workflow is not reset until it shows up again. It is harmless (the series is absent after a restart).
- P3: the mood marker classes keep growing (`INDEFINITE`, `HORTATIVE`, `CONTENTLESS`). Fold them into the T-20 bake-off error analysis, together with the R2 classes.

## Versions
No new dependency. temporalio 1.30.0 (installed; `ScheduleIntervalSpec(every=…)` API checked by import); Context7 not used ⇒ `unverified` vs latest. pgvector unchanged.

Scratch measurement scripts (not tracked), in `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/r2b/`: `measure.py`, `dump_scored.py`, `sim_chips.py`, `sim_resolve.py`, `revert.py`. The run directories are `head-*`, `fix1-*` … `fix5-factory`.

---
## R-fix — one effectful-margin rule for Stage A AND Stage B (E2E-2 OQ-E2-1, 2026-10-25)

> Worktree `tmp/wt-factory`, branch `feat/digital-worker-factory` @ `06427321`. Owner KhoiPD@fpt.com. Not committed. Harness: **Orchestration** (decision) + **Governance** (a run never starts on the model's word alone).

**Failure (reproduced).** E2E-2 had the tier ON and found 4 effectful wrong routes. All 4 were T1 picks with `gate=ask`: g-0224, h-0075 and h-0091 (`skill:report`), and f-0192 (`workflow:wf_ams_sr_08_1`).
- **Root (Orchestration, `stage_b.run`):** a pick in the route band was returned with no check against `intent.effectful_margin`. AD-R2b-7 lived only in `stage_a_decide.resolve`. With the tier on, its near-tie went to T1 (`effectful_margin` / `ambiguous`), and the tier's pick came back unchecked.
- **Why not caught:** the R2b tests ran with the tier off, and the tier test only asserted the hand-off.
- **Reproduction:** the measured rows from `tmp/intent-golden/e2e2/<set>/results.jsonl` (`t0_top` + `t1.probs`). They are replayed on the real wire path: `choose_label` → `llm_decision` over an `httpx.MockTransport` with logprobs.

**Fix — ONE rule: `stage_a_decide.effectful_rival(label, scores, margin) -> str | None`.**
- An effectful label routes only if it beats the best NON-effectful reading in `scores` by `margin`.
- The run's own `status:` twin is excluded.
- A pick that is missing from `scores` is blocked (fail-closed).
- Callers:
  - **Stage A** (`resolve`) calls it on its best label, over the pre-demotion balanced scores. Behaviour is unchanged.
  - **Stage B** (`stage_b.effectful_hold`, called from `run` on a route-band pick) calls it twice, over both evidence sets: the Stage-A shortlist balanced scores, AND the calibrated probabilities.
- Outcome when held:
  - `clarify(reason="effectful_margin")`, with chips from the shared `effectful_chips`: the pick, its in-family neighbour, the blocking non-run reading, then KB.
  - On a question turn (`is_question`), it routes to `kb:default` with `reason="effectful_margin"`. This is the tier-off outcome for the same turn (asks_about ⇒ KB).
- The tier may still pick the SAFE reading freely.

**AD-Rfix-1 (deviation from the brief, recorded): the probability gap cannot be the binding evidence.**
- On all 4 rows the tier was about 1.0 sure: p = 0.9998, 0.995, 0.897 and 0.999999 against the best non-run option.
- In the route band the gap is ≥ 2·t1_min_prob − 1 = 0.40 by construction, and E2E-2 measured ece_t1 at 0.36–0.45. Checked on the tier's probabilities alone, the rule would have fixed **0 of 4**.
- So Stage B applies the same rule to the deterministic Stage-A balanced scores of the pick. The probability gap is still checked, but in the route band it never binds.
- This is §0: the deterministic layer gates effects.

**AD-Rfix-2.**
- When the decision is `t1`, the shortlist always carries the best non-run, non-status reading (`shortlist(always=(kb:default, that))`). This holds even if the request demotion plus the family cap would have evicted it. Without it, the re-check has no rival to measure against.
- `stage_a.shortlist`: several `always` labels no longer evict one another. When the shortlist is full, it drops the last pick that is not an `always` label. With one `always` label the behaviour is unchanged.

**The 4 rows:**

| Row | Result |
|---|---|
| g-0224 | ✅ clarify (report 0.865 < kb:hr 0.877) |
| h-0075 | ✅ clarify (0.874 − teach 0.869 = 0.004) |
| h-0091 | ✅ clarify (0.866 < kb:hr 0.890) |
| f-0192 | ❌ **not this group** |

- f-0192 is an effectful-vs-effectful near-tie (3 AMS workflows within 0.007) on a turn that matches no capability (expected `none`).
- Its run beats the best non-run reading (another run's `status:`) by 0.0216 ≥ 0.02. Under the rule it routes, still behind `gate=ask`.
- Closing it needs a different rule. Options are a `none`/`tau` floor on T1 picks after an `ambiguous` hand-off, or card coverage. This is **OQ-Rfix-1 for B**. It is not tuned here: it would be a per-case margin bump.

**Measurements.**
- **Offline golden (tier off):** the replay of the R2b Stage-A dumps (`scratchpad/r2b/scored-*.jsonl`) through the HEAD `resolve` and the new `resolve` gives **0 diffs** on golden 330, heldout 135 and factory 192. Decision, label, reason, chips and shortlist are all identical, so the numbers are unchanged.
- **Tier-on Stage-A side:** decision, label, reason and chips are identical. Only the T1 shortlist differs, in 62/384 factory pairs, where the safe reading was added.
- **Chat golden (real `gateway_turn`, tier off):** `{'kb': 0.88, 'workflow': 1.0, 'status': 0.938, 'teach': 1.0}`. The false-run assertion passes.
- **Not measured:** the tier-ON golden on kind (no kind in this slice). Expected effect: effectful wrong routes go 1/2/1 → 0/0/1, with f-0192 remaining. Re-run E2E-2 step 4 to confirm.

**Tests.**
- New `services/tests/test_intent_router_rfix.py` (12): the 3 E2E-2 rows (parametrised), the question turn ⇒ KB, safe pick routes, clear pick routes, tenant margin, the Stage-A→Stage-B hand-off cannot become a run, the rule's unit cases (twin, other run's status, missing ⇒ fail-closed, probability scale), the T1 shortlist keeps the safe reading, and `always` labels do not evict one another.
- Adapted (outside my files, minimal):
  - `test_intent_router_stage_b.py`: the `_short` step is 0.01 → 0.03, so the band tests' runs clear the margin. Bands and chips are unchanged.
  - `test_intent_grounding.py::test_an_effectful_pick_on_a_question_goes_through_the_mood_readout`: kb 0.89 → 0.85, so the run clears the margin and the mood readout stays the thing under test.
  - `test_intent_chat_kinds.py::test_how_question_about_the_procedure_stays_kb` and `test_kb_chat_intent_routes.py::test_how_question_about_the_workflow_stays_kb`: the KB outcome assertions are unchanged. The `noul` call count is now 0 instead of 1, because KB is now decided deterministically in Stage B before the mood readout.
- **Run:** intent + capability + KB-intent + chat + mcp_chat_tool → **`744 passed`**. The R-fix set → `90 passed`. ruff clean. `secret-scan.sh` → `BLOCK=0 WARN=0 CLEAN`. Sizes: `stage_a_decide.py` 337, `stage_b.py` 218, `stage_a.py` 262.

**Red-on-revert** (scripted, restored, 0 `.bak`):

| Revert | Result |
|---|---|
| Stage-B re-check off | 7 failed |
| T1 shortlist without the safe reading | 1 failed |
| old `always` eviction | 2 failed |
| restored | 90 passed |

**Open / debt.**
- OQ-Rfix-1 (B): f-0192 group, see above.
- P3: `effectful_margin` (0.02) is applied on both scales (balanced score and probability). It only binds on the balanced scale. If B wants a separate probability margin, that is a new tenant key, not added here.
- No new dependency; versions unchanged.

### R-fix addendum — OQ-Rfix-1 decided (orchestrator, 2026-10-25)
- **Rule extended in the same `effectful_rival`.** An effectful pick must also beat the best OTHER effectful reading by `effectful_margin`; the run's own `status:` twin is still excluded.
  - When both rivals block, the non-run rival is returned.
  - Both stages pick up the change through the same call.
- **f-0192 ✅** → `clarify(effectful_margin)`, chips sr_08_1 + inc_19_1 + KB. **All 4 E2E-2 rows are now held.** The "f-0192 ❌" row and OQ-Rfix-1 above are superseded.
- **Tests:** `test_intent_router_rfix.py` now has 13 tests. Added: `test_two_runs_within_the_margin_are_asked_never_started_f_0192`, plus unit cases for an other run within / outside the margin, the both-block order, and a missing pick.
- **Adapted, behaviour decided — intent kept, no outcome loosened:**
  - `test_intent_router_stage_b.py::test_a_confident_letter_routes…`: its own shortlist now has the picked wf_b ahead by ≥ the margin.
  - `test_intent_router_rfix.py`: the route / tenant-margin rows now have the pick ahead.
  - `test_intent_grounding.py::test_the_decision_tier_picking_one_of_two_near_duplicates…`: reason `near_duplicate` → `effectful_margin`. The rule now holds the T1 pick before `gateway._confusable`. The T0 near-duplicate test still pins `_confusable`.
- **Measured:**
  - Offline replay (HEAD vs new `resolve`): tier-off **0 diffs** on golden / heldout / factory. With the tier on, decision, label, reason and chips are unchanged; only the T1 shortlist differs (62 factory pairs, unchanged).
  - Chat golden, tier off: `{'kb': 0.88, 'workflow': 1.0, 'status': 0.938, 'teach': 1.0}`, 0 false runs.
  - Broad suite: **`745 passed`**.
  - Red-on-revert: other-effectful branch off → 3 failed; restored → 52 passed. ruff clean, scan CLEAN.
- **Expected effect, not measured (no kind):** with the tier on, every ambiguous run-vs-run hand-off now ends in a clarify. The tier can still choose a non-run reading, and can route a run only when Stage A already separated it. Re-run E2E-2 step 4 to measure the clarify-rate cost.
