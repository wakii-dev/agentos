---
inclusion: always
---

# Review & Quality — Senior Review Loop

> **Hard rule (team-wide).** Chạy sau khi implement xong (tests pass, code verified),
> TRƯỚC khi tuyên bố done. Gồm: scope-completeness, boundary-shape, technology-freshness.

## 5. Post-implementation Senior Review

Sau khi implement xong (tests pass, code verified):

1. **Spawn 1 sub-agent reviewer** với model `claude-opus-4.8` (hoặc cao nhất available), role senior architect.
2. Reviewer đọc toàn bộ code vừa tạo/sửa, review theo tiêu chí:
   - Correctness (logic bugs, edge cases)
   - Cross-platform compat (Windows/macOS/Linux)
   - Consistency với existing patterns trong codebase
   - Error handling (missing try/except, silent failures)
   - Protocol/interface compliance (types match, contracts honored)
   - **Scope completeness** (xem mục 5.1)
   - **Technology freshness** (xem mục 5.2)
   - **Boundary shape consistency** (xem mục 5.3)
3. Reviewer **tự patch** các issues tìm được (không chỉ report).
4. Sau khi patch: chạy lại tests, verify pass. **Nếu patch thay đổi code → rerun review một lần nữa** (review loop) cho đến khi không còn actionable findings.
5. Report summary: issues found (với severity **[P0]–[P3]**), patches applied, final test result, **scope verdict**, **tech freshness verdict**.

### 5.1 Scope Completeness trong Senior Review (bắt buộc)

Reviewer PHẢI thực hiện thêm:

1. **Đọc spec document gốc** — file spec HTML (`docs/specs/<slug>.html`) tương ứng với feature đang review.
2. **Liệt kê từng exit criteria / acceptance criteria / deliverable** trong plan.
3. **Verify từng item**:
   - Code tồn tại và được wire đúng (không chỉ stub)
   - User-facing behavior hoạt động (UI page, API endpoint callable, E2E flow)
   - Test cover behavior thật (không chỉ mock pass)
4. **Nếu phát hiện scope gap** → reviewer tự implement phần thiếu, hoặc nếu quá lớn thì report rõ ràng:
   ```
   ## SCOPE GAP
   - [item]: [mô tả thiếu gì]
   - Action required: [implement / needs user decision]
   ```
5. **Verdict**: APPROVED chỉ khi 100% plan deliverables đã implement. Nếu có gap → verdict = INCOMPLETE + list gaps.

### 5.2 Technology Freshness Check (bắt buộc)

Reviewer PHẢI dùng Context7 (resolve-library-id + query-docs) để:

1. **Kiểm tra mỗi dependency chính** đã dùng trong code mới:
   - Version hiện tại có phải latest stable không?
   - API đang dùng có bị deprecated trong version mới hơn không?
   - Có API mới hơn/tốt hơn cho cùng use case không?
2. **Nếu phát hiện outdated**:
   - Deprecated API → patch sang API mới ngay
   - Outdated version → flag trong report (upgrade nếu non-breaking, report nếu breaking)
   - Legacy pattern khi có modern alternative → patch
3. **Report**:
   ```
   ## TECH FRESHNESS
   - [library]: [version used] → [latest] — [OK / OUTDATED / DEPRECATED API]
   - Action taken: [none / patched / flagged for upgrade]
   ```

**Lý do**: Dự án cần chạy 5+ năm. Không chấp nhận mới implement đã dùng deprecated patterns. Ưu tiên latest stable API để minimize future migration cost.

### 5.3 Boundary Shape Consistency Check (bắt buộc)

> Bug nguy hiểm nhất không nằm trong 1 file — nó nằm ở **mặt tiếp giáp (boundary)** giữa 2 thành phần.
> Test đơn lẻ của từng bên vẫn pass, nhưng khi nối lại thì shape không khớp → feature gãy ở runtime.
> Đây là cách cụ thể để vá anti-pattern "86 tests pass nhưng user không dùng được" (W3 / mục 5.1).

Reviewer KHÔNG được chỉ verify "code tồn tại" — phải **đọc đồng thời cả 2 đầu của mỗi contract** và so khớp shape field-by-field:

1. **Liệt kê mọi boundary** mà code mới đụng tới. Ví dụ trong dự án này:
   - API response (`app/api/routes_*.py` / schemas) ↔ Portal consumer (`portal/src/**` fetch/hook)
   - MCP tool return dict ↔ client/agent đọc kết quả
   - Flow YAML (`config/flows/*.yaml`) ↔ flow executor đọc field
   - Producer (function trả về) ↔ Consumer (caller đọc) qua module/service
   - DB column / migration ↔ ORM model / query đọc
2. **Đọc cả 2 phía cùng lúc**, không đọc rời. Với mỗi field so khớp:
   - **Tên field**: `snake_case` vs `camelCase` mismatch?
   - **Kiểu dữ liệu**: string vs number, array vs object?
   - **Nullable/optional**: bên trả có thể `null`/thiếu mà bên đọc không handle?
   - **Enum/giá trị hợp lệ**: bên đọc có cover hết các case bên trả phát ra?
   - **Shape lồng nhau**: nested object/wrapper key (`{data: ...}` vs raw) có khớp?
3. **Verify bằng evidence thật**, không suy đoán: trace 1 giá trị đi xuyên boundary (E2E flow thật, không chỉ unit mock 2 phía riêng lẻ).
4. **Nếu phát hiện mismatch** → reviewer tự patch phía sai (ưu tiên sửa consumer hoặc thống nhất theo contract đã document), rồi rerun review.
5. **Report**:
   ```
   ## BOUNDARY SHAPE
   - [producer] → [consumer]: [field] — [OK / MISMATCH: mô tả]
   - Action taken: [none / patched <file>]
   ```

**Verdict**: APPROVED chỉ khi mọi boundary đã so khớp shape và trace E2E ít nhất 1 lần. Còn mismatch chưa patch → verdict = INCOMPLETE.

**Severity format (bắt buộc trong report):**
- `[P0]` — Critical: security hole, data loss, crash, broken contract. Fix ngay, block ship.
- `[P1]` — High: logic bug, missing error handling, wrong behavior. Fix trước khi merge.
- `[P2]` — Medium: code smell, performance issue, missing test. Fix trong sprint.
- `[P3]` — Low: style, naming, minor improvement. Fix nếu tiện, không block.

**Review loop rule**: Mỗi lần reviewer patch code → rerun focused tests → rerun review. Lặp cho đến khi review pass với 0 accepted/actionable findings. Chỉ tuyên bố clean khi loop exit với không có `[P0]`–`[P3]` findings còn lại.

**Prompt template cho reviewer (updated):**
```
TASK: Senior review + patch + scope completeness check + technology freshness check + boundary shape check
ROLE: Senior architect / code reviewer
FILES TO REVIEW: [list files changed]
SPEC DOCUMENT: [path to spec HTML file, e.g. docs/specs/<slug>.html]
WORKING DIR: [workspace path]
CONTEXT: [brief description of what was implemented]
REQUIREMENTS:
1. Read the SPEC DOCUMENT first — list every deliverable/exit criteria
2. Read all changed files
3. For each spec deliverable: verify code exists, is wired, has test, user can use it
4. Identify bugs, edge cases, cross-platform issues, missing error handling
5. Fix each issue directly (không chỉ comment). Tag mỗi finding với [P0]–[P3].
6. If scope gaps found: implement missing pieces or report clearly
7. Use Context7 (resolve-library-id + query-docs) to verify each major dependency:
   - Is the version latest stable?
   - Is the API used still current (not deprecated)?
   - Is there a newer/better API for the same use case?
   - If outdated: patch to latest API or flag for upgrade
8. Boundary shape check: for every contract the change touches (API↔portal, MCP tool↔client,
   flow YAML↔executor, producer↔consumer, DB↔ORM), read BOTH sides simultaneously and compare
   shape field-by-field (name case, type, nullable, enum coverage, nested wrapper). Trace 1 value
   E2E across the boundary. Patch the wrong side on mismatch.
9. Run tests after fixes. If code changed → rerun review (loop until no [P0]–[P3] remain).
10. Report: scope checklist (✅/❌ per deliverable), tech freshness table, boundary shape table, issues found with severity, fixes applied, test results
DO NOT: Add features beyond plan scope, refactor beyond scope, change public API signatures
```

**Skip review khi**: single-file edit < 20 LoC, docs-only change, version bump.

