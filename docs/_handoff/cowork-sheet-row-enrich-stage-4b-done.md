# cowork-sheet-row-enrich — Stage 4b done (R-9 for long runs: recovery card from the run summary)

> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash · cluster untouched.
> Closes stage-4-server §4 gap 3 ("Long runs never show the retry button").
> Harness: **Validation** (the card is built from the run's own step outputs by the one builder, `validate_card`d;
> client re-guards with `isChatCard`) · **AgentOps** (a result read after the 150 s relay = what the chat would have shown).

## 1. Files

| File | Change |
|---|---|
| `services/runtime/intent/sheet_run_end.py` (193 → 221) | `_end_state(steps)` (details, read rows, summary — shared by both callers); **`run_recovery(*, run_id, phase, steps)`** = the `recovery_card` `end_cards` would emit (same builder, no copy); **`reads_pages(definition)`** = any op `params.page_reader` (non-empty str) in the definition (`_walk` gained `max_depth`; definition depth 12). `end_cards` now uses `_end_state` (behaviour unchanged). |
| `services/runtime/run_summary.py` (461 → 487) | `RECOVERY_STATUSES = {partially_failed, failed}`; **`recovery(st, run_id, steps)`**: run status ∈ RECOVERY_STATUSES **and** the run's pinned definition (`definition_for_activity`, same as `finalize`) `reads_pages` ⇒ `sheet_run_end.run_recovery(...)`, else `None`. `load()` adds `summary["recovery"]` when not `None` (reads `list_steps` once now). `run_result_card` / pushed teach-chat card / `summary_text` unchanged (closed `run_result` shape has no recovery). |
| `contracts/openapi/agentos-core.yaml` | `RunSummary.recovery?` → new `RunSummaryRecovery {card: enum[error_recovery], run_id?, title, reason_text, failed_rows? ≥0, actions[≥1] RunSummaryRecoveryAction}`, `RunSummaryRecoveryAction {id, label, kind: retry_failed\|open_login\|reteach\|dismiss}`, both closed — an exact mirror of the `error_recovery` branch of `chat-card.schema.json` (pinned by a test). |
| `contracts/generated/{ts/openapi.ts, python/openapi_models.py}` | `make contracts-gen` — only these two files changed; runs 2 and 3: no-op (shasum identical). |
| `apps/cowork/src/runLive.ts` | `summaryRecovery(summary) -> ErrorRecoveryCard \| null` through `isChatCard` (malformed ⇒ `null`). |
| `apps/cowork/src/ui/useRunLive.ts` (95 → 104) | hook returns `recovery` next to `card` (same summary fetch, reset on run change). |
| `apps/cowork/src/ui/RunLivePanel.tsx` (124 → 132) | optional prop `chat?: CoworkChat`; renders `<ErrorRecoveryView card={recovery} chat={chat} />` under the result card — the SAME component the chat uses, so `retry_failed` = `chat.pickChip(action.id, action.label)` (chip turn `sheet_read:retry:<run_id>`), `dismiss` hides it. No `chat` ⇒ no recovery card (buttons would be dead). |
| **outside my list** `apps/cowork/src/ui/CoworkApp.tsx` (1 line) | passes `chat={chat}` to `RunLivePanel` — the only place the panel is mounted; without it the card has no way to send the chip. |
| tests | `services/tests/test_run_summary_row_enrich.py` (+7: 167 → 293; `_seed` takes `wf` / `definition`), `apps/cowork/src/runLive.test.ts` (+1, own `describe`), `apps/cowork/src/ui/liveViews.test.tsx` (+3) |

## 2. Contract as built
`GET /runs/{id}/summary` → `RunSummary` + optional `recovery` (= `error_recovery` card) for a page-read run whose status is
`partially_failed`/`failed`. Actions: `retry_failed` first (id `sheet_read:retry:<run_id>`) only when `summary.failed > 0`
and `total > 0`, then `dismiss`; title/reason incl. the breaker sentence and login host — all from `sheet_run_end.recovery_card`.
Absent for: succeeded / degraded runs, runs whose definition has no `page_reader` op.
**Reachability:** the route serves only runs with a summary row (`SUMMARY_STATUSES` = succeeded/degraded/partially_failed),
and Cowork fetches the summary only after a `run_result` event — so a **`failed`** run (all rows failed) still gets no card
after the relay. With the breaker on (default K=3) an all-failing run stops after K jobs, i.e. normally inside the 150 s relay,
where the chat path already shows the card. Making `failed` runs carry a summary is a wider change (worker hook, notify,
narrative) — not done; candidate TECHDEBT if B wants it.

## 3. Exit gate (real output)
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_run_summary_row_enrich.py \
  services/tests/test_teach_rec_summary.py services/tests/test_teach_rec_pi_access.py services/tests/test_teach_rec_narrative.py \
  services/tests/test_chat_page_read_turn*.py services/tests/test_row_enrich_stage4_retry.py services/tests/test_row_enrich_stage4.py \
  services/tests/test_run_status_contract.py services/tests/test_chat_cards_schema.py services/tests/test_page_read_chat_integration.py \
  -q -n 0 -p no:warnings
202 passed in 49.69s
$ make contracts-gen ×3 → 1st: openapi.ts + openapi_models.py changed (ts typecheck / py import / rs parse ok); 2nd, 3rd: no-op
$ ruff check run_summary.py sheet_run_end.py test_run_summary_row_enrich.py → All checks passed!
$ Node 24: cd apps/cowork && npx tsc --noEmit → exit 0
$ npx vitest run src/runLive.test.ts src/ui/liveViews.test.tsx src/ui/rowEnrichCards.test.tsx src/cards.test.ts src/ui/views.test.tsx
  Test Files 5 passed (5)   Tests 68 passed (68)
$ scripts/secret-scan.sh <10 changed files> → BLOCK=0 WARN=0 INFO=0 CLEAN
```
New server tests: partially_failed page-read with a failed row ⇒ `recovery` validated, `failed_rows=1`, first action
`{id: sheet_read:retry:<run>, label: "Thử lại các dòng lỗi", kind: retry_failed}`, and **equal to the card `end_cards` emits**
for the same steps; partially_failed with no failed row ⇒ only `dismiss`; succeeded page-read ⇒ no `recovery`; partially_failed
run without a reader ⇒ no `recovery`; `reads_pages` depth/empty cases; route body validates against the contract `RunSummary`;
`RunSummaryRecovery` ≡ `chat-card.schema.json` `error_recovery` branch (drift guard).
Cowork: summary with recovery ⇒ card drawn, click ⇒ `pickChip("sheet_read:retry:run_1", "Thử lại các dòng lỗi")`; without ⇒
nothing; malformed (`actions: []`) ⇒ nothing; `summaryRecovery` guard cases.

Red-when-removed (mutation applied, run, restored):
| Mutation | Red |
|---|---|
| `load()` does not attach `recovery` | 3 (server) |
| `reads_pages` gate removed | 1 (non-reader run) |
| `failed_rows` dropped from `RunSummaryRecovery` | 2 (mirror + route schema) |
| `summaryRecovery` always `null` | 2 (runLive + liveViews) |
| `RunLivePanel` does not render the card | 1 (liveViews) |
| `RECOVERY_STATUSES` gate removed | 0 — redundant with `recovery_card`'s own phase check; kept so other runs skip the definition read |

## 4. Notes
1. `CoworkApp.tsx` touched outside the list (1 prop) — needed for the chip to reach the chat.
2. `failed` runs: see §2 reachability.
3. `chat.pickChip` sends `of_turn = lastTurn` of the CURRENT conversation; the server resolves the chip by its label
   (`retry_run_of`) + ownership, so it works from any conversation (same as stage-4 server design).
4. `load()` now also reads the run + (for partial/failed) its definition — 2 extra queries per load of such a run.
5. `npx eslint` in `apps/cowork` has no flat config (prints the migration notice, exit 0) — not a lint result.
6. Not verified: kind / ingress E2E.
