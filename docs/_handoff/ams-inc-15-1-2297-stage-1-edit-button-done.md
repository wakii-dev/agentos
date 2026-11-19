# ams-inc-15-1-aegis — Stage 1 (edit button on the confirm card) — done
> GitLab #2297 · spec `docs/specs/ams-inc-15-1-aegis.html` (B approved 2026-11-19) · generic: every confirm card of a plain workflow run.

## Files changed
- `services/runtime/ai/chat_card_schema.py` — `_FORM_CARD` extracted (reused by `form` and as `confirm.edit_form`); confirm gains OPTIONAL `edit_form`.
- `services/runtime/ai/chat_card_form.py` — new `edit_form(definition, plan, title, today)` + `EDIT_SUBMIT_LABEL = "Cập nhật"` (every input, `advanced` in the advanced bucket, pre-filled via `shown_params`, same builder `form_from_definition`).
- `services/runtime/ai/chat_cards.py` — `confirm_from_plan(..., edit_form=)`.
- `services/runtime/ai/surface_cowork.py` — `park_confirmation` (shared Cowork + Portal) builds it through `_edit_form_of` (only `run_workflow` plans that are not tool plans).
- `contracts/schemas/chat-card.schema.json` + `contracts/generated/{ts,python,rust}/schemas.*` — regenerated with `make contracts-gen`.
- `apps/cowork/src/cards.ts` — `ConfirmCard.edit_form?: FormCard` (type only; Cowork ignores it, its guard checks only `plan_hash`/`rows`).
- `services/ui-v2/src/lib/kbCardTypes.ts` (`KbConfirmCard.edit_form?`), `components/kb/IntentCards.tsx` (`ConfirmView`: Sửa button, reuses `IntentFormCard`, "Quay lại thẻ xác nhận"), `lib/kbLabels.ts` + `kbLabels.messages.ts`, `i18n/en/kb.json`, `i18n/vi.json` (extract).
- Tests: `services/tests/test_confirm_edit_form.py` (new), `services/ui-v2/src/components/kb/IntentCards.test.tsx`.
- Docs: `docs/guide/user-guide.html` (VN), `docs/guide/agentops-user-guide.html` (EN).

## Shape before → after
confirm card: `{card, turn_id, plan_hash, title, effects, delegation_level, rows, confirm_label, cancel_label}` → same + optional `edit_form: <form card>` (`form_id = plan.target`, `turn_id = plan.turn_id`, `submit_label "Cập nhật"`, fields pre-filled, `source: "user"` for plan values). Absent ⇒ no button (tool/sheet plans, no inputs).

## Flow / trust
Sửa → card becomes `IntentFormCard` → submit → `onSubmitForm(title, {of_turn, form_id, values})` = the SAME `ChatBody.form` path as the missing-inputs form (`_intent_chat._route`: `guard_form_values`, `value_problems`, `gateway_turn`, `park_confirmation`) → NEW confirm card with a NEW `plan_hash`. `/kb/chat/confirm` is untouched and never reads client params; the old card shows only the locked form after submit (no Đồng ý). Thôi/Đồng ý unchanged. Sửa disabled when `onConfirm` is absent/disabled.

## Verification
- `npm run check:fe` rc=0 (eslint, tokens, i18n en/vi balanced 6520/6520, tsc, tsc e2e); `npx vitest run IntentCards IntentFormCard KbChatIntent KbChatRunFollow` = 42 passed (4 files). New vitest cases are red on HEAD `IntentCards.tsx` (3 failed when reverted).
- `pytest --noconftest services/tests/test_confirm_edit_form.py services/tests/test_chat_cards_schema.py` = 95 passed; the 2 schema-dependent new tests go red when `chat_card_schema.py`/`chat_cards.py` are reverted. ruff clean on touched py (2 pre-existing F401 in untouched `intake_from_columns.py`/`spec_workflow.py`).
- `make contracts-check` OK (with the regenerated contracts staged; unstaged it reports drift by design).

## NOT verified
- The PG-harness suite (`scripts/test-eks.sh`, incl. `test_kb_chat_intent_routes.py`, `test_chat_gateway_routes.py`) was NOT run: the repo conftest needs PG and I did not launch the EKS Job. The new/covered python tests are pure and ran with `--noconftest`. A real E2E through the ingress (click Sửa → submit → new card) was not done.
- Residual: the superseded confirmation row stays parked server-side until it expires; only the UI retires it (a replay of the old card's confirm still needs its own `plan_hash`). Say if B wants the old row cancelled on re-plan.

## Note for GitLab #2289 (not fixed here)
The pre-fill reads `shown_params(plan)`; if a plan param already holds a placeholder (e.g. `TAXID_1`), the form shows it and a submit re-sends it. #2289 must be fixed at extraction; this path neither adds nor masks it.
