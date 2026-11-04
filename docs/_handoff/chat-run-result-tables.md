# chat-run-result-tables — Execution Prompt
> Plan: docs/specs/chat-run-result-tables.html (B ủy quyền điều phối 2026-11-04 sau spec review Pass 1 — OQ-1, OQ-2 chốt) · Issue #1818 · Stages: 0 + 3 · Deliverables: 7 (T-1…T-7)

## TASK
Tin kết quả của lượt chạy giao từ chat (Portal kb-chat, chat Dạy việc, Cowork) mang các bảng kết quả khai trong `result_steps` — cùng số với `/runs/:id`, nhãn cột/giá trị khai được — qua MỘT builder `services/runtime/run_result_chat.py`; INC-08.1 là test case (chỉ dữ liệu).

## WORKING DIR
`/Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-1818`, nhánh `feat/1818-chat-ngay-trong-tin-run-result-result` (cắt từ `ci`, HEAD `b6c78028`). Không `git stash` trần; không commit trong stage.

## CONTEXT
- Hôm nay: `GET /runs/{id}/summary` thêm `results` lúc đọc (`run_result_tables.load_results`, ≤ 200 dòng); 3 cửa chat dựng thẻ `run_result` riêng, không có bảng (`compose` không có thẻ; `run_summary._push_chat_card`; `_chat_dispatch._bare_result`).
- Không LLM nào trong đường này (số từ step outputs đã lưu; dòng kết luận = ô `reason` nguyên văn).
- Test backend: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <args>` (Job trên EKS, PG riêng). Có đỏ sẵn trên HEAD ⇒ so DANH SÁCH với baseline stage 0.
- Worktree CHƯA có `.venv`, `services/ui-v2/node_modules`, `apps/cowork/node_modules`, `scripts/contracts/{node_modules,.venv}` ⇒ stage 0. Python: `../../.venv/bin/python` (checkout chính).
- Đã kiểm (spec §Design "Đã kiểm"): pack W2 sinh lại không cần xlsx; INC-08.1 phải nâng 1.3.0 → 1.4.0; Rust Cowork không deserialize ChatCard chặt; hai hook cuối lượt chạy song song.

## OWNER DECISIONS
- B 04/11: tầng chung qua `result_steps` (không code riêng INC-08.1); MỘT nguồn số với trang lượt chạy; bảng 1 = "Kết luận: …" + trường chính, bảng 2 đủ cột, bảng 3+ thu gọn, ≤ 20 dòng/bảng + "Còn N dòng — xem chi tiết"; nhãn cột/giá trị làm đợt này (bảng mã paymentType/paymentStatus ICT NGOÀI phạm vi); lưu bảng trong transcript được chấp nhận (nêu trần + thời gian giữ).
- OQ-1 (chốt): `value_labels.check_id` paid "Đã thu đủ", partly_paid "Thu một phần", not_paid "Chưa thu", oms_gateway_mismatch "OMS lệch cổng thanh toán"; `key_columns` = `order_status` "Trạng thái đơn", `total_bill` "Tổng hoá đơn", `payments` "Số mã thanh toán", `paid` "Đã thu", `unpaid` "Chưa thu", `paid_total` "Tổng đã thu", `owing_total` "Tổng còn thiếu", `mismatch` "Lệch OMS"; `headline` = `reason`. Nhãn các cột còn lại: spec §7.
- OQ-2 (chốt): E2E thật 3 đơn INC-08.1 sau merge vào `ci`; kiểm khói trước merge trên dev EKS (mock `ict-order-read`, mã `ICT-MOCK-0801/0805/0806`).
- Spec AD-1…AD-8 (đặc biệt AD-6 bản ghim, AD-7 trần 16 KiB, AD-8 nhãn hỏng lúc chạy ⇒ bỏ khoá, không raise).

## CONSTRAINTS
- G0 (harness: Context + Validation + Observability + Orchestration), G4 (đọc module + caller + mẫu trước khi viết; không mở đường thứ hai; không gold-plating), G5 (ngân sách file — spec §Design "Ngân sách file"; `chat_card_schema.py` 500/500 ⇒ tách `chat_card_run_result.py`; `worker.py` 500/500 KHÔNG sửa; `test_chat_cards_schema.py` 787/800 KHÔNG thêm), G6/P5 (không lời gọi `LLMService`/gateway mới; guard kb-chat giữ nguyên — refusal ⇒ bỏ thẻ), P1.2 (không tên use case trong code production), P4 (token, router `Link`, i18n `t()` + `check:i18n`, a11y), P3.1 (mọi kubectl/helm `--context eks-agentos-dev`; không bao giờ đích `*agentops*`), G13 (không hạ tầng local).
- Hợp đồng: chỉ agent A (stage 1) chạy `make contracts-gen` / sửa `contracts/**`.
- Không sửa tay pack hoàn tất — chỉ overlay + lệnh sinh lại (spec §7).
- Không commit trong stage; commit chỉ sau khi người dùng test + xác nhận (P8.1), author = git identity của developer, không dòng attribution AI.

## STAGES (DAG)

### Stage 0: chuẩn bị (orchestrator, không sinh mã)
- `bash scripts/contracts/install.sh` · `(cd services/ui-v2 && npm ci)` · `(cd apps/cowork && npm ci)`.
- Baseline đỏ: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k "run_result or kb_chat_run or run_summary or chat_card or guard_surfaces or chat_page_read or teach_rec or worker_metrics or s3_w2" -n 4` trên HEAD chưa sửa → lưu danh sách test đỏ vào handoff.
- Exit gate: `make contracts-check` chạy được (exit 0 trên HEAD); `ls services/ui-v2/node_modules apps/cowork/node_modules >/dev/null`.
- Handoff: `docs/_handoff/chat-run-result-tables-stage-0-done.md` (phiên bản công cụ, danh sách đỏ baseline).

### Stage 1: hợp đồng + khai + bảng — Reads: stage-0-done
| Agent | Deliverables | FILES TO WRITE | Template / canonical path |
|---|---|---|---|
| A | T-1 | `services/runtime/run_result_tables.py`, `services/runtime/workforce_seed/pack_checks.py` (+ mới `pack_checks_result_steps.py` nếu vượt 500), `services/runtime/ai/chat_card_schema.py`, mới `services/runtime/ai/chat_card_run_result.py`, `contracts/schemas/worker-pack.schema.json`, `contracts/schemas/chat-card.schema.json` (dump), `contracts/openapi/agentos-core.yaml`, `contracts/generated/**`, `scripts/_pack_from_template_finish.py` (docstring), `services/tests/test_run_result_tables.py`, mới `services/tests/test_chat_card_run_result.py`, `services/tests/test_s3_w2_pack.py` (CHỈ dòng 464) | `check_result_steps` hiện có (luật chéo trường ở đây, schema chỉ mô tả — như `narrative`); `ResultEntry` frozen dataclass; `_obj` của `chat_card_schema`; dump qua `scripts/contracts/dump-owned.py`; test jsonschema theo mẫu `test_chat_cards_schema.py` |
- Exit gate: `make contracts-check` sạch · `(cd apps/cowork/src-tauri && cargo test contracts)` xanh (tên `ChatCardPhase` không đổi) · `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_run_result_tables.py services/tests/test_chat_card_run_result.py services/tests/test_chat_cards_schema.py services/tests/test_run_status_contract.py services/tests/test_contracts_owned_dumps.py services/tests/test_s3_w2_pack.py services/tests/test_teach_rec_summary.py -n 4` xanh · `wc -l services/runtime/ai/chat_card_schema.py services/runtime/workforce_seed/pack_checks.py` ≤ 500 · scope ✅ T-1.
- Handoff: `docs/_handoff/chat-run-result-tables-stage-1-done.md` (shape `ResultEntry`, 4 trường `RunSummaryResultTable`, `_RUN_RESULT_TABLE`, tên type TS/Rust sinh ra, số test).

### Stage 2: builder + 3 cửa + Portal + Cowork + pack (song song) — Reads: stage-1-done
| Agent | Deliverables | FILES TO WRITE (không chồng) | Template / canonical path |
|---|---|---|---|
| B | T-2 | mới `services/runtime/run_result_chat.py`, `services/runtime/run_summary.py`, `services/runtime/ai/kb_run_message.py`, `services/runtime/ai/chat_run_followup.py`, `services/api/_chat_dispatch.py`, mới `services/tests/test_run_result_chat.py`, `services/tests/test_kb_chat_run_followup.py`, `services/tests/test_run_summary_row_enrich.py` | spec §4 chữ ký `result_card_for(run, *, store, door, summary=None, definition=None, steps=None)`; bản ghim qua `definition_for_activity`; bản trần = `compute_numbers` + artifacts (gom `_bare_result`); Counter theo mẫu `CHAT_RUN_MESSAGE` (`chat_run_followup.py:63`) |
| C | T-3 | `services/ui-v2/src/components/runs/RunResultTables.tsx`, mới `…/runs/ChatRunResults.tsx` + `.test.tsx`, `…/runs/RunResultTables.test.tsx`, `…/kb/IntentCards.tsx`, `…/kb/KbChatRunResultPoll.test.tsx`, `src/lib/kbCardTypes.ts`, `src/lib/teachRunResultApi.ts`, `…/teach/TeachRunResultCard.tsx`, `src/i18n/en/work.json`, `src/i18n/vi.json` (`npm run i18n:extract`) | `ResultTable` hiện có (export + `useId`), `formatResultCell`; mirror hằng như `runResultPoll.ts:22-24` |
| D | T-4 | mới `apps/cowork/src/ui/RunResultTablesView.tsx` (+ `.test.tsx`), `apps/cowork/src/ui/RunResultView.tsx` + `.test.tsx`, `apps/cowork/src/cards.ts` + `cards.test.ts`, `apps/cowork/src/runLive.ts` | `isRunResultExtras` (`cards.ts:271-277`); `summaryCard` chép `results` nguyên vẹn; kiểu từ `contracts/generated/ts/schemas` |
| E | T-5 | `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json`, `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` (sinh ra), `services/tests/test_s3_w2_pack.py` | overlay `result_steps` + `version` 1.4.0; sinh lại bằng lệnh spec §7 (`services/tests/_dwf_finish_support._finished()`) |
- Conflict check: B/C/D/E không chung file; `test_s3_w2_pack.py` chỉ E ở stage này (A đã xong ở stage 1). `scripts/test-eks.sh` đóng gói cả cây worktree ⇒ đỏ ở vùng của agent khác giữa chừng: chạy lại sau khi agent đó xong; orchestrator chạy cổng gộp cuối stage.
- Exit gate:
  - B: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k "run_result or kb_chat_run or run_summary or chat_card or guard_surfaces or chat_page_read or teach_rec or worker_metrics" -n 4` — danh sách đỏ ⊆ baseline stage 0 · `grep -rn "_bare_result" services/` = 0 · `grep -rn "LLMService\|ai.gateway" services/runtime/run_result_chat.py` = 0 · `bash scripts/lint-guardrails.sh` không FAILED.
  - C: `cd services/ui-v2 && npm run check:fe && npx vitest run src/components/runs src/components/kb src/components/teach` xanh.
  - D: `cd apps/cowork && npm run typecheck && npx vitest run src/cards.test.ts src/ui/RunResultView.test.tsx src/ui/RunResultTablesView.test.tsx src/ui/rowEnrichCards.test.tsx` xanh.
  - E: lệnh sinh lại §7 rồi `git status --short services/runtime/workforce_seed/packs/` = đúng 2 file · `../../.venv/bin/python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` 0 finding · `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_s3_w2_pack.py services/tests/test_s3_w2_golden.py services/tests/test_run_result_tables.py -n 4` xanh.
  - Gộp (orchestrator): cổng stage-0 baseline chạy lại — đỏ ⊆ baseline; scope ✅ T-2…T-5.
- Handoff: `docs/_handoff/chat-run-result-tables-stage-2-done.md`.

### Stage 3 (final): guide → deploy + kiểm khói → review → scan — Reads: stage-2-done
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| F | T-6 | `docs/guide/user-guide.html` (#kb-chat-run-follow, #teach-run-result), `docs/guide/agentops-user-guide.html` (#s6c-chat-run-follow) | mục hiện có của chính các anchor đó |
| orchestrator | T-7 | spec §Tasks/§Verification/Reviewer Log, handoff stage 3 | — |
- Orchestrator T-7: `./scripts/deploy-fast.sh api worker ui-v2` (dev EKS) → kiểm top-down P3.4 → kiểm khói kb-chat dev EKS (spec §Verification E2E bước 2; trước tiên xác minh pack W2 đã cài cho `fptshop` + mock nhận token — không đạt ⇒ ghi lý do, đi tiếp) → review G8 (senior architect, model mạnh nhất, vòng tới 0 P0–P1) → `bash scripts/secret-scan.sh --staged` → chờ người dùng test + xác nhận → commit → MR vào `ci` với `Closes #1818` (push chỉ khi được bảo) → sau merge: E2E thật 3 đơn INC-08.1 trên CI (§Verification bước 3–7, so máy từng ô chat ↔ `GET /api/runs/{id}/summary`).
- Mở 2 issue `kind::tech-debt` (nhãn theo `scripts/gitlab/labels.json`, milestone `backlog`): (a) `check_result_steps` trong `workflow_versions.publish_version` (AD-8); (b) thời gian giữ transcript `kb_message` / `team_chat_messages` theo `data_classes` (spec §8).
- Exit gate: `python3 -c "import html.parser;html.parser.HTMLParser().feed(open('docs/guide/user-guide.html').read())"` (+ EN) · `grep -n "Kết luận" docs/guide/user-guide.html` có ở #kb-chat-run-follow · kiểm khói dev EKS đạt (hoặc lý do ghi lại) · review 0 P0–P1 · scan CLEAN.
- Handoff: `docs/_handoff/chat-run-result-tables-stage-3-done.md` (E2E, metric `agentos_chat_run_results_total{door,outcome}`, issue mở).

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent theo bảng · kiểm cổng thoát BẰNG LỆNH (không tin lời kể) · FAIL ⇒ quy trình G4.3 trong stage đó, không bỏ qua · cập nhật spec §Tasks (✅/❌ + bằng chứng) + issue #1818 · viết handoff · mở stage sau.

## ERROR RECOVERY
Agent về thiếu ⇒ chạy lại đúng phần thiếu · EKS/BuildKit/Job lỗi ⇒ khởi động lại, không mock, không chạy PG local · job dài (`test-eks.sh`, deploy) ⇒ chạy nền, theo dõi · công cụ tra tài liệu không có ⇒ ghi `unverified` (đợt này không thêm thư viện) · 2 lần sửa cùng chỗ vẫn đỏ ⇒ đổi cách tiếp cận (G4.3.6).

## FINAL EXIT
R-1…R-12 / T-1…T-7 100% ✅ · kiểm khói dev EKS + E2E CI 3 đơn: 0 ô lệch chat ↔ `/runs/:id`, "Kết luận" == `results[0].rows[0][reason]` · review 0 P0–P1 · scan CLEAN · commit sau xác nhận của người dùng.
