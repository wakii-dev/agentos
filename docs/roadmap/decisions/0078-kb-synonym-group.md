# ADR-0078 — Đồng nghĩa KB chuyển từ **cặp có hướng** (2 dòng/cặp) sang **nhóm vô hướng** (`group_id`): mở rộng truy vấn là **bao đóng của nhóm**, migrate bằng **connected components (union-find)** trên cạnh `(term, expansion)` của `kind='synonym'`; **giữ nguyên** khoá duy nhất `(coalesce(tenant_id,''), term)` và nghĩa override theo tenant (AD-5); nghĩa **phủ định một chiều** (AD-1) vẫn là `kind` của một dòng, không vào nhóm

> **Ported from v2 ADR-0072 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port nguyên quyết định; migration nhóm đồng nghĩa nằm trong 11 migration KB của T-2 (idempotent, chạy 2 lần).

---


**Status:** Accepted (implemented, merged wave-4 `aedb8d03`) — Proposed — R-23 của `docs/specs/kb-harness-wave-4.html` (B duyệt **2026-10-19 23:07 +07**; nợ wave-3 nạp scope B duyệt **2026-10-20**)
**PM revisit deadline:** 2026-11-19
**Date:** 2026-10-20
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi path/symbol/số dòng dưới đây **grep-verify trên work tree** `feat/khoipd-kb-harness-wave-4` (uncommitted), 2026-10-20; ADR viết **trước code** (§13.1.7) nên phần Implementation là *dự kiến*, không phải "đã land"
**Approver (A):** ⬜ chờ — **L3 ⇒ cần A duyệt + Responsible AI Checklist trước merge** (rules §11; OQ-2: B kiêm A cho wave này, không ADR miễn trừ)
**BMAD Delegation Level:** **L3** — đổi *mô hình dữ liệu đồng nghĩa* ảnh hưởng **mọi câu hỏi** đi qua mở rộng truy vấn; sai ở đây là một nhóm nối nhầm kéo retrieval lệch trên diện rộng
**Affected pillars / streams:** Pillar 04 — Harness component **Context** (chuẩn hoá + mở rộng truy vấn trước retrieval)
**Related plan(s):** `docs/specs/kb-harness-wave-4.html` (R-23, T-5; §Design "R-23 nhóm đồng nghĩa"; bảng ADR bắt buộc) · §Technology verification (connected components là API hiện hành, không deprecated)
**Reuse strategy:** **ADOPT** bảng `kb_shorthand` + khoá duy nhất `(coalesce(tenant_id,''), term)` + `CONFLICT_KEEP`/upsert policy (`services/runtime/ai/kb_shorthand_store.py:104`) + đường chuẩn hoá `kb_query_norm.py` · **EXTEND** cột `group_id` trên `kb_shorthand`, `kb_synonym_mining._rows_for` (`:271`) đổi **cùng một thay đổi** để thôi ghi 2 dòng/cặp (`:281-282`) · **BUILD** migration `kb_shorthand_group.py` (union-find `WITH RECURSIVE … UNION`) · **AVOID** bảng nhóm thứ hai, cột hướng (`a`/`b`) mới, đường mở rộng truy vấn thứ hai, và **AVOID** định nghĩa lại nghĩa override tenant (AD-5)

---

## Context

Đồng nghĩa KB hôm nay là **cặp có hướng**: `kb_synonym_mining._rows_for` (`services/runtime/ai/kb_synonym_mining.py:271`) ghi **2 dòng cho mỗi cặp** (`:281-282`) — `(term→expansion)` và `(expansion→term)` — để mở rộng truy vấn hai chiều. Hệ quả đo được ở §Verification spec (T-1(c), "preview union-find"): gợi ý đồng nghĩa **sinh cặp trùng 2 chiều**, người soát thấy hai dòng cho cùng một quan hệ và không có cách nào thấy rằng `A↔B` và `B↔C` thực ra là **một** cụm `{A,B,C}`.

Mô hình cặp vỡ ở tính **bắc cầu**. Nếu "cbnv" ↔ "cán bộ nhân viên" và "cán bộ nhân viên" ↔ "nhân viên" là hai cặp độc lập, một truy vấn chứa "cbnv" **không** tự mở rộng tới "nhân viên": mở rộng cặp chỉ đi một bước. Để phủ cụm phải nhân bản mọi cạnh — số dòng nổ theo bình phương kích thước cụm, và mỗi lần thêm một từ phải sửa tay mọi cặp cũ. Đây là một lược đồ (quan hệ tương đương) đang được mã hoá bằng **danh sách cạnh nhân đôi**, không phải bằng **nhóm**.

Vế thứ hai cần giữ nguyên: nghĩa **override theo tenant** (AD-5 của wave trước) và nghĩa **phủ định một chiều** (AD-1 — một `term` ở tenant REPLACE nghĩa shared thay vì cộng thêm) là thuộc tính của `kind` trên **một dòng** (`kb_shorthand_store.py:169`: "``kind`` travels with every row: it decides whether the term REPLACES…"), không phải của quan hệ đối xứng. Gom đồng nghĩa thành nhóm **không được** kéo theo override/negation vào nhóm, nếu không một override của một tenant sẽ rò sang cả cụm.

## Decision

1. **Đồng nghĩa là quan hệ VÔ HƯỚNG, biểu diễn bằng `group_id` — không phải bằng cặp có hướng.** `kb_shorthand` MUST thêm `group_id BIGINT NULL`; mọi `term` cùng một nghĩa đồng nghĩa MUST mang **cùng** `group_id`. Mở rộng truy vấn MUST là **bao đóng của nhóm**: một `term` khớp ⇒ thêm **mọi** `term` khác cùng `group_id` vào truy vấn retrieval. MUST NOT còn ghi 2 dòng/cặp: `_rows_for` (`services/runtime/ai/kb_synonym_mining.py:271`) đổi **cùng thay đổi** để sinh **một** dòng/`term` mang `group_id`, bỏ đường `:281-282`.

2. **GIỮ NGUYÊN khoá duy nhất `(coalesce(tenant_id,''), term)`.** `group_id` MUST NOT là một phần của khoá duy nhất — một `term` vẫn là duy nhất trong phạm vi một tenant; nó chỉ **mang thêm** nhãn nhóm. MUST NOT đổi tên khoá cũ (đổi tên ⇒ seed/converge của wave trước dựng lại khoá cũ và sập). `group_id` là **dữ liệu**, MUST NOT là enum hay cột hướng trong code.

3. **Migrate bằng CONNECTED COMPONENTS (union-find) trên cạnh `(term, expansion)` của `kind='synonym'`.** Migration `services/runtime/migrations/kb_shorthand_group.py` (mới) MUST dựng đồ thị vô hướng từ các cạnh `(term, expansion)` của **chỉ** `kind='synonym'` (`kb_shorthand` hôm nay), chạy union-find bằng `WITH RECURSIVE … UNION` trong SQL, gán mọi node của một component **cùng** `group_id`. Thành phần liên thông phải tính **trong phạm vi một tenant** (cạnh của tenant A không nối sang tenant B). Migration MUST idempotent (apply 2 lần không đổi kết quả) và MUST `schema_complete()` true sau lần đầu.

4. **AD-5 — nghĩa override theo tenant GIỮ NGUYÊN nghĩa, KHÔNG định nghĩa lại.** Một dòng tenant override shared cho cùng `term` (`kb_shorthand_store.py:168`) vẫn hoạt động y như trước: tenant row thắng shared row cho **chính term đó**. Nhóm MUST NOT làm override rò sang các `term` khác cùng nhóm — override là quan hệ **term ↔ nghĩa**, nhóm là quan hệ **term ↔ term**.

5. **AD-1 — nghĩa PHỦ ĐỊNH / một chiều vẫn là `kind` của MỘT dòng, KHÔNG vào nhóm.** Một `term` có `kind` kiểu REPLACE/override (một chiều) MUST NOT nhận `group_id` của một cụm đồng nghĩa vô hướng; chỉ `kind='synonym'` tham gia union-find (mục 3). Trộn một quan hệ một chiều vào nhóm vô hướng là bịa tính đối xứng không có trong dữ liệu.

6. **Mining idempotent — chạy 2 lần KHÔNG đổi số dòng.** `kb_synonym_mining` (admit theo mẫu fail-closed, mục 7) MUST upsert theo policy đã có; chạy mining lần hai trên cùng corpus MUST NOT nhân dòng (`SELECT count(*) FROM kb_shorthand` không đổi — exit gate Stage 1).

7. **Gợi ý mining fail-closed, KHÔNG tự áp.** `kb_synonym_mining` giữ posture của `kb_synonym_mining.py:240-258`: redact trước model, output không parse được ⇒ `return []` (fail closed), sentinel còn sót sau unredact ⇒ **bỏ dòng đó** (fail closed per item). Gợi ý vào trạng thái **đề xuất**, người soát chốt; MUST NOT auto-apply.

8. **Những gì KHÔNG đổi.** (a) Đường chuẩn hoá truy vấn `kb_query_norm.py` vẫn là **đường duy nhất** mở rộng truy vấn — MUST NOT mở đường thứ hai. (b) Bảng `kb_shorthand` giữ nguyên, MUST NOT tạo bảng nhóm riêng. (c) `CONFLICT_KEEP`/upsert policy (`kb_shorthand_store.py:104`) không đổi.

## Consequences

### Positive
- Bắc cầu đúng: `{cbnv, cán bộ nhân viên, nhân viên}` là **một** `group_id`, một truy vấn chạm bất kỳ từ nào mở rộng tới cả cụm — không cần nhân cạnh.
- Người soát thấy **nhóm** thay vì cặp trùng (FE R-23/T-15 hiện nhóm) ⇒ thêm một từ vào cụm là gán `group_id`, không phải sửa tay mọi cặp.
- Số dòng `kb_shorthand` giảm còn **một dòng/term** thay vì 2 dòng/cặp ⇒ ít dữ liệu dư, khoá `(tenant,term)` vẫn là danh tính tự nhiên.

### Negative
- Migration một lần là **không thể đảo ngược rẻ**: khi đã gộp 2 dòng/cặp thành nhóm, muốn quay lại cặp phải suy ngược từ `group_id` (vẫn làm được vì cụm giữ đủ thành viên, nhưng không miễn phí).
- Một cạnh mining **sai** giờ nối cả hai cụm thành một (hậu quả rộng hơn một cặp sai). Giảm thiểu: mining fail-closed + người soát chốt theo **nhóm** nên cụm nối nhầm hiện rõ hơn cặp lẻ.

### Neutral
- `group_id` NULL mang nghĩa "term chưa thuộc cụm đồng nghĩa nào" (ví dụ dòng override/negation của AD-1), không phải "thiếu dữ liệu".
- Hành vi mở rộng truy vấn **không đổi** với term đứng một mình (nhóm một phần tử = chính nó).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ cặp có hướng, chỉ mở rộng truy vấn **đệ quy nhiều bước** lúc đọc | Trả giá bắc cầu mỗi lượt đọc (nóng), và vẫn không khử được cặp trùng 2 chiều mà người soát phải nhìn |
| A2 | Thêm `group_id` vào **khoá duy nhất** `(tenant, group_id, term)` | Phá danh tính "một term/tenant là duy nhất"; cho phép cùng term ở hai nhóm — chính cái mâu thuẫn mà nhóm đi khử |
| A3 | Bảng `kb_synonym_group` riêng + bảng nối | Một SoT thứ hai cho dữ kiện đã nằm gọn trong `kb_shorthand`; thêm join mới mà không có nhu cầu |
| A4 | Kéo luôn nghĩa override/negation (AD-1/AD-5) vào nhóm cho "đồng nhất" | Trộn quan hệ một chiều (term↔nghĩa) vào quan hệ vô hướng (term↔term) ⇒ override của một tenant rò sang cả cụm |
| A5 | Đổi tên khoá duy nhất cho "rõ nghĩa hơn" | Seed/converge wave trước dựng lại khoá cũ theo tên và sập trên đúng dòng vừa gộp (bài học khoá `uq_kb_approval_stage_*` của ADR-0077) |

## Implementation Tasks

### Backend (`services/runtime/ai/`, `services/runtime/migrations/`)
- `services/runtime/ai/kb_synonym_mining.py:271,281-282` — `_rows_for` sinh **một** dòng/`term` mang `group_id`; bỏ đường ghi 2 dòng/cặp; giữ fail-closed `:240-258`.
- `services/runtime/ai/kb_query_norm.py` — mở rộng truy vấn theo **bao đóng `group_id`** (đường duy nhất).
- `services/runtime/ai/kb_shorthand_store.py` — đọc/ghi mang `group_id`; giữ `CONFLICT_KEEP`/upsert `:104`, khoá `(coalesce(tenant_id,''), term)` **không đổi**.
- `services/runtime/migrations/kb_shorthand_group.py` *(mới)* — thêm cột `group_id`; union-find `WITH RECURSIVE … UNION` trên cạnh `kind='synonym'`, per-tenant; idempotent; `schema_complete()` sau lần 1.

### Tests
- `services/tests/test_kb_shorthand_group.py` *(mới)* + `services/tests/test_kb_synonym_mining.py` — bắc cầu `{A,B,C}` một nhóm; override tenant **không** rò sang nhóm; dòng `kind` một chiều **không** nhận `group_id`; mining chạy 2 lần `count(*)` không đổi; migration apply 2 lần sạch.

### Documentation
- `docs/specs/kb-harness-wave-4.html` §Design "R-23" — đã nêu AD-1/AD-5; trỏ ADR này ở bảng "4 ADR".

## Rủi ro còn lại (Residual risk)

| # | Rủi ro tồn dư | Giảm thiểu đang có | Chủ sở hữu | Ledger |
|---|---|---|---|---|
| RR-1 | **Một cạnh mining sai nối hai cụm** không liên quan ⇒ mở rộng truy vấn kéo nhiễu trên cả hai cụm | Mining fail-closed + đề xuất (không auto-apply) + người soát chốt theo **nhóm** (cụm nối nhầm lộ rõ hơn cặp lẻ) | chủ `kb_synonym_mining.py` | wave-4 R-23 / T-5 |
| RR-2 | **Union-find trên dữ liệu bẩn hiện có** có thể tạo một cụm khổng lồ nếu đã tồn tại cạnh rác | Migration dừng-và-báo khi phát hiện trùng bất thường; preview union-find ở T-1(c) (số nhóm, kích cỡ cụm lớn nhất) **trước** khi arm | chủ `kb_shorthand_group.py` | T-1(c) đo trước |
| RR-3 | **Đảo ngược về cặp không miễn phí** nếu B muốn quay lại mô hình cũ | Cụm giữ đủ thành viên ⇒ suy ngược được; nhưng ghi rõ đây là đổi mô hình một chiều cần B duyệt | B | §Negative |
| RR-4 | **R-23 là mục L3** đổi mô hình ảnh hưởng mọi câu hỏi, không có người soát độc lập (B kiêm A) | RAI checklist wave-4 nêu tường minh; B review trực tiếp + ký RAI | OQ-2 — B/A = KhoiPD | RAI |

## Responsible AI Checklist

L3 ⇒ **phải hoàn tất trước merge** (rules §11). Checklist của wave nằm ở `docs/governance/rai/kb-harness-wave-4.md` (tạo song song trong wave), theo khuôn `docs/governance/responsible-ai-checklist.md`. Rủi ro ADR này **bắt buộc** nêu: (1) đổi mô hình đồng nghĩa **ảnh hưởng mọi câu hỏi** — một cụm nối nhầm lệch retrieval trên diện rộng, nên preview union-find (số nhóm/kích cỡ cụm) phải đo trước khi arm; (2) mining bằng LLM phải giữ fail-closed (không parse ⇒ bỏ), không auto-apply; (3) override/negation theo tenant (AD-1/AD-5) MUST NOT rò qua nhóm — kiểm bằng test.

## References

- Spec: `docs/specs/kb-harness-wave-4.html` (R-23, T-5; §Design "R-23 nhóm đồng nghĩa" + AD-1/AD-5; §Technology verification "connected components không deprecated"; bảng "4 ADR")
- ADR liên quan: `docs/roadmap/decisions/0055-kb-multisource-ingest-derived-knowledge.md` (tri thức sinh từ văn bản) · `docs/roadmap/decisions/0001-adr-template.md` (khuôn) · `docs/roadmap/decisions/0070-kb-table-knowledge-layer.md` · `docs/roadmap/decisions/0071-kb-approval-chain-per-category.md` (giọng + §Rủi ro còn lại)
- Code: `services/runtime/ai/kb_synonym_mining.py:271,281-282,240-258` · `services/runtime/ai/kb_shorthand_store.py:104,168-169` · `services/runtime/ai/kb_query_norm.py`
- Ledger: `docs/techdebt/TECHDEBT.md` (R-23 nạp scope wave-4)
