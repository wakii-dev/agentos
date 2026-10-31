# ui-i18n-en — Stage 3: independent EN review (T-11, OQ-1)

> Spec `docs/specs/ui-i18n-en.html` · issue #1485 · branch `feat/1485-ui-i18n-en` (HEAD fc8d2cbf) · 2026-10-31
> Reviewer: an independent agent that did not write the stage-2 translations. It split the work by area:
> it reviewed `shell` and `misc` itself, gave `kb`, `admin`, `teach` and `work` to one sub-agent each (one file per
> agent, so no file had two writers), then ran a cross-area consistency pass over the result.
> Not committed, not stashed, not pushed.

## Result

- All **5,529** entries were read against `vi.json`; none was sampled. **452** entries changed (8.2 %). Ids, placeholders, ICU and rich-text tags were not changed.
- Files: `services/ui-v2/src/i18n/en/{shell,kb,admin,teach,work,misc}.json` and `scripts/fe-i18n-rules.json` (2 rule fixes, below).
  `vi.json` and `src/**` are untouched.

### Exit gate (run from `services/ui-v2`)

| Command | Result |
|---|---|
| `node ../../scripts/check-fe-i18n.mjs` | `mode=tree files=500 ids=5529 en=5529 literals=0 … failures=0` → `[fe-i18n] OK` |
| `node ../../scripts/check-fe-i18n.mjs --selftest` | 14/14 passed |
| `npm run check:fe` | exit 0 |
| `npx vitest run` | **210 files / 1961 tests passed**, the same as before the review. The tests run in vi; the only EN assertion is `nav.overview` = "Overview", which was not changed. |

## Changes per area and category

Each id is counted once, under the category of its first fix.

| Area | Entries | Changed | Meaning | Glossary | Naturalness | Consistency |
|---|---|---|---|---|---|---|
| shell | 169 | 16 | 0 | 11 | 5 | 0 |
| kb | 1997 | 76 | 8 | 7 | 23 | 38 |
| admin | 1035 | 89 | 5 | 11 | 21 | 52 |
| teach | 1055 | 136 | 17 | 25 | 37 | 57 |
| work | 959 | 117 | 5 | 20 | 43 | 49 |
| misc | 314 | 18 | 1 | 1 | 4 | 12 |
| **total** | **5,529** | **452** | **36** | **75** | **133** | **208** |

- **Consistency** (largest group): error style unified to "Could not …" (about 120 "Couldn't …" plus "Failed to …"); "— please try again." became "— try again."; "Contact your platform administrator."; the same vi string now has the same EN across areas (a script grouped all identical vi strings and checked each group); en-GB spelling (Customised, Authorisation); straight apostrophes.
- **Glossary**: login / log in / log out → sign in / sign out, and "login session" → "sign-in session" (nav, overview, settings, teach markers); tenant scope written as "chain", "organisation" or "unit" → legal entity; "standing approval" → auto-approval; "approval chain" → review chain; "sign-in name" → username; "computer" / "device" → machine; "Document library admin" → Knowledge base admin.
- **Naturalness**: calques such as "ask back", "do the trial again", "Confirm turn off", "Wait for approval" (as a status), "own copy" and "Preset schedule".

## Rule fixes in `scripts/fe-i18n-rules.json`

1. **`banned_en` "Run (noun)"**: the bare `\bruns\b` alternative also matched the verb ("the workflow runs", "it runs for real"). It forced stilted workarounds ("is executed", "when the workflow continues"), and one of them changed the meaning. The pattern now matches the noun only, by the determiner or number in front of it (`the run`, `each run`, `3 runs`), a bare `Run(s)` label, and `run(s) history|list|log|page|id`. The verb is allowed, as the glossary says ("Run a workflow"). The selftest still passes.
2. **`glossary.allow`** gains `teach.param-set-model.no-rows`. There, "mỗi dòng là một lượt chạy" refers to one pass of the repeating step inside a shift, not to a shift. EN reads "each row is one pass of the repeating step"; the reason is recorded in the rule.

## Term-consistency table (vi → final EN)

282 vi terms in 132 rows. A script checked them across all areas: each term's sentences were searched for the canonical EN, and every miss was read and either fixed or confirmed to differ in context.

| vi | EN (final) |
|---|---|
| Nhân viên số | digital worker |
| Kỹ năng · Loại kỹ năng · Thư viện kỹ năng | skill · skill type · skill catalog |
| Phiên bản kỹ năng · Lượt gọi kỹ năng | skill version · skill invocation |
| Quy trình · Phiên bản quy trình | workflow · workflow version |
| Ca làm · Lượt chạy (của quy trình) | shift ("run" only as a verb) |
| lần chạy (bộ ca kiểm KB) · chạy lại hằng đêm | check · re-check nightly |
| Lượt chạy (một dòng của bước lặp) | pass of the repeating step (allow-listed) |
| Bước · Các bước xử lý · Bước lặp | step · processing steps · repeating step |
| Chạy thử (danh từ) · Chạy thử (nút / động từ) | trial · Test / test |
| Chạy thử lại · chạy thử lại quy trình | run the trial again · run the workflow trial again |
| Lập kế hoạch chạy thử (KB, không đổi dữ liệu) | dry run |
| Chạy kiểm tra | Check |
| Kiểm chứng (toàn bộ / trên dữ liệu thật) | validate / validation |
| Dạy việc · Bài dạy · Lượt dạy · bài thi | Teach · lesson · teaching session · exam |
| Bản ghi · Thao tác đã dạy · Ghi thao tác | recording · record actions |
| Thao tác · Loại thao tác | action · action type |
| Dạy lại thao tác | Re-teach the actions |
| Hết pha đăng nhập · mốc đăng nhập | End of sign-in · sign-in marker |
| Hỏi lúc chạy · Nhập khi chạy | Ask when the shift starts · Entered when the shift starts |
| Tham số · Giá trị · Kiểu | parameter · value · type |
| File mẫu · Dòng mẫu · Dữ liệu mẫu | sample file · sample rows · sample data |
| Kết quả mong đợi · Kỳ vọng · Ngưỡng sai số · Lệch | expected result · expectations · tolerance · mismatch / difference |
| Lịch chạy · Tự động / Thủ công | schedule · automatic / manual |
| Người phụ trách · phụ trách (quy trình) | owner · in charge of |
| Pháp nhân · Chuỗi (tenant) · tenant | legal entity |
| Toàn chuỗi · Toàn tập đoàn | whole legal entity · whole group |
| Riêng tenant (nguồn giá trị) | Legal entity override |
| Phòng ban · Bộ phận · Khối | department · unit · division |
| Trưởng bộ phận (vai KB) | Department lead |
| ~~Đơn vị~~ — retired in vi 2026-10-31 (`ui-i18n-en-copy-scope-terms.md`): tenant scope ⇒ Pháp nhân · Cả pháp nhân; measure unit ⇒ Đơn vị tính | legal entity · whole legal entity · unit of measure |
| Chức danh · Vai trò · Người dùng | job role · role · user |
| Sơ đồ tổ chức | org chart |
| Mức / Cấp uỷ quyền | delegation level |
| Phiếu duyệt · Xin duyệt | approval request |
| Người duyệt (quy trình) · Người duyệt (chuỗi FAQ KB) | approver · reviewer |
| Chờ duyệt (KB, đề xuất) · Chờ duyệt (phiếu duyệt) | Pending review · Pending approval |
| Chờ duyệt / Chờ đăng nhập (trạng thái ca làm) | Waiting for approval / Waiting for sign-in |
| Đã duyệt · Bị từ chối · Từ chối | Approved · Rejected · Reject |
| Tự duyệt · Tự duyệt các lần sau | auto-approval · Auto-approve from now on |
| Chuỗi duyệt · Chuỗi phê duyệt · Cấp 1 / Cấp 2 | review chain · Level 1 / Level 2 |
| Nhân viên soạn | Author |
| Sửa trước khi duyệt · Yêu cầu chỉnh sửa | Edit before approving · Request changes |
| Kho văn bản · Quản trị kho văn bản | knowledge base · Knowledge base admin(istration) |
| Văn bản · Văn bản gốc / nguồn · Mục văn bản nguồn | document · source document · source section |
| Thay cho văn bản (ô chọn văn bản cũ) · văn bản cũ (bị thay) · văn bản mới (thay thế) | Replaces document · document being replaced · new (replacement) document |
| Đội (nhân viên số được dựng) — retired 2026-10-31 ⇒ Nhân viên số | digital worker |
| Bị thay thế | Superseded |
| Hỏi đáp quy định · Câu hỏi đáp · FAQ | Policy Q&A · Q&A · FAQ |
| Câu hỏi · Câu trả lời · Đáp án | question · answer · answer |
| Hiệu lực · Ngày hiệu lực · Chờ hiệu lực | in effect · effective date · Pending effective date |
| Hết hiệu lực · Ngày hết hiệu lực | Expired / Expires on · expiry date |
| Đang tra cứu · Chưa tra cứu | In use for answers · Not in use |
| Cổng bám văn bản · Vượt cổng · Cổng chặn | grounding gate · override the gate / Gate overridden · Blocked by the gate |
| Cổng bằng chứng | evidence gate |
| Căn cứ | evidence (citation list: Sources) |
| Trích dẫn · Bằng chứng · Đoạn trích | citation · evidence · excerpt |
| Dữ kiện · Mâu thuẫn · Cờ giả | fact · conflict · false flag |
| Hỏi lại (Tím / định tuyến ý định) | ask for clarification / ask the user |
| Từ điển · Viết tắt · Bộ đồng nghĩa · Cách hỏi cùng ý | dictionary · abbreviation · synonym set · alternative phrasings |
| Ca kiểm (hồi quy) · Bộ ca kiểm | test case · regression test cases |
| Câu chưa trả lời được · Lỗ hổng nội dung | unanswered questions · content gaps |
| Danh mục (KB) · Danh mục (MCP) | category · catalog |
| Phạm vi (áp dụng) | (applicable) scope |
| Lĩnh vực (governance) · Lĩnh vực (marketplace) | domain · industry |
| Nghiệp vụ · Nhóm nghiệp vụ | business area · business group |
| Gỡ (FAQ/văn bản KB) · Gỡ (ca kiểm, năng lực) | retract · retire / remove |
| Rút · Rút lại | withdraw · Withdrawn |
| Thu hồi | revoke |
| Huỷ · Mã lý do huỷ | cancel · cancellation reason code |
| Xoá · Xoá ô tìm | delete · clear the search |
| Lưu · Lưu trữ · Khôi phục · Dùng lại | save · archive · restore · reactivate |
| Phát hành · Xuất bản · Phát hành lại | publish · republish |
| Kích hoạt · Ngưng · Bật lại · Tắt | activate · retire · turn back on · turn off |
| Hoàn tác (đối soát KB) · Hoàn tác về bản đã lưu | roll back · revert to saved version |
| Ghi đè | overwrite (values) / override (shared defaults) |
| Dùng chung · Tạo bản riêng | shared · Create your own copy |
| Mặc định nền tảng · Đã tuỳ chỉnh · Biến môi trường | Platform default · Customised · Environment variable |
| Cờ tính năng · Hành động thật · Nhạy cảm bảo mật | feature flags · live action · security-sensitive |
| Có sàn admin (RBAC) | Admin required |
| Nhật ký (trang) · Nhật ký (tab) | Audit log · Log |
| Ghi kiểm toán | audited / audit record |
| Đăng nhập · Đăng xuất | sign in · sign out |
| Phiên đăng nhập · Tên đăng nhập · Tài khoản (ô đăng nhập) | sign-in session · username · username |
| Đăng nhập một lần | single sign-on |
| Mật khẩu tạm | temporary password |
| Máy (chạy Cowork) · Bàn làm việc · Thiết bị (nav) | machine · workstation · Devices |
| Máy chủ · Nền tảng · Môi trường | server · platform · environment |
| Liên kết máy mới · Phát link liên kết | Link a new machine · issue a link |
| Cấp quyền thư mục · Chỉ đọc / Đọc và ghi | Grant folder access · Read only / Read and write |
| Kết nối · Kết nối của tôi · Ngắt kết nối · Gắn / Gỡ kết nối | connection · My connections · Disconnect · Attach / Remove connection |
| Mã truy cập · Thay mã | access token · Replace token |
| Hãng ngoài · Hồ sơ hãng ngoài | external vendor · external vendor profile |
| Cổng MCP · Máy chủ MCP · Làm mới danh mục | MCP gateway · MCP server · Refresh catalog |
| Văn bản ủy quyền | authorisation text |
| Phiên · Cổng (portal) · Trình duyệt | session · portal · browser |
| Quản trị nền tảng · Quản trị hệ thống | platform administrator · system administration |
| Liên hệ quản trị nền tảng | Contact your platform administrator. |
| Thiếu quyền · Chưa được cấp quyền | You don't have permission … / You may be missing the … permission |
| Không tải được / lưu được / gửi được … | Could not load / save / send … |
| Không thực hiện được — vui lòng thử lại. | Could not complete the action — try again. |
| Không tìm thấy … | Could not find … / … was not found |
| Vui lòng thử lại · Thử lại | Try again |
| Đang tải… · Đang lưu… | Loading… · Saving… |
| Bản nháp · Biểu mẫu · Gửi biểu mẫu · Bước gửi | draft · form · form submission · submit step |
| Đang làm / Tạm dừng / Sắp ngừng / Đã lưu trữ (nhân viên số) | Working / Paused / Retiring soon / Archived |
| Đang hoạt động · Đang dùng | Active |
| Đang chạy · Chờ khởi động · Đang chờ · Xong một phần | Running · Waiting to start · Queued · Partially completed |
| Khuôn cấu hình · Vòng đời · Người được giao | config template · lifecycle · assigned people |
| Nơi làm việc · Máy chủ nền tảng / Máy người dùng | workplace · platform server / user's machine |
| Phạm vi chia sẻ · Riêng tôi · Trong bộ phận | sharing scope · Only me · Within your unit |
| Việc chờ tôi | My tasks (nav) / My pending tasks (page) |
| Ngoại lệ quy trình · Vượt ngưỡng · Nhóm lý do | workflow exception · over threshold · reason category |
| Đề xuất loại kỹ năng | skill type proposals |
| Năng lực · Thẻ năng lực · Câu ví dụ | capabilities · capability card · example phrases |
| Bảng tra cứu · Gói | reference tables · pack |
| Định tuyến ý định · Khoảng cách tối thiểu | intent routing · minimum margin |
| Nạp tài liệu · Xếp hạng lại · Bộ xếp hạng lại | ingestion · reranking · reranker |
| An toàn nội dung · Chặn / Cho phép / Chuyển hỗ trợ | content safety · Block / Allow / Escalate to support |
| Đầu vào / Đầu ra · Hướng · Nhóm (guard) | input / output · direction · category |
| Thù ghét / miệt thị | Hate / disparagement |
| Che dữ liệu · Policy che dữ liệu | mask · data masking policy |
| Đầu mối liên hệ · Đầu mối hỗ trợ | contact person · support contact |
| Giá trị & điểm nghẽn · Điểm nghẽn · Mục tiêu | Value & bottlenecks · bottleneck · goal |
| Mốc so sánh · Mốc hiện tại · Đích cần đạt | baseline · current baseline · target |
| Giả định quy đổi tiền | money conversion assumptions |
| Cổng duyệt · Bàn giao | approval gate · handoff |
| Mẫu quy trình · Dùng mẫu · Đã kiểm duyệt | workflow templates · Use template · Verified |
| Đối soát · Đối chiếu · Độ phủ | reconciliation · compare · coverage |
| Chạy quy trình (nav / tab) | Run a workflow |
| Sổ tay · Báo sai | notebook · issue (glossary; no vi string uses them yet) |
| Tím · Long Châu · FPT Shop · Cowork | unchanged |
| em (Tím / nhân viên số) · anh chị / bạn | I · you |

## Notable meaning errors fixed

1. `kb.faq-labels.error-override-forbidden`: "Only the final review step can override…" → "Only the reviewer at the final review step can override the grounding gate." (The rule is about the person at that step.)
2. `kb.doc-replacement-picker.label` (+ `doc-upload-duplicates.pick`, `doc-labels.conflict`, `doc-duplicate-warnings.suggest`): "Replacement document" → "Document to replace". The field picks the old document that gets replaced.
3. `kb.document-ingest-outcome.dup` / `dup-id`: "no new version was created" → "no new document was created".
4. `kb.shorthand-api.sug-added`: "proposed for set #{id}" → "proposed additions to set #{id}".
5. `admin.flags.intro`: "override <strong>only the selected legal entity</strong>" read as overriding the entity itself → "are overrides <strong>for the selected legal entity only</strong>".
6. `admin.intent.margin-label` / `margin-hint`: "tự chạy" (runs on its own) had been lost → "run a workflow automatically instead of asking the user".
7. `admin.guard.category.hate`: "Hate / harassment" → "Hate / disparagement" (miệt thị).
8. `admin.pack-tables.empty-title`: the "yet" of "chưa có" was missing.
9. `work.approvals.picker.typed-hint`: "re-checked when the workflow continues" → "checked again when the workflow runs" (khi chạy).
10. `work.devices-api.replay.refuse-device-unavailable` / `refuse-grant-missing` / `refuse-write-cap-missing`: "then try again" → "then run it again" (chạy lại).
11. `work.workforce.propose.intro`: "Once a reviewer approves it" added a condition the vi doesn't have → "An approver reviews it, and then the new skill type appears…".
12. `work.devices.page.tenant-scope` / `standing.tenant-scope` / `standing.disabled`: "organisation" → "legal entity". The code sends `scope="tenant"`.
13. `work.connections.page.unit` (+ 8 related strings): "Unit" → "Legal entity". The picker carries a tenant id for a digital worker shared across tenants.
14. `work.devices.standing-revoke.body`: "Next time" → "On the next shift" (Lần chạy sau).
15. `teach.param-rules.iterate-no-default`: "has no default value" → "cannot have a default value" (it is a rule, not a description).
16. `teach.param-set-model.no-rows`: "(each row is one shift)" → "(each row is one pass of the repeating step)".
17. `teach.param-schema-row.mode-runtime` / `portal-source-card.mode-runtime`: "Entered at start" / "Ask at shift time" → "Entered when the shift starts" / "Ask when the shift starts".
18. `teach.recording-versions-panel.dependents`: "was asked to switch along" → "has been offered the switch too" (được đề nghị).
19. `teach.recording-versions-panel.open`: "Open" (a verb) → "Currently open" (a badge, "Đang mở").
20. `teach.recording-date-prompt.mode-relative`: "Preset schedule" → "Preset date" (Lịch sẵn = a calendar date).
21. `teach.rules-model.reconcile.tolerance`: "(tolerance up to …)" → "(maximum difference …)" (lệch tối đa).
22. `teach.rules-panel.intro`: "mỗi lần chạy" had been dropped → "on every shift".
23. `teach.draft-model.device.stale` / `.untested`: "then try the workflow again" → "then run the workflow trial again".
24. `teach.exam-panel.intro`, `teach.route-confirm.{locked,proposed,which}`, `teach.lesson-model.error.ir-ungrounded`: the digital worker's "em" had become passive or impersonal → first person "I" ("I won't change anything until you choose").
25. `teach.expectations-editor.account-check`: "Check the right account" → "Verify the account".
26. `misc.run-status.pending`: "Not started" → "Waiting to start" (Chờ khởi động). The shift status family is now Waiting to start / Queued / Running / Waiting for approval / Waiting for sign-in / Completed / Partially completed / Cancelled / Error.
27. `login.error.no-tenant`: "assigned to a unit" → "assigned to a legal entity" (id `no-tenant`). `settings.notify.fptchat-note`: "per retail chain" → "per legal entity".

## Needs a product-owner decision (B)

1. ~~Resolved 2026-10-31~~ (B: fix both languages) — picker now "Thay cho văn bản" / "Replaces document"; see `ui-i18n-en-copy-scope-terms.md`. Was: **"Văn bản thay thế" (KB replace picker)** is ambiguous in vi too. EN now reads it as the old document ("Document to replace"), as its hint and list label suggest. If B means the new document, revert item 2 above. Renaming the vi label to "Văn bản bị thay" would remove the ambiguity.
2. **Plurals missing in vi.** Some counts have no ICU plural in vi, so EN reads "1 workflows" or "1 steps": `admin.capabilities.missing-examples`, `admin.capabilities.uncovered`, `admin.mcp.tools.allowed-some`, `work.approvals.page.quorum-pending`, `work.connections.list.revoked`, `work.connections.vendor-table.dropped`, plus the teach counters that were reworded to "Label: {n}". Fixing them needs `{n, plural, other {…}}` in the vi `defaultMessage`, which the gate's structural check requires to match. That is a src change.
3. **`work.approvals.decision.settled`** builds "Request {status} by …" from a capitalised status label, so EN reads "Request Approved by …". It needs a lowercase status variant in code.
4. ~~Resolved 2026-10-31~~ — now "nhân viên số" / "digital worker". Was: **Legacy vi wording "đội" (team)** in `teach.step3-build-trial.steps-intro` and `misc.api.build-error`. EN keeps "team"; both languages should probably say "digital worker".
5. **`teach.understanding-table.sample-title`** names a button 'Kiểm chứng toàn bộ' that does not exist. The real one is "Kiểm chứng trên dữ liệu thật". This is a vi copy bug, and EN follows the vi.
6. ~~Resolved 2026-10-31~~ — regression cap = per legal entity; self-approval drops the scope. Was: **"Đơn vị" in `admin.kb-settings.regression-max-hint` and `work.approvals-api.error-self-approval`** was kept as "unit". Confirm whether these mean an org unit or the legal entity.
7. ~~Resolved 2026-10-31~~ — installs are tenant-scoped (`routes_marketplace.py:84`) ⇒ legal entity. Was: **Marketplace "Đơn vị của bạn" → "your organisation"** (misc/templates, 13 strings) was kept as the stage-2 writer chose. If templates install per legal entity, switch them to "legal entity" for consistency.
8. Stage-2 writer's "Sàn admin → Admin floor" was overruled to **"Admin required"**. The badge means platform.admin can never be removed from that permission.

## Sample for B's spot-check (OQ-1): 52 pairs across the main screens (current values)

| id | vi | en |
|---|---|---|
| `nav.admin` | Quản trị hệ thống | System administration |
| `nav.sessions` | Phiên đăng nhập | Sign-in sessions |
| `login.error.misconfigured` | Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống. | Sign-in is not configured correctly — contact your system administrator. |
| `login.form.submitting` | Đang đăng nhập… | Signing in… |
| `login.error.missing-fields` | Nhập đủ tài khoản và mật khẩu. | Enter both username and password. |
| `overview.terms.session.meaning` | chìa khóa vào portal | the key to a portal |
| `overview.flow.learn.label` | AI học cách làm | AI learns how to do it |
| `overview.flow.title` | Từ công việc thủ công đến tự động | From manual work to automation |
| `kb.labels.tim-composer-hint` | Enter để gửi · Shift+Enter để xuống dòng. Câu nào Tím trả lời cũng kèm căn cứ từ văn bản. | Enter to send · Shift+Enter for a new line. Every answer from Tím comes with evidence from the documents. |
| `kb.labels.tim-role` | nhân viên số tra quy định | digital worker for policy lookups |
| `kb.labels.tim-contact-prefix` | Đầu mối giúp anh chị: | Who can help you: |
| `kb.chat-switch-log.col-reason` | Lý do / ghi chú | Reason / note |
| `kb.chat-switch-log.loading` | Đang tải nhật ký… | Loading log… |
| `kb.chat-page.loading-older` | Đang tải tin cũ hơn… | Loading older messages… |
| `kb.faq-edit-dialog.empty` | Câu hỏi và đáp án không được để trống. | The question and answer cannot be empty. |
| `kb.faq-labels.reason-answer-heading-only` | Đáp án chỉ là tiêu đề, chưa có nội dung | Answer is only a heading, with no content |
| `kb.faq-add-dialog.need-reason` | Nhập lý do vượt cổng. | Enter a reason for overriding the gate. |
| `kb.document-picker.ph` | Gõ mã hiệu hoặc tên văn bản… | Type a document code or title… |
| `kb.doc-detail-stats.counting` | Đang đếm FAQ của văn bản… | Counting the document's FAQs… |
| `kb.doc-labels.need-link` | Dán liên kết văn bản, bắt đầu bằng http:// hoặc https:// | Paste the document link, starting with http:// or https:// |
| `teach.step2-read-data.expected-empty` | Chưa cung cấp file kết quả mong đợi. | No expected result file provided yet. |
| `teach.step4-review-schedule.loading` | Đang tải bản quy trình… | Loading the workflow… |
| `teach.step3-build-trial.intro` | Nhân viên số đọc dữ liệu bạn đưa và mô tả cách tính từng cột kết quả. Kiểm tra, chỉnh nguồn/cách tính rồi bấm “Tạo nhân viên số”. | The digital worker reads the data you provided and describes how each result column is calculated. Check it, adjust the sources/calculation, then click “Create digital worker”. |
| `teach.draft-model.ready.trial-unreadable` | Chưa đọc được kết quả lần chạy thử gần nhất — hãy chạy thử lại. | Could not read the result of the latest trial — run the trial again. |
| `teach.draft-model.ready.real-pass-required` | Cần một lần chạy thử THẬT đạt yêu cầu trước khi kích hoạt. | A REAL trial must pass before activating. |
| `teach.draft-model.kind.write` | Ghi vào hệ thống | Write to a system |
| `teach.lesson-panel.saved-at` | Lưu lúc {time} | Saved at {time} |
| `teach.lesson-model.error.ir-ungrounded` | Còn giá trị em chưa thấy anh/chị nói hay có trong file mẫu — xác nhận các câu hỏi trước khi thi. | Some values are not in anything I heard from you or in the sample file — confirm the questions before the exam. |
| `teach.lesson-model.error.skill-locked` | Bước này đã khoá — mở khoá trước rồi mới sửa được. | This step is locked — unlock it before editing. |
| `work.workflows.run.back` | ← Về chi tiết | ← Back to details |
| `work.workflows.run.no-inputs` | Quy trình không yêu cầu thêm dữ liệu. Bạn có thể bắt đầu ngay. | The workflow needs no extra data. You can start right away. |
| `work.workflows.run.load-error` | Không tải được quy trình. | Could not load the workflow. |
| `work.approvals.decision.ai-summary` | AI tóm tắt (không thay quyết định của bạn) | AI summary (does not replace your decision) |
| `work.approvals.decision.amount` | Số tiền: <b>{amount} ₫</b> | Amount: <b>{amount} ₫</b> |
| `work.approvals.decision.settled` | Phiếu đã {status}{hasBy, select, yes { bởi {by}} other {}}{hasAt, select, yes { lúc {at}} other {}}.{hasComment, select, yes { Ghi chú: {comment}} other {}} | Request {status}{hasBy, select, yes { by {by}} other {}}{hasAt, select, yes { at {at}} other {}}.{hasComment, select, yes { Note: {comment}} other {}} |
| `work.runs.live.status-awaiting-login` | Chờ đăng nhập | Waiting for sign-in |
| `work.runs.live.reconnecting` | Mất kết nối — đang nối lại… | Connection lost — reconnecting… |
| `work.runs.login-wait.profile-isolated` | hồ sơ trình duyệt riêng của dòng này | this row's own browser profile |
| `work.devices.pair.error` | Không phát được link liên kết. | Could not issue a link. |
| `work.devices.page.tenant-scope` | Xem máy của cả đơn vị (IT) | View machines across the legal entity (IT) |
| `work.devices.pair.appears` | Máy sẽ hiện trong danh sách sau khi app Cowork trên máy hoàn tất đăng ký. | The machine appears in the list once the Cowork app on it has finished registering. |
| `work.workforce.proposal.proposed-by` | Người đề xuất: <b>{who}</b> | Proposed by: <b>{who}</b> |
| `work.workforce.propose.schema-label` | Khuôn cấu hình (JSON) | Config template (JSON) |
| `work.workforce.propose.prefilled` | Đã lấy khuôn từ “{name}” và ghi đè nội dung bạn đang sửa. | Took the template from “{name}” and overwrote what you were editing. |
| `admin.guard.category.none` | Không thuộc nhóm nào | No category |
| `admin.guard.events.caption` | Nhật ký quyết định guard (chữ đã che danh tính) | Guard decision log (text de-identified) |
| `admin.guard.page.no-access` | Bạn chưa được cấp quyền quản trị an toàn nội dung (guard.admin). Liên hệ quản trị nền tảng — các thao tác bên dưới sẽ bị từ chối. | You don't have permission to manage content safety (guard.admin). Contact your platform administrator — the actions below will be refused. |
| `admin.mcp.endpoints.form.headers` | Header nhận mã truy cập | Access-token headers |
| `admin.mcp.endpoints.verified` | Đã xác minh {server} ở {env}. | Verified {server} in {env}. |
| `admin.mcp.endpoints.form.hosts-hint` | Tên miền chính xác, cách nhau dấu phẩy (vd graph.facebook.com). | Exact domain names, comma-separated (e.g. graph.facebook.com). |
| `admin.users.search-hint` | Tìm theo tên đăng nhập, họ tên hoặc email. | Search by username, full name or email. |
| `admin.users.search` | Tìm người dùng | Find users |

## Evidence and scratch (outside the repo)

The per-entry change log (id, category, old → new, note) is
`/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/changes-<area>.jsonl`.
The pre-review EN snapshot is in `…/scratchpad/en-orig/`.
