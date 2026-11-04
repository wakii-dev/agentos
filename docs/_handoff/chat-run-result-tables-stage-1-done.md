# chat-run-result-tables — stage 1 done (T-1, 2026-11-04)

> Agent A. Không commit. Spec §Tasks T-1 = ✅ + AD-9…AD-12 đã ghi.

## Files changed (đúng danh sách stage 1)
- `services/runtime/run_result_tables.py` (203 → 340) — `ResultEntry`, 4 khoá khai, `metadata_problems`, 4 trường ra.
- `services/runtime/workforce_seed/pack_checks.py` (431 → 443) — `check_result_steps` gọi `metadata_problems` (không cần `pack_checks_result_steps.py`).
- `services/runtime/ai/chat_card_schema.py` (500 → 490) — bỏ `_RULE_IMPACT/_RUN_NUMBERS/_RUN_ARTIFACT/_RUN_DIFF/_RUN_ROW_SUMMARY/_NUM_STR_OR_NULL`, import từ module mới; `run_result.results` thêm (tuỳ chọn).
- MỚI `services/runtime/ai/chat_card_run_result.py` (109) — schema con của `run_result` + `RUN_RESULT_TABLE` + hằng trần.
- `contracts/schemas/worker-pack.schema.json` (tay), `contracts/openapi/agentos-core.yaml` (tay), `contracts/schemas/chat-card.schema.json` (dump), `contracts/generated/**` (`make contracts-gen`).
- `scripts/_pack_from_template_finish.py` — chỉ docstring.
- `services/tests/test_run_result_tables.py` (188 → 313), MỚI `services/tests/test_chat_card_run_result.py` (166), `services/tests/test_s3_w2_pack.py` (CHỈ dòng 464: `{e.step_id: e.columns for e in declared_result_entries(definition)}`).
- `docs/specs/chat-run-result-tables.html` — ô T-1 + AD-9…AD-12.

## Shape
### `run_result_tables.ResultEntry` (frozen dataclass)
`step_id: str` · `columns: list[str] | None` · `labels: dict[str, str] | None` · `value_labels: dict[str, dict[str, str]] | None` · `headline: str | None` · `key_columns: list[str] | None` (None = không khai, hoặc khai hỏng ⇒ bị bỏ).
`declared_result_entries(definition) -> list[ResultEntry]`; `declared_result_steps` giữ chữ ký.

### 4 khoá mới của một mục `result_steps` (object)
Hằng: `RESULT_LABELS_KEY="labels"`, `RESULT_VALUE_LABELS_KEY="value_labels"`, `RESULT_HEADLINE_KEY="headline"`, `RESULT_KEY_COLUMNS_KEY="key_columns"`, `RESULT_ITEM_KEYS`, `RESULT_LABEL_MAX_CHARS=80`, `RESULT_KEY_COLUMNS_MAX=8` (đều ở `run_result_tables.py`).
Luật (MỘT nơi: `metadata_problems(item, *, first) -> {khoá: lý do}`):
- mọi khoá mới cần `columns` của mục (không có ⇒ lỗi từng khoá);
- `labels`: dict không rỗng, nhãn chuỗi 1..80 ký tự (không chỉ khoảng trắng), mọi cột ∈ `columns`;
- `value_labels`: dict không rỗng `{cột: {giá trị thô (chuỗi không rỗng): nhãn 1..80}}`, map trong không rỗng, mọi cột ∈ `columns`;
- `headline`: CHỈ mục đầu (`result_steps[0]`), chuỗi ∈ `columns`;
- `key_columns`: CHỈ mục đầu, cần `headline` hợp lệ, 1..8 chuỗi phân biệt, ∈ `columns`;
- khoá lạ trong mục ⇒ lỗi shape cũ.
Cài pack: `check_result_steps` raise `ValueError("result_steps item 's1': labels names column(s) ['x'] that columns does not list")` (lý do đầu tiên). Lúc chạy (AD-8): bỏ riêng khoá hỏng, `logger.warning("result step %r: ignoring invalid display metadata %s", step_id, [tên khoá])` — không log giá trị.
JSON schema `worker-pack.schema.json`: `labels` (minProperties 1, value string 1..80), `value_labels` (minProperties 1, inner minProperties 1, propertyNames minLength 1, value 1..80), `headline` (string minLength 1), `key_columns` (1..8, unique, string minLength 1); luật chéo trường chỉ trong `description`.

### `RunSummaryResultTable` (OpenAPI) — 4 trường tuỳ chọn mới
`column_labels: (string|null)[]` (thẳng hàng `columns`; mục khai `labels`) · `value_labels: {col: {raw: label}}` · `headline_column: string` · `key_columns: string[]` (maxItems 8). Vắng khi không khai ⇒ JSON trả ra như cũ (test `test_undeclared_metadata_adds_no_key`). `column_labels` có cả ở entry không succeeded (= `[]`, thẳng hàng `columns=[]`); 3 trường kia có mặt mọi trạng thái khi khai. `rows` giữ giá trị thô.

### Thẻ `run_result.results` (`chat_card_run_result.py`)
`RUN_RESULTS = {"type":"array","maxItems":8,"items":RUN_RESULT_TABLE}` — không vào `required`.
`RUN_RESULT_TABLE` (`title: "RunResultTable"`, `additionalProperties: false`), required `step_id, title, status, columns, rows, row_count, truncated`:
`step_id/title/status` string · `columns` string[] maxItems 40 · `rows` array maxItems 20 của array maxItems 40 items `{}` (`tsType: unknown[][]`) · `row_count` int ≥ 0 · `truncated` bool · `column_labels` (string|null)[] maxItems 40 · `value_labels` object→object→string · `headline_column` string · `key_columns` string[] maxItems 8 (`tsType: string[]`).
Tập trường == `RunSummaryResultTable.properties` (test boundary). Validator tay không đi vào `additionalProperties:{schema}` (kiểu trong `value_labels`) và không có `maxLength` ⇒ builder stage 2 phải bảo đảm trần ô 500 ký tự + 16 KiB.

### Hằng trần (chủ: `services/runtime/ai/chat_card_run_result.py`, AD-10 — stage 2 import, KHÔNG khai lại)
`CHAT_RESULT_MAX_TABLES=8` · `CHAT_RESULT_MAX_COLUMNS=40` · `CHAT_RESULT_MAX_ROWS=20` · `CHAT_CELL_MAX_CHARS=500` · `CHAT_RESULTS_MAX_BYTES=16*1024` · `TOO_LARGE="too_large_for_chat"` · `KEY_COLUMNS_MAX=8`.

### Tên kiểu sinh ra
- TS `contracts/generated/ts/schemas.ts`: `export interface RunResultTable`; trong `ChatCard` (nhánh `run_result`) `results?: [] | [RunResultTable] | … (≤ 8)` — union tuple (như `sample_rows`), dùng `.map/.slice/.length`; `rows: unknown[][]`, `key_columns?: string[]`. `WorkerPackDefinition.result_steps` item thêm `labels/value_labels/headline/key_columns`.
- TS `openapi.ts`: `components["schemas"]["RunSummaryResultTable"]` thêm 4 trường optional.
- Rust `schemas.rs`: `pub struct RunResultTable` (`column_labels: Vec<Option<String>>`, `headline_column: Option<String>`, `key_columns: Vec<String>`, `value_labels: HashMap<String, HashMap<String,String>>`, `rows: Vec<Vec<serde_json::Value>>` …); `WorkerPackDefinitionResultStepsItemObject{Headline,KeyColumnsItem,LabelsValue,ValueLabelsValueKey,ValueLabelsValueValue}`. `ChatCardPhase` KHÔNG đổi tên (cargo test contracts 3/3).
- Python `schemas.py`: `Result` (bảng thẻ — datamodel-codegen bỏ qua `title`), `Row1`, `KeyColumn`; `openapi_models.py` `RunSummaryResultTable` thêm 4 trường.

## Cổng thoát (đã chạy)
1. `make contracts-gen` OK; `make contracts-check` → `[contracts/check] OK` (chạy với `GIT_INDEX_FILE` tạm đã `git add contracts/`, index thật không động — check so worktree với index).
2. `(cd apps/cowork/src-tauri && cargo test contracts)` (cargo ở `~/.cargo/bin`): 3 passed.
3. pytest không PG (`--noconftest -o addopts=''`): `test_run_result_tables` 53 · `test_chat_card_run_result` 19 · `test_chat_cards_schema` 90 · `test_run_status_contract` 11 · `test_contracts_owned_dumps` 5 · `test_s3_w2_pack` 23 pass/1 skip/2 ERROR · `test_s3_w2_golden` 44 · `test_chat_card_form_hints` 5 · `test_teach_rec_summary` 9 pass/7 ERROR. Mọi dòng FAILED/ERROR ⊆ `tmp/baseline-1818/baseline-1818.txt` (ERROR thiếu fixture PG). Chưa chạy (cần PG): 2 test install của `test_s3_w2_pack`, 7 test của `test_teach_rec_summary`.
   Red-when-reverted: bỏ `metadata_problems` trong `check_result_steps` ⇒ 17 failed; bỏ `results` khỏi `CARD_RUN_RESULT` ⇒ 5 failed; `_metadata` trả `{}` ⇒ 1 failed.
4. `wc -l`: `chat_card_schema.py` 490, `pack_checks.py` 443 (≤ 500). `ruff check` 8 file py: All checks passed. `bash scripts/lint-guardrails.sh --staged` (index tạm): ALL CLEAN. `bash scripts/secret-scan.sh <file đổi + generated>`: BLOCK=0 WARN=0 INFO=0 CLEAN. `scripts/pack_lint.py` pack W2: 0 finding.
5. `git status --short`: chỉ file trong danh sách (+ 3 file docs chưa track của orchestrator).

## Hoãn / cho orchestrator
- **Pre-commit [G] không bắt module mới:** `.githooks/pre-commit` dòng `STAGED_CONTRACTS=` liệt kê chủ `chat_card_schema.py`; sửa riêng `chat_card_run_result.py` sẽ không chạy `make contracts-check`. Cần thêm `services/runtime/ai/chat_card_run_result\.py` vào dòng đó (file ngoài danh sách stage 1 — chưa sửa). Test `test_contracts_owned_dumps::test_the_pre_commit_gate_fires_on_every_owner` chỉ kiểm chủ trong `OWNED`.
- `results` TS là union tuple ≤ 8 (AD-12); nếu Cowork/Portal cần `RunResultTable[]` thì ép kiểu ở client, không sửa công cụ sinh.
- Stage 2 builder (`run_result_chat.py`) import hằng trần từ `chat_card_run_result`; trần ô 500 ký tự + 16 KiB do builder bảo đảm.
