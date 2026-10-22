# teach-compose-v2 — Stage 2 done (T-8 orchestration · T-9 clarify · integration s2i)

> 2026-10-23 · Agent sections: `-stage-2-{t8,t9}.md` (+ this integration pass, agent s2i) · worktree
> `tmp/wt-golden`, branch `feat/v3-teach-compose-golden` · nothing committed/staged.

## Scope
| T | Status | Evidence |
|---|---|---|
| T-8 | ✅ | `process_ir/compose.py` (`propose_v2`, D-20) + `dryrun.py` + `trial_graph.py`; pending nodes in place, dry-run row counts, activation gate on graph + cards, run_date clock in trial/dry run; `test_process_ir_compose.py` 15 passed |
| T-9 | ✅ | `process_ir/clarify.py` (`answer_v2`, D-20) + `chat_worker_v2.py`; one IR patch per answer, only-target invariant, 3-answer cap → gap, chat door routes v2 sessions (propose / answer), model can now name the question (`build_team.element_id` + `get_current_draft.open_questions`); `test_process_ir_clarify.py` 15 passed |

Not yet proven (Stage 3, needs kind): the real ingress E2E of propose → answer → re-propose (T-12) and the
golden v2 numbers (T-13).

## Requests executed (s2i) — each with a test red when reverted
| # | Source | Request | Outcome |
|---|---|---|---|
| 1 | T-9 REQ-1 / T-8 R5 | chat-door test vs new contract | ✅ `test_teach_compose_version.py`: `[v9]` still `COMPOSE_VERSION_UNSUPPORTED`; new `test_chat_build_team_door_routes_a_v2_session_to_the_v2_composer[propose|answer]` asserts the v2 entry reached (with the person's words + `element_id`) and `v1_trap.calls == 0` |
| 2 | T-9 REQ-2 | public extract helpers | ✅ `extract.py`: `ElementAsk`, `ExtractionRun`, `redact_parts`, `sample_candidates`, `stream_columns`, `unredact_item` (in `__all__`); clarify imports only public names |
| 3 | T-9 REQ-3 | public compose helpers | ✅ `compose.py`: `request_turns`, `run_now`, `proposal_response` |
| 4 | T-9 REQ-4 | model can address a question | ✅ `BUILD_TEAM_TOOL.input_schema.element_id` (string) + one description line; `platform_draft_tools.exec_get_current_draft` adds `open_questions [{id, element_id, reason, text}]` for v2 drafts (minus gaps; absent for v1; tool is already in `PII_BEARING_TOOLS`). No new surface: `test_guard_surfaces.py` green, T-9's guard in/out tests green |
| 5 | T-8 R2 / T-5 R3 | ONE rule for the question of an element | ✅ `compile_dag._Compiler.asked` = FIRST question per element in IR order (`setdefault`); compose's duplicate `_first_per_element` removed (compose now passes IR + derived questions as is) |
| 6 | T-8 R1 / T-11 | activation gate reads the graph | ✅ `routes_teams_activate.py` → `open_rule_questions(team_proposal, current_graph)`; test: pending node without a card ⇒ 422 `OPEN_RULE_QUESTION` |
| 7 | T-8 R3 / T-4 REQ-4 | kind-level questions (AD-T4-7) vanished | ✅ `assemble.attach_questions` keeps questions whose `element_id` is an `IrElement` value; `compile_dag.kind_questions()` turns each into a pending card (no node) ⇒ visible + holds activation |
| 8 | T-8 R4 | notification `channel` = registry enum | ✅ `prompts.element_schema(channels=)`; extract + clarify pass `CHANNEL_PHRASES` ids ⇒ a free name ("email", "FPT Chat") fails the schema → repair → question |
| 9 | T-8 debt / orchestrator brief | file-only request (no `typed_description`) | ✅ `compose.request_turns` = `_intake_helpers.resolve_session_source` (typed + parsed uploaded doc — the text v1 intake reads; spans still only from `instruction_text`, R-1/R-13). Refused by name, no model call: model summary only ⇒ `COMPOSE_V2_REQUEST_MISSING`; uploaded doc unreadable ⇒ `COMPOSE_V2_REQUEST_DOC_UNAVAILABLE` (never half a request) |
| 10 | T-8 R6 | Portal copy `skipped_upstream_pending` | ✅ `teachPendingModel.dryRunView` → status `skipped`, "Chưa chạy thử trên file mẫu — bước phía trước còn chờ bạn trả lời."; guides VN/EN updated |
| 11 | T-10 (T-11/orch) | guide line for `teach.compose_v2` | ✅ `user-guide.html` + `agentops-user-guide.html` (admin flags) |
| 12 | T-7 REQ-4 · T-1b REQ-2 | fixture README | ✅ v2 rows in the file table + `--protocol v2 --repeat 3` / `report --mean` commands |
| 13 | T-0 → T-3 | enum ≡ schema test | ✅ `test_process_ir_metrics.py` compares `PendingReason` to `process-ir.schema.json` directly |
| 14 | (found while testing) | order-dependent red: any non-`pg_store` test before `test_process_ir_clarify` ⇒ `database … does not exist` | ✅ harness fix `conftest._pg_flip_per_test_isolation`: import `services.api.app` BEFORE pointing `AGENTOS_DB_URL` at the per-test clone (a first import bound `app._store` to the clone, which the fixture then "restored" and left dangling — TD-0551 class). Red when reverted: `pytest test_process_ir_extract.py test_process_ir_clarify.py` ⇒ 1 failed |

Already done by earlier agents (verified in code, nothing to do): T-4/T-5 REQ-1 (Dockerfiles copy `contracts/schemas`), T-5 R2 channel registry, T-5 R4 / T-6 R-3 dry-run frames + samples by source, T-6 R-1 derive `col` alias, T-6 R-2 / T-2 R-a trial clock, T-7 REQ-1/2 dry-run + pending shape, T-1a R1/R2 (clarify cases scored after answers; `about` first, `reason` tie-break — `teach_compose_run_v2.py`), T-1b REQ-1 (`normalize_case`), T-10 → T-8/T-9 routing.

Still open (not s2i's to decide / needs kind):
- T-4 REQ-2 / OQ-2: per-call `structured_outputs.json` in the gateway — B/gateway owner.
- T-4 REQ-3 / OQ-1: light tier for notification/approval/output — B after golden v2.
- T-4 REQ-5: UX for consensus `split` (dropped minority facts) — B (currently `process_ir.split` only, no question).
- T-4 REQ-6: watch `rule` schema_invalid from derived-column reads — T-13.
- T-7 REQ-3: chat budget 120/user/h vs 47×3 runs — T-13 (run sequentially or raise via admin config).
- T-2 R-c, T-10/T-11 → T-12: Temporal path clock + flag ON/OFF lanes + `pending-step` lane check — T-12.

## Tests (real numbers; PG 5434, private templates `agentos_v2_s2ia_tmpl` / `agentos_v2_s2ib_tmpl`, `-n 0`)
Regression set = 109 files: `test_process_ir_*`, `test_teach_compose_*`, `test_teach_rec*`, `test_guard_surfaces`,
trial (`test_trial_*`, `test_teams_trial_*`, `test_routes_teams_trial_*`, `test_real_trial_r11_r07`,
`test_acceptance_trial`, `test_rc6_recording_bind_trial`), activation (`test_routes_teams_activate`,
`test_activate_flow`, `test_intake_activate_gate`, `test_v2_setup_activate_owner`), chat
(`test_chat_worker*`, `test_routes_teams_chat`), `test_intake_fetch_columns`, `test_transform_run_date_select`.
- After (this tree): **7 failed, 1507 passed** (179 s) — failing list byte-identical to the baseline below (`diff` empty)
- Clean baseline, detached worktree at `fb7ec88` (no stage-2 code): **7 failed, 1473 passed** — the same 7:
  `test_intake_fetch_columns.py` ×6 (fake `contract_validate` lacks the `source_columns` kwarg) +
  `test_rc6_recording_bind_trial.py::TestRC6TrialReplaysTaughtRecording::test_mode_b_trial_replays_taught_recording`.
  Pre-existing ⇒ branch adds no net-new failure. Worktree removed afterwards.
- Red when reverted (scratchpad `s2imut/mut.py`, each restored): 10/10 RED — compile first-wins · assemble keeps kind-level q · compile kind-level card · activation reads graph · file-only request (2 red) · summary is not the request · channel enum · draft `open_questions` · tool `element_id` · chat v2 answer door; plus vitest `skipped_upstream_pending` (1 red) and the conftest order case (#14).
- ui-v2: `npm run check:fe` ✅ + `npm run test` **140 files / 1229 tests passed** (new test red when the `skipped_upstream_pending` branch is removed).
- `make contracts-check` OK · `ruff` clean on every changed .py · `lint-guardrails.sh --staged` (temp index) ALL CLEAN
  (conftest held at its 940 ceiling) · `secret-scan.sh --staged` CLEAN (BLOCK=0 WARN=0) · error-contract baseline passed.
- Context7: no new library (jsonschema / pandas / vitest unchanged) — `unverified` n/a.
- Private DBs dropped: `agentos_v2_s2i_tmpl`, `agentos_v2_s2ia_tmpl`, `agentos_v2_s2ib_tmpl`, `agentos_flip_v2_s2i`, `agentos_flip_v2_s2ia`, `agentos_flip_v2_s2ib` (none left). Worktree `tmp/wt-s2i-base` removed.

## Debt for the ledger (consolidated stage 1 + 2; IDs by the orchestrator, range ≥ TD-1600)
| Sev | Area | Source | Debt | Fix |
|---|---|---|---|---|
| P2 | runtime | t8 | `compile_dag._pending` → `record_pending` per compile ⇒ `agentos_teach_ir_pending_total` counts twice when compose recompiles (dry-run question loop) | count once on the final compile (caller), keep `compile_ir` pure |
| P2 | infra | t4 D2 | (closed by orchestrator in stage 1 — Dockerfiles copy `contracts/schemas`); keep a row only if not yet ledgered as Done | — |
| P3 | runtime | t8 | `dryrun.py` imports privates `teach_rule_check._affected`, `trial_runner._run_contract_trial` | public names |
| P3 | runtime | t9 | two `draft_version`s (blob key used by `mutate_draft` CAS vs row column bumped by `store.update`); chat v2 receipt reads the column | unify or document in the store |
| P3 | ui | t8 | (done by s2i) Portal copy `skipped_upstream_pending` | Done |
| P3 | runtime | t4 D1 | `apply_redaction` / `RedactionStrictError` / `_ensure_policy_registered` live in v1 `job_analyzer.py`; v2 (extract, clarify) imports them, incl. the private `_ensure_policy_registered` | move to a neutral `ai/requirement_redaction.py` before v1 removal (OQ-6) |
| P3 | runtime | stage-1 done | `SCHEMA_DIR` duplicated in `prompts.py` / `validate.py` | one constant |
| P3 | runtime | t5 | `_device_params._period_range` private imported cross-module | public name |
| P3 | runtime | t5 | any `services.runtime.ai` import loads `llm_service` (package `__init__`) | lazy package init |
| P3 | executor | t6 | transform `cast` to date uses `errors="coerce"` ⇒ off-format value becomes NaT silently at run time | fail loud / count |
| P3 | runtime | t6 | `_device_params._key/_text`, `_compose_sources._items_question` private; compile_dag rebuilt the items card | public helpers |
| P3 | runtime | t3 | `_NORMALIZE_OP_ALIASES` / `_CAST_OP` private imported cross-module | public `TRANSFORM_NORMALIZE_OPS` |
| P3 | perf | t2 | `select` not in `_chunked_ops._CHUNKABLE_TRANSFORM_RULES` | add |
| P2 | test | t2 | `test_er2_operation_provenance.py::test_concat_join_and_reconcile_union_all_contributing_sources` red on HEAD (pre-existing) | fix concat lineage `sources` |
| P2 | test | s2i/t8 | `test_intake_fetch_columns.py` ×6 red on `fb7ec88` (fake `contract_validate` lacks `source_columns`) | update the fake |
| P2 | test | s2i/t8 | `test_rc6_recording_bind_trial.py::…::test_mode_b_trial_replays_taught_recording` red on `fb7ec88` | investigate |
| P3 | api | t10 | refusal is `CONFIGURATION_REQUIRED` + issue `COMPOSE_VERSION_UNSUPPORTED` (no top-level problem type) | register in `error_registry.py` + baseline if B wants it |
| P3 | api/ui | t10/t11 | files at ceiling: `routes_teams.py` 599, `routes_teams_propose.py` 400, `chat_worker_tools.py` 500, `teachApi.ts` 500 | split before next edit |
| P3 | eval | t7 | `teach_compose_run.py` 370 LOC — next addition goes to `_run_v2` | — |
| P3 | fixture | t1b | sample dates fixed (Sept–Oct 2026): hv10 expiry window may go empty after ~2026-11-10 | runner `--run-date` (exists) or rebase |
| P3 | runtime | s2i | kind-level question card has no `ir_metrics.record_pending` count | count with the P2 fix above |

## Decisions for the spec §Design "Autonomous Decisions" (stage 0–2)
- **Orchestrator:** AD-ORCH-1 (T-10/T-11 ran in Stage 1, contracts D-6/D-20).
- **Stage 0:** AD-T0-1…5 (id prefixes; optional start/end; Param wraps RecordingParam; executor-mirrored fields; named `$def`s), AD-T1A-1…4, AD-t1b-1…4, T-2 AD-1…5 (clock fail-loud; `run_date` run-scoped; naive midnight; lazy binding; `select` shape), AD-T3-1…4.
- **Stage 1:** AD-T4-1…10, AD-T5-1…7, AD-T6-1…10, AD-T7-1…7, AD-T10-1…4, AD-T11-1…5 (text in each `-stage-1-<agent>.md`).
- **Stage 2:** AD-T8-1…8, AD-T9-1…7 (in `-stage-2-t8.md`, `-stage-2-t9.md`). **AD-T8-4 is superseded** by AD-S2I-1.
- **AD-S2I-1** One rule for an element's pending reason: the compiler keeps the FIRST question per element in IR order (extraction before validation); compose no longer normalises (single owner = `compile_dag`).
- **AD-S2I-2** A question on a whole element kind (AD-T4-7) is kept by T-5 and compiled into a pending card without a node — it is shown and holds activation (no silent drop, no invented node).
- **AD-S2I-3** Request turn 0 = `resolve_session_source` (typed + uploaded requirement doc, the text v1 intake reads); an analysis summary (model text) never counts as the person's words; an unreadable upload refuses (`COMPOSE_V2_REQUEST_DOC_UNAVAILABLE`) instead of composing from half the request. Evidence spans still come only from `instruction_text`.
- **AD-S2I-4** Notification `channel` is narrowed at request time to the registry ids (`CHANNEL_PHRASES`) — the model picks an id; governance F still checks the evidence phrase.
- **AD-S2I-5** The model addresses a question through the existing `build_team` tool (`element_id`) and reads the questions from `get_current_draft.open_questions`; no deterministic chat-route door (a chat turn is not always an answer). `answer: true` without `element_id` = first open question.
- **AD-S2I-6** Harness fix in `conftest` (import the API app before the per-test DB swap) instead of rebinding `app._store` in one test file — generic tier, every `pg_store` test benefits.
