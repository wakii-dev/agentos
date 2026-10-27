# kb-doc-faq-lifecycle — Stage S4b / agent I3 done (T-9 part: "Chỉ số AI" + "Cấu hình vòng đời" tabs)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (R-19, R-20, D-5, D-7, D-11, D-15) · 2026-10-27 · no commit,
> spec not edited. Reads: stage-4a (client), stage-3-G (metrics), stage-3-H (config API).

## Files (all in `services/ui-v2/src`, all ≤ 300 LOC)
| File | LOC | Role |
|---|---|---|
| `lib/kbQualityLabels.ts` (NEW) | 141 | M1–M9/M3a name · formula · "Ý nghĩa" (§11.2), `formatRatio` (null ⇒ "—", never "0 %"), breach-kind / period / source / role / setting labels + setting bounds |
| `components/kb/QualityTab.tsx` (stub filled) | 112 | container: filters (applied on submit), metrics, M7 reason labels (from `listCancelReasons`, fallback code), week breaches ⇒ red tiles, 403 `FORBIDDEN_DEPARTMENT` ⇒ scope sentence |
| `QualityFilters.tsx` | 110 | date from/to (inclusive ⇒ `until` = next 00:00 UTC), model, prompt, TEXT/OCR, phòng ban; "Xem chỉ số" button |
| `QualityMetricTiles.tsx` | 103 | summary (decided/published/cancelled, gate-overridden AI/all **apart**), tiles M1–M6, M9 (num/den + meaning + formula), M3a original/edited, KHAC manual-review note, exclusions line |
| `QualityReasonBars.tsx` | 59 | M7 CSS bars (semantic tokens, no chart lib), `counts_for_ai=false` marked "không tính vào AI" |
| `QualityDocumentList.tsx` | 95 | M8 + M9 per document, paged 20, `Link` to `/kb-admin?tab=documents&doc=<id>` |
| `QualityBreachList.tsx` | 106 | week/document toggle (`aria-pressed`), breach first, then not_configured, not_supported — three styles |
| `components/kb/LifecycleConfigTab.tsx` (stub filled) | 23 | stacks the 4 sections |
| `LifecycleConfigShared.tsx` | 100 | `ConfigSection`, `SelectInput`, `SavedNote` (role=status, auto-hide 4 s = "toast"), `configErrorMessage`, `RefusedNote`, `useDepartmentOptions` (owner slugs of `/kb/categories`, same query key as Categories tab) |
| `DeptMemberSection.tsx` | 163 | add / change level (re-post) / archive / re-activate; own row + `shared` row read-only; self-grant blocked in FE + server `SELF_GRANT_FORBIDDEN` message |
| `CancelReasonForm.tsx` · `CancelReasonSection.tsx` | 108 · 142 | new code (regex = server `^[A-Z][A-Z0-9_]{0,63}$`), "Tạo bản riêng" of a shared code (POST same code, code read-only), edit own (PATCH without `code`), archive/re-activate; `always_active` (KHAC): no archive button, note box locked on |
| `ThresholdForm.tsx` · `ThresholdSection.tsx` | 114 · 135 | metric (server pattern list) · period · max % (0–100 ⇒ 0..1) · min_count · department; shared ⇒ "Tạo bản riêng"; own ⇒ edit ratio/min_count + archive; invalidates breaches |
| `LifecycleSettingSection.tsx` | 133 | key select, per-key validation (SLA 1–30, notice 0–90, 5-field cron, IANA zone), department disabled for `tenant_wide_keys`, table of current rows (scope + updated_by) |
| `QualityTab.test.tsx` · `QualityFilters.test.tsx` · `LifecycleConfigTab.test.tsx` (NEW) | 163 · 35 · 228 | 26 tests |

## UX choices vs prototype (`tmp/kb-faq-workflow/mockup-kb-doc-faq.html`)
- **No 12-week trend chart with threshold line** — no time-series API (metrics are one window). Tiles turn red when the latest week breaches.
- M7 drill-down to "FAQ Huỷ theo mã" not built (needs a FAQ list filter by `cancel_reason_code` — I1's tree; not in API filter list).
- Filters apply on "Xem chỉ số" (no request per keystroke). Model/prompt are free-text inputs.
- No toast system exists in ui-v2 ⇒ inline `role="status"` note per section (same pattern as DocumentMetaForm/DictionaryImportDialog). No modal ⇒ no focus trap needed; forms are inline.
- Read-only: a section whose list GET is refused shows "không có quyền xem …" and hides its form; write refusals show the server `message_vi` at the row/form.

## Missing API / follow-ups (orchestrator)
1. **`KbAdmin.tsx` reads no URL params** (tab is `useState`). M8/breach links use `/kb-admin?tab=documents&doc=<id>`; KbAdmin must read `tab` (+ DocumentsTab `doc`) — or I2 defines another param; adapt `documentHref()` in `QualityDocumentList.tsx` (one function).
2. No endpoint listing distinct `ai_model_version` / `prompt_version` values (filter dropdowns) — free text until one exists.
3. No time-series endpoint (12-week chart) and no M7/M9 drill-down list.
4. No department registry for KB: options = owner slugs of categories (free-text with datalist in config forms).

## Tests / gates (run)
- `npx vitest run src/components/kb/Quality* src/components/kb/Lifecycle*` → **3 files / 26 passed**.
- `npx vitest run src/components/kb src/lib` → 63 files passed, **4 failed (FaqApprovalBar, FaqEditDialog, FaqTab, UnansweredTab)** — all in I1's in-flight files (`FaqRequestChangesDialog.tsx` deleted, `FaqRowActions` props changed), none import my files.
- `npm run check:fe`: lint (`--max-warnings=0`, whole src) **pass**, tokens **OK (0 violations)**, `tsc` **fails only on `FaqTab.tsx` + `src/test/kbE2eDomContract.test.tsx`** (same I1 change); my files type-check clean.

## User guide paragraph
**VN — Chỉ số AI.** Tab "Chỉ số AI" cho biết AI sinh FAQ tốt đến đâu: tỷ lệ huỷ (M1–M4), tỷ lệ duyệt nguyên bản và tỷ lệ phải sửa (M5–M6), lý do huỷ (M7), văn bản AI xử lý kém (M8) và tỷ lệ FAQ phải thêm tay (M9). Mỗi ô ghi rõ tử số/mẫu số và ý nghĩa; "—" nghĩa là chưa có FAQ đủ điều kiện. Lọc theo thời gian, model, prompt, loại nguồn và phòng ban rồi bấm "Xem chỉ số". Khung "Ngưỡng cảnh báo" tách "Vượt ngưỡng", "Chưa cấu hình ngưỡng" và "Không áp dụng". **Cấu hình vòng đời** (quản trị): gán thành viên Cấp 1/Cấp 2 cho phòng ban (không tự cấp cho mình), quản lý mã lý do huỷ (mã dùng chung bấm "Tạo bản riêng"), ngưỡng cảnh báo và SLA OCR / ngày nhắc hết hiệu lực / giờ chạy job.

**EN — AI quality.** The "Chỉ số AI" tab shows how well AI-generated FAQs perform: cancel rates (M1–M4), approved-as-is and edited rates (M5–M6), cancel reasons (M7), documents the AI handles poorly (M8) and the share of manually added FAQs (M9). Each tile shows numerator/denominator and its meaning; "—" means no eligible FAQ yet. Filter by period, model, prompt, source type and department, then press "Xem chỉ số". The thresholds panel separates "breach", "not configured" and "not applicable". **Lifecycle settings** (admins): assign level-1/level-2 members per department (never yourself), manage cancel reason codes (shared defaults: "Tạo bản riêng"), alert thresholds, and OCR SLA / expiry notice days / daily job schedule.
