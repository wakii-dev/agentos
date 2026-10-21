# mcp-enablement — R-13 done (pre-submit confirmation for a form submit on a user's machine)

> Spec `docs/specs/mcp-enablement.html` (R-13, §Design "R-13 · Xác nhận trước khi gửi biểu mẫu trên máy", T-10…T-15, Reviewer Log Pass 1) · reads `-s3-code.md` (OQ-R8-1), `-s3-done.md` · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`. **Not pushed.** Kind context `kind-agentos` only.

## 1. B decision (chat, 2026-10-21) → what was built

| B said | Built |
|---|---|
| Machine does everything; a WRITE on the machine pauses before the submit | `edge_dispatch` adds `payload.confirm{before_seq, summary, summary_hash, timeout_s}` to every recorded form submit; host runs `seq < before_seq`, checks the filled values, pauses, raises `approval_request` (`decision_hash = summary_hash`) |
| Cowork + Portal show form, site, every field + value, workflow + step | Portal "Phiếu duyệt" section "Xác nhận gửi biểu mẫu trên máy"; Cowork Hộp việc + host-owned decision window; OS notification |
| Xác nhận ⇒ signed reference bound to (run, step, summary hash, device); host accepts L3 only with it | `EdgeWriteApprovalRef` signed with the Edge key exactly like a policy pack (`policy_pack.sign_pack`, canonical JSON); host verifies key, job/run/step/device/level/hash, expiry on the RAW bytes |
| Huỷ / timeout ⇒ named, fail-loud stop, never auto-submit | `write_not_confirmed`, `write_confirm_timeout`, `write_ref_invalid`, `write_confirm_mismatch` ∈ `HOST_HARD_DENIALS` (non-retryable) |
| "Tự duyệt các lần sau" scoped to (workflow version, user, device), audited, each run stores its summary | `edge_standing_approvals` per (workflow, step, user, device) + fingerprint; every submit has an `edge_write_confirmations` row (`auto_approved` keeps the summary); audit `edge.write.*` |
| User or admin revokes in Portal; admin tenant switch | "Thiết bị" → "Tự duyệt gửi biểu mẫu" + Thu hồi (owner; `devices.manage` tenant-wide); flag `devices.standing_approval_enabled` in the existing tenant-flags panel (DB `tenant_config` + audited PUT) |
| Any workflow change (steps or form) invalidates | fingerprint = definition hash + step + recording id + recorded steps + param config ⇒ mismatch ⇒ `invalidated`, ask again |
| Pack stays L2; L3 only with a valid ref | `DEFAULT_MAX_LEVEL` unchanged; host lifts exactly one level, only into confirm mode; a confirm block ALWAYS pauses, even under the ceiling; L4+ denied (host and core) |

## 2. Contracts
- `contracts/schemas/edge-frame.schema.json`: `$defs/EdgeWriteApprovalRef`, `EdgeFrameApprovalResult.approval_ref`.
- `contracts/schemas/edge-job.schema.json`: `$defs/EdgeJobWriteConfirm`, `EdgeJobFormSummary`.
- OpenAPI: `GET /devices/write-confirmations`, `POST /devices/write-confirmations/{id}/decide`, `GET /devices/standing-approvals`, `POST /devices/standing-approvals/{id}/revoke`.
- Internal (gateway → core): `POST /internal/edge/devices/{id}/approvals` → `{decision: approved|rejected|pending, approval_ref, reason, decided_by, decided_at, confirmation_id, decision_hash}`; `POST /internal/edge/devices/{id}/approval-results` → `{result|null, seq}`.
- Host ⇄ extension: `replay.start{stop_before_seq, job_id}` → `replay.done{status:"paused", filled}`; `replay.resume{job_id}`; `replay.cancel` (other job ⇒ `paused_job_mismatch`).
- Cross-language pin: `services/tests/fixtures/write_approval_ref.json` (Python signs ⇄ Rust verifies).

## 3. Files (by area)
- Core: `services/runtime/devices/write_approvals.py`, `write_approvals_store.py`, `migrations/edge_write_approvals.py` (+`_status_vocab`, `_steps_platform`), `devices/{ids,jobs}.py`, `activities/{edge_dispatch,_edge_outcome}.py`, `admin_flags.py`, `services/api/{_devices_internal,routes_device_write_confirmations,routes_devices}.py`; tests `test_device_write_approvals{,_api}.py`, `test_write_approval_ref_crosslang.py`, `_write_approvals_support.py`, `test_de_channel_seq.py` (host spelling now also read from `write_confirm.rs`).
- Edge-gateway: `src/core/approvals.rs`, `src/core.rs`, `src/channel/{inbound,outbound,frames,mod}.rs`, `tests/{edge_approvals.rs,support/mod.rs,edge_connect.rs}`.
- Host: `write_confirm{,_run}.rs`, `write_gate.rs`, `browser_job.rs`, `ipc_write_confirm.rs`, `enforcer.rs`, `jobs.rs`, `runtime.rs`, `channel.rs`, `ipc.rs`, `lib.rs`, `native.rs`, `build.rs`, capabilities + permissions. Extension: `replay.ts`, `replay-job.ts`, `login.ts`, `locate.ts`, `sw.ts`, … Cowork UI: `writeConfirm*.ts`, `ipcWriteConfirm.ts`, `apiError.ts`, `ui/WriteConfirm*.tsx`, `InboxPanel`, `DecisionView`.
- Portal: `lib/deviceWriteApi.ts`, `components/devices/{WriteConfirmationsSection,StandingApprovalsSection,StandingRevokeDialog}.tsx`, `pages/{Approvals,Devices}.tsx`, `lib/adminApi.ts`, `TenantFlagsPanel.tsx`; guides VN/EN.
- Lane: `scripts/e2e/device_e2e_policy.py` (simulated host now ENFORCES the pack level + verifies refs), `device_e2e_lib.py`, `mcp_onboarding_confirm.py`, `mcp_onboarding_e2e.py`, `services/ui-v2/e2e/mcp-write-confirm.spec.ts`, `playwright.config.ts`.
- `scripts/.code-health-size-baseline.tsv`: ratchet down (runtime.rs 905→692, channel.rs 511→509, edge_connect.rs row removed).

## 4. Verification (real output)
- Commits: `97fddcc` spec+contracts · `a21e6cc` core · `e4303cf` edge-gateway · `60398dd` cowork · `fe36217` ui-v2 · `1771698` lane · docs commit (spec §Tasks, ledger, this handoff).
- PG 5434 `-n 0`: 30 device/edge/de_/flags/vocab/recording modules **451 passed**; R-13 subset 38 passed.
- edge-gateway `cargo test` 55+7+5+14+5+2 passed, clippy `-D warnings` + fmt clean.
- Host `cargo test` 333 + 18 + 8 passed, clippy + fmt clean. Extension 181 passed (typecheck, lint). Cowork UI 130 passed (typecheck). ui-v2 `check:fe` + 683 passed. `lint-guardrails.sh` exit 0. contracts-check via `make contracts-gen`.
- Kind lanes: see §5.

## 5. Kind (`--context kind-agentos`, deploy-fast api worker ui-v2 edge-gateway)
| Lane | Result |
|---|---|
| mcp_onboarding (driver + Playwright `mcp-onboarding` 5/5 + `mcp-write-confirm`) | **49/50** — only G-1 `notify_0` (pre-existing noop, TD-0662) |
| mcp_admin | PASS 6/6 |
| device_recon | PASS 25/25 |
| device2 | PASS 60/60 |
| device1 | 29/35 in the combined run (stale `wf_device_sample` jobs leased first, TD-0663 pattern; 6 leftover runs cancelled via `POST /runs/{id}/cancel`), then **PASS 48/48** alone |

Kind state: api/worker/ui-v2/edge-gateway run this branch; migration applied (`edge_write_confirmations`, `edge_standing_approvals`). Lane rows are `e2e-onb-*`; published workflows retired, machines revoked.

Scenario evidence (lane run of stage 2): C-1 confirm in a real browser on /approvals → submit; X-1 Huỷ → `write_not_confirmed`, no upload, `onboarding_update` not called; S-1 confirm + standing; S-2 auto-approved immediately, row `auto_approved` with summary, tampered ref refused by the sim; I-1 recording edited via `PUT /v2/setup/skills/{key}/recordings/{id}` → asked again, standing `invalidated`; V-1 revoked in the browser on /devices → asked again.

## 6. Debt / open
- TD-0664 **Done** — AD-R13-1 (§7).
- TD-0665…0673 (P3): delivery not ack-based (core + host), lease-holder check on `/approval-results`, standing race 500, login-marker first/last, audit/permission helper duplication + REQUIRED_TABLES, sim scope/allow-list + no headed-extension lane, Portal badge, unused import.
- Pre-existing: G-1 `notify_0` noop (TD-0662), device1 stale-run sweep (TD-0663). TD-0480 (generic `Ask`) still open: only R-13 L3 confirms are forwarded; any other `approval_request` is still rejected (core `approval_mirroring_unsupported`).

## 7. AD-R13-1 (orchestrator, safest option) — explicit submit point, closes TD-0664
- `RECORDED_STEP_SCHEMA.submits` (+ `steps.ts`, drift-pinned). The Cowork recorder (`record.ts`) marks a click on a submit-type control and records an Enter in a form field as the field + a marked click on the form's default button (HTML implicit submission); `record-report.ts` keeps the marker on clicks only.
- `write_approvals.commit_point`: first marked step; no marker ⇒ first click/navigate/download/new_page/close_page after the FIRST input/select; none ⇒ `recording_invalid`. Host/extension unchanged (they pause at `payload.confirm.before_seq`, once).
- Tests red with the old rule: `test_an_input_after_the_submit_button_never_lets_the_submit_run_first` (a), `test_an_unmarked_recording_pauses_at_the_first_state_changing_step` (b); (c) `test_the_normal_case_pauses_exactly_once_before_its_submit`; marker precedence; extension `tests/record-submit.test.ts` (4) + steps drift pin. pytest R-13 66 passed; extension 186 passed, typecheck + lint clean.
- Lane fixture recording marks its PPX click `submits`; kind `mcp_onboarding` **49/50** (only TD-0662); latest jobs carry `before_seq=3` with one marked step.
- Not covered: the server-side recorder (worker-browser) does not mark — its recordings take the conservative rule. An Enter-only submit in a form with no button stays unmarked (conservative rule).
