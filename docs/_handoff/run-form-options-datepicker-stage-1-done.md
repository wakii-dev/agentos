# run-form-options-datepicker — Stage 1 done (2026-10-29)

> Spec: docs/specs/run-form-options-datepicker.html · Orchestrator: docs/_handoff/run-form-options-datepicker.md
> Nhánh `feat/run-form-options-datepicker` (từ `ci` @ 5f9ae312). CHƯA commit. Không chạy kind/docker (B).

## T-1 — hợp đồng `hint` backend (agent A, bị dừng giữa chừng; orchestrator kiểm + bổ sung)

File đổi: `services/runtime/tools/mcp_options.py`, `services/runtime/intent/slot_options.py`,
`services/runtime/ai/chat_card_form.py`, `services/runtime/ai/chat_card_schema.py`,
`services/api/_approval_options.py`, test: `test_mcp_options.py`, `test_intent_slot_options.py`,
`test_approval_amendments.py`, `test_s3_w6_pack.py`, MỚI `test_chat_card_form_hints.py`.

Hợp đồng:
- `x-agentos-options-from` nhận thêm `"hint": {"field": "<khoá item>", "format": "… {value} …"}`
  (đúng một `{value}`; sai ⇒ `OptionsSourceError`; `pack_checks` đã đi qua `parse_source` nên seed
  cũng chặn). `OptionsSource.hint: OptionsHint | None`; `OptionsHint.render(item) -> str | None`.
- `Choice(value, label, hint|None)` (NamedTuple). `pick`/`load_options` trả `list[Choice]`.
- `slot_options`: `CHOICE_HINTS_KEY = "slot_choice_hints"` trong `plan.context_refs`
  (`{slot: {label: hint}}`); `with_choices` thêm `value_hints` song song `values` chỉ khi có hint.
- `chat_card_form._build_field` chép `value_hints` (cùng độ dài `values`; lệch ⇒ bỏ, log debug);
  `chat_card_schema._FIELD` khai `value_hints: array[string|null]`.
- `_approval_options.choices` items: `{value, label, hint}` (khoá cũ giữ).
- `slot_derive.py` không dùng pick/load_options ⇒ không đổi.

Exit gate: `uvx ruff check` các file đổi → All checks passed; `py_compile` OK;
`bash scripts/lint-guardrails.sh` → 1 error "Error Handling" ở file KHÁC (có sẵn trên `ci`), không
thêm BLOCK mới. **pytest CHƯA chạy local** (`.venv` không có pytest/fastapi, không PG) — chạy trên CI.
`import services.api._approval_options` fail local vì thiếu fastapi (môi trường), không phải lỗi code.

⚠️ Agent A đã sửa `contracts/schemas/chat-card.schema.json` bằng tay (thêm `value_hints` + `file`);
orchestrator **REVERT** vì `contracts/generated/*` phải sinh bằng `make contracts-gen`
(cần `cargo-typify`, không cài trên máy yếu). Việc còn: chạy `make contracts-gen` trên máy có
toolchain để đưa `value_hints` vào contract + generated TRONG CÙNG MR trước merge (ghi TECHDEBT P1
nếu không kịp).

## T-4 — DatePicker Portal (agent B) — xem `-stage-1-T4.md`
`services/ui-v2/src/components/{DatePicker.tsx (244 LOC), datePickerModel.ts, *.test}`; `ui.tsx` re-export.
32 test pass; tsc/eslint sạch. Ghi chú cho T-3: import vòng `ui.tsx ↔ DatePicker.tsx` (đang chạy được),
popover `absolute top-full` chưa tự lật, kiểm trong thẻ chat `overflow-hidden`.

## T-5 — nhãn kiểu dữ liệu (agent C) — xem `-stage-1-T5.md`
`lib/labels.ts::inputTypeLabel`, `WorkflowStructure.tsx` (+test), `WorkflowRun.tsx` (1 dòng hint).
41 test pass; tsc/eslint sạch.

## Stage 2 (đang chạy, 4 agent song song)
T-2 BFF `GET /v2/workflows/{id}/input-options` · T-3 Portal form · T-6 Cowork · T-7 pack 1.3.2.
