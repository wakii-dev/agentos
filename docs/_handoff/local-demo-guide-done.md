# local-demo-guide — HANDOFF (DONE)

> Việc 6, B duyệt **2026-10-19**: kịch bản demo cho team trên cụm kind local — seed dữ liệu + trang hướng dẫn
> “user nào, bấm gì, thấy gì” cho các use case đang chạy được.
> Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `feat/local-e2e-demo-cowork` · **KHÔNG commit, KHÔNG push**.
> Luật áp dụng: `.kiro/steering/rules.md` §9 (scan trước commit) · §12 (mọi fact phải kiểm) · §13.1 (slug/tên file
> tiếng Anh, đọc trước khi viết, canonical path) · §13.3 (quy trình khi gặp lỗi).

---

## 1. Deliverables — scope ✅/❌

| ID | Deliverable | Trạng thái |
|---|---|---|
| D-1 | `docs/demo/agentos-v3-local-demo.md` — hướng dẫn demo (467 dòng) | ✅ |
| D-2 | `docs/demo/agentos-v3-local-demo.html` — bản HTML tự đứng, inline CSS, light/dark, **1 sơ đồ inline SVG**, không mermaid (842 dòng) | ✅ |
| D-3 | `scripts/demo/seed_v3_demo.py` — seed idempotent, **chỉ API qua ingress**, dữ liệu tổng hợp (425 dòng, budget 500) | ✅ |
| D-4 | `docs/demo/samples/bank-statement.csv` + `accounting-ledger.csv` — file mẫu tổng hợp **do D-3 sinh** | ✅ |
| D-5 | File handoff này | ✅ |

**Không chạm** (theo giao kèo): `scripts/e2e-local.sh`, `Makefile`, `README.md`, `apps/**`.
`git status --porcelain docs/demo scripts/demo` → chỉ 2 thư mục mới (`?? docs/demo/`, `?? scripts/demo/`).

## 2. Files đã tạo

```
docs/demo/agentos-v3-local-demo.md           467 dòng   mới
docs/demo/agentos-v3-local-demo.html         842 dòng   mới
docs/demo/samples/bank-statement.csv         289 B      mới (sinh bởi seed)
docs/demo/samples/accounting-ledger.csv      164 B      mới (sinh bởi seed)
scripts/demo/seed_v3_demo.py                 425 dòng   mới
docs/_handoff/local-demo-guide-done.md       —          mới (file này)
```

Tên file/thư mục **tiếng Anh ASCII kebab-case** (§13.1): `agentos-v3-local-demo`, `bank-statement`,
`accounting-ledger`, `seed_v3_demo.py` (snake_case theo khuôn các script Python khác trong `scripts/`).
Nội dung hiển thị là tiếng Việt; tên cột trong CSV (`so_tien`, `ngay_ghi`…) là **dữ liệu**, không phải path.

## 3. §13.1 — đọc trước khi viết · khuôn · canonical path · hợp đồng ở biên

| Mục | Nội dung |
|---|---|
| **Vị trí harness** | Tooling vận hành (ops/demo), không phải code sản phẩm. Nó **đi qua** cửa API của harness, không mở đường mới. |
| **Khuôn transport** | `scripts/e2e/teach_byot_e2e.py` — HTTPS tới ingress + ghim `agentos.test` về loopback bằng `socket.getaddrinfo` + `ssl._create_unverified_context()` + ROPC `POST /auth/login`. Copy đúng khuôn đó, **không** tự dựng cách thứ hai. |
| **Khuôn CLI** | `scripts/seed_worker_pack.py` — argparse, `--dry-run`, log `[prefix] …`, exit code 0/1/2, validate trước khi ghi. |
| **Canonical path** | Mọi ghi đi qua **API qua ingress** (`/api/...`): `POST /auth/login` · `GET/POST /workers` · `GET/POST /workers/{id}/members` · `GET /workflows` · `GET /kb/faq`. **Không** `psycopg`, **không** `kubectl exec`, **không** dev-auth. Lý do: seeder ghi thẳng Postgres có thể tạo dòng mà API sẽ từ chối ⇒ demo “chạy được” trên dữ liệu mà sản phẩm không sinh ra nổi. |
| **Hợp đồng ở biên đã đọc CẢ HAI phía** | `routes_worker_members.py` (BE: `MemberCreateBody{member_kind,member_ref,role}`, 201 mới / **200 khi đã có**, `can_manage`, `has_roster`) ↔ `components/workforce/WorkerMembers.tsx` (FE: `ROLE_LABELS` owner/user/approver → Quản lý / Người dùng / Người duyệt). `migrations/worker_members.py`: `MEMBER_KINDS=(user, org_unit)`, `MEMBER_ROLES=(owner, user, approver)` — vocabulary trong script khớp đúng bộ này. |
| **Không bịa** | Mọi endpoint, field, nhãn, env, worker_id dùng trong script + doc đều **grep/đọc hoặc probe thật** trước khi viết (bảng §4). |
| **Phạm vi tối thiểu** | Không thêm cờ, endpoint, trang hay thư viện nào ngoài yêu cầu. Script chỉ có `--dry-run` / `--check` (hai chế độ chỉ-đọc, cần cho một seeder chạy trên cụm dùng chung). |

## 4. Sự thật đã KIỂM (§12) — không câu nào viết từ trí nhớ

| # | Fact dùng trong doc | Cách kiểm |
|---|---|---|
| F-1 | Cụm sống: 11 pod ns `agentos` + 13 pod `agentos-infra` Running; `/api/healthz` = `{"status":"ok"}` | `kubectl --context kind-agentos get pods` + `curl --resolve` |
| F-2 | Ingress host/path: `agentos.test` → `/api(/|$)(.*)`, `/bff(/|$)(.*)`, `/edge`, `/cowork/updates`, `/` → ui-v2; `/api/metrics` + `/bff/metrics` có ingress **deny** riêng; Keycloak tại `/auth/(realms|resources|js)/*` cho **cả** `agentos.test` và `agentos.localhost` | `kubectl get ingress -A -o json` |
| F-3 | 7 tài khoản mẫu + vai trò + `chain`; mật khẩu `demo` là `DEFAULT_PASSWORD` | đọc `infra/keycloak/realm-export.json` (parse JSON) + `seed-local-users.py:53` + `README.md` §(a)/(a-v3) |
| F-4 | `finance.lead` có **58** capability, gồm `workers.read/write/publish`, `runs.trigger`, `kb.admin` | `GET /api/auth/me` với token thật |
| F-5 | Nhân viên số **seed không có chủ** ⇒ `can_manage:false` với `finance.lead`; `admin.platform` (long_chau) thấy fptshop worker là **`WORKER_NOT_FOUND`** | `GET /api/workers/wk_fs_recon/members` + `/wk_hr_leave_v1/members` với 2 token |
| F-6 | `wf_leave_request` “Xin nghỉ phép” `published`, **3 bước** (`check_balance` → `manager_approval` finance.approver → `create_ticket`), `next_steps` có chip “Xin nghỉ phép”; input `start_date/days/reason` + `leave_type` **advanced** | `GET /api/workflows?limit=200` + đọc `workforce_seed/packs/hr-leave-request.json` |
| F-7 | KB có **100** FAQ `published`; 3 phạm vi: `FPTShop · Toàn công ty / ICT / Điện máy` | `GET /api/kb/faq?status=published`, `GET /api/kb/scopes` |
| F-8 | `nav.ts` NAV_ITEMS = **17** mục (nhãn + path + capability); `ADMIN_SECTIONS` = **7** tab; `App.tsx` = **45** route | đọc file + gate ở §5 |
| F-9 | `parity.spec.ts` = **16** màn (1 test/màn) + 1 test “nhân viên số sau big-bang”; màn thứ 17 (Dạy việc) do lane `teach` (O-7) kiểm; `/recording-studio/:skillId` **không** có test parity | đọc 2 spec + `playwright.config.ts` (project `kb`/`parity`/`teach`) |
| F-10 | “17 màn hình v2” là con số của `v2-v3-gap.md` §2 + spec `v3-v2-parity` R-7 | đọc cả hai |
| F-11 | LLM của cụm: 5 tier `light/standard/vision/guard/decision` → `openai_compat`, `https://mkp-api.fptcloud.com/v1`, model `gemma-4-26B-A4B-it`; `heavy` = `anthropic claude-opus-4-7`; `LLM_MOCK=0` | `kubectl exec deploy/agentos-api -- env \| grep ^LLM` + `values-local.yaml:110-130` |
| F-12 | `host-ollama.yaml` còn hardcode namespace v2 ⇒ không resolve (TD-0421) | comment trong `values-local.yaml` |
| F-13 | Cowork = **0.1.8** (`package.json`, `tauri.conf.json`, `Cargo.toml` cùng số); đã cài `/Applications/RAI Cowork.app`; bundle `dmg`+`macos` có trong `target/release/bundle` | `grep version` + `ls -d` |
| F-14 | Extension = **0.1.0**, tự mô tả `skeleton: native-messaging envelope + service worker bridge. CDP replay/record is T-9`; `apps/cowork/src-tauri/crates/nativehost` **không tồn tại** (kiểm lại 11:58 — vẫn không) | `manifest.json`/`package.json` + `ls` (No such file) |
| F-14b | **DRIFT phát hiện lúc 11:58** — một lát việc khác đang sửa `apps/**` **chưa commit**: `src-tauri/src/bridge.rs` (mới, cầu nối extension), `tests/native_bridge.rs`, `native-messaging/vn.frt.raicowork.host.json`, `package.json` bump **0.1.8 → 0.1.9**, và `IPC_COMMANDS` giờ có `device_status · device_link · device_unlink · device_jobs_waiting · device_job_retry · record_start · record_stop`. ⇒ Đã **sửa lại** §7 + §8.3 của tài liệu (xem §6b) | `git status --porcelain -- apps/` + `stat` mtime + `grep IPC_COMMANDS -A 14 ipc.rs` |
| F-15 | Portal **không** có màn Thiết bị: `nav.ts` không có mục, `App.tsx` không có route `/devices` | grep |
| F-16 | Portal **không** có chat kiểu Cowork: trong `ui-v2/src` chỉ có `/teach/{sid}/chat`; `POST /chat` chỉ ở `apps/cowork/src/api.ts:408` | grep `/chat` trong `lib/` + `pages/` |
| F-17 | `device_e2e_lib.py` nêu rõ: giả lập **đúng một thứ** = hành vi Cowork host; Keycloak/ingress/WSS/Ed25519/Temporal/`edge_jobs`/presigned PUT MinIO đều thật | docstring `device_e2e.py` + `device_e2e_lib.py` |
| F-18 | Runbook 504: `delete pod -n kube-system -l app=kindnet` (log `504 … 5.000, 5.000, 5.000`); biến thể `rollout restart ds/kindnet` + restart BFF/CoreDNS | `v3-e2e-ui-done.md:227-235,288` · `v3-fix-device-done.md:194,391` · `v3-golden2-leave-integ-done.md:254` · `v3-stage3-unblock.md:15` |
| F-19 | 7 lane của `e2e-local.sh` + cách nó gọi `npx playwright test --project=<lane>` với `NODE_BIN=~/.nvm/versions/node/v20.20.2/bin`; Node mặc định của máy là v26.0.0 | `bash scripts/e2e-local.sh --list` + đọc script + `node --version` |
| F-20 | Số E2E/trạng thái: Golden 2 51/51 · API outcome 25/25 · parity 20/20 · teach 17/17 · device 37/37 + 17/17; task 53 (✅5/🟡16/⬜31/⛔1); nợ 471 dòng, P1 Open 25; 8 OQ; chặn **G-5** + **DE OQ-3**; ~84 test đỏ sẵn (TD-0456) | `docs/project/tracker.md` + `v2-v3-gap.md` |
| F-21 | Cert ingress: leaf tự ký `CN=Kubernetes Ingress Controller Fake Certificate`, `CA:FALSE`, SAN chỉ `DNS:ingress.local`, sinh lại mỗi lần controller restart | `v3-cowork-install-app-done.md` F-5 (đo bằng `openssl s_client`) |
| F-22 | Độ trễ model lưỡng cực 1–28 s / 258–305 s khi máy swap | `services/ui-v2/e2e/helpers/kb.ts` (`INGEST_TIMEOUT`, TD-0337(b)) |

## 5. EXIT GATE — chạy thật, output dán nguyên

### 5.1 Seed chạy **2 lần** trên cụm đang sống → idempotent

```
2026-10-19 11:57:07
═══════════════ LẦN 1 ═══════════════
[seed-demo] đích: https://agentos.test:8443/api (ingress cụm kind-agentos) · chế độ: apply
[seed-demo]   OK      ingress /api/healthz = ok
[seed-demo]   OK      đăng nhập thật qua Keycloak realm agentos: finance.lead (token không in ra)

[seed-demo] ── File mẫu tổng hợp → docs/demo/samples/ ──────────────────
[seed-demo]   OK      docs/demo/samples/bank-statement.csv đã đúng nội dung (5 dòng dữ liệu)
[seed-demo]   OK      docs/demo/samples/accounting-ledger.csv đã đúng nội dung (4 dòng dữ liệu)

[seed-demo] ── Nhân viên số demo “An Demo Đối Soát” (chủ: finance.lead)
[seed-demo]   OK      đã có: wk_5bcebf81f8a1 · visibility=tenant

[seed-demo] ── Người được giao (demo phân quyền) ───────────────────────
[seed-demo]   OK      finance.lead đã được giao vai trò 'user'
[seed-demo]   OK      finance.approver đã được giao vai trò 'approver'
[seed-demo]   OK      roster sống = 2/2: finance.approver=approver · finance.lead=user
[seed-demo]   OK      finance.auditor KHÔNG có trong roster (đúng — dùng làm vế âm khi demo)

[seed-demo] ── Tiền đề do boot seed (chỉ ĐỌC, script này không tạo) ────
[seed-demo]   OK      quy trình “Xin nghỉ phép” (wf_leave_request) đã published · 3 bước
[seed-demo]   OK      kho văn bản có 100 FAQ đã xuất bản (câu hỏi quy định có căn cứ)

[seed-demo] ✓ sẵn sàng demo — xem docs/demo/agentos-v3-local-demo.md
EXIT lần 1 = 0

═══════════════ LẦN 2 (idempotent) ═══════════════
… (output GIỐNG HỆT từng dòng) …
EXIT lần 2 = 0

git status của docs/demo + scripts/demo sau 2 lần:
?? docs/demo/
?? scripts/demo/
```

Lần chạy **đầu tiên** (trước khi có `wk_5bcebf81f8a1`) in `CREATED` cho 2 file mẫu, cho nhân viên số, và
`CREATED … (HTTP 201)` cho 2 dòng roster — rồi lần sau là `OK` toàn bộ. Checksum file mẫu **không đổi** qua
một lần chạy nữa:

```
a479e16f…0761  docs/demo/samples/accounting-ledger.csv
be525843…2210  docs/demo/samples/bank-statement.csv
BYTE-STABLE: yes
```

Hai chế độ chỉ-đọc cũng xanh: `--check` → exit 0 · `--dry-run` → exit 0, không ghi gì.
`GET /api/workers?q=Demo` chỉ trả **một** dòng `wk_5bcebf81f8a1 | An Demo Đối Soát | tenant | active` ⇒ không nhân đôi.

### 5.2 Mọi đường dẫn + nhãn nav trong tài liệu khớp code (grep)

Gate tự viết: trích `{to,label}` từ `nav.ts` + `AdminPage.tsx`, tập route từ `App.tsx`, rồi đối chiếu **cả 2** tài
liệu (HTML được `html.unescape` trước khi so, vì `&` trong nhãn bị escape thành `&amp;`).

```
nav.ts NAV_ITEMS=17 · ADMIN_SECTIONS=7 · App.tsx routes=45
24/24 dòng: ROUTE=ok  MD=ok  HTML=ok
unrecognised path-like <code> tokens: none
RESULT: ALL NAV PATHS + LABELS MATCH CODE        (exit 0)
```

Thêm một gate thứ hai cho **47 chuỗi UI/CLI được trích dẫn** trong tài liệu (nhãn panel “Dạy việc”, 5 phán quyết
chạy thử, nhãn vai trò thành viên, tab Phiếu duyệt, lời chào Tím, 2 câu chat Golden 2, `not_implemented:T-8`,
`gemma-4-26B-A4B-it`, `mkp-api.fptcloud.com`, `AGENTOS_SEED_DEMO_PACKS`…): **47/47 tìm thấy trong code**.
Một chuỗi duy nhất ban đầu MISS là `sửa được hồ sơ và danh sách thành viên` — do code viết hoa chữ đầu
(`WorkerMembers.tsx:32: owner: "Sửa được hồ sơ và danh sách thành viên."`); tài liệu viết thường vì nằm sau dấu hai
chấm. Đã xác nhận bằng `grep -i` → khớp.

### 5.3 HTML parse OK

```
parse errors: none
unclosed at EOF: none
SVG well-formed XML: OK · bytes = 3281
mermaid/flowchart tokens: none
external refs (http src/href to CDN): none
<pre> blocks: 13 · <svg>: 1 · tables: 13
light/dark: True            (prefers-color-scheme)
inline <style> only: True   (1 thẻ <style>, 0 thẻ <link>)
```

Sơ đồ là **inline SVG dùng CSS var** (class `.d-box`, `.d-arrow`… lấy màu từ `--card/--line/--accent/--muted`) nên
tự đổi theo light/dark; có `role="img"` + `aria-label` + `<figcaption>` mô tả bằng chữ (a11y).
13 khối `<pre>` đều là **lệnh CLI / cấu hình** — không có `<pre>` nào dùng làm sơ đồ.

### 5.4 ruff sạch · code-health guardrails sạch

```
.venv/bin/ruff check scripts/demo/seed_v3_demo.py   →  All checks passed!   (ruff 0.17.0, exit 0)
wc -l scripts/demo/seed_v3_demo.py                  →  425  (budget 500, §6.2)
bash scripts/lint-guardrails.sh                     →  exit 0 · 0 finding nào thuộc scripts/demo
                                                       (61 warning còn lại đều có sẵn trong services/)
```

Không có `os.environ.get` / `os.getenv` trong script ⇒ **không cần** `# guardrail-ignore` nào (§6.3). Mật khẩu dev
là hằng `DEMO_PASSWORD = "demo"`, cùng khuôn `seed-local-users.py::DEFAULT_PASSWORD`.

### 5.5 Scan bảo mật

```
bash scripts/secret-scan.sh docs/demo scripts/demo
═══ Secret / PII Scan ═══
BLOCK=0  WARN=0  INFO=0
CLEAN                                  (exit 0)
```

Yêu cầu là “INFO dev cred chấp nhận, BLOCK=0” — thực tế **0 cả ba mức**: `demo` ngắn hơn ngưỡng
generic-assignment (≥ 20 ký tự) nên không sinh cả WARN. Không có email/điện thoại/tên thật trong file mẫu; mọi
giá trị đều tổng hợp.

> ⚠️ **Lưu ý bảo mật phát sinh trong lúc verify:** để lấy F-11 tôi chạy `kubectl exec … env | grep ^LLM`, và output
> có `LLM_API_KEY_*` **thật** của endpoint FPT Cloud marketplace. Giá trị đó **không** được ghi vào bất kỳ file nào
> (doc chỉ nhắc **tên** biến + base_url + tên model). Không có gì cần rotate — không có leak ra repo. Nói ra để người
> đọc sau biết đường kiểm F-11 có chạm biến chứa secret, đừng dán nguyên output vào tài liệu.

## 6. §13.3 — lỗi gặp trong lúc làm, xử ở đúng tầng

**1 lỗi, 1 lần sửa** (chưa chạm luật 2 lần):

| Bước | Nội dung |
|---|---|
| Tái hiện | Lần chạy đầu: `GET /workers trả HTTP 0: UnicodeEncodeError: 'ascii' codec can't encode characters in position 31-32` |
| Thu đủ mẫu | Một nhóm duy nhất: **mọi** request có ký tự ngoài ASCII trên request-line. Ở đây là `?q=An Demo Đối Soát`. |
| Root cause theo tầng | Tôi dán tên hiển thị thẳng vào `path` rồi chỉ `.replace(" ", "%20")`. `http.client` encode request-line bằng ASCII ⇒ raise. Tệ hơn: `api()` bắt mọi `Exception` thành “transport blip (HTTP 0)” và **retry 3 lần** ⇒ một lỗi lập trình bị báo cáo như sự cố mạng. |
| Sửa một lần, tầng generic | Thêm tham số `query: dict` và percent-encode **ở đúng một chỗ duy nhất** dựng request-line (`urllib.parse.quote(path)` + `urlencode(query)`), rồi chuyển **cả 3** call site (`/workers`, `/workflows`, `/kb/faq`) sang nó. Không thêm `if` cho riêng tên tiếng Việt. Lý do viết thẳng vào docstring của `api()` để lần sau không ai dán query vào path nữa. |
| Đo lại toàn bộ | Chạy lại **cả** script (không chỉ case lỗi) 2 lần + `--check` + `--dry-run`: tất cả exit 0, `GET /workers` tìm đúng nhân viên số bằng tên có dấu. |

Hệ quả phụ cần biết: lần chạy đầu (lúc còn lỗi) `find_worker` trả `None` nên script đã **tạo** `wk_5bcebf81f8a1`.
Đã kiểm `GET /workers?q=Demo` sau khi sửa → chỉ **một** dòng, không nhân đôi (`display_name` unique
case-insensitive trong `roster_store.create_worker` nên một lần POST thứ hai cũng chỉ ra 409, không ra bản sao).

## 6b. §12 — một câu đã viết bị sai, đã sửa lại bản ghi

Lúc **11:30** tôi kiểm và viết: *“`device_status` của host hiện trả lỗi `not_implemented:T-8` — fail-loud”*.
Lúc **11:58**, khi soát lại `git status`, tôi thấy **một lát việc khác đang sửa `apps/**` trên cùng working tree**
(mtime 11:32–11:41, tôi không ghi vào `apps/` lần nào — mọi `write` của tôi chỉ ở `scripts/demo/`, `docs/demo/`,
`docs/_handoff/`). Kiểm lại thì:

- `not_implemented:T-8` **chỉ còn trong một assertion test** (`ipc.rs:621`), không còn là hành vi chung của
  `device_status` ⇒ **câu tôi viết đã sai**.
- `IPC_COMMANDS` giờ liệt kê 7 command thiết bị/ghi hình; `package.json` đã bump **0.1.9**;
  `src-tauri/src/bridge.rs` + `tests/native_bridge.rs` + `native-messaging/vn.frt.raicowork.host.json` là **mới**.
- Những gì **vẫn đúng**: `crates/nativehost` không tồn tại · extension vẫn `0.1.0` + mô tả *skeleton* ·
  Portal vẫn **không** có màn Thiết bị (`nav.ts` 0 hit, `App.tsx` 0 hit, `services/ui-v2` không có thay đổi chưa commit).

**Đã sửa** §7 và §8.3 của **cả hai** tài liệu: bỏ hẳn câu `not_implemented:T-8` (`grep -c` → **0** ở cả .md và .html),
phân biệt rõ **“bản 0.1.8 đã cài”** (thứ buổi demo chạy) với **“việc chưa commit trên nhánh”**, và thêm cảnh báo
“mục này dễ cũ nhất — kiểm lại bằng `git status -- apps/` trước khi demo”. Mọi gate đã chạy lại sau khi sửa (§5).

> **Lưu ý cho người nhận:** `apps/**` trên working tree này đang có **thay đổi chưa commit của lát việc khác**
> (7 file). Tôi **không chạm** `apps/` (giao kèo cấm) — đừng tính các file đó vào diff của việc này.

## 7. Autonomous decisions (ghi để B soát)

| # | Quyết định | Vì sao |
|---|---|---|
| AD-1 | Seed **tạo nhân viên số mới** “An Demo Đối Soát” thay vì gán roster lên nhân viên số seed có sẵn | Đã kiểm F-5: nhân viên số seed không có chủ ⇒ `can_manage:false`, API **từ chối** ghi roster. Giải pháp khác (dùng `admin.platform`) bất khả: tenant `long_chau` không thấy worker fptshop (404). Đây cũng đúng cách `teach.spec.ts` O-3 làm. |
| AD-2 | Roster demo gồm **2** thành viên (`finance.lead`=user, `finance.approver`=approver), **cố ý bỏ** `finance.auditor` | Cần một tài khoản **không** trong roster để demo vế âm của phân quyền. |
| AD-3 | Script **không** tạo user Keycloak (ví dụ một “peer” có `runs.trigger` mà không được giao) | Ngoài scope “chỉ dùng API qua ingress + dữ liệu tổng hợp”, và `POST /admin/users` cần `admin.platform` ở tenant khác. Tài liệu nói thẳng chỗ này demo tay không được, và trỏ sang `teach_byot_e2e.py --only o3` (script đó tự tạo `e2e-api-peer`). |
| AD-4 | Thêm 2 chế độ chỉ-đọc `--dry-run` / `--check` | Cụm dùng chung nhiều agent; một seeder phải xem được trước khi ghi. Cùng khuôn `seed_worker_pack.py --dry-run` và `seed-local-users.py --dry-run`. |
| AD-5 | Script **đọc** (không tạo) tiền đề `wf_leave_request` + FAQ | Hai thứ đó do boot seed sở hữu (`AGENTOS_SEED_DEMO_PACKS=1`). Tạo lại từ đây là mở đường thứ hai (§13.1). Nhưng **báo cáo** chúng là cần: không có thì bước 1 của kịch bản demo không chạy nổi. |
| AD-6 | Tài liệu nói thẳng UC1 (Golden 2) **chỉ** demo được trên Cowork, không có trên Portal | F-16. Thà nói trước còn hơn để người demo mở Portal rồi không tìm thấy khung chat. |
| AD-7 | Mật khẩu `demo` **ghi thẳng** trong tài liệu | B yêu cầu; đó là dev cred công khai của cụm local (đã có trong `seed-local-users.py` + `README.md` + cả e2e spec). Tài liệu nêu rõ nó không mở được gì ngoài sandbox. |
| AD-8 | Mục “Chưa làm được / biết trước” nói rõ **model đi ra FPT Cloud marketplace**, kèm cảnh báo “đừng gõ dữ liệu thật vào” | F-11. Đây là thông tin người demo **phải** biết trước khi gõ gì vào chat. |

## 8. Cách dùng (cho người nhận handoff)

```bash
# 1) cụm sống + có user mẫu
bash infra/helm/bootstrap/install-all.sh
python3 infra/keycloak/seed-local-users.py --apply

# 2) chuẩn bị dữ liệu demo (idempotent)
.venv/bin/python scripts/demo/seed_v3_demo.py

# 3) nếu demo Golden 2 thì bật 2 mock MCP
kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml

# 4) mở tài liệu
open docs/demo/agentos-v3-local-demo.html      # hoặc đọc .md

# 5) muốn chứng minh bằng số thay vì bấm tay
make e2e-local-quick
```

## 9. Còn mở / đề xuất (không làm trong việc này)

| # | Việc | Ghi chú |
|---|---|---|
| O-1 | Chưa thêm dòng vào `docs/project/tracker.md` (§1 bước 10) | Giao kèo nói **KHÔNG commit**, mà tracker phải cập nhật **trong cùng commit** với thay đổi. Để người mở commit thêm 1 dòng §6 Nhật ký + link tài liệu này. |
| O-2 | `scripts/e2e-local.sh` chưa có lane gọi `seed_v3_demo.py --check` làm preflight | Giao kèo cấm sửa file đó. Nếu muốn, thêm 1 lane `demo_seed` sau. |
| O-3 | Chưa xoá nhân viên số demo sau buổi demo | Cố ý: dữ liệu để lại để người khác thử lại được (giống Golden 2). Muốn dọn: `POST /workers/wk_5bcebf81f8a1/archive` (soft-delete). |
| O-4 | Khi G-5 và DE OQ-3 được B quyết, phải sửa §3 (UC2) và §7 (UC6) của tài liệu | Hai chỗ đó hiện ghi “đang chặn”. |
| O-5 | Tài liệu nêu “Hộp Phiếu duyệt chưa lọc theo quyền duyệt” (ưu tiên #2 tracker) — khi sửa xong thì bỏ dòng đó ở §8.4 | — |

**FINAL:** scope 5/5 ✅ · seed chạy 2 lần exit 0 output giống hệt · 24/24 nav path+label khớp code ·
47/47 chuỗi UI trích dẫn có trong code · HTML parse sạch + SVG well-formed + 0 mermaid + 0 external ref ·
ruff `All checks passed!` · guardrails exit 0 (0 finding ở `scripts/demo`) · `secret-scan` **BLOCK=0 WARN=0 INFO=0
CLEAN`. KHÔNG commit, KHÔNG push.
