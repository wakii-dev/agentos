# ADR-0074 — Kho FRT (HO) là **kho cha** của FPTShop/Long Châu: quan hệ cha–con là DỮ LIỆU (`tenants.parent_slug`), một helper canonical `visible_tenants` nới **đường đọc** (không nới đường ghi), cô lập ngang tuyệt đối giữa hai kho con; cùng `doc_code` ⇒ **bản công ty con thắng**, bản FRT có ngày mới hơn ⇒ mở `kb_conflict` (tái dùng `record_doc_date_conflict`)

> **Ported from v2 ADR-0067 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Quyết định lại theo tenancy v3 (OQ-6, B 2026-10-21): giữ mô hình **`tenants.parent_slug`** (bảng `tenants` của v3 chưa có cột — T-2 thêm bằng migration idempotent). Đường đọc dùng **một fragment** `knowledge/kb_acl_predicates.py` của v3 (TD-0314) với `= ANY(%(tenants)s)`, tập tenant lấy từ `tenant_scope.visible_tenants` (T-6, R-19) — một fragment, hai reader (retrieval + ACL answer-cache). Danh tính vẫn là group Keycloak **`/chains/<tenant>`** của realm `agentos` (`resolve_chain`, fail-closed). `parent_slug` sửa ở `/admin/tenants` có audit, chặn chu trình (T-16; luật "mọi giá trị cấu hình có UI quản trị"). Cổng: golden chéo tenant 8 ca, 0 rò.

---


**Status:** Accepted (implemented, merged ux-wave `9717674e`) — Proposed — quyết định nền đã chốt bởi B (`docs/_handoff/kb-ux-wave.md`, 2026-10-15 12:59, D-1/D-2/D-3); ADR codify hình dạng kỹ thuật
**Date:** 2026-10-15
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · facts verified trực tiếp trên code + PG 16.4 của cluster test, 2026-10-15
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** — thay đổi *ranh giới đọc dữ liệu đa tenant*; sai ở đây là rò dữ liệu giữa hai công ty con, nên cần A duyệt trước merge (rules §11)
**Affected pillars / streams:** Pillar 04 (`services/runtime/knowledge/*`, `services/runtime/ai/*`, `migrations/tenants.py`) · Pillar 06 (governance: `kb_conflict` là surface giám sát của người duyệt)
**Related plan(s):** spec `docs/specs/kb-frt-parent-tenant.html` (R-1…R-9, T-1…T-10) · handoff `docs/_handoff/kb-ux-wave.md` (DAG stage 1 agent B) → `docs/_handoff/kb-ux-wave-stage-1-B-done.md`
**Reuse strategy:** **ADOPT** `kb_conflict` + `supersede.record_doc_date_conflict` + `kb_applicability`/`kb_document_audience` (không mint bảng, không mint `kind` mới) · **EXTEND** predicate tenant của 4 đường đọc từ `= %(tenant)s` sang `= ANY(%(tenants)s::text[])` · **BUILD** đúng một module mới `knowledge/tenant_scope.py` · **AVOID** `if tenant == '<slug>'` ở bất kỳ đường đọc nào; AVOID nhân bản văn bản FRT sang từng kho con

---

## Context

Hội sở FRT ban hành văn bản áp dụng cho cả FPTShop và Long Châu. KB hôm nay có **một trục tenant phẳng**: mọi đường đọc khoá cứng một tenant — đã kiểm 2026-10-15:

- `services/runtime/knowledge/hybrid.py:83` — `_FILTERS`: `WHERE col.tenant_id = %(tenant)s` (dùng chung cho **cả hai** leg vector/FTS) và `_SCOPE_SQL`: `kb_applicability … tenant_id = %(tenant)s`
- `services/runtime/knowledge/lexical_leg.py` — `leg_sql()` / `probe_sql()` nhận `filters` từ `hybrid`, nên thừa hưởng đúng predicate đó
- `services/runtime/knowledge/faq_store.py:48,130` — `_LIST_SQL`: `WHERE f.tenant_id = %(tenant)s` (đường **quản trị/ghi**)
- `services/runtime/knowledge/fact_store.py:28,107` — `_FACT_SQL`: `WHERE f.tenant_id = %(tenant)s` (dùng chung cho cả `served_facts` **đọc lúc trả lời** và các hàm admin)
- `services/runtime/ai/kb_answer_router.py:144,150` — `_FAQ_SQL`: `f.tenant_id = %(tenant)s` + `col.tenant_id = %(tenant)s` (đường **đọc FAQ lúc trả lời**)
- `services/runtime/ai/answer_cache_acl.py:33` — `_ACL_SQL`: `col.tenant_id = %(tenant)s` (ACL re-check của answer-cache)
- `services/runtime/ai/kb_scope.py` — `_VISIBLE_SQL`: `(tenant_id IS NULL OR tenant_id = %(tenant)s)`

Hệ quả vận hành: một văn bản cấp FRT phải **nhân bản** vào từng kho con mới đọc được; sửa một lần ở HO phải sửa *n* lần, và hai bản sao lệch nhau là nguồn silent-wrong. Đo được trên log tester CI 2026-10-15 (123 lượt, `tmp/replay/ci-tester-20261015-labelled.json`): `abstained` 19 lượt cho `long_chau` + 9 lượt cho `fptshop`, phần lớn là câu hỏi chính sách cấp FRT mà kho con không có bản sao.

Tenant `frt` **đã tồn tại** trong bảng `tenants` (`migrations/tenants.py` seed: `frt`, `fptshop`, `long_chau`) nhưng bảng **không có cột quan hệ cha**; `services/api/_auth_tenant.py::resolve_chain` vẫn là ranh giới danh tính (đúng một group `/chains/<x>`, fail-closed) và **không đổi** trong ADR này.

## Decision

1. **Quan hệ cha–con là DỮ LIỆU, không phải code.** Thêm cột `tenants.parent_slug TEXT NULL` (FK → `tenants(slug)`, `CHECK (parent_slug IS NULL OR parent_slug <> slug)`, index) bằng migration **idempotent** trong `services/runtime/migrations/tenants.py`. Seed `fptshop` → `frt`, `long_chau` → `frt` với điều kiện `AND parent_slug IS NULL` để lần chạy sau **không ghi đè** lựa chọn của admin. Đổi cha MUST là một `UPDATE`, MUST NOT là một lần deploy code. Bất kỳ slug công ty xuất hiện trong *đường đọc* đều là vi phạm ADR này.

2. **Đúng MỘT helper canonical** `services/runtime/knowledge/tenant_scope.py`:
   - `visible_tenants(conn, tenant_id) -> list[str]` — tenant của chính mình **luôn ở đầu**, rồi tổ tiên `active` theo thứ tự đi lên (`WITH RECURSIVE` + `UNION`, nên chu trình cấu hình tự dừng và không nhân bản).
   - `precedence_rank(tenant_id, home_tenant, visible) -> int` — 0 là của mình, 1..n là cấp cha.
   - `child_tenants(conn, tenant_id) -> list[str]` — con trực tiếp; cần cho chiều ingest ngược (upload bản FRT sau).
   Mọi đường đọc KB MUST lấy tập tenant từ helper này; MUST NOT tự truy vấn `tenants` hay tự suy ra cha.

3. **Chỉ nới ĐƯỜNG ĐỌC. Đường ghi không đổi.** Các đường đọc của câu trả lời (`hybrid._FILTERS`, `hybrid._SCOPE_SQL`, lexical probe qua `filters`, `fact_store.served_facts`, `ai/answer_cache_acl`, `ai/kb_scope._VISIBLE_SQL`) MUST dùng `= ANY(%(tenants)s::text[])` **trong SQL** (ADR-0047 D-6: không lọc ở Python — lọc ở Python là fail-open khi có bug). Upload/sửa/duyệt/publish/retract/dedupe/gate MUST giữ đúng một tenant của người dùng. Trong `fact_store`, tham số `tenants` được truyền **tường minh ở từng điểm gọi** (`[tenant_id]` cho admin, `visible_tenants(...)` cho `served_facts`) để không có đường nới ngầm.

4. **Cô lập ngang tuyệt đối.** Hai kho con MUST NOT thấy nhau dù chung cha; user của tenant cha MUST chỉ thấy tenant cha (quan hệ một chiều, không có "cha đọc được con"). Fail-closed mọi hướng cấu hình thiếu/sai: `tenant_id` rỗng ⇒ raise; thiếu row `tenants` / thiếu cột `parent_slug` / cha `status <> 'active'` ⇒ chỉ đọc tenant của chính mình. MUST NOT có nhánh nào làm tập tenant **rộng hơn** cấu hình.

5. **D-2 precedence lúc đọc: cùng `doc_code` ⇒ bản của công ty con thắng.** Trong tập hit đã fuse, nếu một `doc_code` xuất hiện ở cả tenant của người hỏi và tenant cha thì hit của **cha bị loại**, và việc loại MUST chạy **trước** khi cắt `top_n` (nếu không, bản cha ăn mất suất bằng chứng của bản con). Nhận dạng "cùng văn bản" MUST là **bằng `doc_code`**, MUST NOT là tương đồng ngữ nghĩa (ADR-0054 cấm đoán). `doc_code` rỗng/NULL ⇒ không áp precedence.

6. **D-2 conflict lúc ingest: bản FRT có ngày trong văn bản MỚI HƠN ⇒ mở `kb_conflict`.** `supersede.apply_parent_precedence(conn, tenant_id, document_id)` so `doc_date` (hiệu lực nếu văn bản ghi, không thì ban hành — khoá order canonical của ADR-0054) giữa bản con và bản cha cùng `doc_code`, chạy ở **cả hai chiều upload**, wire một lần trong `supersede_cascade.apply_date_supersede_cascade` (điểm đã có 2 caller: `activities/kb_ingest` và `doc_ingest.resolve_ocr_review`). Khi cha mới hơn: tái dùng `supersede.record_doc_date_conflict` với `kind='doc_date'` và `detail` mở đầu bằng reason code `parent_newer` (⇒ **không** phải mint `kb_conflict.kind` mới, **không** phải sửa CHECK constraint, **không** có migration constraint nào phải chạy lại trên CI). Row conflict thuộc tenant **con** (người duyệt của công ty con là người phải quyết). Ngày bằng nhau, hoặc thiếu ngày một bên ⇒ **không** mở conflict (bản con vẫn thắng theo D-2; không có mâu thuẫn "không order được" nào để báo). Hai văn bản thuộc hai kho khác chủ nên MUST NOT tự động `superseded` bản nào.

7. **Quản trị kho FRT (D-3)** vẫn là `tenant_id='frt'` + group `/chains/frt` qua đúng cơ chế hiện có (`resolve_chain` + `kb_document_audience`); ADR này MUST NOT thêm vai trò, cột quyền, hay bảng mapping nào cho việc đó.

8. **RLS giữ nguyên trong vòng này.** Policy `USING (tenant_id = current_setting('app.tenant', true))` là `ENABLE` **không** `FORCE`, và role app `agentops` là **owner** của bảng ⇒ bypass (đã kiểm trên PG 16.4: `pg_tables.tableowner='agentops'`, `rowsecurity=true`, và một `SELECT` cross-tenant với `app.tenant='fptshop'` vẫn trả rows). Nếu sau này chuyển sang role ít quyền, hệ quả là **fail-closed** (không thấy văn bản cha), KHÔNG rò dữ liệu — nên đây là nợ có kiểm soát, không phải lỗ hổng. Cách dứt điểm đã ghi: GUC `app.tenant` → `app.tenants` (danh sách) + policy `= ANY(string_to_array(...))`.

## Consequences

### Positive
- Văn bản cấp FRT giữ **một bản duy nhất** ở một kho: sửa một lần, hết lệch bản sao, hết nợ nhân bản.
- Thêm/bớt quan hệ cha là một `UPDATE` (dữ liệu), không phải deploy — và không có slug công ty nào trong đường đọc để mà trôi.
- Một chỗ duy nhất (`visible_tenants`) quyết định "ai đọc được gì" ⇒ một chỗ để audit, một chỗ để test đỏ-khi-gỡ, một chỗ để stage 2 (đường FAQ) tái dùng.
- Mọi filter vẫn **trong SQL**: một chunk người hỏi không được xem thì không bao giờ tới được prompt, kể cả khi có bug ở tầng Python.
- D-2 thành luật deterministic ở hai tầng (đọc: `doc_code` + cấp tenant; ingest: `doc_date`), không phải prompt/heuristic ⇒ giải thích được cho người duyệt.

### Negative
- Tập tenant phải resolve thêm **một truy vấn nhỏ mỗi lượt retrieval** (một `WITH RECURSIVE` trên bảng `tenants` 3 dòng). Chưa cache có chủ ý: một quyết định visibility không được lấy từ cache có thể cũ.
- Tập ứng viên của retrieval rộng hơn (hai tenant) ⇒ `hnsw.iterative_scan` càng quan trọng; cần theo dõi p95 retrieval sau khi chuyển văn bản thật.
- Precedence chỉ áp được cho văn bản **có `doc_code`** ⇒ orchestrator phải bảo đảm `doc_code` khi chuyển văn bản vào kho `frt` (OQ-1 của spec).
- `kb_conflict` của người duyệt công ty con trỏ tới một `document:<id>` thuộc tenant `frt` mà UI quản trị của họ không đọc được (giảm thiểu: `detail` chứa `doc_code` + tenant + hai ngày; màn hình đối chiếu cha–con ghi nợ P2).
- RLS vẫn một-tenant (quyết định 8) ⇒ chưa thể bật role ít quyền mà không sửa policy.

### Neutral
- `kb_conflict` cha–con **không** chặn câu trả lời: `conflict_gate._READY_SQL` đòi cả hai document còn `ready` *trong cùng tenant*, nên cặp cross-tenant tự release. Điều này **trùng khớp** với D-2 (bản con thắng và vẫn được trả lời, conflict là việc của người duyệt) — nhưng vì nó đúng do predicate cũ chứ không do thiết kế mới, hành vi được **chốt bằng test** để không trôi.
- Hit của retrieval có thêm khoá `tenant_id` (chỉ thêm, không đổi/không bỏ). **Đây KHÔNG phải một biên tương thích ngược âm thầm:** một contract test khoá *bộ khoá đóng* của hit (`services/tests/test_kb_ingest_retrieve.py::TestHybridRetrieval::test_hit_shape`, `assert set(hit) == {…}`) và đã được cập nhật trong cùng thay đổi này, kèm một assert rằng khoá mới mang đúng tenant chủ sở hữu. Hai test khác đụng biên cũng được cập nhật cùng lúc: predicate của probe (`test_kb_lexical_support.py`) và chữ ký `hybrid._params` (`test_knowledge_read_routing.py`, nay cần một `conn` stub vì tập tenant được resolve trên connection của caller trước khi chọn replica).
- Phát hiện "cluster chưa migrate" dùng **truy vấn catalog** (`to_regclass` + `pg_attribute`), không phải `SAVEPOINT` + bắt `UndefinedColumn`: `SAVEPOINT` tự nó lỗi `25P01` trên connection **autocommit**, và khi đó helper sẽ *âm thầm thu hẹp* về một tenant — an toàn nhưng vô hình. Giá phải trả là một lookup catalog mỗi lượt retrieval, không cache (một kết quả "thiếu cột" bị cache sẽ giữ pod vừa migrate ở trạng thái degrade tới lúc restart).
- `faq_store.py` **không** thay đổi hành vi: đường đọc FAQ lúc trả lời nằm ở `kb_answer_router._FAQ_SQL` (stage 2), các hàm còn lại của file là quản trị/ghi nên theo quyết định 3 phải giữ một tenant.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | **Nhân bản văn bản FRT** vào từng kho con (giữ trục phẳng) | Nợ vận hành nhân theo số công ty con; hai bản sao lệch nhau là silent-wrong, đúng loại lỗi §0 cấm. Không giải quyết gốc. |
| A2 | Hardcode `PARENT = {"fptshop": "frt", "long_chau": "frt"}` trong code | Vi phạm yêu cầu B (cha là dữ liệu) và §6.3 (config tập trung); mỗi lần tổ chức đổi là một lần deploy; là per-case đúng nghĩa (§0, §3.2). |
| A3 | Thêm bảng mapping riêng `tenant_parent(child, parent)` | Một cột trên `tenants` đủ, có FK tự tham chiếu, và `tenants` đã là registry chính thức của "tenant nào tồn tại". Bảng mới chỉ thêm join + chỗ để lệch. |
| A4 | Lọc tenant ở **Python** sau khi query | Fail-open khi có bug: một chunk không được xem vẫn có thể chạm prompt. ADR-0047 D-6 đã từ chối phương án này cho các filter khác. |
| A5 | Dùng cơ chế `kb_scope` (applicability) để diễn tả cấp FRT: một scope "FRT-wide" | Lẫn hai trục khác nhau: `kb_scope` là *nội dung áp dụng cho ai*, tenant là *ranh giới cô lập*. ADR-0054 nói rõ hai trục độc lập. Và scope không cô lập dữ liệu — hai kho con sẽ cùng đọc được một bucket. |
| A6 | Nới `_FILTERS` nhưng **không** nới `_SCOPE_SQL` | Hit của cha về với `scope_ids=[]`; `kb_scope.resolve_from_candidates` coi là không-nhãn ⇒ `no_evidence`. Tức là "nới xong vẫn không trả lời được" — đã kiểm hai phía trước khi sửa. |
| A7 | Để `kb_conflict` cha–con **chặn** câu trả lời (gate chặn cả hai bản) | Trái D-2: B đã quyết bản con thắng. Chặn sẽ biến một văn bản có thẩm quyền rõ ràng thành câu từ chối. |
| A8 | Mint `kb_conflict.kind='parent_newer'` | Phải sửa `CONFLICT_KINDS` + CHECK constraint ⇒ migration constraint chạy trên CI mà stage này bị cấm ghi DB CI. `kind='doc_date'` + reason code trong `detail` giữ đúng ngữ nghĩa ("hai bản cùng `doc_code` không tự order được") mà không rủi ro. |
| A9 | Precedence theo "cùng chủ đề" bằng tương đồng ngữ nghĩa/embedding | Là suy diễn — ADR-0054 cấm; một lần nhận dạng sai sẽ **xoá** bằng chứng đúng khỏi lượt trả lời. `doc_code` là khoá xác định, đã dùng cho supersede. |
| A10 | Đổi RLS policy sang danh sách tenant ngay trong vòng này | Ngoài phạm vi stage (phải sửa `rls.py` + nhiều migration policy); hiện owner-role bypass nên không chặn gì, và hướng lệch là fail-closed. Ghi nợ kèm cách dứt điểm. |

## Implementation Tasks

### Backend (`services/runtime/`)
- `services/runtime/knowledge/tenant_scope.py` — **MỚI**: `visible_tenants` / `precedence_rank` / `child_tenants`; fail-closed + degrade khi chưa migrate + chu trình an toàn.
- `services/runtime/migrations/tenants.py` — thêm `parent_slug` (+ FK, CHECK, index) và seed `fptshop`/`long_chau` → `frt` (`AND parent_slug IS NULL`). Đã wire sẵn ở `services/runtime/migrations/__init__.py:316`.
- `services/runtime/knowledge/hybrid.py` — `_FILTERS` + `_SCOPE_SQL` + `_params` sang `tenants[]`; `_SELECT_COLS` thêm `col.tenant_id`; `_apply_tenant_precedence` (loại bản cha cùng `doc_code`) chạy trước khi cắt `top_n`.
- `services/runtime/knowledge/lexical_leg.py` — docstring: predicate tenant đến từ `filters` của hybrid; probe không bao giờ mở rộng visibility.
- `services/runtime/knowledge/fact_store.py` — `_FACT_SQL` dùng `tenants[]`; `served_facts` → `visible_tenants`, các hàm admin/gate → `[tenant_id]`.
- `services/runtime/knowledge/supersede.py` — `apply_parent_precedence` + `REASON_PARENT_NEWER`, tái dùng `record_doc_date_conflict`.
- `services/runtime/knowledge/supersede_cascade.py` — wire `apply_parent_precedence` vào cascade (một chỗ, hai caller sẵn có).
- `services/runtime/ai/answer_cache_acl.py` — `_ACL_SQL` dùng `tenants[]` lấy từ helper.
- `services/runtime/ai/kb_scope.py` — `_VISIBLE_SQL`: `(tenant_id IS NULL OR tenant_id = ANY(...))`.
- `services/runtime/ai/kb_answer_router.py` — **KHÔNG sửa trong vòng này** (stage 2); patch chính xác cho `_FAQ_SQL` (dòng 144, 150) nằm trong `docs/_handoff/kb-ux-wave-stage-1-B-done.md`.

### Frontend (`services/ui-v2/src/`)
- Không có thay đổi trong vòng này. Nhãn nguồn "văn bản cấp FRT" trên câu trả lời và màn hình đối chiếu cha–con cho người duyệt: ghi nợ P2 (OQ-3 của spec).

### Infra (`infra/helm/`, `infra/k8s/`, CI)
- Không có. Migration chạy qua `services/runtime/migrate.py` như mọi lần; stage này **không** ghi DB CI (orchestrator làm ở stage 3).

### Tests
- `services/tests/test_kb_frt_parent.py` — **MỚI**: cô lập ngang hai chiều (chunk/fact/scope/cache-ACL), con thấy cha, cha chỉ thấy cha, precedence `doc_code` (kể cả "loại trước khi cắt `top_n`"), conflict `parent_newer` hai chiều upload + idempotent + không auto-supersede + không chặn câu trả lời, fail-closed (tenant rỗng/unknown/cha inactive/chu trình), migration idempotent giữ sửa của admin, predicate FAQ cho stage 2.

### Documentation
- `docs/specs/kb-frt-parent-tenant.html` — spec (nguồn R/T của ADR này).
- `docs/_handoff/kb-ux-wave-stage-1-B-done.md` — hợp đồng `visible_tenants`, patch router cho stage 2, cách nhận biết văn bản cấp FRT để orchestrator chuyển trên CI.
- `docs/techdebt/TECHDEBT.md` — nợ: RLS một-tenant; docstring `conflict_gate._READY_SQL`; màn hình đối chiếu cha–con; precedence FAQ ở tầng router.

## References

- Spec: `docs/specs/kb-frt-parent-tenant.html` · Handoff: `docs/_handoff/kb-ux-wave.md` (D-1/D-2/D-3) → `docs/_handoff/kb-ux-wave-stage-1-B-done.md`
- ADR liên quan: `0054-kb-scope-model-no-guess.md` (không đoán; order theo ngày trong văn bản; hai trục visibility/applicability độc lập) · `0047-kb-retrieval-hybrid-acl-lifecycle.md` (mọi filter trong SQL) · `0019-multi-tenant-architecture.md` · `0055-kb-multisource-ingest-derived-knowledge.md` · `0050-grounded-answer-validation-abstain.md`
- Rules: `.kiro/steering/rules.md` §0 (fix ở generic tier của component harness) · §5.1/§5.3 (PG-only, migration idempotent, psycopg, soft-delete) · §6.3–§6.5 (config tập trung, DRY, security by default) · §13 (kỷ luật thay đổi, hợp đồng ở biên)
- Kiểm trực tiếp 2026-10-15: PG `16.4`; `pg_tables` cho `kb_chunk`/`kb_document`/`kb_collection`/`kb_faq`/`kb_fact`/`kb_scope` → `tableowner='agentops'`, `rowsecurity=true`; `tenants` có 3 row `fptshop`/`frt`/`long_chau`, không có cột quan hệ cha trước thay đổi này.
