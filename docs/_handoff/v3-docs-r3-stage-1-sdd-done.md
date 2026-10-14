# v3-docs-r3 · Stage 1 (SDD tiếng Việt) — DONE

> Ngày: 2026-10-14 · Owner: KhoiPD@fpt.com · Vòng 3
> **SoT quyết định (ưu tiên tuyệt đối):** `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md`
> **Nguồn finding:** `docs/architecture/v3-digital-workforce-board-review.html` (P0 B-P0-2…7, P1, §8 "Danh sách sửa sự thật" 40 dòng)
> **Stage EN đọc file này** để đồng bộ `docs/design/v3-digital-workforce-sdd.en.html` (bản EN hiện **chưa** đồng bộ — đã ghi cảnh báo ở đầu bản VI).

## 1. File đã đổi (đúng 1 file theo FILES TO WRITE)

| File | Trạng thái |
|---|---|
| `docs/design/v3-digital-workforce-sdd.html` | sửa — `git diff --stat`: **+1556 / −719**, 2335 → **3173 dòng**, 384 KB |

Không chạm file nào khác. (`git status` cho thấy spec/architecture/board/ADR do **stage khác** sửa song song — không phải stage này.)

## 2. Chương đã sửa / mục mới

| Chương | Thay đổi chính |
|---|---|
| **Đầu tài liệu** | Sub-header ghi SoT + board review + ADR 0058–0066 **+ 0067/0068/0069**; "Cách đọc" thêm 3 luật (v3 = hệ thống mới; hợp đồng về `contracts/`; thứ tự ưu tiên khi tài liệu mâu thuẫn). **Mục lục cập nhật 11 chương** (thêm ch.11). Cảnh báo bản EN chưa đồng bộ. |
| **ch1** | §1.9 **viết lại**: bỏ mọi `ALTER TABLE` vá bảng v2 + bỏ `DROP CONSTRAINT IF EXISTS workflows_status_check` (tên không tồn tại) + **bỏ MV `workflow_usage`** → bảng "luật vòng đời" trỏ ch.2.3 (fact-fix #1/#2/#3). §1.12 lệnh test PG-only + `${PGUSER}:${PGPASSWORD}` + Playwright project mới (fact-fix #33). §1.13 chốt OQ-20 (marketplace đủ vòng trong v3), OQ-21 (personal L≤2), "Ca làm"/Shift. |
| **ch2** | **Viết lại toàn chương** (R-0/R-1/**R-2b**/R-3/R-3b/R-19/**R-30**): 2.1 v3 là hệ thống mới ⇒ **bỏ RENAME tại chỗ + guard `to_regclass` + compat-view + alias**, B-P0-1 và OQ-23 hết hiệu lực · 2.2 hiện trạng v2 = **nguồn ETL** (14 base/17 runtime; `departments.slug` PK global; không có mapper `agent_id`; `chk_workflows_status('draft','active','archived')`; bảng là `ai_invocations`) · **2.3 schema v3 sạch** (`org_units`, `job_roles`, `workers` **không cột `archetype`**, `worker_capabilities`, `worker_invocations`+`tenant_id`, `skill_types`, `skills`, `skill_versions`, `skill_recordings(+versions)`, `workflows`, `workflow_versions` + `UNIQUE(workflow_id,version)` + **trigger bất biến**, `workflow_schedules`, **`runs`/`run_steps` typed một chủ** (B-P1-06), `issues`, `upgrade_proposals`) với **CHECK có tên `chk_*` và đủ trạng thái** (B-P0-2, gồm `degraded`, `deprecated`) + `status_vocab.py` + partition/retention · 2.4 danh pháp code v3 + **claim `worker_id` là mapper MỚI** (B-P1-05) + OTel `worker.*` + dashboard mới · **2.5 ETL v2→v3** (bảng nguồn→đích, khoá idempotent, `etl_id_map`, đối soát count+checksum exit≠0, **run 90 ngày**, chuyển **theo bộ phận**, v2 **chỉ-đọc**, **tắt +30 ngày**) · 2.6 API theo resource không tiền tố version · 2.7 wizard trên ui-v2 (fact-fix #36: `DraftState`/`OpChainEditorCore` chỉ có ở legacy) · 2.8–2.10 files/gates/rủi ro. |
| **ch3** | **B-P0-3**: readout dùng **ký hiệu 1 token A/B/C** + assert tokenizer vLLM `/tokenize` + `symbol_map` map ngược trong code + báo `position_bias` (§3.4 viết lại, §3.5 S3 sửa). **Mục mới §3.6 "Bốn chế độ làm việc"**: ma trận 4 chế độ × L0-L1/L2/L3+, `effective_mode = min(user, trần policy)`, DDL `work_mode_pref` + `work_mode_policy`, **Undo 30 s là bước deterministic trong workflow** (không timer client), test ma trận. **Confirm owner-scoped** (§3.5 S7 + 3.6): ví dụ `confirmed` luôn `owner_sub`, thăng tenant-wide bằng job định kỳ có re-eval + cap. Schema `intent_example` **tạo sạch** (bỏ `to_regclass`/RENAME). **Bỏ `kind=agentic`** (fact-fix #14, §3.1/3.4/3.8). Calibration fit **raw mass**, ECE gate **held-out + CI**, "CI-vLLM only" (fact-fix #12/#13). Renumber 3.6→3.11; `/v3/chat` → `/chat`. §3.11 rủi ro: **chưa có endpoint vLLM ⇒ T1 OFF, clarify-only**; gate cứng `wrong_route=0`/`rbac_leak=0`. |
| **ch4** | **Viết lại toàn chương** (R-4/R-8/R-8b/R-9/**R-33**/**R-36**): **Tauri 2 shell (Rust)** + **desktop automation Rust** (crate `windows` UIA/COM; macOS AX; Linux không có) + **extension TS MV3** (`chrome.debugger`, `chrome.downloads`, `chrome.runtime.connectNative`, `DOM.setFileInputFiles`) dùng cho **cả chế độ B (Chrome/Edge của user — mặc định) và A (profile riêng Cowork — theo lịch)**; **BỎ sidecar Python/PyInstaller/clone profile**; tải file → host Rust đọc trong **grant** → SHA-256 → PUT presigned → server validate; **B-P0-5**: xoá `approve_task`/`run_taught_action` khỏi IPC, duyệt bằng **cửa sổ native** riêng capability, CSP + `withGlobalTauri=false`; 4.10 **mobile Tauri (UI mode) ngay trong v3**; cổng **replay hash parity** thay cho "cùng một hàm". |
| **ch5** | **Edge Gateway viết Rust (tokio + axum)**; **outbox per-device + PUBLISH wake** thay Redis Stream consumer-group (fact-fix #22/B-P1-19); long-poll cũng ghim theo device (sửa B-P1-20); **credential EdDSA `AGENTOS_EDGE_SIGNING_KEY`** thay HS256 vault key (fact-fix #21); **revoke ≤ 5 s + revoke offline session Keycloak** (fact-fix #23); `edge_jobs.kind` **bỏ `'op'`**, `seq_last` **BIGINT** (fact-fix #39), constraint có tên; **một schema `edge_job.schema.json`** (B-P1-03, bỏ `brain_sync`) và **một schema `policy_pack.schema.json`** (B-P1-04); device ghi **cột typed** `run_steps.device_id/edge_job_id`; chart `agentos-edge-gateway` + env `AGENTOS_*`; 5.8 sequence, 5.10–5.12 cập nhật. |
| **ch7** | **B-P0-4**: confirmation ràng buộc **`plan_hash = sha256(tool, canonical_json(args))`** + cùng tenant + TTL ≤ 15 phút + **chống TOCTOU bằng UPDATE có điều kiện** (`consumed_at IS NULL AND plan_hash = %s RETURNING`); **RFC 9728 ở gốc origin** + path ingress không strip (fact-fix #28); **Kong OSS `jwt` không JWKS/`aud`, OIDC là Enterprise** ⇒ Kong chỉ route/rate-limit (fact-fix #26); **SSO công ty broker vào Keycloak** (B §8) + `token_strategy: user` = `unverified` (fact-fix #27) + Golden 2 chạy mock MCP; `claims.worker_id`; path `/mcp`, `/tools` (bỏ `/v1/`). |
| **ch8** | **Tenant HO chỉ đọc/tổng hợp**, `action IN ('read','aggregate')` (bỏ `delegate` khỏi v3), **ghi luôn ở home (`WITH CHECK`)**, **admin HO = KhoiPD**, **gộp `frt`→`ho`** (hết OQ); **sửa sự thật RLS** (fact-fix #31: app là owner, 0 `FORCE ROW LEVEL SECURITY`, `rls.py` nuốt exception) ⇒ đọc chéo **live** chỉ sau khi RLS enforce thật, trước đó dùng job tổng hợp; `cross_tenant_access_log.created_at` + `push_config TEXT + kid` (fact-fix #39); task state dẫn từ **nguồn bền/outbox** không subscribe SSE trong pod API (fact-fix #29); **activity chỉ policy/chain/budget + `create_run`, workflow start child, budget = `execution_timeout`** (fact-fix #30); `initiator` / `ai_invocations` / `worker:<id>` (fact-fix #32, B-P1-05); card route `/workforce/workers/{worker_id}/card`. |
| **ch9** | 9.1 nguyên tắc theo **extension MV3 + host Rust**, Windows **và** macOS cùng lúc, Playwright project phải khai trong `playwright.config.ts` (fact-fix #33), **parity là điều kiện golden 1 xanh**; 9.2 bước 4–5 (overlay native + CDP + grant, 0 tiến trình Python trên máy), path `/workflows/{id}/run`; lệnh `npx playwright test`; **9.5 eval**: golden ý định **≥ 300 câu synthetic do sub-agent độc lập**, B/nghiệp vụ duyệt mẫu 30 câu, held-out ≥ 120; bake-off decision **chỉ khi có endpoint vLLM GPU**, chưa có ⇒ clarify-only; không API trả phí ngoài. |
| **ch10** | **Viết lại**: đội = **AI agent** (không "kỹ sư × tuần"); **S0 barrier (schema + danh pháp) rồi 3 chặng SONG SONG**; **cổng vào chặng 2 = spike Tauri+Rust+extension trên 3 máy Windows image FRT + 1 macOS dưới AV/EDR/GPO + proxy thật** (B-P0-7); bảng 10 gói với **file đánh dấu mới/có** (fact-fix #34) + exit gate bằng lệnh; **§10.3 mới — 8 số đo sản phẩm (R-29) có baseline/target + mốc M0–M3 định nghĩa bằng cổng** (B-P0-6) + dashboard outcomes; 10.4 cổng chất lượng (gồm guardrail 3 ngôn ngữ, approver KhoiPD, DPIA ×3); 10.5 rủi ro chương trình. |
| **ch11 (MỚI)** | **Kiến trúc đa ngôn ngữ & BFF** (R-31/R-37/R-38 · ADR-0067/0068/0069): 11.1 **bản đồ tầng→công nghệ bằng inline SVG dùng CSS var** + bảng lý do (không mermaid/ASCII) · 11.2 **BFF Fastify 5.12.7 + `openid-client` 6.8.8** token-handler (cookie HttpOnly/Secure/SameSite, CSRF double-submit + Origin, phiên Redis, **không nghiệp vụ / không LLM / không tự kiểm quyền**, relay SSE; web = cookie, Cowork/mobile = bearer cùng endpoint) · 11.3 **contract-first** `contracts/` → codegen TS (`openapi-typescript` 7.13.0) / Rust serde / Python pydantic + `scripts/codegen/check.sh` **CI đỏ khi lệch** · 11.4 **Granian + msgspec/orjson/polars** với baseline **5,3 rps/pod** và mục tiêu **≥ 15 rps/pod**, py-spy trước khi tối ưu · 11.5 **guardrail ngang nhau 3 ngôn ngữ** · 11.6 **OTel xuyên tầng** + `/metrics` mọi service · 11.7 files/gates/rủi ro (gồm rủi ro "BFF phình thành core thứ hai"). |
| **ch6** | Chỉ sửa định danh cho nhất quán: `/v3/brain/*` → `/brain/*`, `routes_v3_brain.py` → `routes_brain.py`; thêm **fact-fix #24**: `redactor.py:353-355` hôm nay **fail-open** (tự tắt NER ở lỗi đầu) ⇒ v3 phải raise + metric + test đỏ-khi-gỡ. |

## 3. P0 / fact-fix đã áp trong SDD

| ID | Áp ở đâu |
|---|---|
| **B-P0-1** | Hết hiệu lực — ch2.1 (không rename, DB mới). OQ-23 cũng hết. |
| **B-P0-2** | ch2.3 (CHECK có tên `chk_*`, đủ trạng thái, `status_vocab.py`), ch1.9, ch5.3. |
| **B-P0-3** | ch3.4 + ch3.5 S3 (ký hiệu 1 token, assert tokenizer, `symbol_map`, position-bias), ngưỡng ở ch3.10. |
| **B-P0-4** | ch7.3 (`plan_hash` + TTL + 1-lần + TOCTOU UPDATE có điều kiện), `plan_hash` trong `JobPlan` (ch3.4), Undo dùng cùng key (ch3.6). |
| **B-P0-5** | ch4.3 (xoá IPC duyệt), ch4.7 (overlay native + CSP + capability per-window + `withGlobalTauri=false`), ch4.12 test, ch11.2 (token không ở `localStorage`). |
| **B-P0-6** | ch10.3 (8 số đo + baseline + target + M0–M3 + dashboard). |
| **B-P0-7** | ch10.2 (spike = **cổng vào** chặng 2), ch4.13, ch5.12. |
| **B-P1-03/04/05/06/19/20/22/23/30/42** | ch5.3/5.6 (một schema frame; outbox; long-poll; EdDSA; revoke Keycloak), ch2.3 (run typed), ch2.4 (claim mới), ch3.5/3.6 (owner-scoped), ch2.7 (ui-v2). |
| **Fact-fix §8** | #1 #2 #3 #4 #5 #6 #7 #8 #9 #10 #11 #12 #13 #14 #16 #17 #18 #19 #20 #21 #22 #23 #24 #25 #26 #27 #28 #29 #30 #31 #32 #33 #34 #35 #36 #39 #40 — **đã áp**. #15 #37 #38 thuộc kiến trúc/ADR (ngoài file này). |

## 4. Exit gate — kết quả thật

```
GATE 1 — HTMLParser:  parse=OK  start_tags=7365  bytes≈384 KB  unclosed=[]  mismatch=[]
GATE 2 — grep -n 'mermaid':  (rỗng) OK
GATE 3 — grep -c -i 'pyinstaller': 2  → cả 2 ở ngữ cảnh BỎ:
          "§3 — BỎ sidecar Python trên máy. Không PyInstaller…"
          "Không còn: services/edge_worker/** (sidecar Python), edge_worker.spec (PyInstaller)…"
GATE 4 — grep to_regclass: 3 hit, KHÔNG hit nào là thiết kế hiện hành:
          ch2.1 "bỏ guard to_regclass('workers') IS NULL"
          ch2.9 cổng: grep -rn "to_regclass" …/agentos_core.py | wc -l   # = 0
          ch3.3 "không to_regclass, không ALTER … RENAME"
GATE 5 — bash scripts/secret-scan.sh docs/design/v3-digital-workforce-sdd.html
          BLOCK=0  WARN=0  INFO=6  → CLEAN   (6 INFO = DB-URL mẫu dạng ${PGUSER}:${PGPASSWORD})
BONUS  — render thật (http.server + Chromium): 11 chương, 11 link mục lục đều resolve,
          3 SVG (982x295 / 982x440 / 982x634), 0 rect zero-width, 0 text ra ngoài viewBox,
          113 h3 · 59 bảng · 46 pre · không overflow ngang ở body; console chỉ 404 favicon.
git diff --stat: 1 file changed, 1556 insertions(+), 719 deletions(-)
```

## 5. Hợp đồng / quyết định stage sau phải tôn trọng

1. **API theo resource, không tiền tố version**: `/workers` `/skills` `/skill-types` `/workforce/org-chart` `/devices` `/runs/inputs/presign` `/chat` `/brain` `/mcp` `/tools` `/edge/connect`; well-known RFC 9728 ở **gốc origin**.
2. **Một chủ sở hữu DDL cho lực lượng số + ca làm**: `services/runtime/migrations/agentos_core.py` (ch2.3). Chương khác **không** `ALTER` lại `runs`/`run_steps`/`workflows`.
3. **Một schema mỗi hợp đồng biên** trong `contracts/`: `edge_job`, `policy_pack`, `evidence_manifest`, `native_msg`, `job_plan`, `decision` — type Rust/TS/Python **sinh**, không viết tay.
4. **`edge_jobs.kind` không có `'op'`**; máy không chạy interpreter.
5. **Credential/policy pack = EdDSA `AGENTOS_EDGE_SIGNING_KEY`**; không lan HMAC kiểu `_ws_ticket.py`.
6. **T1 OFF ⇒ clarify-only** tới khi có endpoint vLLM GPU.
7. **HO chỉ đọc/tổng hợp**, admin = KhoiPD; đọc chéo live chỉ sau khi RLS enforce thật.
8. **Env `AGENTOS_*`**, ETL nguồn v2 dùng `AGENTOS_ETL_SOURCE_*` (theo ADR-0069).

## 6. Việc còn lại (không thuộc stage này)

- **Bản EN `docs/design/v3-digital-workforce-sdd.en.html` chưa đồng bộ** — cần một stage dịch sau khi B duyệt bản VI (đã ghi cảnh báo ở đầu tài liệu).
- Version `Granian 2.8.4 / msgspec 0.22 / orjson 3.13` ghi **`unverified`** trong ch11 (pip index trên máy dev trả 2.5.7 / 0.20.0 / 3.11.5) ⇒ pin lúc cài + verify lại trên index CI.
- Crate macOS AX cụ thể, kênh phân phối extension, cert Authenticode/Developer ID: điểm mở đã ghi trong ch4.13 / ch10.5 (OQ-39…OQ-42 ở spec).
- Chưa commit (theo rules §1 bước 9: commit ở stage cuối sau senior review + scan).
