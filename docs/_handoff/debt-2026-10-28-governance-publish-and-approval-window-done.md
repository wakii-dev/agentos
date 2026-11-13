# Debt batch 2026-10-28 — governance: publish across tenants (TD-2057) + approval window ✕ (TD-1936)

Branch `fix/governance-publish-and-approval-window` (off `origin/ci` `1db0be82`), worktree
`tmp/wt-governance-publish-and-approval-window`. Nothing committed. Harness component: **Governance**
(policy gate / HITL decision surface).

## TD-2057 — owner publishes the `*.<tenant>` instances of an HO-shared pack

**Verdict:** fixed (code + PG tests). Needs kind E2E (below).

**Root cause.** `POST /workflows/{id}/publish` (`services/api/routes_workflows.py:394` on `ci`)
loaded the row with `_load_owned_workflow(store, wf_id, tenant_of(p))` — home tenant only. The X1
rule that lets the owner of an HO-shared family act in another tenant
(`runtime/tools/mcp_credentials_shared.may_act_in_tenant`, wrapped by
`_mcp_credentials_view.acting_tenant`) was wired to the credential routes only, so the owner
(home ≠ instance tenant) and `admin.platform` (home long_chau) got 404 on fptshop instances, and
fptshop users got 403 (no `workflow.publish_wide`).

**Fix (generic, one rule).**
- `acting_tenant` / `acting_payload` MOVED from `_mcp_credentials_view.py` to the neutral NEW
  `services/api/_acting_tenant.py` (+ `resolve_acting_tenant`, the non-raising core).
  `routes_mcp_credentials._tenant` now calls it (vendor-OAuth routes reach it through `_tenant`).
  No copy.
- Publish route MOVED to NEW `services/api/_workflows_publish.py` (TD-0555 split pattern:
  `include_router` into `routes_workflows.router`, `publish_workflow` re-exported). Body
  unchanged except: optional `tenant` query (`Annotated[..., Query(max_length=63)] = None`, so
  direct calls `publish_workflow(wf_id, p)` in runtime_proof tests still work); the workflow is
  loaded in `tenant` and allowed only if `resolve_acting_tenant(..., can_admin=p.is_admin,
  worker_id=wf.worker_id)` holds; the `workflow.published` audit row gets
  `acting_tenant=<home>` when cross-tenant (absent on the ordinary path — same convention as X1).
- Default-deny unchanged: no `tenant` ⇒ home only; non-owner / ordinary (non-pack) row / missing
  row ⇒ 404; `workflow.publish` + `workflow.publish_wide` (wide scopes) + owner-present + the
  `publish_version`/`set_published` gates all still apply.
- Contract: `contracts/openapi/agentos-core.yaml` `/workflows/{wf_id}/publish` now takes
  `HoSharedTenant`; `contracts/generated/ts/openapi.ts` regenerated with `scripts/contracts/gen.sh`
  (Python/Rust outputs unchanged).

**Autonomous decision.** Cross-tenant oversight for publish = `platform.admin` (`p.is_admin`),
parity with the credential routes where `_can_admin` also admits platform admin. Not
`mcp.credential.admin` (a credential permission must not grant publishing).

**Files:** `services/api/_acting_tenant.py` (new, 53), `services/api/_workflows_publish.py`
(new, 126), `services/api/routes_workflows.py` (507 → 446, ceiling 532),
`services/api/routes_mcp_credentials.py` (400 → 400), `services/api/_mcp_credentials_view.py`
(367 → 336), `services/tests/test_x1_shared_publish.py` (new, 123), contract YAML + TS.

**Tests (PG :5434, lock held, `-n 0`).**
- `test_x1_shared_publish.py`: 9 passed — owner publishes the long_chau instance with
  `?tenant=` (row published, audit in long_chau with `acting_tenant=fptshop`); home path has no
  `acting_tenant`; platform admin with `?tenant=` ok (without: 404 as before); 404 + nothing
  published for no-tenant / non-owner / ordinary row / missing row; `department` scope still 403
  for the owner; malformed tenant refused.
- Red when reverted (resolution replaced by home-only load): **3 failed, 6 passed** —
  `test_owner_publishes_the_instance_in_another_tenant`, `test_platform_admin_publishes_with_tenant`,
  `test_the_publish_gate_still_applies_across_tenants`. Restored ⇒ 9 passed.
- Neighbours: `test_x1_shared_credentials test_workflow_lifecycle_api test_workflows_tenant_scope
  test_dwf_gate_doors test_workflow_owner_assign test_phase3_crud test_ext_t10_oauth_worker
  runtime_proof/test_proof_lifecycle_e2e runtime_proof/test_proof_orphan_schedule` +
  new file ⇒ **132 passed**; `test_routes_mcp_credentials{,_headers,_jobs,_triggers}
  test_mcp_person_pat test_ext_t8_vendor_oauth_flow test_rbac_deny_envelope
  test_kb_openapi_route_coverage` ⇒ **102 passed**.
- ruff clean; `scripts/lint-guardrails.sh` (whole repo) no BLOCK; error-contract baseline passed.

**Portal.** No `services/ui-v2` caller of `POST /workflows/{id}/publish` exists (grep of
`src/lib/*`), so nothing to pass `tenant` from; no UI added. Follow-up if B wants a Portal button:
reuse the `tenants` list `GET /mcp/credentials` already returns (`manageable_tenants`).

**Needs kind E2E:** after deploy-fast api, as the family owner, `POST /api/workflows/<wf>.fptshop/
publish?tenant=fptshop` through ingress ⇒ 200 + `audit_events.payload_json.acting_tenant`; runbook
`ci-factory-test-handoff.md` S-2 step 3b (re-install to publish) can then be replaced by this call.

**Proposed ledger:** `Done (branch fix/governance-publish-and-approval-window: X1 ?tenant= on POST
/workflows/{id}/publish via shared _acting_tenant; test_x1_shared_publish 9/9, red-on-revert 3;
kind E2E pending)`. New P3 suggestion: `runtime/tools/mcp_credentials_shared.py` holds a
non-MCP governance rule (HO-shared family) — rename/move to a neutral module when next touched.

## TD-1936 — Cowork approval window destroyed by ✕

**Verdict:** fixed (code + cargo tests). Needs a real macOS app check.

**Root cause.** The `approval` window is declared once (`tauri.conf.json`); the only window-event
hook was `ipc_teach::on_window_event` (drag-drop), so `CloseRequested` closed it for good and every
review command then failed `window_missing:approval` (`ipc.rs` `approvals_review`,
`ipc_site_grant.rs` `site_grant_review`, `ipc_write_confirm.rs` `write_confirm_review`). Same
destruction also happened after EVERY in-window decision: `DecisionView`/`SiteGrantDecision`/
`WriteConfirmDecision` call `getCurrentWindow().close()` (Tauri 2.12.4 `Window::close` emits
`CloseRequested` — verified in crate source `window/mod.rs:1890`).

**Fix.** NEW `apps/cowork/src-tauri/src/approval_window.rs` (declared as `ipc::approval_window`
via `#[path]`, precedent `channel.rs`; `lib.rs` sat at its 520 ceiling):
- `on_window_event` is now the builder's one hook: non-close events go to
  `ipc_teach::on_window_event` (drops unchanged); `CloseRequested { api, .. }` on label
  `approval` ⇒ `api.prevent_close()` + `window.hide()`; other windows close as before.
- The review commands record what the window shows (`showing(Shown::…)`). On close, a site-grant
  question still pending is answered "Không" through the SAME path as the in-window button:
  `ipc_site_grant::take` → new shared `answer(prompt, false)` → new shared `announce` (emits
  `SITE_GRANT_DECIDED_EVENT` to main; `site_grant_decide_native` now uses both). Already answered ⇒
  hide only.
- **Autonomous decision:** workflow approvals and write confirmations are server rows — ✕ hides
  only and leaves them pending (re-openable from the main window); auto-posting "rejected"/"cancel"
  on a window close would be an irreversible decision the person did not take. **OQ for B:** should
  ✕ on a write confirmation post `cancel` instead?
- Tauri API verified in `~/.cargo/registry/.../tauri-2.12.4` (Cargo.lock 2.12.4):
  `WindowEvent::CloseRequested { api }` (non_exhaustive), `CloseRequestApi::prevent_close`,
  `Window::hide`, `Window::label`. (Context7 not used; crate source is the pinned version.)

**Files:** `approval_window.rs` (new, 88 code LOC + tests), `ipc.rs` (+5), `ipc_site_grant.rs`
(+22/−8), `ipc_write_confirm.rs` (+1), `lib.rs` (1 line changed, code LOC 520 = ceiling).

**Tests.** `cargo test --lib` ⇒ **522 passed** (4 new `ipc::approval_window::tests`). Red when
reverted (`close_requested` returns `NotOurs` for every label = old behaviour): **3 failed**
(`closing_an_open_site_question_hides_and_answers_no_once`,
`closing_after_the_window_answered_only_hides`, `server_rows_and_an_empty_window_only_hide`).
`cargo fmt --check` clean, `cargo clippy --lib` no warnings.

**Needs real macOS app check:** (1) ask a site grant, close with ✕ ⇒ window hides, chat hears
"not granted", a second question opens the window again; (2) decide an approval in the window
(its own `close()`) then open another ⇒ no `window_missing`; (3) Cmd+Q still quits the app
(quit goes through `ExitRequested`/destroy, not `CloseRequested` — not verified without running);
(4) closing the main window behaves as before.

**Proposed ledger:** `Done (branch fix/governance-publish-and-approval-window:
ipc::approval_window CloseRequested ⇒ prevent_close+hide, pending site question answered "Không"
via ipc_site_grant::answer/announce; cargo 522/522, red-on-revert 3; real macOS check pending)`.
