---
inclusion: always
---

# Working Model — Plan-First · Sub-agent DAG · Code Health

> **Hard rule (team-wide).** Cách chúng ta nhận việc → lập kế hoạch → implement.
> Review chi tiết ở `review-quality.md`; security scan ở `security-precommit.md`;
> orchestration cho plan lớn ở `large-plan-execution.md`.
> **Identity cá nhân KHÔNG nằm ở đây** — mỗi dev tự cấu hình (xem `README.md`).

## 1. Plan First, Then Implement

**NEVER implement without an agreed plan.**

- Khi nhận task mới hoặc thay đổi lớn: tạo **spec document** trước (Kiro-style: requirement → design → task gộp trong 1 file).
- Spec lưu thành **1 file HTML** tại `docs/specs/<slug>.html` trong workspace.
- Dùng template `docs/specs/_template.html` làm starting point để giữ consistency style + section order.
- Mỗi section {Requirements, Design, Tasks} có **approval gate** ngoài tài liệu — approve qua portal `/specs/<slug>/approve/<section>` hoặc qua agent prompt (`"Approve <section> section of spec <slug>"`); KHÔNG lưu approval state trong HTML.
- Bàn bạc, review spec với user trước khi code.
- User approve spec → mới bắt tay implement.

### 1.1 Technology Validation DURING Planning (bắt buộc)

**TRƯỚC KHI đề xuất kiến trúc/tool/library trong spec**, PHẢI dùng Context7 để:

1. **Verify latest version** của mỗi tool/library sẽ recommend.
2. **Check latest best practices** — đọc official docs, không dựa vào training data cũ.
3. **Compare alternatives** — nếu có tool mới hơn/tốt hơn, đề xuất thay thế.
4. **Ghi rõ trong spec §Design**: version + pattern đã verify qua Context7.

**Anti-pattern**: Đề xuất kiến trúc dựa trên kiến thức cũ → spec approve → implement xong mới phát hiện outdated → waste effort refactor.

**Rule**: Mọi technical decision trong spec (framework, library, pattern, architecture) phải có Context7 verification TRƯỚC KHI trình user. Không exception.

## 2. Implementation via Sub-agent DAG

Khi implement (sau khi plan được approve):

1. **Technology validation (Context7)**: Trước khi code, dùng Context7 (resolve-library-id + query-docs) để:
   - Xác nhận version mới nhất của mỗi dependency/library sẽ dùng
   - Kiểm tra API mới nhất có thay đổi gì so với cách dùng dự kiến
   - Ưu tiên dùng API mới nhất (không dùng deprecated/legacy patterns)
   - Ghi lại version + API đã verify vào SDD
2. **Design + Execute song song**: Các agent update spec HTML hiện có tại `docs/specs/<slug>.html` (cùng file đã viết Requirement/Design ở §1) — bổ sung chi tiết §Design + §Tasks DAG đồng thời implement code. Spec và code được hoàn thiện cùng lúc trong cùng DAG.
3. **Consolidate phase**: Tổng hợp kết quả, verify, chạy test, **kiểm tra scope completeness** (xem mục 2.1).

Format spec (Kiro-style consolidated, theo `docs/specs/_template.html`):
- 1 file HTML duy nhất cho 1 feature/task
- Sections bắt buộc theo thứ tự: **Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log**
- 3 approval gates (Requirements, Design, Tasks) — approve out-of-band qua portal hoặc agent prompt; state KHÔNG lưu trong HTML
- Mỗi sub-agent edit section riêng trong spec; **tránh write-conflict** bằng cách lock 1 owner cho 1 spec tại 1 thời điểm
- §Design + §Tasks hoàn thiện **song song** với code, không phải trước code
- §Reviewer Log append-only: mỗi pass review thêm `Pass N — YYYY-MM-DD` h3, không overwrite history

### 2.1 Scope Completeness Check (bắt buộc trong Consolidate phase)

Sau khi sub-agents hoàn thành, **trước khi tuyên bố done**:

1. **Đọc lại spec document** — liệt kê TỪNG task trong §Tasks và acceptance criteria trong §Requirements.
2. **Check từng item** — mỗi deliverable phải có code + test tương ứng. Đánh dấu:
   - ✅ Done (code exists, test passes, user-facing behavior works)
   - ❌ Missing (chưa implement hoặc chỉ là stub/placeholder)
3. **Nếu có item ❌ Missing** → implement tiếp ngay, KHÔNG tuyên bố done.
4. **Đặc biệt kiểm tra**:
   - UI pages/components nếu plan yêu cầu user-facing flow
   - Wiring giữa các layers (API ↔ runtime ↔ UI) — không chỉ unit test pass mà phải E2E flow thật
   - Placeholder/stub methods phải được wire thật nếu plan yêu cầu working behavior
5. **Chỉ tuyên bố done khi 100% deliverables = ✅**

**Anti-pattern**: Sub-agents implement backend + tests nhưng miss UI hoặc wiring → "86 tests pass" nhưng user không dùng được feature → scope gap.

## 3. HTML Document Style

Tất cả spec documents dùng format **HTML** với style:
- Apple 2026 design language
- Clean, minimal, lots of whitespace
- SF Pro / system font stack
- Light/dark mode support
- No external dependencies (inline CSS)
- Responsive, readable on any screen

### 3.1 Diagrams MUST be visual HTML (bắt buộc)

- **Mọi bản vẽ kiến trúc / component / flow / sequence / integration / data-model PHẢI là visual HTML** — inline SVG (fill/stroke dùng CSS var để light/dark) hoặc CSS box-and-arrow. **CẤM** dùng mermaid, ASCII-art, hay text/markdown thuần để diễn tả kiến trúc.
- Dùng các component diagram dựng sẵn trong `docs/specs/_template.html` (`.diagram`, `.layers/.layer/.node`, `.flow/.fnode`, `.legend`) để giữ consistency + responsive + dark-mode.
- `<pre>` chỉ dành cho **code/schema/CLI**, KHÔNG dành cho bản vẽ kiến trúc.

## 4. Stay On Track — Follow Documents

Khi patching, fixing bugs, hoặc implement:
- **Luôn đọc lại spec document** (`docs/specs/<slug>.html`) trước khi sửa code.
- Không tự suy diễn, không đi xa khỏi scope đã thống nhất.
- Nếu phát hiện cần thay đổi ngoài scope → dừng lại, báo user, update document trước.
- Mỗi PR/commit phải trace được về requirement nào trong document.

**Anti-pattern**: Patch liên tục mà không quay lại đọc plan → drift khỏi định hướng → waste effort.

## 4.1 Code Health Guardrails (MANDATORY — mỗi file viết/sửa)

> Bài học từ refactor 2026-05-27: debt tích lũy vì thiếu inline checks lúc viết code.
> Rules này agent PHẢI tự enforce TRƯỚC KHI commit. Không chờ review mới catch.

### File Size
- **Bất kỳ source file > 500 LOC** → PHẢI tách trước khi commit
- **Endpoint/controller/route file > 400 LOC** → tách router hoặc extract service class

Áp dụng cho mọi ngôn ngữ:
| Stack | File types | Tách thành |
|-------|-----------|------------|
| Python | `routes_*.py`, `views.py`, `services/*.py` | router, service, helper modules |
| .NET | `*Controller.cs`, `*Service.cs` | partial class, service extraction, CQRS handler |
| Node.js | `routes/*.ts`, `controllers/*.ts` | router, middleware, service layer |
| React/Next.js | `*.tsx` component > 300 LOC | sub-components, custom hooks, utils |
| Flutter | `*.dart` widget > 400 LOC | extracted widgets, mixins, separate state class |

### No Scattered Config
- **Cấm `os.environ.get()` / `os.getenv()` ngoài file config chính** (e.g. `config.py`)
- Mọi env var phải khai báo trong `Settings` class → import `settings` ở caller
- Nếu cần env var mới: thêm vào Settings TRƯỚC, rồi mới dùng

### No Code Duplication (DRY)
- Trước khi viết function mới: **grep codebase** xem logic tương tự đã tồn tại chưa
- Pattern lặp ≥ 2 lần → extract shared module NGAY
- Client instantiation (S3, Redis, HTTP, DB) → PHẢI đi qua gateway/factory duy nhất

### Security by Default
- **User input → file path** → LUÔN `Path(input).name` + validate (reject `..`, empty, dot-prefix)
- **User input → SQL** → LUÔN parameterized query, KHÔNG f-string
- **CORS** → KHÔNG BAO GIỜ `allow_methods=["*"]` hoặc `allow_headers=["*"]`
- **Auth default** → deny. Mọi endpoint PHẢI có auth dependency hoặc explicit public marker
- **Config default** → fail-safe. Prod PHẢI crash nếu thiếu critical config, KHÔNG fallback im lặng

### Error Handling
- **Cấm bare `except Exception: pass/warning`** cho infrastructure code
- Pattern đúng: catch specific exceptions → handle; re-raise unknown
- External API: retry with exponential backoff + jitter. KHÔNG fixed sleep.

### Observability
- Mọi service PHẢI expose `/metrics` (Prometheus) từ ngày đầu
- Mọi external API call PHẢI có: latency metric + error counter

### Inline Check (chạy trước mỗi commit)
1. `wc -l <file>` — > 500 LOC → tách ngay
2. `grep -rn "os.environ.get\|os.getenv" <changed_files>` — ngoài config → move
3. Trước khi viết function mới → grep xem đã tồn tại chưa
4. Endpoint nhận user input → verify: path sanitized? SQL parameterized?
5. Có `except Exception` → justify hoặc catch specific
6. Gọi external API → có metric chưa?


## 5. Post-implementation Review

> Nội dung đầy đủ (senior review + self-patch + review-loop + scope-completeness +
> boundary-shape + technology-freshness + severity tags) đã tách sang **`review-quality.md`**.
> Sau khi implement xong (tests pass) → chạy quy trình review ở đó trước khi tuyên bố done.

## 6. Pre-commit / Pre-push Security Scan

> Nội dung đầy đủ (secret/PII pattern catalog + scan workflow, không bypass) ở
> **`security-precommit.md`**. TRƯỚC mọi `git commit`/`git push` PHẢI scan.
