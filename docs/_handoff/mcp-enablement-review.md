# mcp-enablement — Senior review Pass 2 (2026-10-21)

> Spec: `docs/specs/mcp-enablement.html` (§Reviewer Log "Pass 2 — 2026-10-21") · Branch
> `feat/v3-mcp-enablement` (reviewed tip `da5b21b`, diff vs `merge-base origin/ci`; SSO/H100
> commits already on `ci` out of scope) · Owner KhoiPD@fpt.com · **Not pushed. Not deployed
> to kind** (another branch holds the cluster) — see "Kind re-run list".

Verdict: **0 P0 · 0 open P1** after patching. 5 P1 + 7 P2 + 8 P3 patched, each with a test
that goes red when the fix is reverted. Items that need a B decision or are out of scope are
in the ledger as TD-0674…0688.

## Findings

| # | Sev | Where | Finding | Fix | Red-when-reverted test |
|---|---|---|---|---|---|
| 1 | P1 | `services/runtime/devices/write_approvals.py::commit_point` | A `submits` marker BEFORE the first field (a "Tìm" search) became the commit point ⇒ empty summary confirmed, the real fill and submit ran unasked | Only markers after filling begins count; else the conservative rule | `test_a_marker_before_the_first_field_is_not_this_forms_submit` |
| 2 | P1 | host `jobs.rs::job_request` + `enforcer.rs::decide`; core `write_approvals` / `edge_dispatch` | A confirm block that is present but unreadable (dup/out-of-order seq, bad hash, other origin) on a job ≤ pack ceiling ran as a plain replay; `expect=result` without `level` defaulted to L2 | Host denies `write_confirm_mismatch` (also confirm on a non-`replay_web`); core refuses dup/out-of-order seq (`recording_invalid`); a form submit is ≥ `CONFIRMABLE_LEVEL` | Rust `only_a_hash_checked_confirm_lifts…` (L2 + L3 forged ⇒ deny); `test_a_duplicate_or_out_of_order_seq_is_refused`; `test_a_form_submit_step_without_a_level_is_still_an_l3_write` |
| 3 | P1 | `workflow_versions/store.py::_snapshot_pin`; `tools/mcp_gate.py::mcp_steps` | R-5 bypass: a draft stored by `POST/PUT /workflows` with an unapproved write ran through `POST /runs` (snapshot pin had no gate); a form submit without `device_for` was invisible to the gate | Gate in `_snapshot_pin` (→ 422 `WORKFLOW_CONTRACT_INVALID` via `_run_start_service.pin_problem`); gate matches the run-time shape `edge_dispatch`+`replay_web`+`expect=result` | `test_a_draft_run_snapshot_refuses_an_ungated_write`; `test_a_form_submit_step_is_governed_by_its_shape_not_its_provenance` |
| 4 | P1 | `tools/mcp_catalog_sync.py::_upsert_tool` | Refresh silently relabelled a write tool read/L0 when upstream flipped `readOnlyHint` (no audit); seed rows turned `gateway` | Refresh never moves write→read: stays write, reported as `label_drift` (OpenAPI `McpRefreshReport.label_drift`, Portal summary); seed keeps `source='seed'`; `readOnlyHint`+`destructiveHint` ⇒ write | `test_refresh_never_relabels_a_write_tool_as_a_read`; `test_refresh_keeps_a_seeded_row_seeded`; new parametrize row in `test_label_mapping_is_fail_safe_write` |
| 5 | P1 | `activities/mcp_call.py` / `tools/mcp_client_hub.call_tool` | Gate ran only at activation: a step activated as READ kept calling a tool later relabelled WRITE, with no approval | `ai/mcp_step` stamps `inputs.compiled_effects`; hub refuses `not_permitted` before any network | `test_a_step_compiled_as_a_read_never_dials_a_tool_that_became_a_write` |
| 6 | P1 | `apps/cowork/src-tauri/capabilities/main.json` (`core:default`) + `src/ipcWriteConfirm.ts` | Main webview could `emit_to` the decision window a forged review row (real id, fake fields) — B-P0-5 bypass | Core permissions listed set by set, no `core:event:allow-emit*` in either window | `tests/ipc_surface.rs::no_webview_can_emit_an_event_to_another_window` |
| 7 | P2 | `tools/mcp_server_admin.py::_check_url` | SSRF / BYOT exfiltration: admin `base_url` is dialled with every caller's bearer on `legacy_http` | `base_url` writable only on transport `gateway` (where it is never dialled); kill-switch still works | `test_a_server_endpoint_cannot_be_written_on_the_legacy_transport` |
| 8 | P2 | host `write_confirm_run.rs`; core `write_approvals_store.handle_request` | Approval ref not single use; two concurrent asks under a standing approval ⇒ two refs | Host `ApprovalGate::consume_ref` (`ref_reused`); core: advisory lock per job + never a second ref for an approved job | `the_same_reference_handed_back_again_never_submits_twice`; `a_reference_is_single_use…`; extended `test_standing_auto_approves…` |
| 9 | P2 | host `write_confirm::verify_ref` | `issued_at` in the future accepted | Reject `> now + 60 s` | `a_reference_is_single_use_and_never_issued_in_the_future` |
| 10 | P2 | host `write_confirm::read_confirm` | `summary.origin` never compared with `payload.origin` (the one the allowlist checks) | `confirm_origin_mismatch` | `only_a_hash_checked_confirm_lifts…` (elsewhere case) |
| 11 | P2 | core `next_result` / `_devices_internal.approval_results` | `lease_id` only logged: a stale pod consumed a person's decision | Only the pod holding the asking job's lease gets (and consumes) it | `test_internal_ask_then_result_after_the_owner_confirms` (stale lease ⇒ null, row undelivered) |
| 12 | P2 | `infra/helm/agentos-mcp-gateway` | Inside read rule was a deny-list (`!=`); no `audiences` guard; no rate limit (R-11) | Allow-list of read tools; guard requires `audiences`, `localRateLimit`, forbids `!=` rules; base `localRateLimit` 120 burst / 20 per s | `scripts/ci/tests/test_helm_mcp_gateway_guard.py` (4) |
| 13 | P3 | OpenAPI `McpToolLabelRequest`/`McpAllowToolsRequest` + Pydantic | Reason minLength 1 vs runtime/UI 5 | 5 everywhere (contracts regenerated) | `test_responses_match_the_openapi_contract_field_by_field` |
| 14 | P3 | OpenAPI `DeviceWriteFormSummary` | Missing `maxItems`/`maxLength` of the edge-job schema it mirrors | Copied | contracts-check |
| 15 | P3 | `write_approvals_store.decide` | `/decide` returned `device_name: null` | Return the joined list row | `test_internal_ask_then_result…` asserts `device_name` |
| 16 | P3 | `write_approvals.list_confirmations` | Overdue `pending` listed as waiting before the sweep | Project `expired` | `test_an_overdue_pending_ask_lists_as_expired_before_the_sweep` |
| 17 | P3 | ui-v2 `deviceWriteApi.fieldDisplayValue` | Non-sensitive `null` shown "(để trống)" (Cowork: hidden) | Masked, like Cowork | `src/lib/deviceWriteApi.test.ts` |
| 18 | P3 | `activities/mcp_call.py` | Upstream JSON-RPC / isError text became the step error unredacted | Redacted via the activity's `_redact`, fail-closed to a fixed text | `test_upstream_error_text_is_redacted_before_it_becomes_the_step_error` (verified red on revert) |
| 19 | P3 | extension `replay-job.ts::cancelNamesAnotherJob` | `replay.cancel` with no `job_id` ended any paused session | Missing id = mismatch | `replay-pause.test.ts` |
| 20 | P3 | edge-gateway `core/approvals.rs::decided` | Shape error echoed the ref value into a log line | Category only | `a_malformed_reference_never_echoes_its_value` |
| — | doc | spec §Technology verification | Said "fallback to handshake"; code fails loud | Spec text fixed (Autonomous Decision) | — |

Ledgered (not patched — needs B or out of scope): TD-0674 (submits marker on a step without `expect`), TD-0675 (AD-R13-1 marker vs earlier unmarked state change / select postback), TD-0676 (standing approval not value-bound, survives loss of `devices.link`), TD-0677 (R-6 wait-for-login + short-lived vaulted token), TD-0678…0688 (P3: durable consumed-ref set, kid/tenant pinning, `typ` domain separation for the shared Edge key, new servers open by default, chat approver role, audit in same txn, legacy transport removal, CEL missing-claim on kind + CI values, hand-written UI types, deliver-before-send, simulated host parity).

## Scope ✅/❌ per requirement

| R | Status | Evidence / gap |
|---|---|---|
| R-1 skill ↔ MCP op-family | ✅ | `test_op_family`, `test_workforce_seed_pack` (parity now pins `compiled_effects`) |
| R-2 one catalog, annotations untrusted, admin override audited | ✅ | Pass 2 #4 (no write→read on refresh); override reason ≥5 + audit |
| R-3 MCP via agentgateway | ✅ (kind) | `mcp_wire` 2026-07-28; legacy transport still present (TD-0684) |
| R-4 Dạy việc proposes MCP steps | ✅ | `test_mcp_teach_proposal` |
| R-5 approval gate on every path to a write | ✅ | Pass 2 #3 (draft snapshot) + #5 (run-time re-check) |
| R-6 BYOT with company SSO | ❌ | T-6 ⬜ (OQ-1); wait-for-login not built (TD-0677) |
| R-7 chat → tool via confirm card | ✅ | `test_mcp_chat_tool`; approver role TD-0682 |
| R-8 recorded form submit | ✅ (simulated host) | real-browser lane TD-0651 |
| R-9 MCP server contract + checker | ✅ | `test_mcp_conformance_checker` |
| R-10 agentos-mcps skeleton | ✅ | `connectors/agentos-mcps-template` |
| R-11 agentgateway (JWT strict, per-tool RBAC, rate limit, audit) | ✅ kind / ❌ CI | rate limit added Pass 2 (needs kind re-run); CI waits on DevOps |
| R-12 admin UI "Kết nối hệ thống" | ✅ | `McpServersPanel` + `label_drift` summary |
| R-13 confirm before submit on machines | ✅ | Pass 2 #1, #2, #6, #8–#11, #19 |

## Boundary shapes

| Contract | Status |
|---|---|
| OpenAPI `/admin/mcp/*` ⇄ `routes_mcp_servers` ⇄ generated TS ⇄ `mcpAdminApi.ts` ⇄ `pages/admin/mcp/*` | OK — `label_drift` added on all sides; reason minLength 5 aligned |
| OpenAPI `/devices/write-confirmations*`, `/devices/standing-approvals*` ⇄ routes ⇄ store rows ⇄ `deviceWriteApi.ts` ⇄ Cowork `writeConfirm.ts` | OK — `device_name` on `/decide`, `expired` projection, null display aligned |
| `edge-frame` approval_request/approval_result/`EdgeWriteApprovalRef` ⇄ `write_approvals.sign_ref` ⇄ gateway `approvals.rs` ⇄ host `write_confirm.rs` | OK — ref passed raw; cross-language fixture `write_approval_ref.json` |
| `edge-job` `confirm` ⇄ `confirm_block` ⇄ host `read_confirm` | OK — plus origin equality and seq ordering (Pass 2) |
| `devices.standing_approval_enabled` ⇄ `admin_flags` ⇄ `TenantFlagsPanel` | OK |
| `contracts/` ⇄ generated clients | `make contracts-check` OK |

## Technology freshness

| Component | Claimed | Found (2026-10-21) |
|---|---|---|
| agentgateway chart / image | v1.6.0 | `helm show chart` 1.6.0 / appVersion 1.6.0 (no npm package — n/a) |
| agentgateway `localRateLimit` | — | Context7 `/websites/agentgateway_dev` standalone rate-limits: `maxTokens`/`tokensPerFill`/`fillInterval`/`type` (the `key` field not used — may postdate 1.6.0) |
| `mcp` SDK (connector template only) | 2.3.0 | `pip index versions mcp` latest 2.3.0 |
| jsonschema / uvicorn / prometheus-client | 4.26.0 / 0.54.0 / 0.26.0 | same (py3.12 venv) |
| MCP protocol | 2026-07-28 | `mcp_wire.PROTOCOL_VERSION`, headers `MCP-Protocol-Version`/`Mcp-Method`/`Mcp-Name`; no fallback handshake (spec corrected) |
| New deps in this pass | none | no `package.json` / `Cargo.toml` / requirements changes |

## Test numbers (this pass)

| Suite | Result |
|---|---|
| pytest PG `127.0.0.1:5434`, `-n 0` — every module touching runs/pin/edge_dispatch/mcp/write approvals + `test_de_*` | **1495 passed, 14 skipped** (3 m 53 s) |
| pytest — MCP + write-approval core set (incl. new tests) | 384 passed, 8 skipped; `test_device_write_approvals*` 44 passed; `test_mcp_call_activity` 16 passed |
| Red-when-reverted spot checks | snapshot gate, catalog drift, commit point, `compiled_effects`, `base_url` lock, error redaction — each 1 failed on revert |
| `scripts/ci/tests/test_helm_mcp_gateway_guard.py` | 4 passed |
| `services/ui-v2` `npm run check:fe && npm run test` | pass · 684 tests |
| `services/bff` `npm run check && npm run build` | 203 tests · build OK |
| `services/edge-gateway` `cargo test` · clippy `-D warnings` · fmt | 89 passed · clean · clean |
| `apps/cowork/src-tauri` `cargo test` · clippy · fmt | 362 passed (1 ignored) · clean · clean |
| `apps/cowork` typecheck + vitest | pass · 130 |
| `apps/cowork-extension` vitest + typecheck + lint | 186 · pass · pass |
| `make contracts-check` | OK — in sync |
| `scripts/secret-scan.sh --staged` / `lint-guardrails.sh --staged` / `check-status-sync.sh` | CLEAN / pass (1 pre-existing `except Exception` warning, `routes_runs.py`) / in sync |

## Kind re-run list (runtime changes not yet exercised on kind)

1. `./scripts/deploy-fast.sh api worker` — snapshot-pin gate, `compiled_effects`, lease-bound results, single decision per job, `base_url` lock, refresh drift.
2. `helm upgrade` `agentos-mcp-gateway` with `values.yaml` + `values-local.yaml` — CEL allow-list, `audiences`/`localRateLimit` guard, rate limit live.
3. `./scripts/deploy-fast.sh ui-v2` — refresh `label_drift` line, null value display.
4. Lanes: `golden2` (re-published definition now carries `compiled_effects`), `mcp_admin`, `mcp_onboarding` (C/X/S/I/V; the simulated host does not yet mirror the new host checks — TD-0688), `intent_chat`, `device1`, `device2`, `device_recon` (job level/confirm path), `teach_byot`.
5. Cowork desktop build on a real machine: capabilities without `core:default` — confirm windows still open, listen to events, menus/tray work; decision window still receives `cowork://review-write`.
6. CI: DevOps adds `jwtAuth.audiences` + `localRateLimit` to the gateway values (the chart now refuses to render without them).

## B decisions TD-0674 / TD-0675 / TD-0676 (B 2026-10-21, "Đồng ý") — implemented

Owner KhoiPD@fpt.com · branch `feat/v3-mcp-enablement` · spec Changelog row "B 2026-10-21 ("Đồng ý")", §Design R-13 ("Phân loại đọc/ghi", "Điểm gửi sớm nhất", "Duyệt thường trực và quyền người tạo"), Autonomous Decisions (7)–(15), T-16, Reviewer Log Pass 3.

| TD | What was built | Red-when-reverted tests |
|---|---|---|
| 0674 read/write classification | `skill_recordings.effect` (`read`/`write`/NULL⇒write); recorder `record-report.ts::classifyRecording` (only replayed steps; read = download, no read_text, no field, no `submits`; else write); Cowork `record_save(effect)` → POST/PUT body; Teach form "Loại thao tác" (`TeachDeviceEffectField.tsx`) → `PUT /devices/recordings/{id}/effect` (409 for read on a frozen recording, audit `recording.effect_changed`); GET sessions rows carry `effect`; step PUT resets to NULL; `edge_dispatch`: write ⇒ L3 + `confirm` always, read ⇒ never; fingerprint includes `effect` | `test_device_write_approvals_classified.py`, `test_recording_effect_api.py`, extension `record-effect.test.ts` + `record-session.test.ts`, Rust `recording.rs` body tests, Cowork `panels.test.tsx`, ui-v2 panel/hook/`deviceStepApi.test.ts` |
| 0675 earliest commit point | `devices/write_commit_point.py`: first state-changing step from the first field (marker, click/navigate/download/new_page/close_page, field with `navigates` or followed by `navigate`); no field ⇒ first state change after the opening navigations; recorder flag `navigates` on same-URL postbacks | 4 tests red with the old rule + 2 with `navigates` ignored; refusal message names both remedies |
| 0676 standing approval | Not value-bound (documented); `edge_standing_approvals.created_by_roles`; every use runs `authz_evaluator.authorize(…, "devices.link")` via `_devices_internal.standing_creator_permitted`; lost/NULL/error ⇒ `invalidated` `permission_lost`, ask a person | 3 tests (matrix override, NULL roles, raising checker) |

Review Pass 3: 0 P0; P1 (classifier let "fields + type=button Lưu + receipt" through as read) patched by the stricter rule; P2 refusal message patched; TD-0689…0694 ledgered (Keycloak liveness, pre-existing reds, one-pause residuals, P3s).

Verification (2026-10-21):
- pytest PG 5434 `-n 0`, every device/edge/recording/replay/mcp/skill_types/de_ module: **1104 passed, 13 skipped, 2 failed** — both red on a clean HEAD worktree too (TD-0690).
- ui-v2 `check:fe` + 689 tests · extension 201 · Cowork vitest 131 + typecheck · Cowork Rust 339+19+8, clippy `-D warnings`, fmt · edge-gateway cargo green · `make contracts-check` OK · `lint-guardrails --staged` ALL CLEAN · `secret-scan --staged` CLEAN · ruff clean.
- Kind (deploy-fast api worker ui-v2 bff edge-gateway + helm upgrade `agentos-mcp-gateway` rev 5; migration columns present): `mcp_onboarding` **49/50** (only G-1 `notify_0`, pre-existing TD-0662; T-3 now asserts `effect=write`), `mcp_admin` PASS, `device2` 60/60, `device_recon` **26/26** (new check: portal read on save, system-B null → read via the Teach endpoint), `golden2` 49/49, `sso` 10/10. `device1` 29/35 in that run: edge WS `auth_timeout` while another branch redeployed edge-gateway mid-lane (kind shared, lock taken by the kb branch at 22:05) — rerun below.
- Rerun under the shared kind lock (2026-10-22 06:10, this branch redeployed api/worker/ui-v2/bff/edge-gateway): `device1` **48/48**, `mcp_onboarding` 49/50 (only G-1 `notify_0`, TD-0662).
- Pushed `feat/v3-mcp-enablement`; MR !14 into `ci`: https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/14 (not merged). DevOps steps after merge are in the MR description.
