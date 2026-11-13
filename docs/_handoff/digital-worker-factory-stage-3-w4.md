# digital-worker-factory — Stage 3 W4 "Kênh & tích hợp" (T-31) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Tool** (MCP reads only) · **Validation** (generated `keyed_reconcile` + deterministic rule table) ·
> **Orchestration** (hand-back to WF-W1-02 only on a mismatch).

## Result (gates, real output)
- In-process finish/check of **this stem only** (generator functions, nothing else written): `check ok`.
  Read-only whole-repo `pack_from_template.py --check` → **rc 0** (at the time of the run, with the other agents' files present).
- `pack_lint.py packs/ams-w4-channel-integration-check.json --json` → **`"ok": true`, 0 findings** (no ≥L3 step ⇒ no RAI record).
- Goldens on the shared fake engine: `wf_ams_inc_18_1` (3 cases) **exit 0** (decision_strict 1.0, evidence 1.0, unapproved writes 0, pii 0); `_broken` **exit 1**.
- PG :5434 (mutex): libraries installed canonically → `seed_worker_pack --pack ams-w4-…` → `tested` → publish refused `mcp_credential` → bind (2 usages) → **published** (fptshop).
- `test_s3_w4_golden.py` + `test_s3_w4_pack.py` → **`13 passed in 10.42s`**. ruff clean; `legacy_name_gate` rc 0; `secret-scan.sh` (6 files) `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Workflows
| Workflow | Steps | Status | Why / what is missing |
|---|---|---|---|
| INC-18.1 RSA ↔ POS trạng thái đơn | 5 (RSA get_order, POS get_order, keyed_reconcile, rule_table_decision, hand-back) | **published** (fptshop) | — |
| INC-02.1 giỏ hàng/thanh toán | 9 (5 todo_new_skill) | held (`deploy:false`) | Web/App FPTShop steps #1/#4/#5/#7 + `action:thực hiện` #3 = external site (Cowork replay), emitted as `todo_new_skill` |
| INC-02.2 detail sản phẩm | 4 (1 todo) | held | core check = UI on FPTShop web (device) vs CMS |
| INC-02.3 lỗi UI | 4 (1 todo) | held | same as 02.2 |
| INC-04.1 comment FB không về Omni | 7 (1 todo) | held | the Facebook comment read (#2) is the core check (device) |
| INC-04.2 comment về trễ | 7 (1 todo) | held | same; "rất lâu" also undefined in the template |
| INC-06.1 lệch trạng thái giao hàng ĐH ↔ NVC | 5 | held | NVC portal is external (spec R-5 list "NVC"): the generator emits `keyed_reconcile` but **no read step for the carrier side** (2 RSA reads, right side has no source) |
| INC-09.1 boltech trả hàng | 8 | held | template "Kết quả: Chưa nêu trong v01" (no conclusion/PL); `check_return.lines` accepts only `{sku, qty}` but every upstream `lines` carries `amount`/`warranty_sku` (mock contract refuses) |

"Tested" for the held ones is not expressible: `--finish` refuses any `TODO_NEW_SKILL`, so a workflow carrying one can only be `deploy:false`.

## INC-18.1 data flow
`order_code` (+ ticket envelope) → `s01_get_order` (rsa-by-project) → `s02a_get_order` (pos) → `s02b_compare`
left/right = one row `{order_code, status, created_at, completed_at?}` each, keys `[order_code]`, compare
`[status, created_at, completed_at]`, tolerance 0 → `s03a_detect` rules `rsa_pos_match` (Bước 8) / `rsa_pos_mismatch`
(Bước 5) → `s03b_handoff` to WF-W1-02 `{issue_key, project_key, issue_type, pl = decision id}` **guarded on
`reconciled.0._match != 'match'`**. `completed_at` is optional (`?`): an unfinished/cancelled order is a mismatch, not a failed run.
Golden: match (ORD-MOCK-0001) · RSA processing (0002) · RSA cancelled (0003) vs POS completed. Approver: none in this workflow. Owner `khoipd` (as W1/W6/W7).

## Red-on-revert (overlay probe → re-finish → golden; restored, `check ok`, 13 passed)
| Revert | Result |
|---|---|
| `s03b_handoff.guard` removed | golden r8 gate **1 failed** (match case handed to W1-02) |
| `completed_at?` → `completed_at` | golden r8 gate **1 failed** (2 cases: run fails on missing value) |
Both are also pinned in-test (`test_a_matching_order_is_not_handed_to_w1_02`, `test_an_unfinished_order_is_a_mismatch_not_a_failed_run`).

## Files
- **new** `services/runtime/workforce_seed/packs/authoring/ams-w4-channel-integration-check.json` (overlay)
- **new** `services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json` (finished, written in-process for this stem)
- **new** `services/tests/fixtures/workflow_golden/wf_ams_inc_18_1{,_broken}.jsonl`
- **new** `services/tests/test_s3_w4_golden.py` (5), `services/tests/test_s3_w4_pack.py` (8)

## Integration requests (orchestrator / generator owner)
1. **Generator — external-site rows ⇒ device step.** A Bước row whose system is in spec §Hệ thống ngoài (`Web/App FPTShop`, `Facebook`, `Portal của từng NVC`) and whose "Cách agent truy cập" says Cowork should emit the existing machine-step shape (`packs/device-sample.json`): `{"type":"activity","activity":"edge_dispatch","inputs":{"run_id":"${run_id}","step_id":"<id>","kind":"replay_web","recording_id":"TODO_AUTHOR", …},"outputs":[…],"retry_policy":{"max_attempts":0,…}}` instead of `todo_new_skill`, with `TODO_AUTHOR` for the recorded flow; write rows (INC-02.1#3 "Tạo đơn") additionally gated like an MCP write (spec R-5 / mcp_gate). Affects INC-02.1 #1/#3/#4/#5/#7, INC-02.2 #1, INC-02.3 #1, INC-04.1 #2, INC-04.2 #2 and **INC-06.1 #3** (today a `keyed_reconcile` with no carrier read before it — the generator should emit the device read, then the comparison).
2. **Generator — `check_return.lines` projection.** INC-09.1 #5 needs `lines` = `{sku, qty}` (mock contract `additionalProperties:false`); a `template_columns_select` part before an MCP tool whose array input is narrower than its upstream rows (or a definition-level projection).
3. **Generator — Bước 8 branch.** Use cases whose "khớp" result is "Bước 8: phản hồi Requester" have only a W1-02 hand-back; a W1-04 hand-back for that branch would close the loop (INC-18.1 today ends `succeeded` with the conclusion, AMS replies).
4. **Generator P3** — INC-09.1 emits `get_return_order` twice (#2 and #3 rows, same params).
5. **W1 dispatcher** — add `wf_ams_inc_18_1` to W1-01 `allowed_targets` + route row so tickets reach it (W1 overlay, not mine); `widen_contracts` then applies.
6. `services/tests/test_s1d_finish.py` `PILOTS` += `"ams-w4-channel-integration-check"` if that pin lists overlays.
7. CI seed order: library-rsa, -pos, -reconcile, -rules, -workflow → `ams-w4-channel-integration-check` (owner binds rsa-by-project + pos).

## Open questions (B / AMS)
- **OQ-W4-1** RSA and POS status vocabularies: the mock uses the same codes; a real mapping table (RSA code ↔ POS code) may be needed before comparing `status` verbatim.
- **OQ-W4-2** INC-18.1 / INC-06.1 / INC-02.x PL "chưa nêu": the hand-back carries the decision id; W1-02 flags it `left_only` and AMS picks the PL at its approval (same degrade as W3 P2).
- **OQ-9 / OQ-8** (spec) Web/App FPTShop and NVC portals: Cowork extension vs internal API — decides integration request 1.
- **OQ-W4-3** INC-09.1 has no conclusion in the template; AMS to state the outcomes/PL.

## New debt (orchestrator to ledger)
- **P2** the 4 generator gaps above (1–4); 7 of 8 W4 workflows wait on them.
- **P3** the generated `ams_conclusions` table (INC-04.x rows) ships in the finished pack although no deployed workflow reads it.

## Versions
No dependency added; Context7 not used (no library API) — `unverified`.
