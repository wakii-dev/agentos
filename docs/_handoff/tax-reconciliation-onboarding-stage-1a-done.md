# tax-reconciliation-onboarding — Stage 1a done (T-1 · R-1, R-2 · area A, Intent)

> Spec: `docs/specs/tax-reconciliation-onboarding.html` · Branch `feat/v3-tax-recon-onboarding` · NOT committed, NOT deployed.
> Owner: KhoiPD@fpt.com · 2026-10-20

## 1. What changed

### Backend: Intent Gateway (`services/runtime/intent/`)
| File | Change |
|---|---|
| `labels.py` | New kind `status`. Adds the bare label `status` and the prefix `status:<workflow_id>` (both read-only, so `is_effectful_prefix` stays False). |
| `context.py` | Every allowed `workflow:<id>` now gets an RBAC twin `status:<id>` with the title "Xem tình hình chạy — <name>". Also adds a bare `status` title. |
| `dispatch.py` | `status` is now in the dispatch table as a frame kind. |
| `mood.py` (**new**) | Fixes how the gateway reads the KB marker set (`kb_answer_router.asks_for_information`). The marker set itself is unchanged. `quy trình` / `thủ tục` + an imperative verb ⇒ a command, not "asks how" (`imperative_over_topic`). Also adds `asks_to_teach` markers ("dạy em", "tạo quy trình", "thêm việc tự động", …). |
| `router.py` | `decide`: an effectful top label goes to the **decision tier (t1)** in three cases, each with its own reason: `mood_conflict` (asks how), `mood_teach` (asks to teach), `mood_imperative` (command naming a procedure). Imperative turns no longer get a Noul veto. |
| `gateway.py` | `_run_t1` **always** offers `kb:default` among the T1 options, so T1 can still pick "answer it" when the top-k is filled with workflow/status twins. |
| `events.py` | Adds `import_kb_examples`. It copies the tenant's grounded `kb_intent_example` rows into `intent_example` with their existing vectors. Labels map `policy_question`/`faq`→`kb:default`, `smalltalk`, `out_of_scope`. `action:*` rows are **not** copied. |
| `examples.py` (**new**) | v3 T-30. `refresh_workflow_examples` writes `workflow:<id>` examples from the name and description, and `status:<id>` examples from the name. Templates come in accented and diacritic-folded forms. The function replaces stale rows, and removes them when the workflow is no longer `published`. Also writes the `teach`/`status` platform pack (`PLATFORM_PACK`) and runs `sync_kb_examples`. `refresh_workflow_examples_safely` never fails an activation; failures are counted in `agentos_intent_examples_errors_total`. |
| `chat_kinds.py` (**new**) | One shared renderer for both surfaces. `teach` ⇒ link to the teach session. `status` ⇒ `run_status` cards for the caller's own runs, using the same visibility rule as `GET /runs` (tenant + `initiator`). |

### Backend: surfaces and API
| File | Change |
|---|---|
| `services/runtime/ai/surface_cowork.py` | `run_turn(open_teach=…)` now handles `teach` and `status`. Extracts `park_confirmation`, the single confirm-row and card builder shared by Cowork and the Portal. |
| `services/api/_intent_chat.py` (**new**) | `portal_turn`: Portal turns go through the gateway on surface `kb_chat`. The gateway is skipped when the principal lacks `intent.route`. A gateway fault falls back to the KB path and is counted in `agentos_kb_chat_intent_route_total{route}`. Also contains `teach_opener` (TeamsSessionStore, same hourly budget as from-requirement) and `parse_intent_label`. |
| `services/api/routes_kb_chat.py` | `ChatBody.intent_label`. `_prepare_turn` calls `portal_turn`; `None` ⇒ the **unchanged** `run_kb_turn`. |
| `services/api/_kb_chat_contract.py` | `DONE_FIELDS` / `DONE_DEFAULTS` gain `cards` (default `[]`). |
| `services/api/routes_kb_chat_intent.py` (**new**) | `POST /kb/chat/confirm` (JSON). Reuses `routes_chat_gateway._prepare_confirm` and `_chat_dispatch.start_confirmed_plan` / `remember_run`, so there is one consume rule and one executor. |
| `services/api/_app_bootstrap.py` | Registers the new router. |
| `services/api/routes_chat_gateway.py` | Passes `open_teach=teach_opener(...)` to `run_turn`. |
| `services/api/routes_teach.py` | After `bind_workflow_owner`: `refresh_workflow_examples_safely(...)` (the T-30 hook). |

### Frontend (`services/ui-v2`)
- `lib/kbTypes.ts`: adds `KbDone.cards` and card types (`KbChatCard` = confirm | run_status | next_steps | clarify | held), plus `KbConfirmRequest` and `KbConfirmResult`.
- `lib/kbApi.ts`: adds `intent_label` to the request, and `confirmPlan(body, idempotencyKey)` → `POST /kb/chat/confirm`.
- `lib/kbLabels.ts`: adds `INTENT_CARD` and `runPhaseCls` (semantic tokens).
- `components/kb/IntentCards.tsx` (**new**). Confirm uses a TanStack `useMutation`; links use react-router `Link`. The idempotency key is fixed per card.
- `ChatBubble.tsx`, `useKbChat.ts` (`resendWithIntent`; `intent_label` is sent only when set), and `pages/KbChat.tsx`.

### Tests and fixtures
- New: `services/tests/test_intent_chat_kinds.py` (32), `test_kb_chat_intent_routes.py` (10), `test_intent_chat_golden.py` (2), `services/tests/fixtures/intent_golden/chat_routes.json` (70 items).
- Updated: `test_kb_routes.py` (DONE_FIELDS += cards), `ui-v2/src/pages/KbChat.test.tsx` (fixture `cards: []`).
- New FE: `IntentCards.test.tsx` (5), `KbChatIntent.test.tsx` (2), and one more case in `kbApi.test.ts`.

## 2. Contract: chat frames

### Portal `POST /kb/chat` (SSE, unchanged vocabulary `rewrite/delta/tool_call/progress/done/error`)
A KB turn is the same as before; the only difference is `done.data.cards = []`. A turn answered by the gateway emits **one `done` frame**:

| field | value |
|---|---|
| `reply` | lead-in text from the server (Vietnamese) |
| `verdict` | `"answered"`; `"abstained"` for a `held` card |
| `tier` | `"intent"` |
| `intent` | the label: `workflow:<id>` \| `teach` \| `status` \| `status:<id>` \| the clarify top label |
| `turn_id` | `kbt_…`. For a confirm card, `cards[0].turn_id` equals this value. |
| `conversation_id` | echoes the request value (may be `null`). **Not written** to `kb_message`; the audit record is `intent_event`. |
| `message_id` | `null` (so the FE keeps the live card on screen and shows no feedback buttons) |
| `scope`, `scope_options`, `citations`, `contact`, `standalone_question`, `clarify_options` | zero values |
| `cards` | `chat_card[]`, validated by `ai/chat_card_schema.py`, the same union as Cowork |

Request: `ChatBody.intent_label?: string` (≤128 chars, must match the label grammar, otherwise 422). This is the user's choice on a clarify card; the gateway re-checks it against the caller's RBAC (`chosen_label`).

Cards by kind:
- **workflow:<id>** ⇒ `confirm` `{card, turn_id, plan_hash:"sha256:…", title, effects, delegation_level:"L0..L5", rows:[{label,value}], confirm_label, cancel_label}`. A `chat_confirm` row (`human_tasks`, task_type `chat_confirm`, TTL 900s) is parked at the same time.
- **missing inputs** ⇒ `next_steps` `{options:[{id:"/workflows/<id>", kind:"link", label}]}`. Portal does not build a second form.
- **teach** ⇒ `next_steps` `{turn_id:null, options:[{id:"/workflows/new/<ts_…>", kind:"link", label:"Mở phiên Dạy việc"}]}`. The session already exists (`team_sessions`, owner = caller, `typed_description` = the turn text).
- **status / status:<id>** ⇒ up to 3 `run_status` cards `{card, run_id, workflow_id, phase(runs.status), step_index, steps_total, step_id, status_text, degraded_reason, artifacts}`. When there are no runs: `next_steps` link `/runs`.
- **clarify** ⇒ `clarify` `{turn_id, reason(tier_unavailable|low_confidence|ambiguous), question, allow_free_text, options:[{label,title,p}]}`. `kb:default` is always among the options. If every option is a `kb:*` label, the turn goes straight to KB.
- **policy deny / unsupported kind** ⇒ `held` `{reason:"policy_denied", text}`. The text equals `reply`, so the FE does not draw the card twice.

### Portal `POST /kb/chat/confirm` (JSON, permission `intent.route` + `runs.trigger` inside)
Header `Idempotency-Key` (required, ≤128; otherwise 422). Body `{turn_id, plan_hash, decision:"approve"|"cancel"}`, `extra=forbid`.
→ `200 {ok:true, data:{cancelled, run_id, workflow_id, run_path:"/runs/<id>", card: run_status|null}}`.
Errors (problem+json, same as `/chat`):
- 404 `confirmation_not_found`
- 409 `confirmation_consumed` / `confirmation_expired` / `plan_hash_mismatch`
- 403 `runs_trigger_required` / `worker_not_assigned`
- 503 `run_start_failed`

A retry with the same key answers with the same `run_id` (`find_replay`) and never starts a second run.

### Cowork `POST /chat` (AI-SDK UI message stream, unchanged frame shape)
`text`/`chip`/`form` turns now also cover:
- `teach` ⇒ `text-*` (lead-in) + `data-chat_card` `next_steps` with a `link` option, `id = "/workflows/new/<ts_…>"`. **The Cowork client currently draws a `link` like a chip (`pickChip`). Area D (T-4) must open it as a Portal link.**
- `status` / `status:<id>` ⇒ `text-*` + 0..3 `data-chat_card` `run_status` (or a `next_steps` link `/runs`).

Confirm, form, clarify and kb are unchanged.

## 3. Tests: real commands and output
Port-forward: `kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5434:5432`.

- New + key suites, serial run (after area B finished):
  `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos .venv/bin/python -m pytest services/tests/test_intent_chat_kinds.py services/tests/test_kb_chat_intent_routes.py services/tests/test_intent_chat_golden.py services/tests/test_intent_gateway.py services/tests/test_intent_router.py services/tests/test_chat_gateway_routes.py services/tests/test_surface_cowork_definition.py services/tests/test_guard_surfaces.py services/tests/test_kb_routes.py services/tests/test_chat_worker.py services/tests/test_chat_worker_contract_feedback.py -n 0 -q`
  → `3 failed, 208 passed, 1 warning in 46.09s`. The 3 failures are listed under §4 "Pre-existing reds".
- Wide suite (74 files: `test_intent*`, `test_kb_*` except load test, `test_chat*`, `test_surface*`, `test_guard_surfaces`, `test_tb_perm_intent_door`, `test_routes_teach`), `-n 4`, in the main tree → `3 failed, 1981 passed, 4 warnings in 102.60s`. The same 3 reds.
- The same wide suite in a clean `HEAD` worktree with **only my files** copied in → `1982 passed` + `test_kb_routes.py 42 passed` (that file needed the FE `kbTypes.ts` copied too).
- Red-when-reverted checks, run in the scratch worktree:
  - mood revert ⇒ 10 failed;
  - Portal skipping the gateway ⇒ 5 failed;
  - T1 without the KB option ⇒ 1 failed;
  - removing the teach hook ⇒ 1 failed;
  - removing the `mood_teach` rule ⇒ golden false-run 1 ⇒ failed;
  - removing the KB corpus sync ⇒ the golden still passes, but `test_the_kb_corpus_is_mirrored…` is red.
- FE: `cd services/ui-v2 && npm run check:fe` → exit 0 (eslint + tsc + e2e tsc). `npm run test` → `Test Files 58 passed (58) · Tests 564 passed (564)`.
- Guardrails and secrets: `lint-guardrails.sh --staged` (run on a temporary index; the real index is untouched) → `PASSED WITH WARNINGS: 7` (all pre-existing `except` warnings). `secret-scan.sh --staged` → `BLOCK=0 WARN=0 INFO=0 CLEAN`. `ruff check` → `All checks passed!`.

### Intent golden (`test_intent_chat_golden.py`, production embedder e5-base, offline cache, T0 only)
```
overall: n=70 strict_t0=0.300 escalated_t1=0.686 wrong_route_t0=1 false_run=0
excl_seen_in_corpus: n=68 strict_t0=0.309 escalated_t1=0.676 wrong_route_t0=1 false_run=0
  kb: n=25 strict_t0=0.200 escalated_t1=0.800 wrong_route_t0=0 false_run=0
  workflow: n=18 strict_t0=0.444 escalated_t1=0.556 wrong_route_t0=0 false_run=0
  status: n=16 strict_t0=0.438 escalated_t1=0.500 wrong_route_t0=1 false_run=0
  teach: n=11 strict_t0=0.091 escalated_t1=0.909 wrong_route_t0=0 false_run=0
```
- **Hard gate in CI: false_run = 0. Met.**
- The single wrong T0 route is `status:<id>` routed to bare `status`; both are read-only.
- Before the T1 fix and `mood_teach`, false-run was 1 (cr-069 "thêm việc tự động…" ⇒ a run).
- Before the KB corpus mirror, KB strict_t0 was 0.08.
- The golden was **written blind by an independent author** (it never read the router, templates or packs).
- In this test the KB corpus is a stand-in: the v2 seed set plus the questions from `kb_golden_synth`, about 40 rows, against roughly 1.5k on the cluster. The KB figures here are therefore a floor.
- The spec gate (strict ≥ 0.95, T0+T1) is measured in stage 3 through the ingress.

## 4. Open issues
1. **Pre-existing reds, not caused by this change.**
   - Failing tests: `test_chat_worker.py::test_edit_skill_operations_uses_spec_path_and_emits_receipt` and 2 tests in `test_chat_worker_contract_feedback.py` (`KeyError: 'contract'`).
   - They are **green on HEAD with only my files applied** (40 passed), so they come from area B's changes in this branch (`spec_workflow.py`, `skill_types/_schemas.py`, …). Area B must fix them, or they go in the ledger.
2. **T1 load is high.**
   - About 69% of golden turns escalate to the decision tier. The main cause is that the twins `workflow:<id>` and `status:<id>` share the name, so the margin falls below 0.02 ("ambiguous").
   - T1 decides correctly within the candidates (`kb:default` is always among them). The cost is one T1 call per turn.
   - Proposed follow-up (a decision for B): compute the margin within the same label family, or use per-family templates. Stage 3 should measure latency and cost first.
3. **Extra guard call on the Portal.**
   - The gateway's S0 guard runs before the KB's own guard. On a first turn the second call hits the verdict cache (same surface, tenant and text).
   - A follow-up turn carries guard context, which changes the key, so it **pays one extra guard call**, plus one extra embedding.
   - Measure TTFT in stage 3. Fix option: pass the guard context into `gateway_turn`.
4. **The KB corpus refreshes only on teach activation** (`sync_kb_examples`). The natural hook is `activities/kb_derive` after `intent_seed.bootstrap`, but that file is outside this area (`services/runtime/activities/**`). On the cluster, TD-0439 (empty corpus) needs one activation, or a backfill that calls `examples.sync_kb_examples` and `ensure_platform_pack` per tenant.
5. **Other publish paths are not hooked.** `POST /workflows/{id}/publish` (routes_workflows.py is at its 584-LOC ratchet ceiling) and version restore do not generate examples. ui-v2 publishes only through teach activation. Archiving does not delete examples, but RBAC already drops them because `allowed_labels` only lists `published` workflows.
6. **Teach "dạy em cách X" is ambiguous** (it can mean "teach me how to do X", which is KB). It follows the golden and spec ("dạy em quy trình …" ⇒ teach). It goes to T1 via `mood_teach` / `mood_conflict`; it is not routed straight to teach.
7. **Status shows only runs the caller started** (`initiator` = username), the same rule as `/runs`. Runs started by a schedule or a worker do not appear. B needs to decide whether that is acceptable.
8. **Cowork link option**: see §2. Area D must handle a `kind:"link"` `next_steps` option (open a Portal URL).
9. **Docs**: `docs/guide/user-guide.html` and the EN guide have no section on the Tím page at all, so nothing in them was updated. The guides, tracker and spec §Tasks are synced at T-7 (commit stage).
10. **Golden §7.3 overlap**: 2 of 70 golden sentences are identical to generated templates ("chạy quy trình <tên đầy đủ>"). The test reports `excl_seen_in_corpus` separately.
11. **Test DB usage note**: the first baseline attempt pointed at `127.0.0.1:5433` (the v2 forward). It **failed at the connection step** with `password authentication failed for user "agentos"` while creating the template DB. No test ran and nothing was written. Every later run used 5434 (kind-agentos).
