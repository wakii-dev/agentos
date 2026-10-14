# Document Ingestion — Spec Suite

> Owner: `dieppnn@fpt.com` · Born 2026-08-18 · Status: **PART A DONE (2026-08-21)**

## 1. Bài toán

Cho phép một team (ví dụ **pháp chế**) **nạp một tài liệu văn bản** (bài viết web / PDF / Word / Markdown),
**trích ra các trường thông tin có cấu trúc** mà user tự khai báo, **kiểm định deterministic** để chống bịa,
rồi **trả kết quả dạng text** dễ đọc cho user.

**Test case (chỉ để kiểm thử, KHÔNG phải mục tiêu build riêng):** user đưa 1 link luật trên thư viện pháp luật
(input là 1 string URL), khai muốn lấy `{số hiệu, ngày ban hành, cơ quan, trích yếu}` → hệ thống trả về đúng các
trường đó, kèm cảnh báo trường nào chưa xác thực được.

> **Nguyên tắc xuyên suốt (harness-first).** Đây là năng lực **generic tier**, mở rộng đúng các component harness
> hiện có (Context / Tool / Validation / Security / Orchestration). Độ tin cậy đến từ **harness bọc quanh LLM**
> (grounding + validate deterministic + fail-loud), **không** từ việc "chỉnh prompt cho LLM đúng hơn". Use case
> pháp chế chỉ là **test case** — tuyệt đối không hardcode per-case (xem `.kiro/steering/rules.md`
> §3, §0).

## 2. Kiến trúc pipeline — A → B(+C) → D

<div style="display:flex;gap:12px;align-items:stretch;flex-wrap:wrap;margin:16px 0">
  <div style="flex:1;min-width:190px;border:1px solid #a7c7e7;border-radius:12px;padding:12px">
    <strong>A · fetch → document</strong><br>
    URL/upload → shared acquire gateway → format registry → Markdown DocumentEnvelope
  </div>
  <div aria-hidden="true" style="align-self:center;font-size:24px">→</div>
  <div style="flex:1;min-width:190px;border:1px solid #a7c7e7;border-radius:12px;padding:12px">
    <strong>B + C · extract + gate</strong><br>
    User field config → constrained extraction → deterministic grounding validation
  </div>
  <div aria-hidden="true" style="align-self:center;font-size:24px">→</div>
  <div style="flex:1;min-width:190px;border:1px solid #a7c7e7;border-radius:12px;padding:12px">
    <strong>D · report text</strong><br>
    Validated envelope → deterministic inline text for the UI
  </div>
</div>

- **A → B:** A cho ra **DocumentEnvelope Markdown canonical** (inline hoặc DocumentRef); B nhận document envelope.
- **B(+C):** B trích field bằng LLM bị ép điền schema; **C** (gộp cùng MR với B) là cổng deterministic gán mỗi field
  `verified / empty / unverified`, demote giá trị bịa về `null`. Output cuối: `{data, evidence, validation}`.
- **C → D:** D biến envelope đã validate thành **text** cho user (unmask PII cho field verified, ẩn empty, chỉ nêu
  tên trường unverified).

## 3. Các spec trong folder

| Thứ tự | File | Part | Nội dung | Component harness |
|--------|------|------|----------|-------------------|
| 1 | `fetch-document-text-source.html` | **A** | Thêm source `url` + upload document → **DocumentEnvelope Markdown**; schema SoT; shared executable HTTP gateway + caller-specific redirect policy; format registry; DocumentRef transport riêng; worker metrics. | Context (+Tool, Validation, AgentOps) |
| 2 | `structured-field-extraction.html` | **B** | Archetype mới `extractor` + op mới `extract`: text → JSON `{data, evidence}` theo field user khai, qua AI gateway constrained tool_use. | Validation (+Tool/Orchestration, Security) |
| 3 | `extraction-validation-grounding.html` | **C** | Cổng kiểm định deterministic (schema-conformance + span grounding) **inline trong op `extract`**; 3 trạng thái field, degrade-to-resolvable. | Validation (+Security) |
| 4 | `extraction-report-text-format.html` | **D** | Thêm output format `text` cho op `report` (không đẻ archetype/op mới); render 3 template deterministic, unmask PII đúng biên. | Orchestration (+Security, AgentOps) |

## 4. Thứ tự làm (mỗi phần 1 MR, làm tuần tự)

1. **MR-A** — `fetch-document-text-source`. Độc lập, opt-in.
2. **MR-B+C** — `structured-field-extraction` **gộp** `extraction-validation-grounding` vào **cùng một MR**.
   Lý do: C là cổng validate **inline trong op `extract`**; nếu ship B trước C thì op `extract` bị lộ ra intake mà
   **chưa có cổng chống bịa** — vi phạm harness-first. B+C phải đi cùng nhau.
3. **MR-D** — `extraction-report-text-format`. Phụ thuộc envelope của C.

Mỗi MR: sếp review → sửa đến khi done → mới làm MR kế tiếp.

## 5. Contract giữa các phần (boundary)

- **A → B:** content-envelope `document` (text Markdown canonical hoặc DocumentRef khi lớn; transport riêng,
  không dùng Parquet/TableRef serializer).
- **B/C → D:** envelope thống nhất
  ```json
  {
    "data":       { "<field>": "<value>|null" },
    "evidence":   { "<field>": { "status": "verified|empty|unverified", "source_span": {...}|null,
                                 "offered_value?": "...", "reason?": "..." } },
    "validation": { "outcome": "pass|partial", "unverified_fields": ["..."] }
  }
  ```
  - `score` **đã bỏ** khỏi contract (chỉ dùng `source_span` + `status`).
  - Giá trị field `unverified` **KHÔNG** nằm trong `data` (chỉ ở `evidence.offered_value` cho HITL).
- **Format axis (D):** là op-param `params_report.format` (chỉ thêm `"text"`), **không** phải `config_schema.output_format`.
- **Materialize (D):** op `report` không render bytes; executor `_materialize_report_artifacts` render bảng theo đuôi
  file và **bỏ qua** artifact `text` (`frame is None`) — text trả **inline** qua `outputs_json`.

## 6. Nguyên tắc zero-impact (bất biến toàn suite)

Khi user **chưa dùng** năng lực mới, hệ thống **bất biến**:
- Nhánh mới chỉ reachable khi có source `url`/document, agent `extractor`, hoặc `report(format="text")`.
- Đường bảng cũ (fetch tabular, report csv/xlsx) **byte-identical**; full test-suite hiện tại xanh không sửa.
- Không dependency runtime mới ngoài `trafilatura` (A, lazy import); các bump pypdf/python-docx chỉ thực hiện sau
  Context7 + regression; không drift taxonomy (`test_op_family` xanh).

## 7. Quyết định Part A đã chốt (PASS A.2 · 2026-08-20)

- JSON Schema là fetch-source SoT; backend/synthesizer/API catalog/FE derive hoặc consume contract này.
- `source=api` giữ structured HTTP→table và reject redirect; `source=url` là public document GET, manual-follow
  tối đa 3 public hop qua shared HTTP gateway, re-check SSRF/IP-pin mỗi hop, final HTTPS.
- Format registry là cửa phân loại chung; `.txt` vẫn là bảng. Parser onboarding được refactor để reuse shared
  PDF/DOCX/MD materializers; HTML dùng Trafilatura.
- DocumentEnvelope dùng DocumentRef transport riêng; upload bridge và interpreter trở thành content-aware.
- File accept bám `inputs[].accept` mà RunNew/FileDrop thật sự consume; không thêm
  `fetch.config_schema.output_format="text"`.
- Metrics phát/expose ở Temporal worker qua cluster-internal Service, không qua public API ingress.
- Per-tenant domain allowlist là extension seam tương lai, không phải acceptance MR-A.

## 8. Tham chiếu

- Steering: `.kiro/steering/rules.md` — §0 (harness-first), §3 (architecture-conformance / teams-wizard),
  §5 (infrastructure; deploy/E2E qua kind → §5.8), §8 (review-quality).
- Template spec: `docs/specs/_template.html`.
- Trạng thái review boundary mới nhất của Part A: xem **Reviewer Log · Pass 2 (2026-08-20)**;
  Part D hiện ở Pass 1.

## 9. Trạng thái thực thi Part A (DONE — 2026-08-21)

- Đã implement các lát cắt chính: fetch source `url`, content-format/document materializer
  (HTML/PDF/DOCX/Markdown), DocumentEnvelope/DocumentRef, upload bridge, content-kind gate,
  intake normalization/builder và cấu hình nguồn document trên UI.
- Root cause cuối đã sửa generic: declared <code>source=upload</code> input được bind vào runtime upload
  namespace tại shared Interpreter boundary; không hard-code session, tên file hay format.
- Automated evidence: PG-only document/upload **40/40 pass**; UI/API source regression **119/119 pass**;
  TypeScript compile, Ruff và diff hygiene pass.
- Kind E2E <code>run_420bd745401340ef</code> succeeded: PDF từ MinIO → canonical Markdown
  <code>DocumentEnvelope</code>; chỉ chạy fetch, không chạy B/C/D.
- Người dùng xác nhận thêm upload HTML/PDF và regression CSV/Excel đều thành công.
