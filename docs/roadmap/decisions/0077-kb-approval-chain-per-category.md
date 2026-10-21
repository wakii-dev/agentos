# ADR-0077 — Bổ sung ADR-0006 + ADR-0002: **chuỗi duyệt FAQ gắn `category_id`** (dữ liệu, không code); **RBAC vẫn là đường cấp quyền DUY NHẤT** (OQ-1(b) — bỏ D-A1); **phân tách nhiệm vụ (SoD) là policy dữ liệu**; **invariant check fail-loud** sau mọi ghi `kb_approval_stage`; **đầu mối là thuộc tính của `kb_category`**

> **Ported from v2 ADR-0071 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port + **kiểm nhất quán RBAC theo ma trận quyền v3** (DB-overridable): mỗi stage trỏ một permission có thật trong v3; stage có role không ai giữ ⇒ từ chối khi lưu (R-12, T-12). Sửa stage là tab `approval-stages` của `/kb-admin` (T-17).

---


**Status:** Accepted (implemented, merged wave-3 `a61fd81e`) — Proposed — hướng do B chốt trong spec `docs/specs/kb-harness-wave-3.html` §Open Questions (OQ-1 (b), OQ-12, OQ-14, OQ-15, OQ-16; Decision 2026-10-19, `B APPROVED` 12:55 +07); ADR này codify hình dạng kỹ thuật đã land
**Date:** 2026-10-20
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi path/symbol/số dòng dưới đây **grep-verify trên work tree** `feat/khoipd-kb-harness-wave-3` (uncommitted), 2026-10-20; số test lấy từ handoff đã dán output lệnh
**Approver (A):** ⬜ chờ — **L3 ⇒ phải có A duyệt + Responsible AI Checklist trước merge** (rules §11; OQ-2: A = KhoiPD, B kiêm A cho wave 3, không ADR miễn trừ)
**BMAD Delegation Level:** **L3** — sửa *giao thức ai được phê duyệt nội dung phục vụ nhân viên*; sai ở đây là nội dung chưa duyệt được phát hành, hoặc người không có quyền sửa nội dung lại quyết được verdict
**Affected pillars / streams:** Pillar 04 — Harness components **Governance** (ai quyết ở bước nào), **Validation** (invariant check fail-loud), **Context** (đầu mối bàn giao) · Pillar 03 (FE — tab `/kb-admin`, `FaqApprovalBar`)
**Related plan(s):** `docs/specs/kb-harness-wave-3.html` (R-12, R-13, R-14, T-7, T-11, T-16) · nghiên cứu `docs/_handoff/kb-harness-wave-3-research-R2.md` §A/§B · handoff `docs/_handoff/kb-harness-wave-3-stage-1-t7-done.md` · `-stage-2-t11-done.md` · `-stage-4-t16-done.md` · `-stage-4-done.md`
**Reuse strategy:** **ADOPT** `kb_approval_stage` + `kb_category` + `departments` + `kb_gate_log` đã có (không bảng mới, **không** `kb_owner_unit`, không cột trên `kb_faq`, không permission key thứ hai) · **EXTEND** 2 cột `kb_approval_stage` (`category_id`, `sod_mode`) + 2 cột `kb_category` (`owner_contact`, `owner_department_slug`) + nới 2 khoá duy nhất tại chỗ, **giữ nguyên tên** · **BUILD** 3 module thuần: `services/runtime/knowledge/approval_chain.py` (phân giải), `services/runtime/knowledge/approval_consistency.py` (D-A2, theo khuôn `services/runtime/knowledge/faq_unservable.py`), `services/runtime/ai/kb_contact.py` (đầu mối) · **AVOID** đường cấp quyền thứ hai; AVOID backfill tự động; AVOID sửa `_stale_kb_permissions`

---

## Context

Hai cổng độc lập gác **cùng một** hành động duyệt FAQ, không ai kiểm tính nhất quán: cổng route `kb.faq.edit` (`services/api/_kb_faq_http.py:38-39,48`) và cổng bước `kb_approval_stage.role` (`services/runtime/knowledge/approval_chain.py:345` `may_act`, override `ADMIN_ROLE` ở `:90`). Hành động chỉ chạy khi **cả hai** cho qua, nên giao của chúng rỗng là một bế tắc im lặng. Đo read-only trên CI 2026-10-19 (`docs/_handoff/kb-harness-wave-3-research-R2.md` §A.1): **253** FAQ `candidate` kẹt ở `draft-review` — vai `hr.operator` của bước đó **không** nằm trong tập vai được `kb.faq.edit` theo dòng override DB, và `kb_quality_wave2.py:365-370,392` cố ý **không** ghi đè dòng admin đã sửa (`updated_by='seed'` mới được converge; hành vi này có test chốt — `services/tests/test_kb_quality_wave2_schema.py:771-773`). 253 dòng đó chia theo danh mục: `sales-customer-service` 84 · `payments-invoicing` 61 · `finance-accounting` 44 · `travel-expenses` 35 · `administration` 29 — **0 dòng thuộc HR**, tức 100% nội dung AF/kinh doanh đang chờ một chuỗi HR.

Nguyên nhân tầng dưới: chuỗi là **toàn cục**. Trước wave 3, khoá duy nhất là `(coalesce(tenant_id,''), stage_key)` ⇒ một tenant có đúng một chuỗi cho mọi loại nội dung. Và `kb_gate_log` cho thấy 364 chuỗi hoàn chỉnh do **2 actor** đi hết cả 3 bước (mỗi người giữ cả ba vai) ⇒ chưa có phân tách nhiệm vụ nào. Song song đó, đầu mối bàn giao chọn theo **id văn bản nhỏ nhất** trong bể hit chưa trích dẫn — không dính chủ đề câu hỏi (R2 §B.1), và dữ liệu không có bậc "đơn vị chủ quản" để đỡ.

ADR này codify hình dạng đã land ở T-7/T-11/T-16 và **ghi đúng quyết định OQ-1(b)**: spec §Requirements R-12 vế (1) vẫn mô tả `require_faq_stage_action` (D-A1 — mở bề mặt verdict cho vai thiếu `kb.faq.edit`), nhưng B đã chốt **(b)** ngày 2026-10-19 và D-A1 **bị bỏ**. Grep xác nhận: `require_faq_stage_action` **không tồn tại trong `services/`** (chỉ còn trong spec + handoff dưới dạng mô tả lịch sử).

## Decision

1. **Chuỗi duyệt gắn `category_id` và nó là DỮ LIỆU.** `kb_approval_stage.category_id BIGINT NULL REFERENCES kb_category(id)` (`services/runtime/migrations/kb_governance_wave3.py:107`), `NULL` **có nghĩa**: đó là chuỗi **đáy** áp cho mọi danh mục. Khoá duy nhất MUST là `(coalesce(tenant_id,''), coalesce(category_id,0), stage_key)` và `(coalesce(tenant_id,''), coalesce(category_id,0), ord)` — nới **tại chỗ, giữ nguyên tên** `uq_kb_approval_stage_key` / `uq_kb_approval_stage_ord` (`kb_governance_wave3.py:225-233`), vì đổi tên thì mỗi lần wave 2 chạy lại sẽ dựng lại khoá **hẹp** và sập trên đúng những dòng ADR này vừa làm cho hợp lệ. Phân giải theo **độ cụ thể** `2*(tenant_id IS NOT NULL) + 1*(category_id IS NOT NULL)` cho **từng** `stage_key` (`approval_chain.py:205,222`), vẫn tôn trọng `archived` để một dòng cụ thể **gỡ** một bước của chuỗi đáy; dòng bị thay thế sống tiếp trong `alias_ids`. Danh mục của FAQ **đã có sẵn** (`kb_faq.source_document_id → kb_document.category_id`) ⇒ MUST NOT thêm cột trên `kb_faq`, MUST NOT thêm join mới.

2. **Mơ hồ thì KHÔNG chọn hộ.** Thiếu param `category` mà một `stage_key` khớp **> 1** dòng — hoặc chỉ khớp dòng theo danh mục trong khi nội dung **không có** danh mục — thì đường **quyết định** MUST từ chối bằng **409 `STAGE_AMBIGUOUS`** (`approval_chain.py:94,196`; `_kb_faq_http.py:99-111`). Đường **báo cáo** (D-A2, banner, màn quản trị) MUST **mô tả được** cấu hình hỏng mà không sập (`Chain.stages` / `ambiguous[]`). Hai người đọc, **một** phân giải: làm resolver thứ hai cho nhu cầu thứ hai chính là cách hai bên bắt đầu nói khác nhau.

3. **GATE QUAN TRỌNG — RBAC là đường cấp quyền DUY NHẤT (OQ-1(b)).** `kb.faq.edit` MUST là cửa duy nhất mở bề mặt verdict: cả 4 endpoint verdict giữ `Depends(require_faq_edit)` — `routes_kb_approval.py:322` (`submit`), `:334` (`approve`), `:347` (`reject`), `:356` (`documents/{id}/approve`). Vai của stage active chỉ **chọn ai trong số những người đã có quyền** được quyết ở bước nào; nó MUST NOT cấp quyền sửa nội dung, và MUST NOT tự mở bề mặt verdict cho vai thiếu `kb.faq.edit`. **D-A1 BỊ BỎ**: MUST NOT tồn tại dependency dạng `require_faq_stage_action`, MUST NOT thêm permission key thứ hai. Rủi ro P0 security mà (b) khử: dưới D-A1, ghi một dòng `kb_approval_stage` — một bảng **nội dung** do HR/AF sở hữu, sửa được qua `POST /kb/approval/stages` — là **tự cấp** quyền verdict cho một vai bất kỳ, tức bảng cấu hình nội dung trở thành nguồn cấp quyền và `rbac_permissions` không còn là ảnh đầy đủ của "ai làm được gì". Dưới (b), cùng một dòng đó chỉ **thu hẹp** tập người đã được RBAC cho phép ⇒ đường cấp quyền đơn điệu một chiều, audit đọc đúng một bảng. Cách cấp quyền đúng là RBAC: `kb.faq.edit` đã gồm `hr.operator`/`hr.lead`/`hr.approver` qua `services/api/permissions.py:67-68,296` (`_KB_HR_GROUP` → `_KB_AUTHORING_GROUP`), và migration wave 3 MUST NOT ghi một dòng RBAC nào (ghi sẽ flip-flop với `_converge_kb_permissions` của wave 2 mỗi lần boot).

4. **Phân tách nhiệm vụ (SoD) là POLICY DỮ LIỆU, không phải code.** `kb_approval_stage.sod_mode TEXT NOT NULL DEFAULT 'off'` ∈ `{off, no_prev_actor}`, với CHECK **có tên** `kb_approval_stage_sod_mode_chk` (`kb_governance_wave3.py:108,189-190`). `no_prev_actor` ⇒ từ chối actor đã ghi `stage_approved`/`submitted` cho **chính FAQ đó ở bước liền trước**; bằng chứng MUST đọc từ **journal** `kb_gate_log` (`approval_chain.py:365,386,395`) chứ không phải cột mới — luật và vết audit không được phép nói khác nhau. Vi phạm ⇒ **403 `FORBIDDEN_SOD`**, body MUST mang `stage_key` + `required_role` (`approval_chain.py:95`; `_kb_faq_http.py:114-129`). SoD MUST chỉ gác chiều **tiến** (`approve`, `approve_document`): gác chiều lùi là chặn đúng người vừa phát hiện vấn đề. Mặc định `off` (OQ-16) ⇒ hành vi hiện tại không đổi; bật là một lần sửa dữ liệu. FE MUST có **trạng thái thứ ba** — "bước này **hiện không ai quyết được**" ≠ "hết việc" (`services/ui-v2/src/components/kb/FaqApprovalBar.tsx:85-88,256`; copy mã lỗi ở `services/ui-v2/src/lib/kbFaqApi.ts:457-458`).

5. **Invariant check FAIL-LOUD sau mọi ghi `kb_approval_stage`.** Module `services/runtime/knowledge/approval_consistency.py` MUST theo đúng khuôn `services/runtime/knowledge/faq_unservable.py:55,135` (một định nghĩa dùng chung cho count/report, `startup_check` **không bao giờ** raise, Gauge nhãn `tenant`): `unactionable_stages` (`:115`), `refresh_gauges` (`:303`), `startup_check` (`:322`), 2 Gauge `agentos_kb_approval_stage_unactionable{tenant}` + `agentos_kb_approval_stage_pending_blocked{tenant}` (`:76,87`). Gọi ở **3 chỗ**: boot (`services/api/_app_bootstrap.py:207`), sau `PUT /admin/rbac-permissions/{key}` (`services/api/routes_rbac.py:177`), sau mọi ghi stage (`_kb_faq_http.py:175` `stage_written`, dùng bởi `POST`/`PATCH /kb/approval/stages`). Ghi làm một bước "không ai quyết được" MUST được **áp dụng rồi trả 422** kèm `applied: true` + `warnings[]` (`_kb_faq_http.py:132`), MUST NOT chặn cứng: chặn cứng là deadlock — nếu chính dòng STAGE sai thì admin không còn đường sửa. Đo qua **vai riêng của bước**, MUST NOT đo qua `may_act` (vì `platform.admin` quyết được mọi bước ⇒ gauge luôn 0 và che mọi bước vỡ sau một cửa break-glass). MUST NOT tự chữa: hai nửa của bất đồng đều là quyết định của người, đoán nửa nào sai có thể **cấp lại một quyền ai đó cố ý thu hồi**.

6. **Đầu mối là thuộc tính của DANH MỤC, không phải của bể hit (R-14).** ADOPT `kb_category` + `departments`: `owner_contact` + `owner_department_slug` (tham chiếu **mềm** tới `departments.slug`, không FK vì `departments` không có `tenant_id`), mỗi cột một CHECK có tên (`kb_governance_wave3.py:122-123,195-198`). MUST NOT tạo bảng `kb_owner_unit` (OQ-15). Phân giải trong **một** câu SQL, thứ tự độ cụ thể: `document` (trích dẫn **đầu tiên có** đầu mối, theo thứ tự trích dẫn) → `category` (danh mục của văn bản **dẫn đầu**) → `tenant_default` (`kb_category` dòng `slug='other'`) → `none` / `unavailable` (`services/runtime/ai/kb_contact.py:81,88,215`). MUST NOT suy đầu mối từ bể hit chưa trích dẫn (tham số `hits` đã bỏ khỏi 5 điểm gọi). Không rõ đầu mối ⇒ trả copy "**chung**" tường minh; MUST NOT mượn đầu mối của một danh mục/đơn vị khác, và MUST NOT để đầu mối của tenant khác lọt (tenant-scope nằm trong SQL).

7. **Những gì KHÔNG đổi.** (a) **ADR-0006** — không thêm/đổi/bỏ một role nào trong danh sách đóng, không thêm permission key; `kb.faq.edit`/`kb.admin` giữ nguyên nghĩa và vẫn là nơi duy nhất cấp quyền. (b) **ADR-0002** — schema `{reason_category, reason_note}` của `POST /approvals/{approval_id}/decide` **không đổi**, enum không mở; chuỗi KB vẫn dùng `reason` free-text bắt buộc riêng của nó (`routes_kb_approval.py:73-77`) + journal `kb_gate_log`; ADR này chỉ thêm **mã lỗi ở biên verdict** (`STAGE_AMBIGUOUS`, `FORBIDDEN_SOD`), không phải vốn từ lý do. (c) **Chuỗi đáy là bắt buộc** — thiếu nó, `entry_state` trả `('published', None)` = tự phát hành. (d) **KHÔNG backfill tự động** 253 dòng kẹt (OQ-14 — quyết định nghiệp vụ: để nguyên, duyệt tiếp bằng các tài khoản đã đủ vai); MUST NOT `request_changes` hàng loạt. (e) **KHÔNG sửa** `_stale_kb_permissions` (`kb_quality_wave2.py:365-370`) — ghi đè sẽ xoá được cả một lần thu hồi quyền có chủ đích. (f) Bề mặt quản trị chuỗi là **tab** của `/kb-admin`, MUST NOT thêm mục nav mới.

## Consequences

### Positive
- Bế tắc cấu hình không còn **im lặng**: một bước mà vai của nó mất quyền sẽ hiện ở boot log, 2 Gauge, banner admin và 422 ngay tại cửa ghi. Đo trên DB CI 2026-10-19 sau khi land T-7: `unactionable = 0`, `pending_blocked = 0` (handoff T-7 §3), với 516 FAQ `candidate` đang nằm trong chuỗi — đó là lượng nội dung sẽ đóng băng nếu một vai mất quyền.
- Nội dung AF không còn phải chờ chuỗi HR: chuỗi theo danh mục là **dữ liệu** (`UPDATE`/`POST /kb/approval/stages`), không deploy.
- Bề mặt cấp quyền **hẹp hơn** trước: `rbac_permissions` vẫn là ảnh đầy đủ của "ai làm được gì"; audit đọc đúng một bảng. Pin bằng `test_revoking_the_grant_closes_the_WHOLE_faq_surface` (đỏ nếu ai mở lại đường vòng stage-action).
- SoD bật/tắt được theo từng bước mà không deploy, và bằng chứng của nó **là** vết audit.

### Negative
- Nới 2 khoá duy nhất là DDL **phá vỡ nếu có dòng trùng** `(tenant, category, stage_key)`. Giảm thiểu: migration kiểm trùng **trước**, dừng-và-báo thay vì sập mỗi lần boot (CI 3 dòng, không trùng — handoff T-11 §3).
- 2 request cho một màn: `FaqApprovalBar` gọi thêm `GET /kb/approval/stages` chỉ để biết danh mục nào có chuỗi riêng.
- `tenant_default` ("đầu mối chung") sẽ xuất hiện nhiều lúc đầu vì dữ liệu chưa gán — đúng ý (thà "chung" còn hơn sai đơn vị), theo dõi bằng `agentos_kb_contact_basis_total{basis}`.
- 422-sau-khi-đã-ghi là hợp đồng khó cho FE (TD-0526 còn mở).

### Neutral
- Hành vi **không đổi** ở mọi tenant chỉ có chuỗi đáy và `sod_mode='off'` — gồm phần lớn test có sẵn (`test_kb_quality_wave2_schema.py` 66 test giữ nguyên, phải xanh).
- `category_id` NULL mang nghĩa "áp cho mọi danh mục", không phải "thiếu dữ liệu" — cần biết khi đọc bảng.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | **D-A1**: mở bề mặt verdict cho vai của stage active dù vai đó chưa có `kb.faq.edit` | B bác qua **OQ-1(b)** 2026-10-19. Đây là **đường cấp quyền mới**: ghi một dòng bảng nội dung = tự cấp quyền verdict ⇒ `rbac_permissions` không còn là ảnh đầy đủ (rủi ro P0 security, R2 §A.6) |
| A2 | Sửa `_stale_kb_permissions` để migration ghi đè dòng admin đã sửa | Xoá được một lần **thu hồi quyền có chủ đích**; có test chốt hành vi "admin edit WINS" (`test_kb_quality_wave2_schema.py:771-773`) |
| A3 | Thiếu `category` mà khớp đúng 1 dòng theo danh mục ⇒ cứ dùng dòng đó | Chính là "queue tự chọn hộ MỘT danh mục" — đúng cái §Verification R-13 nói phải đỏ. Giữ chuỗi đáy làm ca này không bao giờ xảy ra |
| A4 | SoD cài bằng DB trigger / cột mới trên `kb_faq` | Trigger = cài luật lần hai bằng ngôn ngữ khác (canonical path cấm); cột mới = nguồn thứ hai có thể lệch journal — `kb_gate_log` đã có `approval_stage_id`+`actor`+`actor_role` |
| A5 | Chặn cứng (409/403) ghi RBAC/stage làm vỡ chuỗi | Deadlock: muốn thu hồi một vai phải sửa stage trước, mà nếu chính dòng stage sai thì admin hết đường. R-12 yêu cầu "422 kèm cảnh báo, không chặn cứng" |
| A6 | Bảng `kb_owner_unit` riêng cho đầu mối | OQ-15: B chốt `kb_category` (ADOPT). Tenant override của `kb_category` đã cho "đầu mối theo tenant" miễn phí; bảng mới là một SoT thứ hai cho cùng dữ kiện |
| A7 | Backfill tự động 253 dòng kẹt sang chuỗi mới trong migration | OQ-14: quyết định **nghiệp vụ** (ai duyệt nội dung AF), không phải migration. Migration đoán hộ = phát hành nội dung chưa ai duyệt |
| A8 | Phân loại danh mục câu hỏi bằng model để chọn đầu mối khi không có trích dẫn | Non-deterministic; `route_intent` trả **intent** chứ không phải danh mục nghiệp vụ. Hoãn sang OQ-20/wave sau |

## Implementation Tasks

### Backend — ✅ đã land (T-7, T-11, T-16; chưa commit, work tree `feat/khoipd-kb-harness-wave-3`)
- `services/runtime/migrations/kb_governance_wave3.py` — ✅ 2 cột + CHECK `sod_mode` (`:107-108,189-190`), 2 khoá nới + index tra cứu (`:225-236`), 2 cột `kb_category` + 2 CHECK (`:122-123,195-198`); **cột trước mọi câu đọc `category_id`**, probe lock-free không raise khi thiếu cột.
- `services/runtime/knowledge/approval_chain.py` — ✅ `_specificity`/`resolve_chain`/`Chain.require`/`assert_sod`/`sod_blocking_stage`/`entry_state`; `services/runtime/knowledge/faq_approval.py` re-export **toàn bộ** nên caller cũ không đổi nghĩa.
- `services/runtime/knowledge/approval_consistency.py` — ✅ D-A2 theo khuôn `faq_unservable.py`; 3 call site: `services/api/_app_bootstrap.py:207` · `services/api/routes_rbac.py:177` · `services/api/_kb_faq_http.py:175`.
- `services/api/routes_kb_approval.py` — ✅ bề mặt quản trị `:123,146,171` (gate `kb.admin` ở `:148,174`, soft-delete `status='archived'`, không có `DELETE`), `?category=` ở `:202,254`, 4 verdict giữ `require_faq_edit` ở `:322,334,347,356`; `services/api/_kb_approval_db.py` — ✅ SQL + từ chối-khi-ghi.
- `services/runtime/ai/kb_contact.py` — ✅ `resolve_contact` (`:215`), 5 basis (`:81`), metric `CONTACT_BASIS` (`:90`); `services/api/_kb_categories_db.py:44,57-76` — ✅ cửa DB ghi `owner_contact`/`owner_department_slug`.

### Frontend — ✅ đã land
- `services/ui-v2/src/components/kb/FaqApprovalBar.tsx` — ✅ banner D-A2 (`:44-50`), **trạng thái thứ ba** (`:85-88`), badge "không ai quyết" (`:256`), khoá tab = cặp (`stage_key`, `category_slug`); `services/ui-v2/src/components/kb/ApprovalStagesTab.tsx` + `services/ui-v2/src/pages/KbAdmin.tsx` — ✅ tab "Chuỗi duyệt" của `/kb-admin`; `services/ui-v2/src/lib/kbFaqTypes.ts:338,353` + `services/ui-v2/src/lib/kbFaqApi.ts:457-458` — ✅ kiểu + copy 2 mã lỗi mới.

### ⬜ Còn nợ (bắt buộc đọc trước khi tin R-14 có tác dụng nghiệp vụ)
- **⬜ chưa có — đường ghi `kb_category.owner_contact` qua HTTP/UI.** Grep tự xác nhận lại 2026-10-20: `grep -c owner_contact services/api/routes_kb_categories.py` → **0**; mọi hit `owner_contact` trong `services/ui-v2/src/` đều thuộc **văn bản** (`kb_document`), không có field nào cho `kb_category` trong `services/ui-v2/src/components/kb/CategoriesTab.tsx`. ⇒ nhánh basis `category` **rỗng**, mọi câu rơi `tenant_default`. Ledger **TD-0560 (P1)** — case `refusal_contact_comes_from_the_consulted_scope` của lane A đỏ vì đúng lý do này; giao wave-4 cùng R-30 (danh mục dynamic + AI-detect), **không vá vội**. *(Handoff `-stage-4-t16-done.md` §7/§9 và `-stage-4-done.md` gọi nợ này là "TD-0552"; sau khi orchestrator merge ledger, id thật trong `docs/techdebt/TECHDEBT.md` là **TD-0560** — TD-0552 ở ledger hiện là một nợ khác, về `kb_number_grounding`.)*
- **⬜ chưa có — quyết định 422-vs-200 cho `PUT /admin/rbac-permissions`**: TD-0526 (P1) còn mở; FE `services/ui/src/pages-next/admin/Rbac.tsx` chỉ `toast.error`, không refetch ⇒ danh sách cũ dù dòng đã đổi.
- **⬜ chưa có — basis `prior_turn_category`** (basis 3 trong R-14): chưa làm, không im lặng bỏ (handoff T-16 §6.2).
- **⬜ chưa có — dữ liệu** (OQ-12/OQ-13, không phải code, cần người sở hữu): bảng BU "danh mục → 3 bước → vai" cho 2 tenant; `owner_contact` cho ~10 danh mục × 2 tenant; `category_id` cho 118 văn bản `fptshop` (hiện 0). Chưa có ⇒ R-13/R-14 chạy đúng về code nhưng **không ai dùng**.

### Tests — ✅ số thật từ handoff đã dán output lệnh
- `services/tests/test_kb_approval_consistency.py` — ✅ **19** test; `services/tests/test_kb_faq_approval.py` — ✅ **33** (29 cũ + 4 của OQ-1(b)); `services/tests/test_kb_quality_wave2_schema.py` — ✅ **66**, **giữ nguyên**; gộp 3 file = **118 passed** (T-7 §3).
- `services/tests/test_kb_approval_chain_category.py` — ✅ **33** test (gồm `test_no_rbac_row_is_written_by_this_migration`, `test_a_db_without_the_r13_columns_is_lifted_by_two_clean_applies`); hồi quy 8 suite = **259 passed, 1 error** (error = TD-0527 pre-existing) (T-11 §3).
- `services/tests/test_kb_contact_routing.py` — ✅ **25** test; hồi quy 14 suite = **861 passed** (T-16 §3).
- `services/ui-v2/src/components/kb/FaqApprovalBar.test.tsx` — ✅ **25** (17 cũ + 8 của R-13); `npx tsc --noEmit` CLEAN.

### Documentation
- `docs/roadmap/decisions/0006-rbac-matrix.md` — khi A duyệt: thêm một dòng "§Decision 1-2 được bổ sung bởi ADR-0077 (vai của stage chỉ **thu hẹp**, không cấp quyền)".
- `docs/roadmap/decisions/0002-approval-reason-schema.md` — thêm một dòng "chuỗi KB có vốn từ lý do riêng; ADR-0077 không mở enum này".
- `docs/specs/kb-harness-wave-3.html` §Design — ghi "OQ-1(b) override D-A1: R-12 vế (1) bị bỏ" + trỏ ADR này (đã nêu ở handoff T-7 §0, là việc của orchestrator).

## Rủi ro còn lại (Residual risk)

| # | Rủi ro tồn dư | Giảm thiểu đang có | TD / chủ sở hữu |
|---|---|---|---|
| RR-1 | **Nhánh đầu mối theo danh mục rỗng** ⇒ mọi lượt ra "đầu mối chung"; R-14 đúng code, chưa có tác dụng nghiệp vụ | Copy "chung" **tường minh** (không mượn đầu mối ai); metric `agentos_kb_contact_basis_total{basis}` để thấy ngay; lane A giữ case đỏ, **không hạ gate** | **TD-0560** (P1) — B + BU (bề mặt nhập gắn R-30 wave-4) |
| RR-2 | **422-sau-khi-đã-ghi** ở `PUT /admin/rbac-permissions`: FE không refetch ⇒ admin đọc danh sách cũ | `applied: true` + cụm "Đã LƯU" mở đầu `detail` nên client chỉ render error text vẫn nói đúng sự thật | **TD-0526** (P1) — B chốt 422-but-applied vs 200+warnings |
| RR-3 | **253 FAQ kẹt không được backfill** (có chủ đích): nếu BU không duyệt tay, nội dung AF nằm lại ở `candidate` | Gauge `..._pending_blocked{tenant}` phơi số đóng băng; OQ-14 chốt "duyệt tiếp như hiện tại" bằng tài khoản đã đủ vai | OQ-14 — BU (B đồng sở hữu) |
| RR-4 | **3 call site cũ của `entry_state`** chưa truyền `document_id` ⇒ FAQ sinh từ văn bản **có** danh mục vẫn vào bước đầu của chuỗi **đáy**, chỉ phân giải lại ở verdict đầu tiên | Không mất dòng (vẫn trong chuỗi, degrade-to-resolvable); fix là 3 dòng | **TD-0533** (P2) — slice nào đụng `faq_publish.py` |
| RR-5 | **Nới `uq_kb_approval_stage_ord`** vượt phạm vi spec nêu (spec chỉ nói khoá `stage_key`) | Bắt buộc, nếu không `INSERT` thứ hai luôn `UniqueViolation`; vẫn giữ duy nhất **trong một** chuỗi để "bước kế tiếp" không là may rủi | **TD-0534** (P2) — B review |
| RR-6 | **D-A2 quét theo scope danh mục** (sửa file của T-7) có thể phình nếu số danh mục tăng mạnh | `_scopes` chỉ lấy danh mục có ≥1 dòng **active** (bị chặn bởi cấu hình, không bởi traffic); dedup theo `Stage.id` | **TD-0535** (P2) — chủ sở hữu `approval_consistency.py` |
| RR-7 | **SoD mặc định `off`** ⇒ hôm nay một người vẫn đi hết 3 bước (364 chuỗi / 2 actor trên CI) | Bật `no_prev_actor` là một lần sửa dữ liệu, không deploy; OQ-16 chốt bật khi tenant đủ người | OQ-16 — B + BU |
| RR-8 | **Không có người soát thứ hai độc lập** cho các mục L3 của wave này (B kiêm A) | OQ-2 ghi tường minh đánh đổi; B review trực tiếp từng stage + ký RAI từng stage | OQ-2 — B/A = KhoiPD |

## Responsible AI Checklist

L3 ⇒ **phải hoàn tất trước merge** (rules §11; OQ-2: đủ 7 mục L3, không miễn trừ). Checklist của wave này nằm ở `docs/governance/rai/` dưới tên `kb-harness-wave-3.md` (⬜ chưa có tại thời điểm viết ADR — do slice RAI của wave tạo song song), theo khuôn `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001). Ba rủi ro ADR này **bắt buộc** nêu trong checklist: (1) **rủi ro P0 security của D-A1 và lý do (b) khử nó** (§Decision 3 — bảng nội dung không được trở thành nguồn cấp quyền); (2) **nội dung bị đóng băng** khi cấu hình chuỗi sai (§Rủi ro còn lại RR-3) — giảm thiểu bằng D-A2 fail-loud + 2 Gauge + banner + trạng thái FE thứ ba; (3) **đầu mối sai đơn vị** là thiệt hại thật (gọi sai phòng ban) — giảm thiểu bằng luật "chỉ từ trích dẫn", copy "chung" tường minh, tenant-scope trong SQL (RR-1).

## References

- ADR được bổ sung: `docs/roadmap/decisions/0006-rbac-matrix.md` (danh sách role đóng, `require_role`/permission key) · `docs/roadmap/decisions/0002-approval-reason-schema.md` (vốn từ lý do của `/approvals/{id}/decide`)
- ADR liên quan: `docs/roadmap/decisions/0068-kb-scope-parent-contains-child.md` (khuôn ADR của repo; cùng wave có amendment A4)
- Spec: `docs/specs/kb-harness-wave-3.html` — R-12/R-13/R-14, T-7/T-11/T-16, §Design "4 · Security · 5 · Governance", bảng "Hợp đồng ở biên" hàng 9-12, §Open Questions OQ-1 (b) / OQ-2 / OQ-12 / OQ-13 / OQ-14 / OQ-15 / OQ-16
- Nghiên cứu + số đo: `docs/_handoff/kb-harness-wave-3-research-R2.md` §A (253 dòng kẹt, 364 chuỗi / 2 actor), §B (luật id-nhỏ-nhất)
- Handoff (output lệnh, số test): `docs/_handoff/kb-harness-wave-3-stage-1-t7-done.md` · `-stage-2-t11-done.md` · `-stage-4-t16-done.md` · `-stage-4-done.md`
- Ledger: `docs/techdebt/TECHDEBT.md` — TD-0526, TD-0527, TD-0533, TD-0534, TD-0535, TD-0560
- Code: `services/runtime/migrations/kb_governance_wave3.py` · `services/runtime/knowledge/approval_chain.py` · `services/runtime/knowledge/approval_consistency.py` · `services/runtime/knowledge/faq_unservable.py` (khuôn) · `services/runtime/ai/kb_contact.py` · `services/api/routes_kb_approval.py` · `services/api/_kb_faq_http.py` · `services/api/_kb_approval_db.py` · `services/api/_kb_categories_db.py` · `services/api/permissions.py` · `services/runtime/migrations/kb_quality_wave2.py`
