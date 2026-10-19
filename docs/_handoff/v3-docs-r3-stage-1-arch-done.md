# v3-docs-r3 · Stage 1 — Tài liệu kiến trúc (VI) — DONE

> Nguồn sự thật: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` (quyết định B vòng 3)
> + `docs/architecture/v3-digital-workforce-board-review.html` §8 "Danh sách sửa sự thật" (các dòng thuộc tài liệu kiến trúc).
> Ngày: 2026-10-14 · Owner `KhoiPD@fpt.com` · Repo `/Users/koi/Documents/workspaces/agentos`

## 1. File đã sửa (chỉ 2 file, đúng phạm vi stage)

| File | Thay đổi | Diff |
|---|---|---|
| `docs/architecture/v3-digital-workforce-architecture.html` | nội dung + 5 sơ đồ sinh lại | +~650 / −~515 |
| `docs/architecture/_tools/gen-v3-layer-diagrams.py` | layout mới (A5/A6/E7, Rust, gateway OSS), height theo sơ đồ, assert chống tràn caption | ~155 dòng |

Không chạm spec / SDD / ADR / code (các stage khác chạy song song).

## 2. Deliverables

### (1) Sơ đồ tầng · tích hợp — sinh từ script, inline SVG dùng CSS var (0 mermaid, 0 ASCII)

Bố cục dùng chung cho **D2 · D2a · D2b · D3** (và D1 hierarchy) đổi như sau:

- **L0 giờ 2 hàng:** hàng 1 = 5 kênh trên lưới 5 cột (w=172): `A1` RAI Cowork (Tauri 2 Rust + ext TS) · `A2` Portal web (ui-v2 TS/React) · **`A5` Mobile (Tauri)** mới · `A3` FPT Chat ("nhận: hoãn sau v3") · `A4` Agent ngoài. Hàng 2 = **`A6` BFF (Node · Fastify)** mới, băng rộng 536 **chỉ nằm dưới A1/A2/A5** — chừa kênh dọc trống cho A3/A4 đi thẳng xuống L1 (đúng sự thật: 2 kênh này **không** qua BFF).
- `C4` → **Edge Gateway (Rust)** "tokio + axum · WSS /edge".
- `C5` → **Local Runtime (Rust)** "Tauri: file · desktop UIA/AX" + **"KHÔNG sidecar Python"**; `C7` → "Trình duyệt · file" + "Extension TS MV3 · CDP" + "phiên user (B) / profile (A)".
- `C1` desc → "op xác định chỉ ở server" (enum `edge_jobs.kind` bỏ `'op'`).
- `D5` → **MCP gateway OSS** (ContextForge (Py) / agentgateway (Rust) · auth Keycloak) thay "Kong →".
- `E1` → "PostgreSQL AgentOS · DB mới · schema sạch (workers · skills · runs)"; **`E7` AgentOps v2 (song song)** mới + cung **ETL một chiều E7 → E1** trong D2b.
- Băng xuyên suốt `X1` thêm chip **"SSO công ty → broker"** + "BFF cookie"; `X2` đổi "OTel trace_id" → **"OTel BFF→edge"**.
- Luồng cập nhật: **USE 17 cung** (thêm A1→A6, A6→B1, B8→A6, A6→A1), **DATA 16 cung** (C2→A6 vì Portal nằm sau BFF; thêm E7→E1 ETL), **INT 16 cung** (thêm A1→A6, A5→A6, A6→B2).
- `D7` (vẽ tay) thêm **hộp A6 BFF** vào khoảng trống phải + mũi tên vào S0; đổi "S3 · T1 Decision (Jev)" → **"S3 · T1 Decision (readout)"**, "Choice(A/B/C)", "Gemma 4 tự host".
- Khung canvas: `H=1150` cho D2, `H_FLOW=1230` cho 3 luồng; `caption()` có **assert fail-loud** nếu chú thích vượt khung (lỗi tràn chữ cũ không thể tái diễn âm thầm).

### (2) Mục mới "Kiến trúc đa ngôn ngữ (polyglot) — ADR-0067"
Card riêng trong §2: bảng **tầng → công nghệ → lý do (ràng buộc đo được)** 9 dòng (UI TS/React · BFF Fastify 5.12.7 + openid-client 6.8.8 · Python core · Granian 2.8.4 + msgspec/orjson/polars · Edge Gateway Rust tokio+axum · MCP gateway OSS · Tauri 2 CLI 2.12.2 · extension MV3 · "không thêm ngôn ngữ thứ 4") + **6 luật polyglot** (contract-first OpenAPI/JSON Schema + codegen 3 phía + `make contracts-check` diff = 0 theo spec R-38 · guardrail ruff/eslint/clippy ngang nhau · OTel BFF→core→worker→edge + `/metrics` mọi service · biên ngôn ngữ = biên hợp đồng có contract test 2 phía · KHÔNG port hết sang Rust kèm lý do · EN+VI ngay) + callout **vì sao có BFF (ADR-0068)** với bằng chứng `services/ui-v2/src/lib/authToken.ts` key `agentops-v2.token`.

### (3) Luồng F liên quan máy user
- **F1**: SSO công ty **broker** vào Keycloak; `POST /devices/enroll` (bỏ `/v3`); Edge Gateway (Rust); thu hồi thêm offline session Keycloak; ghi chú web/mobile cùng cửa BFF.
- **F2**: Local Runtime (Tauri Rust) + extension TS + outbox per-device; ghi rõ **máy không chạy op**.
- **F2b (mới)**: "Đăng nhập và tải file trên máy user (thay clone profile — OQ-33)" = callout lý do không clone profile (Chrome 136+ chặn CDP, App-Bound Encryption, EDR) + **bảng chế độ (B) mặc định / (A) profile riêng theo lịch** + luồng 5 bước `chrome.debugger` → `chrome.downloads` → native messaging → Tauri đọc trong grant + hash → presigned S3 → `DOM.setFileInputFiles`; `login_required` + "chạy khi tôi mở máy" ở chặng 2.
- **F3/F4**: `tools/call` qua MCP gateway OSS; FPT Chat inbound **hoãn sau v3**; `POST /mcp` (bỏ `/v1`).

### (4) Bốn chế độ làm việc trong §7
Bảng 4×3 (Hỏi trước · Lập kế hoạch · Tự chạy an toàn · Autonomous) × (L0–L1 · L2 · L3+) + 4 luật: **trần policy thắng lựa chọn user**, mọi L3+ ghi audit, **Undo 30 s** bắt buộc với L3+ tự chạy, confirm **owner-scoped kèm `plan_hash`** (thăng tenant-wide chỉ qua job re-eval).

### (5) §7 decision tier
Giữ **readout logprob trên Gemma 4 tự host** làm mặc định; nêu rõ **KHÔNG dùng Jev API** (ADR-0057); Quyet-1.0-Medium/Large + H2O-Lightning-4B chỉ **EVAL**; **nhãn ký hiệu một token A/B/C** kèm bằng chứng `llm_decision.py::label_probabilities` (dòng 237–265) bỏ phiếu theo *prefix token đầu* ⇒ nhãn thô nhiều token hoà/gán sai; gate cứng **wrong_route = 0 · rbac_leak = 0 · ECE-CI**, không đạt ⇒ T1 off clarify-only; có **GPU 80 GB** nhưng **chưa có endpoint vLLM** ⇒ T1 clarify-only, `top_logprobs` ollama còn unverified.

### (6) Đồng bộ các chỗ còn lệch
`sidecar Python` (11 chỗ, **tất cả** trong ngữ cảnh bỏ/không/AVOID) · `Electron` (chỉ còn "thay Electron" + AVOID) · PyInstaller (0 hit) · "rename tại chỗ" → **DB mới, không `RENAME`** + bảng delta thêm 2 dòng (Kênh client · Triển khai) · FPT Chat inbound hoãn · EN+VI (bỏ vi-only) · callout "Cập nhật vòng 3" 8 điểm ngay đầu tài liệu.
**Board review §8 đã áp:** dòng 10 (archetype **14 base + 3 lúc import = 17**, kèm `test_org_chart.py:56`), dòng 11 (nhãn 1 token), dòng 15 (**xoá ADR-0058b** không tồn tại + OQ-17), dòng 18 (một mô hình đăng nhập), dòng 19 (`kind` bỏ `'op'`, một schema), dòng 32 (`runs.initiator` thay `requested_by`, kèm `base_schema.py:44`), dòng 8 (claim `agent_id` đọc được ở `auth.py:386–399` **nhưng realm chưa có mapper** — 0 hit `infra/keycloak/`).
**Path:** mọi `/v3/…`, `/v1/mcp` → theo resource (`/workers`, `/runs`, `/devices`, `/brain/*`, `/mcp`); 0 hit `routes_v3_`.
**ADR §12:** sửa 0058/0059/0061/0063/0064/0066 + thêm **0067/0068/0069** (3 file ADR vừa được stage ADR tạo thật — đã trỏ đúng tên file, Status Proposed).

## 3. Exit gate — đã chạy

| Gate | Lệnh | Kết quả |
|---|---|---|
| HTML parse + lồng thẻ | `HTMLParser` + kiểm stack đóng/mở | **ok**, 0 lỗi, 0 thẻ chưa đóng |
| Không mermaid | `grep -c mermaid` | **0** |
| sidecar Python | `grep -o -i '.\{0,18\}sidecar python'` | **11/11** trong ngữ cảnh "Bỏ / không / KHÔNG / AVOID" |
| BFF | `grep -c 'BFF'` | **38** (≥ 3) |
| Sinh sơ đồ | `python3 -I docs/architecture/_tools/gen-v3-layer-diagrams.py` | `ok 10 collisions: []` (0 cung đường cắt hộp) |
| Chữ không tràn khung | đo `getBBox()` trong Chromium trên **10 SVG / 963 `<text>`** | **overflow = 0**, box overlap = 0, path ngoài viewBox = 0, fill hardcode = 0 |
| Tràn ngang khung thẻ | so `scrollWidth`/`clientWidth` từng `section.card` tại 1280 px, bản trước vs bản sau | §4: **71 → 24 px** (tốt hơn bản trước); §12: bản trước 0 → thêm nội dung thành 92 px → rút gọn token dài **về 0**; các card khác 0 |
| Secret/PII | `bash scripts/secret-scan.sh <2 file>` | **CLEAN** (BLOCK=0 WARN=0) |

## 4. Việc còn lại (ngoài phạm vi stage này)

1. **Bản EN `v3-digital-workforce-architecture.en.html` chưa đồng bộ** — cần port đúng các mục trên (tài liệu VI ghi rõ "bản EN đồng bộ tay"). **Ưu tiên 1** cho stage kế.
2. SDD `docs/design/v3-digital-workforce-sdd.html`: áp board §8 dòng 1–7, 12–14, 16–31, 33–36 (stage khác).
3. `docs/architecture/agentops-system-architecture.html` và các sơ đồ v2 khác **chưa** phản ánh BFF/polyglot — cân nhắc khi v3 lên nhánh chính.
4. Chưa commit (stage chỉ sửa file theo yêu cầu). Khi commit: nhánh feature tách từ `ci`, scan lại `@{u}..HEAD`.
