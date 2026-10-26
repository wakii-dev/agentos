# cowork-sheet-row-enrich — Stage 2b · H2 done (Cowork chat side of "page read per sheet row")

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` · reads stage-1D1, stage-2a.
> Date 2026-10-25 · no commit / push / stash · `routes_chat_gateway.py`, `contracts/**`, `chat_card_schema.py`, `page_read_plan.py` NOT touched.
> Harness components: **Orchestration** (attachment turn = an ordinary Intent Gateway turn, S0–S7) · **Context** (plan grounded on the file + H1 proposal) · **Governance** (plan_hash confirmation + Q1 site grant) · **Validation** (every card through `validate_card`; run-end numbers from step outputs only).

## 1. Files changed

| File | Change |
|---|---|
| `services/runtime/intent/labels.py` | kind `sheet_page_read` in `KINDS`; prefix `sheet_read:` → that kind; regex; `is_effectful_prefix` includes `sheet_read:`. |
| `services/runtime/intent/gateway.py` | **`ContextCandidate{label,title,inputs}`**, **`TurnContext{propose, request}`**, `gateway_turn(..., context=None)`. S2: after S0, if no pinned label and the person's words do not ask something else (`_asks_something_else`: `asks_how` or a question that does not lead with a work verb) ⇒ `context.propose()`; a candidate ⇒ label added to the turn's allowed set, `label_source="context"`, decision `route`. Nothing proposed + empty `request` ⇒ `clarify` / reason **`context_empty`** (audited). Otherwise normal kNN routing. 412 → 471 LOC. |
| `services/runtime/intent/context.py` | `AllowedLabels.with_label(label, title)` (turn-scoped, nothing persisted). |
| `services/runtime/intent/plan.py` · `gate.py` | `target_schema` for the kind = `TARGET_SCHEMA` (required `attachment_id`, `proposal_hash`); `effect_and_level` ⇒ `(write, L2)` ⇒ gate `ask`. |
| `services/runtime/intent/sheet_page_read.py` | **new** — `KIND`, `label_for`, `Proposer` (calls H1 `propose`, remembers the proposal; `ValueError` ⇒ `unreadable`), `needs_read_grant` (origin ∉ tenant catalog ∪ live read grants — reuses `devices.enrolment.tenant_origins` + `site_grants.read_origins_for`), `permission_card`, `reply_for_plan` (parks the confirmation + builds the 4–5 cards). |
| `services/runtime/intent/sheet_run_end.py` | **new** — `row_details(steps)` (diff/summary from step outputs), `read_rows`, `recovery_card`, `end_cards`, `result_text`. |
| `services/runtime/ai/chat_cards.py` | builders `sheet_preview`, `work_plan(plan, turn_id=, plan_hash=)`, `permission_request`, `error_recovery`, `with_row_details`; `confirm_from_plan(..., rows=)` override. 403 → 469 LOC. |
| `services/runtime/ai/chat_confirm.py` | `RUN_KINDS` += `sheet_page_read` (needs `runs.trigger`); `record_run(..., workflow_id=None)` also stamps `human_tasks.workflow_id` (COALESCE) so a same-key replay relays the right workflow. |
| `services/runtime/ai/surface_cowork.py` | `route_turn(..., context=)`; `run_turn(..., turn_context=, on_context=)` — a `context` plan or `context_empty` is rendered by `on_context`, everything else unchanged. |
| `services/runtime/ai/chat_attachment_turn.py` | stub `handle` replaced (contract unchanged): guard → `thinking` → `_route` (one `run_turn` with the TurnContext) → text + cards. `_preview` reads the object (same S3 seam as `/uploads`) + `sheet_profile.profile_sheet`. |
| `services/api/_chat_dispatch.py` | `start_confirmed_plan` → `_start_sheet_plan` for the kind (`page_read_plan.start`, sync or async); `PermissionRequired` ⇒ `_repark` + `{"cancelled": True, "stream": <permission turn>}`; `LookupError` ⇒ 409 `proposal_unavailable`; `DispatchError` ⇒ 503 `run_start_failed`. `sheet_run_stream` (relay + run-end cards); `run_context` handles the kind; `remember_run` passes `workflow_id`. 152 → 320 LOC. |
| `services/tests/test_chat_page_read_turn.py` · `…_run.py` | **new** — 16 + 7 tests. |
| **outside my list** `services/tests/test_chat_attachments.py` | ONE test rewritten: `test_an_owned_attachment_streams_the_stub_reply_after_the_guard` asserted the Stage-1 stub text verbatim (impossible to keep once the stub is replaced). Now `…streams_the_turn_after_the_guard`: `_route` doubled, asserts guard → stream order, the sentence/row passed on, and that the gateway judges the same string as the guard. All other 37 D1 tests unchanged + green. |

## 2. Kind + plan shape
- label `sheet_read:<proposal_id>` (proposal_id must match `[A-Za-z0-9][A-Za-z0-9._:+-]{0,118}`, else `PlanError` — fail-loud), kind `sheet_page_read`, params `{attachment_id, proposal_hash: proposal.plan_hash}`, effects `write`, `L2`, gate `ask`. `plan_hash = sha256(kind, target, params)` (the existing `intent/plan.plan_hash`).
- Never in the kNN corpus; a chip posting `sheet_read:…` is `blocked/target_not_allowed` (tested).

## 3. Stream sequences (exact)
**Attachment turn** (`POST /chat {kind:"attachment"}`), after `start`:
1. guard refusal/fault ⇒ `held(guard_blocked)` → finish (proposal never attempted).
2. else `thinking("Em đang xem file <name>…")`, then one of:
   - **applicable**: text "Dạ, em đã đọc file … N dòng, cột link «L» …" → `sheet_preview` (H1's) → `work_plan` (`plan_id` = turn id, `plan_hash` = confirm hash) → `confirm` (`turn_id`, same `plan_hash`, `confirm_label "Chạy"`, rows Tệp/Số dòng/Cột link/Trang sẽ đọc/Số cần đọc) → **`permission_request{request_id:"perm_…", level:"Q1", origin, scope:"read", reason}` only when the grant is missing** (text gains "Trước khi chạy, anh chị cho phép em đọc trang <host> giúp em."). A pending `chat_confirm` row exists under (turn, plan_hash).
   - **question about the file / sentence the context does not answer**: normal gateway routing result, with `sheet_preview` inserted first when the file is readable.
   - **no sentence, nothing proposed** (`context_empty`): text "Dạ, em đã xem file …: N dòng, M cột. Anh chị muốn em làm gì…" → `sheet_preview` → `next_steps` (chip `teach`, `turn_id` set).
   - **unreadable** (propose or profile `ValueError`): plain Vietnamese text only ("Em chưa đọc được file X: <reason>." / "…có thể trống hoặc bị hỏng…").

**Confirm turn** (`{kind:"confirm", of_turn: work_plan.plan_id, plan_hash: work_plan.plan_hash, decision:"approve"}` + Idempotency-Key):
- grant OK ⇒ `page_read_plan.start` once ⇒ `run_status` relay (route's `_confirm_stream`); same key again ⇒ replay of the same run, start NOT called again.
- no grant (`PermissionRequired`) ⇒ nothing started, confirmation **re-parked** for the same (turn, plan_hash), 200 (never 5xx).

**How the client re-confirms after a grant**: the person allows the site (permission card → native window → `POST /devices/site-grants`), then the client sends **the very same confirm** (same `of_turn`, `plan_hash`; the deterministic Idempotency-Key is fine — the refused attempt recorded no `run_id`, so `find_replay` misses and the re-parked row is consumed). Tested end-to-end through `/chat`.

## 4. ⚠ One route line needed (not applied — `routes_chat_gateway.py` is 399/400)
`routes_chat_gateway.py`, confirm branch (~l.377): replace
```python
        stream = _confirm_stream(prepared)
```
with
```python
        stream = prepared.get("stream") or _confirm_stream(prepared)
```
(LOC unchanged.) Effect: (a) missing grant ⇒ the confirm turn streams text "Em chưa chạy việc này: anh chị cần cho phép em đọc trang <host> trước…" + `permission_request`; (b) a started sheet run streams `run_status` relay and, if it ends inside the relay window (150 s), text "Xong k/N dòng…" + `run_result` with `diff`/`summary` + `error_recovery` for partial/failed. **Until applied**: (a) degrades to the route's cancelled copy "Dạ, em bỏ qua việc này…" (nothing started, confirmation re-parked — honest, not a torn stream); (b) only the `run_status` relay. Both paths are unit-tested through `start_confirmed_plan` / `sheet_run_stream`; after applying the line, add a route-level assertion on the permission card.

## 5. Run end (deliverable 4) — what is wired, what is not
- Wired here: `sheet_run_end.end_cards` — `run_result` (from `run_summary.load`, else `run_summary.compute_numbers` + run artifacts) **+ `diff`** (latest succeeded step output, ≤4 deep, holding a `diff` list) **+ `summary`** (a `{ok,partial,failed,total}` object there, else computed from inline `__read_status` rows); `error_recovery` for `partially_failed`/`failed`: `failed_rows`, actions `open_login` (id = origin of the first `login_wall` row, only if any) + `dismiss`. **`retry_failed` / `reteach` not emitted** (no start path accepts a subset-of-rows input; nothing would serve the chip) — per the coordinator's contract, omitted.
- **Gap outside my files** (for the orchestrator): long runs end after the chat relay; Cowork then builds `run_result` from `GET /runs/{id}/summary` (`RunSummary`), which has no `diff`/`summary`, and `run_summary.SUMMARY_STATUSES = {succeeded, degraded}` gives a `partially_failed` run no summary at all. Needs: `run_summary.py` (`partially_failed` in `SUMMARY_STATUSES`; `run_result_card` merging `sheet_run_end.row_details(steps)`), `RunSummary` contract `diff?`/`summary?` (`contracts/**`), Cowork `runLive.ts`. H1 must put `diff`/`summary` in the report step's `outputs_json` (any key, e.g. `outputs_json[<out>]["diff"]`).

## 6. Assumptions on H1 (`page_read_plan`, not landed when I finished — tests use a fake)
`propose(conn, *, tenant_id, user_sub, attachment, text)` → proposal or `None`; raises `ValueError` (incl. `sheet_profile.WorkbookUnsupportedError`) for an unreadable file. `proposal.sheet_preview` / `work_plan` = card dicts (the `card` key is forced; `work_plan.plan_id`/`plan_hash` are overwritten with the confirm's turn id/hash). `start(conn, *, principal, tenant_id, proposal_id)` sync or `async def`, returns `{run_id, workflow_id}`; raises `PermissionRequired` (origin as `.origin` or `args[0]`), `LookupError` for unknown/expired proposal, may let `DispatchError` through. Missing module ⇒ the turn ends with an `error` part (fail-loud).

## 7. Notes
- Guard: D1's `_guard` (surface door, fail-closed) judges `filename\nsentence`; the gateway S0 judges the identical string (cache hit when the guard verdict cache is on; metric counts twice). Kept so D1's guard tests stay unchanged; candidate TECHDEBT if a single judgement is wanted.
- UI copy uses "dòng" throughout; no codes in user text.

## 8. Exit gate — real output
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_chat_page_read_turn*.py \
    services/tests/test_chat_attachments.py services/tests/test_chat_gateway_routes.py services/tests/test_guard_surfaces.py \
    services/tests/test_chat_cards_schema.py services/tests/test_chat_confirm_toctou.py services/tests/test_intent_chat_kinds.py \
    services/tests/test_intent_gateway.py services/tests/test_intent_plan.py services/tests/test_intent_grounding.py \
    services/tests/test_intent_router.py services/tests/test_intent_routes.py services/tests/test_intent_events.py \
    services/tests/test_intent_decision.py services/tests/test_kb_chat_intent_routes.py services/tests/test_surface_cowork_definition.py \
    services/tests/test_run_status_contract.py services/tests/test_tb_perm_intent_door.py -q -n 0
434 passed, 1 warning in 69.43s
$ … test_chat_page_read_turn*.py test_chat_gateway_routes.py test_kb_chat_intent_routes.py (after last edit)   → 61 passed
$ … test_intent_chat_golden.py test_intent_golden_fixture.py test_intent_examples_seed.py test_kb_intent_routing.py test_kb_clarify_intent.py
199 passed, 4 errors   ← sentence_transformers `Pooling.__init__() missing … embedding_dimension` fixture error;
                         SAME 4 errors on clean HEAD (detached worktree, removed after) — pre-existing, not this branch.
$ ruff check <15 changed .py>          → All checks passed!
$ scripts/lint-guardrails.sh | grep <my files>   → (no findings)
$ scripts/secret-scan.sh <15 files>   → BLOCK=0 WARN=0 INFO=0 CLEAN
```
Red-when-removed (mutation → named test FAILED, then restored): `needs_read_grant` always False → `test_an_applicable_sheet_streams_preview_plan_confirm_and_asks_for_the_site`; always True → `test_a_person_who_already_allowed_the_site_is_not_asked_again`; `_repark` removed → `test_without_the_grant_nothing_starts_and_the_same_confirm_works_after_it` + `test_a_refused_start_streams_the_permission_request`.
Sizes: gateway 471, chat_cards 469, surface_cowork 448, chat_confirm 362, _chat_dispatch 320, chat_attachment_turn 264 (budget 500); tests 356 / 226 / 381 (budget 800). `routes_chat_gateway.py` still 399.
