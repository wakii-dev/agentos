# digital-worker-factory — Stage 3 W5 "Hỗ trợ dữ liệu khách hàng & tiêm chủng" — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Tool** (library definitions only, no fake tool) · **Validation** (deterministic `keyed_reconcile` "2 mã KH cùng một KH?" gating approval + write) · **Security** (personal + health data classes, minimal fields, no LLM step, SĐT never in a comment) · **Governance** (the one L3 write after an AMS approval on the same guard; deletions / TCQG push are person steps; RAI record signed).

## Result
| Workflow | Use case | Steps | Status | What is missing |
|---|---|---|---|---|
| `wf_ams_sr_01_1` | Cập nhật/gỡ mã TCQG | 8 | **tested** | the update sets the code on the right customer; **removing it from the wrong one has no step** (generator emits one update part — IR-2) |
| `wf_ams_sr_01_2` | Inactive KH trùng | 8 | published | mismatch golden needs a per-argument mock (IR-3; pinned by unit test) |
| `wf_ams_sr_04_1` | Xoá lịch sử mua hàng | 5 | published | deletion is a person on Tool 87333 (R-11, by design) |
| `wf_ams_sr_04_2` | Huỷ tài khoản gia đình | 5 | published | same |
| `wf_ams_sr_11_1` | Lỗi đẩy tiêm TCQG | 3 | published | — (verify only, as the template) |
| `wf_ams_sr_14_1` | Kiểm tra thông tin KH | 5 | published | "khi nào cần Bước 6" not in template ⇒ the person step always asks |
| `wf_ams_sr_15_1` | Kiểm tra ZNS/SMS nhắc hẹn | 6 | published | "nothing sent" path needs an empty mock mode (IR-3; pinned by unit test) |
| `wf_ams_sr_16_1` | Account TCQG của shop | 3 | published | template has no update step (AMS updates) |
| `wf_ams_sr_18_1` | Cập nhật mũi tiêm | 3 | published | template has no update step / no tool (OQ-W5-2) |
| `wf_ams_sr_18_2` | Xoá lịch sử mũi tiêm | 3 | published | no delete tool, worker never deletes health data (OQ-W5-2) |
| `wf_ams_sr_19_1` | Đồng bộ TCQG "Yêu cầu không hợp lệ" | 5 | published | the push is a person step (`push_tcqg_dose` L4 not installed) |

Tenant: **long_chau only** (`deployment.kind: tenant`, generator) — template Worker-Workflow-Skill sheet gives `long_chau` for all 11.
No "cần skill mới" step in W5.

## Gates (real output)
- In-process finish of my stem only (orchestrator rule): `drift: none`. Whole-repo `pack_from_template.py --check` → **rc 0** (at the time of the run).
- `pack_lint.py packs/ams-w5-customer-vaccination-data.json --json` → `"ok": true, "findings": []`.
- Goldens on the shared fake engine: 11 × 3 cases, **decision_strict 1.0, evidence 1.0, unapproved_writes 0, pii 0**; every `_broken` **exit 1**.
- PG :5434 (mutex): seed installs 11 as `tested` in long_chau; 10 publishes refused `mcp_credential` → bind → `published`; re-seed idempotent; `wf_ams_sr_01_1` stays `tested`.
- `pytest services/tests/test_s3_w5_golden.py services/tests/test_s3_w5_pack.py -n 0` → **`36 passed in 13.46s`**.
- ruff `All checks passed!`; `legacy_name_gate.py` rc 0; `secret-scan.sh` on all my files `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (overlay/RAI mutated → finish → run → restored → 36 passed)
| Revert | Result |
|---|---|
| `s04_update_customer` guard → `"True"` (write no longer waits for the match) | 4 failed |
| `s03_approval` role → `ams.approver` (not in realm) | 3 failed |
| SĐT input echoed into the SR-15.1 comment | 1 failed |
| RAI record removed | 1 failed (lint `rai`) |

## Files (mine only)
- **new** `services/runtime/workforce_seed/packs/authoring/ams-w5-customer-vaccination-data.json` (overlay)
- **new** `services/runtime/workforce_seed/packs/ams-w5-customer-vaccination-data.json` (finish output, my stem only)
- **new** `services/tests/fixtures/workflow_golden/wf_ams_sr_{01_1,01_2,04_1,04_2,11_1,14_1,15_1,16_1,18_1,18_2,19_1}{,_broken}.jsonl`
- **new** `services/tests/test_s3_w5_pack.py` (10 tests), `test_s3_w5_golden.py` (26 tests)
- **new** `docs/governance/rai/ams-w5-customer-vaccination-data.json` (khoipd, 2026-10-25, L3, approved_with_conditions)

## Contracts / shapes
- Inputs: the generator's `todo_input_<sha8>` names are kept (overlay merges by name; it cannot rename) with authored label/type/note; phrases the workflow does not read (`ảnh lỗi`, `xác nhận đồng ý của KH`, `confirm của TBP CSKH`) are `required:false, advanced:true` with the reason. One new input: `customer_code_other` (SR-01.x — "2 mã KH" is two values).
- SR-01.x: `s02c_compare` = `keyed_reconcile` with `left: ["${s01_get_customer.profile}"]`, `right: ["${s02a_get_customer.profile}"]`, `keys [full_name_masked]`, `compare_fields [phone_masked]`, `tolerance 0`; `s03_approval.guard == s04_update_customer.guard == "s02c_compare.reconciled.0._match == 'match'"` (+ degrade reason). `update_customer.changes`: `{tcqg_code: ${mã TCQG}}` (01.1) / `{status: inactive}` on `customer_code_other` (01.2).
- SR-15.1: person step guard `not s02a_list_messages.messages and not s02b_list_calls.calls` (Bước 6 "Nếu Step 4 NOT OK").
- Hand-back to `wf_ams_w1_04` with `{issue_key}` everywhere. Approvers: `finance.approver` (AMS / TBP CSKH stand-in), `platform.admin` (người thực hiện / dự án stand-in).

## Integration requests (shared files — not edited by me)
1. **Generator config `workflow_inputs.phrases`** (owner: generator): `"2 mã KH"` → two inputs `customer_code` + `customer_code_other`; `"mã TCQG"` → `tcqg_code`; `"ảnh minh chứng"` → `attachment_id` (Mã tệp ảnh minh chứng); `"SĐT KH"` → `customer_phone`; `"Mã KH"`, `"Mã KH / mã LCV / mã TCQG"`, `"Mã KH/mã LCV/mã TCQG"` → `customer_code`; `"thời gian"` → `message_date`; `"kênh"` → `channel`; `"nội dung"` → `message_content`; `"Mã shop"` → `shop_code`; `"địa chỉ"` → `shop_address`; `"account shop"` → `shop_account`; `"thông tin mũi tiêm"` → `dose_info`; `"mũi tiêm cần xoá"` → `dose_id`; `skip`: `"ảnh lỗi"`, `"xác nhận đồng ý của KH"` (bằng chứng trên ticket), `"confirm của Trưởng bộ phận CSKH"` (bước duyệt trên AgentOS). Then I rename the `${todo_input_*}` refs in my overlay (mechanical).
2. **Generator (structure)**: SR-01.1 row 4 "Cập nhật mã TCQG trên profile KH đúng, gỡ khỏi mã KH sai" is two RSA writes — emit a second `update_customer` part (or a for_each over the pair). Until then `wf_ams_sr_01_1` stays `tested`.
3. **Mock fixtures** (`tools/mcp_mock/fixtures/rsa-by-project.json`, `rsa-vaccine.json`, `ptt-notify.json`): `get_customer` `fixture_by_argument: customer_code` + an override for a second synthetic customer (mismatch golden SR-01.x); `list_messages` / `list_calls` mode `__none__` (empty list) for the SR-15.1 project path.
4. **Library `library-rsa` `mcp_rsa_get_customer@1.0.0`** (owner WL-orders): `spec.outputs` lists only `profile, family_accounts`; the catalog and the mock also return `lcv_code`, `tcqg_code`, which W5 comments read (`${…tcqg_code || 'chưa có'}`). Add both outputs (patch version).
5. **W1 overlay** (owner W1): add the 10 published W5 workflows to `s07b_action.allowed_targets` + their routes; `widen_contracts` will then add W1's optional dispatcher inputs to my workflows (re-run my finish).

## Open questions (B / AMS)
- **OQ-W5-1** Realm has no `ams.*` / CSKH roles — stand-ins `finance.approver`, `platform.admin` (same as W6/W7).
- **OQ-W5-2** SR-16.1 / SR-18.1 / SR-18.2: template has no update/delete step and the catalog no tool (account shop, dose update, dose delete) — confirm they stay "verify + hand back to AMS".
- **OQ-W5-3** Real identity check for "2 mã KH cùng một KH": masked name + masked phone only (minimal data); confirm the RSA fields AMS really compares.
- **OQ-7** DPIA for health data (vaccination history, TCQG code) before any real data.

## New debt (orchestrator to ledger)
- **P2** Overlay cannot rename a generated input (`_merge_inputs` by name) ⇒ hash names live in finished packs until the phrase config lands.
- **P2** Golden view cannot address list items (`reconciled.0._match`) — goldens assert whole lists.
- **P3** A guard-false approval step leaves no step row/output in the fake engine (`steps.<id>.status` missing) — differs from a guard-false skill step.

## Versions
No dependency added; Context7 not used (no library API) — `unverified`.
