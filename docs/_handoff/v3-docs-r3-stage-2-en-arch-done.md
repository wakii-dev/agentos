# v3-docs-r3 · Stage 2 — Tài liệu kiến trúc (EN) — DONE

> Nguồn: `docs/architecture/v3-digital-workforce-architecture.html` (bản VI vòng 3) + `docs/_handoff/v3-docs-r3-stage-1-arch-done.md`
> Ngày: 2026-10-14 · Owner `KhoiPD@fpt.com` · Repo `/Users/koi/Documents/workspaces/agentos`

## 1. File đã sửa (đúng phạm vi — CHỈ 1 file)

| File | Thay đổi | Diff |
|---|---|---|
| `docs/architecture/v3-digital-workforce-architecture.en.html` | đồng bộ toàn bộ vòng 3 với bản VI (10 SVG + prose) | **+555 / −446** |

`git status --porcelain docs/architecture/` xác nhận bản VI (`...architecture.html`, 998 dòng đổi) và
`_tools/gen-v3-layer-diagrams.py` (155 dòng) **giữ nguyên diff của stage 1** — stage này không chạm.
Không tạo file tạm trong repo (script sync chạy ở `/tmp/ensync/`, đã bỏ; server tĩnh đã tắt).

## 2. Cách làm — SVG dịch nhãn, **giữ nguyên hình học**

Generator `gen-v3-layer-diagrams.py` chỉ sinh bản VI (`P` hardcode) và **không được sửa** (ngoài phạm vi).
Vì vậy bản EN sinh bằng cách **chiếu hình học VI sang EN, chỉ thay nội dung `<text>`** — đúng ý định có sẵn
trong code (`CHIP` đã khai báo cặp vi/en và `cw = max(len(vi), len(en))` để chip vừa cho cả hai thứ tiếng):

1. **Lấy từ điển VI→EN có sẵn:** ghép theo thứ tự `<text>` giữa VI@HEAD và bản EN hiện tại — cả 10 SVG khớp
   số node 1-1 ⇒ **398 cặp** tin cậy (5 chuỗi từng dịch lệch nhau giữa các SVG đã **ghim một bản canonical**).
2. **Dịch tay phần mới:** 76 chuỗi mới (A5/A6/E7, Rust, extension TS, gateway OSS, chip X-band…), giữ quy ước
   viết tắt cũ (`user PC`, `Intent GW`, `appr.`, `Pers. Notebook`) để vừa khung 172/215.
3. **Chú thích 3 sơ đồ luồng viết lại tiếng Anh** rồi `textwrap.wrap(…, 92)` + join `""` **y hệt `caption()`**
   của generator ⇒ D2a 5 dòng, D2b 5 dòng, D3 6 dòng (bottom 1208/1208/1222 ≤ `H_FLOW` 1230).
4. `fit-svg-text.py <en>` (strip rồi refit) = **bảo đảm cứng không tràn**: 52 `textLength` (VI 56).

**Kết quả hình học:** `geo(svg)` (bỏ `<text>` + `aria-label`) **byte-identical VI vs EN ở cả 10/10 SVG**;
số `<text>` từng SVG khớp tuyệt đối (85/143/165/164/165/60/46/45/40/50 = **963 = 963**).
`aria-label` của cả 10 SVG đã dịch. Tiếng Việt còn lại trong SVG **chỉ là danh từ riêng**
(`Long Châu`, `An Soát/An Phép/An Báo/An Thư/An Nhân`, `Tím`) — giống bản EN cũ, có chủ ý.

## 3. Prose đã port (map theo 6 deliverable của stage 1)

| # | Nội dung | Chỗ trong bản EN |
|---|---|---|
| (1) | 10 SVG + caption `D2` ("A1…E7", A6 BFF là cửa duy nhất của 3 kênh first-party, C4/C5 Rust, D5 OSS, E1 DB mới ∥ E7) + đoạn "Message:" (BFF · Edge Rust · extension TS · OSS gateway · SSO broker) | §2 |
| (2) | **Mục mới** "Polyglot architecture — ADR-0067": bảng 9 dòng tầng→công nghệ→lý do + 6 luật contract-first + callout "Why there is a BFF (ADR-0068)" | §2 (section mới) |
| (3) | F1 (SSO công ty broker, `POST /devices/enroll`, Edge Gateway Rust, thu hồi offline session) + note web/mobile cùng cửa BFF · F2 (outbox per-device, Tauri Rust + extension TS, **máy không chạy op**) · **F2b mới** (callout vì sao không clone profile + bảng 2 chế độ B/A + luồng 5 bước + `login_required`) · F3 (OSS gateway + note adapter/mock) · F4 (FPT Chat inbound hoãn, SSE qua BFF, `POST /mcp`) | §3 |
| (4) | **Bảng 4 chế độ** (Ask first · Plan · Safe auto-run · Autonomous) × (L0–L1 · L2 · L3+) + 4 luật (trần policy thắng, mọi L3+ audit, Undo 30 s, confirm owner-scoped + `plan_hash`) | §7 |
| (5) | Decision tier: heading + **callout "JEV = kiểu câu hỏi, không phải vendor"**, readout Gemma 4 tự host là mặc định, **không dùng Jev API**, nhãn 1 token A/B/C kèm `llm_decision.py:237–265`, gate `wrong_route=0 · rbac_leak=0 · ECE-CI`, GPU 80 GB nhưng chưa có endpoint vLLM ⇒ clarify-only, `top_logprobs` ollama unverified; bỏ số liệu JevBench vendor ở 2 dòng bảng + header bảng | §7 |
| (6) | Header `.sub` (deployment mới, repo `agentos`, song song v2, "round 3") · **callout 8 điểm vòng 3** · archetype **14 base + 3 lúc import = 17** (`test_org_chart.py:56`) · bảng delta §2 (+2 dòng **Client channels**, **Deployment**; sửa Decision tier / On-device / Outbound / Data model) · §4 (+4 dòng: Client↔BFF, BFF↔core, Extension↔shell, ETL; sửa Edge frame/Policy pack/Worker/Device/MCP/Auth) · §5 (+3 dòng BFF, ETL; sửa Keycloak/FPT Chat/model/Edge/Cowork/MCP) · §6 (AD-05 bị loại, Tauri Rust thay sidecar, chốt vòng 3, 5 điểm mở mới) · §7 (bỏ dòng `agentic` + note, "no inline path" — **ADR-0058b không tồn tại**) · §8 `/brain/*` · §9 (bước 5–7, D9 heading nói rõ D2a đánh số 17 cung ≠ 18 bước, bảng bước 1/4,5/6,7/16, acceptance gate + "no token in `localStorage`") · §10 (step 11 OSS gateway, bảng 8,11, gate 2) · §11 (`runs.initiator` + `base_schema.py:44`, `auth.py:386–399` + **realm chưa có mapper**, card path, OSS gateway) · §12 (intro 0058…0069 + sửa 0058/0059/0061/0063/0064/0065/0066 + **thêm 0067/0068/0069**) · footer (nguồn quyết định vòng 3 + board review) | toàn tài liệu |
| — | **Sửa thêm 1 lỗi sót của bản EN cũ:** node `"11 · Ghi ticket (b5)"` (chưa dịch) → `"11 · Write the ticket (b5)"` | §10 |

**Path:** 0 hit `/v3/…`, `/v1/…`, `routes_v3_` (khớp VI = 0). `BFF` **38 = 38**. `mermaid` 0. `Electron` 2 = 2.
10/10 chỗ "sidecar" trong ngữ cảnh **No/no longer/AVOID**; 9 chỗ "Kong" đều là *Kong OSS không đủ* /
*Kong Enterprise = AVOID* / *behind Kong (AD-10)* — khớp bản VI.

## 4. Exit gate — đã chạy

| Gate | Lệnh / cách đo | Kết quả |
|---|---|---|
| **HTMLParser ok** | `HTMLParser` + stack đóng/mở (cả 2 file) | **errors=0, unclosed=0** cả VI và EN |
| **số `<svg` bằng nhau** | `count("<svg")` | **VI=10 · EN=10 — EQUAL ✅** |
| **số `<h2` bằng nhau** | `count("<h2")` | **VI=12 · EN=12 — EQUAL ✅** |
| Parity thêm (không bắt buộc) | `<h3>` 46=46 · `section.card` 15=15 · `<table>` 14=14 · `<tr>` 120=120 · `<text>` 963=963 | khớp hết |
| Hình học SVG | so `geo()` bỏ text/aria từng SVG | **10/10 byte-identical** |
| **Chữ không tràn khung** | `getBBox()` trong Chromium, 10 SVG / **963 `<text>`** | **overflow = 0 · ngoài viewBox = 0 · fill hardcode = 0** (52 `textLength`) |
| Caption trong khung | `bottom ≤ H_FLOW=1230` | 1208 · 1208 · 1222 ✅ (assert fail-loud trong script sync) |
| Nội dung mới render | DOM check | A6 BFF ×5 · E7 (parallel) ×4 · "NO Python sidecar" ×4 · OSS MCP gateway ×5 · Company SSO ×4 · **0 nhãn VI sót**; 10 mục prose mới đều có |
| Anchor | href `#…` không có id tương ứng | **none** |
| `polish-doc.py` (idempotent) | chạy trên bản EN | `tables wrapped: 0` (không có bảng mồ côi mới) |
| Secret/PII | `bash scripts/secret-scan.sh <en>` | **CLEAN — BLOCK=0 WARN=0** |

## 5. Điểm còn lại / nợ

1. **§4 (card bảng hợp đồng biên) tràn ngang 29 px ở viewport 1280** — **bản VI cũng tràn 24 px**, cùng một
   nguyên nhân có sẵn: `table-layout: auto` + token `<code>` dài không ngắt được
   (`workflow_versions.definition.steps[].placement` 304 px, `specs/schemas/placement.schema.json` 257 px).
   Tổng min-width các cột (~803 px) **vẫn nhỏ hơn** chỗ trống (983 px) ⇒ chỉ là cách chia max-content của
   bảng auto, không phải chữ tràn khung. **Không sửa trong stage này** (sẽ phải thêm `<wbr>` — kỹ thuật
   *chưa* dùng ở cả 2 file ⇒ lệch bản sinh + ngoài phạm vi, §13.1 quy tắc 6). Cách dứt điểm đề xuất: cho
   `polish-doc.py` chèn `<wbr>` sau `/` và `.` cho token `<code>` > ~30 ký tự, **áp cho CẢ VI + EN** rồi đo lại
   (kỳ vọng về 0 cho cả hai). Nên ghi 1 dòng ledger `P3/Open` khi mở `docs/techdebt/TECHDEBT.md`.
2. **Generator vẫn chỉ sinh VI.** Lần sau sơ đồ đổi, bản EN lại phải chiếu tay. Đề xuất (ngoài phạm vi):
   thêm `--lang en` + bảng `NEW/PIN/CAPTIONS/ARIA` vào `gen-v3-layer-diagrams.py` để một lệnh sinh cả 2 bản.
   Bảng dịch đã dùng ở stage này nằm trong handoff git log của stage (dict 398 cặp dựng lại được bằng cách
   ghép `<text>` theo thứ tự giữa 2 bản).
3. **SDD bản EN/VI** (`docs/design/v3-digital-workforce-sdd*.html`) và các sơ đồ v2 khác
   (`agentops-system-architecture.html`) **chưa** có BFF/polyglot — stage khác.
4. **Chưa commit** (stage chỉ sửa file). Khi commit: nhánh feature tách từ `ci`, scan lại `@{u}..HEAD`.
