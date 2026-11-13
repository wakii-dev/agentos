# v3-cowork-teach-device — agent `cowork` (TB O-1 Cowork side · DE O-1/O-2/O-3/O-4 machine side)

> Specs: `docs/specs/v3-teach-byot.html` (O-1), `docs/specs/v3-device-execution.html` (O-1…O-4)
> Orchestrator: `docs/_handoff/v3-teach-byot-device.md` · Branch `feat/v3-golden2-leave-cowork`
> FILES TO WRITE (mine, no overlap): `apps/cowork/**`, `apps/cowork-extension/**`
> Status: **DONE for wave 2** — gates below are command output, not narrative.
> Nothing committed, nothing pushed, no cluster touched.

## 0. Pre-flight (verified by command, not memory)

| Check | Result |
|---|---|
| `git remote get-url origin` | `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅ ends `aix-bo/agentos.git` |
| Branch | `feat/v3-golden2-leave-cowork` ✅ |
| `docs/_handoff/v3-device-be-done.md` | present, §3/§4 still "đang cập nhật" ⇒ the device contract was taken from `contracts/` + the real server code (see §2), which is what it says to do |
| Cluster / ports | nothing touched; no `kind-ho-agentops`, no `:5433`, no `frt-aix-bo`, no `docs/architecture/**` |

## 1. Location in the harness (rules §0) + canonical paths reused

| Harness component | What this slice adds | Canonical path reused (NOT a second path) |
|---|---|---|
| **Tool** (2) | the user's machine as a tool surface: record / replay in their own tab, file read | `contracts/schemas/edge-job.schema.json` kinds; one native-messaging envelope (`native.rs` ↔ `native.ts`) |
| **Security** (4) | device key in the keychain, policy-pack verification, directory grants, cookies and the presigned URL never leave the host | `keychain.rs`, `http.rs::apply_host_policy`, `safe_id`, `jobs::EXTENSION_PAYLOAD_KEYS` |
| **Governance** (5) | local enforcer deny-by-default; write ⇒ degrade-to-resolvable; owner required on activation | `enforcer.rs`, `POST /teach/{sid}/activate` (ADR-0058) |
| **Orchestration** (7) | device channel (lease, seq/ack, resume, backoff), one job at a time in the browser | `edge.rs` + `supervisor.rs` + `bridge.rs` |
| **Context** (1) | teach-by-conversation from Cowork, files chosen on the machine | existing `POST /teams/from-requirement`, `POST /teams/{sid}/chat`, `POST /uploads` |

Generated contract types are consumed **in place** via `#[path] mod contracts` →
`contracts/generated/rust/schemas.rs` (ADR-0067 §2). No hand-written copy of a wire shape.

## 2. Boundary contracts — read on BOTH sides, then pinned by a test

| Boundary | Source of truth (read) | Pinned by |
|---|---|---|
| Device channel frames (10) | `contracts/schemas/edge-frame.schema.json` | `edge.rs` tests (`parse_frame` / `frame_name`) |
| Job body | `contracts/schemas/edge-job.schema.json` | `jobs.rs::report` round-trip test |
| Policy pack | `contracts/schemas/policy-pack.schema.json` | `policy.rs` tests |
| Enrolment | `contracts/openapi/agentos-core.yaml` `DeviceEnroll*` + `services/api/routes_devices.py` | `device.rs::from_enroll_response` tests |
| Presigned upload grant | `services/runtime/devices/artifacts.py::presign_put` → `{url, method, object_key, bucket, expires_in, headers}` | `jobs.rs::the_content_type_the_server_signed_is_what_gets_sent_back` |
| Recorded step format | `services/runtime/skill_types/_schemas.py::RECORDED_STEP_SCHEMA` | `tests/native_bridge.rs::the_recorded_step_format_is_the_servers` + `tests/steps.test.ts` (both parse the Python source) |
| Native messaging envelope | `native.rs::{HOST,EXTENSION}_MESSAGE_TYPES` ↔ `native.ts` | `native_bridge.rs::the_two_sides_agree_on_the_envelope` + `native.test.ts` (each parses the other's file) |
| Host → extension payload keys | `jobs.rs::EXTENSION_PAYLOAD_KEYS` ↔ `sw.ts` | `native_bridge.rs::the_extension_reads_the_payload_keys_the_host_forwards` |
| Teach chat SSE | `services/api/routes_teams_chat.py` named events | `src/teach.test.ts` (the webview's one parser) |
| Activation | `services/api/routes_teach.py::TeachActivateBody` (worker_id required, 1..64) | `teach.rs::an_activation_without_an_owner_is_refused_before_the_request` |
| Waiting / retry | `services/api/routes_devices.py` `GET /devices/jobs/waiting`, `POST /devices/jobs/{id}/retry` | `src/ui/panels.test.tsx` |

**Frame-name mapping** (orchestrator prompt → the wire; the contract wins):
`progress` = `replay.event` · `result` = `replay.done`/`record.done` ·
`awaiting_login` = `*.done` with `status:"login_required"` → host reports the job as
`degraded` + `degrade_reason:"login_required"` · `ping` = `heartbeat` (WSS channel only,
not the native-messaging layer).

## 3. Three boundary defects found and fixed (all were silent-wrong)

| # | Defect | Why it mattered | Fix (one place) |
|---|---|---|---|
| **D-1** | `record_web` reported `succeeded` with **no `result_ref`**, but `record_web ∈ ARTIFACT_KINDS` server-side: `edge_dispatch._terminal_outputs` holds the report to `verify_result_ref(expected_key)` | every job-driven recording failed the step with “Kết quả từ máy không hợp lệ”, after the recording was already thrown away | `runtime.rs::upload_recording` — the steps JSON goes up as the artifact the server authorised, `recording` is kept only for what the window shows |
| **D-2** | the presigned PUT always sent `Content-Type: application/octet-stream`, but `presign_put` **signs** `ContentType` when the step declares one and echoes it in `payload.upload.headers` | the signature covers the header ⇒ an opaque 403 at upload time, reported as `upload:…` with no way to see why | `jobs.rs::signed_content_type` → `UploadTarget.content_type`, used by all three uploads |
| **D-3** | `download_dir` was **not forwarded** to the extension | Chrome would save into the person's own Downloads folder while the host looked in the granted folder ⇒ “file not found” / grant miss on every download job | `jobs.rs::EXTENSION_PAYLOAD_KEYS` + `browser_request_body` (one named list; the test also pins that `payload.upload` never reaches the extension) |

Each has a test that is red when the fix is reverted.

## 4. Scope — every outcome of my slice

| Outcome | What a person can now do | State |
|---|---|---|
| **TB O-1** Dạy việc từ Cowork | thẻ **Dạy việc**: tên + mô tả, kéo/chọn tệp từ máy (host mở hộp thoại, webview không thấy đường dẫn), gửi từng lượt và đọc câu trả lời theo SSE, chọn **nhân viên số phụ trách** rồi **Kích hoạt** qua `POST /teach/{sid}/activate` | ✅ code + test + wired |
| **DE O-1** Liên kết máy | thẻ **Máy này**: một nút “Liên kết máy này” (host tự mint pairing rồi enrol bằng khoá ed25519 trong keychain), trạng thái online theo WSS, “Huỷ liên kết” | ✅ code + test + wired |
| **DE O-2** Ghi thao tác trong tab của mình | extension ghi theo `RECORDED_STEP_SCHEMA` qua CDP (listener tiêm, không cần `scripting`), mật khẩu/OTP **không** vào recording, mốc `__login_phase_end` được chèn; job-driven `record_web` đẩy steps lên presigned PUT; `record_save` ghi vào recording sẵn có | ✅ cho đường job-driven + command `record_save`; ⚠️ **không có picker “lưu vào kỹ năng nào”** trong Cowork — xem IR-1 |
| **DE O-3** Bước chạy trên máy | job `replay_web`/`file_read` → enforcer (deny mặc định, grant thư mục) → extension replay trong phiên người dùng (bỏ phần đăng nhập) → tải file vào thư mục được cấp → presigned PUT → `succeeded` + `result_ref` | ✅ code + test (E2E máy thật = §8) |
| **DE O-4** Cần OTP thì hỏi | extension phát hiện phiên hết (ô mật khẩu/OTP/URL đăng nhập) ⇒ `login_required` ⇒ host báo `degraded` + thông báo hệ thống “Cần đăng nhập …” ⇒ người dùng bấm **Tôi đã đăng nhập** ⇒ `POST /devices/jobs/{job_id}/retry`; danh sách “Ca làm đang chờ” vẫn còn sau khi thông báo biến mất | ✅ code + test + wired |

Deliberately **not** built (refused loudly, not improvised): `file_write`, `desktop_action`,
`new_page`, `close_page`, `wait_manual` ⇒ `unsupported_action:…`. Mode A (profile riêng) is
out per spec OQ-2.

## 5. Files changed / created

**Host (`apps/cowork/src-tauri/`)**

| File | Change |
|---|---|
| `src/ipc_device.rs` | fixed `state.device().key()` (wave-1 compile error); + `device_jobs_waiting`, `device_job_retry`, `record_save` |
| `src/ipc_teach.rs` | + `teach_workers`, `teach_activate` (one `TeachActivateInput` payload) |
| `src/teach.rs` | + `ACTIVATE_PREFIX`/`activate_segments`, `validate_activation`, `TeachWorker`, `TeachActivateInput` |
| `src/jobs.rs` | + `UploadTarget.content_type` (D-2), `validate_recorded_steps`, `RECORDED_ACTIONS`/`SELECTOR_STRATEGIES`, `EXTENSION_PAYLOAD_KEYS` + `browser_request_body` (D-3), `JobError::code()` |
| `src/runtime.rs` | + `upload_recording` (D-1); signed content type on all uploads; MSRV-safe saturating decrement (clippy `deprecated` vs `incompatible_msrv`) |
| `src/supervisor.rs` | notice now carries `job_id` + `reason` (DE O-4 needs an id to resume) |
| `src/edge.rs` | `ApprovalAsk` struct (clippy `too_many_arguments`); test-only `base64::Engine` import |
| `src/ipc.rs` | 5 new commands in `IPC_COMMANDS` + `MAIN_WINDOW_COMMANDS`; `IpcError::Job` |
| `src/lib.rs` | 5 new handlers registered; `Tokens.subject` in 8 test literals (wave-1 compile error) |
| `src/files.rs` | real over-cap test (sparse `set_len`) instead of a constant assertion |
| `build.rs`, `capabilities/main.json` | the same 5 commands (build-time allowlist + per-window grant) |
| `tests/ipc_surface.rs` | drift check is module-agnostic and scoped to the `generate_handler!` block (stronger: also fails on a registered-but-unlisted command); + `the_webview_door_lists_exactly_what_the_host_registers` (reads `apps/cowork/src/ipc.ts` — the webview bundle has no node types by design, so the pin lives on the host side) |
| `tests/native_bridge.rs` | **new** — the cross-side pins `native.rs` had always referenced but that never existed |

**Extension (`apps/cowork-extension/`)**

| File | Change |
|---|---|
| `src/native.ts` | 4+4 frame types (was 2+2); outbound type is checked, mirroring the host |
| `src/steps.ts` | **new** — the canonical step format, parsing, login-phase skip, `${param}` resolution |
| `src/cdp.ts` | **new** — the CDP seam (attach-once, evaluate, wait-for-event) |
| `src/record.ts` | **new** — recorder: injected listener, navigation/download steps, sensitive-value drop, `__login_phase_end` |
| `src/replay.ts` | **new** — replay, login detection, download folder + wait, refusals |
| `src/downloads.ts` | **new** — the one `chrome.downloads` user; returns a base name only |
| `src/sw.ts` | rewritten: serves all four instructions, exactly one `*.done` per instruction |
| `tests/{steps,record,replay}.test.ts`, `tests/fake-cdp.ts` | **new** |
| `tests/native.test.ts` | + the cross-side type/version pins |
| `README.md` | real state + **install steps for unpacked + native host manifest on macOS** (§8) |

**Webview (`apps/cowork/src/`)**

| File | Change |
|---|---|
| `ipc.ts` | corrected `DeviceStatus` mirror (was the 3-field skeleton; the host returns 9), + 3 event names, + 15 bindings |
| `machine.ts`, `teach.ts` | **new** — pure helpers (waiting list, device wording, SSE grammar) |
| `ui/MachinePanel.tsx`, `ui/TeachPanel.tsx`, `ui/TeachForms.tsx` | **new** surfaces |
| `ui/CoworkApp.tsx` | aside tab bar: Hộp việc · Máy này · Dạy việc (desktop only) |
| `teach.test.ts`, `ui/panels.test.tsx` | **new** |

## 6. Exit gate — command output

```
apps/cowork/src-tauri $ cargo fmt --check                    → clean
apps/cowork/src-tauri $ cargo clippy --all-targets -- -D warnings → clean
apps/cowork/src-tauri $ cargo test
  lib            200 passed; 0 failed
  ipc_surface     18 passed; 0 failed   (+ the webview door ↔ host surface pin)
  native_bridge    5 passed; 0 failed
  golden2_host_e2e 0 passed; 1 ignored (needs the live `agentos` cluster)

apps/cowork-extension $ npm run typecheck                    → clean
apps/cowork-extension $ npx vitest run                       → 4 files, 75 passed
apps/cowork-extension $ npm run build                        → dist/sw.js 31.3kb

apps/cowork $ npm run typecheck                              → clean (tsc + tsc -p tsconfig.e2e.json)
apps/cowork $ npx vitest run                                 → 8 files, 69 passed

repo $ bash scripts/secret-scan.sh apps/cowork apps/cowork-extension
  BLOCK=0 WARN=0 INFO=0 → CLEAN
```

**Node version note for the orchestrator:** `apps/cowork`'s vitest 5.0.5 declares
`engines.node ^22.12 || ^24 || >=26`. On the prescribed **Node 20.20.2 the lane cannot
start** (`undici/lib/interceptor/decompress.js: Cannot read properties of undefined
(reading 'bind')`, every worker, including test files this slice never touched). Run it on
**Node 24.15.0** (`PATH=$HOME/.nvm/versions/node/v24.15.0/bin:$PATH`), which is installed.
The extension lane works on either. This is environmental, not a code defect — logged as
IR-3 so the gate command in the orchestrator prompt can be corrected once.

Size budgets (rules §6.2): every file I touched is inside budget — `.tsx` ≤ 300
(`MachinePanel` 254, `TeachPanel` 259, `TeachForms` 147), `ipc.ts` 470 ≤ 500. Rust is not
in the guardrail's file set.

## 7. INTEGRATION REQUESTS (shared files — I did not touch them)

**IR-1 — a device-recording ingest, or a skill picker. Owner: device-be / B.**
`DE O-2` can persist a recording two ways today: the **job-driven** path (server dispatches
`record_web` with a `recording_id`, the steps go up as the presigned artifact — works now),
and `record_save` → `PUT /{skill_id}/recordings/{recording_id}` (the existing Step-Editor
save route). What does **not** exist is a way to create the recording row from a
Cowork-initiated recording: `POST /{skill_id}/recordings/start` spins up a **server-side**
browser recorder (`routes_recording.py` → `BrowserRecorder`), which is the opposite of
BYOT. Pick one:
* (a) add `POST /devices/recordings` that creates a `skill_recordings` row from
  `{steps, skill_id|source_key, team_session_id?}` with no browser — then Cowork saves
  directly; or
* (b) keep it portal-driven: the Recording studio creates the row and dispatches the
  `record_web` job to the device. Nothing more is needed from my side.
The Cowork copy currently says “Mở Recording studio trên Portal để lưu thành kỹ năng”,
which is true under (b).

**IR-2 — `TECHDEBT.md` line (shared file, not mine to edit):**
`| TD-xxxx | 2026-10-17 | P3 | api | v3-cowork wave 2 | edge.rs::approval_request_frame + ApprovalAsk is built and contract-tested but never sent: a policy pack with approval.write_effects="ask" currently degrades (WRITE_DENIED) instead of asking, because file_write/desktop_action are out of this build. | Wire it when a write-effect job kind lands, or drop the builder. | Open |`

**IR-3 — orchestrator prompt / CI gate:** the `apps/cowork` vitest lane needs Node ≥ 22.12
(see §6). Please change the prescribed Node for that one command, or pin
`engines`/`packageManager` in `apps/cowork/package.json` (shared decision, not mine).

**No other shared file was touched.** `migrations/__init__.py`, `api/app.py`,
`activities/__init__.py`, `workflow.py`, `ui-v2/{App.tsx,nav.ts,api.ts}`, `contracts/**`,
`infra/**` are untouched by this slice (`git status` for my paths lists only
`apps/cowork/**` and `apps/cowork-extension/**`).
Note: `services/ui-v2/src/components/ui.tsx::Badge` takes `className + children` only, so
the two panels put their test hooks on a wrapper `<span>` rather than widening a shared
component I do not own.

## 8. E2E on a real machine — what the orchestrator has to do

Unit + contract tests cover the shapes; the browser itself cannot be faked. Steps:

1. **Build + load the extension**
   ```bash
   cd apps/cowork-extension && npm install && npm run build
   # chrome://extensions → Developer mode → Load unpacked → apps/cowork-extension/dist
   # copy the extension ID
   ```
2. **Install the native-messaging host manifest** (Chrome only talks to a host it launched)
   ```bash
   cd apps/cowork-extension
   EXT_ID=<id from step 1>
   HOST_BIN="$PWD/../cowork/src-tauri/target/debug/cowork"   # or the installed .app binary
   DEST="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"
   mkdir -p "$DEST"
   sed -e "s#REPLACE_WITH_EXTENSION_ID#$EXT_ID#" \
       -e "s#/Applications/RAI Cowork.app/Contents/MacOS/cowork#$HOST_BIN#" \
       native-messaging/vn.frt.raicowork.host.json > "$DEST/vn.frt.raicowork.host.json"
   ```
   Edge: `Google/Chrome` → `Microsoft Edge`. Optional hardening: start the app with
   `AGENTOS_COWORK_EXTENSION_ID=$EXT_ID` and the host refuses every other origin.
3. **Run the host** against the cluster (`AGENTOS_COWORK_CORE_BASE_URL`, default is already
   the kind ingress `https://agentos.test:8443/api` — verified in `http.rs`), sign in, then
   **Máy này → Liên kết máy này**. The card must show
   “đã nối tiện ích trình duyệt” and “Đang kết nối”; the portal's device list must show the
   same `device_id`.
4. **O-2:** Máy này → *Bắt đầu ghi* on a portal that needs an OTP, do one real download,
   *Dừng ghi* → the note reports the step count. Chrome shows the “being debugged” bar
   throughout (by design).
5. **O-3:** dispatch a workflow whose step is `placement=device`, `kind=replay_web`, with
   `download_dir` inside a granted folder → the file must land there, be PUT to the
   presigned URL, and the step must read `object_key`/`sha256`/`bytes`.
6. **O-4:** clear the portal's cookies mid-run → the job must go `degraded`
   `login_required`, an OS notification must appear, **Tôi đã đăng nhập** must call
   `/devices/jobs/{id}/retry`, and the run must continue **without re-running finished
   steps**.
7. **Revoke** the device in the portal → the channel must drop within ~5 s and a new job
   must be refused.

## 9. Autonomous decisions (recorded per rules §1)

1. **`record_web` uploads the steps as the job's artifact** rather than calling the
   recording API from inside the job — the server already minted and signed a key for it
   and validates the `result_ref` (D-1). The API path stays available as `record_save`.
2. **`__login_phase_end` is inserted after the last sensitive step** (plus the submit click
   that follows it). With no sensitive step, nothing is inserted and replay runs everything
   — the safe direction to be wrong in.
3. **Login detection reads the DOM, not an HTTP status**: tax portals answer 200 with a
   login form when a session lapses.
4. **`new_page` / `close_page` / `wait_manual` are refused by name** instead of skipped: a
   skipped step means clicking somewhere unintended on a tax portal.
5. **The aside got a three-tab bar** (Hộp việc · Máy này · Dạy việc) rather than new
   windows, so both new surfaces have one place in the window's IA.
6. **An empty recording is a failure**, not an empty success (`no_steps`) — saving it would
   create a skill that does nothing.
7. **`wait` steps are capped at 300 s** so one step cannot hold a job for the full 15-minute
   request budget.
