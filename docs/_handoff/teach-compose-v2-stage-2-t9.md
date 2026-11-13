# teach-compose-v2 — Stage 2 · T-9 (agent t9) — clarification loop = IR patch (R-9, D-10, D-20)

> 2026-10-23 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · nothing committed/staged.

## Location (rules §13.1)
Harness: **Context** (one IR patch per answer turn; the answer is new evidence) · **Validation** (T-5 checks on the
patched element + a fail-loud "only the target changed" invariant) · **Governance** (3-answer cap → gap, audit per patch).
Templates: `teach_rule_tool.py` (ask-back counter + `rule_gaps` "chưa biểu diễn được"), `extract.extract_process_ir`
(one call/element + repair + consensus + redaction), T-8 `compose.compose_from_ir` + `compose.persist` (recompile + one
`mutate_draft`). Canonical paths reused: gateway via T-4 `_Run/_Ask`, redaction `extract._redact` (→ `job_analyzer.apply_redaction`),
`assemble_ir`/`apply_governance`/`validate_ir`/`business_issues`/`attach_questions`, `compose.session_samples`,
`services.notifications.channels.CHANNEL_PHRASES`, `notify_recipient_policy.for_tenant_or_closed`, `ai_team_audit.record_audit_event`.

## Files
| File | LOC | Change |
|---|---|---|
| `services/runtime/ai/process_ir/clarify.py` | 448 | **new** — `answer_v2` (D-20), `reextract`, `apply_patch`, `recompose`, helpers |
| `services/runtime/ai/chat_worker_v2.py` | 118 | **new (claimed)** — `exec_build_team_v2`: the chat `build_team` door for non-v1 sessions |
| `services/runtime/ai/chat_worker_tools.py` | 500 (=budget, net 0) | v1 refusal line → `if not is_v1(sess): return exec_build_team_v2(...)` |
| `services/tests/test_process_ir_clarify.py` | 403 | **new** — 13 tests |

## Contracts / shapes
- `answer_v2(session, *, element_id: str|None, text, tenant_id, locale="vi", actor="", llm=None, recompose_fn=None) -> dict`
  = T-8 `_response(team_proposal)` + `clarify: {element_id, question_id, attempt, max_answers, outcome: resolved|pending|gap,
  open_questions:[{id, element_id, reason}]}`. `element_id=None` ⇒ first open (non-gapped) question in IR order.
  Raises `ClarifyError(code, message_vi)` — `ANSWER_EMPTY`, `IR_MISSING`, `NO_OPEN_QUESTION`, `ELEMENT_NOT_FOUND`, `TURNS_DRIFT`;
  `ComposeVersionUnsupported` (not v2); T-8 `AppException`s (stale draft, not runnable, request missing) propagate.
- `team_sessions.data.process_ir` (T-8 shape) gains: `source_turns` (raw turns: `[typed_description, answer1, …]`),
  `turns` extended with the redacted answer turn, `patches[]` = `{element_id, question_id, attempt, outcome, ops (RFC-6902:
  replace/add/remove at /<section>/<i>[/rule] or /<section>), answer_turn, at}`, `gaps[]` = `{element_id, reason, status:
  "chưa biểu diễn được", at}`, `derived_questions` (rewritten by the recompose).
- Re-extraction target: a step of kind clean/aggregate whose question reason ∈ {rule_not_expressible, rule_needs_values,
  rule_no_effect, column_missing} (or id `q_rule_*`) ⇒ its Rule IR (`submit_rule`); any other element ⇒ its kind call with
  the schema narrowed to `items` min=max=1 and `id ∈ [element_id]`; a kind-level question (T-4 AD-T4-7, `element_id`="output"…)
  ⇒ the whole section. New questions on the target: id `q_clarify_<element>_<reason>`.
- Chat: `build_team` tool input `element_id` (or `answer: true`) on a v2 session ⇒ `answer_v2(text = TurnState.user_message)`
  (the person's sanitized words, never the model's paraphrase); no `element_id` ⇒ `v2_propose_for(sess)` (T-8 `propose_v2`);
  unknown version ⇒ `v1_compose_refusal`. Result to the model = ids/reasons/counts only (no customer text). Receipt =
  composer's own if returned, else read from the row `draft_version` move (`store.draft_version`), queued as `draft_updated`.
  No version move ⇒ `DRAFT_NO_CHANGE` tool error (same as v1's `DraftNoChangeError`). Composer `AppException` ⇒ tool error
  with the first issue code + `safe_detail` (no crashed turn).

## Tests (real, PG 5434, private template `agentos_v2_t9_tmpl`, `-n 0`)
- `test_process_ir_clarify.py` **13 passed**. Baseline IR built by the REAL T-4 extract (LLM double at `invoke_openai_compat`,
  real gateway + `ai_invocations`) → T-5 `prepare_ir`. Covered: only the asked element changes (whole IR byte-compared vs
  expected), the answer reaches the model as a new turn, ONE re-extraction call; the main test uses the **real** `recompose`
  (T-8 `compose_from_ir` + `persist`) and checks the persisted graph node is no longer pending; unresolved ⇒ stays pending,
  other questions untouched, `ops == []`; item answer narrowed (maxItems 1, id enum) with k=3 consensus, offsets computed on
  the answer turn, other sections byte-equal; 4th answer ⇒ gap, 0 model calls, IR unchanged, next `None` pick skips it;
  named refusals (v1, IR missing, turns drift, no open question — 0 model calls); invariant rejects a side change;
  re-validation findings on other elements are NOT attached; chat: answer routed with the person's words + `draft_updated`;
  **input guard block ⇒ `answer_v2` never called; output guard block ⇒ reply replaced after the patch** (real `teams_chat`
  guard engine, model seam doubled); no `element_id` ⇒ propose; composer refusal ⇒ tool error.
- Exit-gate set: clarify + `test_guard_surfaces.py` + `test_chat_worker*.py` (3 files) + `test_routes_teams_chat.py` +
  `test_teach_compose_version.py` + `test_process_ir_extract.py` ⇒ **131 passed, 1 failed** — the failure is
  `test_teach_compose_version.py::test_chat_build_team_door_never_composes_a_v2_session[v2]` (T-10's file): it pinned the
  Stage-1 refusal code; v2 sessions now go to the v2 composer as T-10 itself requested ("route it to propose_v2/answer_v2").
  The invariant it protects (`v1_trap.calls == 0`) still holds; see REQ-1.
- Red-when-reverted (scratchpad `t9mut/mut.py`, each restored): no single-item narrowing → 1 red · answer not a turn → 2 ·
  no answer cap → 1 · old target questions kept → 4 · all issues attached → 1 · chat ignores element_id → 2 · chat v2
  branch reverted → 4.
- `ruff` clean; budgets: 448/118/500/403; `secret-scan.sh` on the 4 files CLEAN; no env reads. Private DBs dropped (2).
- Context7: no new library; `jsonschema` `Draft202012Validator` as T-4 (4.26.0, `unverified` vs latest docs — not re-queried).

## Decisions (AD-*)
- **AD-T9-1** Recompose with T-8's halves (`compose_from_ir` + `persist`), NOT `propose_v2`: `propose_v2` is idempotent on
  the request hash and would return the cached draft; draft + `process_ir` land in ONE version-checked `mutate_draft`.
  Dry-run clock = the stored `dry_run_clock` (deterministic recompose), else now.
- **AD-T9-2** Re-extraction redacts old turns + answer + context in ONE pass and requires the old turns to come out exactly
  as stored (`TURNS_DRIFT` otherwise) — the IR's offsets index them; strict-mode tokens stay stable because the answer is
  appended after them.
- **AD-T9-3** Only T-5 findings ON the target become questions; everything else must be byte-identical
  (`assert_only_target_changed`, AssertionError = code bug, nothing persisted). Downstream effects of a changed element are
  surfaced by the recompile/dry run (T-8 derived questions), not by re-asking other elements.
- **AD-T9-4** A re-extracted source/step/param grounded only in pasted data is NOT dropped (others reference it): kept +
  `evidence_missing`. Outputs/notifications/approvals may be removed by the answer (e.g. "không cần duyệt" ⇒ B rule).
- **AD-T9-5** The chat door uses the existing `build_team` tool + `element_id` (the tool list lives in `chat_worker.py`,
  outside my files); the answer text is `TurnState.user_message`, so the model only chooses WHICH question.
- **AD-T9-6** Gap path writes `process_ir` only (`store.update`, bumps the row version) — no recompile (IR unchanged).
- **AD-T9-7** Guard: no new surface (D-15). The answer turn is guarded in (`guard_input_frame` before the loop) and out
  (`guard_output_reply` on the final reply) by `teams_chat`; tests prove both change the outcome on this path.

## Debt (orchestrator → ledger)
- P3 · `clarify.py` imports T-4 privates (`_Run`, `_Ask`, `_redact`, `_candidates`, `_stream_columns`, `_unredact`) and T-8
  privates (`compose._turns`, `compose._now`, `compose._response`) — expose public names (REQ-2/REQ-3).
- P3 · two `draft_version`s (blob key used by `mutate_draft` CAS vs the row column bumped by `store.update`); the chat v2
  receipt reads the column. Unify or document in the store.
- P3 · R-9 Portal acceptance (answer via chat card on a pending node, INV-1) is T-11's; golden v2 turn-2 depends on REQ-4.

## REQUESTS (outside my files)
- **REQ-1 (orchestrator, T-10 test)**: update `test_teach_compose_version.py::test_chat_build_team_door_never_composes_a_v2_session`
  — `[v9]` keeps `COMPOSE_VERSION_UNSUPPORTED`; `[v2]` should assert `v1_trap.calls == 0` and that the v2 door was reached
  (patch `chat_worker_v2.v2_propose_for`), not the old refusal code.
- **REQ-2 (T-4 owner)**: expose `extract.extract_element(...)` (or public `Run/Ask/redact_parts/stream_columns`) so clarify
  stops importing privates.
- **REQ-3 (T-8 owner)**: make `compose._turns` / `_now` / `_response` public (`request_turns`, `run_now`, `proposal_response`).
- **REQ-4 (chat contract, `chat_worker_contract.py` + system prompt)**: add `element_id` (string) to `BUILD_TEAM_TOOL.input_schema`
  and one line to its description ("phiên v2: khi người dùng trả lời câu hỏi của bản nháp, gọi build_team với element_id
  của câu hỏi"); expose the open questions (id/element_id/reason) in `get_current_draft` for v2 sessions. Until then the
  model can only reach `answer_v2` by guessing the key — T-12/T-13 golden turn 2 needs this (or a deterministic route door:
  `POST /teach/{id}/chat` on a v2 session with open questions → `answer_v2`).
