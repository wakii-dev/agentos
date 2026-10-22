# AgentOS v3 — Bảng theo dõi dự án

> **Một chỗ để xem: việc gì xong, việc gì dở, đang kẹt ở đâu, lỗi nào đang mở.**
> Cập nhật lần cuối: **2026-10-23** · Tích hợp: `ci` (đã merge MR !4, !5, !6, !7) · Đang mở: MR !8 `feat/v3-tax-recon-onboarding` (onboarding + đợt dọn nợ qua đêm)

## Cách dùng (bắt buộc — rules §1 bước 10)

- File này là **bảng điều phối**: trạng thái + bằng chứng ngắn + link. Chi tiết vẫn ở nguồn gốc:
  - phạm vi / thiết kế từng việc → `docs/specs/v3-digital-workforce.html` (§Requirements, §Tasks, §Open Questions)
  - nợ kỹ thuật / bug / issue → `docs/techdebt/TECHDEBT.md` (ledger, nguồn duy nhất của nợ)
  - log thực thi từng lát → `docs/_handoff/<slug>-*.md`
- **Cập nhật mỗi khi trạng thái đổi** (xong một task, mở/đóng bug, phát bản, chốt quyết định) — trong **cùng commit** với thay đổi đó. Dòng mới vào **§6 Nhật ký** (mới nhất ở trên).
- Bản HTML để xem: [`tracker.html`](tracker.html) — sinh từ file này bằng `python3 docs/project/_tools/gen-tracker-html.py` (chạy lại trong cùng commit khi sửa .md).
- Ký hiệu: ✅ xong (code + test + wired + E2E) · 🟡 xong một phần · 🔄 đang làm · ⬜ chưa làm · ⛔ bị chặn (ghi lý do)

---

## 1. Tổng quan

**Gap v2 → v3:** [`v2-v3-gap.md`](v2-v3-gap.md) — API gần đủ (đổi tên), **17 màn hình v2 chưa có trên v3** (12 màn không nằm trong task nào).

**Sơ đồ kiến trúc tô màu theo trạng thái:** [`architecture-status.html`](architecture-status.html) — 37 thành phần D2: ✅ 10 · 🟡 17 · ⬜ 12 (kể cả các pill X1/X2). Sinh lại bằng `python3 docs/project/_tools/gen-architecture-status.py` khi trạng thái đổi.


| Hạng mục | Số liệu |
|---|---|
| Task v3 (spec §Tasks) | **53** · ✅ 5 · 🟡 22 · ⬜ 25 · ⛔ 1 |
| Nợ / bug (TECHDEBT) | **471** dòng · Open **~250** (P1 **25**) · In-progress 8 · Deferred 18 · Done ~160 |
| Open Questions chờ B | **8** đang mở (OQ-39 … OQ-46) |
| Golden 2 (nghỉ phép E2E) | ✅ `golden2-leave.sh` 51/51 · host E2E Cowork ALL PASS · Playwright 6/6 |
| App RAI Cowork | bản **0.1.8** trên feed + cài `/Applications` (ký bằng chứng chỉ local cố định) |

## 2. Đang làm / Việc tiếp theo

| Ưu tiên | Việc | Trạng thái | Ghi chú |
|---|---|---|---|
| 0 | **Big-bang v2 → v3** (spec `v3-v2-parity`, B duyệt 14:33) | 🔄 | ✅ 15 use case → 5 nhân viên số · KB thật (gồm tri thức dẫn xuất) · recording · parity 3/3 giống hệt v2 · 17 màn hình v2 trên ui-v2 (E2E 20/20) · `/admin/users` sửa. Còn: TD-0473 (TD-0373), TD-0474 (TTOL cần phiên), TD-0475 (OQ parity), cutover |
| 1 | **Onboarding đối soát thuế** — spec [`tax-reconciliation-onboarding`](../specs/tax-reconciliation-onboarding.html) (B duyệt 2026-10-20) | 🔄 | Stage 1 ✅ (intent chat Portal+Cowork chung Gateway; bước máy theo bản ghi; file máy → bảng) · Stage 2 ✅ (Dạy việc đề xuất bước máy + nút Ghi; Cowork deep link `rai-cowork://record`, thẻ teach/status, báo đăng nhập) · Stage 3 🟡: lane đường ống `device_recon` **24/24** (kiểm lại 21:14) · hồi quy golden2 50/50 · teach_byot 25/25 · device1 48/48 · device2 60/60 · parity 20/20 · teach 19/19 · golden intent **0.943** strict (<0.95), chạy nhầm 0; 4 câu hụt chờ B (handoff stage-3 §2.3). **Chưa có BRD** ⇒ nghiệp vụ (R-8/9/10) chờ B dạy thật (T-0) rồi cùng trace (T-6) |
| 1b | **CI v3 (cụm CI, ns `agentos`)** | 🟡 | 6/6 pod Running sau vá tạm (2026-10-20); 4 MR `env.ci` chờ DevOps merge; còn: Jenkins template bff/edge, khoá vào Vault, mạng tới H100 + `ci-keycloak`, Ingress, client Keycloak `ain-dev` — `docs/devops-deployment/ci-v3-bringup-fixes.md` (nhánh `fix/v3-config-fail-loud`), TD-0609…0611 |
| 1d | **Danh tính & quyền v3** — spec [`v3-identity-access-layer`](../specs/v3-identity-access-layer.html) (B duyệt 2026-10-22; thay MR !15 / K-3) | 🔄 | T-1…T-5, T-7 ✅ (quyền nền `tenant.member` + converge migration; provisioner `ain-dev` `--plan/--apply`; migrate role v2→v3 một lần; BFF `prompt=login` + logout back-channel; khung "Chưa có quyền" + 403 `PERMISSION_DENIED`; `sso-smoke.sh`; runbook `identity-access-runbook.md`) · T-6 ✅ E2E kind `make e2e-sso` 16/16 ×3 · T-8 🔄 review 0 P0–P1, MR vào `ci` (thay !15). **T-4c (lỗi CI "SSO tái dùng phiên tài khoản test", nhánh `fix/v3-sso-session-reuse`)** 🔄: BFF dò phiên `prompt=none` trước SSO + kiểm `identity_provider` sau SSO; BFF 278 · ui-v2 1052 · `make e2e-sso` 18/18 ×3 (api kind từ `origin/ci`); thử lại một lần khi lệch IdP; ma trận Keycloak 24.0.5/26.3.3; senior review Pass 5 0 P0–P1; chờ rebase lên `ci` + commit. Sau merge: **IT chạy IA-1/IA-2 trên `ain-dev`** (+ kiểm IA-5: mapper `identity-provider` trên `agentos-bff`, Browser flow chuẩn). TD-0634 Done (code); TD-1000…1009, TD-1014, TD-1016…TD-1018 mở; TD-1015 Done |
| 1c | MR !5 → `ci` (ghi thao tác máy thật, Cowork 0.1.17) | 🟡 | mở, chờ review/merge; KB-2 cổng thuế thật ✅ `rec_ec45ff999e0f` |
| — | MR !1 / !4 → `ci` | ✅ | !1 `1a17d4b` (2026-10-19) · !4 `ea6451c` (2026-10-20). **A phải làm RAI checklist trước mọi deploy ngoài kind** (ADR-0071) |
| 2 | Hộp "Phiếu chờ duyệt" chỉ hiện cho người có quyền duyệt | ⬜ | hiện người xin vẫn thấy nút Duyệt (bị chặn 403 + lời giải thích) |
| 3 | TD-0471 — 33 test vitest ui-v2 đỏ sẵn | ✅ | một lỗi môi trường jsdom/Node; vitest 491/491 |
| 4 | TD-0470 — 2 test intake builder đỏ do hành vi | ⬜ | cần chốt: report `json` có hỗ trợ không; đếm bước cụt |
| 5 | T-3 FE `/workforce`, T-4 wizard "Dạy việc" | ⬜ | khối lớn tiếp theo của chặng 1 |
| 1e | **Cowork Dạy việc — 4 issue UX** — spec [`cowork-teach-draft-samples`](../specs/cowork-teach-draft-samples.html) (B duyệt 2026-10-23) | 🔄 | FE+host `apps/cowork`, KHÔNG đụng backend. ✅ xoá file mẫu sai (`teach_delete_sample`) · 3 loại tệp mô tả/đầu vào/đầu ra + validate `D\|\|(IN&&OUT)` · hiện bản nháp (hiểu việc/bước/file mẫu) từ `teachLive` state + link portal · ô chat textarea rộng hơn. Thêm `teach_attach_sample` (điền `sample_columns` để bản nháp hiện + xoá được). typecheck + vitest 204 + cargo --lib 380 xanh; senior review READY. Còn: integration `ipc_surface` chờ chạy khi `cowork.exe` tắt (Windows lock) |

### Phiên này — 2 spec song song, theo outcome end-to-end (B duyệt 2026-10-17 18:21) · Stage 2 xong, còn chặn cần B
- [`v3-teach-byot`](../specs/v3-teach-byot.html): 7 outcome — dạy việc bằng chat (Portal + Cowork), wizard dự phòng, người được giao cho nhân viên số, duyệt theo người, BYOT, danh tính dịch vụ có cấp phép, đổi tên teams→teach.
- [`v3-device-execution`](../specs/v3-device-execution.html): 7 outcome — liên kết máy, dạy thao tác trên trình duyệt của mình, bước chạy trên máy (CQT cần OTP), hỏi OTP khi cần, lịch chạy với bước máy, an toàn trên máy, chạy trên máy công ty.
- Trạng thái (2026-10-18): teach TB-3/4/5 ✅ · TB-1/2/6 🟡 · device DE-5 ✅ · DE-2/3/4/6 🟡 · DE-1 ⬜. E2E qua ingress: API outcome 25/25 · Golden 2 50/50 · parity 20/20 · device 37/37 + 17/17. Chặn: **G-5** (kích hoạt sau sửa-bằng-lời 1/4) và **DE OQ-3** (tải tệp trên máy thật dừng ở cổng ghi) — xem [`v3-teach-byot-device-stage-2-done.md`](../_handoff/v3-teach-byot-device-stage-2-done.md).

- Tạo quy trình = **Dạy việc** (T-4): chọn/tạo nhân viên số trước → dạy quy trình → kích hoạt **bắt buộc gán chủ**; route `/teams/new` → `/workflows/new`.
- **Phân quyền người ↔ nhân viên số**: `worker_members` (quản lý · người dùng · người duyệt) + giao theo bộ phận; kiểm lúc chạy (`POST /runs`, chat Cowork), lọc danh sách quy trình / nhãn ý định.
- **BYOT** (Bring Your Own Token): mọi kỹ năng gọi hệ thống công ty chạy bằng **token / phiên của chính người giao việc**, quyền không vượt quyền sẵn có của họ trong hệ thống đó.

## 3. Task theo chặng (nguồn: spec §Tasks)

### Chặng 0 — Nền (tên sạch · schema · hợp đồng)
| ID | Việc | TT | Ghi chú |
|---|---|---|---|
| T-0 | ADR-0058 + glossary (worker = nhân viên số) | 🟡 | phần M xong, chờ B duyệt |
| T-33 | Schema mới AgentOS | 🟡 | migrate ×2 DB trắng xanh; còn `runs.workflow_version_id` NULLABLE (TD-0382) |
| T-34 | Hợp đồng gốc + codegen 3 ngôn ngữ | 🟡 | `make contracts-check` xanh |
| T-35 | Scaffolding polyglot + kind `agentos` | ✅ | 19 pod Running |
| T-20 | Gate tên sạch | ✅ | `legacy_name_gate.py` 0 hit |

### Chặng 1 — Tin cậy lần chạy (web)
| ID | Việc | TT | Ghi chú |
|---|---|---|---|
| T-1 | Seed cây tổ chức thật | 🟡 | BE ✅ · FE ❌ |
| T-2 | `routes_workers.py` + org-chart | ✅ | |
| T-3 | FE `/workforce` | 🟡 | pages `Workforce*.tsx` + components wired router + nav (`workers.read`); **write path đã có** (`WorkerCreateDialog.tsx` tạo · `WorkerLifecycle.tsx` chuyển/lưu trữ, TO-1B); còn nợ gate quyền ghi + cache org-chart (TD-0593/0594), hướng dẫn người dùng (TD-0588) |
| T-4 | Wizard "Dạy việc" | 🟡 | chat teach flow chạy E2E thật (`teach.spec.ts:419`); reducer SoT `teachReducer.ts`; INV-1 đã fold ở `WizardFlow`/`Step3BuildTrial` (TO-2A), `WizardEntry.tsx` đã xoá; còn `TeachActivatePanel.tsx` giữ `useState` song song (TD-0583); G-5 đã đóng (TO-3A, `test_g5_grounding_close.py`); đo model thật qua E2E teach 19/19 (Stage 4) |
| T-26 | Ghim phiên bản workflow khi chạy | 🟡 | |
| T-27 | `routes_skills.py` + store | 🟡 | BE ✅ · picker FE ❌ |
| T-28 | Route vòng đời quy trình | 🟡 | 13 route có gate |
| T-29 | `routes_issues.py` + "Báo sai" | 🟡 | BE ✅ · FE/golden ❌ |
| T-30 | `routes_catalog.py` | ⬜ | |
| T-31 | Recording lifecycle | ✅ | |
| T-32 | FE vòng đời | ⬜ | |
| T-15 | Cổng ý định | 🟡 | S0–S7 chạy; Golden 2 xanh cả T1 ON |
| T-16 | `mcp.call` + quy trình mẫu "Xin nghỉ phép" | 🟡 | Golden 2 ✅; còn `fptchat.send` + biên MCP vào (OQ-3 của plan) |
| T-23 | Tenant HO | 🟡 | |
| T-36 | BFF token-handler | 🟡 | TD-0436 phiên nói dối |
| T-37 | i18n EN | ⬜ | |
| T-38 | Marketplace khép vòng | ⬜ | |
| T-39 | Granian + đường nóng | 🟡 | |
| T-40 | Số đo sản phẩm | 🟡 | |
| T-41 | ETL v2 → v3 + cutover | 🟡 | |

### Chặng 1b — Serving (T-47 … T-52)
| ID | Việc | TT |
|---|---|---|
| T-47 | E10 migration + provisioning | ⬜ |
| T-48 | Serving API runs | ⬜ |
| T-49 | Serving sessions / chat SSE | ⬜ |
| T-50 | Giao kết quả (outbox + webhook) | ⬜ |
| T-51 | SDK chat nhúng | ⬜ |
| T-52 | Kong + quan sát + Golden 3 | ⬜ |

### Chặng 2 — Làm việc nơi có dữ liệu (máy user)
| ID | Việc | TT | Ghi chú |
|---|---|---|---|
| T-42 | SPIKE đóng gói (gate vào chặng 2) | ⬜ | |
| T-5 | Keycloak client `rai-cowork` (PKCE) | ✅ | đăng nhập qua `agentos.localhost:8443/auth`, không cần `/etc/hosts` |
| T-8 | Cowork Tauri shell | 🟡 | updater ✅ · keychain ✅ · cửa sổ duyệt native ✅ · UI v2 ✅ · icon ✅; còn tray, màn liên kết máy |
| T-6 | `routes_devices.py` | 🟡 | BE ✅ — `services/api/routes_devices.py` 7 route (pairings/enroll/list/get/patch/job-retry/waiting) + `routes_device_grants.py` + `_devices_internal.py`, registered `_app_bootstrap.py:335`; màn FE Thiết bị ✅ (`pages/Devices.tsx`, route `/devices`, nav `devices.link`; liên kết/cấp thư mục/thu hồi — còn TD-0589 chưa có route đọc grants) |
| T-7 | Edge Gateway Rust | 🟡 | `services/edge-gateway` `cargo test` **82 passed** (2026-10-20) — WSS `/edge/connect`, Ed25519 challenge, policy pack, outbox, revocation ≤5s; còn E2E máy thật (DE-1) |
| T-9 | Local runtime Rust | 🟡 | `apps/cowork/src-tauri` `cargo test` **294 + 18 + 8 passed** (2026-10-20, gồm deep link ghi + báo đăng nhập) (device/edge/enforcer/jobs/runtime/supervisor…); còn E2E máy thật |
| T-43 | Extension trình duyệt | 🟡 | `apps/cowork-extension` vitest **136 passed** + lane E2E Chrome thật **60/60** (replay 17 · ghi 43); ghi trên cổng thuế thật ✅ (KB-2) |
| T-10 / T-11 / T-12 / T-44 / T-13 | Placement · tay file · policy pack · 4 chế độ · Golden E2E máy | ⬜ | |
| T-17 | Presign input + Golden 1 (MBBank) | ⬜ | |
| T-18 | Sổ tay cá nhân | ⬜ | |
| T-45 | Mobile | ⬜ | |
| T-21 | Ký số + phân phối | ⛔ | chờ OQ-39 (cert Authenticode / Apple Developer ID) |

### Chặng 3 — Lực lượng số
| ID | Việc | TT |
|---|---|---|
| T-22 | Desktop automation Rust | ⬜ |
| T-14 | Promote recording trên máy | ⬜ |
| T-19 | A2A | ⬜ |
| T-24 | Phát hành pilot + chuyển người dùng | ⬜ |
| T-46 | Linux | ⬜ |

## 4. Bug / issue đang mở cần chú ý

Nguồn: `docs/techdebt/TECHDEBT.md`. Ở đây chỉ liệt kê **P1 Open** + nợ mới của lát gần nhất (Stage 4: TD-0588…TD-0597, trong đó P1 = TD-0596).

| ID | Mảng | Tóm tắt |
|---|---|---|
| TD-0596 | worker | Retry `edge_dispatch` không giới hạn khi máy không về ⇒ 91 run kẹt chiếm slot, run mới kẹt `running` (đã terminate 91 run 2026-10-20) |
| TD-0198 | runtime/api | Object key run input không validate theo tenant ⇒ đọc chéo tenant (IDOR) |
| TD-0436 | bff/auth | Phiên web 8h nhưng access token 5 phút, BFF vẫn báo phiên sống |
| TD-0382 | migrations | `runs.workflow_version_id` còn NULLABLE (gate go-live) |
| TD-0320 | api | SIGSEGV khi parking DB-conn dưới tải cao |
| TD-0318 | infra | DB URL chính chưa đi qua PgBouncer |
| TD-0306 | infra GPU | Prod chưa có endpoint LLM self-host |
| TD-0261 · TD-0289 · TD-0167 | infra/security | secret còn literal trong env/Deployment (cluster CI) |
| TD-0372…0375 | api/runtime | hệ quả schema v3 (skill type, FK recording, org_units tenant) |
| TD-0468 | test/e2e | Lane Playwright Cowork chập chờn khi chạy dồn (429/503/LLM ngoài) |
| TD-0470 | runtime/ai | 2 test intake builder đỏ do hành vi |
| TD-0471 | ui | 33 test vitest ui-v2 đỏ sẵn |
| … | | còn ~10 P1 Open khác — xem ledger |

## 5. Quyết định chờ B (Open Questions còn mở)

| ID | Câu hỏi | Chặn việc |
|---|---|---|
| OQ-39 | Cert ký số Windows Authenticode + Apple Developer ID | T-21 |
| OQ-40 | Endpoint vLLM GPU cho bake-off decision tier | T-15 |
| OQ-41 | Metadata SSO công ty (OIDC/SAML) | T-5 broker, T-16 token user |
| OQ-42 | Máy Windows có OpenSSH cho E2E từ xa | chặng 2 |
| OQ-43 | App nào đi đầu cho tầng Serving | T-47…T-52 |
| OQ-44 | Ai sở hữu route Kong `/agentos/*` | T-52 |
| OQ-45 | Chính sách version header `AgentOS-Version` | T-48 |
| OQ-46 | Khi đối tác tăng: portal/replay/auto-… | T-50 |
| teach OQ-4 (G-5) | Ground bước kiểm tra tất định (ghép cột khác tên + ngưỡng có cấu trúc) và/hoặc đưa `contract_validate` vào vòng chat | O-1 kích hoạt |
| teach OQ-5 | `/workflows` có động từ gán chủ (hiện publish qua đường này luôn 422) | tạo quy trình ngoài Dạy việc |
| teach OQ-6 | Gác chủ phiên cho `POST /sessions/{id}/capture` (có sẵn trên HEAD) | an toàn phiên |
| teach OQ-7 | Wizard "vào bằng file" · `uploaded_samples` trên GET setup · đổi API sang `/teach/*` | O-7 mở rộng |
| device OQ-3 | Job tải tệp: nối vòng xin duyệt ghi, hay move vào thư mục đã cấp = ghi được phép | DE O-3 trên máy thật |
| device OQ-4/5 | presence fail-closed · replica gateway trên kind · ack trước khi chạy job | DE vận hành |

## 6. Nhật ký (mới nhất ở trên)

| Ngày | Việc | Commit / bằng chứng |
|---|---|---|
| 2026-10-23 | **fix deploy-fast --helm secret guard** (TD-1630, P1 infra): `scripts/deploy-fast.sh --helm` từ chối (exit 1, nêu service + path) khi chart có placeholder `REPLACE-ME` trong `values.yaml` mà thiếu `secret.yaml` gitignored (worktree) — trước đây helm ghi đè Secret sống bằng placeholder (worker CrashLoop, api mất vault key); bỏ carry-forward chỉ-DB-URL; rules §5.4 sửa; đóng luôn TD-1631 (commit `templates/secret.yaml` của edge-gateway vốn chưa từng được track ⇒ `helm template` edge-gateway lỗi trên checkout sạch) | `test_deploy_fast_helm_rolls.py` 7 passed (tắt guard ⇒ 3 đỏ) · `test_helm_edge_gateway_checksum.py` 2 passed (MR !26) |
| 2026-10-23 | **cowork-teach-draft-samples** (4 issue UX Dạy việc trên Cowork, chỉ FE+host `apps/cowork`, KHÔNG đụng backend): (1) xoá file mẫu upload sai — host `teach_delete_sample` → `DELETE /teach/{id}/intake/sample-columns`; (2) phân biệt 3 loại tệp "Tài liệu mô tả công việc"/"Dữ liệu đầu vào mẫu"/"Dữ liệu đầu ra mẫu" + luật start `D\|\|(IN&&OUT)`; (3) hiện bản nháp (hiểu việc/bước/file mẫu) từ `teachLive` state (một SoT, hydrate `GET /teach/{id}` qua `teach_session_get` có sẵn) + nút "Mở trên portal"; (4) ô chat textarea + bỏ `max-h-64`. Phát sinh ở biên: input/output mẫu phải qua `teach_attach_sample` (`POST …/intake/sample-columns`, điền `sample_columns`) để bản nháp hiện + xoá được. typecheck + vitest 204/204 + cargo --lib 380/380 xanh; senior review READY (0 P0–P1). ⚠️ integration `ipc_surface` chưa chạy (Windows khoá `cowork.exe`) — đã đối chiếu thủ công build.rs/ipc.rs/main.json | spec `docs/specs/cowork-teach-draft-samples.html` (Reviewer Log Pass 3) |
| 2026-10-22 | **fix worker persona name** (CI boot: registry SKIPPING `wk_850e9f9c291b`, `wk_880b458955cf`, `wk_168733c80687`): luật đặt tên persona tách thành MỘT module `workers/persona_name.py` dùng chung cho registry (đọc) và mọi writer; `POST`/`PATCH /workers` nay từ chối tên sai luật (422 `WORKER_INVALID`) thay vì lưu rồi bị registry bỏ qua; ETL dùng cùng bộ chuẩn hoá; migration `worker_persona_name_repair` chuẩn hoá các dòng đã lưu (giữ tên gốc trong `config_json`, chạy 2 lần an toàn). Nợ mới TD-1500 (P3 ui) | `docs/_handoff/fix-worker-persona-name.md` |
| 2026-10-22 | **teach-recorded-workflow-e2e**: đổi số nợ TD-1100…1134 → **TD-1400…1434** (trùng với MR !20 `feat/v3-cowork-windows`); cập nhật ledger, spec, handoff | `docs/techdebt/TECHDEBT.md` |
| 2026-10-22 | **teach-recorded-workflow-e2e hoàn tất đợt** (REV3-7 + đồng bộ spec): kích hoạt bị chặn khi còn câu hỏi quy tắc chưa trả lời (server 422 `open_questions` + Portal); đo lần 5: golden 0.70, held-out 0.68 — R-2 dưới cổng 0.9 (OQ-11 chờ B), 6 lane xanh; spec cập nhật Changelog/D-19 (quyết định tự chủ)/D-21 (số đo)/§Tasks/OQ-11…14/Reviewer Log Pass 1–3; MR vào `ci` | `docs/_handoff/teach-recorded-workflow-e2e-done.md` · `…-final-measure-5.md` |
| 2026-10-22 | **teach-recorded-workflow-e2e senior review Pass 3**: 3 P1 đã vá — trường group_by dùng chung không còn lan sang lọc/khử trùng/suy cột; "từng kho tháng trước" với ≥ 2 mục vẫn là map; câu hỏi/ghi chú về bước bị giữ hiện trên Portal (+ hướng dẫn VN/EN); 0 P0–P1 mở | `docs/_handoff/teach-recorded-workflow-e2e-review.md` Pass 3 · PG 1205 pass · ui-v2 1208 |
| 2026-10-22 | **teach-recorded-workflow-e2e đo lần 4** (sau merge `origin/ci` lần 2): golden strict **0.70** (lenient 0.91), held-out **0.64** (0.90) — vẫn dưới cổng 0.9 (R-2 ❌, TD-1424); 6 lane xanh; ghi tenant không rỗng cho các bảng mới theo luật ci | `docs/_handoff/teach-recorded-workflow-e2e-final-measure-4.md` · PG 997 pass trên template riêng · ui-v2 1207 · nợ TD-1420…1428 |
| 2026-10-22 | **teach-recorded-workflow-e2e đo lần 3**: golden strict 0.52 (lenient 0.86), held-out 0.59 (0.88); 6 lane xanh (teach_recorded 55/55, generic 55/55, mcp_onboarding 50/50, device_recon 26/26, device2 60/60, device1 48/48). Sửa tiếp tầng gốc: file mẫu nêu trong mô tả không thành nguồn; câu hỏi của model chỉ giữ quy tắc khi cổng có lý do; gộp nhóm nhiều chỉ số cùng group-by thành một op, trường dùng chung kế thừa; map cần ≥ 2 mục hoặc danh sách lúc chạy, kỳ ⇒ tham số ngày; đích ghi không là nguồn; phiếu bầu đồng thuận dùng dạng chuẩn | `docs/_handoff/teach-recorded-workflow-e2e-final-measure-3.md` · `…-fix-{ga,gb,gc}.md` · `…-final-measure-4.md` |
| 2026-10-22 | **teach-recorded-workflow-e2e đo sau review** strict 0.35 (held-out mới 0.23): điểm cũ bị đếm dư nhờ bước giữ chỗ không làm gì; sửa gốc — ép kiểu boolean theo schema, yêu cầu gửi tin thiếu trích dẫn ⇒ một lượt sửa rồi hỏi lại (không bỏ âm thầm), bộ biên dịch quy tắc phủ lọc cột-cột/in/rỗng, chuẩn hoá, gộp nhóm, suy cột (đúng từ vựng executor), schema quy tắc có `group_by/function/as/normalizers`; lane device1 chỉ nhận job của lượt chạy mình | `docs/_handoff/teach-recorded-workflow-e2e-final-measure-2.md` · `…-fix-{f1,f2,f3,fi}.md` · PG 1556 pass (10 đỏ do template DB dùng chung — TD mới) |
| 2026-10-22 | **teach-recorded-workflow-e2e senior review Pass 2**: 16/16 P1 Pass 1 xác nhận đã sửa; 2 P1 mới đã vá — (bảo mật) lịch lưu người kích hoạt làm danh tính chạy, không còn lấy chữ "người giám sát"; bộ lọc có hướng `keep` tường minh, thiếu ⇒ hỏi lại; 0 P0–P1 còn mở | `docs/_handoff/teach-recorded-workflow-e2e-review.md` Pass 2 · PG 699 + 1062 pass · nợ TD-1402…1406 |
| 2026-10-22 | **teach-recorded-workflow-e2e senior review Pass 1** (0 P0 · 16 P1 · 34 P2 · 37 P3) đã vá theo vùng (composer, map/tham số/lịch, notify/sự kiện, Portal/Cowork, thiết bị): gỡ heuristic từ khoá/tên khỏi composer (giữ cổng duyệt trước bước ghi), quy tắc chỉ dựng khi biên dịch được tham số thật, ngày tương đối theo đồng hồ lượt chạy + múi giờ lịch, log sự kiện lượt chạy bền trong Postgres (nối lại qua pod), notify thử lại có jitter, chủ quy trình xem được lượt theo lịch, F5 khi chờ đăng nhập vẫn có nút; golden đo cuối (trước vá) strict 0.70/0.65; 4 lane teach/mcp xanh | `docs/_handoff/teach-recorded-workflow-e2e-review.md` · `…-review-patch-done.md` · PG ~3900 test (2 đỏ có sẵn) · ui-v2 1176 |
| 2026-10-22 | **teach-recorded-workflow-e2e golden vòng 6**: lượt sửa duy nhất cho quy tắc có trích dẫn nhưng thiếu cấu trúc; chính sách miền người nhận theo tenant (dữ liệu + trang quản trị, chặn ở dựng/lưu/gửi — chống chèn địa chỉ); gộp map theo bản ghi gắn chung (thẻ đề xuất, người chấp nhận) và theo địa chỉ + khoá tham số; phân tích biến thiên ⇒ bỏ phiếu đa số 3 mẫu trên dữ kiện có cấu trúc (soạn DAG đã tất định, kiểm 23/23) | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R6{a,b,c,I}.md` · PG 1995 pass · ui-v2 826 |
| 2026-10-22 | **teach-recorded-workflow-e2e golden vòng 5**: cột có cấu trúc thắng chữ mô tả khi đặt quy tắc; chuẩn hoá trên khoá đối soát gộp vào bước đối soát (áp hai phía); quy tắc chuẩn hoá/gộp không nêu cột ⇒ hỏi lại (không sinh bước rỗng); tách `_op_grounding.py`. Golden strict **0.78** (lenient 0.93) — tốt nhất tới nay, còn dưới 0.9; 5 lane xanh | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R5.md` · PG 1212 pass |
| 2026-10-22 | **teach-recorded-workflow-e2e golden vòng 4**: (P1 bảo mật) bằng chứng chỉ lấy từ lời người dùng, không từ dữ liệu dán (email/chỉ dẫn cài trong dòng dữ liệu bị bỏ, có đếm); dạng chuẩn chuỗi op — gộp bước chuẩn bị cùng loại liên tiếp một lần duy nhất; gọi phân tích ở nhiệt độ 0 (trước đây lấy mặc định của model) | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R4{a,b,c}.md` · test mới 33, đột biến đỏ 19/19 |
| 2026-10-22 | **teach-recorded-workflow-e2e golden vòng 3**: bảng yêu cầu theo loại quy tắc (lọc cần toán hạng: giá trị hoặc cột; gộp/chuẩn hoá/khử trùng chỉ cần cột thật; suy cột cần cột vào hoặc biểu thức) — 13 quy tắc cụ thể bị giữ nhầm nay qua, 4 ca mơ hồ vẫn hỏi lại. Golden strict 0.65 (lenient 0.91); lộ lỗi P1: email nằm trong dữ liệu dán bị coi là yêu cầu gửi tin (tc22) ⇒ vòng 4 | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R3.md` · PG 1169 pass · lane 55/55 ×2 |
| 2026-10-22 | **teach-recorded-workflow-e2e golden vòng 2** (đổi cách tiếp cận): đặt quy tắc theo dòng chảy cột (cột thuộc luồng nào ⇒ chạy trước điểm gộp; không xác định ⇒ hỏi lại); nguồn theo từng mục gộp thành một map; cổng bằng chứng cho mọi op (trích nguyên văn) + quy tắc mơ hồ ⇒ câu hỏi. Golden strict 0.57 (lenient 0.89): ca mơ hồ 4/4 đúng, nhưng cổng giá trị giữ nhầm quy tắc cụ thể ⇒ vòng 3. Lane teach_recorded 55/55, generic 55/55, mcp_onboarding 50/50, device_recon 26/26 | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R2{X,Y,Z,I}.md` · PG 1141 pass |
| 2026-10-22 | **teach-recorded-workflow-e2e golden vòng 1** (sửa tầng harness, không chỉnh prompt): grounding phân tích tất định (`_analysis_grounding.py`) — duyệt/notify chỉ khi lời người dùng yêu cầu, người nhận thêm chỉ khi có địa chỉ trong văn bản, cụm kỳ ("tháng trước") ⇒ tham số ngày tương đối, trang đã đăng nhập ⇒ bước máy; một bộ gom sau map; propose báo đúng lý do bất biến. Golden strict 0.04 ⇒ 0.70 (lenient 0.92) — vẫn dưới 0.9, đổi cách tiếp cận ở vòng 2 | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-S3M.md` · 21 test mới, 23/23 đột biến đỏ · PG 1581 pass |
| 2026-10-22 | **teach-recorded-workflow-e2e Stage 3**: lane kind `teach_recorded` 53/53 + `teach_recorded_generic` 53/53 (site giả lập e-invoice 3 tài khoản + BI, 3 hồ sơ cách ly, account_mismatch, lịch hết phiên ⇒ báo ⇒ đăng nhập ⇒ chạy tiếp, 1 tin FPT Chat stub, quét không mật khẩu); 10 lỗi sản phẩm sửa tầng gốc; golden teach-compose (agent độc lập, 23 ca) **0.04 strict — TRƯỢT ngưỡng 0.9**, đang sửa composer; reconcile golden khớp từng ô | `docs/_handoff/teach-recorded-workflow-e2e-stage-3-S3K.md` · `-S3L.md` · hồi quy device_recon 26/26, device2 60/60, mcp_onboarding 50/50, device1 48/48 sau dọn job kẹt, teach 429 (hết hạn mức upload) |
| 2026-10-22 | **teach-recorded-workflow-e2e Stage 2** (T-8…T-10): composer sinh map + notify có spec + tham số có kiểu; quy tắc chat `check_rule` chạy khô trên mẫu; câu kể tóm tắt có verifier số + guard (tắt mặc định theo tenant); Portal: đồng bộ sống phiên dạy qua SSE vào reducer, một editor bước ghi hai host, chạy thử + diff + ảnh lỗi, bảng tham số map, người nhận, lịch xem trước 3 lần, form chạy có kiểu (bỏ đoán ngày theo tên), lượt chạy sống map i/N + đăng nhập theo dòng; Cowork: mở phiên theo id, sự kiện sống, chạy thử, hộp đăng nhập theo dòng, xoá hồ sơ; lưu bền bản nháp trước kích hoạt; kiểm tham số ở lúc tạo run | pytest teach 371 · ui-v2 817 · Cowork 177 · host 383+19 · contracts-check OK · nợ TD-0933…0961 · `docs/_handoff/teach-recorded-workflow-e2e-stage-2-done.md` |
| 2026-10-22 | **teach-recorded-workflow-e2e** merge MCP `4e55923` (phân loại đọc/ghi, điểm gửi sớm nhất): `edge_dispatch` giữ bản tách, luật ghi MCP chuyển vào `_replay_material`; chạy thử không bao giờ đi đường xác nhận; lưu danh sách bước cập nhật `effect` | pytest 672 pass (1 đỏ có sẵn) · gateway 91 · host 402 · extension 221 · nợ TD-0931/0932 |
| 2026-10-22 | **Lỗi CI: SSO tái dùng phiên tài khoản test (`fix/v3-sso-session-reuse`, spec `v3-identity-access-layer` D-4 sửa đổi, T-4c)**: gốc = BFF không kiểm IdP của danh tính trả về + sổ T-4b chỉ biết phiên do chính BFF tạo (phiên form Keycloak của Cowork/account console/cookie sổ mất ⇒ đăng nhập lặng lẽ thành tài khoản test hoặc kẹt `different_user_authenticated`). Sửa ở BFF: lượt dò `prompt=none` trước SSO kết thúc mọi phiên Keycloak còn lại của trình duyệt; kiểm `/auth/me.identity_provider` sau SSO, lệch ⇒ thử lại một lần, lệch lần hai ⇒ `/login?error=sso_identity_mismatch`; metric `agentos_bff_sso_guard_total`. Ma trận Keycloak 24.0.5 vs 26.3.3 (giống nhau; giả thuyết KC24 không tái hiện). Runbook IA-5; nợ TD-1014…TD-1017 (lệch phiên bản KC CI/kind, DB kind dùng chung). Chưa commit | `docs/_handoff/v3-sso-session-reuse-fix.md` · BFF 278 passed (Pass 5) · ui-v2 1052 · `make e2e-sso` 18/18 ×3, ca mới đỏ khi tắt lượt dò |
| 2026-10-22 | **Sửa sau deploy !17 (boot log CI)**: TD-1218 — ETL dịch tên worker v2 qua luật persona của registry (19 worker đổi tên, 0/51 bị bỏ qua; không workflow nào hỏng); TD-1219 — seed usecase đi qua MỘT luật sở hữu, không bao giờ xoá/ghi đè version, provenance v2 `seed`→`v2:seed`. CI: CERTIFIABLE, lượt 2 = 0 dòng. Boot log sạch cần deploy MR này. | `docs/_handoff/v3-ci-etl-done.md` |
| 2026-10-22 | **Khôi phục FAQ + quản trị KB (`kb-faq-admin-restore`) — Stage 1 xong** (T-1…T-8, T-10): golden sinh FAQ 20 văn bản + held-out + runner/score/report (baseline v2-Sonnet 2,13 FAQ/mục, phủ mục 80,6%); gate mới *đáp án chỉ là tiêu đề* / *câu hỏi thiếu điều kiện* + giữ FAQ trùng gần cùng văn bản (0/219 false-block trên FAQ v2-Sonnet, OQ-8); context R-2 + 5 setting `kb.faq.*` (biến thể prompt A/B, `reasoning_effort` override qua gateway); ETL giữ `ocr_review` + kiểm vocabulary + reconcile phân bố; menu KB admin lên vị trí 3; BFF cắt khoảng trắng username; "4 mắt" thành dữ liệu theo bước `sod_mode=no_self_edit`, mặc định tắt (= v2); giữ trang JS-stub ở `incomplete` + metric `agentos_kb_derive_max_tokens_hit_total`. **OCR trên CI đã sửa** (coordinator, OQ-2): 14 văn bản `long_chau` `processing→ocr_review`, dry-run lại = 0. Nợ TD-1300…1320. Còn: Stage 2–4 (T-9, T-11…T-16). | nhánh `fix/v3-kb-faq-admin-restore` · `docs/_handoff/kb-faq-admin-restore-stage-1-done.md` · pytest golden/gate 81 · etl/doc 51 · approval 71 (+1 đỏ sẵn TD-1313) · `test_kb_faq*` 441 · settings 56 · etl_v2 113 · release_check 60 · vitest 1058 · `check:fe` 0 · bff check 0 · contracts-check OK |
| 2026-10-22 | **`kb-faq-admin-restore` — Stage 2 xong + T-13** (T-9 lệnh sinh lại chỉ FAQ máy chưa ai chạm, `faq_publish` bảo vệ FAQ người chạm; T-12 bước `faq-golden` trong `kb_release_check`; T-13 UAT pack 54 dòng + lane `kb-uat` 15/15 trên kind). Sửa worker crash sandbox do import metric (TD-1325). Nợ TD-1321…1325. Còn: T-11 (đang đo), T-14…T-16. | `docs/_handoff/kb-faq-admin-restore-stage-2-done.md` · pytest regen 7 · release_check 78 · `test_kb_faq*` 448 · re-ingest 553 · `check:fe` 0 · lane kb-uat 15/15 |
| 2026-10-22 | **`kb-faq-admin-restore` — review pass 1 + cổng sẵn sàng UAT**: giữ FAQ trùng gần neo theo FAQ sống của văn bản (không thả lại khi sinh lại, P1); vòng hỏi lại kiểm cả 2 lý do R-3 (P2); nhãn `etl_ocr_status_repair`. T-15 `scripts/kb-uat-ready.sh` (chỉ-đọc, NOT_CHECKABLE ⇒ đỏ). R-14 sửa `kb-v2-v3-diff-data.md`. Nợ TD-1326…1331. Còn: T-11 đang đo, T-14, T-16. | `docs/_handoff/kb-faq-admin-restore-review-pass-1.md` · `-stage-4-ready.md` · `test_kb_faq*` 452 · nhóm approval/release/etl/doc/settings 469 (+1 đỏ sẵn TD-1313) · vitest 1061 · bff 261 |
| 2026-10-22 | **`kb-faq-admin-restore` — sửa R-4 (§13.3)**: golden V0 trên H100 cho thấy R-4 giữ nhầm 73/135 FAQ (42 FAQ khớp tham chiếu v2 mà bản giữ lại không khớp) vì chỉ dựa cosine e5 câu hỏi. Nay chỉ giữ khi cosine ≥ τ **và** span đáp án chồng nhau (helper chung `faq_span_overlap`, golden và cổng dùng chung). Runner golden: sửa 2 lỗi phát hiện xong sớm (settle). Ma trận T-11 đang chạy. | `docs/_handoff/kb-faq-admin-restore-stage-2-faq.md` §R-4 fix · `test_kb_faq*` 461 · release_check+uat_ready 86 |
| 2026-10-22 | **`kb-faq-admin-restore` — ngoại lệ Sonnet cho sinh FAQ (B duyệt 2026-10-22, ADR-0084)**: tier `faq` (cấu hình env, không default trong code, cấu hình sai ⇒ lỗi to tiếng, không failover) chỉ cho `kb_derive`, bật theo tenant bằng setting `kb.faq.faq_tier_tenants` (UI + audit, mặc định rỗng = H100); che PII trước khi gọi; `ai_invocations` ghi provider. Rules §4.1 trỏ ADR-0084. Phụ thuộc CI: DevOps đặt key Anthropic vào Vault. | `docs/_handoff/kb-faq-admin-restore-stage-3-sonnet.md` · test faq tier 12 · settings admin 46 |
| 2026-10-23 | **`kb-faq-admin-restore` — đồng bộ tài liệu**: hướng dẫn VN/EN (setting `kb.faq.faq_tier_tenants`, quy tắc trùng R-4, trỏ UAT pack); TD-1332…1335; spec §Tasks/Changelog/AD/Reviewer Log. U-4 xong: golden chat CI strict 0,9564 / excl_qa 0,9888. T-11 đang đo (V0–V2 trượt duy nhất cổng phủ v2: 0,36–0,38). | spec + `docs/techdebt/TECHDEBT.md` |
| 2026-10-23 | **`kb-faq-admin-restore` — R-4 v2 + kết quả T-11**: dry-run sinh lại trên kind giữ nhầm 339 FAQ khác chủ thể cùng một đoạn (danh sách sản phẩm). Viết lại phân tích (§13.3 lần 2): thêm tín hiệu "chủ thể câu hỏi" (`faq_gate_text.distinct_subjects`, từ khuôn câu là dữ liệu); replay còn 15 cặp giữ, đều là cặp viết lại thật. Regen báo `section_unverifiable` thay vì bỏ qua im lặng (TD-1336). T-11: không biến thể nào đạt phủ v2 ≥ 0,90 (tốt nhất 0,644; R-4 v1 0,370→0,575); V5 Sonnet BLOCKED (thiếu key), V6 Glimmer BLOCKED (Mac quá chậm). | `-stage-3-golden.md` · `-stage-2-faq.md` §R-4 v2 · `test_kb_faq*` 262+214 |
| 2026-10-23 | **`kb-faq-admin-restore` — review pass 2**: chặn đường Sonnet ngoài ADR-0084 (`check_opt_in_route`: tier `faq` chỉ khi tenant opt-in + qua gateway che PII, P1); regen preflight tier trước khi ghi (P2); R-4 dùng văn bản đã nạp theo tenant; ngưỡng span chung. Từ số/thứ tự là selector (fixture). Dry-run kind: 43 FAQ chọn (từ 366), giữ trùng 16 (15 đúng). E2E quick: golden2/parity/sso/mcp_admin/teach_byot/device1/device_recon PASS; TD-1342. TD-1337…1342. | `-review-pass-2.md` · `test_kb_faq*` 480 · tier/release/settings/llm 138 |
| 2026-10-23 | **`kb-faq-admin-restore` — chốt T-11 + tài liệu cuối (MR vào `ci`)**: ma trận golden FAQ trên kind/H100 (V0…V1-R4b) — **không biến thể nào qua cổng phủ R-1** (cuối 0,589, tốt nhất V4f 0,644 vs 0,90; chạm `max_tokens` 1), giữ mặc định code; V5 Sonnet BLOCKED (khoá trống), V6 Muse Glimmer BLOCKED (llama-server ~14 tok/s). Phủ v2 0,377 → 0,589 nhờ sửa R-4. Golden chat kind không thoái lui (strict 0,8797 → 0,9474, `excl_qa` 0,931 → 0,977, 0 leak). E2E kind `6178829`: kb_uat 15/15, kb 13/15 + kb_admin 29/32 đỏ sẵn. T-11 ✅, T-14 🔄 (dry-run, `--apply` chờ OQ-6), T-15 🔄 (TD-1327), T-16 ✅. Chờ B: cổng R-1 (đề xuất tier Sonnet ADR-0084 — suy ra, chưa đo trên v3), thinking low, cổng max_tokens | `-stage-3-done.md` · `-stage-4-done.md` · spec §Design-6/§Verification |
| 2026-10-23 | **`kb-faq-admin-restore` — R-16/T-17 sinh FAQ theo khía cạnh** (B 2026-10-23: "làm nhiều vào để sinh sẵn nhiều FAQ"): lượt 1 liệt kê khía cạnh + span kiểm deterministic (taxonomy là dữ liệu), lượt 2 sinh FAQ theo khía cạnh; cùng một lời gọi derive và mọi cổng; `kb.faq.generation_mode` mặc định `single`, K/N/cap qua setting (UI + audit). Chờ kind để đo V7/V8. | `-stage-5-aspect.md` · test aspect 9 · faq+settings 288+257 |
| 2026-10-23 | **`kb-faq-admin-restore` — review pass 3 (T-17)**: một khía cạnh lỗi không còn làm mất FAQ của các khía cạnh khác (P1, đếm `failed`, chỉ raise khi mọi lượt 2 lỗi); nhãn khía cạnh tự do được làm phẳng + giới hạn 80 ký tự; đếm `duplicate`. TD-1344, TD-1345. | `-review-pass-3.md` · aspect 13 · faq+settings 277+272 |
| 2026-10-23 | **`kb-faq-admin-restore` — T-17 ✅, T-18 ✅ (đo R-16 trên kind/H100)**: V7 (aspect, K=8, N=2, thinking tắt) phủ v2 **0,743** (mặc định single 0,589, V4f 0,644), FAQ/mục 1,49 → 2,86, 0 lần chạm `max_tokens`, ~3,7 lời gọi + ~2,8× thời gian mỗi mục; V8c (thinking low, 16000) 0,753 với ~6,4× thời gian của V7; V9 (K=16) 0,730; V8/v8b vô hiệu (host restart, Temporal tồn đọng). **Không biến thể nào qua cổng 0,90** → setting kind trả về mặc định, code ship `single`; B-4 (bật V7 trên CI qua UI cài đặt) + B-1 (Sonnet) chờ B. Golden chat kind trên mặc định strict 0,9511 / `excl_qa_sheet` 0,977, 0 leak (không thoái lui); `kb_uat` 15/15 trên image cuối. Sửa histogram lời gọi/mục (`e99bb225`), preflight `scripts/kind-drain-temporal.sh` (18 workflow terminate, 42 schedule tạm dừng/mở lại). TD-1346…TD-1348. T-19 🔄 (MR) | `c8e7cefe` · `80684388` · `e99bb225` · `ae10c106` · `docs/_handoff/kb-faq-admin-restore-stage-5-measure.md` · spec §Design-11 |
| 2026-10-22 | **TD-1216 — approval không guard không còn tự duyệt (B)**: engine Temporal coi approval thiếu `guard` là cần người duyệt (fail-closed), khớp engine dev; luật nằm ở `specs/guard.barrier_skip`, gated `approval-no-guard-failclosed-v1` (history cũ replay nguyên). Ảnh hưởng: node "Duyệt" Dạy việc + 4 template có approval không guard (`bank.reconciliation.v1`, `contract_review.s4.v1`, `hr.payroll_anomaly.v1`, `loss_detection.s3.v1`) nay chờ người. Đóng GAP-2 của `agentic-runtime`. | nhánh `fix/v3-approval-step-no-guard`; `services/tests/test_approval_no_guard_failclosed.py` |
| 2026-10-22 | **v2 → v3 CI dứt điểm (B)**: TD-1206 — ETL và `scripts/v2_import.py` dùng MỘT quyết định `v2_import.classify_workflows`; 16 workflow sang v3 dạng `skill_spec` + 15 version (7 nối `1.0.1`), 9 recording, 27 run/81 step, 59 workflow bỏ kèm lý do; CERTIFIABLE, lượt 2 = 0 dòng. TD-1209 dry run kiểm mọi unique index. TD-1207/1208 hết tenant `''`/`ho` (migration `tenant_id_not_blank`, cần redeploy api+worker). TD-1211 converge RBAC cộng-thêm (sự cố `kb.read` 403 do worker image cũ, đã khôi phục). Delta KB cuối xong, verify 63/69 (đã giải thích hết). v2 CI có thể retire — việc của B/DevOps. | `docs/_handoff/v3-ci-etl-done.md` |
| 2026-10-22 | **ETL v2 CI → v3 CI — TD-1202 (B)**: `frt` là hội sở duy nhất (bỏ `ho`, gộp `ho→frt`), worker/skill lấy tenant theo workflow dùng (`tenant_home.py`, trùng tenant → `frt` + nêu tên); map id worker v3 đổi tên trong `naming-map.json`; TD-1203 sửa. Nhóm identity ghi lên v3 CI — CERTIFIABLE, chạy lại 0 dòng. Workflows/recordings/runs DỪNG: ETL chép definition v2 thô (TD-1206, cần B); lượt thử đã khôi phục 21 workflow seed + archive 23 workflow thô. Nợ TD-1206…1210. | `docs/_handoff/v3-ci-etl-done.md` |
| 2026-10-22 | **ETL v2 CI → v3 CI (kb-v2-port T-24 ✅, T-41 một phần)**: KB v2 CI chuyển sang v3 CI — CERTIFIABLE (dòng + checksum), chạy lại 0 dòng, 306/306 file, vector PASS sau reembed, verify 67/69 (2 lỗi y hệt trên v2, TD-1205); golden CI qua BFF strict 0.9564 (v2 0.9600), excl_qa 0.9888, 0 leak. Sửa R-25 `tenants.parent_slug` (+ test). Workforce chưa ghi — chờ B (TD-1202). Nợ TD-1200…1205. | `docs/_handoff/v3-ci-etl-done.md` |
| 2026-10-22 | **Danh tính & quyền v3 (`v3-identity-access-layer`) — implement stage 1–2 + tài liệu (T-7)**: user mới có đúng một group `/chains/*` tự nhận `tenant.member` (`kb.read`, `intent.route`, `intent.confirm`, là DATA trên ma trận RBAC) ⇒ hết "mọi trang 403" trên CI; `provision_ain_realm.py` thành desired state (`--plan`/`--apply`+verify, đóng phần code TD-0634); `migrate_client_roles_v2_to_v3.py` một lần (OQ-2); BFF `prompt=login` + logout back-channel; FE khung "Chưa có quyền" + 403 `PERMISSION_DENIED`; runbook IT `identity-access-runbook.md`, checklist §11 IAM, K-3 của CI vòng 4 ghi superseded; ledger TD-1000…1009. Chưa: T-6 E2E kind, T-8 review/MR, IT chạy trên `ain-dev` | `v3-identity-access-layer-stage-{1,2}-done.md` · pytest 629 + 377 passed · BFF 240 · ui-v2 1051 |
| 2026-10-22 | **KB v2→v3 tạm dừng (B)**: TD-0716 code xong — công tắc riêng cho cổng bằng chứng KB `kb.answer.evidence_gate_decision` (mặc định TẮT như v2, DB là nguồn chính; decision tier toàn cục giữ cho Intent Gateway). Còn lại: đo lại golden; chờ merge !11 (đã merge), key rerank/card #2, T-24, T-25; rotate key TD-0714 | MR !13 · `kb-v2-port-s5-td0716.md` |
| 2026-10-22 | **TD-0801 Done (MR !12)**: đăng nhập mật khẩu qua BFF vẫn do core throttle + audit — BFF gọi `/internal/bff/login/check` trước grant (cùng bucket với core `/auth/login`, 429 + Retry-After) và `/audit` sau grant (`login`/`login_failed` + ip/UA/lớp lỗi); Bearer `AGENTOS_BFF_INTERNAL_TOKEN`, ingress 403, không proxy; core không trả lời ⇒ 503. UI 429 ⇒ "Đăng nhập sai quá nhiều lần…". Còn: CI cấp `AGENTOS_BFF_INTERNAL_TOKEN` cho bff + api | `make e2e-sso` 13/13 · kind 10×401→429 + audit rows · bff 229 · ui-v2 655 · pytest guard 10 |
| 2026-10-22 | **KB v2→v3 S5**: review T-22 3 vòng (0 P0, 0 P1 mở; TD-0708/TD-0710 xong: bỏ `tenant_id` khỏi response KB, chuỗi duyệt FAQ theo danh mục, four-eyes); ledger TD-0714…0730; MR vào `ci` (T-24/T-25 chờ B) | `kb-v2-port-stage-5-done.md` |
| 2026-10-22 | **KB v2→v3 S4 (kind, H100)**: T-20 ETL local đạt (dry-run PASS → ghi → chạy lại 0 dòng → verify 69/69), v2 kind đã `docker stop`; T-21 golden **chưa đạt** sàn v2 (strict 0.913/0.921 vs 0.960/0.970) — gốc chính: cổng bằng chứng `decision` từ chối câu trả lời được (TD-0716, B quyết); guard R-7 PASS, leaks 0, tool_calc 1.0; T-19 bỏ qua (chưa có endpoint, TD-0704). Reranker local = TEI host vì key Marketplace bị 403 (TD-0715) | `kb-v2-port-stage-4-done.md` |
| 2026-10-21 | **teach-recorded-workflow-e2e Stage 1** (lõi T-2…T-7): tham số có kiểu + một validator + API danh sách bước (gợi ý nhiễu tất định, `recording_invalid` khi xoá bước gửi); map fan-out + param set + khoá hồ sơ R-20; chạy thử trên máy `replay_test` + bằng chứng trial; kiểm phiên trước giờ bắn + mở đăng nhập + `login_timeout`; `notify_send` thật (TD-0662 Done) + người nhận + tóm tắt cuối lượt; sự kiện phiên dạy SSE + `draft_version` 409; gateway/host/extension: hồ sơ cách ly, kiểm tài khoản, chạy thử không gửi | pytest teach 290 pass · hồi quy 4188 pass (8 đỏ có sẵn chứng minh trên `5f65119`) · gateway 91 · host 398 · extension 206 · nợ TD-0900…0930 · `docs/_handoff/teach-recorded-workflow-e2e-stage-1-done.md` |
| 2026-10-21 | **teach-recorded-workflow-e2e Stage 0** (nhánh `feat/v3-teach-recorded-workflow` xếp trên MCP): hợp đồng OpenAPI 13 route + kind job `replay_test/session_probe/open_login` + schema tham số có kiểu; ADR 0090 (map fan-out) / 0091 (danh sách bước ≠ op-chain); 6 bảng mới + `edge_jobs` mở rộng; fixture tổng hợp T-0 (chờ file thật của B) | contracts-check 0 · migrations 28 pass · scan CLEAN · `docs/_handoff/teach-recorded-workflow-e2e-stage-0-done.md` |
| 2026-10-21 | **KB v2→v3 chuẩn bị S4**: lane `kb_admin` + `make e2e-kb-admin`; user `hr.operator/lead/approver` cho realm local; reranker tạm qua FPT AI Marketplace (TD-0709, key ở secret.yaml gitignore); script `scripts/kb-v2-port-s4.sh` | `kb-v2-port-s4-prep.md` |
| 2026-10-21 | **KB v2→v3 S3 xong**: 69 thao tác KB vào OpenAPI + test phủ route; màn cài đặt "Kho văn bản" (DB là nguồn chính, đã nối runtime) + tenant cha; KbAdmin 11 tab + KbChat; 23 cổng eval. Cổng: 7633 pass, 5 đỏ có sẵn trên base; 1 regression (quét TLS nhận nhầm PyMuPDF) đã sửa ở tầng scanner. Reranker tạm dùng FPT AI Marketplace như v2 (TD-0709) | `kb-v2-port-stage-3-done.md` |
| 2026-10-21 | **KB ETL qua `etl_id_map`** (T-9b, ADR-0069 §4): id v3 mới hoặc nhận theo khoá tự nhiên, lượt sau tra map, viết lại mọi khoá ngoại kể cả trích dẫn trong chat; watermark từng thực thể; `pham_vi`→`admin_area`. 115 test | `kb-v2-port-t9b.md` |
| 2026-10-21 | **KB v2→v3 S2 xong**: đường trả lời (chặn câu thiếu trích dẫn), FAQ + chuỗi duyệt theo danh mục, từ điển + hỏi lại qua Intent Gateway, API tài liệu/feedback/chưa trả lời/danh mục/worklist. Cổng: 6307 pass, 15 đỏ (2 có sẵn, 13 chờ S3 T-18) | `kb-v2-port-stage-2-done.md` |
| 2026-10-21 | **KB v2→v3 S1 xong**: truy hồi gộp 3 nguồn + rerank; ingest/OCR/bảng; embedding `openai_compat` + rerank vLLM + reembed; ETL fail-loud + dữ liệu mới + MinIO + verify; golden đã làm sạch (ngoài git). Cổng: 3941 pass, 27 đỏ (2 có sẵn, 25 chờ S2) | `kb-v2-port-stage-1-done.md` |
| 2026-10-21 | **KB v2→v3 (`kb-v2-port`) S0 xong**: guard thêm fingerprint policy vào khoá cache; 11 migration KB của v2 + `tenants.parent_slug`; 17 khoá cấu hình + 33 metric `agentos_kb_*` + PyMuPDF; Helm card #2 (guard 0.45 · reranker 0.08 · embedding 0.08); tài liệu DevOps; ADR 0074–0082. pytest 691 pass (1 đỏ sẵn trên `ci`, TD-0703) | `kb-v2-port-stage-0-done.md` |
| 2026-10-21 | **MCP R-13 — B chốt TD-0674/0675/0676**: bản ghi phân loại đọc/ghi lúc dạy (recorder Cowork + form Dạy việc "Loại thao tác"; chưa phân loại ⇒ ghi), bước ghi luôn dừng trước điểm gửi, điểm gửi = bước đổi trạng thái SỚM NHẤT (gồm postback `select`, cờ `navigates`), duyệt thường trực mất hiệu lực khi người tạo mất `devices.link`. Review Pass 3: 0 P0, P1 phân loại siết. Nợ mới TD-0689…0694 | pytest 1104 pass (2 đỏ có sẵn TD-0690) · ui-v2 689 · extension 201 · Cowork 131 + Rust 366 · kind: mcp_onboarding 49/50 (TD-0662), mcp_admin, device2, device_recon 26/26, golden2 49/49, sso 10/10, device1 48/48 · MR !14 · `docs/_handoff/mcp-enablement-review.md` |
| 2026-10-21 | **MCP review Pass 2** (toàn nhánh vs `ci`): 5 P1 + 7 P2 + 8 P3 vá kèm test đỏ khi gỡ — điểm gửi bỏ qua dấu trước ô nhập; khối `confirm` hỏng bị từ chối (cả ≤ trần); cổng R-5 khi ghim bản nháp + nhận diện bước gửi theo hình; làm mới danh mục không hạ ghi→đọc (`label_drift`); kiểm lại `compiled_effects` lúc chạy; Cowork không quyền emit; `base_url` khoá ở `legacy_http`; ref dùng một lần, `issued_at`, origin, lease; gateway allow-list + `audiences` + rate limit. Chưa chạy lại trên kind (cluster đang bận) | `docs/_handoff/mcp-enablement-review.md` · spec Reviewer Log Pass 2 · nợ TD-0674…0688 |
| 2026-10-21 | **MCP R-13 AD-R13-1** — điểm gửi biểu mẫu trên máy không còn suy từ thứ tự bước: recorder Cowork đánh dấu `submits` (control submit, Enter ⇒ nút mặc định); không dấu ⇒ dừng trước bước đổi trạng thái đầu tiên sau khi bắt đầu điền. TD-0664 Done | test (a)/(b)/(c) đỏ khi gỡ · extension 186 · kind `mcp_onboarding` 49/50 (chỉ TD-0662) |
| 2026-10-21 | **MCP R-13 — xác nhận trước khi gửi biểu mẫu trên máy** (B chốt OQ-R8-1 trong chat): máy dừng trước nút gửi, Portal/Cowork hiện tóm tắt, server ký tham chiếu gắn (run, bước, băm tóm tắt, máy); tự duyệt thường trực có audit, thu hồi, cờ tenant; đổi quy trình ⇒ hỏi lại. Đã có: hợp đồng + spec · core (2 bảng, `devices/write_approvals*`, route nội bộ + Portal, cờ `devices.standing_approval_enabled`) · edge-gateway chuyển `approval_request` cho core và đẩy `approval_result` + ref · Cowork: host áp trần L2, dừng trước nút gửi, tự kiểm tham chiếu; extension dừng/tiếp theo job; hộp việc + cửa sổ quyết định · Portal: Phiếu duyệt (xác nhận), Thiết bị (tự duyệt + thu hồi), nhãn cờ; hướng dẫn VN/EN · lane `mcp_onboarding` C/X/S/I/V với host giả lập áp trần pack | `docs/specs/mcp-enablement.html` R-13 · contracts-gen sạch · pytest PG 451 pass · gateway cargo 88 · host cargo 359 · extension 181 · Cowork UI 130 · ui-v2 683 · kind: mcp_onboarding 49/50 (chỉ TD-0662), mcp_admin 6/6, device_recon 25/25, device2 60/60, device1 48/48; nợ TD-0664…0673 · `docs/_handoff/mcp-enablement-r13.md` |
| 2026-10-21 | **MCP S3 trên kind** (nối SSO + H100, transport `gateway`): 12 lane — golden2 49/49, teach_byot, device1 48/48, device2, device_recon, parity, sso, teach 19/19, kb 15/15, intent_chat 0.971 (gate PASS), mcp_admin 6/6, mcp_onboarding 28/29 (notify noop có sẵn, TD-0662); conformance qua cổng 0 FAIL; 8 lỗi sửa tầng gốc; nợ TD-0659…0663 | `docs/_handoff/mcp-enablement-s3-done.md` |
| 2026-10-21 | **Sửa đăng nhập CI (`fix/v3-login-single-client`, spec `v3-sso-login` T-9)**: một client `agentos-bff` cho SSO + mật khẩu + refresh; lỗi cấu hình client ⇒ 503 `login_misconfigured` "Cấu hình đăng nhập chưa đúng" (không còn "sai mật khẩu"); kind dùng `agentos-bff` confidential như CI (TD-0800 Done, TTL local 90 s). Review Pass 2: vá 2 P2 + 2 P3; mở TD-0801 (P1, throttle/audit đường mật khẩu — chờ B), TD-0802, TD-0803. Còn: IT bật Direct access grants trên `agentos-bff` (`ain-dev`) | `make e2e-sso` 13/13 · parity 20/20 · teach 19/19 · kb 15/15 · intent_chat PASS · bff 218 · vitest 654 · pytest auth 31 |
| 2026-10-21 | **LLM local chuyển sang H100**: overlay kind (api + worker) gọi vLLM H100 công ty cho mọi tier (text `gemma-4-26B-A4B-it`, guard `gemma-4-E4B-it`), bỏ FPT Cloud Marketplace; mở egress `10.206.137.95:8090` (trước đó NetworkPolicy chặn dải 10.0.0.0/8 nên pod timeout). Logprobs tier decision đã kiểm trên H100 | `infra/helm/agentos-{api,worker}/values-local.yaml` |
| 2026-10-21 | **MCP enablement S0–S3** (spec `mcp-enablement`, nhánh `feat/v3-mcp-enablement`, nối trên SSO): `action` sở hữu op `tool_call` (ADR-0073), một cổng `mcp_gate`, agentgateway + catalog sync, admin MCP (R-12), chat/Dạy việc đề xuất bước MCP, R-8 bước ghi bằng bản ghi có đọc lại kết quả, mẫu `agentos-mcps` + bộ kiểm conformance; nợ TD-0639…0658; OQ-R8-1 chờ B | `docs/_handoff/mcp-enablement-s3-code.md` · pytest PG 1959 pass (8 đỏ có sẵn) · vitest 648 |
| 2026-10-21 | **SSO v3 (`v3-sso-login`) xong trên kind**: tenant người dùng chỉ từ group `/chains/*` (TD-0628 Done), nút SSO + `kc_idp_hint` qua BFF, trang "chưa gán đơn vị", đăng xuất SSO, panel admin "Đăng nhập SSO", Cowork. `make e2e-sso` 10/10 ×3, 10 lane kind xanh; review Pass 1: 0 P0/P1, vá 1 P2 (`next` redirect) + 1 P3; ghi TD-0629…0638. Còn: B thử SSO thật trên CI sau merge | `v3-sso-login-s3-done.md` · `v3-sso-login-review.md` |
| 2026-10-21 | **CI vòng 3**: danh sách DevOps/IT chuẩn bị cho SSO (S-1…S-4; phần SSO của realm đã sẵn từ v2) và agentgateway (M-1…M-5) | `ci-v3-bringup-fixes.md` §Round 3 |
| 2026-10-21 | **Đợt qua đêm xong** (spec `overnight-debt-burndown`, T-1…T-6 ✅): sổ nợ Done 180 → 429, Open ~370 → 116 (P1 11); toàn bộ lane kind xanh trừ 1 ca teach chập chờn có sẵn (TD-0623); KB 0.733 → 0.767; intent 1.000 / false-run 0 | `overnight-debt-burndown-report.md` · MR !8 |
| 2026-10-21 | **S4 senior review** đợt qua đêm: 0 P0/P1; vá 2 P2 (TableRef ngoài tenant ở run start, khoá throttle băm) + 2 P3; ghi TD-0624…0627 | pytest 802 · vitest 632 · bff 144 · gateway 80 |
| 2026-10-21 | **S3 kind**: golden2 50/50 · teach_byot · device1 · device2 60/60 · device_recon 25/25 · parity · kb 15/15 · intent 1.000 / false-run 0 · KB strict 0.733→0.767, trích dẫn 1.000, 0 leak · guard held-out recall 100% · pgvector 0.8.7. Teach 1 ca chập chờn có sẵn (TD-0623) | `overnight-debt-burndown-s3-done.md` |
| 2026-10-21 | **CI v3 vòng 2**: DevOps đã sửa template/Vault/mạng/Ingress — 6/6 pod OK, `/api` + `/` 200; còn R2-1 Ingress bff/edge sai port (503), R2-2 host CORS/gateway (3 MR env.ci !2), R2-3 OIDC BFF, R2-4 token edge cho api trước khi deploy MR !8 | `ci-v3-bringup-fixes.md` §Round 2 |
| 2026-10-21 | **S2 infra**: creds CI đổi tên (TD-0434), nâng pgvector (TD-0257 — kind cần rebuild), dọn rule FE v1 | secret-scan BLOCK 0 |
| 2026-10-21 | **S2 apps**: Cowork/extension/gateway — sửa tiếp theo đợt S2-6E | cargo + vitest extension xanh |
| 2026-10-21 | **S2 FE**: quyền + xác nhận màn nhân viên số, bảng Kích hoạt dùng teachReducer, định dạng lỗi chung | vitest 632 · check:fe |
| 2026-10-21 | **S2 test**: harness (clone riêng + dọn clone sót), test lệch neo lại theo code, test mới cho từng bản sửa | — |
| 2026-10-21 | **S2-1/S2-5/S2-6 backend**: lô nợ api/runtime/AI/KB/migration — chi tiết từng TD ở handoff s2-1/s2-6 | test từng nhánh đỏ-khi-gỡ; guardrail toàn repo sạch |
| 2026-10-20 | **S1-b** intent: hỏi lại khi tên quy trình gần trùng, grounding không dấu; lane E2E tự dọn — golden 1.000, held-out mù 0.927 (TD-0618) | kb 15/15 · device_recon 25/25 · 401 test intent |
| 2026-10-20 | **S1-e** test đỏ có sẵn: vòng import config, rò harness, lệch format report — suite PG 98 → 76 ID đỏ (TD-0193/0203/0551; còn lại TD-0617) | `overnight-debt-burndown-s1-e.md` |
| 2026-10-20 | **S2-4** ui-v2/bff/tài liệu: ratchet token FE vào check:fe, 6 dòng Done, nâng React + react-query, guide thêm Thiết bị/Nhân viên số | vitest 597 · bff 142 |
| 2026-10-20 | **S2-3** hạ tầng/script/contract: 20 dòng Done, deploy-fast hết exit 143, cổng assert-real-llm, ratchet token FE + psycopg thô | scripts/ci/tests 390 passed (1 đỏ do file đang sửa của agent khác) |
| 2026-10-20 | **S2-2** máy/gateway/extension: huỷ liên kết thu hồi phía server, tách channel.rs, lô 11 dòng P2/P3 | lane trình duyệt 60/60 · test device 243 |
| 2026-10-20 | **S1-c** bảo mật: key object theo tenant, WS chỉ dùng ticket, vá bypass denylist BFF (TD-0198/0148/0562) | backend 1258 passed (10 đỏ có sẵn) · ui-v2 590 · BFF 142 |
| 2026-10-20 | **S1-f** render-helm v3, policy user-profile Keycloak, undo lượt chat đầy đủ (TD-0142/0425/0169) | test_deploy_render_helm · test_provision_keycloak_user_profile · test_chat_undo_full_snapshot |
| 2026-10-20 | **S1-d** dữ liệu runtime: bulk insert fail-loud, infer-join theo sheet, worker __unattributed__, URL migrate riêng (TD-0235/0195/0373/0473, 0318 một phần) | 384 passed; 9 đỏ giống baseline |
| 2026-10-20 | **S1-a** vòng đời job máy: run huỷ/hỏng không còn gửi job xuống máy, hết retry vô hạn (I-2, TD-0596/0601/0605) | 15 file test device: 246 passed |
| 2026-10-20 | **Đợt qua đêm S0**: kiểm 373 dòng nợ với code ⇒ Done 35 · Obsolete 18 · External 61 (giữ Open + owner) · Fix-now 259. Sổ nợ cập nhật theo kết luận | `overnight-debt-burndown-s0-{1..6}.md` |
| 2026-10-20 | Lane E2E `device_recon` (đường ống, 24/24) + `intent_chat` (cổng strict ≥0.95, false-run 0 — chưa đạt) | `make e2e-device-recon` · `make e2e-intent-chat` |
| 2026-10-20 | Cowork: deep link ghi cho bước Dạy việc, thẻ teach/status, báo đăng nhập — R-1/R-4/R-6 | cargo 295+18+8 · vitest 104 |
| 2026-10-20 | Dạy việc đề xuất bước làm trên máy + nút Ghi trên Cowork — R-3/R-4 | ui-v2 vitest 583; `test_teach_device_steps.py` |
| 2026-10-20 | Bước chạy trên máy theo bản ghi + file máy thành bảng — R-4/R-5/R-7 | test edge_dispatch/device_recordings/download_table xanh; lane `device_recon` 24/24 |
| 2026-10-20 | Intent chat chung cho Portal + Cowork (chạy / dạy / trạng thái) — spec `tax-reconciliation-onboarding` R-1/R-2 | golden intent 0.914–0.943, false-run 0–2 (TD-0613/0614 mở) |
| 2026-10-20 | Harness test PG: template tự migrate lại khi migration đổi (fingerprint) — hết đỏ giả do schema cũ | `test_pg_admin_template_fingerprint.py` |
| 2026-10-20 | **Đồng bộ tracker với code** (rules §1.10): mục 2 thêm onboarding đối soát thuế, CI v3, MR !5; số test chặng 2 cập nhật (edge 82, Cowork 294+18+8, extension 136 + lane 60/60). **CI v3**: 4/6 pod CrashLoop ⇒ gốc: typo `4096'` + `config.py` nuốt lỗi (TD-0609), thiếu khoá Vault, template Jenkins sai cho bff/edge; vá tạm ⇒ 6/6 Running, 4 MR env.ci (LLM sang H100) | handoff `tax-reconciliation-onboarding-stage-{1a,1b,2c,2d}-done.md` · `ci-v3-bringup-fixes.md` |
| 2026-10-20 | **CI v3 bring-up**: 4/6 pod CrashLoop ⇒ gốc + vá tạm ⇒ 6/6 Running; 4 MR env.ci (LLM sang H100); việc DevOps còn lại | `docs/devops-deployment/ci-v3-bringup-fixes.md` · TD-0610/0611 |
| 2026-10-20 | **TD-0612**: cổng pre-commit [H] `scripts/check-status-sync.sh` — code sản phẩm staged ⇒ phải kèm `tracker.md` ngày hôm nay; file sinh (tracker.html, architecture-status.html) phải đi cùng nguồn | thử tay 3 kịch bản (chặn / skip có lý do / thiếu html) |
| 2026-10-20 | **TD-0609**: `Settings()` không còn catch-all — env sai kiểu (vd `4096'` trên CI) làm pod dừng lúc boot và nêu tên biến thay vì rơi về `_Fallback` | `test_config_fail_loud.py` đỏ-khi-gỡ; 510 test config xanh |
| 2026-10-20 | **Ghi thao tác trên máy thật** (spec `cowork-recording-reliability`, B duyệt): Bắt đầu ghi mở Chrome / tab mới (tại URL người dùng nhập nếu có), đếm bước trực tiếp, Chrome cắt phiên (`target_closed` do extension khác) ⇒ gắn lại có giới hạn, giữ bước; captcha/OTP nhận diện chung ⇒ không lưu giá trị; mốc kết thúc đăng nhập. **KB-2 ✅** cổng thuế `rec_ec45ff999e0f` (37 bước, captcha + mật khẩu NULL). Lane extension 60/60, vitest ext 136 · app 91 · cargo 284+18+8; Cowork **0.1.17**. Ghi sổ TD-0606…0608 | `32fbac6` `9fa3bdb` `5b184a3` `dda183c` + commit này |
| 2026-10-20 | **Test máy thật Mac** (Chrome thật + Cowork): KB-1 liên kết · KB-4 bước máy (`run_06ae28babc0b423c`, sha256 khớp) · KB-5 `host_restarted` 1 s · KB-6 thu hồi 0,97 s — ✅; KB-2/3 chờ B. 13 lỗi luồng thiết bị (Keycloak scope, danh tính chủ máy, seq theo máy, gửi lại job, heartbeat khi chạy job, đẩy policy, level, presign, thu hồi) sửa ở app/gateway/server, Cowork **0.1.13**. Còn mở TD-0598…0605. Backlog: `docs/_handoff/device-real-machine-mac.md` | `384296f` `bc3f1fa` `f218327` `4cc30fd` |
| 2026-10-20 | **Stage 4 `v3-overnight-fe-device`**: rebase lên `origin/ci` (5 commit); E2E qua ingress: device2 17/17 · parity 20/20 · teach 19/19 · golden2 50/50 · device1 48/48 · teach_byot 25/25 sau khi terminate 91 run kẹt retry `edge_dispatch` (TD-0596 P1, B đồng ý); senior review Pass 1 0 P0–P1 (vá 2 P1 + 1 P2 + 1 P3; FE vitest 556/556); **R-4 ❌ tách làm sau** (T-27 picker FE vẫn ❌); ghi sổ TD-0588…TD-0597 | handoff `v3-overnight-fe-device-stage-4-done.md` · spec TO-4 🟡 · chờ commit/MR |
| 2026-10-19 | **TD-0579 đóng**: guard fail-loud step thiếu `id`/`type` + test red-when-reverted (9/9); 3 run kẹt đã terminate trên Temporal. **Đồng bộ tracker với code thật** (rule §1 bước 10 mới): flip T-3/T-4/T-6/T-7/T-9/T-43 ⬜→🟡 kèm bằng chứng cargo/vitest; spec `v3-overnight-fe-device` duyệt. TD-0580 (tách `workflow.py`) ghi ledger | `e3dfdac` + commit này |
| 2026-10-19 | `make e2e-local` (7 lane, tự chữa kind) · hướng dẫn demo `docs/demo/agentos-v3-local-demo.{md,html}` + seed · Cowork 0.1.9 cài máy dev (sửa cầu nối native host chưa được nối) — chờ B nạp extension | xem commit này |
| 2026-10-19 | MR !1 merge vào `ci` theo yêu cầu B; ADR-0071 ghi miễn RAI checklist tới trước deploy | `1a17d4b` |
| 2026-10-19 | B chọn 10A+11A → T-14 dựng lại tham số khi luật đổi, T-15 cổng cột theo từng bước; E2E O-1 kích hoạt **5/5**; `v3-stage3-unblock` đạt toàn bộ O-1…O-8 | xem commit này |
| 2026-10-18 | `v3-stage3-unblock` xong 4 stage: O-2…O-8 đạt qua ingress (gán chủ, chủ phiên, file mẫu sau F5, gia hạn đăng nhập, API `/teach`, máy bền vững); O-1 kích hoạt 3/5 — câu 10/11 chờ B. Tài liệu DevOps `docs/devops-deployment/agentos-v3-environment.{md,html}` | xem commit này |
| 2026-10-18 | MR draft !1 → `ci` · spec nháp `v3-stage3-unblock` (G-5, DE OQ-3, OQ nhỏ, TD-0436) chờ duyệt · TD-0471 (vitest 33→0) · TD-0511 (harness PG: lỗi kết nối 1964→0) | xem commit này |
| 2026-10-18 | Stage 2 `v3-teach-byot` + `v3-device-execution`: fix-teach (AD-5/6/7 + 7 lỗi generic), 20 đỏ do nhánh đóng, review 5 vùng (~25 bản vá), `awaiting_login` qua hợp đồng; E2E hồi quy xanh; chặn G-5 + DE OQ-3 chờ B | xem commit này |
| 2026-10-17 | 2 spec `v3-teach-byot` + `v3-device-execution` (theo outcome, song song) — chờ duyệt | xem commit này |
| 2026-10-17 | B chốt: Dạy việc + phân quyền người↔nhân viên số + BYOT cho phiên tiếp | `467d481` |
| 2026-10-17 | Full backend test so baseline: 0 đỏ mới, 8 đỏ cũ hết | `86af6b5` |
| 2026-10-17 | Big-bang P-7/P-8: 17 màn hình v2 trên ui-v2, `/admin/users` 503→200, tri thức KB dẫn xuất, E2E toàn bộ | `63f4deb` |
| 2026-10-17 | Big-bang P-2…P-6: bộ dịch v2 → pack, KB thật, recording, parity 3/3 PASS | `5765ab6` |
| 2026-10-17 | Spec `v3-v2-parity` (big-bang, bỏ v2) — B duyệt | `127970c` |
| 2026-10-17 | Lấy snapshot dữ liệu v2 từ CI về local + ETL rehearsal (dừng ở 4 agent hệ thống — chờ quyết định) | `8358ae4` |
| 2026-10-17 | Báo cáo gap v2 → v3 (`v2-v3-gap.md`) | `f651a3e` |
| 2026-10-17 | Cowork 0.1.8 — hết popup keychain liên tục (cache refresh token + ký chứng chỉ cố định) | `837fd2d` |
| 2026-10-17 | Bảng theo dõi có bản HTML (`tracker.html`, sinh từ .md) | `759b4ca` |
| 2026-10-17 | Sơ đồ kiến trúc v3 tô màu theo trạng thái (`architecture-status.html`) | `73e8ed6` |
| 2026-10-17 | Tạo bảng theo dõi dự án này | `49a3096` |
| 2026-10-17 | Cowork 0.1.7 — icon chỉ còn logo tròn RAI | `6da01c0` |
| 2026-10-17 | Cowork 0.1.6 — icon RAI từ artwork của B | `7a1e06c` |
| 2026-10-17 | Cowork 0.1.5 — giao diện v2 dùng chung component + token với portal | `50a7b9f`, `b5c6b41` · Playwright 6/6 |
| 2026-10-17 | Cowork 0.1.4 — nút Đăng xuất, `prompt=login`, lỗi duyệt dễ hiểu | `18dab98` |
| 2026-10-17 | Đăng nhập không cần `/etc/hosts` (realm ở `agentos.localhost`) — đóng TD-0469 | `2dee4af` · `verify-pkce-login.py` ALL PASS |
| 2026-10-17 | Tách người xin ≠ người duyệt (TD-0465), Idempotency-Key trả lại cùng run (TD-0466), sửa test double (TD-0467) | `2bee369` |
| 2026-10-17 | Golden 2 nghỉ phép E2E từ Cowork + cài app desktop | `2bee369` · golden 51/51 |
| 2026-10-16 | Golden 2 integ + senior review (Pass 6) | handoff `v3-golden2-leave-*` |
