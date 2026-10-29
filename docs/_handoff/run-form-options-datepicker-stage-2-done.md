# run-form-options-datepicker — Stage 2 done (2026-10-29)

> Spec: docs/specs/run-form-options-datepicker.html · Reads: `-stage-1-done.md` · Chi tiết từng T: `-stage-2-T2.md`, `-T3.md`, `-T6.md`, `-T7.md`. CHƯA commit. Không kind/docker (B).

| T | Kết quả | Exit gate (orchestrator chạy lại) |
|---|---|---|
| T-2 BFF `GET /v2/workflows/{wf_id}/input-options` | `services/api/_run_form_options.py` (mới, 109 LOC) + route trong `routes_v2_workflows.py` (155 LOC) + counter `agentos_run_form_options_total{outcome=loaded|failed|no_source}` + `test_run_form_options.py` (8 test, cần fixture `client` PG ⇒ CI) | ruff sạch; py_compile OK |
| T-3 Portal form | `lib/types.ts` (`InputChoice`, `WorkflowInputOptions`, `choices`), `lib/api.ts::workflowInputOptions`, `lib/kbCardTypes.ts` (`value_hints`), `runFormModel.ts` (`FieldChoices`, `fieldChoices`, `choicesReady`, `fieldError(input, raw, choices?)`), `TypedRunField.tsx` (160 LOC: select 3 nguồn, loading/alert/Thử lại, `DatePicker` cho `date`), `WorkflowRun.tsx` (181 LOC, useQuery + fail-closed), `intentFormModel.fieldChoices` | vitest 14 file / 125 test pass; `tsc --noEmit` OK; eslint sạch |
| T-6 Cowork | `form.ts` (+`value_hints`), `FormCardView.tsx` (188 LOC; option `label · hint`; `date` ⇒ `DatePicker` import `@/components/ui` — Cowork alias `@` → ui-v2, KHÔNG port 2 bản), `FormCardView.test.tsx` (4) | 24 vitest pass (qua node_modules ui-v2); `npm ci` + `npm run typecheck` Cowork chạy lại trên CI |
| T-7 pack 1.3.2 | `hr-leave-request.json`: version 1.3.1→1.3.2, `hint` ở `leave_type` + `createLeaveRequest.leaveTypeCode`, `_comment` 1.3.2; `test_leave_pack_aegis.py` | JSON OK; `parse_source` cả 2 chỗ OK; `pick()` mock ⇒ ODY "tối đa 12 ngày"; `pack_lint.py` thiếu dep local ⇒ CI |

Backend thuần không PG (orchestrator): `test_chat_card_form_hints.py` + `test_mcp_options.py` + `test_intent_slot_options.py` ⇒ 56 pass; `test_chat_cards_schema.py` + `test_s3_w6_pack.py` + `test_leave_pack_aegis.py` ⇒ 151 pass, 4 error = fixture `pg_store` (CI).
Guardrails: `chat_card_schema.py` 501→500 LOC (rút comment); không BLOCK. Secret-scan diff: CLEAN.

Lệch spec đã ghi: OQ-5 (Cowork dùng chung DatePicker, không port). Nợ: TD-2270 (contract `chat-card.schema.json` + generated chưa regen — cần toolchain `cargo-typify`).
File NGOÀI việc này đang có trong working tree (không đụng, không đưa vào MR): `docs/devops-deployment/ci-factory-config-diffs/*.yaml`, `docs/_handoff/local-fresh-bootstrap-e2e-2026-10-19.md`, `docs/integrations/README.md`, `docs/integrations/inside-hr-api-requests.md`.

## Stage 3 (đang chạy)
Senior review Pass 1 (tự patch) ∥ hướng dẫn VN/EN (R-7) → tracker → báo B test trên CI → commit + MR sau khi B xác nhận.
