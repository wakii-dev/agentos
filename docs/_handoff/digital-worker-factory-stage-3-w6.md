# digital-worker-factory — Stage 3 worker W6 (access / config admin, pack 1.1.0) — 2026-10-25

> Worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib`. Nothing committed. No kind.
> Harness: **Governance** (every L3 write after an approval with guard `"True"`, realm approver; declared degrade branches) ·
> **Validation** (synthetic golden + broken set per workflow on the shared fake engine) · **Tool** (Wave L library only, servers cut by `--finish`).

## Result
W6 pack `ams-w6-access-config-admin` **1.0.0 → 1.1.0**: SR-09.1 unchanged (sha256 pinned) + the 6 remaining workflows authored, all `published` (request; they install `tested` and the credential gate promotes them).

| Workflow | Tenants | Steps (draft structure) | L3 writes (after approval) | Status | Missing / limits |
|---|---|---|---|---|---|
| INC-17.1 ePayment – không có Manager | long_chau | get_approver → approval → FIM ticket → Jira comment → hand-back W1-04 | uservices.create_fim_ticket (guard: Manager defined; else **degraded** "liên hệ KTHO") | published | "no Manager" branch not driveable on the mock (no fixture mode) |
| INC-17.2 ePayment – không có đơn vị duyệt | long_chau | list_user_groups → approval → FIM → comment → hand-back | FIM (guard: `approval_group_mail in group_mails`; else **degraded** "liên hệ HR add group mail") | published | FLC@ full address unknown ⇒ run input `approval_group_mail` (OQ-W6-3); FIM `department` = `FLC` (template unit) |
| SR-05.1 Tạo kho và shop | fptshop, long_chau | get_issue → get_attachment (guarded on an attachment) → approval → get_shop → upsert (exists) / get_shop → upsert (new) → create_warehouses → comment → hand-back | upsert_shop (update XOR create), create_warehouses (9 kho con 010…090, template 4.2.3) | published | create branch (shop not found) not driveable on the mock; `connector_code` (8→L, 58→VX) is a run input — no string-derive primitive; KSNH fields = object input (W1 extracts) |
| SR-10.1 Phân quyền Confluence/Jira/Tailieu | fptshop, long_chau | get_issue → Atlassian get_user_access → Tailieu get_user_access → approval → grants ×2 → comment → hand-back | jira-confluence.grant_user_access (space), doc-library.grant_user_access (guard `doc_group`) | published | **Jira project not automated**: optional MCP args are omitted only at install, not per run, so the usage binds `space_key` only (IR-2). "First login" only reported (template gives no handling) |
| SR-12.1 NCC chưa thấy PO | fptshop | get_supplier_account → classify_skus → comment → hand-back | none (read + L2 comment) | published | conclusion "nhãn SKU ∈ quyền NCC" left to AMS (both lists in the comment); no evaluator step in the draft |
| SR-17.1 Thay đổi khu vực | fptshop, long_chau | get_region (shop + new region) → comment → hand-back | none | published | template has no change step ("Không có bước thay đổi") — AMS changes the region |
| SR-09.1 (1.0.0) | long_chau | unchanged | IAM grant | published | — |

Approver role everywhere: `finance.approver` (stand-in, OQ-W67-2; no `ams.*` realm role). Intent: 8 vi examples + 4 negatives per workflow, siblings as negatives (ePayment 17.1↔17.2, IAM↔Confluence↔NCC↔DSMS).

## Files
- `services/runtime/workforce_seed/packs/authoring/ams-w6-access-config-admin.json` (overlay: 6 workflows, pack 1.1.0, comments)
- `services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json` (finished — regenerated **in-process for this stem only**, other stems untouched)
- `services/tests/fixtures/workflow_golden/wf_ams_{inc_17_1,inc_17_2,sr_05_1,sr_10_1,sr_12_1,sr_17_1}{,_broken}.jsonl` (3–4 cases each, `synthetic: true`)
- `docs/governance/rai/ams-w6-access-config-admin.json` — re-signed for 1.1.0 (khoipd, 2026-10-25, revision 2.0, data_classes of all 7, new conditions/risks)
- **new** `services/tests/test_s3_w6_pack.py` (245 LOC), `services/tests/test_s3_w6_golden.py` (84)
- **outside my list, minimal:** `services/tests/test_s1_w6_pack.py` — 3 assertions pinned "only the pilot ships / servers == pilot tools / deployment == long_chau only", false by construction once the rest ships; now: pilot still ships, pilot tools ⊆ servers, `workflow_tenants[SR-09.1] == [long_chau]`; PG test installs the Wave L libraries. Every SR-09.1 property (approvals, golden, publish gate) kept.

## Contracts (author-side shapes)
- New run inputs: INC-17.1 `todo_input_ce264e1a` (Phòng ban), `todo_input_368bdc1f` (user); INC-17.2 `todo_input_42d62fcd` (email), `approval_group_mail`; SR-05.1 `todo_input_5ed355fa` (**object**, keys = DSMS `upsert_shop.fields`: legal_entity, region, name, address, main_warehouse, tm_account, sales_zone, business_type), `shop_code`, `connector_code`; SR-10.1 `todo_input_12dea96f` (user), `todo_input_bd23fb72` (link text), `group`, `space_key?`, `doc_group?`; SR-12.1 `todo_input_a15a8edc`, `todo_input_ca306983`, `todo_input_cf559ae3` (**array** SKU); SR-17.1 `todo_input_0f5d51e7`, `todo_input_e67ab216`. `todo_input_e001a877` (ảnh lỗi) optional/advanced.
- Hand-back to W1-04: `{issue_key}` (as SR-09.1). W1's dispatcher `allowed_targets` does NOT list the new workflows (not my file) — W1 refuses routing to them (loud) until added.

## Gates (real output)
- `pack_lint.py <pack> --json` → `"ok": true, "findings": []` (RAI record covers 1.1.0).
- Stem check (draft + overlay → finished, in-process, widen over all overlays): draft and finished match disk. Whole-repo `--check` → rc 1, **only** `ams-w2-order-payment-investigation.json` drifts (W2 in progress, not mine); W6 clean.
- Goldens (fake engine): every set `decision_strict=1.0, unapproved_writes=0, evidence_rate=1.0`; every `_broken` exit 1.
- PG :5434 (mutex, `-n 0`): `test_s3_w6_pack test_s3_w6_golden test_s1_w6_pack` + neighbours (wl_config defs, s1d finish/gen/handoff, s1c route handoff, dwf_pack_from_template, wl_gen) → **`1 failed, 227 passed`**; the 1 = `test_dwf_pack_from_template::test_generator_code_names_no_use_case` (`10 == 9` generator files — a new `_pack_from_template_library.py` from the H2 agent, not mine). Install → publish refused (`mcp_credential`) → bind → published for all 9 tenant instances, out-of-scope tenants not installed, re-seed idempotent.
- ruff clean; `legacy_name_gate` rc 0; `secret-scan.sh` (13 files) `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (finished pack mutated, tests run, restored — `cmp` identical)
| Mutation | Result |
|---|---|
| INC-17.2 FIM guard → `"True"` | 3 failed (golden, degrade test, declared-branch test) |
| SR-10.1 approver → `ams.lead` | 4 failed (realm-approver, golden ×2 tenants, L3-after-approval) |
| SR-05.1 create-upsert guard removed | 3 failed (golden ×2 tenants: writes 4 ≠ 3, branch test) |

## Integration requests (exact)
1. **Generator config `scripts/_pack_from_template_config.json` `workflow_inputs.phrases`** (removes every `todo_input_*`): `"Phòng ban"→department`, `"tên/mã user"→username`, `"ảnh lỗi"→{skip: "bằng chứng trên ticket — workflow không đọc tệp"}`, `"Email user"→user_email`, `"Thông tin shop từ KSNH (…)"→shop_info (type object)`, `"User"→username`, `"link/space/project cần phân quyền"→access_request`, `"Account NCC"→supplier_code`, `"mã PO"→po_no`, `"SKU"→sku (array)`, `"Mã shop"→shop_code`, `"khu vực mới"→new_region`. Then rename the same names in the W6 overlay (inputs + `${…}` refs; one sed per name) and regenerate — note SR-05.1 already has an authored `shop_code`, so map "Mã shop" for SR-17.1 only or drop the authored one.
2. **Platform (generic): runtime omission of an optional MCP argument** whose `${x?}` resolves to null (today `skill_library._omit` drops absent optionals only at install). Needed for oneOf/anyOf tools chosen per run (SR-10.1 project vs space). Then bind `project_key: ${access_project_key?}` too.
3. **Mock fixture modes** (`tools/mcp_mock/fixtures`): `epayment.get_approver` `__no_manager__` (`manager_username: ""`), `dsms.get_shop` `__not_found__` (shop absent shape — also decide the REAL not-found contract: error vs empty), so the INC-17.1 degrade and SR-05.1 create branches get golden cases.
4. **W1 overlay**: add the 6 new W6 ids to the dispatcher `allowed_targets` + route rows — caution: `widen_contracts` then adds the union inputs to every target, which CHANGES SR-09.1's definition ⇒ needs a workflow `version` bump (published versions are immutable).
5. `test_dwf_pack_from_template::test_generator_code_names_no_use_case`: count 9 → 10 for the H2 generator file.

## Open questions (B / AMS)
- **OQ-W6-1** SR-05.1/SR-17.1 template says "Người làm, agent hỗ trợ"; the pilot lets the agent write DSMS after AMS approval. Confirm.
- **OQ-W6-2** SR-05.1 Typeshop: 58xxx is both Vaccine and Xét nghiệm (template issue) — connector code VX for both?
- **OQ-W6-3** INC-17.2 full FLC@ group address (then a tenant param instead of a run input); INC-17.1/17.2 FIM `department` for 17.2 = unit `FLC`?
- **OQ-W6-4** SR-10.1 handling when the user has never logged in (reported only today).
- **OQ-W6-5** SR-12.1 / SR-17.1 conclusions are AMS's (no evaluator step); add a comparison step in the generator?

## New debt
- **P2** input names `todo_input_<sha8>` in a published pack (IR-1).
- **P2** SR-10.1 Jira-project grants not automated; a Jira-project + Tailieu ticket grants only Tailieu (AMS sees the request at approval) (IR-2).
- **P3** comment bodies embed lists as Python reprs (`['a', 'b']`) — no join primitive in `${…}`.
- **P3** `--finish` has no per-stem mode; Stage 3 agents finish in-process (scratch), which is easy to get wrong.

## Versions
No new dependency; Context7 not used (no library API) — `unverified`.
