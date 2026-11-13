# digital-worker-factory — Stage 3 W2 "Điều tra đơn hàng & thanh toán" (13 workflows) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Tool** (only library definitions; every MCP tool a READ but the templated Jira comment, L2) ·
> **Validation** (generated `keyed_reconcile` comparisons, `rule_table_decision` conclusions straight from sheet Bước) ·
> **Governance** (INC-14.1's dry-run payment check after AMS's approval; PL never invented: template table or the
> AMS run input `pl`, absent ⇒ hand-back skipped with a stated reason = degrade-to-resolvable).

## Gates (real output)
- `pack_from_template.py --template ams=… --template hr=… --check` → **rc 0** (whole repo, at the time of the run).
  My finish was done in-process for my stem only (scratch script, writes `packs/ams-w2-…json` alone).
- `pack_lint.py packs/ams-w2-order-payment-investigation.json --json` → **`ok: true`, 0 findings** (effective level L2 ⇒ no RAI record needed).
- Goldens on the shared fake engine: 13 sets, 40 cases, every set **exit 0** (decision_strict 1.0, evidence 1.0,
  unapproved writes 0, pii 0) in every installed tenant (SR-02.1 + SR-13.1 in fptshop AND long_chau); each `_broken` **exits 1**.
- PG :5434 (mutex): seed installs every workflow per its tenant scope as `tested`; publish refused `mcp_credential` → bind → `published` for the 10 published workflows (12 instances).
- `test_s3_w2_pack.py` + `test_s3_w2_golden.py` → **`42 passed in 17.57s`**. ruff clean; `legacy_name_gate` rc 0;
  `secret-scan.sh` on all 32 files `BLOCK=0 WARN=0 INFO=12 CLEAN`.

## Workflows
| Workflow | Tenant | Steps | Status | Conclusions (sheet Bước) | Missing / note |
|---|---|---|---|---|---|
| INC-03.1 TTOL không đẩy shop | long_chau | 10 | published | order_mismatch → Bước 8 · ticket_info_mismatch · not_checked · paid / not_paid (isPayment) | PL not in template ⇒ `pl` input; image read is by AMS/W1 (`paid_order_code`, `paid_amount` inputs) |
| INC-03.2 TTOL + voucher | long_chau | 11 | published | + paid_voucher_used / paid_voucher_unused / not_paid | voucher picked as `vouchers.0` (no per-code filter part) |
| INC-07.1 voucher đổi điểm khi hoàn tất | long_chau | 7 | published | info_mismatch → Bước 8 · **pl_pl1** (used) · **pl_pl2_2** (book/issued) · other_state | PL from generated `ams_conclusions`; PL1 `in_masterdata:false` (W1-02 flags it, known S1d P2) |
| INC-08.1 'đã ghi nhận thanh toán…' | fptshop | 4 | published | paid / not_paid | no attach step for the isPayment screenshot |
| INC-10.1 voucher ORCA | long_chau | 7 | **tested** | no_voucher → Bước 5 · voucher_no_message · voucher_message_found | Promotion lookup by SĐT has no definition (IR-1); validity date not compared |
| INC-11.1 Pay_Core.0090x | long_chau | 4 | published | paid / not_paid | "Tổng tiền = số tiền thanh toán" not computable (no sum part) |
| INC-14.1 'Thanh toán không thành công' | long_chau | 5 | published | error_reproduced → Bước 5 · no_error → Bước 8 + SR (AMS) | approval `platform.admin` (stand-in, realm has no ams.* role — OQ-W1-2); check is `check_order_payment` (dry-run read) |
| INC-15.1 huỷ, điểm không hoàn | long_chau | 5 | **tested** | order_not_cancelled · voucher_cancelled → Bước 8 · other_state → Bước 5 | IR-1 (needs a voucher code today) |
| INC-15.2 huỷ, điểm bị book | long_chau | 5 | **tested** | + voucher_booked → Bước 5 · other_state | IR-1; "Đang book" read as Promotion `issued` |
| INC-20.1 không map tiền | long_chau | 10 | published | as INC-03.1 | as INC-03.1 |
| SR-02.1 kiểm tra thông tin đơn | both | 5 | published | order_completed / order_not_completed → Bước 8 | e-invoice no. not an output of `get_order_lines` (IR-2); log needs `date_from/to` |
| SR-03.1 INC nhân viên | long_chau | 3 | published | per line: line_reward_points / line_no_reward_points → Bước 8 | employee code not used by any tool |
| SR-13.1 SMS/ZNS/OTP | both | 5 | published | system_sent → Bước 8 · not_sent → Bước 5 (route_project) | comment asks the requester when the date is missing; `messages.0` only |

No "Cần skill mới" step in W2. Writes: only `jira_add_comment` (INC-03.x/20.1 ask-for-image + result, SR-13.1 ask-for-info), templated, no phone/customer code (pinned by test).

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` | **new** overlay |
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | **new**, finished (draft + overlay, finish path) |
| `services/tests/fixtures/workflow_golden/wf_ams_{inc_03_1,inc_03_2,inc_07_1,inc_08_1,inc_10_1,inc_11_1,inc_14_1,inc_15_1,inc_15_2,inc_20_1,sr_02_1,sr_03_1,sr_13_1}{,_broken}.jsonl` | **new** (26) |
| `services/tests/test_s3_w2_pack.py` (10 tests), `services/tests/test_s3_w2_golden.py` (32 tests) | **new** |

No shared file edited (generator, lint, schemas, libraries, catalog, mock fixtures, fake engine untouched). The goldens were produced by a scratch generator that runs each specified case, asserts the template's intended conclusion and pins the observed values (kept outside the repo).

## Contracts (overlay → pack)
- Authored inputs: `pl` (string, optional, advanced — every workflow but INC-07.1); INC-03.x/20.1 `paid_order_code` (string, opt), `paid_amount` (integer, opt); INC-10.1 `promotion_code` (req), `voucher_code` (opt), `date_from/date_to` (date, req); INC-15.x `voucher_code` (req); SR-02.1 `date_from/date_to` (date, opt). Generated `todo_input_*` names kept, typed + labelled + noted (IR-3).
- Hand-back to `wf_ams_w1_02`: `{issue_key, project_key, issue_type, pl[, labels]}` ⊆ its declared inputs, required ones all passed (lint `handoff` clean).
- Optional definition param authored: INC-15.x `list_points_history.phone`.

## Red-on-revert (pack patched in place, test run, restored → 41 passed; `--check` of my stem "same")
| Revert | Result |
|---|---|
| INC-03.x/20.1 hand-off guard → `pl` only (no conclusion check) | 3 golden sets red |
| INC-07.1 PL2.2 rule reads `used` instead of `issued` | INC-07.1 golden red |
| INC-14.1 payment check not after the approval | 2 pack tests red |

## Integration requests (owner of the file applies)
1. **IR-1 (library-promotion, orders family):** `mcp_promotion_get_voucher_status` new patch version with optional `phone`, `promotion_code`, `from`, `to` params (the catalog/mock tool already accepts `voucher_code | phone`). Then INC-10.1/15.1/15.2 bind `phone = ${todo_input_1e135183}`, drop the `voucher_code` inputs and go `published`.
2. **IR-2 (library-rsa):** `mcp_rsa_get_order_lines` declares output `einvoice_no` (in the catalog + mock, missing from the definition's outputs ⇒ lint `data_flow`). Then SR-02.1 gets an "HĐĐT đã cấp?" rule.
3. **IR-3 (generator config `workflow_inputs.phrases`, WL-gen/H2):** map 'ảnh KH thanh toán thành công' → `payment_proof_attachment_id`, 'ảnh lỗi' → `error_attachment_id` (or `skip` when only evidence), 'mã voucher' → `voucher_code`, 'SĐT KH' → `customer_phone`, 'mã sản phẩm' → `sku`, 'thông tin KM/tiền thanh toán' → `skip`, 'mã nhân viên' → `skip`, 'thời gian nhận tin' → `message_date` (date), 'kênh' → `channel`, 'nội dung tin' → `message_text`. **Then my overlay must be renamed in the same change** (input names + `${…}` refs + goldens) — `--finish` merges inputs by name.
4. **IR-4 (W1 overlay):** W1-01's dispatcher `allowed_targets` lists the 8 pilots only; the route table already routes INC-03.1…SR-13.1 to W2 ⇒ refused at run until the 10 published W2 workflows are added (widen_contracts will then add W2's required inputs as optional to the other targets).
5. **IR-5 (generator, P3):** an attachment row followed by a comparison has no image-reading part (`document_ocr_fields`) — the "khớp ảnh" comparisons rely on AMS-entered `paid_order_code/paid_amount`; and INC-03.x/20.1 read `get_order` 3× (one per row).

## Autonomous decisions
- PL: only INC-07.1 has a template PL; elsewhere a run input `pl` (AMS) — never a guessed code; no PL ⇒ the hand-back is skipped with `degrade_when_skipped` (run `degraded`, reason says AMS decides / replies Bước 8).
- Bước 8 ("phản hồi Requester") has no W2 step (generator targets W1-02 only) ⇒ such conclusions end `degraded` with the reason; AMS replies.
- INC-03.x/20.1: comment "xin ảnh" only when no attachment id is given; the comparisons run only when the paid order/amount read off the image are given (else degraded, AMS compares).
- INC-07.1 step 4.1 compares the ticket's voucher code with Promotion's (missing ⇒ "không khớp"); the image/sum part is AMS's.
- Owner `khoipd` (as W1/W6/W7); approver `platform.admin` stand-in (OQ-W1-2).
- INC-10.1/15.x kept `tested` (IR-1) rather than publishing a workflow that needs a value the ticket does not carry.

## Open questions / new debt (orchestrator to ledger)
- **P2** No "first row matching X" in bindings: INC-03.2 voucher state, SR-13.1 message, INC-15 points line read `.0` of a list (may be another voucher/message) — needs a filter part or keyed comparison on the ticket's code.
- **P2** INC-10.1 promotion validity ("còn hiệu lực?") not compared — no "today" value in rule facts.
- **P2** Bước 8 reply has no W2 step / no hand-back to a reply workflow (W1-04?) — every reply branch ends `degraded`.
- **P3** INC-11.1 / INC-07.1 "tổng các line = tổng tiền đơn" needs a sum part.
- **P3** IR-3 `todo_input_*` names visible to users until the phrases are mapped.
- OQ (AMS): "Đang book" = Promotion state `issued`? PL per isPayment for INC-03/08/11/20 (template "chưa nêu").

## Versions
No dependency added; Context7 not used (no library API) — `unverified`.
