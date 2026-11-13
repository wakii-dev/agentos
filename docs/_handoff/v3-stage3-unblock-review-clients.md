# v3-stage3-unblock — SENIOR REVIEW (phần CLIENT) — done

> Spec: `docs/specs/v3-stage3-unblock.html` (B duyệt 2026-10-18 · 1C 2A 3A 4A 5A 6B 7A 8B 9B)
> Handoff đã đọc TRƯỚC khi review: `…-T-3-done.md` · `…-T-6-7-done.md` · `…-T-8-done.md` ·
> `…-T-12-clients-done.md` · `…-T-12-backend-done.md` (bảng route, để so field-by-field) ·
> `…-T-12b-done.md` · `…-T-13-done.md`
> Phạm vi: `services/ui-v2/**` · `services/bff/**` · `apps/cowork/**` · `apps/cowork-extension/**` ·
> `scripts/e2e/**`. **KHÔNG** chạm `services/api|runtime|tests`, `contracts/`, `docs/specs/**`,
> `docs/techdebt/TECHDEBT.md` (reviewer khác / orchestrator).
> **KHÔNG commit · KHÔNG push · KHÔNG deploy.** Mọi số dưới là output lệnh thật trên máy này, 2026-10-18.

---

## 0. VERDICT — **SẴN SÀNG** (sau 3 bản tự vá)

0 finding `[P0]`–`[P1]` còn mở. Một **P0 thật** được tìm thấy và vá: cổng denylist của BFF so path
**chưa giải mã** trong khi core giải mã, nên `/bff/api/auth%2Flogin` đi qua proxy và **trả
`access_token` + `refresh_token` về trình duyệt** — phá đúng bất biến số 1 của ADR-0068 mà T-8 thêm
`/auth/refresh` vào denylist để giữ. Đo được: trước bản vá request đó trả **200**.

| Lane | Lệnh | Trước review | Sau review |
|---|---|---|---|
| ui-v2 | `npm run check:fe` (eslint `--max-warnings=0` + tsc + tsc e2e) | PASS | **PASS** |
| ui-v2 | `npx vitest run` | 55 file / **501** test | 55 file / **502** test · 0 đỏ |
| bff | `npm run check` (tsc + eslint + vitest) | 9 file / **136** test | 9 file / **138** test · 0 đỏ |
| cowork webview | `npx vitest run` + `npm run typecheck` | 9 file / 83 test · tsc PASS | **9 / 83** · tsc PASS |
| cowork-extension | `npx vitest run` + `npx tsc --noEmit -p .` | 5 file / 89 test · tsc PASS | **5 / 89** · tsc PASS |
| cowork host (Rust) | `cargo fmt --check` · `clippy --all-targets -D warnings` · `cargo test` | fmt OK · **0 warning** · **280** pass | fmt OK · **0 warning** · **281** pass / 0 fail |
| guardrails | `bash scripts/lint-guardrails.sh` | PASSED WITH WARNINGS: **61**, **0 BLOCKED** | **61 · 0 BLOCKED** (đo lại trên worktree HEAD: cũng 61 ⇒ net-new = 0) |
| secret-scan | file tôi sửa | — | **BLOCK=0 WARN=0 INFO=0 — CLEAN** |
| secret-scan | toàn bộ file client trong scope | — | **BLOCK=0**, WARN=1 = dương tính giả đã biết (`credential: link.credential.expose()`, `runtime.rs:139`, tên field chứ không phải literal) |
| secret-scan | file tôi sửa **+ chính báo cáo này** | — | **BLOCK=0**, WARN=1 = **tự quy chiếu**: scanner khớp đúng dòng trong báo cáo đang *trích dẫn* dương tính giả ở trên. Không có literal nào. Không suppress, nêu ra ở đây để không ai phải truy lại |
| scripts/e2e | `py_compile` + `ruff` | — | py_compile OK · ruff **1 × F401** (`pandas`, `comprehensive_reconciliation_e2e.py:227`) — **đỏ sẵn**, chứng minh ở §6 |

**Nhánh KHÔNG thêm net-new failure.**

---

## 1. Finding

| # | Sev | File:dòng | Mô tả | Action |
|---|-----|-----------|-------|--------|
| **C-1** | **P0** | `services/bff/src/proxy.ts:114` (`normalizedCorePath`) | **Denylist bị lách bằng percent-encoding.** Cổng so path **chưa giải mã** (`/auth%2flogin`) còn core **giải mã**: uvicorn đặt `scope["path"] = unquote(raw_path)` (`.venv/.../uvicorn/protocols/http/h11_impl.py:205`, `httptools_impl.py:260`) nên Starlette khớp `/auth%2Flogin` **đúng bằng** `/auth/login`. Hai phía một hợp đồng đọc path theo **hai cách** ⇒ `POST /bff/api/auth%2Flogin` đi qua proxy và trả `access_token` + `refresh_token` về **trình duyệt** (bất biến 1 ADR-0068); `GET /bff/api/%6Detrics` trả toàn bộ kết xuất Prometheus của core — gồm series mang nhãn `tenant` của tenant khác — cho **bất kỳ phiên web nào** (đúng thứ ingress trả 403 để chặn). Test cũ chỉ phủ `//`, `/` cuối, chữ HOA. | **ĐÃ VÁ** — giải mã **một lần** (đúng số lần core giải mã) trước khi so; không giải mã được ⇒ `null` ⇒ chặn (fail-closed). Path **chuyển tiếp** vẫn nguyên văn ⇒ không id nào bị viết lại. +2 test, đỏ-khi-gỡ (§5) |
| **C-2** | **P2** | `apps/cowork/src-tauri/src/journal.rs:253` (`unfinished`) | **Nhật ký không bao giờ xoá entry không đọc được** — trái chính bất biến module tự ghi ("entries are deleted, not flagged … the directory cannot grow"), trái comment của `supervisor::report_unfinished` ("leaving it would make every attach from now on try to report something it cannot describe") và trái §3 của `…-T-13-done.md` ("+ xoá"). Thực tế code chỉ `continue`: file ở lại **vĩnh viễn**, mỗi lần attach lại đọc + `observe("journal_entry_unusable")`, thư mục `jobs/` phình theo thời gian cài đặt. Test cũ (`an_entry_this_build_cannot_describe_is_dropped_…`) chỉ khẳng định "không chặn attach", nên lỗ này xanh. | **ĐÃ VÁ** — xoá **chỉ** khi lỗi là `Shape` (file hoàn chỉnh nhưng không parse được, không bao giờ thành báo cáo); `Unwritable` (đĩa từ chối đọc lúc này) **giữ lại** để lần attach sau còn cơ hội — xoá nó sẽ đánh mất một báo cáo ai đó đang chờ, đúng lỗi module này sinh ra để diệt. Vẫn trả `Err` ra ngoài để caller nói to **một lần**. +1 test, đỏ-khi-gỡ |
| **C-3** | **P2** | `services/ui-v2/src/components/teach/useTeachSession.ts:96` ↔ `components/wizard/ownerCandidates.ts:30` | **`useOwnerCandidates` + `OwnerCandidates` tồn tại HAI bản giống nhau** — hai định nghĩa của cùng một luật ("ai đủ điều kiện làm chủ", "câu lỗi nào"), cho **hai bề mặt kích hoạt của cùng một phiên**. §6.4 buộc gộp ngay ở lần lặp thứ hai; §13.1.3 cấm mở đường thứ hai; §3.5 đòi một bề mặt chọn chủ (T-12b đã làm đúng phần component, nhưng để nguồn dữ liệu nhân đôi). **Nguy hiểm hơn vẻ ngoài:** Context7 `/tanstack/query/v5.90.3` (`queryCache.ts`) — "cache lookup uses `queryHash` only, **ignoring `queryFn`** … two hooks with the same query key **always** share one cache entry". Nên hai `queryFn` khác nhau dưới cùng `queryKey` sẽ **âm thầm** dùng chung một entry: ai sửa bộ lọc ở một bản sẽ thấy kết quả của bản kia, không có lỗi nào báo. | **ĐÃ VÁ** — xoá bản riêng, `useTeachSession` import `@/components/wizard/ownerCandidates` (re-export type để không đổi bề mặt công khai). Hướng import teach → wizard là **tiền lệ có sẵn trong chính thư mục đó** (`TeachActivatePanel` dùng `components/wizard/schedule`). +1 test, đỏ-khi-gỡ |
| C-4 | P3 | `components/wizard/steps/Step4ReviewSchedule.tsx:106` · `components/teach/TeachActivatePanel.tsx:243` | Lý do khoá nút (`wizard-activate-blocked` / `teach-activate-blocked`) là một `<p>` **không** nối với nút bằng `aria-describedby` ⇒ người dùng trình đọc màn hình tab tới nút disabled không nghe được vì sao. | **Ledger, KHÔNG vá** — bản vá đúng phải đi qua `WizardShell.tsx::WizardNav` (thêm prop `nextDescribedBy`), file đó **không** nằm trong FILES của lượt này; vá một bề mặt thôi sẽ làm hai bề mặt chọn chủ lệch nhau — đúng cái §3.5 cấm |
| C-5 | P3 | `services/ui-v2/package.json` | `react-router-dom` ghim `^6.28.0`, mới nhất **7.18.4** (`npm view`) — nâng major, breaking. Các dep khác đều đúng mới nhất (§4). | Ledger — lát nâng riêng, ngoài scope |
| C-6 | P3 | `apps/cowork/src-tauri/src/*.rs` | 8 file `.rs` > budget 500 (`jobs` 1289 · `runtime` 1191 · `enforcer` 1142 · `supervisor` 877 · `journal` **751** · `lib` 747 · `edge` 691 · `teach` 593). `lint-guardrails.sh` **không** gate `.rs` nên không BLOCK. Bản vá C-2 của tôi làm `journal.rs` 714→751 (+37, 20 dòng là test mới). | Ledger — **TD-0518** đã mở; tách test sang `src-tauri/tests/` khi xử batch. Không tách ở đây (§13.2 cấm refactor tiện tay) |
| C-7 | P2 | `services/ui-v2/src/components/wizard/WizardEntry.tsx` | **Mồ côi** sau khi T-7 xoá nhánh `isNew`: grep xác nhận 0 import production (chỉ `WizardEntry.choice.test.tsx` + comment). Code chết có test ⇒ không ai dám xoá. | Ledger (T-6-7 §9 đã nêu) — file **không** nằm trong FILES của lượt này |
| C-8 | P2 | `apps/cowork/src-tauri/src/runtime.rs:759` (`classify`) | `accept_in` nhích trong RAM **trước** khi journal ghi. Đã **đọc hết đường đi**: journal lỗi ⇒ `NotDurable` ⇒ không ack + báo `failed/journal_unwritable` **ngay tại chỗ**, nên không silent-wrong; frame redeliver sau đó bị coi là duplicate nhưng run đã kết thúc có lý do. | Ledger (T-13 §7 đã nêu) — **KHÔNG vá**: đảo thứ tự trong `classify` là thay đổi xuyên suốt bộ phân loại frame, ngoài bán kính của lát này và có nguy cơ hồi quy cao hơn lợi ích (§13.2) |
| C-9 | P3 | `services/bff/src/authRoutes.ts:170` (`GET /auth/session`) | Nhánh thất bại **không** tăng `authRejectionsTotal{reason}` (đường `/api/*` thì có, `proxy.ts:166`) ⇒ một phiên chết thấy ở `/auth/session` không để lại series nào. Có sẵn trước T-8 (T-8 chỉ thêm 2 reason mới). | Ledger P3 |
| C-10 | P3 | `services/bff/src/authRoutes.ts:76` (`dropExistingSession`) | `resolveAuth` nay làm mới token **bên trong**, nên `POST /auth/login` và `POST /auth/logout` trên một phiên đã cũ sẽ chạy **một refresh grant** rồi **xoá phiên ngay sau đó**. Vô hại về đúng/sai, nhưng là một lượt gọi Keycloak dư, và nếu bật *Revoke Refresh Token* thì nó luân chuyển một token sắp bị xoá. | Ledger P3 — sửa gọn nhất là một `resolveAuth(..., { refresh: false })`, đổi chữ ký hàm dùng chung ⇒ nên làm cùng lát BFF kế |
| C-11 | P2 | `scripts/e2e/bank_statement_reconciliation_e2e.py` `main()` | `--base-url` mặc định `http://agentops.test` = **cụm v2**, trong khi repo là v3 (`agentos.test:8443`). | Ledger (T-12 §8 đã nêu) — xác nhận còn nguyên |
| C-12 | P3 | `scripts/e2e/comprehensive_reconciliation_e2e.py:227` | ruff **F401** `import pandas as pd` không dùng. | **Đỏ sẵn** — chứng minh §6. Dọn khi batch ruff |

### Không-phải-finding (đã kiểm, nêu để khỏi ai kiểm lại)

* **Comment client trỏ tên module backend cũ** (`routes_teams_chat.py`, `teams_draft_read_helpers.py`,
  `routes_teams_activate.py`, `routes_teams_trial.py` ở `teach.rs:9,417`, `apps/cowork/src/teach.ts:7`,
  `lib/teachApi.ts:5,39`, `teachDraftModel.ts:161`) — T-12-clients §6.1 để ngỏ. **Đúng, không phải nợ:**
  T-12-backend §5 cố ý **không** đổi tên module Python, và `ls` xác nhận cả 5 file vẫn tồn tại nguyên tên.
  ⇒ không có việc gì phải làm.
* **`/teams` còn lại trong FE** = 4 route redirect trong `App.tsx:81-84` + 11 comment/tên-test lịch sử +
  1 assertion **âm** có chủ đích (`teach_byot_scenarios.py:618` gọi `/teams/<id>/chat` để khẳng định 404).
  **0 lời gọi API thật.** Grep lại trong lượt này ⇒ khớp đúng bảng §3 của T-12-clients.
* **BFF không có allowlist path** ⇒ đổi tên `/teams`→`/teach` trong suốt với proxy. Đọc `proxy.ts:192`
  (`scope.all('/api/*')` + parser đi-qua) ⇒ xác nhận 0 dòng BFF cần sửa cho O-7. Đúng như T-12-clients §2.
* **Raw palette / raw fetch / `window.location` / `as any`**: grep toàn `services/ui-v2/src` ⇒ **0**
  vi phạm. `window.location` chỉ còn ở `lib/http.ts:94-98` (`redirectToLogin`) và `runtimeConfig.ts:44`
  — đúng ngoại lệ đã ghi. `.tsx` lớn nhất trong diff = `TeachActivatePanel.tsx` **253/300**;
  `WizardFlow.tsx` 230/300; `Step4ReviewSchedule.tsx` 112/300. Không file `.ts/.tsx/.py` nào vượt budget.
* **INV-1 (§3.4) — `workerId` của `WizardFlow` KHÔNG trùng state nào.** `WizardFlow` là writer duy
  nhất; bước 4 chỉ nhận `value` + `setWorkerId` (test `Step4ReviewSchedule.owner.test.tsx` ghim: click
  radio ⇒ `setWorkerId("wk_1")` đi **lên**, không có bản sao trong bước). `TeachActivatePanel` giữ
  `workerId` riêng nhưng đó là **bề mặt khác** (trang Dạy việc), không phải bản sao song song của cùng
  một state — và **cố ý không** ghi vào `form_draft` ở cả hai (hai bề mặt giống nhau). `state.samples`
  vẫn do **duy nhất** `teachReducer::hydratedSamples` ghi.
* **`TeachOwnerPicker` dùng chung thật**: `name={idPrefix}` ⇒ `teach-owner` (Dạy việc) vs
  `wizard-owner` (bước 4) ⇒ hai bề mặt trên cùng trang không trùng `id`/`name` radio; nhóm gợi ý,
  cách loại nhân viên số đã lưu trữ, chữ hiển thị đều từ một component (§3.5 đạt).
* **Cowork enforcer `grant`**: đọc `decide()` theo thứ tự cổng — level → allowlist → `resolve_in_grant`
  cho **từng** `reads` (Read) và **từng** `writes` (ReadWrite) → **rồi mới** `write_effects`. Nên
  `(Grant, Write) ⇒ Allow` chỉ với đường ghi **đã** nằm trong grant ReadWrite; ngoài grant vẫn
  `grant_miss` **trước** cổng mới; symlink vẫn chặn qua `resolve_for_comparison`; `Delete` /
  `SendExternal` vẫn `Ask` (chung arm với `Ask`); `Deny` vẫn tắt mọi ghi. An toàn không bị hạ.
* **`journal.rs` không ghi payload/credential**: `JournalEntry` chỉ có `seq/job_id/run_id/step_id/
  kind/timeout_at`; `to_job()` dựng lại với `payload: {}`. Ghi atomic đúng thứ tự (temp cùng thư mục →
  `write_all` → `sync_all` → `rename` → fsync thư mục trên unix), temp mang `process::id()` nên hai
  tiến trình không giẫm nhau, temp có đuôi `.tmp` nên `unfinished()` bỏ qua. `prepare()` áp `0o700`
  ở **mọi** lần ghi (không chỉ `open`) nên `forget()` + ghi lại không để lại thư mục world-readable.
  `take_job` ghi **job trước, mốc seq sau** — thứ tự chịu lực, đã có doc giải thích cả hai chiều.
* **ack sau khi ghi đĩa**: `take_durably_then_ack` ghi → chỉ khi `Ok` mới `send_frame_on(ack)`;
  `Taken::NotDurable` ⇒ **không ack** + báo `failed/journal_unwritable`. Test quan sát **thật** thứ tự
  (sink `Recorder` đọc thư mục nhật ký ngay tại `start_send`), không phải comment.
* **`host_restarted` không dùng `degraded`**: `RESOLVABLE_DEGRADE_REASONS` của core không chứa nó, nên
  `degraded` sẽ đậu run ở trạng thái không ai resolve được. `failed` + `error` là đúng; `journal.forget()`
  khi revoke là đúng vì core từ chối báo cáo từ máy không còn `active`.
* **e2e `teach.spec.ts`**: O-1 (`:419`) **không có lượt sửa nào** — chạy thử → chọn chủ → kích hoạt →
  kiểm quy trình có ở `/workflows`. Cổng `NEEDS_REFINEMENT` được bắt **gián tiếp nhưng chắc**:
  `expect(activate).toBeEnabled()` chỉ xanh khi `blockedReason === ""`, mà lý do khoá đến từ chính cổng
  readiness. O-5 (`:236`) nằm **giữa** bước nạp file (`:201`) và bước dựng (`:259`) trong cùng
  `describe.serial`, reload rồi đòi **đúng 2** `<article>` + từng `columnheader` thật, và **cố ý không**
  đòi ô `TX-1001` (hợp đồng `uploaded_samples` không mang `rows`). `--project=teach --list` ⇒ **19 test / 2 file**.

---

## 2. Bốn câu bắt buộc của §8.2.5

**(a) Có chỗ nào vá triệu chứng thay vì nguyên nhân, hoặc "case đặc biệt" cho một mẫu không?**
**Không, trong code của các lát.** Mỗi bản sửa nằm ở tầng generic của đúng một thành phần harness:
`write_effects: grant` là **một** giá trị trong pack đã ký + **một** arm trong **một** hàm quyết định
(`enforcer::decide_effect`) — không có cờ per-device, không có "nếu là `replay_web` thì…"; refresh token
sống ở **một** chokepoint (`resolveAuth`) nên `/auth/session` và `/api/*` không thể nói lệch; `uploaded_samples`
dùng lại **một** reader đã có (`read_uploaded_samples`) chứ không tính lại; bộ chọn chủ là **một**
component cho cả hai màn.
**Nhưng chính C-1 lại là một triệu chứng được vá đúng-chỗ-sai-tầng ở lượt trước:** T-8 thêm `/auth/refresh`
vào `DENIED_CORE_PATHS` (đúng), mà không hỏi "cổng này so path theo cách core đọc path hay không" — nên
danh sách đúng mà **phép so sai**. Bản vá của tôi đặt ở hàm chuẩn hoá (một chỗ cho cả ba entry của
denylist) thay vì thêm biến thể `%2F` vào danh sách.

**(b) Có file/dòng nào không trace được về spec (drift, vẽ vời)?**
**Không.** `git diff --stat` giới hạn trong 36 file client, từng file trace về T-3 / T-6-7 / T-8 /
T-12 / T-12b / T-13. Không cờ mới, không tham số mới, không env mới (`REFRESH_SKEW_SECONDS` **cố ý** là
hằng số, có lý do ghi tại chỗ), không endpoint/trang/tab nào spec không nêu. Hai thứ "mới" duy nhất đều
là điều kiện của chính O-7: `TeachOwnerPicker` (tách để dùng chung) và `ActivateRequest` (kiểu, không
phải API). Ba bản vá của tôi: 2 là sửa lỗi tại chỗ, 1 là **xoá** một bản trùng — không thêm bề mặt nào.

**(c) Có symbol/API/field nào chưa chắc tồn tại?**
**Không.** Đã verify bằng lệnh, không bằng trí nhớ: **40/40 path client resolve** trên **route table
thật** (import `services.api.app`, dump `app.routes`, so method+path đã chuẩn hoá `{}`) ⇒ `MISSING = 0`;
`/teams` còn lại trong route table backend = **0**; `TeachActivateBody.worker_id` = `Field(..., min_length=1,
max_length=64)` **bắt buộc** (`routes_teach.py:58`) và facade `v2_activate` nhận **đúng** model đó rồi gọi
`activate_taught_workflow` (`routes_v2_setup_build.py:23,376,396`) ⇒ kiểu `ActivateRequest.worker_id`
không-optional ở FE là khớp hai phía; `uvicorn` thật có `unquote` (grep đường dẫn cụ thể, §1 C-1);
`PolicyPackApprovalWriteEffects::Grant` là type **sinh** từ `contracts/`, host không gõ tay.

**(d) Code mới có theo khuôn và canonical path của module không?**
**Có.** FE: data qua `lib/api.ts` → `lib/http.ts` + TanStack Query (0 raw `fetch`), nav qua `useNavigate`,
style qua semantic token (0 raw palette), `state.samples` qua **một** reducer. BFF: ra core qua
`coreClient` duy nhất, phiên qua `SessionStore`, map hồ sơ qua **một** `sessionUserFrom`, đếm trên
counter đã khai (`sessionTotal{event}`) — không `new Counter`. Cowork: quyết định ở **một**
`enforcer::decide`, shape từ `contracts/` sinh ra, path dựng từ **một** `teach::TEACH_PREFIX` (T-12 gộp
luôn `ACTIVATE_PREFIX` vào nó để không còn hai constant drift được). Ba bản vá của tôi đi đúng khuôn:
decode trong hàm chuẩn hoá đã có; self-heal trong `journal` theo đúng kiểu nó đã làm ở `read_seq` /
`job_reported`; import teach → `components/wizard/*` theo **tiền lệ sẵn có** (`TeachActivatePanel` ↔
`components/wizard/schedule`).

---

## 3. Boundary — đọc CẢ HAI phía, field-by-field (§8.5)

| Biên | Phía A (đọc) | Phía B (đọc) | Kết quả |
|---|---|---|---|
| **client ↔ core route table** | 40 path trong `lib/api.ts` + `lib/teachApi.ts` + `teach.rs` + `scripts/e2e` | `app.routes` dump **thật** (import `services.api.app`) | ✅ **MISSING = 0**; `/teams` trên backend = **0**; cửa `activate` = `POST /teach/{id}/activate` + `POST /v2/setup/teach/{id}/activate`, **cả hai** nhận `TeachActivateBody` (worker_id required) và cùng chạy `activate_taught_workflow` ⇒ **một** hiện thực có chủ. Xem "Cần B" §8 về cách diễn đạt "MỘT cửa" |
| **`ActivateRequest` ↔ `TeachActivateBody`** | `lib/api.ts:40` (`worker_id: string` **không** optional) | `routes_teach.py:51-58` (`worker_id` required, `min_length=1`) + default cho `department_scope/notify_on/supervisor` | ✅ Thiếu `worker_id` = **lỗi biên dịch TS**, không phải 422 lúc người dùng đã bấm; `schedule:""` + `schedule_mode:"manual"` hợp lệ (lịch chỉ bắt buộc khi `auto`) |
| **`uploaded_samples` (projection ↔ reducer)** | `TeachUploadedSample {slot, filename, columns}` (`teachApi.ts:56`) | `teachReducer::hydratedSamples` → `state.samples` → prop `samples` của `TeachFileDrop` | ✅ snake_case hai phía; **cố ý không có `rows`** và FE nói thẳng điều đó ra UI (`TeachFileDrop.tsx:117`) thay vì để bảng chỉ-có-tiêu-đề bị đọc thành "file của tôi rỗng"; khoá **vắng mặt ⇒ không đổi gì** (backend cũ không làm trắng khung); slot lạ ở FE được giữ ở cuối (degrade-to-resolvable). Trace đầu-cuối bằng `useTeachSession.test.tsx` (O-5) |
| **`accessTokenExpiresAt` (core ↔ phiên Redis ↔ 2 bề mặt BFF)** | `expires_in` (giây) từ `/auth/login`·`/auth/refresh` | `BffSession.accessTokenExpiresAt` = **epoch giây**; `refresh.ts::expiresAtMs` là **chỗ duy nhất** đổi đơn vị sang ms | ✅ Mốc tính bằng **đồng hồ của BFF** (`floor(now/1000)+expires_in`) chứ không parse `exp` ⇒ lệch đồng hồ pod↔Keycloak không tham gia; skew 60 s bù độ trễ mạng + một chuyến core. `undefined` ⇒ **không đoán là chết** (deploy lệch chiều nào cũng không đăng xuất cả nhà) |
| **401 vs 503 (hai bề mặt BFF)** | `authFailureStatus` / `authFailureError` — bảng tra **dùng chung** | `proxy.ts:166` (`/api/*`) và `authRoutes.ts:170` (`/auth/session`) đều gọi đúng bảng đó | ✅ Một chokepoint `resolveAuth` ⇒ không bề mặt nào nói lệch. `refresh_unavailable` → **503** (phiên còn) và `http.ts:87` chỉ redirect ở **401** ⇒ sự cố hạ tầng không đẩy người dùng ra `/login` |
| **`write_effects` (schema ↔ host)** | `policy-pack.schema.json` enum 3 giá trị | `schemas.rs::PolicyPackApprovalWriteEffects` + `decide_effect` | ✅ Có test đọc **chính file schema** và đỏ nếu enum sinh ra thiếu giá trị **hoặc** `decide_effect` không có câu trả lời cho một giá trị. 0 consumer TS đọc field này (grep ui-v2/bff/cowork = 0) ⇒ không có gì phải wire ở FE |
| **`host_restarted` (host → gateway → core)** | `jobs::aborted` ⇒ `status:"failed", error:"host_restarted", policy_version:null, decision_hash:null` | `_devices_internal.ReportBody` (`status` regex khớp `failed`; `policy_version` `ge=1` ⇒ **phải** null; `decision_hash` 64-hex ⇒ **phải** null) | ✅ 3 chặng đầu trace bằng test Rust; chặng 4–5 đọc hai phía. Chặng đầu-cuối = E2E `O-8k`, **Stage 4** |
| **client ↔ BFF (rename O-7)** | 40 path `/teach/*` | `proxy.ts` catch-all + denylist 3 phần tử (không có `/teach`) | ✅ Trong suốt. **Và** đây là chỗ C-1 nằm: denylist so path theo cách khác core ⇒ đã vá |

---

## 4. Tech-freshness (Context7 + verify version resolve THẬT)

| Library | Đang dùng | `npm view … version` / pin | Trạng thái API dùng trong diff |
|---|---|---|---|
| `react` · `react-dom` | ^19.2.0 (ui-v2) · 19.3.0 (cowork) | **19.3.1** | ✅ `TeachActivatePanel` điều chỉnh state **trong render** (`if (defaultName !== suggestedName) setSuggestedName(...)`) — Context7 `/websites/react_dev_reference_react` (`react.dev/reference/react/useState`, "Storing information from previous renders") xác nhận đây là **pattern hiện hành** cho "đổi prop ⇒ đặt lại state", không deprecated, và đúng khuôn mẫu `CountLabel` của tài liệu |
| `@tanstack/react-query` | ^5.90.0 | 5.104.4 (cùng major 5) | ✅ Context7 `/tanstack/query/v5.90.3` (`query-core/src/queryCache.ts`): "cache lookup uses `queryHash` only, **ignoring `queryFn`** … two hooks with the same query key always share one cache entry" + dedup fetch đang bay. ⇒ claim "cùng `queryKey` ⇒ không gọi lại `/workers`" **đúng**, VÀ đây là bằng chứng cho C-3: hai `queryFn` dưới một key sẽ âm thầm dùng chung entry |
| `fastify` | 5.12.7 | **5.12.7** | ✅ Không thêm hook/plugin/decorator; refresh nằm trong `resolveAuth` sẵn có. Đo thêm trong lượt này: router của Fastify trả **400 `FST_ERR_BAD_URL`** cho path không giải mã được (`%`, `%ZZ`, `%C0%80`) **trước** handler — đã ghim thành test, và cổng denylist vẫn tự fail-closed để bất biến không dựa vào chi tiết router |
| `@fastify/cookie` · `ioredis` · `@platformatic/prom-client` | 11.1.3 · 6.0.0 · 1.0.0 | 11.1.3 · 6.0.0 · 1.0.0 | ✅ Dùng lại `reply.unsignCookie`, `SessionStore`, counter đã khai (thêm **label value**, không counter mới) |
| `openid-client` | 6.8.8 | 6.8.8 | ✅ **Không dùng** (câu 7 = A loại phương án `refreshTokenGrant`) — dependency còn đó cho đường OIDC đã có |
| `tauri` / `@tauri-apps/api` · `ed25519-dalek` | 2.12.4 · 3.0.0 | **2.12.4** · 3.0.0 | ✅ API ngoài duy nhất mới dùng: `Manager::path()` → `PathResolver::app_data_dir()`. Atomic write dùng `std::fs` (`File::sync_all` + `fs::rename`), 0 dep mới (`git diff` của `Cargo.toml`/`Cargo.lock`/`package.json` trong scope = rỗng) |
| `react-router-dom` | ^6.28.0 | **7.18.4** | ⚠️ Lệch **một major** — xem C-5. `useNavigate`/`Navigate`/`createMemoryRouter` dùng trong diff không deprecated trong v6 |
| `vite` · `tailwindcss` · `typescript` · `vitest` · `@playwright/test` | ^7.1.0 · ^4.1.0 · ^5.8–5.9 · ^3.2/4.1 · 1.60.0 | — | ✅ Không đụng API build trong diff |

---

## 5. Đỏ-khi-gỡ — chứng minh bằng LỆNH (gỡ bản sửa → chạy đúng test → RED → khôi phục)

| # | Gỡ gì | Test | Kết quả |
|---|---|---|---|
| C-1 | `decodeURIComponent` khỏi `normalizedCorePath` | `proxy.test.ts` › `lách bằng percent-encoding (%2F, %6D) cũng bị chặn` | **RED** — `AssertionError: /api/auth%2Flogin: expected 200 to be 404` (tức: **200** = request **đã tới core**) |
| C-1 | " | `proxy.test.ts` › `path không giải mã được ⇒ chặn trước core` | **RED** — `expected '/auth/login%' to be null` |
| C-1 | khôi phục | `npx vitest run test/proxy.test.ts` | **23 passed** |
| C-2 | khối `if matches!(entry, Err(Shape)) { remove_file }` khỏi `unfinished()` | `cargo test --lib journal::tests::a_file_that_is_not_an_entry_is_only_surfaced_once -- --exact` | **FAILED. 0 passed; 1 failed; 256 filtered out** ⇒ **đúng 1 test khớp** (bài học harness ở §Verification của spec), panic tại `journal.rs:666` (`an unusable entry must not be left behind`) |
| C-2 | khôi phục | `cargo test --lib journal::` | **14 passed** |
| C-3 | dựng lại một `useOwnerCandidates` riêng trong `useTeachSession.ts` | `useTeachSession.test.tsx` › `đọc ứng viên từ ĐÚNG hook dùng chung` | **RED** — `expected [] to have a length of 1` (mock của hook dùng chung không còn được dùng) |
| C-3 | khôi phục | `npx vitest run src/components/teach/useTeachSession.test.tsx` | **9 passed** |

Sau mỗi phép thử file được **phục hồi nguyên trạng** và lane xanh lại (số ở §0).

---

## 6. Đỏ sẵn — chứng minh trên baseline sạch (§10)

```
$ git worktree add --detach /tmp/wt-rev-clients HEAD
$ .venv/bin/python -m ruff check /tmp/wt-rev-clients/scripts/e2e/comprehensive_reconciliation_e2e.py
    F401  import pandas as pd        line 227        ⇒ Found 1 error.          # ĐỎ SẴN
$ (cd /tmp/wt-rev-clients && bash scripts/lint-guardrails.sh | grep WARNING)
    PASSED WITH WARNINGS: 61 warning(s)                                        # cùng 61 ⇒ net-new 0
$ git worktree remove --force /tmp/wt-rev-clients          # đã dọn; `git worktree list` sạch
```

⇒ **nhánh KHÔNG thêm net-new failure** ở cả ruff lẫn guardrails. Không sửa ngoài scope.

---

## 7. File lượt review này sửa (6 file, tất cả trong FILES)

| File | Finding | Nội dung |
|---|---|---|
| `services/bff/src/proxy.ts` | **C-1 (P0)** | `normalizedCorePath` giải mã path trước khi so denylist, trả `null` khi không giải mã được; route chặn khi `null` **hoặc** khớp denylist. Doc ghi vì sao (uvicorn `unquote`, hai phía phải đọc path cùng một cách) + ghi rõ path **chuyển tiếp** vẫn nguyên văn |
| `services/bff/test/proxy.test.ts` | **C-1** | +2 test (5 biến thể percent-encoding; 3 path không giải mã được + chốt đơn vị `=== null`) |
| `apps/cowork/src-tauri/src/journal.rs` | **C-2 (P2)** | `unfinished()` xoá entry `Shape` (giữ `Unwritable`); doc nói đúng việc nó làm. +1 test |
| `apps/cowork/src-tauri/src/supervisor.rs` | **C-2** | Comment ở `report_unfinished` nói đúng sự thật mới (journal đã xoá, nên attach sau không mắc lại) |
| `services/ui-v2/src/components/teach/useTeachSession.ts` | **C-3 (P2)** | Xoá `useOwnerCandidates` + `interface OwnerCandidates` bản riêng; import + re-export bản dùng chung; bỏ 2 import thành thừa (`api`, `workforceApi`/`Worker`) |
| `services/ui-v2/src/components/teach/useTeachSession.test.tsx` | **C-3** | +1 describe/test ghim "đúng hook dùng chung" (mock module), +mock |

**KHÔNG sửa:** `services/api|runtime|tests`, `contracts/**`, `docs/specs/**`,
`docs/techdebt/TECHDEBT.md`, `WizardShell.tsx`, `WizardEntry.tsx`, `runtime.rs`, `package.json` nào.
**Không commit, không stage, không push, không deploy** (`git log -1` vẫn là `647acb7`).

---

## 8. Ledger đề nghị (orchestrator ghi `docs/techdebt/TECHDEBT.md` — ngoài FILES của tôi)

| Sev | Area | Mô tả | Fix đề nghị | Status |
|---|---|---|---|---|
| **P1** | bff | **Hồi quy đã đóng, cần một test hợp đồng rộng hơn:** denylist của proxy là bề mặt bảo mật duy nhất phải "đọc path như core đọc". C-1 đã vá + ghim, nhưng chưa có test **tổng quát** kiểu "mọi phần tử của `DENIED_CORE_PATHS` phải chặn được ở mọi biến thể chuẩn hoá" (sinh biến thể tự động). | Một test property-based sinh biến thể (`//`, `/` cuối, HOA, `%XX` của từng ký tự) cho **từng** phần tử denylist | Open |
| P3 | ui | C-4 — lý do khoá nút kích hoạt không nối `aria-describedby` với nút (cả hai bề mặt) | Thêm prop `nextDescribedBy` cho `WizardShell::WizardNav` + `aria-describedby` cho `<Button>` của `TeachActivatePanel`, làm **cùng lúc** cho hai bề mặt | Open |
| P3 | ui | C-5 — `react-router-dom` ^6.28.0 vs 7.18.4 (major) | Lát nâng riêng, đọc migration guide v6→v7 | Open |
| P3 | cowork | C-6 — 8 file `.rs` > budget 500; `lint-guardrails.sh` không gate `.rs` (gộp **TD-0518**) | Tách `#[cfg(test)]` sang `src-tauri/tests/`; cân nhắc cho `.rs` vào guardrails | Open |
| P3 | ui | C-7 — `WizardEntry.tsx` + `WizardEntry.choice.test.tsx` mồ côi sau T-7 | Xoá cả hai (B đã chọn câu 5 = A ⇒ không còn "bắt đầu từ file") | Open |
| P2 | cowork | C-8 — `runtime::classify` nhích `accept_in` trước khi journal ghi (T-13 §7) | Đưa `accept_in` ra khỏi `classify`, gọi sau khi `take_*` thành công | Open |
| P3 | bff | C-9 — `GET /auth/session` không đếm `authRejectionsTotal{reason}` khi thất bại | Tăng counter ở nhánh `isAuthFailure` của route đó (cùng bảng tra) | Open |
| P3 | bff | C-10 — `dropExistingSession` (login/logout) chạy một refresh grant rồi xoá phiên | `resolveAuth(..., { refresh: false })` cho hai call-site đó | Open |
| P2 | test | C-11 — `bank_statement_reconciliation_e2e.py --base-url` mặc định cụm **v2** (T-12 §8) | Đổi default sang `https://agentos.test:8443`, hoặc cho script v2-era nghỉ | Open |
| P3 | test | C-12 — ruff F401 `pandas` (`comprehensive_reconciliation_e2e.py:227`), đỏ sẵn | Dọn khi batch ruff | Open |
| — | — | **TD-0515** (ack trước khi ghi đĩa) | **Done** — `supervisor::tests::an_ack_is_only_sent_after_the_job_is_on_disk` + `…reopening_after_a_crash_sends_a_final_report…`, RED-khi-gỡ ở T-13 §5. Review xác nhận thứ tự + bổ sung C-2 cho nhánh entry không đọc được | Done |
| — | — | **TD-0436 / TD-0502** (phiên nói dối) | **Done có điều kiện** — 22 test BFF + 12 test core, một chokepoint, 401/503 phân biệt được. **Chờ E2E qua ingress của Stage 4** (phiên 30 phút; lane `teach` full > 5 phút không `--grep`) | In-progress |
| — | — | **TD-0499 / TD-0543** (cổng write-effect) | **Done có điều kiện** — `grant` xuyên contract→server→host, 15 bản RED-khi-gỡ. **Chờ device E2E 2 headed** (byte thật trong MinIO) = Stage 4 | In-progress |

---

## 9. Cần B quyết (KHÔNG tự thiết kế)

1. **"Chỉ còn MỘT cửa kích hoạt" (O-7) — diễn đạt chính xác là "một hiện thực, hai route".**
   Đo trên route table thật: `POST /teach/{id}/activate` **và** `POST /v2/setup/teach/{id}/activate`.
   Sau T-12b **cả hai** nhận `TeachActivateBody` (`worker_id` bắt buộc) và cùng chạy
   `routes_teach.activate_taught_workflow`, nên lỗ "published ∧ `worker_id IS NULL`" đã bịt ở **cả hai**
   phía (BE 422 + FE khoá nút). Nếu B muốn **đúng một route**, phải bỏ facade và cho `WizardFlow` gọi
   `teachApi.activate` — đổi hợp đồng FE của biểu mẫu dự phòng, ngoài scope lượt này. *Đề nghị: giữ
   nguyên (hai route, một hiện thực có chủ) và sửa câu chữ trong spec thành "một cửa duy nhất ghi
   `workflows.worker_id`".*
2. **`scripts/e2e/bank_statement_reconciliation_e2e.py`** vẫn là script **thời v2**: `--base-url` mặc
   định cụm v2, và 3 file mẫu là export khách hàng thật đang gitignored nên không chạy được cả lane
   `--offline` trên máy dev. *Cần B chọn: trỏ sang v3 + cấp fixture synthetic, hay cho script này nghỉ.*
3. **C-4 (a11y) + C-7 (xoá `WizardEntry`)** chạm file ngoài FILES của lượt này ⇒ xin B/orchestrator mở
   một lát dọn FE nhỏ, hoặc gộp vào lát kế.

---

## 10. Checklist §13.4 (drift) — sạch

1. `git diff --stat` của lượt review = **6 file** đúng danh sách §7, tất cả trong FILES; mỗi file trace
   về đúng một finding C-1 / C-2 / C-3. Không file nào ngoài scope bị chạm (đã kiểm:
   `services/api|runtime|tests`, `contracts/`, `docs/specs/`, `TECHDEBT.md` đều **không** trong diff của tôi).
2. Không thêm cờ / tham số / env / endpoint / trang / tab nào. Bản vá C-3 **giảm** bề mặt (xoá một bản trùng).
3. Hợp đồng ở biên có đổi ⇒ test cả hai phía xanh + trace một giá trị: C-1 trace `/api/auth%2Flogin`
   xuyên cổng (200 → 404) với bằng chứng `unquote` ở phía core; C-3 không đổi hợp đồng ngoài (re-export type).
4. Luật 2 lần (§13.3.6): **không dùng tới** — mỗi finding xanh ở lần sửa đầu, và mỗi finding đi đủ
   quy trình §13.3 (tái hiện bằng lệnh → thu đủ mẫu → root cause theo tầng → sửa **một lần** ở tầng đó →
   đo lại **toàn bộ** lane, không chỉ ca vừa sửa).
5. `AGENTOS_DEV_AUTH` không bị đặt trên cụm nào trong lượt này (không deploy, không `kubectl`).
6. Worktree tạm đã `git worktree remove --force`; `git worktree list` sạch. Không file tạm nào còn lại
   (`/tmp/*.bak`, probe test đã xoá; `git status` của `services/bff/test` chỉ còn `refresh.test.ts` mới của T-8).

## 11. Việc còn lại (KHÔNG thuộc lượt này)

* **E2E thật qua kind** = **Stage 4 / T-9**: lane `teach` **5 lượt O-1** với model thật qua
  `https://agentos.test:8443` (ngưỡng ≥ 4/5, 0 lượt `NEEDS_REFINEMENT step:op_*_detect`) · O-5 reload ·
  device E2E 2 headed (byte thật trong MinIO) · `O-8s`/`O-8k` · phiên BFF 30 phút (`/bff/auth/session`
  và `/bff/api/auth/me` **cùng** 200) · lane `teach` full không `--grep` ⇒ 0 `Signature has expired`.
  Lượt này **không deploy** nên những cột "Chứng minh" đó **CHƯA đạt** — nêu rõ, không khẳng định.
* **Soi metric sau khi deploy:** `agentos_bff_session_total{event="refreshed"}` tăng ~mỗi 4 phút/phiên,
  `{event="refresh_failed"}` = 0.
* **Thứ tự deploy của O-2** (T-3 §6, D phải đọc): Cowork host **trước** khi pack của tenant nói `grant`;
  `deploy-fast.sh edge-gateway` cùng lượt (gateway deserialize cùng generated type).
