# kb-doc-faq-lifecycle — Stage S4c-FE done (Portal on server truth · deep links · ADR-0097)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` R-2, R-4, R-12, R-15, R-19, R-20, R-21, D-5 (revised),
> D-15 · ADR-0097 · 2026-10-27 · no commit, spec not edited, shared git index untouched.
> Reads: stage-4c-BE, 4b-I1/I2/I3 handoffs. Scope: `services/ui-v2/**` only.

## Exit gate (run in `services/ui-v2`)
| Gate | Result |
|---|---|
| `npm run check:fe` (eslint `--max-warnings=0` · tokens · `tsc --noEmit` · `tsc -p tsconfig.e2e.json`) | **exit 0** (tokens: 0 violations) |
| `npx vitest run` (whole ui-v2) | **183 files · 1618 passed · 0 failed** |
| `npx vitest run src/components/kb src/lib src/test src/pages/KbAdmin.test.tsx` | 79 files · 755 passed |
| Baseline before this stage | 184 files · 1611 passed · **1 failed** (`kbE2eDomContract` tab count 11 vs 14) — now fixed |
| Playwright | **not run** (needs the cluster — S5). `check:e2e` typecheck green. |

Test delta: −1 file (`DocumentsTable.test.tsx`, 11 tests, component removed), −5 dept-member tests;
new/rewritten: `pages/KbAdmin.test.tsx` (4), `DocTree.test.tsx` (13, rewritten on server truth),
`DocumentsTab.test.tsx` (+5 deep link / "Quyền của tôi"), `DocLifecycleActions.test.tsx` (+6:
allowed_actions, readOcrText, OCR_TEXT_REDACTED), `FaqHistoryDialog.test.tsx` (+1 journal),
`LifecycleConfigTab.test.tsx` (member block → ADR-0097 absence + 403), `QualityTab.test.tsx` (facets),
`FaqTab.test.tsx` (review_state), `FaqAddDialog.test.tsx` (add_faq), `kbE2eDomContract` (+3),
`kbLifecycleApi.test.ts` (myPermissions replaces member CRUD).

## What changed, per item
1. **Server truth.**
   - Tree doc rows: counts = `faq_counts` (Mở/Chờ/Duyệt/Huỷ/Gỡ, total, `served` for "N FAQ phục vụ",
     `unresolved` shown as "chuỗi duyệt chưa xác định"); **no FAQ is read to count** — FAQ are fetched
     only for expanded documents (or, opt-in, when an FAQ-level filter is on). Per-doc fan-out + client
     Mở/Chờ derivation (`useFaqStateOf`, `lifecycleStateOf`, `countByState`, `quickCounts`) deleted.
   - Server filters (`DocTreeState.serverDocFilters` → `GET /kb/documents`): `lifecycle_status`
     (Trạng thái văn bản), `serving` (select or chip Đang tra cứu), `department` (new "Phòng ban"
     select, owner slugs), `needs_my_review` (chip Cần tôi duyệt; count = `total` of a `limit=1` call),
     `empty_faq_warning` (new chip Thiếu FAQ). Changing any resets to page 1.
   - Still client-side, said on screen: "Ẩn trạng thái cuối" (server can't express "≠ terminal OR null"),
     "AI không sinh FAQ", and FAQ-level filters (state via `review_state`, origin, cancel code, dup, override).
   - FAQ rows: `FaqStateBadge` = `review_state` (null ⇒ raw status label); code = `display_code`
     (`faqCodeOf`, null ⇒ "FAQ chưa có mã"; `faqDisplayCode`/`#id` display removed; aria-labels keep
     `FAQ #<id>` for the e2e lanes). `FaqRowActions` reads `review_state` itself (no `state` prop).
   - "Thêm FAQ" (row + `FaqAddDialog` eligible list) = `allowed_actions ∋ add_faq`.
   - History dialog: versions + **approval journal** from `kbLifecycleApi.faqHistory` (truncation noted);
     facts still from `GET /kb/faq/{id}`; cancelled-compare uses history revisions.
2. **Mounting.** `<DocumentLifecycleActions doc compact />` on every tree row; full form (buttons +
   cutover banner + duplicate warnings) in `DocumentDetailPanel` for lifecycle docs (legacy docs keep
   Ngừng hiệu lực/Gỡ). `DocumentLifecycleActions`, `OcrReviewActions`, `DocReplacementActions` now render
   **only** the verbs in `allowed_actions` (`dates/reupload/remove/ocr_approve/ocr_reject/ocr_edit/
   replacement_confirm/replacement_reject`); compact + no verb ⇒ renders nothing.
   **`DocumentsTable.tsx` + its test deleted** (no caller); `OcrReviewActions` legacy "Bỏ" branch
   removed (`lifecycle` prop now required, sole caller = `DocumentLifecycleActions`).
3. **OCR edit.** Offered only with `ocr_edit`; pre-fills from `readOcrText` (fresh read each open,
   audited server-side) and saves with **that read's `row_version`**; `redaction_placeholders > 0` ⇒
   warning "còn N ô che «…»"; 422 `OCR_TEXT_REDACTED` ⇒ explicit guidance, dialog stays open.
4. **Deep links.** `KbAdmin` tab = `?tab=<id>` via `useSearchParams` (unknown/missing ⇒ documents;
   switching tab writes `?tab=<id>` and drops the old tab's params). `DocumentsTab` opens the detail
   panel from `?doc=<id>` (Chi tiết writes it; "Về danh sách" removes it and scrolls/highlights that row).
   **Format: `/kb-admin?tab=documents&doc=<id>`** (`kbDocumentSearch`; `QualityDocumentList.documentHref`
   now builds from it; e2e helper `kbAdminDocumentPath`). End-to-end tested Cảnh báo → Văn bản and
   Chỉ số AI → Văn bản in `pages/KbAdmin.test.tsx`.
5. **Quality facets.** Model / prompt / loại nguồn / phòng ban options = `qualityFacets()` (selects,
   no free text); facet error ⇒ inline note, "Tất cả" still works.
6. **ADR-0097.** Removed "Thành viên phòng ban" (`DeptMemberSection.tsx`), member CRUD client fns
   (`listDepartmentMembers/upsertDepartmentMember/patchDepartmentMember`), types `KbDepartmentMember*`,
   `KbDepartmentRole`, `DEPARTMENT_ROLE_LABELS`. Added `kbLifecycleApi.myPermissions()` →
   `KbMyPermissions` (matches `contracts/openapi` schema `KbMyPermissions`/`KbDepartmentLevel`), labels
   `KB_LEVEL_LABELS` ("Nhân viên soạn (Cấp 1)" / "Trưởng bộ phận (Cấp 2)"), and read-only
   **`MyPermissionsCard` at the top of the Văn bản tab** (where reviewers land first; no new nav/tab):
   source, level per department, `admin_read_only` badge, server `notice`; nothing editable.
7. **E2E helpers.** `kbDom.ts`: `KB_ADMIN_TAB_ID` = 14 tabs, `FAQ_NON_BUTTON_ACTIONS`
   (`override_gate`, `request_changes`, `delete`), `kbAdminDocumentPath`, `KB_MY_PERMISSIONS_TESTID` —
   all pinned in `kbE2eDomContract.test.tsx`. `kb-admin-wave-4.spec.ts`: DOM buttons compared to
   `allowed_actions` minus non-button verbs; delete button asserted never present.
   `kb-uat.spec.ts` UAT-10.13: drop step now "Từ chối duyệt OCR" + confirm dialog (old "Bỏ" is gone).

## Final tab list (`KbAdmin.tsx` `TABS`, id → label)
documents Văn bản · faq FAQ · warnings Cảnh báo · quality Chỉ số AI · lifecycle-config Cấu hình vòng
đời · feedback Đánh giá · dictionary Từ điển · categories Danh mục · approval-stages Chuỗi duyệt ·
quarantine Bảng bị giữ · sources Nguồn đồng bộ · gate Nhật ký cổng · scopes Phạm vi · unanswered Câu
chưa trả lời được (14).

## Files (all `services/ui-v2/`)
Changed: `pages/KbAdmin.tsx`; `components/kb/{DocumentsTab, DocTree, DocTreeDocRow, DocTreeFilters,
DocTreeFaqBits, DocTreeState.ts, DocLifecycleActions, DocLifecycleOcrDialogs, OcrReviewActions,
DocReplacementActions, DocumentDetailPanel, FaqTab, FaqRowActions, FaqHistoryDialog, FaqCompareView,
FaqAddDialog, LifecycleConfigTab, QualityFilters, QualityDocumentList}`; `lib/{kbLifecycleApi,
kbLifecycleTypes, kbFaqLabels, kbQualityLabels}.ts`; `e2e/helpers/kbDom.ts`,
`e2e/kb-admin-wave-4.spec.ts`, `e2e/kb-uat.spec.ts`; tests listed above.
New: `components/kb/MyPermissionsCard.tsx`, `pages/KbAdmin.test.tsx`.
Deleted: `components/kb/DocumentsTable.tsx`, `DocumentsTable.test.tsx`, `DeptMemberSection.tsx`.
All `.tsx` ≤ 300 LOC (largest changed: DocumentsTab 195); no new deps; no raw fetch.

## Autonomous decisions
1. Department filter options = owner slugs of categories (`useDepartmentOptions`, same as config tabs).
2. "Ẩn trạng thái cuối" kept client-side (legacy `lifecycle_status=null` docs would vanish if sent as a
   state list).
3. FAQ-level filters auto-open only documents whose `faq_counts` make a match possible (state filter
   uses the count directly) — the only remaining FAQ fan-out, and only when the user asks for it.
4. "Thêm lẻ N" on a doc row shown only once its FAQ are loaded (no server count for origin).

## Gaps / proposals (not done)
- P3 ui: `lib/kbFaqApi.deleteFaq` has no caller (R-2) — remove with the BE route.
- P3 api: an `origin_kind` breakdown in `faq_counts` would let "Thêm lẻ" show without loading FAQ.
- P3 api: `lifecycle_status` filter cannot include "pre-lifecycle (null)" — a `terminal=false` flag
  would move "Ẩn trạng thái cuối" server-side.

## User guide text — ALL new KB screens (for S5 → `docs/guide/user-guide.html` + `agentops-user-guide.html`)

**VN.**
*Quyền của tôi.* Đầu tab **Văn bản** có thẻ **Quyền của tôi** (chỉ xem): anh chị là **Nhân viên soạn
(Cấp 1)** hay **Trưởng bộ phận (Cấp 2)** của phòng ban nào, quyền lấy từ đâu, và câu hướng dẫn của hệ
thống. Quyền do hệ thống định danh (SSO/IAM → Keycloak) cấp — AgentOS không sửa được; muốn đổi, nhờ
quản trị định danh rồi đăng nhập lại. Quản trị nền tảng không là thành viên phòng ban chỉ xem và cấu
hình, không duyệt/sửa/huỷ thay.
*Cây Văn bản → FAQ.* Tab **Văn bản** hiển thị cây *Văn bản → FAQ*. Mỗi dòng văn bản cho biết mã VB,
trạng thái vòng đời (Chờ duyệt OCR, Chờ hiệu lực, Hiệu lực, Đã gỡ, Hết hiệu lực, Bị thay thế…), có đang
tra cứu không và bao nhiêu FAQ đang phục vụ (đỏ khi 0), ngày hiệu lực và số FAQ theo trạng thái. Lọc
theo trạng thái văn bản, đang tra cứu, phòng ban, trạng thái FAQ, nguồn sinh, mã lý do huỷ, và các
chip nhanh **Cần tôi duyệt** (số văn bản đang chờ chính anh chị), **Đang tra cứu**, **Thiếu FAQ**, Nghi
trùng, Đã vượt cổng, AI không sinh FAQ. Bấm mũi tên để mở danh sách FAQ: mỗi FAQ có mã `VB-…-Fnnn`,
trạng thái (Mở, Chờ duyệt, Đã duyệt, Huỷ, Đã gỡ), nguồn sinh, cờ nghi trùng / đã vượt cổng, và chỉ
những nút anh chị được phép: **Duyệt** (Nhân viên soạn → Chờ duyệt; Trưởng bộ phận → Đã duyệt, "Duyệt
thẳng" khi FAQ đang Mở), **Sửa** (lưu thành phiên bản mới), **Huỷ** (chọn mã lý do; KHAC phải ghi chú)
và **Gỡ** (FAQ Đã duyệt, bắt buộc lý do). Nếu cổng bám văn bản chặn, màn hiện chỗ lệch; Trưởng bộ phận
có thể "Vượt cổng" kèm lý do. Nếu người khác vừa xử lý cùng FAQ, màn báo "Đã được … xử lý lúc …" và
tải lại. Bấm vào câu hỏi để xem chi tiết, **nhật ký duyệt** (ai, vai, bước, quyết định, lý do, lúc),
các phiên bản và (với FAQ Huỷ) so sánh bản gốc với bản bị huỷ. Nút **Thêm FAQ** chỉ cho chọn văn bản
anh chị được thêm (Chờ hiệu lực / Hiệu lực đã xử lý xong, thuộc phòng ban của mình); nghi trùng chỉ
cảnh báo, không chặn.
*Vòng đời văn bản.* Ngay trên dòng văn bản (và đầy đủ hơn ở màn **Chi tiết**) chỉ hiện các nút anh chị
được phép: **Sửa ngày** (ngày hết hiệu lực phải sau hôm nay và sau ngày hiệu lực; dời ngày hiệu lực
sang tương lai thì văn bản rời tra cứu), **Tải lại tệp** (xem trước "Sẽ gỡ N FAQ, trong đó M FAQ thêm
thủ công" rồi mới chọn tệp), **Gỡ văn bản** (bắt buộc lý do; FAQ đang phục vụ bị rút). Văn bản scan
chờ duyệt OCR có **Duyệt**, **Sửa chữ OCR** (mở chữ OCR gốc; nếu chữ còn ô che «…» màn cảnh báo và
không cho lưu tới khi thay bằng chữ thật), **Từ chối OCR** (trạng thái cuối, hỏi lại). Ngày hết hiệu
lực đã qua thì không duyệt OCR được — sửa ngày trước. Khi tải lên có thể chọn **Văn bản thay thế** (chỉ
văn bản Chờ hiệu lực/Hiệu lực); Cấp 2 **Xác nhận thay thế** (cutover ngay, hoãn, hoặc thành văn bản độc
lập) hoặc **Từ chối thay thế** (bắt buộc lý do). Màn chi tiết còn báo cutover đang hoãn và văn bản nghi
trùng (chỉ gợi ý).
*Cảnh báo.* Tab **Cảnh báo** liệt kê văn bản 0 FAQ khi đang tra cứu, thiếu FAQ, cutover hoãn quá hạn,
OCR quá hạn duyệt, sắp hết hiệu lực — lọc theo phòng ban, bấm **Mở văn bản** để mở thẳng văn bản đó
trong tab Văn bản (đường dẫn `/kb-admin?tab=documents&doc=<id>` dán/chia sẻ được).
*Chỉ số AI.* Tab **Chỉ số AI** cho biết AI sinh FAQ tốt đến đâu: tỷ lệ huỷ (M1–M4), tỷ lệ duyệt nguyên
bản và tỷ lệ phải sửa (M5–M6), lý do huỷ (M7), văn bản AI xử lý kém (M8, bấm để mở văn bản) và tỷ lệ
FAQ phải thêm tay (M9). Mỗi ô ghi rõ tử số/mẫu số và ý nghĩa; "—" nghĩa là chưa có FAQ đủ điều kiện.
Lọc theo thời gian, model, prompt, loại nguồn và phòng ban (chọn từ các giá trị đã có thật) rồi bấm
"Xem chỉ số". Khung "Ngưỡng cảnh báo" tách "Vượt ngưỡng", "Chưa cấu hình ngưỡng" và "Không áp dụng".
*Cấu hình vòng đời* (quản trị): mã lý do huỷ (mã dùng chung bấm "Tạo bản riêng"), ngưỡng cảnh báo, và
SLA OCR / ngày nhắc hết hiệu lực / giờ chạy job. Không còn mục gán thành viên phòng ban (quyền do hệ
thống định danh cấp).
*Đường dẫn tab.* Mỗi tab có đường dẫn riêng `/kb-admin?tab=<tab>` — chia sẻ / đánh dấu được.

**EN.**
*My permissions.* The top of the **Documents** tab shows a read-only **My permissions** card: whether
you are a **Level 1 author** or **Level 2 lead** in each department, where that came from, and the
system's notice. Rights come from the identity system (SSO/IAM → Keycloak); AgentOS cannot change them —
ask the identity admin, then sign in again. A platform admin who is not a department member can view
and configure but never approves, edits, cancels or removes on someone's behalf.
*Document → FAQ tree.* The **Documents** tab shows a *Document → FAQ* tree. Each document row shows its
VB code, lifecycle state, whether it is serving and how many FAQs are served (red at 0), effective dates
and FAQ counts per state. Filter by document state, serving, department, FAQ state, origin, cancel code
and the quick chips **Needs my approval** (documents waiting for you), **Serving**, **Missing FAQ**,
possible duplicate, gate overridden, AI produced no FAQ. Expand a row to see its FAQs: code
`VB-…-Fnnn`, state (Open, Pending, Approved, Cancelled, Removed), origin, duplicate / gate-override
flags, and only the buttons you are allowed to use: **Approve** (Level 1 → Pending; Level 2 → Approved,
"Approve directly" from Open), **Edit** (saves a new version), **Cancel** (reason code required; KHAC
needs a note) and **Remove** (Approved FAQs, reason required). When the source-grounding gate blocks,
the screen shows the mismatch; a Level-2 lead may "Override" with a reason. If someone else just acted
on the FAQ, the screen says who and when and reloads. Click a question for details, the **approval
log** (who, role, step, decision, reason, when), versions and, for cancelled FAQs, a side-by-side
original-vs-cancelled comparison. **Add FAQ** only offers documents you may add to (Pending-effective /
Effective, fully processed, in your department); possible duplicates warn but never block.
*Document lifecycle.* Each document row (and, in full, the **Details** screen) shows only the actions
you are allowed: **Edit dates** (expiry must be after today and after the effective date; moving the
effective date into the future takes the document out of answering), **Re-upload file** (preview "N FAQ
will be removed, M of them manual" before choosing the file) and **Remove** (reason required; serving
FAQ are withdrawn). A scanned document awaiting OCR review has **Approve**, **Edit OCR text** (opens the
original OCR text; if it still contains masked «…» placeholders the screen warns and saving is refused
until they are replaced with the real text) and **Reject OCR** (final, asks to confirm). Once the expiry
date has passed OCR cannot be approved — edit the dates first. On upload you may pick a **Replaced
document** (only Pending/Effective ones); a Level-2 lead then **Confirms** (cut over now, deferred, or
independent) or **Rejects** it (reason required). Details also show a deferred cutover and suspected
duplicates (advice only).
*Warnings.* The **Warnings** tab lists serving documents with 0 FAQ, documents missing FAQ, overdue
deferred cutovers, OCR reviews past SLA and documents expiring soon — filter by department and use
**Open document** to jump straight to it in the Documents tab (the link `/kb-admin?tab=documents&doc=<id>`
can be shared).
*AI quality.* The **AI quality** tab shows how well AI-generated FAQs perform: cancel rates (M1–M4),
approved-as-is and edited rates (M5–M6), cancel reasons (M7), documents the AI handles poorly (M8, click
to open) and the share of manually added FAQs (M9). Each tile shows numerator/denominator and its
meaning; "—" means no eligible FAQ yet. Filter by period, model, prompt, source type and department
(picked from values that actually occur), then press "Xem chỉ số". The thresholds panel separates
"breach", "not configured" and "not applicable".
*Lifecycle settings* (admins): cancel reason codes (shared defaults: "Tạo bản riêng"), alert thresholds,
and OCR SLA / expiry notice days / daily job schedule. Department membership is no longer managed here
(it comes from the identity system).
*Tab links.* Every tab has its own address `/kb-admin?tab=<tab>` — shareable and bookmarkable.
