# digital-worker-factory — S4-close (last code slice before E2E-4) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `4fc75833` · **not committed** · no kind.
> Harness: **Governance** (TD-2035 approval rule in lint + generator, one shared "enforced approval" rule) · **Validation** (goldens) · **Tool** (W3 reads on PIM/AR/RSA Ecom) · **Observability/eval** (golden runner `--container`).

## Ready counts per worker (declared `published` / total, finished packs)
| Pack | Published / total | Not published (reason unchanged) |
|---|---|---|
| ams-w1-ticket-coordination | **4/4** | — |
| ams-w2-order-payment-investigation | 13/13 | — |
| ams-w3-finance-reconciliation | **7/7** (+INC-12.1, INC-19.1) | — |
| ams-w4-channel-integration-check | 2/8 | INC-02.x ×3, INC-04.x ×2, INC-06.1 (external/planned systems, recording) |
| ams-w5-customer-vaccination-data | 11/11 | — |
| ams-w6-access-config-admin | 7/7 | — |
| ams-w7-data-export | **3/3** (SR-08.1 published) | — |
| hr-h1 / h2 / h4 / h5 / h6 / h7 / h8 | 0/1 · 0/1 · 1/1 · 1/1 · 2/2 · 1/2 · 2/2 | wf_hr_15, wf_hr_04, wf_hr_11 (HR data / DPIA, as before) |
| **AMS total** | **47/53** | |
| **HR total** | **7/10** (+ `wf_leave_request` v1) | |

"Published" is the declared status. On install, every workflow still lands `tested` and is promoted only by the credential gate once the owner binds credentials (unchanged).

## 1. TD-2035: personal-data notice ⇒ approval (bug fix, spec Changelog 2026-10-24 (2))
- **Spec text checked:** "thông báo theo mẫu (jira_add_comment, add_attachment, send_mail, send_employee_message, jira_create_issue) = L2 — có PII thì workflow phải có duyệt". The spec names no exemption (no data-subject carve-out), so none was added.
- **One rule, three users:**
  - `dwf_catalog.gated_writes(tools, personal=True)` also returns catalog L2 writes. These are exactly the 5 notice tools.
  - `mcp_gate.enforced_approval_upstream(steps, write)` is the gate's own `_enforces` rule, now public. `assert_mcp_gate` uses it too.
- **Lint** (`_pack_lint_workflow.check_approvals(…, data_classes)`): a workflow whose `data_classes` are personal or sensitive (`data_classes.category_of`), with an L2 notice that has no enforced approval upstream, gets an `approval` finding. Before the fix, HEAD packs had 19 such notices in 15 workflows.
- **Generator** (`scripts/_pack_from_template_notice.py`, called from `--finish`): for such a write it inserts `<write>_notice_approval` right before the write.
  - The approval takes the write's parents and the write's guard (always-true when the write has no guard). Its payload carries the notice params, so the person sees the rendered text.
  - The role is the workflow's approver: the overlay's new workflow key `approver_role`, or else the single role of the workflow's own approval steps. With neither, `FinishError`.
  - Copy comes from config `personal_notice_approval`.
- **Authored roles** (stand-ins, as in the existing approvals):
  - W2 `platform.admin`: INC-03.1/03.2/20.1, SR-13.1.
  - W3 `finance.approver`: INC-13.1. This matches the golden approver; W3 had no approval before.
  - W5 `finance.approver`: SR-11.1/15.1/16.1/18.1/18.2.
  - W6 `finance.approver`: SR-12.1.
  - SR-01.x and SR-04.x took their workflow's role automatically.
- **Goldens:** the new approval is scripted (approve, in step order) in each affected golden. `human_approvals` was raised by the number of approvals the run reaches, in the broken cases too, so each one stays broken for its original reason. All 15 workflows pass the R-8 gates, and every broken case exits 1.

## 2. W3 INC-12.1 (fptshop, FADS) and INC-19.1 (long_chau) finished
- **Overlay:** params, rules, intent (8+/4), data classes and purpose, and goldens (3 cases + 1 broken each). The template names no PL for these, so AMS gives `pl` (same as W2). The hand-back to WF-W1-02 is guarded on `pl` plus the deciding rule; otherwise the run degrades with a reason.
- **INC-12.1 rules:** PIM status vs the portal NCC status read from the image (`portal_status`). These are 8 enum-pair rules: the rule table has no column-to-column comparison, and templated rule values are not resolved.
- **Extra inputs** (`transaction_date`, `portal_attachment_id`, `portal_status`, and the draft's `transaction_ref`) are optional, with guards and a degrade. If they were required, the W1-01 dispatcher's union rule (`widen_contracts`) would add them to all ~45 target workflows and force version bumps everywhere.
- **Mock:** added mode `ar.get_deposit_refund = __refunded__`.
- **Gateway:** `values-local.yaml` admits the service identity on `ar` and `pim`, which `test_dwf_gate_identity` pins.
- **The 5 existing W3 workflows:**
  - INC-01.1, 05.1, 16.1 and 16.2 differ only in `status`.
  - INC-13.1 also gained its TD-2035 approval (version 1.0.0 → 1.1.0). Item 1 takes precedence over "byte-identical" here.
  - The pack `deployment` widened to `[fptshop, long_chau]` with `workflow_tenants`.

## 3. Status convention
- W1 (4), W3 (7) and W7 SR-08.1 now declare `published`.
- **SR-08.1:** G-3 (per-workflow tenant scope) is fixed. `deployment.workflow_tenants` scopes it to `long_chau` only, so it publishes like the pilots. The W7 install test now binds and publishes it.
- **W1-01 version 1.1.0 → 1.2.0:** its derived `allowed_targets` gained INC-12.1 and INC-19.1.

## 4. Golden runner
`workflow_golden_run --container` (default `worker`; CI passes `python`) is passed to `kubectl exec -c`.

## Workflows changed (definition and/or status)
- **Definition + version bump:**
  - W1: `wf_ams_w1_01` 1.2.0
  - W2: `wf_ams_inc_03_1`, `_03_2`, `_20_1`, `wf_ams_sr_13_1` 1.2.0
  - W3: `wf_ams_inc_13_1` 1.1.0
  - W5: `wf_ams_sr_01_1`, `_01_2`, `_04_1`, `_04_2`, `_11_1`, `_15_1`, `_16_1`, `_18_1`, `_18_2` 1.2.0
  - W6: `wf_ams_sr_12_1` 1.2.0
- **New:** `wf_ams_inc_12_1`, `wf_ams_inc_19_1` (1.0.0, published).
- **Status only:** `wf_ams_w1_02/03/04`, `wf_ams_inc_01_1/05_1/16_1/16_2`, `wf_ams_sr_08_1`.
- `pack_version` is unchanged everywhere, so the signed RAI records still match.

## Files
- **Code:**
  - `scripts/_pack_from_template_notice.py` (new, 92 LOC)
  - `scripts/_pack_from_template_finish.py`
  - `scripts/_pack_from_template_config.json`
  - `scripts/_pack_lint_workflow.py`
  - `scripts/pack_lint.py`
  - `docs/specs/_tools/dwf_catalog.py`
  - `services/runtime/tools/mcp_gate.py`
  - `services/runtime/ai/eval/workflow_golden_run.py`
- **Data:**
  - overlays: W1, W2, W3, W5, W6, W7
  - the regenerated finished packs
  - `tools/mcp_mock/fixtures/ar.json`
  - `infra/helm/agentos-mcp-gateway/values-local.yaml`
  - 28 changed and 4 new goldens
- **Docs:**
  - `docs/guide/digital-worker-team-test-guide.html`: counts 45 → 47; W1/W3/SR-08.1 shown as published; 2 new rows; approval cells regenerated from the packs for the 15 workflows; the not-ready row removed
  - `docs/integrations/mcp-requirements.{html,xlsx}` (regenerated)
- **Tests:**
  - new: `test_dwf_notice_approval.py` (10)
  - shared helper: `_dwf_finish_support.without_notice_gates`
  - updated: `test_s1_w3_golden`, `test_s1_w3_pack`, `test_s1_w7_pack`, `test_s1d_finish`, `test_s1e_conclusions`, `test_s1e_pack_tables_admin` (fixture pins `tested`), `test_s3_w2/w5/w6_pack`, `test_dwf_pack_from_template` (12 generator modules), `test_workflow_golden_run` (+2)

## Gates (real output)
- `pack_from_template.py --check` (both templates): rc 0. `pack_lint` on `packs/*.json`: 55/55 OK, rc 0.
- Factory suites (+ `test_workflow_golden_run`, `test_mcp_gate`, `test_workforce_seed_pack`) on PG :5434, `-n 0`, mutex: **`2136 passed, 1 skipped in 337.33s`**.
- ruff clean on every changed `.py`. `legacy_name_gate.py --staged <changed>` rc 0. `secret-scan.sh <changed>`: `BLOCK=0 WARN=0 INFO=7 CLEAN` (the existing sample phone in the goldens).
- **Red on revert** (each run, then restored):

  | Reverted | Result |
  |---|---|
  | lint rule | 6 failed |
  | `--finish` wiring | 1 failed (fresh finish ≠ shipped) |
  | W3 finished pack | 9 failed |
  | W7 pack | 1 failed |
  | runner `--container` | 2 failed |

## Open / debt
- **OQ-E3-4 still applies:** WF-W1-02 refuses `labels: None`. INC-12.1/19.1 hand back without labels, the same as W2.
- **P3:** the rule table has no column-to-column comparison, so INC-12.1 uses enum pairs. A `value_column` operator would be the generic fix.
- **For B:** the W2/W3/W5/W6 notice approver roles are stand-ins (`platform.admin` / `finance.approver`), the same as the existing approvals.
- **TD-2035:** fixed here. The orchestrator owns the tracker/ledger status.
