# digital-worker-factory — Stage 3 H5 "QHLĐ – Hợp đồng & đánh giá" (WF-HR-06, WF-HR-07) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Tool** (library definitions only, no faked tool) · **Governance** (3 approvals gate the 3 L3 writes; signer = a person) ·
> **Validation** (deterministic kind ↔ change-type guard, missing field ⇒ fail loud, no match ⇒ degraded with reason) ·
> **Security** (minimal fields, no LLM step, pairing by run input, never guessed).

## Workflows
| Workflow | Steps | Status | Missing / why |
|---|---|---|---|
| `wf_hr_07` HĐTV / HĐLĐ / PLHĐ | 15 (3 approvals, 3 L3 writes, 2 L2 messages, 2 notify) | **published** (both tenants, after credential bind) | auto re-remind after 2–3 days (no wait step); one CBNV per run (see decisions) |
| `wf_hr_06` Đánh giá 360 | 11 in the draft | **held** (`deploy: false`, not in the finished pack) | s08 "Thu kết quả survey" = cần skill mới, *chờ sub-system khảo sát của AgentOS* (B 2026-10-25) |

**Why WF-HR-06 is held, not published:** the survey is the core of the workflow. Step 6 mails "Thư mời + link survey", step 9 scores the survey answers, and the result (bảng điểm 360) is the scored survey. Without the survey sub-system, every step after the rater list has nothing to work on. The template also marks HR-06 "Đã log CR (Đang làm) – tránh trùng". It cannot even install as `tested`: the generator emits `todo_new_skill@0.0.0` (+ `TODO_NEW_SKILL`), which `--finish` refuses (markers) and install cannot resolve. See IR-1.

## WF-HR-07 data flow
Run inputs: `period` (YYYY-MM), `employee_id` (required), `contract_template` (enum `hdtv|hdld|plhd`), `signer` (the authorised signer on eContract).
`s01 list_employee_changes(period)` → `s02 template_columns_select` (`employee_id, ho_ten, chuc_danh, don_vi, loai_bien_dong, ngay_hieu_luc, ngay_het_han_hd`) → **s03 HR approval** (`hr.approver`) → `s04 create_contract` for_each row, guarded per item on *kind ↔ change type* (hdtv↔new_hire, hdld↔contract_renewal, plhd↔transfer, from template HR-07 TT2/E9) AND `item.employee_id == employee_id`. Fields come from the confirmed row; a missing field fails loud ("Chạy lỗi → dừng"). → **s05 QHLĐ approval** (`hr.lead`) → `s06 submit_contract_signing` per created contract, signers `[signer, employee_id]` → `s07a` notify + `s07b` Long Chill message to the CBNV → `s08/s09 list_signing_status(period)` (s08 degrades with a reason when no contract was created) → **s10 HR approval** (`hr.approver`) → `s11a get_signed_file` → `s11b attach_contract(employee_id = run input)` → `s12a` notify + `s12b` message.

## Result (gates)
- Generator: `pack_from_template.py --check` (whole repo) **rc 0**. The stem was finished **in-process for this stem only** (scratch script, the same `build_all` + `finish` + `widen_contracts` + `check_markers`). Only `packs/hr-h5-labor-contract-review.json` was written. The draft is byte-identical to a fresh generation.
- `pack_lint.py packs/hr-h5-labor-contract-review.json --json` → **`"ok": true`, 0 findings** (signed RAI record).
- Goldens on the shared fake engine: `wf_hr_07.jsonl` (6 cases) passes in **fptshop and long_chau**: decision_strict 1.0, evidence 1.0, unapproved_writes 0, pii 0. `wf_hr_07_broken.jsonl` **exits 1**.
- PG :5434 (mutex): `seed_worker_pack --pack hr-h5-…` installs in both tenants as `tested` → publish refused `mcp_credential` → 9 usages bound → **published**.
- Tests: `test_s3_h5_pack.py` + `test_s3_h5_golden.py` → **`16 passed in 10.79s`**. ruff clean; `legacy_name_gate` rc 0; `secret-scan.sh` (7 files) `BLOCK=0 WARN=0 INFO=0 CLEAN`.

Golden cases: full HĐTV chain (5 writes) · missing contract end date ⇒ failed, 0 writes · resignation with hdtv ⇒ degraded, 0 writes · HR rejects the data ⇒ nothing created · QHLĐ rejects ⇒ draft only, not sent to sign · HR rejects the signing result ⇒ nothing stored on Inside. Broken case: a contract is expected for a resignation.

## Red-on-revert (overlay probe → in-process finish → run → restore; restored = 16 passed, files `cmp`-identical)
| Revert | Result |
|---|---|
| s04 guard without the employee pairing | 4 failed |
| s06 per-item guard removed (None items from skipped rows) | 3 failed |
| s08 `degrade_when_skipped` removed | 2 failed |
| (in-test) s04 guard without the kind mapping | golden exit 1, degraded case red |
| engine parity shim off (scratch run) | golden exit 1, 5 cases red |

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/hr-h5-labor-contract-review.json` | **new** overlay |
| `services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json` | **new**, generated (finish) |
| `services/tests/fixtures/workflow_golden/wf_hr_07{,_broken}.jsonl` | **new** synthetic goldens |
| `services/tests/test_s3_h5_pack.py` (8), `test_s3_h5_golden.py` (7 → 8 with the tenant param) | **new** |
| `docs/governance/rai/hr-h5-labor-contract-review.json` | **new**, signed khoipd 2026-10-25, L3, approved_with_conditions |
No shared file edited (generator, lint, schemas, libraries, catalog, mock fixtures, fake engine untouched).

## Integration requests
1. **IR-1 (generator owner):** a row on a `pending_channels` channel should become the generator's *human* step (approval + `degrade_when_skipped` with the pending reason) instead of `todo_new_skill`. Then WF-HR-06 can install as `tested` (still not published) once B wants it visible. Today the only option is `deploy:false`.
2. **IR-2 (fake-engine owner, H2 agent this stage):** engine parity. Both real engines dispatch a `for_each` step BEFORE its guard, which is evaluated per item (`workflow._execute_step` → `step_for_each.run_on_temporal`; `Executor._run_step` → `run_in_process`). `_golden_fake_engine.GoldenEngine._advance` evaluates the guard first at step level, where the item is unbound, and skips the whole step. Fix: in `_advance`, skip the step-level guard when `step.get("for_each")` (the child guard in `_for_each` already applies it). My test carries a local shim `_ItemGuard` that does exactly this. Drop it once the engine is fixed.
3. **IR-3 (runtime, for_each):** a for_each result should keep the item, or the platform needs a pairing step (contract ↔ employee). Then WF-HR-07 can run one batch per period instead of one CBNV per run.
4. **IR-4:** `data_classes.CLASS_CATEGORY` += `labor_contract` (today it falls back to `personal`, fail-closed; it may deserve `sensitive` because a contract carries the salary).
5. **IR-5:** `test_s1d_finish.PILOTS` += `hr-h5-labor-contract-review` if that pin lists every overlay (it was green in my run).
6. CI seeding: `library-inside` 1.1.0, `library-econtract`, `library-long-chill` 1.1.0, `library-table` → `hr-h5-labor-contract-review` (owner `khoipd` binds econtract + inside + long-chill per tenant).

## Autonomous decisions
- **One CBNV per run.** `create_contract` returns only `contract_id`, and the for_each result drops the item. In a batch, the signed file cannot be paired with the right Inside record (an L3 write). So `employee_id` is a required run input, and the s04 guard enforces it.
- **Contract kind = run input + deterministic guard.** No lookup step exists before `create_contract` (structure is the generator's). The mapping hdtv/hdld/plhd ↔ new_hire/contract_renewal/transfer is a fixed business rule from the template, written in the s04 guard (not a tenant-variable table).
- **Signer is a run input**, so no name or code is invented. Signers = `[signer, employee_id]`: the CBNV signs too (template step 8 "nhắc CBNV kí").
- Approver roles: `hr.approver` = HR (s03, s10), `hr.lead` = **stand-in for QHLĐ** (s05). Both realm roles exist; there is no QHLĐ role in the realm.
- "Tím FPT Chat" is mapped by the generator to `long-chill` in both tenants (same as H6).
- Trigger: chat only (template: "lịch quét chưa nêu").
- Intent: 8 vi + 4 negatives, distinct from H4/H6 (contract wording; negatives = BHXH, chứng từ, 360, C&B).

## Open questions (B)
- **OQ-H5-1** Real eContract template field keys (mock: free `fields` object; I used `ho_ten, chuc_danh, don_vi, ngay_hieu_luc, ngay_het_han_hd`).
- **OQ-H5-2** Who is the authorised signer per company, and in what id form on eContract (today a run input)?
- **OQ-H5-3** A QHLĐ realm role (today `hr.lead` stands in).
- **OQ-H5-4** Is "Tím FPT Chat" the Long Chill app for FPTShop employees too?
- **OQ-7** DPIA review for WF-HR-07 (the DPIA says to review it "khi thêm workflow HR (H1, H5, …)") before real data.

## New debt (orchestrator to ledger)
- **P2** for_each result loses the item (no contract ↔ CBNV pairing) ⇒ one CBNV per run (IR-3).
- **P2** No wait/timer step: "nhắc lại nếu sau 2–3 ngày chưa kí" is not automated. s08/s09 read the status right after submit (the generated order puts them before s10); HR waits at s10.
- **P2** No lookup step before an `action` whose tool takes an enum masterdata value (contract kind): the mapping lives in a guard.
- **P2** Fake engine guard/for_each order differs from the real engines (IR-2).
- **P3** `list_signing_status` lists by period, not by contract, so s09 can show other runs' contracts (the `contract_id` branch has no definition, a Wave L P3).
- **P3** `list_employee_changes` has an optional `change_type` filter the definition does not expose: HR sees every biến động of the period at s03.
- Regression note: `test_dwf_pack_from_template::test_generator_code_names_no_use_case` is red (10 ≠ 9 generator files) because of the H2 agent's in-progress new `scripts/_pack_from_template_library.py`, not H5. `test_s1d_finish`, `test_wl_gen` and `test_s2_h6_pack` are green (130 passed).

## Versions
No new dependency; Context7 not used (no library API) — `unverified`.
