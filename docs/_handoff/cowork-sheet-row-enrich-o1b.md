# cowork-sheet-row-enrich O1b (TikTok) — Execution Prompt
> Plan: `docs/specs/cowork-sheet-row-enrich.html` Rev 6 (B duyệt 2026-10-25) · Stages: 3 · Deliverables: R-14, R-15, R-16 (T-20…T-24)

## TASK
Đọc trang TikTok theo từng dòng Excel (lượt xem · thích · comment · share · tiêu đề) bằng hồ sơ đọc dữ liệu, cộng 2 năng lực chung của bộ đọc: **trường chữ** và **số do nguồn làm tròn**.

## WORKING DIR
một worktree riêng (`../wt-tiktok`), nhánh `feat/datnm11/page-reader-tiktok` (tách từ `ci` 5e6a6c2e, đã có O1 !41 + !42).

## CONTEXT
- Bộ đọc O1: `services/runtime/page_readers/` (engine.py = luật đọc, `__init__.py` = nạp/kiểm hồ sơ, frame.py = khung 1 dòng H4). Hồ sơ mẫu: `profiles/facebook-public-post.json`.
- Spike 2026-10-25: engine nguyên trạng đọc đúng 3 video TikTok từ khối `__UNIVERSAL_DATA_FOR_REHYDRATION__` → `…itemStruct` (`id`, `statsV2.*` chuỗi số, `desc`). Video lớn: `diggCount=17000` nhưng màn hình "17K" ⇒ phải gắn xấp xỉ.
- Test PG: `source tmp/test-env.sh` (docker `agentos-test-pg`, 127.0.0.1:5435), luôn `-n 0`, chỉ test của module đổi: `.venv/bin/python -m pytest services/tests/<file> -n 0 -q` (venv ở `../agentos/.venv`).
- Cowork vitest: Node 24 (`~/.nvm/versions/node/v24.15.0/bin`), `cd apps/cowork && npx vitest run <files>`.

## QUYẾT ĐỊNH B (Rev 6)
- OQ-16: tiêu đề = toàn văn caption, tối đa 500 ký tự, cắt có `…`.
- OQ-17: chỉ 5 trường (xem, thích, comment, share, tiêu đề).
- OQ-18: số bị nguồn làm tròn ⇒ ghi `~17K` + ghi chú như FB (R-8).

## HỢP ĐỒNG CHUNG H11 (mọi agent tuân theo — đổi gì phải báo orchestrator)
1. **Hồ sơ — field:** `{"name","label","aliases","kind"?}`; `kind ∈ {"number","text"}`, mặc định `"number"`. Kind khác ⇒ `ValueError` khi nạp.
2. **Hồ sơ — giá trị trong anchor:**
   - field số: như cũ (`path`|`paths`, `number`) + tuỳ chọn `"rounded_from": int ≥ 1`.
   - field chữ: `path`|`paths` + tuỳ chọn `"max_chars": int 1..2000` (mặc định 500); KHÔNG có `number`/`rounded_from`. Field số KHÔNG có `max_chars`. Sai ⇒ `ValueError` khi nạp.
3. **`FieldRead.value: int | str | None`.**
   - Chữ: chuỗi ⇒ Unicode NFC, mọi chuỗi khoảng trắng (kể cả xuống dòng) gộp thành 1 dấu cách, strip. Rỗng sau chuẩn hoá ⇒ `None`, reason `missing`. Không phải `str` (số, bool, dict, list) ⇒ `None`, reason `unparsed`. Dài hơn `max_chars` ⇒ cắt còn `max_chars-1` ký tự + `…`. `approx` của chữ luôn `False`.
   - Số có `rounded_from`: đọc được `v` và `v ≥ rounded_from` ⇒ `approx=True` (giá trị giữ nguyên).
4. **Khung H4:** cột field chữ kiểu `object` (str hoặc `None`); `<f>__approx` = False; `<f>__reason` như cũ; trạng thái `partial` khi field chữ `None`, như field số.
5. **Kế hoạch ghi (`page_read_plan_sheet.plan_ir` → `template.set[]`):** item của field chữ thêm `"kind": "text"`; item field số KHÔNG đổi (không thêm khoá ⇒ kế hoạch FB giữ nguyên byte).
6. **Ghi ô (`template_update`):** item `kind: "text"` ⇒ ghi chuỗi; chặn công thức (ký tự đầu thuộc `= + - @ \t \r` ⇒ thêm `'` phía trước); KHÔNG kiểm giảm bất thường; bỏ qua approx; ô đang có định dạng xấp xỉ ⇒ trả về `General`; `None` ⇒ giữ ô cũ + lý do (như số). `diff[].new` = chuỗi đã ghi.
7. **Thẻ `run_result.diff[]`:** `new: number | string | null` (schema `contracts/schemas/chat-card.schema.json` + `make contracts-gen`). Cowork chấp nhận `new` chuỗi, hiện nguyên văn (không `~`), chuỗi dài cắt hiển thị bằng CSS + `title` đầy đủ.

## CONSTRAINTS
rules §0 (sửa ở tầng chung, không `if tiktok`), §3.2 (engine không biết tên trang), §6 (size budget, không `os.getenv`), §13 (đọc module + nơi gọi + test cũ trước khi viết; không thêm gì ngoài H11). **Không commit, không deploy** trong stage. Mỗi luật mới có test đỏ khi gỡ bản sửa. Hồ sơ FB phải cho kết quả y hệt trước (test hiện có của FB xanh, không sửa assertion).

## STAGES (DAG)
### Stage 1 (song song)
| Agent | Deliverables | FILES TO WRITE | Khuôn |
|---|---|---|---|
| A reader | H11 §1–4 (T-21) | `services/runtime/page_readers/engine.py`, `page_readers/__init__.py`, `page_readers/frame.py`, `services/tests/test_page_readers.py`, `services/tests/test_page_readers_frame.py` | luật số + `unverifiable` hiện có |
| B writer | H11 §5–6 (T-22) | `services/runtime/report_delivery/template_update.py`, `services/runtime/ai/page_read_plan_sheet.py`, `services/tests/test_template_update.py`, `services/tests/test_page_read_plan.py` | nhánh số hiện có của `_apply`/notes |
| C contract+Cowork | H11 §7 | `contracts/schemas/chat-card.schema.json`, `contracts/generated/**` (chỉ qua `make contracts-gen`), `apps/cowork/src/cards.ts`, `apps/cowork/src/ui/RunResultView.tsx`, `apps/cowork/src/cards.test.ts`, `apps/cowork/src/ui/rowEnrichCards.test.tsx`; kiểm (đọc, sửa nếu cần) `services/runtime/run_summary.py` + `services/tests/test_run_summary_row_enrich.py` | `isDiffRow`, `cell()` |
- Exit gate: pytest các file trên xanh; vitest các file trên xanh; `make contracts-check` pass; `git diff --name-only` ⊆ danh sách file của agent.
- Handoff: `docs/_handoff/cowork-sheet-row-enrich-o1b-stage-1-done.md`.

### Stage 2 — T-23 hồ sơ `tiktok-video.json` + fixture tổng hợp + test; lane E2E thêm ca TikTok
### Stage 3 — T-20 đo thật (cần mạng KHÔNG VPN — VPN công ty chặn tiktok.com) · deploy api/worker · E2E · app Cowork thật (B) · senior review · tracker/user guide · scan · commit sau khi B test
