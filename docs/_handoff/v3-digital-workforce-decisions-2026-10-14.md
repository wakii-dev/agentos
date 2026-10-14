# v3-digital-workforce — Quyết định của B (KhoiPD, CTO) ngày 2026-10-14 (vòng 3)

> Nguồn sự thật duy nhất cho lượt cập nhật tài liệu v3. Mọi agent đọc file này trước khi sửa.
> Repo: `/Users/koi/Documents/workspaces/agentos` (tách từ frt-aix-bo @4588cb94). Ngày ghi: 2026-10-14.

## 0. Bối cảnh thay đổi lớn
- v3 = **AgentOS**, repo riêng `agentos` (GitLab `frt-public-projects/aix-bo/agentos`), **không còn là nâng cấp tại chỗ AgentOps v2**.
- Đội thực thi = **AI agent thuần tuý**, song song tối đa (không còn ràng buộc "kỹ sư × tuần" con người). Năng lực đo bằng số stage/agent, không bằng headcount.

## 1. Lộ trình (OQ-board 1, OQ-38, OQ-25)
- 3 chặng của board (1 Tin cậy lần chạy · 2 Cowork · 3 Lực lượng số) **chạy SONG SONG**, không tuần tự.
- **Rename/schema mới làm ĐẦU TIÊN** (vì gây conflict), các việc khác song song ngay khi không đụng file.
- Chặng 2: **Windows + macOS cùng lúc**; **Linux trong v3 nhưng sau** (chỉ tay trình duyệt + file, không desktop automation).
- Demo BOD: chặng 1 (đề xuất board giữ). Cohort pilot ~10 kế toán FPTShop (Win + mac).

## 2. v3 là HỆ THỐNG MỚI (thay OQ-23 cutover; xoá B-P0-1)
- Deployment mới, domain AgentOS (local `agentos.test`), chạy **song song** với AgentOps v2.
- DB mới, schema đặt tên sạch từ đầu (`workers`, `skills`, `job_roles`, `runs`…) — **không `RENAME` tại chỗ**, không compat-view, không alias. ⇒ B-P0-1 (rename vs replay-DDL-mỗi-boot) và OQ-23 (cửa sổ bảo trì) **không còn**.
- **ETL v2 → v3**: job chạy lại được (idempotent), có đối soát số dòng/checksum: workflow + version, recording, KB (văn bản + chunk + FAQ), user/role/tenant, lịch sử run **90 ngày gần nhất**; run cũ hơn ở lại v2 chế độ chỉ-đọc.
- Chuyển user **dần theo bộ phận**; **tắt v2 sau khi bộ phận cuối chuyển xong + 30 ngày**.
- **API path theo resource, KHÔNG tiền tố version** (`/workers`, `/skills`, `/runs`…), không alias (OQ-29 cũ bị thay).
- Brand hạ tầng: repo mới nên đặt tên `agentos-*` cho chart/image/namespace mới là tự nhiên; env prefix chốt trong ADR-0069 (đề xuất `AGENTOS_*` cho deployment mới; ETL đọc cấu hình v2 riêng).
- Local: **dùng chung kind cluster `ho-agentops`**, thêm namespace `agentos` + `agentos-infra` (PG/Keycloak/Temporal/MinIO riêng), host `agentos.test` (cùng ingress-nginx; cách `frt-data` đang làm).

## 3. Kiến trúc đa ngôn ngữ (MỚI — ADR-0067)
| Tầng | Công nghệ |
|---|---|
| Web UI · WebView Cowork/mobile | TypeScript + React (ui-v2) |
| **BFF** | **TypeScript · Node · Fastify 5.12.7** · `openid-client` 6.8.8 — token-handler (cookie HttpOnly/Secure/SameSite; token ở server), ghép dữ liệu theo màn hình, relay SSE. **KHÔNG logic nghiệp vụ, KHÔNG gọi LLM, KHÔNG tự kiểm quyền thay core.** Cowork/mobile dùng PKCE + keychain, gọi cùng endpoint ghép bằng bearer. |
| Domain API + AI harness + Temporal worker + op/replay server | Python (giữ) |
| HTTP server core | Python + **Granian 2.8.4** (nhiều worker/pod) thay uvicorn; msgspec 0.22 / orjson 3.13 ở đường nóng; polars ưu tiên; profile `py-spy` trước khi tối ưu. Baseline đo: ~5,3 rps/pod (1 core event-loop), `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md`. |
| **Edge Gateway** | **Rust (tokio + axum)** |
| MCP gateway công ty | agentgateway (Rust) / ContextForge (Python) — ADR-0061 nhánh OSS |
| Desktop/mobile shell | Rust · Tauri 2 (CLI 2.12.2) |
| **Sidecar Python trên máy: BỎ** | Desktop automation viết Rust trong Tauri (crate `windows` UIA/COM; macOS AX). Điều khiển trình duyệt = **extension TS** (MV3, `chrome.debugger`, `chrome.downloads`) + native messaging → Tauri. |
- Không thêm Go. Backend = 3 ngôn ngữ (Python · TypeScript · Rust). Ngôn ngữ thứ 4 cần ADR + số đo.
- Luật polyglot: **contract-first** (OpenAPI + JSON Schema trong repo = SoT; codegen TS `openapi-typescript` 7.13 / Rust serde / Python pydantic; CI fail khi lệch) · guardrail ngang nhau (ruff · eslint · clippy; size budget; config tập trung; pre-commit cho cả 3) · OTel xuyên BFF→core→worker→edge; `/metrics` mọi service.
- **KHÔNG port toàn bộ sang Rust** (lý do: nghẽn đo được là event-loop/DB pool/race, không phải ngôn ngữ; Temporal Rust SDK mới GA 2026-09-23; Playwright không có binding Rust chính thức).
- Hệ quả câu 11 (máy chạy op): op Python **không** chạy trên máy (không còn sidecar Python). Máy làm: trình duyệt (extension), file (Tauri Rust, grant thư mục), desktop automation (Rust), tải/đẩy file; **op xác định chạy ở server**; "làm tối đa theo use case" = mở rộng năng lực tay của máy, không mang interpreter lên máy. Enum `edge_jobs.kind` bỏ `'op'`.

## 4. BFF token-handler (MỚI — ADR-0068)
- Lý do bảo mật đã kiểm: ui-v2 hiện lưu bearer trong `localStorage` (`services/ui-v2/src/lib/authToken.ts`, key `agentops-v2.token`) ⇒ XSS lấy được token (liên quan B-P0-5). v3: trình duyệt không bao giờ giữ access/refresh token.
- CSRF: SameSite + double-submit/Origin check. WebView Cowork không được gọi hành động duyệt (B-P0-5 vẫn áp: duyệt hiệu ứng ghi qua overlay native, có CSP).

## 5. Đăng nhập khi replay trên máy (OQ-33 — thay "clone profile")
- **KHÔNG clone profile Chrome** (Chrome 136+ chặn CDP trên profile mặc định; bản copy đổi khoá ⇒ mất cookie; App-Bound Encryption trên Windows; EDR coi là đánh cắp cookie).
- **A + B**: (B) **extension trong Chrome/Edge user đang dùng = mặc định** khi user đang làm (dùng phiên sẵn có, kể cả trang không-SSO như cổng thuế; thanh báo điều khiển hiển thị; user approve khi chạy); (A) **profile riêng do Cowork quản** (user đăng nhập từng trang 1 lần, phiên lưu lâu) cho bước chạy theo lịch khi user không mở Chrome — cùng extension cài trong profile đó (một engine).
- Tải file: `chrome.downloads` bắt file → native messaging báo path → Tauri đọc trong thư mục đã grant, hash, upload S3 presigned làm input/evidence. Upload vào form: `DOM.setFileInputFiles`.

## 6. Chế độ làm việc kiểu Claude (OQ-34 mở rộng — MỚI)
| Chế độ | L0–L1 | L2 (ghi đảo ngược được) | L3+ (không đảo ngược) |
|---|---|---|---|
| Hỏi trước | hỏi | hỏi | hỏi |
| Lập kế hoạch | chạy | trình kế hoạch, chờ OK | trình kế hoạch, chờ OK |
| Tự chạy an toàn | chạy | chạy | hỏi |
| Autonomous | chạy | chạy | hỏi — trừ khi admin tenant mở trần cho bộ phận/quy trình ⇒ chạy, **có Undo 30 s** trước khi gửi đi |
- Chế độ user chọn chỉ có hiệu lực **dưới trần policy** của admin; mọi L3+ ghi audit. Ví dụ confirm của Cổng ý định: owner-scoped, thăng tenant-wide bằng job định kỳ có re-eval; ngưỡng per-intent sau bake-off đầu.

## 7. Governance / pháp lý
- **Approver (A) cho mọi L3+, RAI checklist, DPIA, đồng thuận replay/desktop automation = KhoiPD (CTO).** DPIA ×3 (Cowork, Sổ tay, HO) vẫn làm (B đồng thuận), A = KhoiPD.
- S3 prod: FPT Cloud hoặc AWS đều được (qua `services/infra/s3_client.py`, S3-compatible).
- Ký số: có account enterprise (iOS/Android). **Còn cần kiểm**: cert Windows Authenticode (riêng) + Apple Developer ID cho notarize macOS (B kiểm) — chỉ chặn phát hành pilot, dev chạy bản chưa ký.
- `devices.manage` = **chỉ IT**. Capability `screen`/`desktop_action` = **user tự duyệt** trên máy họ. Vision fallback: hoãn.
- Kỹ năng scope `personal`: L ≤ 2 tự duyệt; L ≥ 3 cần approver (tạm).

## 8. Kỹ thuật khác
- Tenant HO: chỉ đọc/tổng hợp (`WITH CHECK` giữ home); gộp `frt` → `ho`; đọc chéo live chỉ sau khi RLS enforce thật; **admin HO = KhoiPD**.
- Decision tier (ADR-0063 giữ): readout logprob trên Gemma 4 tự host mặc định; EVAL Quyet-1.0-Medium/Large, H2O-Lightning-4B; **không dùng Jev API**. Bake-off VI không đạt ⇒ T1 off, clarify-only; gate cứng wrong_route = 0 + rbac_leak = 0 + ECE-CI. **Có GPU 80 GB**. Cần endpoint vLLM GPU (chưa có ⇒ clarify-only).
- i18n: ui-v2 đã có i18n ⇒ **làm luôn EN** trong v3 (thay "vi-only").
- Wizard "Dạy việc": ui-v2 Tier-0/1; legacy builder = Tier-2; worker cá nhân tự tạo, picker chỉ khi có quyền publish bộ phận.
- Bước máy theo lịch: chặng 2 `login_required` push + "chạy khi tôi mở máy"; hands-free chặng 3. **Mobile Tauri làm NGAY trong v3**; **FPT Chat inbound để sau** (đảo so với board).
- Redis CI/prod: **giả định đã HA** (không bắt ledger/chaos như điều kiện; chaos test vẫn nên có).
- Revoke ≤ 5 s cho WSS; long-poll ≤ 5 s + hold.
- Inside/SSC: dùng **SSO công ty riêng (khác Keycloak) — sẽ broker vào Keycloak** (identity brokering) để hệ thống công ty nhận token user; SSC cần user login qua SSO đó. Hầu hết hệ thống sẽ expose MCP thật. Spike chứng minh trước; không được ⇒ adapter REST→MCP; in-doubt ⇒ human task. Chưa có metadata SSO ⇒ Golden 2 chạy mock MCP rồi spike sau.
- Marketplace/domain pack: **khép vòng đủ trong v3** (publish → install materialize → uninstall/upgrade).
- Bỏ cột `archetype` trên `workers` (thay `job_roles.default_skill_types`).
- Tên hiển thị run = **"Ca làm"** (EN: "Shift").
- Golden ý định ≥ 300 câu: **synthetic do sub-agent độc lập sinh**, B/nghiệp vụ duyệt mẫu 30 câu.
- Rust toolchain: được cài trên máy dev (rustup stable). Máy Windows: B có sẵn nhiều máy; chặng 2 cần 1 máy có OpenSSH cho E2E từ xa.

## 9. OQ còn mở sau vòng này
- Cert Windows Authenticode + Apple Developer ID (B kiểm).
- Endpoint vLLM GPU cho bake-off decision tier.
- Metadata SSO công ty (OIDC/SAML, client, tài khoản test) + danh sách endpoint MCP/REST Inside/SSC.
- Máy Windows có OpenSSH (đến chặng 2).
